"""The hours that every series of a Sienna system covers.

Each TimeSeriesAssociation of one system covers the same snapshots, so one staged series
states the window of the whole system. The reader aggregates the snapshot column rather than
collecting it, because a real system holds billions of rows.
"""

from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

import polars as pl

from interop.core.pipeline import State
from interop.plugins.shared.constants import StagedTimeSeriesCol

_FIRST_COL = "first"
_LAST_COL = "last"
_COUNT_COL = "count"
_SECONDS_PER_HOUR = 3600.0
_ONE_SNAPSHOT_HOURS = 1.0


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


def find_series_window(state: State) -> SeriesWindow | None:
    """The window of the staged series; None for a system that states no series."""
    staged = next(iter(state.source_time_series.values()), None)
    if staged is None:
        return None
    summary = staged.select(
        pl.col(StagedTimeSeriesCol.SNAPSHOT).min().alias(_FIRST_COL),
        pl.col(StagedTimeSeriesCol.SNAPSHOT).max().alias(_LAST_COL),
        pl.col(StagedTimeSeriesCol.SNAPSHOT).n_unique().alias(_COUNT_COL),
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
    staged = next(iter(state.source_time_series.values()), None)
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
