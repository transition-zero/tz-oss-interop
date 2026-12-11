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
``"8.0"MW``. The standard library reads such a field as the text it holds, so a file that
states one is written again with every field quoted as the rules state.
"""

from __future__ import annotations

import csv
import io
import re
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
_QUOTE = b'"'

# A quote inside a field, which the rules of CSV allow only as a doubled pair, as the
# bytes of 8.0"MW hold.
_FAULTY_QUOTE = re.compile(rb'(?<=[^,\r\n"])"(?=[^,\r\n"])')

# What one block keeps of the block before it, so a faulty quote on the boundary of two
# blocks still matches a pattern that reads the byte on each side of it.
_CARRY_BYTES = 2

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


class _QuoteFault(NamedTuple):
    """Where a quote of a CSV sits that the rules of the format do not allow.

    ``is_closed`` is false where the file states an odd number of quotes, which means the
    last of them opens a field that no quote closes.
    """

    line: int
    is_closed: bool


class _Rows(Protocol):
    """The rows of a CSV as the standard library reads them, and the line each row ends on."""

    line_num: int

    def __iter__(self) -> Iterator[list[str]]: ...


class _CopyReport(NamedTuple):
    """What a streaming copy of one CSV found in its bytes.

    ``quote_fault`` is the first quote that the rules of CSV forbid, or None where the file
    states none.
    """

    has_forbidden_byte: bool
    quote_fault: _QuoteFault | None


def read_csv_tolerantly(content: bytes, faults: ParseFaults) -> pl.DataFrame:
    """Read a CSV held in memory, with every byte-level fault repaired and each row named.

    The schema is inferred from the whole content for the same reason as
    ``scan_csv_tolerantly``: a column of a result file can look like an integer for its
    first rows and turn fractional later.
    """
    repaired = repair_text_bytes(content, faults, CSV_RECORD).data
    record_ragged_rows_of_bytes(repaired, faults)
    if _find_header(_build_rows(repaired)) is None:
        raise UserInputError(f"{faults.file_name} states no row that this reader can read")
    readable = _build_readable_bytes(repaired, faults)
    return pl.read_csv(io.BytesIO(readable), infer_schema_length=None, truncate_ragged_lines=True)


def _build_readable_bytes(content: bytes, faults: ParseFaults) -> bytes:
    """The same rows, quoted as the rules state, where one field of them holds a bare quote."""
    scan = _QuoteScan()
    scan.add_block(content)
    fault = scan.find_fault()
    if fault is None:
        return content
    faults.record(_build_quote_fault(fault))
    target = io.StringIO(newline="")
    csv.writer(target, delimiter=_DELIMITER).writerows(_build_rows(content))
    return target.getvalue().encode()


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
    if report.quote_fault is not None:
        _write_canonical_csv(target, faults, report.quote_fault)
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
    quotes = _QuoteScan()
    with open(target, "wb") as scratch:
        while block := source.read(_BLOCK_BYTES):
            has_forbidden_byte = has_forbidden_byte or _has_forbidden_byte(block)
            quotes.add_block(block)
            scratch.write(block)
    return _CopyReport(has_forbidden_byte, quotes.find_fault())


class _QuoteScan:
    """Where the first quote that the rules of CSV forbid sits, over a file read in blocks.

    A field whose quote never closes leaves the file with an odd number of quotes, and the
    pattern alone would not find it, so the count answers that case.
    """

    def __init__(self) -> None:
        self._carry = b""
        self._lines = 0
        self._quotes = 0
        self._faulty_line: int | None = None
        self._last_quote_line = 1

    def find_fault(self) -> _QuoteFault | None:
        """The quote that the rules of the format do not allow, or None where there is none."""
        if self._faulty_line is not None:
            return _QuoteFault(line=self._faulty_line, is_closed=True)
        if self._quotes % 2 == 1:
            return _QuoteFault(line=self._last_quote_line, is_closed=False)
        return None

    def add_block(self, block: bytes) -> None:
        """Count the lines and the quotes of one block, and keep the faulty quotes of it."""
        self._find_faulty_quote(block)
        self._find_last_quote(block)
        self._lines += block.count(b"\n")
        self._quotes += block.count(_QUOTE)
        self._carry = (self._carry + block)[-_CARRY_BYTES:]

    def _find_faulty_quote(self, block: bytes) -> None:
        if self._faulty_line is not None:
            return
        match = _FAULTY_QUOTE.search(self._carry + block)
        if match is None:
            return
        at = max(match.start() - len(self._carry), 0)
        self._faulty_line = self._build_line(block, at)

    def _find_last_quote(self, block: bytes) -> None:
        at = block.rfind(_QUOTE)
        if at != -1:
            self._last_quote_line = self._build_line(block, at)

    def _build_line(self, block: bytes, at: int) -> int:
        """The line of one offset of this block, counted from the blocks before it."""
        return self._lines + block.count(b"\n", 0, at) + 1


def _write_canonical_csv(path: Path, faults: ParseFaults, fault: _QuoteFault) -> None:
    """Write the file again with every field quoted as the rules of CSV state.

    The standard library reads a field holding a quote the rules forbid as the text that
    the field holds, and Polars refuses the whole file over it from inside a later step.
    """
    scratch = path.with_name(f"{path.name}.canonical")
    limit = csv.field_size_limit(_FIELD_LIMIT)
    try:
        _copy_rows(path, scratch)
    finally:
        csv.field_size_limit(limit)
    scratch.replace(path)
    faults.record(_build_quote_fault(fault))


def _copy_rows(path: Path, target: Path) -> None:
    """Read every row of the file and write it again, one row at a time."""
    with (
        open(path, encoding="utf-8", errors="replace", newline="") as source,
        open(target, "w", encoding="utf-8", newline="") as scratch,
    ):
        csv.writer(scratch, delimiter=_DELIMITER).writerows(
            csv.reader(source, delimiter=_DELIMITER)
        )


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


def _build_quote_fault(fault: _QuoteFault) -> ParseFault:
    return ParseFault(
        place=f"line {fault.line}",
        character='"',
        reason=_build_quote_reason(fault),
        outcome="every field of the file is written again, quoted as the rules state",
        kind=FaultKind.REPAIRED,
        unit=CSV_RECORD,
    )


def _build_quote_reason(fault: _QuoteFault) -> str:
    if fault.is_closed:
        return "a field holds a quote where the rules of the format allow none"
    return "a quote opens a field that no quote of the file closes"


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
