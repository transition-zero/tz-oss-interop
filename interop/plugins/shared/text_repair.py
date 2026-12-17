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

# How much of a file a BOM-less guess reads before it accepts the guess, and how much of
# that sample must state a NUL where the pattern does.
_SAMPLED_BYTES = 256
_MATCHING_SHARE = 0.9

# The decoder of each wide encoding, which says how many bytes it read, so a unit that
# straddles the end of a block waits for the next block.
_WIDE_DECODERS = {
    "utf-32-le": codecs.utf_32_le_decode,
    "utf-32-be": codecs.utf_32_be_decode,
    "utf-16-le": codecs.utf_16_le_decode,
    "utf-16-be": codecs.utf_16_be_decode,
}


@dataclass(frozen=True)
class RepairedText:
    """The bytes a reader reads, and where an offset in them sits in the file it came from.

    ``wide_encoding`` names the encoding of a file that states more than one byte for each
    character, which this pass reads as UTF-8 first. An offset of such a file states a place
    in the UTF-8 text, so a reader that counts bytes states what it counted.
    """

    data: bytes
    origin: TextOrigin
    wide_encoding: str | None = None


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
    return RepairedText(repaired, TextOrigin(text, repair.shifts), narrow.encoding)


class _NarrowText(NamedTuple):
    """The file as UTF-8, and the wide encoding that the file itself states.

    ``encoding`` is None where the file states one byte for each character, which takes no
    conversion at all. ``replaced_at`` holds the offset in ``data`` of each replacement
    character that the decoder itself wrote, so a replacement character the file states
    keeps its place and takes no finding.
    """

    data: bytes
    encoding: str | None
    replaced_at: tuple[int, ...] = ()


def _record_replaced_units(
    narrow: _NarrowText, index: LineIndex, faults: ParseFaults, unit: str
) -> None:
    """One fault for each place where a unit of a wide encoding did not read."""
    encoding = narrow.encoding
    if encoding is None:
        return
    for at in narrow.replaced_at:
        faults.record(_build_replaced_fault(encoding, index.build_place(at), unit))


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
        return _NarrowText(_build_encoded(data.decode(encoding)), encoding)
    except (UnicodeDecodeError, LookupError):
        pass
    replaced = _ReplacedDecode(data, encoding)
    return _NarrowText(replaced.build_bytes(), encoding, tuple(replaced.replaced_at))


class _ReplacedDecode:
    """One pass over a wide file, which writes U+FFFD where a unit does not read.

    The pass holds the offset of each replacement that it wrote. A file states U+FFFD of
    its own now and then, and a search of the output would name that one as a fault too.

    The pass works in blocks, as the UTF-8 repair does, and a unit that straddles the end
    of a block waits for the next block.
    """

    def __init__(self, data: bytes, encoding: str) -> None:
        self._data = data
        self._view = memoryview(data)
        self._decode = _WIDE_DECODERS[encoding]
        self._pieces: list[bytes] = []
        self._written = 0
        self.replaced_at: list[int] = []

    def build_bytes(self) -> bytes:
        cursor = 0
        while cursor < len(self._data):
            cursor = self._read_one_block(cursor)
        return b"".join(self._pieces)

    def _read_one_block(self, cursor: int) -> int:
        end = cursor + _BLOCK_BYTES
        final = end >= len(self._data)
        try:
            text, consumed = self._decode(self._view[cursor:end], "strict", final)
        except UnicodeDecodeError as fault:
            self._add_piece(self._read_kept(cursor, cursor + fault.start))
            self.replaced_at.append(self._written)
            self._add_piece(_REPLACEMENT_CHARACTER)
            return cursor + fault.end
        self._add_piece(_build_encoded(text) if cursor == 0 else text.encode("utf-8"))
        # A block of one incomplete unit reads nothing, and the next pass must not read the
        # same bytes again.
        return cursor + consumed if consumed else len(self._data)

    def _read_kept(self, cursor: int, end: int) -> bytes:
        """The bytes before the unit that did not read, as UTF-8."""
        text, _ = self._decode(self._view[cursor:end], "strict", True)
        return _build_encoded(text) if cursor == 0 else text.encode("utf-8")

    def _add_piece(self, piece: bytes) -> None:
        self._pieces.append(piece)
        self._written += len(piece)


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
        if _is_wide_start(pattern, head) and _is_wide_sample(data, pattern):
            return encoding
    return None


def _is_wide_start(pattern: tuple[bool | None, ...], head: tuple[int, ...]) -> bool:
    return all(
        wanted is None or wanted == (byte == 0) for wanted, byte in zip(pattern, head, strict=True)
    )


def _is_wide_sample(data: bytes, pattern: tuple[bool | None, ...]) -> bool:
    """True where almost every window of a sample states a NUL where the pattern does.

    A narrow file whose first fields hold one character each opens with the NUL places of a
    wide file, and reading such a file as a wide one reads its delimiters and its line ends
    as text. One window of a wide file holds a character the encoding states in more than
    one byte, so the sample allows a few windows that do not match.
    """
    width = len(pattern)
    places = [at for at, wanted in enumerate(pattern) if wanted is True]
    sampled = min(len(data), _SAMPLED_BYTES)
    windows = [data[at : at + width] for at in range(0, sampled, width)]
    if not windows:
        return False
    matching = sum(1 for window in windows if _is_matching_window(window, places))
    return matching >= len(windows) * _MATCHING_SHARE


def _is_matching_window(window: bytes, places: list[int]) -> bool:
    """Whether the window states a NUL at each place of the pattern that it reaches.

    The last window of a short file can be narrower than the pattern, because a file of
    single bytes states a byte count that the width does not divide. A short narrow file
    whose first fields hold one character each would otherwise state one whole window alone,
    and that window states the NUL places of a wide file.
    """
    return all(window[place] == 0 for place in places if place < len(window))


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
