"""The canonical parameter tables of the lines, and the share of each timeslice.

Every value that one line states goes through the shared value writer, because each one is one
number of one parameter. The share of its capacity that the line may use in each hour is
different: the companion parquet of the line record states one value for each hour, so the
group writes one `CapacityFactor` row for each timeslice and records one event for each line.

A share of 1 is the default of `CapacityFactor`, so a line that may use its whole capacity in
a timeslice gets no row for that timeslice.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import polars as pl

from interop.core.extensions import (
    CompanionSeriesCol,
    ControllableLineCompanionCol,
    ExtensionKind,
)
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import UNIT_PER_UNIT, StagedTimeSeriesCol
from interop.plugins.shared.osemosys_canonical.constants import (
    REGION,
    TECHNOLOGY,
    TIMESLICE,
    VALUE_COL,
    YEAR,
)
from interop.plugins.shared.osemosys_sienna_constants import SupplyParameter
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    NAME_SEPARATOR,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.destination import (
    ParameterRows,
    append_parameter_rows,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_derived,
    build_not_mapped,
    build_osemosys_parameter,
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.line_columns import (
    RECORD_SHARE_ATTRIBUTE,
    SOURCE_COMPONENT,
)
from interop.plugins.shared.sienna_osemosys_translations.lines import LineSources
from interop.plugins.shared.sienna_osemosys_translations.series import build_short_series
from interop.plugins.shared.sienna_osemosys_translations.value_tables import set_value_tables
from interop.plugins.shared.warning_text import name_a_few

# The share of its capacity that one line may use in one timeslice.
SHARE = "share"
# The share that is the default of CapacityFactor, which needs no row of its own.
WHOLE_SHARE = 1.0

log = logging.getLogger(__name__)

_SHORT_SERIES_NOTE = (
    "the companion parquet states an hour of this line for {covered} of the {whole} "
    "timeslices of the calendar, and the hours that it does not state would carry the "
    "whole rating of the line, so the written model holds no capacity factor of it at all"
)
_SHORT_SERIES_WARNING = (
    "%s: %d line(s) state a share for fewer than the %d timeslices of the calendar, so the "
    "written model holds no capacity factor of each: %s"
)

_SHARES_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    REGION: pl.Utf8,
    TECHNOLOGY: pl.Utf8,
    TIMESLICE: pl.Utf8,
    SHARE: pl.Float64,
}

_SHARE_DERIVATION = (
    "the share of its capacity that the line may use in the hour of the timeslice, which the "
    "companion parquet of the line record states"
)


def set_line_tables(
    state: State,
    sources: LineSources,
    hours: pl.DataFrame,
    years: Sequence[int],
    recorder: ScopedRecorder,
) -> None:
    """Write the capacity, the flows and the hourly share of each line of the system."""
    set_value_tables(state, sources.values, years, recorder)
    _set_capacity_factor(state, sources.table, hours, years, recorder)


def _set_capacity_factor(
    state: State,
    lines: pl.DataFrame,
    hours: pl.DataFrame,
    years: Sequence[int],
    recorder: ScopedRecorder,
) -> None:
    if lines.height == 0 or hours.height == 0:
        return
    stated = _drop_short_series(state, lines, hours, recorder)
    shares = _build_shares(stated, lines, hours)
    rows = _list_share_rows(shares, years)
    if not rows:
        return
    append_parameter_rows(state, SupplyParameter.CAPACITY_FACTOR, rows)
    _record_shares(shares, lines, recorder)


def _drop_short_series(
    state: State, lines: pl.DataFrame, hours: pl.DataFrame, recorder: ScopedRecorder
) -> pl.LazyFrame | None:
    """The companion series without a line whose hours fall short of the calendar.

    The hours that such a series does not state take the default `CapacityFactor` of 1, so the
    written model would carry the whole rating of the line in them. The leg writes no share of
    that line at all and says what it costs.
    """
    stated = _find_companion_series(state)
    if stated is None:
        return None
    short = build_short_series(stated, hours, StagedTimeSeriesCol.COMPONENT, TIMESLICE)
    if not short:
        return stated
    whole = hours.select(pl.col(TIMESLICE).n_unique()).item()
    behind = {row[TECHNOLOGY]: row for row in lines.iter_rows(named=True)}
    reported = [name for name in sorted(short) if name in behind]
    for name in reported:
        row = behind[name]
        source = build_sienna_source(row[SOURCE_COMPONENT], name, RECORD_SHARE_ATTRIBUTE)
        note = _SHORT_SERIES_NOTE.format(covered=short[name], whole=whole)
        recorder.append(build_not_mapped([source], note))
    if reported:
        log.warning(
            _SHORT_SERIES_WARNING,
            SIENNA_TO_OSEMOSYS_PIPELINE,
            len(reported),
            whole,
            name_a_few(reported),
        )
    return stated.filter(~pl.col(StagedTimeSeriesCol.COMPONENT).is_in(sorted(short)))


def _build_shares(
    stated: pl.LazyFrame | None, lines: pl.DataFrame, hours: pl.DataFrame
) -> pl.DataFrame:
    """One row for each line and each timeslice whose hour the companion parquet states.

    A share of the whole capacity is what the default of the parameter holds, so a line whose
    every share is the whole capacity writes no row at all, and the series of every line never
    lands in memory at once. A line that writes a row writes one for each timeslice, because
    GNU MathProg refuses a parameter that states some keys of a group and not others.
    """
    if stated is None:
        return pl.DataFrame(schema=_SHARES_SCHEMA)
    keys = lines.lazy().select(TECHNOLOGY, REGION)
    joined = stated.join(hours.lazy(), on=StagedTimeSeriesCol.SNAPSHOT, how="inner").join(
        keys, left_on=StagedTimeSeriesCol.COMPONENT, right_on=TECHNOLOGY, how="inner"
    )
    return (
        joined.select(
            pl.col(REGION),
            pl.col(StagedTimeSeriesCol.COMPONENT).alias(TECHNOLOGY),
            pl.col(TIMESLICE),
            pl.col(StagedTimeSeriesCol.VALUE).alias(SHARE),
        )
        .filter((pl.col(SHARE) != WHOLE_SHARE).any().over(REGION, TECHNOLOGY))
        .collect()
    )


def _find_companion_series(state: State) -> pl.LazyFrame | None:
    """The share of each hour that the companion parquet of the line records states."""
    frame = state.source_extension_series.get(ExtensionKind.CONTROLLABLE_LINE)
    column = ControllableLineCompanionCol.P_MAX_PU
    if frame is None or column not in frame.collect_schema().names():
        return None
    named = frame.select(
        pl.col(CompanionSeriesCol.SNAPSHOT).alias(StagedTimeSeriesCol.SNAPSHOT),
        pl.col(CompanionSeriesCol.NAME).alias(StagedTimeSeriesCol.COMPONENT),
        pl.col(column).alias(StagedTimeSeriesCol.VALUE),
    )
    return named.filter(pl.col(StagedTimeSeriesCol.VALUE).is_not_null())


def _list_share_rows(shares: pl.DataFrame, years: Sequence[int]) -> ParameterRows:
    return [
        {
            REGION: row[REGION],
            TECHNOLOGY: row[TECHNOLOGY],
            TIMESLICE: row[TIMESLICE],
            YEAR: year,
            VALUE_COL: row[SHARE],
        }
        for row in shares.iter_rows(named=True)
        for year in years
    ]


def _record_shares(shares: pl.DataFrame, lines: pl.DataFrame, recorder: ScopedRecorder) -> None:
    """One event for each line, because a model of 8760 hours holds 8760 of its shares."""
    written = shares.select(REGION, TECHNOLOGY).unique()
    for row in lines.join(written, on=[REGION, TECHNOLOGY], how="semi").iter_rows(named=True):
        source = build_sienna_source(row[SOURCE_COMPONENT], row[TECHNOLOGY], RECORD_SHARE_ATTRIBUTE)
        destination = build_osemosys_parameter(
            SupplyParameter.CAPACITY_FACTOR, _build_name(row), None, UNIT_PER_UNIT
        )
        recorder.append(build_derived([source], [destination], _SHARE_DERIVATION))


def _build_name(row: dict[str, object]) -> str:
    """A technology is keyed by its region, so an event names it `<region>/<technology>`."""
    return f"{row[REGION]}{NAME_SEPARATOR}{row[TECHNOLOGY]}"
