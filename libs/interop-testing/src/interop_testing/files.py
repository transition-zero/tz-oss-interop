"""Readers shared by the file and document assertions.

Framework step modules build their own assertions on these, so a project that
needs a check the published vocabulary does not cover can do the same.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def build_place_of_byte(path: str | Path, byte: int) -> str:
    """Where the file states that byte, written as a reader of the file names the place.

    The column counts characters and not bytes, because an editor counts characters. A
    scenario states the place this way rather than a number of its own, so a reader that
    made the place up cannot pass.
    """
    data = Path(path).read_bytes()
    needle = bytes([byte])
    assert data.count(needle) == 1, (
        f"expected {path} to state the byte {byte:#04x} once, got {data.count(needle)} times"
    )
    return _build_place(data, data.index(needle))


_LINE_END = re.compile(rb"\r\n|\n|\r")


def _build_character_count(data: bytes) -> int:
    """The characters the bytes state, counting each byte that starts no sequence as one.

    A reader repairs such a byte into the one character that cp1252 states for it, so a
    sequence that stops half way states one character for each of its bytes.
    """
    count = 0
    cursor = 0
    while cursor < len(data):
        try:
            text = data[cursor:].decode("utf-8")
        except UnicodeDecodeError as fault:
            count += len(data[cursor : cursor + fault.start].decode("utf-8")) + 1
            cursor += fault.start + 1
            continue
        count += len(text)
        break
    return count


def _build_place(data: bytes, at: int) -> str:
    """The place of the byte at ``at``, counting a line end of any of the three forms."""
    ends = [end.end() for end in _LINE_END.finditer(data, 0, at)]
    start = ends[-1] if ends else 0
    column = _build_character_count(data[start:at])
    return f"line {len(ends) + 1}, column {column}"


def read_json(path: str | Path) -> Any:
    """Parse a JSON file, failing with the path in the message if it is not there."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def navigate_json(data: Any, key_path: str, context: str) -> Any:
    """Navigate a dot-separated path through nested dicts/lists.

    `context` names the document in assertion messages, so a failure says which
    file (and which component within it) the missing key was expected in.
    """
    actual = data
    segments = key_path.split(".")
    for i, segment in enumerate(segments):
        current = ".".join(segments[:i]) or "<root>"
        if isinstance(actual, list):
            assert segment.isdigit(), (
                f"expected numeric index for list at {current!r} in {context}, got {segment!r}"
            )
            actual = actual[int(segment)]
        elif isinstance(actual, dict):
            assert segment in actual, (
                f"expected key {segment!r} at {current!r} in {context}, got keys {list(actual)!r}"
            )
            actual = actual[segment]
        else:
            raise AssertionError(
                f"expected dict or list at {current!r} in {context}, "
                f"got {type(actual).__name__}: {actual!r}"
            )
    return actual
