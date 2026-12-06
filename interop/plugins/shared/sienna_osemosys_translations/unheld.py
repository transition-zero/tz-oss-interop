"""The parts of a Sienna system that an OSeMOSYS model cannot hold.

OSeMOSYS balances each fuel over a region and a timeslice. It holds no voltage, so a
transformer that steps between two voltages of one region moves nothing that the model
states. It holds no reserve of its own, so a component that contributes to a service states
nothing that a parameter keys, and a supplemental attribute such as a forced outage states
nothing either.

The source stages each of these, so the leg reports each one rather than the source losing it
in silence. Each report names at most three components and counts the rest.

PowerSystems.jl names a component once for each concrete type, so two components of two types
can share one name. OSeMOSYS holds one flat `TECHNOLOGY` set, so the written model cannot
tell those two apart and the rows of one key join the other. The leg reports each shared name,
because the written model is wrong in a way no row of it shows.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from itertools import groupby
from typing import Any, NamedTuple

import polars as pl

from interop.core.extensions import ExtensionKind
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
from interop.plugins.shared.sienna_osemosys_translations.conversions import (
    build_conversion_technologies,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_component_skipped,
    build_not_mapped,
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_columns import (
    SOURCE_COMPONENT,
)
from interop.plugins.shared.sienna_osemosys_translations.generators import GeneratorSources
from interop.plugins.shared.sienna_osemosys_translations.storage_members import (
    build_charge_technology,
    build_discharge_technology,
    build_inflow_technology,
    build_taken_technology_names,
    read_conversion_records,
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

# What the report calls the key of a demand, which is no set of the written model.
_DEMAND_KIND = "demand"
_SHARED_NAME_NOTE = (
    "two Sienna components reach this {set_name} of the written model, which one name keys, "
    "so the rows of one component join the rows of the other and the values of both are wrong"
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


def report_unheld(state: State, recorder: ScopedRecorder, generators: GeneratorSources) -> None:
    """Record and warn about each part of the system that the written model cannot hold."""
    _report_transformers(state, recorder)
    _report_other_components(state, recorder)
    _report_service_members(state, recorder)
    _report_attribute_owners(state, recorder)
    _report_shared_names(state, recorder, generators)


def _list_technology_members(name: str, table_key: str, taken: frozenset[str]) -> list[str]:
    """The technologies that one component reaches: its own name, or the ones the leg names.

    A storage whose invented name another component holds reaches none of them, because the
    storage group leaves that storage out and reports it.
    """
    if table_key == SiennaTable.STORAGE:
        invented = [build_charge_technology(name), build_discharge_technology(name)]
    elif table_key == SiennaTable.RESERVOIRS:
        invented = [build_inflow_technology(name)]
    else:
        return [name]
    return [] if any(one in taken for one in invented) else invented


def _list_own_name(name: str, _table_key: str, _taken: frozenset[str]) -> list[str]:
    """The one member that a component reaches under its own name."""
    return [name]


class _NamedSet(NamedTuple):
    """One kind of member of the written model, and the staged tables that name one.

    `build_members` gives the members that one row of one table reaches, because a storage
    reaches a member of the `STORAGE` set under its own name and two members of the
    `TECHNOLOGY` set under the names that the leg gives its charging and discharging
    technologies.
    """

    kind: str
    tables: tuple[str, ...]
    build_members: Callable[[str, str, frozenset[str]], list[str]]


# Each kind of member that two Sienna components can reach at once. A demand is keyed by the
# region and the fuel of its bus, so two loads collide in that key and not in a set.
_NAMED_SETS: tuple[_NamedSet, ...] = (
    _NamedSet(
        TECHNOLOGY,
        (
            SiennaTable.LINES,
            SiennaTable.LINKS,
            SiennaTable.STORAGE,
            SiennaTable.RESERVOIRS,
        ),
        _list_technology_members,
    ),
    _NamedSet(STORAGE, (SiennaTable.STORAGE, SiennaTable.RESERVOIRS), _list_own_name),
    _NamedSet(_DEMAND_KIND, (SiennaTable.LOADS,), _list_own_name),
)


def _report_shared_names(
    state: State, recorder: ScopedRecorder, generators: GeneratorSources
) -> None:
    """Each member of a set that two Sienna components reach, which the model cannot tell apart.

    A set of the written model is flat, so two components whose names reach one member of it
    share every row of every parameter that keys by that member. Two components that reach
    two different sets collide in nothing, so a load and a generator of one name are no clash.
    """
    taken = build_taken_technology_names(state, recorder, generators)
    written = _build_written_technologies(state, recorder, generators)
    shared = [
        (named.kind, name, held)
        for named in _NAMED_SETS
        for name, held in sorted(_build_components_by_name(state, named, taken, written).items())
        if held.components > 1
    ]
    for set_name, name, held in shared:
        source = build_sienna_source(held.sienna_types, name, SIENNA_NAME_COLUMN, name)
        recorder.append(build_not_mapped([source], _SHARED_NAME_NOTE.format(set_name=set_name)))
    if shared:
        names = [f"{set_name} {name}" for set_name, name, _ in shared]
        log.warning(
            _SHARED_NAME_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names)
        )


class _HeldMember(NamedTuple):
    """How many components reach one member of the written model, and of which Sienna types."""

    components: int
    types: tuple[str, ...]

    @property
    def sienna_types(self) -> str:
        """The types that reach the member, as one name for a report to read."""
        return ", ".join(sorted(set(self.types)))

    def build_with_type(self, sienna_type: str) -> _HeldMember:
        """One more component of this member, of the Sienna type `sienna_type`."""
        return _HeldMember(self.components + 1, (*self.types, sienna_type))


def _build_components_by_name(
    state: State,
    named: _NamedSet,
    taken: frozenset[str],
    written: Mapping[str, tuple[str, ...]],
) -> dict[str, _HeldMember]:
    """The components behind each member that the tables of `named` reach, by its name.

    The count is of components and not of types, because two components of one type and one
    name reach one member too. A generator reaches the `TECHNOLOGY` set through the table that
    the generator group wrote, and not through the staged table, so a generator that a rule of
    that group left out counts for nothing and the name that it held is free.
    """
    held: dict[str, _HeldMember] = _build_written_members(named, written)
    for table_key in named.tables:
        for row in _list_rows(state, table_key, SIENNA_NAME_COLUMN):
            name = row.get(SIENNA_NAME_COLUMN)
            if name is None:
                continue
            found = str(row.get(SiennaGeneratorCol.SIENNA_TYPE) or table_key)
            for member in named.build_members(str(name), table_key, taken):
                held[member] = held.get(member, _HeldMember(0, ())).build_with_type(found)
    return held


def _build_written_members(
    named: _NamedSet, written: Mapping[str, tuple[str, ...]]
) -> dict[str, _HeldMember]:
    """Each technology that a component group wrote, by its name."""
    if named.kind != TECHNOLOGY:
        return {}
    return {name: _HeldMember(len(kinds), kinds) for name, kinds in sorted(written.items())}


def _build_written_technologies(
    state: State, recorder: ScopedRecorder, generators: GeneratorSources
) -> dict[str, tuple[str, ...]]:
    """What each technology of the written model came from, by name, as a list of one or more.

    The generator table holds one row for each technology that the group wrote, of a Sienna
    component or of a `generator` record, and it names which in its source column. A component
    or a record that reached no technology holds no row of it, so it counts for nothing here
    and the name that it held is free for an invented name.
    """
    kinds: dict[str, tuple[str, ...]] = {}
    for row in generators.table.iter_rows(named=True):
        name = str(row[TECHNOLOGY])
        kinds[name] = (*kinds.get(name, ()), str(row[SOURCE_COMPONENT]))
    conversions = build_conversion_technologies(state, read_conversion_records(state, recorder))
    for name in sorted(conversions):
        kinds[name] = (*kinds.get(name, ()), ExtensionKind.CONVERSION.value)
    return kinds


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
                SiennaStagedAssociationCol.SERVICE_NAME,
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
