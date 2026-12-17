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
from collections.abc import Generator, Iterator, Sequence
from enum import StrEnum
from typing import NamedTuple
from xml.parsers import expat

from interop.plugins.shared.parse_faults import (
    FaultKind,
    ParseFault,
    ParseFaults,
    Shift,
    TextOrigin,
)
from interop.plugins.shared.text_repair import RepairedText, repair_text_bytes

# An & that starts no entity reference and no character reference, as a name such as
# "Gas & Oil" holds.
_BARE_AMPERSAND = re.compile(
    rb"&(?!(?:#[0-9]+|#x[0-9A-Fa-f]+|[A-Za-z_\x80-\xff][A-Za-z0-9_.:\x80-\xff-]*);)"
)

# An & that starts no character reference and none of the five entity references that the
# rules of XML predefine, such as the & of "&nbsp;", which costs a parser the whole record
# unless a DOCTYPE declares it.
_UNDECLARED_ENTITY = re.compile(rb"&(?!(?:#[0-9]+|#x[0-9A-Fa-f]+|lt|gt|amp|apos|quot);)")
_ESCAPED_AMPERSAND = b"&amp;"

# The encoding that the declaration of a document states, which must start the document.
_DECLARED_ENCODING = re.compile(rb"""<\?xml[^>]*?encoding\s*=\s*["']([^"']+)["']""")
_DECLARATION_BYTES = 1024

# The encodings that the readers here read, and the wide ones that the repair converts.
_READ_ENCODINGS = ("utf-8", "utf8", "us-ascii", "ascii", "utf-16", "utf-32")

# A document that states one declares entities of its own, so each of its & stays as it is.
_DOCTYPE = b"<!DOCTYPE"

# The bytes that hold the entity declarations of a document type declaration.
_SUBSET_START = b"["
_SUBSET_END = b"]"

# The name of an XML element, as the rules of the format allow one to be written.
_ELEMENT_NAME = re.compile(rb"[A-Za-z_][A-Za-z0-9_.:-]*")

# The name a fault takes where no record was open to name, such as a fault in the prologue.
_UNKNOWN_RECORD = "record"

# One element deep is the root, two is a record, three is a field of a record.
_ROOT_DEPTH = 1
_RECORD_DEPTH = 2
_FIELD_DEPTH = 3

# The same depths counted from the start of one record, where a tag deeper than a field
# belongs to the next record.
_RECORD_LEVEL = 1
_FIELD_LEVEL = 2

# The root name a new parser takes where the document states one the rules of XML forbid.
_FALLBACK_ROOT_NAME = b"root"

# Records reach the caller once a block is parsed, so a document of millions of records
# never gathers in memory here.
_BLOCK_BYTES = 1 << 20

# The parser runs with no namespace processing, so a tag reaches a handler exactly as the
# document writes it and an undeclared prefix in a re-rooted fragment is no fault.
_NAMESPACE_PREFIXES = ("}", ":")

# The bytes a tag name ends at, the "<" among them, so a truncated end tag such as
# "</a<a>" still names the record that it meant to close.
_NAME_ENDS = b" \t\r\n/><"

# A comment, a CDATA section and a processing instruction hold content, so an & in one is
# no fault and a tag in one opens nothing.
_LITERAL_MARKUP = ((b"<!--", b"-->"), (b"<![CDATA[", b"]]>"), (b"<?", b"?>"))

# The bytes that quote an attribute value, which can hold a > and even a whole tag.
_QUOTE_BYTES = b"\"'"


class XmlRecord(NamedTuple):
    """One record of the document: the name of its element, its fields by name, and its place.

    A field a record states twice keeps the last value, as a tree-building parser also gives.
    ``place`` is where the record starts, as the file that the reader read states it, so a
    reader that drops a record names a place a user can go to.
    """

    name: str
    fields: dict[str, str]
    place: str = ""


def repair_xml_bytes(data: bytes, faults: ParseFaults, unit: str) -> RepairedText:
    """The same document, with every byte-level fault of XML corrected and recorded."""
    text = repair_text_bytes(data, faults, unit)
    _record_declared_encoding(text.data, text.origin, faults, unit)
    repaired, shifts = _repair_bare_ampersands(text.data, text.origin, faults, unit)
    return RepairedText(repaired, TextOrigin.build_over(text.origin, shifts), text.wide_encoding)


def _record_declared_encoding(
    data: bytes, origin: TextOrigin, faults: ParseFaults, unit: str
) -> None:
    """One fault where the declaration of the document names a narrow encoding but UTF-8.

    The readers here read every byte as UTF-8, and a byte that no UTF-8 sequence states as
    the character cp1252 states for it. A document that declares another narrow encoding
    still reads, and a name of two bytes that the two encodings state differently reads as
    the characters that UTF-8 states, so the report names the declaration.

    A wide encoding takes no fault here, because the repair of the bytes converts such a
    document and records that conversion itself.
    """
    match = _DECLARED_ENCODING.search(data[:_DECLARATION_BYTES])
    if match is None:
        return
    name = match.group(1).decode("utf-8", errors="replace")
    if name.lower().replace("_", "-").startswith(_READ_ENCODINGS):
        return
    faults.record(_build_encoding_fault(origin, match.start(1), name, unit))


def _build_encoding_fault(origin: TextOrigin, at: int, name: str, unit: str) -> ParseFault:
    return ParseFault(
        place=origin.build_place(at).stated,
        character=name,
        reason=f"the declaration states the encoding {name}, and this reader reads UTF-8",
        outcome="a byte that the two encodings state differently reads as UTF-8 states it",
        kind=FaultKind.REPAIRED,
        unit=unit,
    )


def read_xml_records(repaired: RepairedText, faults: ParseFaults) -> Iterator[XmlRecord]:
    """Each record of a repaired document, naming every record that a fault costs.

    The bytes must come from ``repair_xml_bytes``, so only a structural fault is left to
    leave out.
    """
    return _RecordReader(repaired, faults).read()


# --- the byte-level repair of an & ---------------------------------------------


def _repair_bare_ampersands(
    data: bytes, origin: TextOrigin, faults: ParseFaults, unit: str
) -> tuple[bytes, list[Shift]]:
    """Every & that starts no entity reference, escaped, and what that moved."""
    if b"&" not in data:
        return data, []
    literals = _LiteralCursor(_list_literal_spans(data))
    pattern = _BARE_AMPERSAND if _find_doctype_at(data) != -1 else _UNDECLARED_ENTITY
    repair = _AmpersandRepair(data)
    for match in pattern.finditer(data):
        at = match.start()
        if literals.is_inside(at):
            continue
        repair.add_escape(at)
        faults.record(_build_ampersand_fault(origin, at, unit))
    return repair.build_bytes(), repair.shifts


class _AmpersandRepair:
    """The bytes of a document with each bare & escaped, and what each one moved."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pieces: list[bytes] = []
        self._cursor = 0
        self._written = 0
        self.shifts: list[Shift] = []

    def add_escape(self, at: int) -> None:
        """Keep the bytes up to the & at ``at``, then the five bytes that stand for it."""
        self._pieces.append(self._data[self._cursor : at])
        self._pieces.append(_ESCAPED_AMPERSAND)
        self._written += at - self._cursor + len(_ESCAPED_AMPERSAND)
        self.shifts.append(Shift(end=self._written, origin=at + 1))
        self._cursor = at + 1

    def build_bytes(self) -> bytes:
        return b"".join([*self._pieces, self._data[self._cursor :]])


def _build_ampersand_fault(origin: TextOrigin, at: int, unit: str) -> ParseFault:
    return ParseFault(
        place=origin.build_place(at).stated,
        character="&",
        reason="the & starts no entity reference, as a name such as 'Gas & Oil' gives",
        outcome="it is read as the & character itself",
        kind=FaultKind.REPAIRED,
        unit=unit,
    )


def _list_literal_spans(data: bytes) -> list[tuple[int, int]]:
    """Where each comment, CDATA section and processing instruction starts and ends.

    The walk takes the earliest opener at each step, because an opener of one kind inside a
    span of another kind is content and opens nothing. A scan of one kind at a time would
    read the "<![CDATA[" of a comment as a section that holds the rest of the file.

    The document type declaration is one span of its own, because an entity of it can state
    the opener of a comment inside its quotes, and because the & of an entity declaration
    stands for the entity and not for the character. It takes its place in the walk, so a
    comment of the prologue that sits before it stays a span too.
    """
    spans: list[tuple[int, int]] = []
    at = 0
    doctype = _find_doctype_span(data)
    openers = _OpenerScan(data)
    while (span := _choose_first_span(openers.find_span(at), doctype)) is not None:
        spans.append(span)
        at = span[1]
        if span == doctype:
            doctype = None
    return spans


def _find_doctype_span(data: bytes) -> tuple[int, int] | None:
    """Where the document type declaration starts and ends, or ``None`` when it states none."""
    at = _find_doctype_at(data)
    return None if at == -1 else (at, _find_doctype_end(data, at))


def _choose_first_span(
    found: tuple[int, int] | None, doctype: tuple[int, int] | None
) -> tuple[int, int] | None:
    """Whichever of the two spans starts first, or ``None`` when neither is left."""
    if doctype is None:
        return found
    return doctype if found is None or doctype[0] < found[0] else found


class _OpenerScan:
    """Where the next opener of each kind sits, for one forward walk of a document.

    A document of many comments would search the whole of its remaining bytes for every
    opener at every step, so each search result stays until the walk passes it.
    """

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._next_at = {opener: data.find(opener) for opener, _ in _LITERAL_MARKUP}

    def find_span(self, at: int) -> tuple[int, int] | None:
        """The first comment, CDATA section or processing instruction at or after ``at``."""
        found = [
            (start, opener, closer)
            for opener, closer in _LITERAL_MARKUP
            if (start := self._find_opener(opener, at)) != -1
        ]
        if not found:
            return None
        start, opener, closer = min(found)
        end = self._data.find(closer, start + len(opener))
        return (start, len(self._data) if end == -1 else end + len(closer))

    def _find_opener(self, opener: bytes, at: int) -> int:
        """Where this opener sits at or after ``at``, searching again where the walk passed it."""
        if self._next_at[opener] != -1 and self._next_at[opener] < at:
            self._next_at[opener] = self._data.find(opener, at)
        return self._next_at[opener]


class _LiteralCursor:
    """Whether each offset of a forward walk sits inside a comment, CDATA or instruction.

    The spans and the offsets both rise, so one cursor through the spans answers every
    offset. A document of many spans and many offsets would otherwise read every span
    for every offset.
    """

    def __init__(self, spans: Sequence[tuple[int, int]]) -> None:
        self._spans = spans
        self._at = 0

    def is_inside(self, at: int) -> bool:
        """Whether ``at`` sits in a span. Each call states an ``at`` no lower than the last."""
        while self._at < len(self._spans) and self._spans[self._at][1] <= at:
            self._at += 1
        return self._at < len(self._spans) and self._spans[self._at][0] <= at


# --- reading the markup of a document a parser already refused -----------------


class _TagKind(StrEnum):
    """What one piece of markup is, as far as the records of a document are concerned."""

    START = "start"
    END = "end"
    EMPTY = "empty"
    # A declaration, a doctype, a comment or a CDATA section: it opens and closes nothing.
    OTHER = "other"


class _Tag(NamedTuple):
    """One piece of markup: where it sits, what it is, and the element it names."""

    at: int
    end: int
    kind: _TagKind
    name: str


class _RecordEnd(NamedTuple):
    """Where a record ends, and whether its own end tag is what ended it."""

    at: int
    is_closed: bool


class _RecordWalk:
    """Reads the tags after one record's start tag, and says where that record ends.

    A flat document writes its records as siblings and the fields of a record one level
    inside it, so two tags prove that a record never closed: a start tag of the record's
    own name, and a tag one level deeper than a field. The tag that follows is the next
    record, so one record that never closes costs one record. A tag deeper than a field
    proves the record broke and states no end for it, because the record still states its
    own end tag most of the time.
    """

    def __init__(self, name: str) -> None:
        self._name = name
        self._open_names: list[str] = []
        self._field_at: int | None = None
        self._broken_at: int | None = None

    def find_end(self, tag: _Tag) -> _RecordEnd | None:
        """Where the record ends, or None where this tag does not end it."""
        if tag.kind is _TagKind.START:
            return self._find_unclosed_end(tag)
        if tag.kind is _TagKind.EMPTY:
            return self._find_empty_end(tag)
        if tag.kind is _TagKind.END:
            return self._find_closed_end(tag)
        return None

    def _find_empty_end(self, tag: _Tag) -> _RecordEnd | None:
        """Where the record ends, where an empty element proves that it never closed.

        An empty element opens and closes at once, so it proves what a start tag of the same
        name and the same depth proves, and it leaves the stack as it found it. A record of
        empty fields, and a record that is one empty element, would otherwise end nowhere and
        every record after the faulty one would travel inside it.
        """
        end = self._find_unclosed_end(tag)
        if end is None:
            self._open_names.pop()
        return end

    def _find_unclosed_end(self, tag: _Tag) -> _RecordEnd | None:
        """Where the record that never closed ends, or None where this tag proves nothing."""
        self._open_names.append(tag.name)
        depth = len(self._open_names)
        if depth > _RECORD_LEVEL and tag.name == self._name:
            return _RecordEnd(at=tag.at, is_closed=False)
        if depth > _FIELD_LEVEL and self._field_at is not None:
            # Every record after the broken one sits inside it, so a later offset is past
            # records that the reader must still read and the earliest offset loses none.
            self._broken_at = self._field_at if self._broken_at is None else self._broken_at
            return None
        if depth == _FIELD_LEVEL:
            self._field_at = tag.at
        return None

    def build_broken_end(self) -> _RecordEnd | None:
        """Where a record that the walk proved broken ends, where no tag after it says so.

        A tag deeper than a field proves the record broke, and the record still states its
        own end tag most of the time, so the walk reads on to it. A reader that starts again
        at the field would read that field as a record of its own.
        """
        if self._broken_at is None:
            return None
        return _RecordEnd(at=self._broken_at, is_closed=False)

    def _find_closed_end(self, tag: _Tag) -> _RecordEnd | None:
        """Where the record's own end tag ends it, or None where this tag closes nothing.

        An end tag closes the element of its own name, and every element that the document
        opened inside it states no end tag of its own.
        """
        if tag.name not in self._open_names:
            return self._find_misspelt_end()
        while self._open_names.pop() != tag.name:
            pass
        if not self._open_names:
            return _RecordEnd(at=tag.end, is_closed=True)
        return None

    def _find_misspelt_end(self) -> _RecordEnd | None:
        """An end tag that names no open element closes the element opened last.

        The "</nam>" of a misspelt "</name>" means the field that it names, so a walk that
        held that field open would read the next field as a field of the field. The record
        would then end inside itself, and the reader would start again on one of its fields
        and read that field as a record of its own. A stray end tag outside every field
        closes nothing, because the record itself stays open until its own end tag.
        """
        if len(self._open_names) > _RECORD_LEVEL:
            self._open_names.pop()
        return None


class _Recovery(NamedTuple):
    """Where the reader starts again after a fault, and what it leaves out to get there.

    ``unit`` names the record that the fault costs. ``is_unclosed`` states that the record
    never closed, which a parser only finds at the end tag of the root: the fault then
    belongs to the start tag of that record and not to the byte the parser stopped at,
    which is a whole document away. ``is_record_lost`` is false where the fault sits before
    any record, such as in the prologue, and the reader loses no record at all.
    """

    next_at: int | None
    lost_from: int
    unit: str
    is_unclosed: bool
    is_record_lost: bool


def _find_doctype(data: bytes) -> bytes:
    """The document type declaration, or no bytes where the document states none.

    The declaration holds the entity declarations of the document, which a parser that
    starts again after a fault needs as much as the first parser did.
    """
    at = _find_doctype_at(data)
    if at == -1:
        return b""
    return data[at : _find_doctype_end(data, at)]


def _find_doctype_at(data: bytes) -> int:
    """Where the document type declaration starts, or -1 where the prologue states none.

    Only a declaration before the root element declares an entity, and a comment of the
    prologue can state the text of a declaration, so the walk reads the markup and not the
    bytes. The walk steps over a comment and over a processing instruction itself.
    """
    for tag in _list_tags(data, 0):
        if tag.kind is not _TagKind.OTHER:
            return -1
        if data.startswith(_DOCTYPE, tag.at):
            return tag.at
    return -1


def _find_doctype_end(data: bytes, at: int) -> int:
    """Just after the declaration that starts at ``at``, with the subset it may hold.

    An entity of the subset can state a ] or a > inside its quotes, so the walk steps over
    each quoted value. A declaration cut short at the first of them would state an entity
    that no quote closes.
    """
    close = _find_declaration_end(data, at)
    subset = data.find(_SUBSET_START, at, close if close != -1 else len(data))
    if subset == -1:
        return len(data) if close == -1 else close + 1
    end = _find_subset_end(data, subset)
    if end == -1:
        return len(data) if close == -1 else close + 1
    found = _find_declaration_end(data, end)
    return len(data) if found == -1 else found + 1


def _find_declaration_end(data: bytes, at: int) -> int:
    """The first > at or after ``at`` that no quoted value holds, or -1 where none is."""
    return _find_outside_quotes(data, at, b">")


def _find_subset_end(data: bytes, at: int) -> int:
    """The first ] at or after ``at`` that no quoted value holds, or -1 where none is."""
    return _find_outside_quotes(data, at, _SUBSET_END)


def _find_outside_quotes(data: bytes, at: int, wanted: bytes) -> int:
    """The first ``wanted`` at or after ``at`` that no quoted value and no comment holds.

    A comment of the internal subset can state a ] and a > of its own, and a declaration cut
    short at one of them would state an entity that the restarted parser never reads.
    """
    cursor = at
    while cursor < len(data):
        byte = data[cursor : cursor + 1]
        if byte in _QUOTE_BYTES:
            cursor = _find_declared_quote_end(data, cursor)
            continue
        literal = _find_literal_end(data, cursor)
        if literal is not None:
            cursor = literal
            continue
        if byte == wanted:
            return cursor
        cursor += 1
    return -1


def _find_declared_quote_end(data: bytes, at: int) -> int:
    """Just after the quoted value of a declaration that starts at ``at``.

    The rules of the format allow a < inside such a value, which a value of a start tag
    forbids, so the walk runs to the quote that closes it.
    """
    end = data.find(data[at : at + 1], at + 1)
    return len(data) if end == -1 else end + 1


def find_root_name(data: bytes) -> str | None:
    """The name of the root element, or None where the document states no root.

    A new parser needs it, so that the records after a fault sit under a root again. The
    name keeps the namespace prefix that the document writes, because the document's own
    end tag closes that name and not the local part of it.
    """
    for tag in _list_tags(data, 0):
        if tag.kind in (_TagKind.START, _TagKind.EMPTY):
            return tag.name
        if tag.kind is _TagKind.END:
            return None
    return None


def _list_tags(data: bytes, at: int) -> Iterator[_Tag]:
    """Each piece of markup from ``at``, stepping over what is content and not markup.

    A comment, a CDATA section and an attribute value can each hold text that reads like a
    tag. A reader that searches the bytes for one finds a record the document never stated,
    or walks past the end of the record it was reading, so this steps over all three. A
    document type declaration is one piece too, because an entity of it can state a whole
    tag inside its quotes.
    """
    while True:
        at = data.find(b"<", at)
        if at == -1:
            return
        if data.startswith(_DOCTYPE, at):
            end = _find_doctype_end(data, at)
            yield _Tag(at=at, end=end, kind=_TagKind.OTHER, name="")
            at = end
            continue
        literal = _find_literal_end(data, at)
        if literal is not None:
            yield _Tag(at=at, end=literal, kind=_TagKind.OTHER, name="")
            at = literal
            continue
        end = _find_tag_end(data, at)
        yield _build_tag(data, at, end)
        at = end


def _find_literal_end(data: bytes, at: int) -> int | None:
    """Where the comment or the CDATA section at ``at`` ends, or None where it is neither."""
    for opener, closer in _LITERAL_MARKUP:
        if not data.startswith(opener, at):
            continue
        end = data.find(closer, at + len(opener))
        return len(data) if end == -1 else end + len(closer)
    return None


def _find_tag_end(data: bytes, at: int) -> int:
    """Where the tag at ``at`` ends, stepping over every quoted attribute value in it.

    The rules of the format forbid a < inside a tag, so a < before the > ends a tag that
    the bytes cut short. Without that a truncated end tag such as "</a<a>" costs the record
    after it, and an attribute whose quote never closes costs every record up to the next
    quote in the file.
    """
    cursor = at + 1
    while cursor < len(data):
        byte = data[cursor : cursor + 1]
        if byte in _QUOTE_BYTES:
            cursor = _find_quote_end(data, cursor)
            continue
        if byte == b">":
            return cursor + 1
        if byte == b"<":
            return cursor
        cursor += 1
    return len(data)


def _find_quote_end(data: bytes, at: int) -> int:
    """Just after the attribute value that starts at ``at``, or at the < that cut it short."""
    quote = data[at : at + 1]
    for cursor in range(at + 1, len(data)):
        byte = data[cursor : cursor + 1]
        if byte == quote:
            return cursor + 1
        if byte == b"<":
            return cursor
    return len(data)


def _build_tag(data: bytes, at: int, end: int) -> _Tag:
    """What the markup at ``at`` is, and the element that it names.

    A < that sits in the text of a field names no element, and a walker that counted it as
    a start tag would read the record holding it as a record that never closed, so markup
    that names nothing opens and closes nothing here.
    """
    if data[at + 1 : at + 2] in (b"?", b"!"):
        return _Tag(at=at, end=end, kind=_TagKind.OTHER, name="")
    is_end = data[at + 1 : at + 2] == b"/"
    name = _build_tag_name(data, at + 2 if is_end else at + 1)
    if not name:
        return _Tag(at=at, end=end, kind=_TagKind.OTHER, name="")
    return _Tag(at=at, end=end, kind=_build_tag_kind(data, end, is_end=is_end), name=name)


def _build_tag_kind(data: bytes, end: int, *, is_end: bool) -> _TagKind:
    if is_end:
        return _TagKind.END
    return _TagKind.EMPTY if data[end - 2 : end - 1] == b"/" else _TagKind.START


def _build_tag_name(data: bytes, at: int) -> str:
    """The name the tag at ``at`` states, or "" where those bytes stand for no name.

    The name keeps the namespace prefix that the document writes, because a new parser
    must close the element that the document's own end tag closes. A token such as
    ``bad=Secret`` names no element, and a finding that carried it would quote the input.
    """
    end = at
    while end < len(data) and data[end : end + 1] not in _NAME_ENDS:
        end += 1
    name = data[at:end]
    return name.decode() if _ELEMENT_NAME.fullmatch(name) else ""


def _build_local_name(tag: str) -> str:
    """The tag without the namespace it carries, in either the brace form or the prefix form."""
    for separator in _NAMESPACE_PREFIXES:
        tag = tag.rsplit(separator, 1)[-1]
    return tag


# --- the reader ----------------------------------------------------------------


class _RecordReader:
    """Streams the records of one document, starting a new parser at each structural fault.

    A parser cannot carry on past a fault, so the reader builds another one and feeds it the
    bytes after the broken record, under a root tag of the document's own root name. Every
    record before the fault has already reached the caller, so nothing is read twice.

    Each new parser starts after the one before it, so no fault is read twice and the reader
    always reaches the end of the document.
    """

    def __init__(self, repaired: RepairedText, faults: ParseFaults) -> None:
        self._data = repaired.data
        self._origin = repaired.origin
        self._faults = faults
        self._root_name = find_root_name(self._data)
        self._root_tag = self._build_root_tag()
        self._root = _find_doctype(self._data) + self._root_tag
        self._root_end = self._find_root_end()
        self._root_close = self._find_root_close()
        self._wide_encoding = repaired.wide_encoding
        self._records: list[XmlRecord] = []
        self._depth = 0
        self._open_record: str | None = None
        self._record_at: int | None = None
        self._fields: dict[str, str] = {}
        self._text_parts: list[str] = []
        self._parser: expat.XMLParserType | None = None
        self._fed_at = 0
        self._fault_at = 0
        self._safe_at = 0
        self._resumed_at = -1
        self._is_root_closed = False

    def read(self) -> Iterator[XmlRecord]:
        if self._root_name is None:
            self._faults.record(self._build_rootless_fault())
            return
        cursor: int | None = 0
        while cursor is not None and cursor < len(self._data):
            self._resumed_at = cursor
            self._safe_at = max(self._safe_at, cursor)
            cursor = yield from self._read_from(cursor, is_first=cursor == 0)

    def _read_from(self, cursor: int, *, is_first: bool) -> Generator[XmlRecord, None, int | None]:
        """Parse from ``cursor`` with one parser, and give where the next one must start."""
        parser = self._build_parser(cursor, is_first=is_first)
        at = cursor
        while at < len(self._data):
            end = min(at + _BLOCK_BYTES, len(self._data))
            try:
                parser.Parse(self._data[at:end], end == len(self._data))
            except expat.ExpatError as fault:
                yield from self._read_new_records()
                return self._record_fault(parser, cursor, fault).next_at
            yield from self._read_new_records()
            at = end
        return None

    def _record_fault(
        self, parser: expat.XMLParserType, cursor: int, fault: expat.ExpatError
    ) -> _Recovery:
        """Record the fault the parser stopped at, and give the recovery it states."""
        self._fault_at = self._build_fault_offset(parser, cursor)
        recovery = self._build_recovery()
        self._faults.record(self._build_fault(fault, recovery))
        return recovery

    def _build_fault_offset(self, parser: expat.XMLParserType, cursor: int) -> int:
        """Where in the whole document the parser stopped.

        ``ErrorByteIndex`` counts from the start of what this parser was fed, and
        ``_fed_at`` is the offset in the document that the start of that stands for.
        """
        return min(max(self._fed_at + parser.ErrorByteIndex, cursor), len(self._data))

    def _read_new_records(self) -> Iterator[XmlRecord]:
        """The records parsed since the last call, which this takes out of the buffer."""
        taken, self._records = self._records, []
        return iter(taken)

    # --- where the reader starts again ----------------------------------------

    def _build_recovery(self) -> _Recovery:
        """Where the reader starts again, and what it leaves out to get there.

        The walk starts at the last offset the reader knows is markup, and never at the byte
        the parser stopped at: a fault can sit inside a comment, and a tag that the bytes of
        a comment state opens no record.
        """
        if self._is_root_closed:
            return self._build_nothing_left()
        broken = self._find_broken_record()
        if broken is None:
            return self._build_prologue_recovery()
        return self._build_record_recovery(broken)

    def _build_prologue_recovery(self) -> _Recovery:
        """The recovery for a fault that sits between two records, which costs no record."""
        return _Recovery(
            next_at=self._find_record_start(max(self._root_end, self._fault_at)),
            lost_from=self._fault_at,
            unit=_UNKNOWN_RECORD,
            is_unclosed=False,
            is_record_lost=False,
        )

    def _build_nothing_left(self) -> _Recovery:
        """The recovery for a fault after the root element closed, which costs no record."""
        return _Recovery(
            next_at=None,
            lost_from=self._fault_at,
            unit=_UNKNOWN_RECORD,
            is_unclosed=False,
            is_record_lost=False,
        )

    def _build_record_recovery(self, broken: _Tag) -> _Recovery:
        """The recovery for a fault that costs the record starting at ``broken``."""
        end = self._find_record_end(broken)
        return _Recovery(
            next_at=None if end is None else self._find_record_start(end.at),
            lost_from=broken.at,
            unit=broken.name,
            is_unclosed=end is not None and not end.is_closed,
            is_record_lost=True,
        )

    def _find_broken_record(self) -> _Tag | None:
        """The record the fault costs, or None where the fault costs no record at all.

        A parser that holds a record open names it. Where none is open, the fault sits in
        the prologue, in the root tag, or in the start tag of the record that follows, and
        only the last of those costs a record.
        """
        if self._record_at is not None and self._open_record is not None:
            return _Tag(
                at=self._record_at,
                end=self._record_at,
                kind=_TagKind.START,
                name=self._open_record,
            )
        return self._find_tag_holding_fault()

    def _find_tag_holding_fault(self) -> _Tag | None:
        """The tag of the record the fault sits inside, where it starts after the root tag.

        A fault at the first byte of a whole tag belongs to the bytes before that tag, and
        the tag itself still reads, so only a tag that the bytes cut short counts there. A
        self-closing tag is a record of its own, so a fault inside one costs that record and
        not the bytes between two records.
        """
        for tag in _list_tags(self._data, self._safe_at):
            if tag.at > self._fault_at:
                return None
            if tag.kind not in (_TagKind.START, _TagKind.EMPTY) or tag.at < self._root_end:
                continue
            if self._is_holding_fault(tag):
                return tag
        return None

    def _is_holding_fault(self, tag: _Tag) -> bool:
        if tag.at < self._fault_at < tag.end:
            return True
        return tag.at == self._fault_at and not self._is_whole(tag)

    def _is_whole(self, tag: _Tag) -> bool:
        """Whether the bytes of the tag state its own end, which a cut-short tag does not."""
        return self._data[tag.end - 1 : tag.end] == b">"

    def _find_record_end(self, broken: _Tag) -> _RecordEnd | None:
        """Where the record that ``broken`` starts ends, or None where it never does.

        A self-closing tag opens and closes one record, so such a record ends with its own
        tag and the walk would otherwise read the record after it as part of it.
        """
        if broken.kind is _TagKind.EMPTY:
            return _RecordEnd(at=broken.end, is_closed=True)
        walk = _RecordWalk(broken.name)
        for tag in _list_tags(self._data, broken.at):
            end = walk.find_end(tag)
            if end is not None:
                return end
        return walk.build_broken_end()

    def _find_record_start(self, at: int) -> int | None:
        """The next record at or after ``at``, and after the offset the last parser began at.

        A parser that began where the last one began would read the same bytes and stop at
        the same fault, so the reader would never reach the end of the document. An element
        after the root's own end tag sits outside the document, so no reader starts there and
        a record of such an element reaches no caller.
        """
        for tag in _list_tags(self._data, self._safe_at):
            if tag.at >= self._root_close:
                return None
            if tag.kind not in (_TagKind.START, _TagKind.EMPTY):
                continue
            if tag.at >= at and tag.at > self._resumed_at:
                return tag.at
        return None

    # --- what a fault states --------------------------------------------------

    def _build_fault(self, fault: expat.ExpatError, recovery: _Recovery) -> ParseFault:
        at = recovery.lost_from if recovery.is_unclosed else self._fault_at
        return ParseFault(
            place=self._origin.build_place(at).stated,
            character=self._build_character(at),
            reason=self._build_reason(fault, recovery),
            outcome=self._build_outcome(recovery),
            kind=FaultKind.SKIPPED,
            unit=recovery.unit,
        )

    def _build_reason(self, fault: expat.ExpatError, recovery: _Recovery) -> str:
        if recovery.is_unclosed:
            unit = recovery.unit
            return f"the {unit} that starts here states no end tag before the next one starts"
        return f"the XML is not well formed here ({expat.ErrorString(fault.code)})"

    def _build_outcome(self, recovery: _Recovery) -> str:
        """What the reader left out, in the record's own terms."""
        if self._is_root_closed:
            return "the root element closed before this, and the bytes after it are left out"
        if recovery.next_at is None:
            return self._build_stopped_outcome(recovery)
        return self._build_lost_outcome(recovery)

    def _build_stopped_outcome(self, recovery: _Recovery) -> str:
        """What the reader left out where the document states nothing to start again on."""
        if not recovery.is_record_lost:
            return "the document stops here, and everything after this is left out"
        unit = recovery.unit
        return f"the document stops here, and this {unit} with everything after it is left out"

    def _build_lost_outcome(self, recovery: _Recovery) -> str:
        """What the reader left out where it starts again later in the document."""
        lost = f"{self._build_lost_bytes(recovery)} {self._build_counted_bytes()}"
        if recovery.is_record_lost:
            return f"one {recovery.unit} is left out, which is {lost}"
        return f"the bytes up to the next record are left out, which is {lost}"

    def _build_counted_bytes(self) -> str:
        """What the count of the lost bytes counts, which a wide file states in its own way.

        A file that states more than one byte for each character reaches this reader as
        UTF-8, so the count is of that text and not of the bytes the file holds.
        """
        if self._wide_encoding is None:
            return "byte(s)"
        return "byte(s) of the document read as UTF-8"

    def _build_lost_bytes(self, recovery: _Recovery) -> int:
        """How many bytes of the file the reader left out, which is not how many it read.

        A repair of the bytes wrote more bytes than it read, so a count of the repaired
        bytes would state more than the file itself holds.
        """
        if recovery.next_at is None:
            return 0
        return self._origin.build_origin(recovery.next_at) - self._origin.build_origin(
            recovery.lost_from
        )

    def _build_character(self, at: int) -> str:
        """The character the parser refused, or its absence where the document ran out."""
        if at >= len(self._data):
            return "end of file"
        character = self._data[at : at + 4].decode("utf-8", errors="replace")[0]
        return f"U+{ord(character):04X}"

    def _build_rootless_fault(self) -> ParseFault:
        return ParseFault(
            place="line 1, column 0",
            character="end of file" if not self._data else self._build_character(0),
            reason="the document states no root element that a record could sit under",
            outcome="no record is read",
            kind=FaultKind.SKIPPED,
            unit=_UNKNOWN_RECORD,
        )

    # --- the parser and its handlers -----------------------------------------

    def _build_root_tag(self) -> bytes:
        """A root start tag of the document's own root name, and no attribute of it.

        A malformed attribute in the document's own root tag would otherwise stop every
        parser the reader builds. A root name that the rules of the format forbid gives the
        name ``root`` instead, because feeding that name back would raise out of the reader.
        Nothing reads the name, since a record sits one level inside the root.
        """
        if self._root_name is None:
            return b""
        name = self._root_name.encode()
        if not _ELEMENT_NAME.fullmatch(name):
            name = _FALLBACK_ROOT_NAME
        return b"<" + name + b">"

    def _find_root_end(self) -> int:
        """Where the root's own start tag ends, which no reader may start again before."""
        for tag in _list_tags(self._data, 0):
            if tag.kind in (_TagKind.START, _TagKind.EMPTY):
                return tag.end
        return 0

    def _find_root_close(self) -> int:
        """Where the root's own end tag starts, or the end of the document where it states none.

        The document ends there, whatever bytes follow, so an element after it is no record
        of this document.
        """
        for tag in _list_tags(self._data, 0):
            if tag.kind is _TagKind.END and tag.name == self._root_name:
                return tag.at
        return len(self._data)

    def _build_parser(self, cursor: int, *, is_first: bool) -> expat.XMLParserType:
        """A parser for the bytes from ``cursor``, under a root tag where that is not byte 0.

        The prologue holds the document's own declaration, which the bytes of the document
        state, so a declaration that is itself not well formed would raise out of the
        reader. Such a document gives the root tag alone, and the records of it still read.
        """
        if is_first:
            return self._build_fed_parser(cursor, b"", is_first=True)
        try:
            return self._build_fed_parser(cursor, self._root, is_first=False)
        except expat.ExpatError:
            return self._build_fed_parser(cursor, self._root_tag, is_first=False)

    def _build_fed_parser(
        self, cursor: int, prologue: bytes, *, is_first: bool
    ) -> expat.XMLParserType:
        """A parser with the handlers of this reader, fed the prologue it starts under."""
        # The bytes are already UTF-8 whatever the declaration states, and an encoding no
        # codec knows would otherwise raise.
        parser = expat.ParserCreate(encoding="utf-8")
        parser.StartElementHandler = self._start
        parser.EndElementHandler = self._end
        parser.CharacterDataHandler = self._text
        self._parser = parser
        self._set_record_state(cursor, len(prologue), is_first=is_first)
        if prologue:
            parser.Parse(prologue, False)
        return parser

    def _set_record_state(self, cursor: int, prologue: int, *, is_first: bool) -> None:
        """Forget the record the last parser held open, and say where this one is fed from.

        ``prologue`` is how many bytes the parser takes before the bytes of the document,
        so an offset the parser states gives a place in the document itself.
        """
        self._depth = 0
        self._open_record = None
        self._record_at = None
        self._fields = {}
        self._text_parts = []
        self._fed_at = cursor if is_first else cursor - prologue

    def _start(self, name: str, attributes: dict[str, str]) -> None:
        self._depth += 1
        if self._depth == _RECORD_DEPTH:
            # The name keeps its namespace prefix, so it matches the tag that the walk reads.
            self._open_record = name
            self._record_at = self._find_open_record_offset()
            self._fields = {}
            self._safe_at = self._record_at if self._record_at is not None else self._safe_at
        self._text_parts = []

    def _find_open_record_offset(self) -> int | None:
        """Where the record the parser just opened starts, in the whole document."""
        if self._parser is None:
            return None
        return self._fed_at + self._parser.CurrentByteIndex

    def _end(self, name: str) -> None:
        if self._depth == _FIELD_DEPTH:
            self._fields[_build_local_name(name)] = "".join(self._text_parts)
        elif self._depth == _RECORD_DEPTH and self._open_record is not None:
            self._records.append(self._build_record(name))
            self._open_record = None
            self._record_at = None
        elif self._depth == _ROOT_DEPTH:
            self._is_root_closed = True
        self._depth -= 1
        self._text_parts = []

    def _build_record(self, name: str) -> XmlRecord:
        at = self._record_at
        place = "" if at is None else self._origin.build_place(at).stated
        return XmlRecord(_build_local_name(name), self._fields, place)

    def _text(self, text: str) -> None:
        self._text_parts.append(text)
