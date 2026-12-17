"""Read a CSV a model points at, whatever its rows hold.

Polars refuses a file whose row states more fields than its header, with a message that
names neither the file nor the row. The scan is lazy, so that message comes out of a step
or a sink rather than out of the source that read the file.

So a source reads tolerantly, which keeps every row, and names the rows that are wrong
itself. Naming them exactly needs a quote-aware pass over the file, so every reader here
pays for it: a test that only counted the delimiters of the whole file would answer "no
ragged row" for a file that holds a long row and a short one. The pass reads a line that
states a quote one character at a time, and it reads no character of a line that states
none, which is every line of most files.

A byte of cp1252 in a cell is the same fault as one in an XML, and Polars refuses the
whole file over it, so these readers repair the bytes first.

Polars also refuses a field that holds a quote where the rules of CSV allow none, such as
``"8.0"MW``, so a reader here writes that one line again with each field of it quoted as
the rules state. A quote that opens a field which a later line closes is one row over two
lines, which the rules allow and Polars reads. A quote that no line of the file closes is
a fault of the line that opened it, because every row after it would otherwise travel
inside that one field.

Polars reads no line end in a carriage return that no newline follows, so a file written
that way gives one row that holds the whole file. Such a line end is a fault of its line
too, and the repair writes a newline in its place.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO, NamedTuple, Protocol

import polars as pl

from interop.plugins.shared.parse_faults import FaultKind, ParseFault, ParseFaults
from interop.plugins.shared.text_repair import repair_text_bytes

# What one record of a CSV is, in the file's own terms.
CSV_RECORD = "row"

_BLOCK_BYTES = 1 << 20
_DELIMITER = ","
_QUOTE = '"'
_BOM = "\ufeff"
_QUOTE_BYTE = b'"'

# How a line of a CSV ends, all three ways, so a repair writes the line end that it read.
_NEWLINE = "\n"
_CARRIAGE_RETURN = "\r"
_CARRIAGE_RETURN_BYTE = b"\r"
_LINE_ENDS = ("\r\n", _NEWLINE, _CARRIAGE_RETURN)

# The faults one line of a CSV can hold, as the report of a fault states them.
_QUOTE_INSIDE_FIELD = "a field holds a quote where the rules of the format allow none"
_QUOTE_NOT_CLOSED = "a quote opens a field that no line of the file closes"
_LINE_END_ALONE = "the row ends with a carriage return alone, which Polars reads as no line end"

# A field of a trace can hold a whole profile, and the standard library refuses a field of
# more than 131072 characters, so the pass that names the rows of a file reads any length.
# The limit fits a C long on every platform, because CPython on 64-bit Windows refuses a
# wider one.
_FIELD_LIMIT = 2**31 - 1

# Every control character a repair would replace, so one C-level test over a block says
# whether the block holds a fault at all.
_FORBIDDEN_CONTROL_BYTES = bytes(byte for byte in range(0x20) if byte not in (0x09, 0x0A, 0x0D))

# The most bytes one UTF-8 sequence states, so the scan knows a sequence a block cut short.
_SEQUENCE_BYTES = 4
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

    ``has_quote`` and ``has_lone_return`` each ask for the pass that reads every line, and
    a block test answers both, so a file that holds neither pays for no such pass.
    """

    has_forbidden_byte: bool
    has_quote: bool
    has_lone_return: bool


def read_csv_tolerantly(content: bytes, faults: ParseFaults) -> pl.DataFrame:
    """Read a CSV held in memory, with every byte-level fault repaired and each row named.

    The schema is inferred from the whole content for the same reason as
    ``scan_csv_tolerantly``: a column of a result file can look like an integer for its
    first rows and turn fractional later. Content that states no row gives a table of no
    column, which the report names, because a file of a model never stops a translation.
    """
    repaired = repair_csv_bytes(content, faults)
    if not _has_readable_row(repaired):
        return pl.DataFrame()
    return pl.read_csv(io.BytesIO(repaired), infer_schema_length=None, truncate_ragged_lines=True)


def repair_csv_bytes(content: bytes, faults: ParseFaults) -> bytes:
    """The rows of one CSV held in memory, with every fault of its bytes repaired and named.

    This is the entry point of a source that reads the rows itself, such as one whose file
    states one value for each year of a model. A source that reads a table takes
    ``read_csv_tolerantly``, which repairs the same faults and gives the table.

    The reader writes the warning itself, once the whole content is read, so no caller of it
    can leave a fault out of the console.
    """
    repaired = repair_lines_of_bytes(repair_text_bytes(content, faults, CSV_RECORD).data, faults)
    record_ragged_rows_of_bytes(repaired, faults)
    faults.warn()
    return repaired


def _has_readable_row(content: bytes) -> bool:
    """Whether the content states a row, because Polars refuses content that states none.

    A file of a model that states no row is a download that gave nothing, which is the
    model's own data, so the caller takes an empty table and the report names the file.
    """
    with _set_field_limit():
        return _find_header(_build_rows(content)) is not None


def _build_rows(content: bytes) -> _Rows:
    """The rows the content states, read as the standard library reads them."""
    text = content.decode("utf-8", errors="replace")
    return csv.reader(io.StringIO(text, newline=""), delimiter=_DELIMITER)


def write_repaired_csv(source: IO[bytes], target: Path, faults: ParseFaults) -> None:
    """Stage one CSV, with every byte-level fault repaired and every faulty row named.

    The reader writes the warning itself, once the whole file is read, so no caller of it
    can leave a fault out of the console.

    The copy runs in blocks, so a file of any size stages in bounded memory. Only a file
    that holds a byte the rules forbid pays for the repair pass after it, and only a file
    that holds a quote the rules forbid is written again.
    """
    report = _write_in_blocks(source, target)
    if report.has_forbidden_byte:
        _repair_in_place(target, faults)
    if report.has_quote or report.has_lone_return:
        repair_lines_of_file(target, faults)
    record_ragged_rows_of_file(target, faults)
    faults.warn()


def has_readable_row(path: Path) -> bool:
    """Whether the file states a row, because Polars refuses a file that states none.

    The read stops at the first row that states a field, so a file of any size costs one
    block of it.
    """
    with _open_text(path) as handle, _set_field_limit():
        rows = csv.reader(_build_lines_without_mark(handle), delimiter=_DELIMITER)
        return _find_header(rows) is not None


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

    A UTF-8 sequence that straddles two blocks is no fault, so the test holds the last bytes
    of each block over and reads them with the block that follows. A file of valid
    characters then pays for no repair pass at all.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    forbidden = _ForbiddenByteScan()
    has_quote = False
    line_ends = _LineEndScan()
    with open(target, "wb") as scratch:
        while block := source.read(_BLOCK_BYTES):
            forbidden.add_block(block)
            has_quote = has_quote or _QUOTE_BYTE in block
            line_ends.add_block(block)
            scratch.write(block)
    return _CopyReport(forbidden.has_forbidden_byte, has_quote, line_ends.has_lone_return)


class _ForbiddenByteScan:
    """Whether a block of a file holds a byte that the rules of the format forbid.

    A UTF-8 sequence of up to four bytes can straddle the end of a block, so the scan holds
    the bytes of such a sequence over and reads them with the next block. Without that, a
    file of valid characters asks for a repair pass that reads the whole file.
    """

    def __init__(self) -> None:
        self._has_forbidden_byte = False
        self._held_over = b""

    @property
    def has_forbidden_byte(self) -> bool:
        """Whether the file holds a control character or a byte that starts no sequence."""
        return self._has_forbidden_byte or bool(self._held_over)

    def add_block(self, block: bytes) -> None:
        """Read one block, with the bytes that the block before it held over."""
        data = self._held_over + block
        self._held_over = b""
        if data.translate(_TO_SPACES) != data:
            self._has_forbidden_byte = True
            return
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as fault:
            self._add_decode_fault(data, fault)

    def _add_decode_fault(self, data: bytes, fault: UnicodeDecodeError) -> None:
        """Hold a sequence that the end of the block cut short, and name every other fault."""
        if fault.end == len(data) and len(data) - fault.start < _SEQUENCE_BYTES:
            self._held_over = data[fault.start :]
            return
        self._has_forbidden_byte = True


class _LineEndScan:
    """Whether one line of a file ends with a carriage return alone, over blocks of it.

    A carriage return at the end of one block states nothing by itself, because the newline
    that may follow it starts the next block, so the scan holds it over.
    """

    def __init__(self) -> None:
        self._has_lone_return = False
        self._is_held_over = False

    @property
    def has_lone_return(self) -> bool:
        """Whether a carriage return of the file ends a line, which is a fault of that line."""
        return self._has_lone_return or self._is_held_over

    def add_block(self, block: bytes) -> None:
        """Count the carriage returns of one block, with the one the block before held over."""
        data = _CARRIAGE_RETURN_BYTE + block if self._is_held_over else block
        self._is_held_over = data.endswith(_CARRIAGE_RETURN_BYTE)
        counted = data[:-1] if self._is_held_over else data
        self._has_lone_return = self._has_lone_return or counted.count(
            _CARRIAGE_RETURN_BYTE
        ) > counted.count(b"\r\n")


def repair_lines_of_file(path: Path, faults: ParseFaults) -> None:
    """Write the file again with each line that holds a fault of its own repaired.

    Each pass reads one line at a time, so a file of any size repairs in bounded memory. A
    file whose lines all obey the rules keeps its own bytes and pays for no write.
    """
    with _open_text(path) as source:
        found = _build_line_faults(source)
    if not found.has_fault:
        return
    scratch = path.with_name(f"{path.name}.repaired")
    with _open_text(path) as source, open(scratch, "w", encoding="utf-8", newline="") as target:
        _write_repaired_lines(source, target, faults, found)
    scratch.replace(path)


def repair_lines_of_bytes(content: bytes, faults: ParseFaults) -> bytes:
    """The same rows, with each line that holds a fault of its own repaired."""
    if _QUOTE_BYTE not in content and _CARRIAGE_RETURN_BYTE not in content:
        return content
    found = _build_line_faults(_build_text(content))
    if not found.has_fault:
        return content
    target = io.StringIO(newline="")
    _write_repaired_lines(_build_text(content), target, faults, found)
    return target.getvalue().encode()


def has_readable_column(table: pl.DataFrame) -> bool:
    """Whether the table states a column, which a file that states no row does not."""
    return bool(table.columns)


def _open_text(path: Path) -> IO[str]:
    """The file as lines, where a carriage return alone ends a line as a newline does."""
    return open(path, encoding="utf-8", errors="replace", newline="")


def _build_text(content: bytes) -> IO[str]:
    """The content as lines, read as ``_open_text`` reads a file."""
    return io.StringIO(content.decode("utf-8", errors="replace"), newline="")


class _LineFaults(NamedTuple):
    """Which lines of a CSV hold a fault of their own, and the reason for each one.

    ``line_end_at`` is the first line that ends with a carriage return alone. That line end
    is one fault of the whole file, so the report names that one line and the repair writes
    a newline at the end of every such line.
    """

    reasons: dict[int, str]
    line_end_at: int | None
    quoted_from: int | None = None
    inside_field_at: frozenset[int] = frozenset()
    """Each line whose own line end sits inside a field that a quote opened.

    The rules of the format allow a field to hold a carriage return, so such a line end is
    the value of the field and the repair writes it as the file states it.
    """
    """The first line of the row that no line closes, from which each line writes again.

    A later line of such a row can hold a quote of its own, so a repair of the opening line
    alone would leave that quote open and Polars would refuse the whole file.
    """

    @property
    def has_fault(self) -> bool:
        return bool(self.reasons) or self.line_end_at is not None

    def wants_quoted_line(self, number: int, reason: str | None) -> bool:
        """Whether the repair writes one line again with each field of it quoted."""
        if reason is not None:
            return True
        return self.quoted_from is not None and number >= self.quoted_from


def _build_line_faults(source: IO[str]) -> _LineFaults:
    """Read every line, and say which of them hold a fault that the rules of CSV name."""
    scan = _LineScan()
    for number, line in enumerate(source, start=1):
        scan.add_line(number, line)
    return scan.build_faults()


class _LineScan:
    """Reads the lines of a CSV in order, and keeps the fault that each one holds.

    A field that one line opens and a later line closes is one row over two lines, which
    the rules of the format allow and Polars reads. A field that no line closes is a fault
    of the line that opened it, because every row after it would travel inside that field.
    """

    def __init__(self) -> None:
        self._reasons: dict[int, str] = {}
        self._line_end_at: int | None = None
        self._is_inside_field = False
        self._opened_at = 0
        self._inside_field_at: set[int] = set()
        self._faulty_inside: list[int] = []

    def build_faults(self) -> _LineFaults:
        """The fault of each line, with the field that no line closed named at its start."""
        if not self._is_inside_field:
            return _LineFaults(
                self._reasons, self._line_end_at, None, frozenset(self._inside_field_at)
            )
        self._reject_open_field()
        return _LineFaults(
            self._reasons, self._line_end_at, self._opened_at, frozenset(self._inside_field_at)
        )

    def _reject_open_field(self) -> None:
        """Name the line that opened a field no line closed, and each line it swallowed.

        A line inside such a field is a row of its own, so a quote of that line sits where
        the rules of the format allow none and the report names that line too. A field that
        closes keeps those lines as the value that the file states.
        """
        self._reasons[self._opened_at] = _QUOTE_NOT_CLOSED
        for number in self._faulty_inside:
            self._reasons.setdefault(number, _QUOTE_INSIDE_FIELD)
        self._faulty_inside = []
        self._inside_field_at -= {
            number for number in self._inside_field_at if number >= self._opened_at
        }

    def add_line(self, number: int, line: str) -> None:
        """Read one line, which may continue a field that an earlier line opened."""
        content = _build_scanned_content(number, line)
        if self._is_inside_field:
            self._add_continued_line(number, content)
        else:
            self._add_fresh_line(number, content)
        self._add_line_end(number, line)
        if self._is_inside_field:
            self._inside_field_at.add(number)

    def _add_continued_line(self, number: int, content: str) -> None:
        """Read a line that sits inside a field which an earlier line opened.

        A faulty quote in such a line proves that the field was no field at all, so the
        line that opened it holds the fault and this line reads again on its own. The pass
        that writes the file reads each faulty line on its own, so both passes agree. A line
        that holds a quote the rules forbid, read on its own, waits for the field to close:
        it is a fault of that line alone where no line closes the field.
        """
        fields = _build_continued_fields(content)
        if not fields.has_faulty_quote:
            if _build_fields(content).has_faulty_quote:
                self._faulty_inside.append(number)
            self._set_open_field(number, fields)
            return
        self._reject_open_field()
        self._is_inside_field = False
        self._add_fresh_line(number, content)

    def _add_fresh_line(self, number: int, content: str) -> None:
        """Read a line that opens its own first field.

        A line that states no quote states no faulty quote and leaves no field open, so the
        reader skips the pass over its characters.
        """
        if _QUOTE not in content:
            return
        fields = _build_fields(content)
        if fields.has_faulty_quote:
            self._reasons[number] = _QUOTE_INSIDE_FIELD
        self._set_open_field(number, fields)

    def _add_line_end(self, number: int, line: str) -> None:
        """Keep the first line that ends with a carriage return alone, outside a field.

        The rules of the format allow a field to hold any character inside its quotes, so a
        carriage return there is the value of the field and no fault of the line.
        """
        if self._is_inside_field or self._line_end_at is not None:
            return
        if _build_line_end(line) == _CARRIAGE_RETURN:
            self._line_end_at = number

    def _set_open_field(self, number: int, fields: _LineFields) -> None:
        """Keep whether a field is open, and where the line that opened it sits."""
        if fields.is_closed:
            self._is_inside_field = False
            self._faulty_inside = []
            return
        if not self._is_inside_field:
            self._opened_at = number
        self._is_inside_field = True


def _write_repaired_lines(
    source: IO[str], target: IO[str], faults: ParseFaults, found: _LineFaults
) -> None:
    """Write each line again, and record one fault for each fault that the scan found.

    A line whose end sits inside a quoted field keeps its own bytes, because the rules of
    the format state that end as the value of the field and not as the end of a row.
    """
    for number, line in enumerate(source, start=1):
        reason = found.reasons.get(number)
        if found.wants_quoted_line(number, reason):
            target.write(_build_quoted_line(number, line))
        elif number in found.inside_field_at:
            target.write(line)
        else:
            target.write(_build_kept_line(line))
    for number, reason in sorted(found.reasons.items()):
        faults.record(_build_line_fault(number, reason))
    if found.line_end_at is not None:
        faults.record(_build_line_fault(found.line_end_at, _LINE_END_ALONE))


def _build_scanned_content(number: int, line: str) -> str:
    """The content of one line, without the byte order mark that opens the first line.

    The mark belongs to the file and not to the first field, so a quoted header that
    carries it states no fault.
    """
    content = _build_line_content(line)
    return content.removeprefix(_BOM) if number == 1 else content


def _build_kept_line(line: str) -> str:
    """The line as the repaired file states it, with a line end that Polars reads.

    A line that holds no faulty quote keeps its own fields, so a field that states "" keeps
    the two quotes that make it the empty string.
    """
    return _build_line_content(line) + _build_readable_line_end(line)


def _build_quoted_line(number: int, line: str) -> str:
    """The line with each field of it quoted as the rules state, and a line end Polars reads.

    The byte order mark of the first line stays in front of the fields, because it belongs
    to the file and not to the first field. Every field takes its quotes, because Polars
    reads an unquoted empty field as a null and a quoted one as the empty string.
    """
    fields = _build_fields(_build_scanned_content(number, line)).fields
    target = io.StringIO(newline="")
    csv.writer(target, delimiter=_DELIMITER, lineterminator="", quoting=csv.QUOTE_ALL).writerow(
        fields
    )
    mark = _BOM if number == 1 and _build_line_content(line).startswith(_BOM) else ""
    return mark + target.getvalue() + _build_readable_line_end(line)


def _build_readable_line_end(line: str) -> str:
    """The line end the line states, with a carriage return alone written as a newline."""
    end = _build_line_end(line)
    return _NEWLINE if end == _CARRIAGE_RETURN else end


def _build_line_content(line: str) -> str:
    """The line without the line end that terminates it."""
    return line[: len(line) - len(_build_line_end(line))]


def _build_line_end(line: str) -> str:
    """The line end the line states, which is the empty string on the last line of a file."""
    for end in _LINE_ENDS:
        if line.endswith(end):
            return end
    return ""


def _build_fields(content: str) -> _LineFields:
    """The fields that one line states, where no field of it is already open."""
    return _build_read_fields(_FieldReader(), content)


def _build_continued_fields(content: str) -> _LineFields:
    """The fields of one line that continues a field an earlier line opened."""
    return _build_read_fields(_FieldReader.build_inside_field(), content)


def _build_read_fields(reader: _FieldReader, content: str) -> _LineFields:
    for at, character in enumerate(content):
        reader.add_character(character, content[at + 1 : at + 2])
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

    @classmethod
    def build_inside_field(cls) -> _FieldReader:
        """A reader for a line that sits inside a field which an earlier line opened."""
        reader = cls()
        reader._is_quoted = True
        return reader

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
        """Open a field, close it, keep a doubled quote, or name the quote a fault.

        A quote that the rules forbid closes the field it sits in, so the delimiter after
        it still ends that field and the fields after it keep their own values.
        """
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
            self._is_quoted = False


def _repair_in_place(path: Path, faults: ParseFaults) -> None:
    """Repair the bytes of a staged file, which only runs where one block held a fault."""
    repaired = repair_text_bytes(path.read_bytes(), faults, CSV_RECORD)
    path.write_bytes(repaired.data)


def _record_ragged_lines(handle: IO[str], faults: ParseFaults) -> None:
    """One fault for each row of an open file that states more fields than its header.

    ``line_num`` is the physical line the row ends on, so a field that holds a line end
    inside its quotes does not shift every line that the report names after it.
    """
    with _set_field_limit():
        _record_rows(csv.reader(_build_lines_without_mark(handle), delimiter=_DELIMITER), faults)


def _build_lines_without_mark(handle: IO[str]) -> Iterator[str]:
    """Each line of the file, without the byte order mark that opens the first one.

    The mark belongs to the file and not to the first field, so a quoted header that
    carries it states the fields of the file and not one field more.
    """
    for number, line in enumerate(handle, start=1):
        yield line.removeprefix(_BOM) if number == 1 else line


@contextmanager
def _set_field_limit() -> Iterator[None]:
    """Read a field of any length, which the standard library otherwise refuses."""
    limit = csv.field_size_limit(_FIELD_LIMIT)
    try:
        yield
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
    with one still names its columns on the row after them. A row of empty names is a
    header all the same, because Polars counts its fields as the columns of the file.
    """
    for row in rows:
        if row:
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


def _build_line_fault(line: int, reason: str) -> ParseFault:
    return ParseFault(
        place=f"line {line}",
        character=_build_fault_character(reason),
        reason=reason,
        outcome=_build_line_outcome(reason),
        kind=FaultKind.REPAIRED,
        unit=CSV_RECORD,
    )


def _build_fault_character(reason: str) -> str:
    return "U+000D" if reason == _LINE_END_ALONE else _QUOTE


def _build_line_outcome(reason: str) -> str:
    if reason == _LINE_END_ALONE:
        return "the row is written again, with a newline that Polars reads as a line end"
    return "the row is written again with each field of it quoted as the rules state"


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
