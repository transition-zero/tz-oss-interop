"""Keep the shares of a year of the written model inside the sum that the model file demands.

OSeMOSYS reads `YearSplit` as the share of the year that a timeslice covers, so the shares of
one year sum to 1. Two of the eight `check` statements of the model file read that sum and
refuse a year outside 0.9999 and 1.0001, and GNU MathProg then stops before it generates the
model. The timeslices of a year can cover fewer hours than the year holds, and they can cover
more, and each one gives a sum that those two checks can refuse.

GNU MathProg sums over the `TIMESLICE` set in the order that the data file states it, and it
adds the six significant digits that otoole writes, so this pass sums the stated share of each
row in that same order. It runs after the pass that renames a member and after the pass that
drops a repeated key, because both change that set.

The written model states each share at the full precision of a double, so a reader of the CSV
files reads shares of one year that sum to 1. otoole writes six digits into the data file
whatever the CSV file holds, and it reads the CSV file back with pandas, which parses a long
decimal to a near double. So one share can reach GNU MathProg one step of its sixth digit from
the stated share. The pass adds one such step for each share of the year. A sum outside the
band reaches a report that states the refusal, and a sum inside the band by less than that
total step reaches a report of its own, because the model file can read such a sum on either
side of the edge.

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

_REFUSED_NOTE = (
    "the timeslices of this year cover {covered} hour(s), and not the {year:g} hours of a year, "
    "so the YearSplit of the written model sums to {total!r}. The OSeMOSYS model file refuses a "
    "sum below {lowest:g} and a sum above {highest:g}, so the model does not generate until the "
    "timeslices of this year cover the {year:g} hours of a year"
)
_REFUSED_WARNING = (
    f"%s: the timeslices of %d year(s) do not cover the {HOURS_PER_YEAR:g} hours of a year, so "
    "the YearSplit of the written model does not sum to 1 and the OSeMOSYS model file refuses "
    "that sum: %s"
)
_NEAR_EDGE_NOTE = (
    "the timeslices of this year cover {covered} hour(s), so the YearSplit of the written model "
    "sums to {total!r}. The OSeMOSYS model file accepts a sum of {lowest:g} to {highest:g}, "
    "and this sum sits inside that band by less than one step of the sixth digit of each share "
    "of the year. otoole states six digits of a share in the data file, so GNU MathProg can read "
    "this sum on the other side of the edge and refuse the model"
)
_NEAR_EDGE_WARNING = (
    "%s: the YearSplit of %d year(s) sums inside the band of the OSeMOSYS model file by less "
    "than the rounding of a share, so GNU MathProg can refuse that sum: %s"
)


class _YearReport(NamedTuple):
    """The note and the warning that one rule of the pass states."""

    note: str
    warning: str


_REFUSED = _YearReport(_REFUSED_NOTE, _REFUSED_WARNING)
_NEAR_EDGE = _YearReport(_NEAR_EDGE_NOTE, _NEAR_EDGE_WARNING)


def report_part_year(state: State, recorder: ScopedRecorder) -> None:
    """Report each year of the written model whose shares sum outside the band of the model file."""
    shares = _find_shares(state)
    places = _build_places(state)
    if shares is None or not places:
        return
    sums = _build_year_sums(shares, places)
    _report_years(_build_refused(sums), _REFUSED, recorder)
    _report_years(_build_near_edge(sums), _NEAR_EDGE, recorder)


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


def _build_refused(sums: dict[int, _YearSum]) -> dict[int, _YearSum]:
    """Each year whose shares sum outside the band that the model file accepts."""
    return {year: total for year, total in sums.items() if not _is_year_inside(total)}


def _build_near_edge(sums: dict[int, _YearSum]) -> dict[int, _YearSum]:
    """Each year whose shares sum inside that band by less than the rounding of its shares."""
    return {
        year: total
        for year, total in sums.items()
        if _is_year_inside(total) and not _is_year_held(total)
    }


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


def _is_year_inside(total: _YearSum) -> bool:
    """Whether the model file accepts the sum of the shares of one year as the pass adds them."""
    return _LOWEST_YEAR_SPLIT_SUM <= total.stated <= _HIGHEST_YEAR_SPLIT_SUM


def _is_year_held(total: _YearSum) -> bool:
    """Whether the model file accepts that sum however the reader of a CSV file moves a share."""
    lowest = _LOWEST_YEAR_SPLIT_SUM + total.margin
    highest = _HIGHEST_YEAR_SPLIT_SUM - total.margin
    return lowest <= total.stated <= highest


def _report_years(
    years: dict[int, _YearSum], report: _YearReport, recorder: ScopedRecorder
) -> None:
    """One event for each year that one rule names, and one warning for the lot."""
    for year, total in years.items():
        note = _build_note(report.note, total)
        recorder.append(build_defaulted([_build_destination(year, total)], note))
    _warn_years(years, report.warning)


def _warn_years(years: dict[int, _YearSum], warning: str) -> None:
    """One warning that names a few of the years that one rule names."""
    if not years:
        return
    named = [
        f"{year} covers {_build_hours(total.covered)} hour(s)" for year, total in years.items()
    ]
    log.warning(warning, SIENNA_TO_OSEMOSYS_PIPELINE, len(named), name_a_few(named))


def _build_destination(year: int, total: _YearSum) -> DestinationField:
    """The field of the written model that a report of one year names."""
    return build_osemosys_parameter(YEAR_SPLIT, str(year), total.covered)


def _build_note(note: str, total: _YearSum) -> str:
    """What `decisions.md` carries against one year that the pass names."""
    return note.format(
        covered=_build_hours(total.covered),
        total=total.stated,
        year=HOURS_PER_YEAR,
        lowest=_LOWEST_YEAR_SPLIT_SUM,
        highest=_HIGHEST_YEAR_SPLIT_SUM,
    )


def _build_hours(covered: float) -> str:
    """The hours of a year that one share of the year covers, as a report states them."""
    return f"{covered * HOURS_PER_YEAR:g}"
