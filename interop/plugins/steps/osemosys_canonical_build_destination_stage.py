"""Builds the canonical OSeMOSYS tables that a destination sink writes.

A format conversion run carries the staged tables across unchanged. A run whose own steps build
the destination tables keeps what those steps wrote. Either way the `default_from` of each
parameter becomes a number, so the sink that writes the model makes no decision.
"""

from __future__ import annotations

from typing import ClassVar

import polars as pl
from pydantic import BaseModel

from interop.core.pipeline import State, TranslationStep
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.canonical_stage import (
    CanonicalTable,
    list_canonical_tables,
    list_destination_canonical_tables,
    set_destination_canonical_table,
)
from interop.plugins.shared.osemosys_canonical.constants import (
    MetadataColumn,
    MetadataTable,
    TableKind,
)
from interop.plugins.shared.osemosys_canonical.resolved_defaults import build_resolved_defaults


class OsemosysCanonicalBuildDestinationStage(TranslationStep):
    name: ClassVar[str] = "osemosys_canonical_build_destination_stage"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def __init__(self, recorder: ScopedRecorder) -> None:
        self._recorder = recorder

    def run(self, state: State, params: BaseModel | None) -> State:
        for canonical in list_canonical_tables(state):
            set_destination_canonical_table(state, canonical)
        defaults = _find_destination_defaults(state)
        if defaults is not None:
            table = defaults.table.collect()
            keyed = _build_keyed_parameters(state, _build_named_sources(table))
            resolved = build_resolved_defaults(table, keyed, self._recorder)
            set_destination_canonical_table(state, defaults._replace(table=resolved.lazy()))
        return state


def _build_named_sources(defaults: pl.DataFrame) -> frozenset[str]:
    """Each parameter that another parameter takes its default from."""
    named = defaults[MetadataColumn.DEFAULT_FROM].drop_nulls().unique()
    return frozenset(str(name) for name in named)


def _build_keyed_parameters(state: State, named: frozenset[str]) -> frozenset[str]:
    """Each parameter that a `default_from` names and whose own table states a row.

    Only a parameter that a `default_from` names can lose a keyed value, so the count of the
    rows of every other parameter would read a lazy table that no report needs.
    """
    return frozenset(
        canonical.name
        for canonical in list_destination_canonical_tables(state)
        if canonical.kind is TableKind.PARAMETER
        and canonical.name in named
        and canonical.table.select(pl.len()).collect().item() > 0
    )


def _find_destination_defaults(state: State) -> CanonicalTable | None:
    found = (
        canonical
        for canonical in list_destination_canonical_tables(state)
        if canonical.kind is TableKind.METADATA and canonical.name == MetadataTable.DEFAULTS
    )
    return next(found, None)
