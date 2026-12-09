"""The per-snapshot line rating Sienna has no field for.

A PLEXOS model dates a Max Rating or a Max Flow, so one line carries a different limit in
each period of the horizon. A Sienna Line states one rating and names no series against it,
so the rating holds the peak of the horizon and the share the line carries at each snapshot
rides the line companion parquet beside the extensions sidecar.

Each line states its own limit, so the peak of a line comes from the property that limits
that line and from no other. A line that carries no share series puts no row in the
parquet, because a reader of the parquet applies every row it holds.

The tables stay lazy, so a series of any length crosses the hub without being read into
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
    """The staged rating series of each property, and the peak each line reaches in one."""

    table_by_property: dict[str, pl.LazyFrame]
    peak_by_line: dict[tuple[str, str], float]

    def find_peak(self, name: str, plexos_property: str) -> float | None:
        """The peak of one line in one property, or None where the model dates neither."""
        return self.peak_by_line.get((name, plexos_property))

    def build_share_table(self, series_property_by_line: dict[str, str]) -> pl.LazyFrame | None:
        """The share of its peak each named line carries, snapshot by snapshot.

        Each line names the one rating property its series comes from, so a line that
        states a Max Rating never takes the series of its own Max Flow.
        """
        grouped = _group_by_property(series_property_by_line)
        if not grouped:
            return None
        return pl.concat(
            self._build_property_shares(plexos_property, names)
            for plexos_property, names in grouped.items()
        )

    def _build_property_shares(self, plexos_property: str, names: list[str]) -> pl.LazyFrame:
        """Each staged value of one property, as the share of the peak of its own line."""
        peaks = pl.LazyFrame(
            {
                StagedTimeSeriesCol.COMPONENT: names,
                _PEAK: [self.peak_by_line[(name, plexos_property)] for name in names],
            }
        )
        return (
            self.table_by_property[plexos_property]
            .join(peaks, on=StagedTimeSeriesCol.COMPONENT, how="inner")
            .rename({StagedTimeSeriesCol.SNAPSHOT: CompanionSeriesCol.SNAPSHOT})
            .select(
                pl.col(CompanionSeriesCol.SNAPSHOT),
                pl.col(StagedTimeSeriesCol.COMPONENT).alias(CompanionSeriesCol.NAME),
                (pl.col(StagedTimeSeriesCol.VALUE) / pl.col(_PEAK)).alias(
                    LineCompanionCol.S_MAX_PU
                ),
            )
        )


NO_LINE_SERIES = LineSeries(table_by_property={}, peak_by_line={})


def build_line_series(state: State) -> LineSeries:
    """The staged rating series of every line, with the peak of each line in each property."""
    table_by_property = _build_staged_tables(state)
    if not table_by_property:
        return NO_LINE_SERIES
    peak_by_line: dict[tuple[str, str], float] = {}
    for plexos_property, staged in table_by_property.items():
        peak_by_line |= _build_peaks(staged, plexos_property)
    return LineSeries(table_by_property=table_by_property, peak_by_line=peak_by_line)


def _build_staged_tables(state: State) -> dict[str, pl.LazyFrame]:
    """The staged series of each rating property the model dates against a line."""
    staged_by_property = {
        plexos_property: state.source_time_series.get((PlexosClass.LINE, plexos_property))
        for plexos_property in _RATING_PROPERTIES
    }
    return {
        plexos_property: staged
        for plexos_property, staged in staged_by_property.items()
        if staged is not None
    }


def _build_peaks(staged: pl.LazyFrame, plexos_property: str) -> dict[tuple[str, str], float]:
    """The highest value each line reaches in one property, which is one row per line."""
    peaks = (
        staged.group_by(StagedTimeSeriesCol.COMPONENT)
        .agg(pl.col(StagedTimeSeriesCol.VALUE).max().alias(_PEAK))
        .collect()
    )
    return {
        (name, plexos_property): float(peak)
        for name, peak in zip(
            peaks[StagedTimeSeriesCol.COMPONENT].to_list(), peaks[_PEAK].to_list(), strict=True
        )
        if peak and peak > 0.0
    }


def _group_by_property(series_property_by_line: dict[str, str]) -> dict[str, list[str]]:
    """The lines that carry a series, grouped by the property each one's series comes from."""
    grouped: dict[str, list[str]] = {}
    for name, plexos_property in series_property_by_line.items():
        grouped.setdefault(plexos_property, []).append(name)
    return grouped
