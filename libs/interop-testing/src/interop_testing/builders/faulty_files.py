"""Put one fault into a file a builder already wrote.

A model tool writes a file that no parser has read since, so a real input holds faults a
builder never makes on purpose: a control character in a name, a byte of cp1252 under a
UTF-8 declaration, an ``&`` that starts no entity reference, a tag that closes the wrong
element, a record that states no end tag, a file that stops in the middle of a record, a
blank line before the declaration, and a row of a CSV holding more fields than its header.

A test states the fault against a file that is already correct, so the scenario reads as
the model it means with one thing wrong, and the expected output is the rest of that model.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

# The escape character. Any control character other than a tab, a newline or a carriage
# return gives the same fault, and this one is the one a spreadsheet paste leaves behind.
CONTROL_CHARACTER = 0x1B

# "é" in cp1252. A model tool writes this byte while its XML declaration states UTF-8.
INVALID_UTF8_BYTE = 0xE9

# A tab. XML allows one anywhere and JSON forbids one inside a string, so the repair of the
# bytes leaves it alone and only a JSON reader has anything to do about it.
RAW_TAB = 0x09


class FileFault(StrEnum):
    """The faults a real input holds, named as a scenario says them."""

    CONTROL_CHARACTER = "a control character"
    INVALID_UTF8_BYTE = "a byte of cp1252"
    BARE_AMPERSAND = "an unescaped ampersand"
    MISMATCHED_TAG = "a mismatched tag"
    UNCLOSED_RECORD = "a record that never closes"
    RAW_TAB = "a raw tab"
    RAGGED_ROW = "a row of too many fields"


def write_fault_into_file(path: Path, fault: FileFault, inside: str) -> None:
    """Write the file again with ``fault`` put at the first occurrence of ``inside``.

    ``inside`` is text the file already holds, such as the first part of the name of one
    object, so a scenario names the component the fault lands on rather than a byte offset.
    The fault goes in just after that text, so a name of "Gas" inside a generator called
    "GasOil" gives "Gas & Oil" once the reader repairs it.
    """
    data = path.read_bytes()
    at = _require_occurrence(data, inside, path)
    path.write_bytes(_WRITERS[fault](data, at, len(inside.encode())))


def write_blank_first_line(path: Path) -> None:
    """Write the file again with a blank line before everything it states.

    An XML declaration must start the file, so this one blank line is a fault in the
    prologue: it sits before any record, which is where a reader has the least to go on.
    """
    path.write_bytes(b"\n" + path.read_bytes())


def truncate_file_inside(path: Path, inside: str) -> None:
    """Write the file again, stopping in the middle of the first occurrence of ``inside``."""
    data = path.read_bytes()
    at = _require_occurrence(data, inside, path)
    path.write_bytes(data[: at + 1])


def _require_occurrence(data: bytes, inside: str, path: Path) -> int:
    at = data.find(inside.encode())
    if at == -1:
        raise AssertionError(f"{path} holds no {inside!r}, so no fault can be put inside it")
    return at


def _write_control_character(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, bytes([CONTROL_CHARACTER]))


def _write_invalid_utf8_byte(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, bytes([INVALID_UTF8_BYTE]))


def _write_raw_tab(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, bytes([RAW_TAB]))


def _write_bare_ampersand(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, b" & ")


def _build_inserted(data: bytes, at: int, fault: bytes) -> bytes:
    return data[:at] + fault + data[at:]


def _write_mismatched_tag(data: bytes, at: int, width: int) -> bytes:
    """Close an element the document never opened, just after the named text."""
    return _build_inserted(data, at + width, b"</never_opened>")


def _write_unclosed_record(data: bytes, at: int, width: int) -> bytes:
    """Take out the next end tag after the named text, so its element never closes."""
    start = data.find(b"</", at + width)
    end = data.find(b">", start)
    return data[:start] + data[end + 1 :]


def _write_ragged_row(data: bytes, at: int, width: int) -> bytes:
    """Add two fields to the end of the line that holds the named text."""
    end = data.find(b"\n", at)
    end = len(data) if end == -1 else end
    return data[:end] + b",91.0,92.0" + data[end:]


_WRITERS = {
    FileFault.CONTROL_CHARACTER: _write_control_character,
    FileFault.INVALID_UTF8_BYTE: _write_invalid_utf8_byte,
    FileFault.RAW_TAB: _write_raw_tab,
    FileFault.BARE_AMPERSAND: _write_bare_ampersand,
    FileFault.MISMATCHED_TAG: _write_mismatched_tag,
    FileFault.UNCLOSED_RECORD: _write_unclosed_record,
    FileFault.RAGGED_ROW: _write_ragged_row,
}
