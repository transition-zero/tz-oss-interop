"""Read the records of a flat XML document, whatever faults the document holds.

A PLEXOS input XML is one ``<MasterDataSet>`` element holding a flat list of records, and
each record holds one element for each of its fields. Nothing nests deeper, so a reader
needs no tree: it can stream the records, and it can start again at the next record when
one of them will not parse.

That matters because a model tool writes a document that no parser has read since. One
character out of place loses the whole model when a reader builds a tree, and loses one
record when a reader streams. So this module reads what it can:

1. ``repair_xml_bytes`` corrects every fault that belongs to the bytes: a control
   character, a byte that starts no valid UTF-8 sequence, and an ``&`` that starts no
   entity reference. No record is lost.
2. ``read_xml_records`` streams the records. Where a fault is structural, such as a
   mismatched tag or a document that stops in the middle of a record, it leaves out that
   one record, starts a new parser at the record after it, and carries on.

Every fault goes to a ``ParseFaults``, which turns it into a validation finding naming the
file, the place and the character.
"""

from __future__ import annotations

import re
from collections.abc import Generator, Iterator
from typing import NamedTuple
from xml.parsers import expat

from interop.plugins.shared.parse_faults import (
    FaultKind,
    LineIndex,
    ParseFault,
    ParseFaults,
)
from interop.plugins.shared.text_repair import repair_text_bytes

# An & that starts no entity reference and no character reference. A name such as
# "Gas & Oil" holds one, and a document stating it is not well formed.
_BARE_AMPERSAND = re.compile(rb"&(?!(?:#[0-9]+|#x[0-9A-Fa-f]+|[A-Za-z_][A-Za-z0-9_.:-]*);)")

# The name a fault takes where no record was open to name, such as a fault in the prologue.
_UNKNOWN_RECORD = "record"

# One element deep is the root, two is a record, three is a field of a record.
_RECORD_DEPTH = 2
_FIELD_DEPTH = 3

# Records reach the caller once a block is parsed, so one block bounds how many rows the
# reader holds at a time. A document of millions of records never gathers in memory here.
_BLOCK_BYTES = 1 << 20

# The parser runs with no namespace processing, so a tag reaches a handler exactly as the
# document writes it. That is what lets the reader search for the end tag of the record it
# was reading, and an undeclared prefix in a re-rooted fragment is then no fault either.
_NAMESPACE_PREFIXES = ("}", ":")


class XmlRecord(NamedTuple):
    """One record of the document: the name of its element, and its fields by name.

    A field a record states twice keeps the last value, as a tree-building parser also gives.
    """

    name: str
    fields: dict[str, str]


def repair_xml_bytes(data: bytes, faults: ParseFaults, unit: str) -> bytes:
    """The same document, with every byte-level fault of XML corrected and recorded."""
    repaired = repair_text_bytes(data, faults, unit)
    return _repair_bare_ampersands(repaired, faults, unit)


def read_xml_records(data: bytes, faults: ParseFaults) -> Iterator[XmlRecord]:
    """Each record of a repaired document, naming every record that a fault costs.

    The bytes must come from ``repair_xml_bytes``, so only a structural fault is left to
    leave out.
    """
    return _RecordReader(data, faults).read()


def _repair_bare_ampersands(data: bytes, faults: ParseFaults, unit: str) -> bytes:
    if b"&" not in data:
        return data
    index = LineIndex(data)
    for match in _BARE_AMPERSAND.finditer(data):
        faults.record(_build_ampersand_fault(index, match.start(), unit))
    return _BARE_AMPERSAND.sub(b"&amp;", data)


def _build_ampersand_fault(index: LineIndex, at: int, unit: str) -> ParseFault:
    return ParseFault(
        place=index.build_place(at).stated,
        character="&",
        reason="the & starts no entity reference, as a name such as 'Gas & Oil' gives",
        outcome="it is read as the & character itself",
        kind=FaultKind.REPAIRED,
        unit=unit,
    )


def find_root_tag(data: bytes) -> bytes:
    """The start tag of the root element, or empty bytes where the document states none.

    A new parser needs it, so that the records after a fault sit under a root again and
    under the namespaces the document declared.
    """
    at = 0
    while True:
        at = data.find(b"<", at)
        if at == -1:
            return b""
        if data[at + 1 : at + 2] in (b"?", b"!"):
            at = data.find(b">", at) + 1
            if at == 0:
                return b""
            continue
        end = data.find(b">", at)
        return b"" if end == -1 else data[at : end + 1]


class _RecordReader:
    """Streams the records of one document, starting a new parser at each structural fault.

    A parser cannot carry on past a fault, so the reader builds another one and feeds it the
    bytes after the broken record, under the document's own root tag. Every record before
    the fault has already reached the caller, so nothing is read twice.
    """

    def __init__(self, data: bytes, faults: ParseFaults) -> None:
        self._data = data
        self._faults = faults
        self._index = LineIndex(data)
        self._root = find_root_tag(data)
        self._records: list[XmlRecord] = []
        self._depth = 0
        self._open_record: str | None = None
        self._fields: dict[str, str] = {}
        self._text_parts: list[str] = []
        self._is_record_open = False

    def read(self) -> Iterator[XmlRecord]:
        cursor: int | None = 0
        while cursor is not None and cursor < len(self._data):
            cursor = yield from self._read_from(cursor, is_first=cursor == 0)

    def _read_from(self, cursor: int, *, is_first: bool) -> Generator[XmlRecord, None, int | None]:
        """Parse from ``cursor`` with one parser, and give where the next one must start."""
        parser = self._build_parser(is_first=is_first)
        at = cursor
        while at < len(self._data):
            end = min(at + _BLOCK_BYTES, len(self._data))
            try:
                parser.Parse(self._data[at:end], end == len(self._data))
            except expat.ExpatError as fault:
                yield from self._take_records()
                return self._skip_one_record(fault, self._place_fault(parser, cursor, is_first))
            yield from self._take_records()
            at = end
        return None

    def _place_fault(self, parser: expat.XMLParserType, cursor: int, is_first: bool) -> int:
        """Where in the whole document the parser stopped.

        ``ErrorByteIndex`` counts from the start of what this parser was fed, which begins
        with the root tag whenever this is not the first parser.
        """
        prologue = 0 if is_first else len(self._root)
        return min(max(cursor + parser.ErrorByteIndex - prologue, cursor), len(self._data))

    def _take_records(self) -> list[XmlRecord]:
        """The records parsed since the last call, and nothing after them."""
        taken, self._records = self._records, []
        return taken

    def _skip_one_record(self, fault: expat.ExpatError, at: int) -> int | None:
        """Record the fault, and give the offset of the record after the broken one."""
        nxt = self._find_next_record(at)
        self._faults.record(self._build_fault(fault, at, nxt))
        return nxt

    def _find_next_record(self, at: int) -> int | None:
        """Where the record after the broken one starts, or None where none is left.

        The end tag of the record that was open is the boundary, so the whole broken record
        is left behind and its tail is not read as a record of its own.
        """
        if self._open_record is not None:
            closing = f"</{self._open_record}>".encode()
            end = self._data.find(closing, at)
            if end != -1:
                return self._find_tag_start(end + len(closing))
        return self._find_tag_start(at + 1)

    def _find_tag_start(self, at: int) -> int | None:
        """The next start of a tag at or after ``at``, or None where the document ends."""
        nxt = self._data.find(b"<", at)
        return None if nxt == -1 else nxt

    def _build_fault(self, fault: expat.ExpatError, at: int, nxt: int | None) -> ParseFault:
        unit = self._open_record or _UNKNOWN_RECORD
        return ParseFault(
            place=self._index.build_place(at).stated,
            character=self._state_character(at),
            reason=f"the XML is not well formed here ({expat.ErrorString(fault.code)})",
            outcome=self._state_outcome(unit, at, nxt),
            kind=FaultKind.SKIPPED,
            unit=unit,
        )

    def _state_outcome(self, unit: str, at: int, nxt: int | None) -> str:
        """What the reader left out, in the record's own terms."""
        if nxt is None:
            return f"the document stops here, and this {unit} with everything after it is left out"
        return f"one {unit} is left out, which is {nxt - at} byte(s)"

    def _state_character(self, at: int) -> str:
        """The character the parser refused, or its absence where the document ran out."""
        if at >= len(self._data):
            return "end of file"
        return f"U+{self._data[at]:04X}"

    # --- the parser and its handlers -----------------------------------------

    def _build_parser(self, *, is_first: bool) -> expat.XMLParserType:
        parser = expat.ParserCreate()
        parser.StartElementHandler = self._start
        parser.EndElementHandler = self._end
        parser.CharacterDataHandler = self._text
        self._depth = 0
        self._open_record = None
        self._fields = {}
        self._text_parts = []
        self._is_record_open = False
        if not is_first and self._root:
            parser.Parse(self._root, False)
        return parser

    def _start(self, name: str, attributes: dict[str, str]) -> None:
        self._depth += 1
        if self._depth == _RECORD_DEPTH:
            self._open_record = name
            self._fields = {}
            self._is_record_open = True
        self._text_parts = []

    def _end(self, name: str) -> None:
        if self._depth == _FIELD_DEPTH:
            self._fields[_local_name(name)] = "".join(self._text_parts)
        elif self._depth == _RECORD_DEPTH and self._is_record_open:
            self._records.append(XmlRecord(_local_name(name), self._fields))
            self._is_record_open = False
            self._open_record = None
        self._depth -= 1
        self._text_parts = []

    def _text(self, text: str) -> None:
        self._text_parts.append(text)


def _local_name(tag: str) -> str:
    """The tag without the namespace it carries, in either the brace form or the prefix form."""
    for separator in _NAMESPACE_PREFIXES:
        tag = tag.rsplit(separator, 1)[-1]
    return tag
