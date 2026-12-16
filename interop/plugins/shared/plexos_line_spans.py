"""The span a dated line property covers inside the snapshot window.

PLEXOS dates a property, so one line holds a different value in each period of the horizon.
A Sienna branch states one value for `available` and one for its limit, and holds no series
against either, so only the lowest and the highest value of the window decide what the
branch takes and what the report must name.

The staged series is read down to two numbers for each line, so nothing larger crosses into
memory.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

import polars as pl

from interop.core.pipeline import State
from interop.plugins.shared.constants import UNSAMPLED_SENTINEL, StagedTimeSeriesCol
from interop.plugins.shared.plexos_constants import PlexosClass

# The count a side of the difference takes where the model states it nowhere at all.
NOTHING_STATED: float = 0.0

_LOWEST = "lowest"
_HIGHEST = "highest"
_OPENING = "opening"
_MINUEND = "minuend"
_SUBTRAHEND = "subtrahend"
_STATIC_MINUEND = "static_minuend"
_STATIC_SUBTRAHEND = "static_subtrahend"


class ValueSpan(NamedTuple):
    """The value one line opens the window on, and the lowest and highest it reaches inside it."""

    lowest: float
    highest: float
    opening: float

    @property
    def is_steady(self) -> bool:
        """Whether the line holds one value for the whole window."""
        return self.lowest == self.highest


class DifferenceSpan(NamedTuple):
    """The span of a difference, and both sides of it where the difference is highest.

    A caller that records what it read names each side at one snapshot of the window, so the
    two numbers it names never state a difference that no snapshot holds.
    """

    span: ValueSpan
    minuend: float
    subtrahend: float


class StaticPair(NamedTuple):
    """What each side of a difference holds for a line whose model dates that side."""

    minuend: float
    subtrahend: float


def build_line_spans(state: State, plexos_property: str) -> dict[str, ValueSpan]:
    """The span of one property of each line that the model dates inside the window."""
    staged = state.source_time_series.get((PlexosClass.LINE, plexos_property))
    if staged is None:
        return {}
    return _build_spans(staged)


def build_difference_spans(
    state: State,
    minuend_property: str,
    subtrahend_property: str,
    statics: Mapping[str, StaticPair],
    subtrahend_floor: float | None = None,
) -> dict[str, DifferenceSpan]:
    """The span of one property less another, snapshot by snapshot, for each line that dates one.

    The two properties meet on the snapshot and never on the span, so the lowest of the
    difference is a number the line really holds at some snapshot. A side that the model
    replicates reads at its most favourable, because the difference answers whether the line
    is ever in service.

    A caller that reads a count the model states no value below gives `subtrahend_floor`, and
    each dated value of that side clamps at it, as the static side of the pair already does.
    """
    minuend = _find_highest_of_snapshot(state, minuend_property, _MINUEND)
    subtrahend = _find_lowest_of_snapshot(state, subtrahend_property, _SUBTRAHEND, subtrahend_floor)
    if minuend is None and subtrahend is None:
        return {}
    return _build_spans_with_sides(
        _enrich_with_difference(_build_joined_sides(minuend, subtrahend), statics)
    )


def _find_highest_of_snapshot(
    state: State, plexos_property: str, alias: str
) -> pl.LazyFrame | None:
    """The highest value this property takes at each snapshot of each line."""
    staged = state.source_time_series.get((PlexosClass.LINE, plexos_property))
    if staged is None:
        return None
    return _build_rows_by_snapshot(staged, pl.col(StagedTimeSeriesCol.VALUE).max().alias(alias))


def _find_lowest_of_snapshot(
    state: State, plexos_property: str, alias: str, floor: float | None = None
) -> pl.LazyFrame | None:
    """The lowest value this property takes at each snapshot of each line, at or above `floor`."""
    staged = state.source_time_series.get((PlexosClass.LINE, plexos_property))
    if staged is None:
        return None
    value = pl.col(StagedTimeSeriesCol.VALUE)
    if floor is not None:
        value = value.clip(lower_bound=floor)
    return _build_rows_by_snapshot(staged, value.min().alias(alias))


def _build_rows_by_snapshot(staged: pl.LazyFrame, value: pl.Expr) -> pl.LazyFrame:
    """One row for each line, sample and snapshot, which a replicated property can state twice.

    The sample stays in the key, so the two sides of a difference meet inside one sample and
    never across two of them. A series of no replication names its sample nowhere, and the
    sentinel then stands for it, because a join matches no null against another null.
    """
    return _fill_sample(staged).group_by(_list_snapshot_keys(staged)).agg(value)


def _fill_sample(staged: pl.LazyFrame) -> pl.LazyFrame:
    """The staged table, with the sentinel against each row that names no sample."""
    if StagedTimeSeriesCol.SAMPLE not in staged.collect_schema().names():
        return staged
    return staged.with_columns(pl.col(StagedTimeSeriesCol.SAMPLE).fill_null(UNSAMPLED_SENTINEL))


def _list_snapshot_keys(staged: pl.LazyFrame) -> list[str]:
    """The columns that name one value: the snapshot, and the sample where the series holds one."""
    keys = [StagedTimeSeriesCol.COMPONENT, StagedTimeSeriesCol.SNAPSHOT]
    if StagedTimeSeriesCol.SAMPLE in staged.collect_schema().names():
        keys.append(StagedTimeSeriesCol.SAMPLE)
    return keys


def _build_joined_sides(
    minuend: pl.LazyFrame | None, subtrahend: pl.LazyFrame | None
) -> pl.LazyFrame:
    """Both sides of the difference on one row for each line and snapshot."""
    if subtrahend is None:
        assert minuend is not None
        return minuend.with_columns(pl.lit(None, pl.Float64).alias(_SUBTRAHEND))
    if minuend is None:
        return subtrahend.with_columns(pl.lit(None, pl.Float64).alias(_MINUEND))
    return minuend.join(
        subtrahend,
        on=_list_join_keys(minuend, subtrahend),
        how="full",
        coalesce=True,
    )


def _list_join_keys(minuend: pl.LazyFrame, subtrahend: pl.LazyFrame) -> list[str]:
    """The columns both sides of the difference meet on, which hold the sample where both name one.

    A side that names no sample answers for every sample of the other side, so the join
    leaves the sample out where one side holds no such column.
    """
    keys = [StagedTimeSeriesCol.COMPONENT, StagedTimeSeriesCol.SNAPSHOT]
    if all(
        StagedTimeSeriesCol.SAMPLE in frame.collect_schema().names()
        for frame in (minuend, subtrahend)
    ):
        keys.append(StagedTimeSeriesCol.SAMPLE)
    return keys


def _enrich_with_difference(
    joined: pl.LazyFrame, statics: Mapping[str, StaticPair]
) -> pl.LazyFrame:
    """The difference at each snapshot, with the side the model does not date held steady."""
    return (
        joined.join(_build_static_table(statics), on=StagedTimeSeriesCol.COMPONENT, how="left")
        .with_columns(
            _express_side(_MINUEND, _STATIC_MINUEND).alias(_MINUEND),
            _express_side(_SUBTRAHEND, _STATIC_SUBTRAHEND).alias(_SUBTRAHEND),
        )
        .with_columns((pl.col(_MINUEND) - pl.col(_SUBTRAHEND)).alias(StagedTimeSeriesCol.VALUE))
    )


def _build_spans_with_sides(table: pl.LazyFrame) -> dict[str, DifferenceSpan]:
    """The span of the difference of each line, beside both sides at its highest snapshot."""
    spans = _build_spans(table)
    sides = _build_highest_sides(table)
    return {
        name: DifferenceSpan(span, *sides[name]) for name, span in spans.items() if name in sides
    }


def _build_highest_sides(table: pl.LazyFrame) -> dict[str, StaticPair]:
    """Both sides of the difference, at the snapshot where the difference is highest."""
    sides = (
        table.group_by(StagedTimeSeriesCol.COMPONENT)
        .agg(_express_at_highest(_MINUEND), _express_at_highest(_SUBTRAHEND))
        .collect()
    )
    return {
        name: StaticPair(float(minuend), float(subtrahend))
        for name, minuend, subtrahend in zip(
            sides[StagedTimeSeriesCol.COMPONENT].to_list(),
            sides[_MINUEND].to_list(),
            sides[_SUBTRAHEND].to_list(),
            strict=True,
        )
        if minuend is not None and subtrahend is not None
    }


def _express_at_highest(column: str) -> pl.Expr:
    """One side of the difference, at the first snapshot where the difference is highest.

    The snapshot breaks a tie, so two runs over the same model name the same pair.
    """
    return (
        pl.col(column)
        .sort_by(
            [StagedTimeSeriesCol.VALUE, StagedTimeSeriesCol.SNAPSHOT], descending=[True, False]
        )
        .first()
        .alias(column)
    )


def _express_side(column: str, static_column: str) -> pl.Expr:
    """One side of the difference, which falls back to the value the line states once."""
    return pl.col(column).fill_null(pl.col(static_column)).fill_null(NOTHING_STATED)


def _build_static_table(statics: Mapping[str, StaticPair]) -> pl.LazyFrame:
    """What each line states once, for the side of the difference its model does not date."""
    return pl.LazyFrame(
        {
            StagedTimeSeriesCol.COMPONENT: list(statics),
            _STATIC_MINUEND: [pair.minuend for pair in statics.values()],
            _STATIC_SUBTRAHEND: [pair.subtrahend for pair in statics.values()],
        },
        schema={
            StagedTimeSeriesCol.COMPONENT: pl.String,
            _STATIC_MINUEND: pl.Float64,
            _STATIC_SUBTRAHEND: pl.Float64,
        },
    )


def _build_spans(staged: pl.LazyFrame) -> dict[str, ValueSpan]:
    """The lowest, the highest and the opening value of each line in the staged table."""
    return _build_spans_by_line(_build_span_rows(staged))


def _build_span_rows(staged: pl.LazyFrame) -> pl.DataFrame:
    """One row for each line, holding the three numbers a span states."""
    value = pl.col(StagedTimeSeriesCol.VALUE)
    return (
        staged.sort(StagedTimeSeriesCol.SNAPSHOT)
        .group_by(StagedTimeSeriesCol.COMPONENT)
        .agg(
            value.min().alias(_LOWEST),
            value.max().alias(_HIGHEST),
            value.drop_nulls().first().alias(_OPENING),
        )
        .collect()
    )


def _build_spans_by_line(spans: pl.DataFrame) -> dict[str, ValueSpan]:
    """The span of each line, leaving out a line whose rows state nothing."""
    return {
        name: ValueSpan(float(lowest), float(highest), float(opening))
        for name, lowest, highest, opening in zip(
            spans[StagedTimeSeriesCol.COMPONENT].to_list(),
            spans[_LOWEST].to_list(),
            spans[_HIGHEST].to_list(),
            spans[_OPENING].to_list(),
            strict=True,
        )
        if lowest is not None and highest is not None and opening is not None
    }
