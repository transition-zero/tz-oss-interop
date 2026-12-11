"""Read a JSON input, with the faults that belong to its bytes repaired first.

A control character and a byte of cp1252 are both faults of one byte, so this reader
repairs each one, records it and reads the document whole.

A JSON document states no record boundary that a reader can start again on, so a fault in
the structure costs the whole document and this reader raises. The message states the
file, the line, the column and the character that sits there, so a user who cannot share
the file can still find the fault.
"""

from __future__ import annotations

import json
from typing import IO, Any

from interop.plugins.shared.parse_faults import FaultKind, ParseFault, ParseFaults
from interop.plugins.shared.text_repair import RepairedText, repair_text_bytes
from interop.ports.errors import UserInputError

# A JSON fault costs the whole document, so the document is the unit that a finding names.
JSON_DOCUMENT = "document"

# What the standard library says where a string holds a character that JSON states with an
# escape. The tab, the newline and the carriage return are the ones a model tool writes,
# and an XML may hold all three, so the repair of the bytes leaves them alone.
_CONTROL_CHARACTER_FAULT = "Invalid control character"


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
    faults.record(_build_control_fault(repaired, error))
    try:
        return json.loads(repaired.data, strict=False)
    except ValueError as second:
        raise UserInputError(
            f"{faults.file_name} states no JSON that this reader can read: {second}"
        ) from second


def _build_fault_message(
    repaired: RepairedText, file_name: str, error: json.JSONDecodeError
) -> str:
    place = _build_place(repaired, error)
    return (
        f"{file_name} states no JSON at {place}: {error.msg}. "
        f"The character there is {_build_character(error)}."
    )


def _build_control_fault(repaired: RepairedText, error: json.JSONDecodeError) -> ParseFault:
    return ParseFault(
        place=_build_place(repaired, error),
        character=_build_character(error),
        reason="a control character sits inside a string, which the rules of JSON forbid",
        outcome="each control character of a string is read as the character itself",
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
