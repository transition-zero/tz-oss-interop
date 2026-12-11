"""Repair the faults of a text input that belong to its bytes and not to its structure.

Two faults are common in an export that a model tool wrote and no parser has read since:

- a control character, which XML 1.0 forbids anywhere and JSON forbids inside a string. A
  model tool writes one where a user pasted a name out of a spreadsheet;
- a byte that starts no valid UTF-8 sequence. An export states ``encoding="utf-8"`` in its
  declaration and then writes cp1252, so one accented name holds one byte that no UTF-8
  decoder accepts.

Both faults are a property of one byte, so both are repaired and no record is lost. A reader
records each repair and carries on. Everything structural belongs to one format, so it stays
in the reader of that format.

A repair of the second kind writes two bytes where it read one, so it moves every byte after
it. The ``TextOrigin`` that travels with the repaired bytes maps an offset back, so a reader
of the repaired bytes still names the place that the file itself states.
"""

from __future__ import annotations

import codecs
import re
from dataclasses import dataclass
from typing import NamedTuple

from interop.plugins.shared.parse_faults import (
    FaultKind,
    LineIndex,
    ParseFault,
    ParseFaults,
    Place,
    Shift,
    TextOrigin,
)

# XML 1.0 allows the tab, the newline and the carriage return, and no other control character.
_ALLOWED_CONTROL_BYTES = (0x09, 0x0A, 0x0D)
_FORBIDDEN_CONTROL_BYTES = bytes(byte for byte in range(0x20) if byte not in _ALLOWED_CONTROL_BYTES)
_TO_SPACES = bytes.maketrans(_FORBIDDEN_CONTROL_BYTES, b" " * len(_FORBIDDEN_CONTROL_BYTES))

_REPLACEMENT_CHARACTER = "\N{REPLACEMENT CHARACTER}".encode()

# The encoding a model tool writes while its declaration states UTF-8, so reading the byte
# this way recovers the letter that the author typed.
_FALLBACK_ENCODING = "cp1252"

# A fault costs one decode of the block that holds it, so a file of thousands of faults
# stays linear in its own size.
_BLOCK_BYTES = 1 << 16

# A mark that states the file is not UTF-8 at all, and the encoding that it is.
_ENCODING_MARKS = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)

# A Windows tool writes UTF-16 with no mark, so a pattern states which of the first four
# bytes are NUL, where True means NUL and None means either. The first character of a text
# input is ASCII, so one NUL at the start of a file of single bytes is no wide encoding.
_WIDE_STARTS = (
    ((False, True, True, True), "utf-32-le"),
    ((True, True, True, False), "utf-32-be"),
    ((False, True, None, True), "utf-16-le"),
    ((True, False, True, None), "utf-16-be"),
)


@dataclass(frozen=True)
class RepairedText:
    """The bytes a reader reads, and where an offset in them sits in the file it came from."""

    data: bytes
    origin: TextOrigin


def repair_text_bytes(data: bytes, faults: ParseFaults, unit: str) -> RepairedText:
    """The same bytes, with every byte-level fault corrected and recorded.

    ``unit`` is the format's own word for the record a fault sits in, which the finding
    names, such as ``t_object`` for a PLEXOS XML.
    """
    narrow = _build_utf8_bytes(data)
    text = narrow.data
    index = LineIndex(text)
    _record_replaced_units(narrow, index, faults, unit)
    repair = _EncodingRepair(_repair_control_bytes(text, index, faults, unit), index, faults, unit)
    repaired = repair.build_bytes()
    return RepairedText(repaired, TextOrigin(text, repair.shifts))


class _NarrowText(NamedTuple):
    """The file as UTF-8, and the wide encoding whose unit the reader could not read.

    ``replaced_encoding`` is None where every unit of the file read, which is every file
    that states one byte for each character.
    """

    data: bytes
    replaced_encoding: str | None


def _record_replaced_units(
    narrow: _NarrowText, index: LineIndex, faults: ParseFaults, unit: str
) -> None:
    """One fault for each place where a unit of a wide encoding did not read."""
    encoding = narrow.replaced_encoding
    if encoding is None:
        return
    for at in _list_replacements(narrow.data):
        faults.record(_build_replaced_fault(encoding, index.build_place(at), unit))


def _list_replacements(data: bytes) -> list[int]:
    """Every offset of the replacement character, in the order the data states them."""
    offsets: list[int] = []
    at = data.find(_REPLACEMENT_CHARACTER)
    while at != -1:
        offsets.append(at)
        at = data.find(_REPLACEMENT_CHARACTER, at + 1)
    return offsets


def _build_replaced_fault(encoding: str, place: Place, unit: str) -> ParseFault:
    return ParseFault(
        place=place.stated,
        character="U+FFFD",
        reason=f"the file states {encoding}, and the unit here is one that {encoding} forbids",
        outcome="the replacement character U+FFFD stands in its place",
        kind=FaultKind.REPAIRED,
        unit=unit,
    )


def _build_utf8_bytes(data: bytes) -> _NarrowText:
    """The file as UTF-8, where a mark or a first element says that it states another encoding.

    A UTF-16 file is valid XML and valid JSON, so this is no fault and nothing records it.
    Every byte-level repair after this one works on one byte at a time, which only holds
    where one byte is one unit of the encoding.
    """
    if data.startswith(codecs.BOM_UTF8):
        return _NarrowText(data[len(codecs.BOM_UTF8) :], None)
    encoding = _find_wide_encoding(data)
    if encoding is None:
        return _NarrowText(data, None)
    return _build_narrow_bytes(data, encoding)


def _build_narrow_bytes(data: bytes, encoding: str) -> _NarrowText:
    """A wide file as UTF-8, with the mark that it opens with dropped.

    A file of a wide encoding that holds a unit the encoding does not allow, such as one
    half of a surrogate pair, reads with the replacement character in that one place. The
    bytes themselves would otherwise reach a parser, which reads every NUL of them as a
    fault and the markup between them as text.
    """
    try:
        return _NarrowText(_build_encoded(data.decode(encoding)), None)
    except (UnicodeDecodeError, LookupError):
        pass
    return _NarrowText(_build_encoded(data.decode(encoding, errors="replace")), encoding)


def _build_encoded(text: str) -> bytes:
    """The text as UTF-8, with the mark that states a wide encoding dropped."""
    return text.removeprefix("\ufeff").encode("utf-8", errors="replace")


def _find_wide_encoding(data: bytes) -> str | None:
    """The encoding of a file that states more than one byte for each character, or None."""
    for mark, encoding in _ENCODING_MARKS:
        if data.startswith(mark):
            return encoding
    head = tuple(data[:4])
    if len(head) < 4:
        return None
    for pattern, encoding in _WIDE_STARTS:
        if _is_wide_start(pattern, head):
            return encoding
    return None


def _is_wide_start(pattern: tuple[bool | None, ...], head: tuple[int, ...]) -> bool:
    return all(
        wanted is None or wanted == (byte == 0) for wanted, byte in zip(pattern, head, strict=True)
    )


def _repair_control_bytes(data: bytes, index: LineIndex, faults: ParseFaults, unit: str) -> bytes:
    """Every control character the rules forbid, as a space."""
    repaired = data.translate(_TO_SPACES)
    if repaired != data:
        for at in list_byte_offsets(data, _FORBIDDEN_CONTROL_BYTES):
            faults.record(_build_control_fault(data[at], index.build_place(at), unit))
    return repaired


def list_byte_offsets(data: bytes, wanted: bytes) -> list[int]:
    """Every offset of the bytes in ``wanted``, in the order the data states them."""
    pattern = re.compile(b"[" + re.escape(wanted) + b"]")
    return [match.start() for match in pattern.finditer(data)]


def _build_control_fault(byte: int, place: Place, unit: str) -> ParseFault:
    return ParseFault(
        place=place.stated,
        character=f"U+{byte:04X}",
        reason=f"the control character U+{byte:04X} is one the rules of the format forbid",
        outcome="a space stands in its place",
        kind=FaultKind.REPAIRED,
        unit=unit,
    )


class _EncodingRepair:
    """One pass over the bytes, replacing each byte that starts no valid UTF-8 sequence.

    The pass works in blocks. A fault costs one decode of the block that holds it, so a
    file holding thousands of faults stays linear in the size of the file.

    cp1252 states one character in one byte and UTF-8 states most of them in two, so each
    repair moves the bytes after it. ``shifts`` is what moved, which a reader of the output
    needs to name a place that the file itself states.
    """

    def __init__(self, data: bytes, index: LineIndex, faults: ParseFaults, unit: str) -> None:
        self._data = data
        self._view = memoryview(data)
        self._index = index
        self._faults = faults
        self._unit = unit
        self._pieces: list[bytes] = []
        self._written = 0
        self.shifts: list[Shift] = []

    def build_bytes(self) -> bytes:
        """The repaired bytes, or the same bytes where the whole file already decodes."""
        if _is_valid_utf8(self._data):
            return self._data
        cursor = 0
        while cursor < len(self._data):
            cursor = self._repair_one_block(cursor)
        return b"".join(self._pieces)

    def _repair_one_block(self, cursor: int) -> int:
        """Keep what one block decodes, repair its first bad byte, and say where to go on.

        ``final`` is false unless the block ends the file, so a sequence that straddles the
        end of a block waits for the next block rather than counting as a fault.
        """
        end = cursor + _BLOCK_BYTES
        try:
            block = self._view[cursor:end]
            _, consumed = codecs.utf_8_decode(block, "strict", end >= len(self._data))
        except UnicodeDecodeError as fault:
            at = cursor + fault.start
            self._add_piece(self._data[cursor:at])
            self._add_piece(self._convert_byte(at))
            self.shifts.append(Shift(end=self._written, origin=at + 1))
            return at + 1
        self._add_piece(self._data[cursor : cursor + consumed])
        return cursor + consumed

    def _add_piece(self, piece: bytes) -> None:
        self._pieces.append(piece)
        self._written += len(piece)

    def _convert_byte(self, at: int) -> bytes:
        """The byte as cp1252 states it, or U+FFFD where cp1252 states no character."""
        byte = self._data[at]
        try:
            swapped = bytes([byte]).decode(_FALLBACK_ENCODING).encode("utf-8")
        except UnicodeDecodeError:
            swapped = _REPLACEMENT_CHARACTER
            outcome = "the replacement character U+FFFD stands in its place"
        else:
            outcome = f"it is read as {_FALLBACK_ENCODING} instead"
        self._faults.record(self._build_fault(byte, at, outcome))
        return swapped

    def _build_fault(self, byte: int, at: int, outcome: str) -> ParseFault:
        return ParseFault(
            place=self._index.build_place(at).stated,
            character=f"0x{byte:02X}",
            reason=f"the byte 0x{byte:02X} starts no valid UTF-8 sequence",
            outcome=outcome,
            kind=FaultKind.REPAIRED,
            unit=self._unit,
        )


def _is_valid_utf8(data: bytes) -> bool:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True
