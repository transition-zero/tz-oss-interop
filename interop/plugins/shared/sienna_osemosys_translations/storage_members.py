"""The names of the technologies that move the energy of one OSeMOSYS storage.

A storage reaches OSeMOSYS as a member of `STORAGE`, which holds its energy, and as the
technologies that move that energy in and out of it. No Sienna field names those technologies,
so each one takes the name of its storage, an `_` and one word. A component of another type
can already hold that name, so this module also states which names the system takes.
"""

from __future__ import annotations

from typing import Any

import polars as pl

from interop.core.extensions import ConversionExtension, ExtensionLookup, GeneratorExtension
from interop.core.pipeline import State
from interop.core.reporting import EventRecorder
from interop.plugins.shared.sienna_constants import SIENNA_NAME_COLUMN, SiennaTable
from interop.plugins.shared.sienna_osemosys_translations.constants import MEMBER_NAME_SEPARATOR
from interop.plugins.shared.sienna_osemosys_translations.conversions import (
    list_conversion_technologies,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_records import (
    list_record_technologies,
)

# What a warning of the storage group counts, and what one of the reservoir group counts.
STORAGE_COUNTED_NOUN = "storage(s)"
RESERVOIR_COUNTED_NOUN = "reservoir(s)"

# The part that the name of an invented technology takes after the name of its storage.
CHARGE_NAME_PART = "charge"
DISCHARGE_NAME_PART = "discharge"
INFLOW_NAME_PART = "inflow"
# The storage link of such a technology: one unit of its activity moves one MWh of the energy.
WHOLE_LINK = 1.0


def build_charge_technology(storage: str) -> str:
    """The name of the technology that charges one storage."""
    return f"{storage}{MEMBER_NAME_SEPARATOR}{CHARGE_NAME_PART}"


def build_discharge_technology(storage: str) -> str:
    """The name of the technology that discharges one storage."""
    return f"{storage}{MEMBER_NAME_SEPARATOR}{DISCHARGE_NAME_PART}"


def build_inflow_technology(storage: str) -> str:
    """The name of the technology that puts the inflow of one reservoir into its storage."""
    return f"{storage}{MEMBER_NAME_SEPARATOR}{INFLOW_NAME_PART}"


# Each staged table whose rows reach a technology of the written model under their own name.
TAKEN_NAME_TABLES: tuple[str, ...] = (
    SiennaTable.GENERATORS,
    SiennaTable.LINES,
    SiennaTable.LINKS,
)


def list_taken_technology_names(state: State, recorder: EventRecorder) -> frozenset[str]:
    """Each name that a component or a sidecar record gives a technology of the written model.

    A `conversion` record and a `generator` record each name a technology that no Sienna
    component holds, so an invented name that such a record already holds is taken too.
    """
    staged = frozenset(
        str(name)
        for table_key in TAKEN_NAME_TABLES
        for name in _list_names(state, table_key)
        if name is not None
    )
    return (
        staged
        | list_conversion_technologies(state, read_conversion_records(state, recorder))
        | list_record_technologies(read_generator_records(state, recorder))
    )


def read_generator_records(
    state: State, recorder: EventRecorder
) -> ExtensionLookup[GeneratorExtension]:
    """The `generator` records of the sidecar, under a reader of the asking step."""
    return state.extension_reader(recorder).read(GeneratorExtension)


def read_conversion_records(
    state: State, recorder: EventRecorder
) -> ExtensionLookup[ConversionExtension]:
    """The `conversion` records of the sidecar, under a reader of the asking step."""
    return state.extension_reader(recorder).read(ConversionExtension)


def _list_names(state: State, table_key: str) -> list[Any]:
    """The name of each row of one staged table, or nothing where the system holds no such table."""
    table = state.source_topology.get(table_key)
    if table is None or SIENNA_NAME_COLUMN not in table.collect_schema().names():
        return []
    return list(table.select(pl.col(SIENNA_NAME_COLUMN)).collect().to_series())


def express_are_names_free(
    name_column: str, parts: tuple[str, ...], taken: frozenset[str]
) -> pl.Expr:
    """Whether no technology that the leg names after a row takes the name of another component.

    Two components on one technology give it the rows of both, and no row of the written model
    shows that, so the caller drops the row that the leg invents a name for.
    """
    free = pl.lit(True)
    for part in parts:
        invented = pl.col(name_column) + pl.lit(f"{MEMBER_NAME_SEPARATOR}{part}")
        free = free & ~invented.is_in(list(taken))
    return free
