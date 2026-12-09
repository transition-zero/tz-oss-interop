"""The per-snapshot line rating Sienna has no field for.

A PLEXOS model dates a Max Rating or a Max Flow, so one line carries a different limit in
each period of the horizon. A Sienna Line states one rating and names no series against it,
so the rating holds the peak of the horizon and the share the line carries at each snapshot
rides the line companion parquet beside the extensions sidecar.

The frame stays lazy, so a series of any length crosses the hub without being read into
memory.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from interop.core.extensions import CompanionSeriesCol, LineCompanionCol
from interop.core.pipeline import State
from interop.plugins.shared.constants import StagedTimeSeriesCol
from interop.plugins.shared.plexos_constants import PlexosClass, PlexosProperty

# Max Rating is the limit of a line, and Max Flow is the limit of one that states no rating.
_RATING_PROPERTIES: tuple[str, ...] = (PlexosProperty.MAX_RATING, PlexosProperty.MAX_FLOW)
_PEAK = "peak"


@dataclass(frozen=True)
class LineSeries:
    """The companion frame, and the peak of the horizon of each line whose rating varies."""

    frame: pl.LazyFrame | None
    peak_by_line: dict[str, float]

    def find_peak(self, name: str) -> float | None:
        """The peak rating of one line, or None where the line states one rating for all time."""
        return self.peak_by_line.get(name)


NO_LINE_SERIES = LineSeries(frame=None, peak_by_line={})


def build_line_series(state: State) -> LineSeries:
    """The share of its rating each line carries, snapshot by snapshot, where the rating varies.

    A line that dates both a Max Rating and a Max Flow reads the rating, which is the limit
    PLEXOS applies.
    """
    staged = _choose_staged(state)
    if staged is None:
        return NO_LINE_SERIES
    peak_by_line = _read_peaks(staged)
    if not peak_by_line:
        return NO_LINE_SERIES
    return LineSeries(frame=_build_share_frame(staged, peak_by_line), peak_by_line=peak_by_line)


def _choose_staged(state: State) -> pl.LazyFrame | None:
    """The staged rating series, taking Max Rating over Max Flow where the model dates both."""
    for plexos_property in _RATING_PROPERTIES:
        staged = state.source_time_series.get((PlexosClass.LINE, plexos_property))
        if staged is not None:
            return staged
    return None


def _read_peaks(staged: pl.LazyFrame) -> dict[str, float]:
    """The highest rating each line reaches in the horizon, which is one row per line."""
    peaks = (
        staged.group_by(StagedTimeSeriesCol.COMPONENT)
        .agg(pl.col(StagedTimeSeriesCol.VALUE).max().alias(_PEAK))
        .collect()
    )
    return {
        name: float(peak)
        for name, peak in zip(
            peaks[StagedTimeSeriesCol.COMPONENT].to_list(), peaks[_PEAK].to_list(), strict=True
        )
        if peak and peak > 0.0
    }


def _build_share_frame(staged: pl.LazyFrame, peak_by_line: dict[str, float]) -> pl.LazyFrame:
    """Each staged rating, as the share of the peak of its own line."""
    peaks = pl.LazyFrame(
        {
            StagedTimeSeriesCol.COMPONENT: list(peak_by_line),
            _PEAK: list(peak_by_line.values()),
        }
    )
    return (
        staged.join(peaks, on=StagedTimeSeriesCol.COMPONENT, how="inner")
        .rename({StagedTimeSeriesCol.SNAPSHOT: CompanionSeriesCol.SNAPSHOT})
        .select(
            pl.col(CompanionSeriesCol.SNAPSHOT),
            pl.col(StagedTimeSeriesCol.COMPONENT).alias(CompanionSeriesCol.NAME),
            (pl.col(StagedTimeSeriesCol.VALUE) / pl.col(_PEAK)).alias(LineCompanionCol.S_MAX_PU),
        )
    )
