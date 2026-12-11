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
"""

from __future__ import annotations

import codecs
from collections.abc import Iterator

from interop.plugins.shared.parse_faults import (
    FaultKind,
    LineIndex,
    ParseFault,
    ParseFaults,
    Place,
)

# XML 1.0 allows the tab, the newline and the carriage return, and no other control character.
_ALLOWED_CONTROL_BYTES = (0x09, 0x0A, 0x0D)
_FORBIDDEN_CONTROL_BYTES = bytes(byte for byte in range(0x20) if byte not in _ALLOWED_CONTROL_BYTES)
_TO_SPACES = bytes.maketrans(_FORBIDDEN_CONTROL_BYTES, b" " * len(_FORBIDDEN_CONTROL_BYTES))

_REPLACEMENT_CHARACTER = "�".encode()

# The encoding a model tool writes while its declaration states UTF-8. Reading the byte this
# way recovers the character the author typed, where dropping it loses a letter of a name.
_FALLBACK_ENCODING = "cp1252"

# Each fault costs one decode of the block that holds it, so the block bounds that cost: a
# file holding thousands of faults would otherwise decode its whole remainder once per fault.
_BLOCK_BYTES = 1 << 16


def repair_text_bytes(data: bytes, faults: ParseFaults, unit: str) -> bytes:
    """The same bytes, with every byte-level fault corrected and recorded.

    ``unit`` is the format's own word for the record a fault sits in, which the finding
    names, such as ``t_object`` for a PLEXOS XML.
    """
    index = LineIndex(data)
    repaired = _repair_control_bytes(data, index, faults, unit)
    return _repair_encoding(repaired, index, faults, unit)


def _repair_control_bytes(data: bytes, index: LineIndex, faults: ParseFaults, unit: str) -> bytes:
    """Every control character the rules forbid, as a space."""
    repaired = data.translate(_TO_SPACES)
    if repaired != data:
        # Sorted, because the search runs one byte value at a time and a reader of the
        # report expects the faults of a file in the order the file states them.
        for at in sorted(_find_control_bytes(data)):
            faults.record(_build_control_fault(data[at], index.build_place(at), unit))
    return repaired


def _find_control_bytes(data: bytes) -> Iterator[int]:
    """Every offset holding a control character the rules forbid, one value at a time."""
    for byte in _FORBIDDEN_CONTROL_BYTES:
        at = data.find(bytes([byte]))
        while at != -1:
            yield at
            at = data.find(bytes([byte]), at + 1)


def _build_control_fault(byte: int, place: Place, unit: str) -> ParseFault:
    return ParseFault(
        place=place.stated,
        character=f"U+{byte:04X}",
        reason=f"the control character U+{byte:04X} is one the rules of the format forbid",
        outcome="a space stands in its place",
        kind=FaultKind.REPAIRED,
        unit=unit,
    )


def _repair_encoding(data: bytes, index: LineIndex, faults: ParseFaults, unit: str) -> bytes:
    """Every byte that starts no valid UTF-8 sequence, read as cp1252 instead."""
    return _EncodingRepair(data, index, faults, unit).build_bytes()


class _EncodingRepair:
    """One pass over the bytes, replacing each byte that starts no valid UTF-8 sequence.

    The pass works in blocks. A fault costs one decode of the block that holds it, so a
    file holding thousands of faults stays linear in the size of the file.
    """

    def __init__(self, data: bytes, index: LineIndex, faults: ParseFaults, unit: str) -> None:
        self._data = data
        self._view = memoryview(data)
        self._index = index
        self._faults = faults
        self._unit = unit
        self._pieces: list[bytes] = []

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
            self._pieces.append(self._data[cursor:at])
            self._pieces.append(self._convert_byte(at))
            return at + 1
        self._pieces.append(self._data[cursor : cursor + consumed])
        return cursor + consumed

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
