"""The canonical parameter tables of the lines, and the share of each timeslice.

Every value that one line states goes through the shared value writer, because each one is one
number of one parameter. The share of its capacity that the line may use in each hour is
different: the companion parquet of the line record states one value for each hour, so the
group writes one `CapacityFactor` row for each timeslice and records one event for each line.

A share of 1 is the default of `CapacityFactor`, so a line that may use its whole capacity in
a timeslice gets no row for that timeslice.
"""

from __future__ import annotations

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
from interop.plugins.shared.sienna_osemosys_translations.constants import NAME_SEPARATOR
from interop.plugins.shared.sienna_osemosys_translations.destination import (
    ParameterRows,
    append_parameter_rows,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_derived,
    build_osemosys_parameter,
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.line_columns import (
    RECORD_SHARE_ATTRIBUTE,
    SOURCE_COMPONENT,
)
from interop.plugins.shared.sienna_osemosys_translations.lines import LineSources
from interop.plugins.shared.sienna_osemosys_translations.value_tables import set_value_tables

# The share of its capacity that one line may use in one timeslice.
SHARE = "share"
# The share that is the default of CapacityFactor, which needs no row of its own.
WHOLE_SHARE = 1.0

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
    shares = _build_shares(state, lines, hours)
    rows = _list_share_rows(shares, years)
    if not rows:
        return
    append_parameter_rows(state, SupplyParameter.CAPACITY_FACTOR, rows)
    _record_shares(shares, lines, recorder)


def _build_shares(state: State, lines: pl.DataFrame, hours: pl.DataFrame) -> pl.DataFrame:
    """One row for each line and each timeslice whose hour the companion parquet states.

    A share of the whole capacity is what the default of the parameter holds, so the frame
    drops it before it collects, and the series of every line never lands in memory at once.
    """
    stated = _find_companion_series(state)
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
        .filter(pl.col(SHARE) != WHOLE_SHARE)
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
