"""The faults a reader found in the bytes of an input, as validation findings.

A reader never raises over the bytes of a model. It repairs the fault where the rules of
the format allow one, skips the smallest unit it cannot read where they do not, and records
each one here. The findings travel on ``State.validation_errors``, so ``validate`` reports
them against the input and ``translate`` reports them and carries on.

A finding never states the text of the line that holds the fault. That line holds the names
of the objects of a model, which a user may not be free to share. The place, the character
and the record are enough to act on.
"""

from __future__ import annotations

import bisect
import codecs
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePath
from typing import NamedTuple

from interop.ports.outbound.validation import (
    EnergyModelValidationError,
    ValidationSeverity,
)

log = logging.getLogger(__name__)

# How much of a line one count reads at a time, so a line of many faults stays linear in
# its own length.
_COUNTED_BYTES = 1 << 12

# A real export puts thousands of faults on one warning, which no console shows usefully.
FAULTS_NAMED = 3

# How a line of a file ends, all three ways, because a file of carriage returns alone
# would otherwise state every fault of it on line 1.
_LINE_END = re.compile(rb"\r\n|\r|\n")


class FaultKind(StrEnum):
    """What a reader did about one fault, which is what a user needs to know first."""

    REPAIRED = "repaired"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class ParseFault:
    """One fault in the bytes of an input, and what the reader did about it.

    ``place`` is where the fault is, written as the reader found it, such as
    ``line 165432, column 23``. ``character`` names what the reader refused, such as
    ``U+001B`` or ``0xA0``. ``unit`` names the record the fault sits in, such as
    ``t_object``, and is the format's own word for its smallest readable unit.
    """

    place: str
    character: str
    reason: str
    outcome: str
    kind: FaultKind
    unit: str


class ParseFaults:
    """Collects the faults one reader found in one file.

    Each fault becomes a WARNING finding. A fault is never CRITICAL, whatever the count,
    because a CRITICAL finding stops a translate run and a fault in the input must not.
    """

    def __init__(self, node: str, file_name: str) -> None:
        self._node = node
        self._file_name = file_name
        self._faults: list[ParseFault] = []

    @property
    def file_name(self) -> str:
        return self._file_name

    @property
    def errors(self) -> list[EnergyModelValidationError]:
        return [self._build_error(fault) for fault in self._faults]

    @property
    def count(self) -> int:
        return len(self._faults)

    def record(self, fault: ParseFault) -> None:
        """Keep one fault. The warning comes later, once the whole file is read."""
        self._faults.append(fault)

    def warn(self) -> None:
        """Write one warning for the whole file, naming a few faults and counting the rest.

        A later fault of the same file can stop the load, and a run that stops writes no
        validation report, so the warning names the findings and promises no document.
        """
        if not self._faults:
            return
        log.warning(
            "%s: %s holds %d fault(s) that this reader repaired or left out: %s. "
            "Each one is a WARNING finding, which the validation report holds where the run "
            "reads the whole file.",
            self._node,
            self._file_name,
            len(self._faults),
            self._build_named_faults(),
        )

    def _build_named_faults(self) -> str:
        named = ", ".join(
            f"{fault.character} at {fault.place}" for fault in self._faults[:FAULTS_NAMED]
        )
        rest = len(self._faults) - FAULTS_NAMED
        return f"{named}, and {rest} more" if rest > 0 else named

    def _build_error(self, fault: ParseFault) -> EnergyModelValidationError:
        return EnergyModelValidationError(
            validator=self._node,
            severity=ValidationSeverity.WARNING,
            component=fault.unit,
            name=self._file_name,
            message=f"{fault.reason}, so {fault.outcome}",
            attribute=fault.place,
            value=fault.character,
        )


class ParseFaultLog:
    """Every fault that one source found, over all the files that it read.

    A source reads a model document, a sidecar and sometimes a manifest, and each file
    needs a recorder of its own because a finding names the file that it came from.
    """

    def __init__(self, node: str) -> None:
        self._node = node
        self._by_file: dict[str, ParseFaults] = {}

    @property
    def errors(self) -> list[EnergyModelValidationError]:
        return [error for faults in self._by_file.values() for error in faults.errors]

    def build_faults(self, file_name: str) -> ParseFaults:
        """A recorder for one file of this source, which the log holds from here on.

        A second call for a file the log already holds starts that file again, so a reader
        that reads one file twice reports each fault of it once. ``file_name`` states the
        path, which tells one file of a source from another.
        """
        name = _build_stated_name(file_name)
        faults = ParseFaults(self._node, name)
        self._by_file[name] = faults
        return faults


def _build_stated_name(file_name: str) -> str:
    """The path a finding states, with a forward slash between its parts on every platform.

    A user reads the path back against the one they gave, which no platform writes with a
    backslash.
    """
    return PurePath(file_name).as_posix()


@dataclass(frozen=True)
class Place:
    """Where a fault sits in a file. The line counts from 1 and the column from 0, which
    is how every XML and JSON parser states a position.
    """

    line: int
    column: int

    @property
    def stated(self) -> str:
        return f"line {self.line}, column {self.column}"


class Shift(NamedTuple):
    """What one repair did to the offsets after it.

    ``end`` is the offset just after the bytes the repair wrote, and ``origin`` the offset
    just after the bytes it read.
    """

    end: int
    origin: int


class TextOrigin:
    """Where an offset in repaired bytes sits in the file that the reader read.

    A repair that writes more bytes than it read moves everything after it. A reader works
    on the repaired bytes, so without this every place it states after the first such
    repair names a column the file does not hold.

    ``build_over`` stacks a later pass on an earlier one, because each pass states its
    shifts in the coordinates of its own input.
    """

    def __init__(
        self,
        data: bytes,
        shifts: Sequence[Shift] = (),
        inner: TextOrigin | None = None,
    ) -> None:
        self._index = LineIndex(data)
        self._inner = inner
        self._ends = [shift.end for shift in shifts]
        self._origins = [shift.origin for shift in shifts]

    @classmethod
    def build_over(cls, inner: TextOrigin, shifts: Sequence[Shift]) -> TextOrigin:
        """A map for a pass that ran over the output of ``inner``, which states the place."""
        return cls(b"", shifts, inner)

    def build_origin(self, at: int) -> int:
        """The offset in the file that ``at`` in the repaired bytes came from."""
        found = self._build_shifted(at)
        return found if self._inner is None else self._inner.build_origin(found)

    def build_place(self, at: int) -> Place:
        """The line and the column of ``at``, as the file that the reader read states them."""
        shifted = self._build_shifted(at)
        if self._inner is not None:
            return self._inner.build_place(shifted)
        return self._index.build_place(shifted)

    def _build_shifted(self, at: int) -> int:
        index = bisect.bisect_right(self._ends, at) - 1
        if index < 0:
            return at
        return self._origins[index] + (at - self._ends[index])


class LineIndex:
    """Where every line of a file starts, so a byte offset gives a line and a column.

    The offsets are indexed once, and only where a caller asks for a place. A reader that
    places a thousand faults would otherwise count the line ends of the whole file a
    thousand times, and a file that holds no fault would pay for an index that nothing
    reads.

    The column counts characters and not bytes, because an editor counts characters. One
    accented name earlier on the line would otherwise move every column after it.
    """

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._line_starts: list[int] | None = None
        self._counted_start = -1
        self._counted_at = 0
        self._counted = 0

    def build_place(self, offset: int) -> Place:
        """The line and column of a byte offset, clamped to the file itself."""
        at = min(max(offset, 0), len(self._data))
        line = bisect.bisect_right(self._starts, at)
        return Place(line=line, column=self._build_column(self._starts[line - 1], at))

    @property
    def _starts(self) -> list[int]:
        """Where each line starts, indexed on the first place that a caller asks for.

        A file that holds no fault asks for no place, and the index of a file of millions
        of lines holds one integer for each line of it.
        """
        if self._line_starts is None:
            self._line_starts = [0, *(match.end() for match in _LINE_END.finditer(self._data))]
        return self._line_starts

    def _build_column(self, start: int, at: int) -> int:
        """The characters between two offsets, counted on from the last count of this line.

        A file of a thousand faults on one long line would otherwise count the line again
        for each one of them. Each offset a reader states is the start of a character, so
        no count starts in the middle of a sequence.
        """
        if self._counted_start != start or self._counted_at > at:
            self._counted_start, self._counted_at, self._counted = start, start, 0
        self._counted += _build_character_count(self._data[self._counted_at : at])
        self._counted_at = at
        return self._counted


def _build_character_count(data: bytes) -> int:
    """How many characters the bytes state, counting one UTF-8 sequence as one character.

    Each byte that starts no valid sequence counts as one character of its own, because the
    repair pass reads each of those bytes on its own and writes one cp1252 character for
    it. A decoder asked to replace would count a sequence that stops half way as one
    character, and then every column after it would be one short.
    """
    view = memoryview(data)
    count = 0
    cursor = 0
    while cursor < len(data):
        end = cursor + _COUNTED_BYTES
        try:
            text, consumed = codecs.utf_8_decode(view[cursor:end], "strict", end >= len(data))
        except UnicodeDecodeError as fault:
            kept, _ = codecs.utf_8_decode(view[cursor : cursor + fault.start], "strict", True)
            count += len(kept) + 1
            cursor += fault.start + 1
            continue
        count += len(text)
        if consumed == 0:
            count += 1
            cursor += 1
            continue
        cursor += consumed
    return count
