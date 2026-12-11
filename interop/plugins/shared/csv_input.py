"""Read a CSV a model points at, whatever its rows hold.

Polars refuses a file whose row states more fields than its header, with a message that
names neither the file nor the row. The scan is lazy, so that message comes out of a step
or a sink rather than out of the source that read the file.

So a source scans tolerantly, which keeps every row, and names the rows that are wrong
itself. Finding them exactly needs a quote-aware pass over the file, which is too slow to
run over every trace file of a real model. A cheap question comes first: it counts
the delimiters and the lines of the whole file in blocks, and only a file that answers yes
pays for the exact pass.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import IO

import polars as pl

from interop.plugins.shared.parse_faults import FaultKind, ParseFault, ParseFaults

# What one record of a CSV is, in the file's own terms.
CSV_RECORD = "row"

_BLOCK_BYTES = 1 << 20
_DELIMITER = ","
_DELIMITER_BYTE = b","
_NEWLINE = b"\n"


def scan_csv_tolerantly(path: Path) -> pl.LazyFrame:
    """Scan a CSV, keeping a row that states more fields than its header.

    The schema is inferred from the whole file: a profile column often looks like an
    integer for its first rows and turns fractional later, which a bounded inference
    window mistypes.
    """
    return pl.scan_csv(path, infer_schema_length=None, truncate_ragged_lines=True)


def read_csv_tolerantly(content: bytes) -> pl.DataFrame:
    """Read a CSV held in memory, keeping a row that states more fields than its header.

    The schema is inferred from the whole content for the same reason as
    ``scan_csv_tolerantly``: a column of a result file can look like an integer for its
    first rows and turn fractional later.
    """
    return pl.read_csv(io.BytesIO(content), infer_schema_length=None, truncate_ragged_lines=True)


def record_ragged_rows_of_file(path: Path, faults: ParseFaults) -> None:
    """Record one fault for each row of the file that states more fields than its header."""
    if not _can_hold_a_ragged_row(path):
        return
    with open(path, encoding="utf-8", errors="replace", newline="") as handle:
        _record_ragged_lines(handle, faults)


def record_ragged_rows_of_bytes(content: bytes, faults: ParseFaults) -> None:
    """Record one fault for each ragged row of a CSV that is already in memory.

    The bytes are in memory, so the cheap question that the file reader asks first buys
    nothing here: this pass reads what is already read.
    """
    text = content.decode("utf-8", errors="replace")
    _record_ragged_lines(io.StringIO(text, newline=""), faults)


def _can_hold_a_ragged_row(path: Path) -> bool:
    """Whether the file may hold a row of the wrong width, counted in blocks.

    A file whose delimiters divide evenly by its lines holds no ragged row. One whose
    delimiters do not may hold a ragged row, or may hold a delimiter inside a quoted
    field, which only the quote-aware pass tells apart.
    """
    with open(path, "rb") as handle:
        header = handle.readline()
        if not header:
            return False
        expected = header.count(_DELIMITER_BYTE)
        lines, delimiters = _count_rest(handle)
    return delimiters != expected * lines


def _record_ragged_lines(handle: IO[str], faults: ParseFaults) -> None:
    """One fault for each row of an open file that states more fields than its header."""
    rows = csv.reader(handle, delimiter=_DELIMITER)
    header = next(rows, None)
    if header is None:
        return
    for line, row in enumerate(rows, start=2):
        if len(row) > len(header):
            faults.record(_build_ragged_fault(line))


def _build_ragged_fault(line: int) -> ParseFault:
    return ParseFault(
        place=f"line {line}",
        character=_DELIMITER,
        reason="the row states more fields than the header of the file names",
        outcome="the row keeps the fields the header names and loses the rest",
        kind=FaultKind.REPAIRED,
        unit=CSV_RECORD,
    )


def _count_rest(handle: IO[bytes]) -> tuple[int, int]:
    """The count of lines and of delimiters in the rest of an open file.

    A file whose last line ends with no newline still states that line, so it counts.
    """
    lines = 0
    delimiters = 0
    ends_a_line = True
    while True:
        block = handle.read(_BLOCK_BYTES)
        if not block:
            return lines + (0 if ends_a_line else 1), delimiters
        lines += block.count(_NEWLINE)
        delimiters += block.count(_DELIMITER_BYTE)
        ends_a_line = block.endswith(_NEWLINE)
