"""The per-snapshot line rating Sienna has no field for.

A PLEXOS model dates a Max Rating or a Max Flow, so one line carries a different limit in
each period of the horizon. A Sienna Line states one rating and names no series against it,
so the rating holds the peak of the horizon, and the line companion parquet beside the
extensions sidecar holds the share the line carries at each snapshot.

Each line states its own limit, so the peak of a line comes from the property that limits
that line and from no other. A line that carries no share series puts no row in the
parquet, because a reader of the parquet applies every row it holds.

The tables stay lazy, so a series of any length crosses the hub without being read into
memory.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import polars as pl

from interop.core.extensions import CompanionSeriesCol, LineCompanionCol
from interop.core.pipeline import State
from interop.plugins.shared.constants import UNSAMPLED_SENTINEL, StagedTimeSeriesCol
from interop.plugins.shared.plexos_constants import PlexosClass, PlexosProperty

# Max Rating is the limit of a line, and Max Flow is the limit of one that states no rating.
_RATING_PROPERTIES: tuple[str, ...] = (PlexosProperty.MAX_RATING, PlexosProperty.MAX_FLOW)
_PEAK = "peak"
_SAMPLES = "samples"
# A rating below zero states no flow the line can carry, and PyPSA reads a negative
# multiple as a bound that contradicts itself.
_NO_RATING: float = 0.0


@dataclass(frozen=True)
class LineSeries:
    """The staged rating series of each property, and the peak each line reaches in one."""

    table_by_property: dict[str, pl.LazyFrame]
    peak_by_line: dict[tuple[str, str], float]
    lines_below_zero: frozenset[tuple[str, str]]
    sampled_lines: frozenset[tuple[str, str]]
    unbounded_lines: frozenset[tuple[str, str]]

    def is_below_zero(self, name: str, plexos_property: str) -> bool:
        """Whether this property of the line falls below zero at some snapshot."""
        return (name, plexos_property) in self.lines_below_zero

    def is_sampled(self, name: str, plexos_property: str) -> bool:
        """Whether this property of the line states more than one replication."""
        return (name, plexos_property) in self.sampled_lines

    def is_unbounded(self, name: str, plexos_property: str) -> bool:
        """Whether this property of the line states no number at some snapshot."""
        return (name, plexos_property) in self.unbounded_lines

    def find_peak(self, name: str, plexos_property: str) -> float | None:
        """The peak of one line in one property, or None where the model dates neither."""
        return self.peak_by_line.get((name, plexos_property))

    def build_share_table(self, series_property_by_line: dict[str, str]) -> pl.LazyFrame | None:
        """The share of its peak each named line carries, snapshot by snapshot.

        Each line names the one rating property its series comes from, so a line that
        states a Max Rating never takes the series of its own Max Flow.
        """
        names_by_property = _build_names_by_property(series_property_by_line)
        if not names_by_property:
            return None
        return pl.concat(
            self._build_property_shares(plexos_property, names)
            for plexos_property, names in names_by_property.items()
        )

    def _build_property_shares(self, plexos_property: str, names: list[str]) -> pl.LazyFrame:
        """Each staged value of one property, as the share of the peak of its own line."""
        return (
            self.table_by_property[plexos_property]
            .join(
                self._build_peak_table(plexos_property, names),
                on=StagedTimeSeriesCol.COMPONENT,
                how="inner",
            )
            .rename({StagedTimeSeriesCol.SNAPSHOT: CompanionSeriesCol.SNAPSHOT})
            .select(
                pl.col(CompanionSeriesCol.SNAPSHOT),
                pl.col(StagedTimeSeriesCol.COMPONENT).alias(CompanionSeriesCol.NAME),
                _express_share(),
            )
        )

    def _build_peak_table(self, plexos_property: str, names: list[str]) -> pl.LazyFrame:
        """The peak each named line reaches in one property, as a table to join on."""
        return pl.LazyFrame(
            {
                StagedTimeSeriesCol.COMPONENT: names,
                _PEAK: [self.peak_by_line[(name, plexos_property)] for name in names],
            }
        )


def _express_share() -> pl.Expr:
    """One staged rating, as the share of the peak of its own line."""
    return (pl.col(StagedTimeSeriesCol.VALUE).clip(lower_bound=_NO_RATING) / pl.col(_PEAK)).alias(
        LineCompanionCol.S_MAX_PU
    )


NO_LINE_SERIES = LineSeries(
    table_by_property={},
    peak_by_line={},
    lines_below_zero=frozenset(),
    sampled_lines=frozenset(),
    unbounded_lines=frozenset(),
)


def build_line_series(state: State) -> LineSeries:
    """The staged rating series of every line, with the peak of each line in each property.

    A property that states no number at some snapshot holds no share, so it keeps no peak
    either, whatever the numbers of its other snapshots reach.
    """
    table_by_property = _build_staged_tables(state)
    if not table_by_property:
        return NO_LINE_SERIES
    peak_by_line: dict[tuple[str, str], float] = {}
    below_zero: set[tuple[str, str]] = set()
    sampled: set[tuple[str, str]] = set()
    unbounded: set[tuple[str, str]] = set()
    for plexos_property, staged in table_by_property.items():
        peak_by_line |= _build_peaks(staged, plexos_property)
        below_zero |= _build_keys(staged, plexos_property, _express_below_zero())
        sampled |= _build_sampled_keys(staged, plexos_property)
        unbounded |= _build_keys(staged, plexos_property, _express_unbounded())
    return LineSeries(
        table_by_property=table_by_property,
        peak_by_line={key: peak for key, peak in peak_by_line.items() if key not in unbounded},
        lines_below_zero=frozenset(below_zero),
        sampled_lines=frozenset(sampled),
        unbounded_lines=frozenset(unbounded),
    )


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
    """The highest value each line reaches in one property, which is one row per line.

    A peak of zero stays, because the model states that the line carries nothing, and a
    static value of its own would otherwise give the line back a rating. A peak below zero
    is no rating a line can hold, so it takes zero and the line carries no flow. A peak that
    states no number holds no share and reaches no field, so the line keeps no peak at all.
    """
    peaks = (
        staged.group_by(StagedTimeSeriesCol.COMPONENT)
        .agg(pl.col(StagedTimeSeriesCol.VALUE).max().clip(lower_bound=_NO_RATING).alias(_PEAK))
        .collect()
    )
    return {
        (name, plexos_property): float(peak)
        for name, peak in zip(
            peaks[StagedTimeSeriesCol.COMPONENT].to_list(), peaks[_PEAK].to_list(), strict=True
        )
        if peak is not None and math.isfinite(peak)
    }


def _express_below_zero() -> pl.Expr:
    """Keeps a staged row whose value is no rating a line can hold."""
    return pl.col(StagedTimeSeriesCol.VALUE) < _NO_RATING


def _express_unbounded() -> pl.Expr:
    """Keeps a staged row whose value states no number that a share can divide by."""
    value = pl.col(StagedTimeSeriesCol.VALUE)
    return value.is_infinite() | value.is_nan()


def _build_keys(staged: pl.LazyFrame, plexos_property: str, keep: pl.Expr) -> set[tuple[str, str]]:
    """The lines of one property whose staged rows the condition keeps."""
    kept = staged.filter(keep).select(pl.col(StagedTimeSeriesCol.COMPONENT).unique()).collect()
    return {(name, plexos_property) for name in kept[StagedTimeSeriesCol.COMPONENT].to_list()}


def _build_sampled_keys(staged: pl.LazyFrame, plexos_property: str) -> set[tuple[str, str]]:
    """The lines of one property that state more than one replication.

    A companion parquet names a snapshot and a component and no replication, so a sampled
    series has no shape to travel in. No staged PLEXOS line rating carries a replication
    today, so this guard keeps a sampled one from writing two rows for one snapshot.
    """
    if StagedTimeSeriesCol.SAMPLE not in staged.collect_schema().names():
        return set()
    counted = (
        staged.with_columns(pl.col(StagedTimeSeriesCol.SAMPLE).fill_null(UNSAMPLED_SENTINEL))
        .group_by(StagedTimeSeriesCol.COMPONENT)
        .agg(pl.col(StagedTimeSeriesCol.SAMPLE).n_unique().alias(_SAMPLES))
        .filter(pl.col(_SAMPLES) > 1)
        .collect()
    )
    return {(name, plexos_property) for name in counted[StagedTimeSeriesCol.COMPONENT].to_list()}


def _build_names_by_property(series_property_by_line: dict[str, str]) -> dict[str, list[str]]:
    """The lines that carry a series, under the property that each one's series comes from."""
    names_by_property: dict[str, list[str]] = {}
    for name, plexos_property in series_property_by_line.items():
        names_by_property.setdefault(plexos_property, []).append(name)
    return names_by_property
