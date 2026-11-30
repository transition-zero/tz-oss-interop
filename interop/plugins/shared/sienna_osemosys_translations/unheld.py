"""The parts of a Sienna system that an OSeMOSYS model cannot hold.

OSeMOSYS balances each fuel over a region and a timeslice. It holds no voltage, so a
transformer that steps between two voltages of one region moves nothing that the model
states. It holds no reserve of its own, so a component that contributes to a service states
nothing that a parameter keys, and a supplemental attribute such as a forced outage states
nothing either.

The source stages each of these, so the leg reports each one rather than the source losing it
in silence. Each report names at most three components and counts the rest.

PowerSystems.jl names a component once for each concrete type, so two components of two types
can share one name. OSeMOSYS holds one flat `TECHNOLOGY` set and one flat `FUEL` set, so the
written model cannot tell those two apart and the rows of one key join the other. The leg
reports each shared name, because the written model is wrong in a way no row of it shows.
"""

from __future__ import annotations

import logging
from itertools import groupby
from typing import Any

import polars as pl

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.constants import STORAGE, TECHNOLOGY
from interop.plugins.shared.sienna_constants import (
    SIENNA_ID_COLUMN,
    SIENNA_NAME_COLUMN,
    SiennaComponent,
    SiennaGeneratorCol,
    SiennaStagedAssociationCol,
    SiennaTable,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_component_skipped,
    build_not_mapped,
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.storage_members import (
    build_charge_technology,
    build_discharge_technology,
    build_inflow_technology,
)
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

_TRANSFORMER_NOTE = (
    "OSeMOSYS balances a fuel over a region and holds no voltage, so a transformer between "
    "two voltages of one region moves nothing that the written model states"
)
_COMPONENT_NOTE = (
    "the written model holds no technology, no fuel and no storage for a component of this "
    "type, so the component reaches no set member of the written model"
)
_SERVICE_NOTE = (
    "OSeMOSYS holds a reserve as a policy over a region and not as a service that a component "
    "contributes to, so this contribution reaches no parameter of the written model"
)
_ATTRIBUTE_NOTE = (
    "OSeMOSYS holds no supplemental attribute of a technology, so this attribute reaches no "
    "parameter of the written model"
)

_SHARED_NAME_NOTE = (
    "two Sienna components of two types reach this member of the {set_name} set of the written "
    "model, which is flat, so the rows of one component join the rows of the other and the "
    "values of both are wrong"
)
_SHARED_NAME_WARNING = (
    "%s: %d member(s) of a set of the written model are reached by more than one Sienna "
    "component, and a flat set cannot tell two components apart: %s"
)

_TRANSFORMER_WARNING = (
    "%s: %d transformer(s) step between two voltages, which OSeMOSYS does not hold, so each "
    "is left out: %s"
)
_COMPONENT_WARNING = "%s: %d %s(s) have no OSeMOSYS counterpart, so each is left out: %s"
_SERVICE_WARNING = (
    "%s: %d component(s) contribute to a service of the type %s, which OSeMOSYS holds as a "
    "policy over a region, so each contribution is left out: %s"
)
_ATTRIBUTE_WARNING = (
    "%s: %d component(s) state an attribute of the type %s, which OSeMOSYS does not hold, so "
    "each is left out: %s"
)


def report_unheld(state: State, recorder: ScopedRecorder) -> None:
    """Record and warn about each part of the system that the written model cannot hold."""
    _report_transformers(state, recorder)
    _report_other_components(state, recorder)
    _report_service_members(state, recorder)
    _report_attribute_owners(state, recorder)
    _report_shared_names(state, recorder)


# The staged tables whose rows reach one member of the TECHNOLOGY set, by the name that each
# gives that member: a generator and a line give their own name, and a storage and a reservoir
# name the technologies that charge and discharge them.
_TECHNOLOGY_TABLES: tuple[str, ...] = (
    SiennaTable.GENERATORS,
    SiennaTable.LINES,
    SiennaTable.LINKS,
    SiennaTable.STORAGE,
    SiennaTable.RESERVOIRS,
)
# The staged tables whose rows reach one member of the STORAGE set.
_STORAGE_TABLES: tuple[str, ...] = (SiennaTable.STORAGE, SiennaTable.RESERVOIRS)
# Each set of the written model that two components can collide in, and the tables behind it.
_NAMED_SETS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (TECHNOLOGY, _TECHNOLOGY_TABLES),
    (STORAGE, _STORAGE_TABLES),
)


def _report_shared_names(state: State, recorder: ScopedRecorder) -> None:
    """Each member of a set that two Sienna components reach, which the model cannot tell apart.

    A set of the written model is flat, so two components whose names reach one member of it
    share every row of every parameter that keys by that member. Two components that reach
    two different sets collide in nothing, so a load and a generator of one name are no clash.
    """
    shared = [
        (set_name, name, types)
        for set_name, tables in _NAMED_SETS
        for name, types in sorted(_build_types_by_name(state, tables).items())
        if len(types) > 1
    ]
    for set_name, name, types in shared:
        source = build_sienna_source(", ".join(sorted(types)), name, SIENNA_NAME_COLUMN, name)
        recorder.append(build_not_mapped([source], _SHARED_NAME_NOTE.format(set_name=set_name)))
    if shared:
        names = [f"{set_name} {name}" for set_name, name, _ in shared]
        log.warning(
            _SHARED_NAME_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names)
        )


def _build_types_by_name(state: State, tables: tuple[str, ...]) -> dict[str, set[str]]:
    """The Sienna types behind each member that `tables` name, by that member's name."""
    held: dict[str, set[str]] = {}
    for table_key in tables:
        for row in _list_rows(state, table_key, SIENNA_NAME_COLUMN):
            name = row.get(SIENNA_NAME_COLUMN)
            if name is None:
                continue
            found = str(row.get(SiennaGeneratorCol.SIENNA_TYPE) or table_key)
            for member in _list_member_names(str(name), table_key, tables):
                held.setdefault(member, set()).add(found)
    return held


def _list_member_names(name: str, table_key: str, tables: tuple[str, ...]) -> list[str]:
    """The members of the set that one component reaches, under the name of each.

    A storage and a reservoir reach a member of the `STORAGE` set under their own name, and
    members of the `TECHNOLOGY` set under the names that the leg gives the technologies that
    charge and discharge them.
    """
    if tables is _STORAGE_TABLES:
        return [name]
    if table_key == SiennaTable.STORAGE:
        return [build_charge_technology(name), build_discharge_technology(name)]
    if table_key == SiennaTable.RESERVOIRS:
        return [build_inflow_technology(name)]
    return [name]


def _report_transformers(state: State, recorder: ScopedRecorder) -> None:
    rows = _list_rows(state, SiennaTable.TRANSFORMERS, SIENNA_NAME_COLUMN)
    if not rows:
        return
    names = [_build_name(row) for row in rows]
    for name in names:
        source = build_sienna_source(
            SiennaComponent.TWO_WINDING_TRANSFORMER, name, SIENNA_NAME_COLUMN, name
        )
        recorder.append(build_component_skipped([source], _TRANSFORMER_NOTE))
    log.warning(
        _TRANSFORMER_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(sorted(names))
    )


def _report_other_components(state: State, recorder: ScopedRecorder) -> None:
    rows = _list_rows(state, SiennaTable.OTHER_COMPONENTS, SiennaGeneratorCol.SIENNA_TYPE)
    for sienna_type, group in groupby(rows, key=lambda row: row[SiennaGeneratorCol.SIENNA_TYPE]):
        names = [_build_name(row) for row in group]
        for name in names:
            source = build_sienna_source(str(sienna_type), name, SIENNA_NAME_COLUMN, name)
            recorder.append(build_component_skipped([source], _COMPONENT_NOTE))
        log.warning(
            _COMPONENT_WARNING,
            SIENNA_TO_OSEMOSYS_PIPELINE,
            len(names),
            sienna_type,
            name_a_few(sorted(names)),
        )


def _report_service_members(state: State, recorder: ScopedRecorder) -> None:
    rows = _list_rows(state, SiennaTable.SERVICE_MEMBERS, SiennaStagedAssociationCol.SERVICE_TYPE)
    key = SiennaStagedAssociationCol.SERVICE_TYPE
    for service_type, group in groupby(rows, key=lambda row: row[key]):
        members = list(group)
        for row in members:
            source = build_sienna_source(
                str(row[SiennaStagedAssociationCol.COMPONENT_TYPE]),
                str(row[SiennaStagedAssociationCol.COMPONENT_NAME]),
                key,
                row[SiennaStagedAssociationCol.SERVICE_NAME],
            )
            recorder.append(build_not_mapped([source], _SERVICE_NOTE))
        names = sorted({str(row[SiennaStagedAssociationCol.COMPONENT_NAME]) for row in members})
        log.warning(
            _SERVICE_WARNING,
            SIENNA_TO_OSEMOSYS_PIPELINE,
            len(names),
            service_type,
            name_a_few(names),
        )


def _report_attribute_owners(state: State, recorder: ScopedRecorder) -> None:
    key = SiennaStagedAssociationCol.ATTRIBUTE_TYPE
    rows = _list_rows(state, SiennaTable.ATTRIBUTE_OWNERS, key)
    for attribute_type, group in groupby(rows, key=lambda row: row[key]):
        owners = list(group)
        for row in owners:
            source = build_sienna_source(
                str(row[SiennaStagedAssociationCol.COMPONENT_TYPE]),
                str(row[SiennaStagedAssociationCol.COMPONENT_NAME]),
                key,
                attribute_type,
            )
            recorder.append(build_not_mapped([source], _ATTRIBUTE_NOTE))
        names = sorted({str(row[SiennaStagedAssociationCol.COMPONENT_NAME]) for row in owners})
        log.warning(
            _ATTRIBUTE_WARNING,
            SIENNA_TO_OSEMOSYS_PIPELINE,
            len(names),
            attribute_type,
            name_a_few(names),
        )


def _build_name(row: dict[str, Any]) -> str:
    """How a report names one component, which SiennaSchemas gives no name to some types."""
    return str(row.get(SIENNA_NAME_COLUMN) or row.get(SIENNA_ID_COLUMN))


def _list_rows(state: State, table_key: str, sort_column: str) -> list[dict[str, Any]]:
    """Every row of one staged table, sorted so that the rows of one type sit together."""
    table = state.source_topology.get(table_key)
    if table is None:
        return []
    if sort_column not in table.collect_schema().names():
        return []
    return list(table.sort(pl.col(sort_column)).collect().iter_rows(named=True))
