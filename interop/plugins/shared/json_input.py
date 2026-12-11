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

from interop.plugins.shared.parse_faults import ParseFaults
from interop.plugins.shared.text_repair import repair_text_bytes
from interop.ports.errors import UserInputError

# A JSON fault costs the whole document, so the document is the unit that a finding names.
JSON_DOCUMENT = "document"


def read_json_object(stream: IO[bytes], faults: ParseFaults) -> Any:
    """The value a JSON document states, with every byte-level fault repaired and recorded."""
    data = repair_text_bytes(stream.read(), faults, JSON_DOCUMENT)
    faults.warn()
    try:
        return json.loads(data)
    except json.JSONDecodeError as error:
        raise UserInputError(_state_fault(error, faults.file_name)) from error


def _state_fault(error: json.JSONDecodeError, file_name: str) -> str:
    return (
        f"{file_name} states no JSON at line {error.lineno}, column {error.colno}: "
        f"{error.msg}. The character there is {_state_character(error)}."
    )


def _state_character(error: json.JSONDecodeError) -> str:
    if error.pos >= len(error.doc):
        return "the end of the document"
    return f"U+{ord(error.doc[error.pos]):04X}"
