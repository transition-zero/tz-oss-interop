"""The hours that every series of a Sienna system covers.

Each TimeSeriesAssociation of one system covers the same snapshots, so one staged series
states the window of the whole system. A system can hold no series of its own and still hold
the companion parquet of a sidecar record, whose snapshots are the hours of that system, so
the reader takes the first frame of either kind. The reader aggregates the snapshot column
rather than collecting it, because a real system holds billions of rows.
"""

from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

import polars as pl

from interop.core.extensions import CompanionSeriesCol
from interop.core.pipeline import State
from interop.plugins.shared.constants import StagedTimeSeriesCol

_FIRST_COL = "first"
_LAST_COL = "last"
_COUNT_COL = "count"
_SECONDS_PER_HOUR = 3600.0
_ONE_SNAPSHOT_HOURS = 1.0
# How many timeslices of the calendar the series of one component states an hour for.
_COVERED = "covered_timeslices"
# The count of a component whose series shares no hour with the calendar.
_NO_TIMESLICE = 0


class SeriesWindow(NamedTuple):
    """The first and the last snapshot of the series, and how many snapshots it holds."""

    first_timestamp: datetime
    last_timestamp: datetime
    snapshots: int

    @property
    def covered_hours(self) -> float:
        """The hours that the snapshots cover, which is their span plus one step.

        The step is the span divided by the steps between the first snapshot and the last, so
        a series of one snapshot covers one hour.
        """
        if self.snapshots < 2:
            return _ONE_SNAPSHOT_HOURS
        span = (self.last_timestamp - self.first_timestamp).total_seconds() / _SECONDS_PER_HOUR
        return span * self.snapshots / (self.snapshots - 1)


def _find_snapshots(state: State) -> pl.LazyFrame | None:
    """One frame whose snapshot column holds the hours of the system, or None where none does.

    A staged series states its snapshots under one column name and the companion parquet of a
    sidecar record under another, so the reader renames the second.
    """
    staged = next(iter(state.source_time_series.values()), None)
    if staged is not None:
        return staged.select(pl.col(StagedTimeSeriesCol.SNAPSHOT))
    companion = next(iter(state.source_extension_series.values()), None)
    if companion is None:
        return None
    return companion.select(pl.col(CompanionSeriesCol.SNAPSHOT).alias(StagedTimeSeriesCol.SNAPSHOT))


def find_series_window(state: State) -> SeriesWindow | None:
    """The window of the staged series; None for a system that states no series."""
    staged = _find_snapshots(state)
    if staged is None:
        return None
    # `list_series_snapshots` drops a null before it counts, and a window of more snapshots
    # than that list holds would invent a timeslice that no snapshot of the series states.
    summary = staged.select(
        pl.col(StagedTimeSeriesCol.SNAPSHOT).min().alias(_FIRST_COL),
        pl.col(StagedTimeSeriesCol.SNAPSHOT).max().alias(_LAST_COL),
        pl.col(StagedTimeSeriesCol.SNAPSHOT).drop_nulls().n_unique().alias(_COUNT_COL),
    ).collect()
    return _find_window(summary)


def _find_window(summary: pl.DataFrame) -> SeriesWindow | None:
    first = summary.item(0, _FIRST_COL)
    last = summary.item(0, _LAST_COL)
    snapshots = summary.item(0, _COUNT_COL)
    if first is None or last is None or not snapshots:
        return None
    return SeriesWindow(first, last, int(snapshots))


def list_series_snapshots(state: State) -> list[datetime]:
    """Every distinct snapshot of the staged series, in time order.

    The column is read as an aggregate, so a system of billions of rows gives one row for
    each hour and not one for each value.
    """
    staged = _find_snapshots(state)
    if staged is None:
        return []
    snapshots = (
        staged.select(pl.col(StagedTimeSeriesCol.SNAPSHOT))
        .drop_nulls()
        .unique()
        .sort(StagedTimeSeriesCol.SNAPSHOT)
        .collect()
    )
    return snapshots[StagedTimeSeriesCol.SNAPSHOT].to_list()


def build_short_series(
    series: pl.LazyFrame, hours: pl.DataFrame, component: str, timeslice: str
) -> dict[str, int]:
    """Each component of `series` that states an hour for fewer timeslices than `hours` holds.

    A component of a shorter series keeps the hours that it states, and the hours it does not
    state take the default of the parameter: a capacity factor of 1 and no demand. So the
    caller reports the component and writes nothing from its series.

    A component whose series shares no hour with the calendar covers 0 timeslices. It states a
    series, so a caller that builds one value for each component of no series leaves it out
    too, and the written model then holds no value of that component at all.
    """
    whole = hours.select(pl.col(timeslice).n_unique()).item()
    covered = _build_covered_timeslices(series, hours, component, timeslice)
    short = covered.filter(pl.col(_COVERED) < whole)
    return dict(zip(short[component].to_list(), short[_COVERED].to_list(), strict=True))


def _build_covered_timeslices(
    series: pl.LazyFrame, hours: pl.DataFrame, component: str, timeslice: str
) -> pl.DataFrame:
    """How many timeslices of the calendar each component of the series states an hour for."""
    stated = series.select(pl.col(component)).unique()
    matched = (
        series.join(hours.lazy(), on=StagedTimeSeriesCol.SNAPSHOT, how="inner")
        .group_by(component)
        .agg(pl.col(timeslice).n_unique().alias(_COVERED))
    )
    return (
        stated.join(matched, on=component, how="left")
        .with_columns(pl.col(_COVERED).fill_null(_NO_TIMESLICE))
        .collect()
    )
