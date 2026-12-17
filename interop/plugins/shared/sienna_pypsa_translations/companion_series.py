"""Reading a companion parquet back onto the PyPSA components it describes.

A value a Sienna component has no field for travels in the extensions sidecar. Where that
value changes from snapshot to snapshot it travels in a parquet beside the sidecar instead,
one column per field. This is how a hop into PyPSA reads such a column: it stages the
column like any source series, so the sink streams it the way it streams every profile.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import polars as pl

from interop.core.extensions import CompanionSeriesCol, ExtensionKind
from interop.core.pipeline import State
from interop.plugins.shared.constants import StagedTimeSeriesCol
from interop.plugins.shared.pypsa_constants import ReverseTimeSeriesMetadataCol
from interop.plugins.shared.pypsa_time_series import (
    append_metadata,
    metadata_row,
    series_components,
    series_timing,
)
from interop.ports.warning_text import name_a_few

log = logging.getLogger(__name__)

# The fewest snapshots a column needs before its step can skip one.
_TWO_SNAPSHOTS = 2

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
        if not _is_evenly_spaced(staged):
            _warn_unevenly_spaced(one, staged)
            continue
        state.source_time_series[one.key] = staged
        rows = _companion_metadata(staged, one, written)
        read.update(row[ReverseTimeSeriesMetadataCol.COMPONENT_NAME] for row in rows)
        append_metadata(state, rows)
    return frozenset(read)


def _is_evenly_spaced(staged: pl.LazyFrame) -> bool:
    """Whether one step separates every two snapshots of the column.

    The network holds one snapshot index, which a first snapshot, a step and a length state,
    so a column whose snapshots skip a step would reach the network on the wrong dates.
    """
    snapshots = (
        staged.select(StagedTimeSeriesCol.SNAPSHOT)
        .drop_nulls()
        .unique()
        .sort(StagedTimeSeriesCol.SNAPSHOT)
        .collect(engine="streaming")[StagedTimeSeriesCol.SNAPSHOT]
    )
    if snapshots.len() < _TWO_SNAPSHOTS:
        return True
    steps = snapshots.diff().drop_nulls().unique()
    return steps.len() == 1


def _warn_unevenly_spaced(one: CompanionColumn, staged: pl.LazyFrame) -> None:
    """Say that a column of uneven snapshots reaches no component of the network."""
    log.warning(
        "sienna-to-pypsa: the %s column of the companion series skips a snapshot, and a PyPSA "
        "column holds one step for the whole run, so each component it names keeps its static "
        "value instead. Each one: %s",
        one.column,
        name_a_few(sorted(series_components(staged))),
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
    staged: pl.LazyFrame, one: CompanionColumn, written: dict[str, float]
) -> list[dict[str, Any]]:
    """One metadata row for each component the column names, which the hop wrote."""
    named = series_components(staged)
    if not named:
        return []
    timing = series_timing(staged)
    return [
        metadata_row(
            component_table=one.component_table,
            component_name=name,
            attribute=one.attribute,
            source_owner_type=COMPANION_OWNER,
            source_series_name=one.column,
            scaling_factor=written[name],
            timing=timing,
        )
        for name in named
    ]
