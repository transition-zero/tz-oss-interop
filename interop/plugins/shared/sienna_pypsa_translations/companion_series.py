"""Reading a companion parquet back onto the PyPSA components it describes.

A value a Sienna component has no field for travels in the extensions sidecar. Where that
value changes from snapshot to snapshot it travels in a parquet beside the sidecar instead,
one column per field. This is how a hop into PyPSA reads such a column: it stages the
column like any source series, so the sink streams it the way it streams every profile.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import polars as pl

from interop.core.extensions import CompanionSeriesCol, ExtensionKind
from interop.core.pipeline import State
from interop.plugins.shared.constants import StagedTimeSeriesCol
from interop.plugins.shared.pypsa_constants import (
    DEFAULT_TS_RESOLUTION_SECONDS,
    ReverseTimeSeriesMetadataCol,
)
from interop.plugins.shared.pypsa_time_series import (
    append_metadata,
    metadata_row,
)
from interop.ports.warning_text import name_a_few

log = logging.getLogger(__name__)

# The owner every staged companion column takes. No Sienna component names these values, so
# the key is the reading hop's own.
COMPANION_OWNER = "extensions_companion"


@dataclass(frozen=True)
class CompanionColumn:
    """One column of a companion parquet, and the PyPSA attribute it fills."""

    column: str
    component_table: str
    attribute: str

    @property
    def key(self) -> tuple[str, str]:
        """The key the column takes in ``State.source_time_series`` once staged."""
        return (COMPANION_OWNER, self.column)


def stage_companion_columns(
    state: State,
    kind: ExtensionKind,
    columns: tuple[CompanionColumn, ...],
    written: dict[str, float],
) -> frozenset[str]:
    """Stage each companion column, for each written component, times its scaling factor.

    The components that a staged column answers for come back, so a caller sees which of the
    components that named a series read no value from one.
    """
    frame = state.source_extension_series.get(kind)
    if frame is None:
        return frozenset()
    held = set(frame.collect_schema().names())
    read: set[str] = set()
    for one in columns:
        if one.column not in held:
            continue
        staged = _staged_column(frame, one.column, written)
        timings = _build_timing_by_component(staged)
        skipping = sorted(name for name, timing in timings.items() if timing.skips_a_step)
        if skipping:
            _warn_unevenly_spaced(one, skipping)
        steady = {name: timing for name, timing in timings.items() if not timing.skips_a_step}
        if not steady:
            continue
        state.source_time_series[one.key] = _drop_components(staged, skipping)
        rows = _companion_metadata(one, written, steady)
        read.update(row[ReverseTimeSeriesMetadataCol.COMPONENT_NAME] for row in rows)
        append_metadata(state, rows)
    return frozenset(read)


@dataclass(frozen=True)
class _Timing:
    """When the series of one component starts, how far its snapshots sit apart, and how many."""

    resolution_seconds: int
    initial: str
    length: int
    skips_a_step: bool

    @property
    def row_timing(self) -> tuple[int, str, int]:
        """The timing in the shape a metadata row states it."""
        return (self.resolution_seconds, self.initial, self.length)


def _build_timing_by_component(staged: pl.LazyFrame) -> dict[str, _Timing]:
    """The timing of the series of each component the column names.

    The network holds one snapshot index for each component, which a first snapshot, a step
    and a length state. The components of one column name snapshots of their own, so a column
    whose snapshots are evenly spaced together can still hold a component whose own snapshots
    skip a step, and such a component would reach the network on the wrong dates.
    """
    grouped = (
        staged.drop_nulls(StagedTimeSeriesCol.SNAPSHOT)
        .group_by(StagedTimeSeriesCol.COMPONENT)
        .agg(pl.col(StagedTimeSeriesCol.SNAPSHOT).unique().sort())
        .collect(engine="streaming")
    )
    return {
        row[StagedTimeSeriesCol.COMPONENT]: _build_timing(row[StagedTimeSeriesCol.SNAPSHOT])
        for row in grouped.iter_rows(named=True)
    }


def _build_timing(snapshots: list[datetime]) -> _Timing:
    """The timing one component's snapshots state, which one step must separate."""
    steps = {later - earlier for earlier, later in zip(snapshots, snapshots[1:], strict=False)}
    resolution = int(min(steps).total_seconds()) if steps else DEFAULT_TS_RESOLUTION_SECONDS
    return _Timing(
        resolution_seconds=resolution,
        initial=snapshots[0].isoformat(),
        length=len(snapshots),
        skips_a_step=len(steps) > 1,
    )


def _drop_components(staged: pl.LazyFrame, names: list[str]) -> pl.LazyFrame:
    """The staged column, without the rows of the components it does not reach."""
    if not names:
        return staged
    return staged.filter(pl.col(StagedTimeSeriesCol.COMPONENT).is_in(names).not_())


def _warn_unevenly_spaced(one: CompanionColumn, names: list[str]) -> None:
    """Say that a component of uneven snapshots reaches no column of the network."""
    log.warning(
        "sienna-to-pypsa: the %s column of the companion series skips a snapshot, and a PyPSA "
        "column holds one step for the whole run, so each component it names keeps its static "
        "value instead. Each one: %s",
        one.column,
        name_a_few(names),
    )


def _staged_column(frame: pl.LazyFrame, column: str, written: dict[str, float]) -> pl.LazyFrame:
    """One companion column, in the shape every staged source series takes.

    A row that names a component the hop did not write reaches no column of the network, and
    the snapshots of the staged column state the window of every series in it, so such a row
    leaves the column before the window is read.
    """
    return (
        frame.filter(
            pl.col(column).is_not_null(),
            pl.col(CompanionSeriesCol.NAME).is_in(list(written)),
        )
        .select(
            pl.col(CompanionSeriesCol.SNAPSHOT).alias(StagedTimeSeriesCol.SNAPSHOT),
            pl.col(CompanionSeriesCol.NAME).alias(StagedTimeSeriesCol.COMPONENT),
            pl.col(column).alias(StagedTimeSeriesCol.VALUE),
        )
        .sort(StagedTimeSeriesCol.COMPONENT, StagedTimeSeriesCol.SNAPSHOT)
    )


def _companion_metadata(
    one: CompanionColumn, written: dict[str, float], steady: dict[str, _Timing]
) -> list[dict[str, Any]]:
    """One metadata row for each component the column names, each on its own timing."""
    return [
        metadata_row(
            component_table=one.component_table,
            component_name=name,
            attribute=one.attribute,
            source_owner_type=COMPANION_OWNER,
            source_series_name=one.column,
            scaling_factor=written[name],
            timing=timing.row_timing,
        )
        for name, timing in steady.items()
    ]
