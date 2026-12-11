"""Read a JSON input, with the faults that belong to its bytes repaired first.

A control character and a byte of cp1252 are both faults of one byte, so this reader
repairs each one, records it and reads the document whole.

A JSON document states no record boundary that a reader can start again on, so a fault in
the structure costs the whole document and this reader raises. The message states the
file, the line, the column and the character that sits there, so a user who cannot share
the file can still find the fault.
"""

from __future__ import annotations

import bisect
import json
import re
from collections.abc import Iterator
from typing import IO, Any

from interop.plugins.shared.parse_faults import FaultKind, ParseFault, ParseFaults
from interop.plugins.shared.text_repair import (
    RepairedText,
    list_byte_offsets,
    repair_text_bytes,
)
from interop.ports.errors import UserInputError

# A JSON fault costs the whole document, so the document is the unit that a finding names.
JSON_DOCUMENT = "document"

# What the standard library says where a string holds a character that JSON states with an
# escape. The tab, the newline and the carriage return are the ones a model tool writes,
# and an XML may hold all three, so the repair of the bytes leaves them alone.
_CONTROL_CHARACTER_FAULT = "Invalid control character"

# The three control characters a model tool writes inside a string. The repair of the bytes
# leaves all three, because an XML states them as they are.
_STRING_CONTROL_BYTES = b"\t\n\r"

# A quote that opens or closes a string, which is one that no backslash escapes.
_UNESCAPED_QUOTE = re.compile(rb'(?<!\\)(?:\\\\)*"')


def read_json_object(stream: IO[bytes], faults: ParseFaults) -> Any:
    """The value a JSON document states, with every byte-level fault repaired and recorded."""
    repaired = repair_text_bytes(stream.read(), faults, JSON_DOCUMENT)
    value = _parse_json(repaired, faults)
    faults.warn()
    return value


def _parse_json(repaired: RepairedText, faults: ParseFaults) -> Any:
    try:
        return json.loads(repaired.data)
    except json.JSONDecodeError as error:
        return _parse_json_leniently(repaired, faults, error)
    except RecursionError as error:
        raise UserInputError(
            f"{faults.file_name} states JSON that nests deeper than this reader reads"
        ) from error
    except ValueError as error:
        # A number of thousands of digits, which the standard library refuses to read.
        raise UserInputError(
            f"{faults.file_name} states no JSON that this reader can read: {error}"
        ) from error


def _parse_json_leniently(
    repaired: RepairedText, faults: ParseFaults, error: json.JSONDecodeError
) -> Any:
    """The document read again, where the only fault is a control character in a string.

    Such a character is a fault of one byte, as it is in an XML, so the document still
    gives every value that it states.
    """
    if _CONTROL_CHARACTER_FAULT not in error.msg:
        raise UserInputError(_build_fault_message(repaired, faults.file_name, error)) from error
    _record_control_characters(repaired, faults)
    try:
        return json.loads(repaired.data, strict=False)
    except json.JSONDecodeError as second:
        raise UserInputError(_build_fault_message(repaired, faults.file_name, second)) from second
    except ValueError as second:
        raise UserInputError(
            f"{faults.file_name} states no JSON that this reader can read: {second}"
        ) from second


def _record_control_characters(repaired: RepairedText, faults: ParseFaults) -> None:
    """One fault for each control character that sits inside a string of the document.

    The standard library names the first one alone, and a model tool that writes one writes
    one for each name a user pasted, so the report would name a place and leave out the rest.
    """
    for at in _find_string_control_bytes(repaired.data):
        faults.record(_build_control_fault(repaired, at))


def _find_string_control_bytes(data: bytes) -> Iterator[int]:
    """Each offset of a control character that sits inside a string and not between two.

    A document states a newline between two values and the rules allow it there, so what
    makes one a fault is the string around it. An odd number of quotes before the character
    is what states that.
    """
    quotes = [match.end() for match in _UNESCAPED_QUOTE.finditer(data)]
    for at in list_byte_offsets(data, _STRING_CONTROL_BYTES):
        if bisect.bisect_right(quotes, at) % 2 == 1:
            yield at


def _build_fault_message(
    repaired: RepairedText, file_name: str, error: json.JSONDecodeError
) -> str:
    place = _build_place(repaired, error)
    return (
        f"{file_name} states no JSON at {place}: {error.msg}. "
        f"The character there is {_build_character(error)}."
    )


def _build_control_fault(repaired: RepairedText, at: int) -> ParseFault:
    return ParseFault(
        place=repaired.origin.build_place(at).stated,
        character=f"U+{repaired.data[at]:04X}",
        reason="a control character sits inside a string, which the rules of JSON forbid",
        outcome="it is read as the character itself",
        kind=FaultKind.REPAIRED,
        unit=JSON_DOCUMENT,
    )


def _build_place(repaired: RepairedText, error: json.JSONDecodeError) -> str:
    """Where the fault sits in the file, which the repair of the bytes may have moved."""
    at = len(error.doc[: error.pos].encode())
    return repaired.origin.build_place(at).stated


def _build_character(error: json.JSONDecodeError) -> str:
    if error.pos >= len(error.doc):
        return "the end of the document"
    return f"U+{ord(error.doc[error.pos]):04X}"
