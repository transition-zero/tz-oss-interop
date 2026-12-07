"""Keep the shares of a year of the written model inside the sum that the model file demands.

OSeMOSYS reads `YearSplit` as the share of the year that a timeslice covers, so the shares of
one year sum to 1. Two of the eight `check` statements of the model file read that sum and
refuse a year outside 0.9999 and 1.0001, and GNU MathProg then stops before it generates the
model.

GNU MathProg sums over the `TIMESLICE` set in the order that the data file states it, and it
adds the six significant digits that otoole writes, so this pass sums the stated share of each
row in that same order. It runs after the pass that renames a member and after the pass that
drops a repeated key, because both change that set.

The written model states each share at the full precision of a double, because the shares of a
year sum to 1 and six digits of 8,760 shares do not. otoole writes a CSV file at that precision
and reads it back with pandas, which parses a long decimal to a near double, so one share can
reach GNU MathProg one step of its sixth digit from the stated share. The pass adds one such
step for each share of the year and reports a sum that sits nearer an edge of the band than
that, because the model file can read such a sum on either side of the edge.

The pass drops no row. A share that this leg writes holds the hours of a representative
period, and the user reads those hours and decides what the model needs.
"""

from __future__ import annotations

import logging
from typing import NamedTuple

import polars as pl

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import HOURS_PER_YEAR
from interop.plugins.shared.osemosys_canonical.constants import TIMESLICE, VALUE_COL, YEAR
from interop.plugins.shared.sienna_osemosys_translations.calendar import NO_YEAR_SPLIT
from interop.plugins.shared.sienna_osemosys_translations.calendar_tables import YEAR_SPLIT
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.destination import (
    list_destination_parameter_tables,
    list_destination_set_tables,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_defaulted,
    build_osemosys_parameter,
)
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    build_digit_step,
    build_stated_number,
)
from interop.plugins.shared.warning_text import name_a_few
from interop.ports.outbound.reporting import DestinationField

log = logging.getLogger(__name__)

# The sum of YearSplit that the OSeMOSYS model file accepts. It checks the shares of each year
# against these two numbers, and a sum outside them stops the model before it generates.
_LOWEST_YEAR_SPLIT_SUM = 0.9999
_HIGHEST_YEAR_SPLIT_SUM = 1.0001

# The column that holds the place of a timeslice in the written set while the pass sorts.
_PLACE = "place"

_PART_YEAR_NOTE = (
    "the timeslices of this year cover {covered} hour(s), and not the {year:g} hours of a year, "
    "so the YearSplit of the written model does not sum to 1. The OSeMOSYS model file checks "
    "that sum against {lowest:g} and {highest:g} and refuses a sum outside them, so the model "
    "does not generate until the timeslices of this year cover the {year:g} hours of a year"
)
_PART_YEAR_WARNING = (
    "%s: the timeslices of %d year(s) cover a part of the %d hours of a year, so the YearSplit "
    "of the written model does not sum to 1 and the OSeMOSYS model file refuses that sum: %s"
)


def report_part_year(state: State, recorder: ScopedRecorder) -> None:
    """Report each year of the written model whose shares sum outside the band of the model file."""
    shares = _find_shares(state)
    places = _build_places(state)
    if shares is None or not places:
        return
    _report_years(_build_part_years(shares, places), recorder)


def _find_shares(state: State) -> pl.DataFrame | None:
    """The finished `YearSplit` table, or `None` where the leg wrote no row of it."""
    table = list_destination_parameter_tables(state).get(YEAR_SPLIT)
    if table is None:
        return None
    whole = table.collect()
    return whole if whole.height > 0 else None


def _build_places(state: State) -> dict[str, int]:
    """The place of each timeslice in the `TIMESLICE` set that the data file states."""
    table = list_destination_set_tables(state).get(TIMESLICE)
    if table is None:
        return {}
    members = table.collect()[VALUE_COL].to_list()
    return {str(member): place for place, member in enumerate(members)}


class _YearSum(NamedTuple):
    """The sum of the shares of one year, as the leg reads it and as the model file can read it.

    `stated` holds the six digits of each share, which the model file adds. `covered` holds the
    shares as the written model states them, which a report names. `margin` holds one step of
    the sixth digit for each share, which is how far the reader of a CSV file can move the sum.
    """

    stated: float
    covered: float
    margin: float

    def build_next(self, share: float) -> _YearSum:
        """This sum, with one more share of the same year in each of its three totals."""
        stated = build_stated_number(share)
        return _YearSum(
            self.stated + stated, self.covered + share, self.margin + build_digit_step(stated)
        )


_NO_YEAR_SUM = _YearSum(NO_YEAR_SPLIT, NO_YEAR_SPLIT, NO_YEAR_SPLIT)


def _build_part_years(shares: pl.DataFrame, places: dict[str, int]) -> dict[int, float]:
    """The share of the year that the timeslices of each year outside the band cover."""
    sums = _build_year_sums(shares, places)
    return {year: total.covered for year, total in sums.items() if not _is_year_held(total)}


def _build_year_sums(shares: pl.DataFrame, places: dict[str, int]) -> dict[int, _YearSum]:
    """One running sum for each year, over the shares that the check of the model file reads."""
    sums: dict[int, _YearSum] = {}
    for row in _build_sorted_shares(shares, places).iter_rows(named=True):
        year = int(row[YEAR])
        sums[year] = sums.get(year, _NO_YEAR_SUM).build_next(row[VALUE_COL])
    return sums


def _build_sorted_shares(shares: pl.DataFrame, places: dict[str, int]) -> pl.DataFrame:
    """The shares in the order that the `TIMESLICE` set of the data file states them.

    A share whose timeslice reaches no member of that set sits last, so it joins the sum of its
    year and no member of the set moves.
    """
    last = len(places)
    place = pl.col(TIMESLICE).replace_strict(places, default=last, return_dtype=pl.Int64)
    return shares.with_columns(place.alias(_PLACE)).sort(_PLACE)


def _is_year_held(total: _YearSum) -> bool:
    """Whether the model file accepts the sum of the shares of one year, however it reads them."""
    lowest = _LOWEST_YEAR_SPLIT_SUM + total.margin
    highest = _HIGHEST_YEAR_SPLIT_SUM - total.margin
    return lowest <= total.stated <= highest


def _report_years(part: dict[int, float], recorder: ScopedRecorder) -> None:
    """One event for each year that covers a part of the year, and one warning for the lot."""
    for year, covered in part.items():
        recorder.append(build_defaulted([_build_destination(year, covered)], _build_note(covered)))
    _warn_part_years(part)


def _warn_part_years(part: dict[int, float]) -> None:
    """One warning that names a few of the years that cover a part of the year."""
    if not part:
        return
    names = [f"{year} covers {_build_hours(covered)} hour(s)" for year, covered in part.items()]
    log.warning(
        _PART_YEAR_WARNING,
        SIENNA_TO_OSEMOSYS_PIPELINE,
        len(names),
        HOURS_PER_YEAR,
        name_a_few(names),
    )


def _build_destination(year: int, covered: float) -> DestinationField:
    """The field of the written model that a report of one year names."""
    return build_osemosys_parameter(YEAR_SPLIT, str(year), covered)


def _build_note(covered: float) -> str:
    """What `decisions.md` carries against one year that covers a part of the year."""
    return _PART_YEAR_NOTE.format(
        covered=_build_hours(covered),
        year=HOURS_PER_YEAR,
        lowest=_LOWEST_YEAR_SPLIT_SUM,
        highest=_HIGHEST_YEAR_SPLIT_SUM,
    )


def _build_hours(covered: float) -> str:
    """The hours of a year that one share of the year covers, as a report states them."""
    return f"{covered * HOURS_PER_YEAR:g}"
