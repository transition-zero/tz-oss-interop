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
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import IO

import polars as pl

from interop.plugins.shared.parse_faults import FaultKind, ParseFault, ParseFaults
from interop.plugins.shared.text_repair import repair_text_bytes

# What one record of a CSV is, in the file's own terms.
CSV_RECORD = "row"

_BLOCK_BYTES = 1 << 20
_DELIMITER = ","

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


def read_csv_tolerantly(content: bytes, faults: ParseFaults) -> pl.DataFrame:
    """Read a CSV held in memory, with every byte-level fault repaired and each row named.

    The schema is inferred from the whole content for the same reason as
    ``scan_csv_tolerantly``: a column of a result file can look like an integer for its
    first rows and turn fractional later.
    """
    repaired = repair_text_bytes(content, faults, CSV_RECORD).data
    record_ragged_rows_of_bytes(repaired, faults)
    return pl.read_csv(io.BytesIO(repaired), infer_schema_length=None, truncate_ragged_lines=True)


def write_repaired_csv(source: IO[bytes], target: Path, faults: ParseFaults) -> None:
    """Stage one CSV, with every byte-level fault repaired and every ragged row named.

    The copy runs in blocks, so a file of any size stages in bounded memory. Only a file
    that holds a byte the rules forbid pays for the repair pass after it.
    """
    if _write_in_blocks(source, target):
        _repair_in_place(target, faults)
    record_ragged_rows_of_file(target, faults)


def record_ragged_rows_of_file(path: Path, faults: ParseFaults) -> None:
    """Record one fault for each row of the file that states more fields than its header."""
    with open(path, encoding="utf-8", errors="replace", newline="") as handle:
        _record_ragged_lines(handle, faults)


def record_ragged_rows_of_bytes(content: bytes, faults: ParseFaults) -> None:
    """Record one fault for each ragged row of a CSV that is already in memory."""
    text = content.decode("utf-8", errors="replace")
    _record_ragged_lines(io.StringIO(text, newline=""), faults)


def _write_in_blocks(source: IO[bytes], target: Path) -> bool:
    """Copy the file in blocks, and say whether any block holds a byte the rules forbid.

    A UTF-8 sequence that straddles two blocks reads as a fault here, which only asks the
    repair pass to look. That pass reads the whole file, so it answers exactly.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    holds_a_fault = False
    with open(target, "wb") as scratch:
        while block := source.read(_BLOCK_BYTES):
            holds_a_fault = holds_a_fault or _holds_a_forbidden_byte(block)
            scratch.write(block)
    return holds_a_fault


def _holds_a_forbidden_byte(block: bytes) -> bool:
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
    rows = csv.reader(handle, delimiter=_DELIMITER)
    header = next(rows, None)
    if header is None:
        return
    try:
        for row in rows:
            if len(row) > len(header):
                faults.record(_build_ragged_fault(rows.line_num))
    except csv.Error as fault:
        faults.record(_build_unread_fault(rows.line_num, fault))


def _build_ragged_fault(line: int) -> ParseFault:
    return ParseFault(
        place=f"line {line}",
        character=_DELIMITER,
        reason="the row states more fields than the header of the file names",
        outcome="the row keeps the fields the header names and loses the rest",
        kind=FaultKind.REPAIRED,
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
