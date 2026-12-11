"""Read a CSV a model points at, whatever its rows hold.

Polars refuses a file whose row states more fields than its header, with a message that
names neither the file nor the row. The scan is lazy, so that message comes out of a step
or a sink rather than out of the source that read the file.

So a source reads tolerantly, which keeps every row, and names the rows that are wrong
itself. Naming them exactly needs a quote-aware pass over the file, which costs about one
second for each hundred megabytes, so every reader here pays for it: a test that only
counted the delimiters of the whole file would answer "no ragged row" for a file that
holds a long row and a short one.

A byte of cp1252 in a cell is the same fault as one in an XML, and Polars refuses the
whole file over it, so these readers repair the bytes first.

Polars also refuses a field that holds a quote where the rules of CSV allow none, such as
``"8.0"MW``, so a reader here writes that one line again with each field of it quoted as
the rules state. A field of a model's CSV holds no line end, so a quote that its own line
does not close is a fault of that line and not the start of a field that runs on. Reading
it the other way would lose every row up to the next quote in the file.
"""

from __future__ import annotations

import csv
import io
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import IO, NamedTuple, Protocol

import polars as pl

from interop.plugins.shared.parse_faults import FaultKind, ParseFault, ParseFaults
from interop.plugins.shared.text_repair import repair_text_bytes
from interop.ports.errors import UserInputError

# What one record of a CSV is, in the file's own terms.
CSV_RECORD = "row"

_BLOCK_BYTES = 1 << 20
_DELIMITER = ","
_QUOTE = '"'
_QUOTE_BYTE = b'"'

# How a line of a CSV ends, all three ways, so a repair writes the line end that it read.
_LINE_ENDS = ("\r\n", "\n", "\r")

# The two faults a quote of one line can be, as the report of a fault states them.
_QUOTE_INSIDE_FIELD = "a field holds a quote where the rules of the format allow none"
_QUOTE_NOT_CLOSED = "a quote opens a field that the row does not close"

# A field of a trace can hold a whole profile, and the standard library refuses a field of
# more than 131072 characters, so the pass that names the rows of a file reads any length.
_FIELD_LIMIT = sys.maxsize

# Every control character a repair would replace, so one C-level test over a block says
# whether the block holds a fault at all.
_FORBIDDEN_CONTROL_BYTES = bytes(byte for byte in range(0x20) if byte not in (0x09, 0x0A, 0x0D))
_TO_SPACES = bytes.maketrans(_FORBIDDEN_CONTROL_BYTES, b" " * len(_FORBIDDEN_CONTROL_BYTES))


def scan_csv_tolerantly(path: Path) -> pl.LazyFrame:
    """Scan a CSV, keeping a row that states more fields than its header.

    The bytes must already be repaired, which ``write_repaired_csv`` does as it stages the
    file, because a scan is lazy and reports nothing until a later step collects it.

    The schema is inferred from the whole file: a profile column often looks like an
    integer for its first rows and turns fractional later, which a bounded inference
    window mistypes.
    """
    return pl.scan_csv(path, infer_schema_length=None, truncate_ragged_lines=True)


class _LineFields(NamedTuple):
    """What the quotes of one line of a CSV did, and the fields they left.

    ``has_faulty_quote`` states that a quote sits where the rules allow none.
    ``is_closed`` states that each quote which opened a field also closed it.
    """

    fields: list[str]
    has_faulty_quote: bool
    is_closed: bool


class _Rows(Protocol):
    """The rows of a CSV as the standard library reads them, and the line each row ends on."""

    line_num: int

    def __iter__(self) -> Iterator[list[str]]: ...


class _CopyReport(NamedTuple):
    """What a streaming copy of one CSV found in its bytes.

    ``has_quote`` says whether any block holds a quote at all, which is what asks for the
    pass that reads the quotes of each line.
    """

    has_forbidden_byte: bool
    has_quote: bool


def read_csv_tolerantly(content: bytes, faults: ParseFaults) -> pl.DataFrame:
    """Read a CSV held in memory, with every byte-level fault repaired and each row named.

    The schema is inferred from the whole content for the same reason as
    ``scan_csv_tolerantly``: a column of a result file can look like an integer for its
    first rows and turn fractional later.
    """
    repaired = repair_quotes_of_bytes(repair_text_bytes(content, faults, CSV_RECORD).data, faults)
    record_ragged_rows_of_bytes(repaired, faults)
    if _find_header(_build_rows(repaired)) is None:
        raise UserInputError(f"{faults.file_name} states no row that this reader can read")
    return pl.read_csv(io.BytesIO(repaired), infer_schema_length=None, truncate_ragged_lines=True)


def _build_rows(content: bytes) -> _Rows:
    """The rows the content states, read as the standard library reads them."""
    text = content.decode("utf-8", errors="replace")
    return csv.reader(io.StringIO(text, newline=""), delimiter=_DELIMITER)


def write_repaired_csv(source: IO[bytes], target: Path, faults: ParseFaults) -> None:
    """Stage one CSV, with every byte-level fault repaired and every faulty row named.

    The copy runs in blocks, so a file of any size stages in bounded memory. Only a file
    that holds a byte the rules forbid pays for the repair pass after it, and only a file
    that holds a quote the rules forbid is written again.
    """
    report = _write_in_blocks(source, target)
    if report.has_forbidden_byte:
        _repair_in_place(target, faults)
    if report.has_quote:
        repair_quotes_of_file(target, faults)
    record_ragged_rows_of_file(target, faults)


def has_readable_row(path: Path) -> bool:
    """Whether the file states a row, because Polars refuses a file that states none.

    The read stops at the first row that states a field, so a file of any size costs one
    block of it.
    """
    with open(path, encoding="utf-8", errors="replace", newline="") as handle:
        return _find_header(csv.reader(handle, delimiter=_DELIMITER)) is not None


def record_ragged_rows_of_file(path: Path, faults: ParseFaults) -> None:
    """Record one fault for each row of the file that states more fields than its header."""
    with open(path, encoding="utf-8", errors="replace", newline="") as handle:
        _record_ragged_lines(handle, faults)


def record_ragged_rows_of_bytes(content: bytes, faults: ParseFaults) -> None:
    """Record one fault for each ragged row of a CSV that is already in memory."""
    text = content.decode("utf-8", errors="replace")
    _record_ragged_lines(io.StringIO(text, newline=""), faults)


def _write_in_blocks(source: IO[bytes], target: Path) -> _CopyReport:
    """Copy the file in blocks, and say what its bytes hold that the rules of CSV forbid.

    A UTF-8 sequence that straddles two blocks reads as a fault here, which only asks the
    repair pass to look. That pass reads the whole file, so it answers exactly.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    has_forbidden_byte = False
    has_quote = False
    with open(target, "wb") as scratch:
        while block := source.read(_BLOCK_BYTES):
            has_forbidden_byte = has_forbidden_byte or _has_forbidden_byte(block)
            has_quote = has_quote or _QUOTE_BYTE in block
            scratch.write(block)
    return _CopyReport(has_forbidden_byte, has_quote)


def repair_quotes_of_file(path: Path, faults: ParseFaults) -> None:
    """Write the file again with each line whose quotes the rules of CSV forbid repaired.

    Each pass reads one line at a time, so a file of any size repairs in bounded memory. A
    file whose quotes all obey the rules keeps its own bytes and pays for no write.
    """
    if not _has_faulty_line(path):
        return
    scratch = path.with_name(f"{path.name}.quoted")
    with (
        open(path, encoding="utf-8", errors="replace", newline="") as source,
        open(scratch, "w", encoding="utf-8", newline="") as target,
    ):
        _write_repaired_lines(source, target, faults)
    scratch.replace(path)


def repair_quotes_of_bytes(content: bytes, faults: ParseFaults) -> bytes:
    """The same rows, with each line whose quotes the rules of CSV forbid repaired."""
    if _QUOTE_BYTE not in content:
        return content
    source = io.StringIO(content.decode("utf-8", errors="replace"), newline="")
    target = io.StringIO(newline="")
    _write_repaired_lines(source, target, faults)
    return target.getvalue().encode()


def _has_faulty_line(path: Path) -> bool:
    """Whether one line of the file holds a quote that the rules of the format forbid."""
    with open(path, encoding="utf-8", errors="replace", newline="") as source:
        return any(_find_quote_fault(line) is not None for line in source)


def _write_repaired_lines(source: IO[str], target: IO[str], faults: ParseFaults) -> None:
    """Write each line again, and record one fault for each line the repair changed.

    A line whose quotes obey the rules keeps its own bytes, so a field that states "" keeps
    the two quotes that make it the empty string.
    """
    for number, line in enumerate(source, start=1):
        reason = _find_quote_fault(line)
        if reason is None:
            target.write(line)
            continue
        target.write(_build_quoted_line(line))
        faults.record(_build_quote_fault(number, reason))


def _find_quote_fault(line: str) -> str | None:
    """Why the line needs a repair, or None where its quotes obey the rules."""
    fields = _build_fields(_build_line_content(line))
    if fields.has_faulty_quote:
        return _QUOTE_INSIDE_FIELD
    if not fields.is_closed:
        return _QUOTE_NOT_CLOSED
    return None


def _build_quoted_line(line: str) -> str:
    """The line with each field of it quoted as the rules state, and the line end it had."""
    fields = _build_fields(_build_line_content(line)).fields
    target = io.StringIO(newline="")
    csv.writer(target, delimiter=_DELIMITER, lineterminator="").writerow(fields)
    return target.getvalue() + _build_line_end(line)


def _build_line_content(line: str) -> str:
    """The line without the line end that terminates it."""
    return line[: len(line) - len(_build_line_end(line))]


def _build_line_end(line: str) -> str:
    """The line end the line states, which is the empty string on the last line of a file."""
    for end in _LINE_ENDS:
        if line.endswith(end):
            return end
    return ""


def _build_fields(text: str) -> _LineFields:
    """The fields of one line, read as a format whose field holds no line end."""
    reader = _FieldReader()
    for at, character in enumerate(text):
        reader.add_character(character, text[at + 1 : at + 2])
    return reader.build_fields()


class _FieldReader:
    """Reads one line into fields, a character at a time, and keeps what its quotes did.

    The standard library reads a quote that a line does not close as the start of a field
    that runs to the next quote in the file, which costs every row between the two.
    """

    def __init__(self) -> None:
        self._fields: list[str] = []
        self._field: list[str] = []
        self._is_quoted = False
        self._is_escaped = False
        self._has_faulty_quote = False

    def build_fields(self) -> _LineFields:
        """The fields the line states, with the last of them closed."""
        self._fields.append("".join(self._field))
        return _LineFields(self._fields, self._has_faulty_quote, not self._is_quoted)

    def add_character(self, character: str, next_character: str) -> None:
        """Read one character, which ``next_character`` follows in the same line."""
        if self._is_escaped:
            self._is_escaped = False
        elif character == _QUOTE:
            self._add_quote(next_character)
        elif character == _DELIMITER and not self._is_quoted:
            self._add_field()
        else:
            self._field.append(character)

    def _add_field(self) -> None:
        self._fields.append("".join(self._field))
        self._field = []

    def _add_quote(self, next_character: str) -> None:
        """Open a field, close it, keep a doubled quote, or name the quote a fault."""
        if not self._is_quoted and not self._field:
            self._is_quoted = True
        elif self._is_quoted and next_character == _QUOTE:
            self._field.append(_QUOTE)
            self._is_escaped = True
        elif self._is_quoted and next_character in ("", _DELIMITER):
            self._is_quoted = False
        else:
            self._field.append(_QUOTE)
            self._has_faulty_quote = True


def _has_forbidden_byte(block: bytes) -> bool:
    if block.translate(_TO_SPACES) != block:
        return True
    try:
        block.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def _repair_in_place(path: Path, faults: ParseFaults) -> None:
    """Repair the bytes of a staged file, which only runs where one block held a fault."""
    repaired = repair_text_bytes(path.read_bytes(), faults, CSV_RECORD)
    path.write_bytes(repaired.data)


def _record_ragged_lines(handle: IO[str], faults: ParseFaults) -> None:
    """One fault for each row of an open file that states more fields than its header.

    ``line_num`` is the physical line the row ends on, so a quoted field holding a newline
    does not shift every line the report names after it.
    """
    limit = csv.field_size_limit(_FIELD_LIMIT)
    try:
        _record_rows(csv.reader(handle, delimiter=_DELIMITER), faults)
    finally:
        csv.field_size_limit(limit)


def _record_rows(rows: _Rows, faults: ParseFaults) -> None:
    """One fault for each row that states too many fields, and one for a file of no row."""
    header = _find_header(rows)
    if header is None:
        faults.record(_build_no_row_fault())
        return
    try:
        for row in rows:
            if len(row) > len(header):
                faults.record(_build_ragged_fault(rows.line_num))
    except csv.Error as fault:
        faults.record(_build_unread_fault(rows.line_num, fault))


def _find_header(rows: Iterable[list[str]]) -> list[str] | None:
    """The first row that states a field, or None where the file states no such row.

    Polars reads the blank lines before the header as no line at all, so a file that opens
    with one still names its columns on the row after them.
    """
    for row in rows:
        if any(field for field in row):
            return row
    return None


def _build_ragged_fault(line: int) -> ParseFault:
    return ParseFault(
        place=f"line {line}",
        character=_DELIMITER,
        reason="the row states more fields than the header of the file names",
        outcome="the row keeps the fields the header names and loses the rest",
        kind=FaultKind.REPAIRED,
        unit=CSV_RECORD,
    )


def _build_quote_fault(line: int, reason: str) -> ParseFault:
    return ParseFault(
        place=f"line {line}",
        character=_QUOTE,
        reason=reason,
        outcome="the row is written again with each field of it quoted as the rules state",
        kind=FaultKind.REPAIRED,
        unit=CSV_RECORD,
    )


def _build_no_row_fault() -> ParseFault:
    return ParseFault(
        place="line 1",
        character="end of file",
        reason="the file states no row at all",
        outcome="the file gives no value, and what reads it carries on without one",
        kind=FaultKind.SKIPPED,
        unit=CSV_RECORD,
    )


def _build_unread_fault(line: int, fault: csv.Error) -> ParseFault:
    return ParseFault(
        place=f"line {line}",
        character=_DELIMITER,
        reason=f"the rows of the file do not read to the end ({fault})",
        outcome="the rows after it are not named, and each keeps the fields the header names",
        kind=FaultKind.SKIPPED,
        unit=CSV_RECORD,
    )
