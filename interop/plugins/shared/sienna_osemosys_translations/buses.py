"""Sienna bus -> the OSeMOSYS region and fuel that the bus stands for.

A bus is named `<region>/<fuel>`, because each fuel balances in its region. A bus whose name
states no fuel is one region that balances electricity, so `North` and `North/electricity`
state one region and one fuel between them and reach one balance of the written model. The
reader keeps both buses and reports the pair. The `bus` record of a fuel that is not
electricity states the region as its location, which is exact where a fuel name holds the
separator too.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import NamedTuple

import polars as pl

from interop.core.extensions import BusExtension, ExtensionKind, ExtensionLookup
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.constants import ELECTRICITY_CARRIER, FUEL, REGION
from interop.plugins.shared.sienna_constants import SiennaACBusCol, SiennaComponent, SiennaTable
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    NAME_SEPARATOR,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_derived,
    build_not_mapped,
    build_osemosys_member,
    build_sienna_source,
)
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

BUS_MEMBERS_TABLE = "bus_members"
# The one record field that the region of a bus of a fuel that is not electricity comes from.
# The `carrier` of the record is the carrier annotation of the fuel and not the name of the
# fuel, so the fuel still comes from the name of the bus.
_LOCATION_FIELD = "location"
BUS_MAPPED_FIELDS = (_LOCATION_FIELD,)

_SHARED_MEMBERS_NOTE = (
    "the bus {others} states the same region and the same fuel as this bus, and OSeMOSYS keys "
    "a demand and a technology by that region and that fuel, so the written model holds one "
    "balance for both and sums what each of them carries"
)
_SHARED_MEMBERS_WARNING = (
    "%s: %d bus(es) state a region and a fuel that another bus of the system states too, so "
    "the written model holds one balance for each such pair: %s"
)

# How the bus group read a bus that it placed, which the bus group has already recorded.
_PLACED_DERIVATION = "the region and the fuel of the bus, as the bus group read them"
_NAMED_DERIVATION = "the part of the name of the bus before and after the last {separator}"
_LOCATED_DERIVATION = "the location of the record, and the rest of the name of the bus"
_WHOLE_DERIVATION = (
    "the name of the bus states no fuel, so the bus is one region that balances {fuel}"
)

# The integer id that a Sienna component names its bus under.
BUS_ID = "bus_id"

BUS_IDS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    BUS_ID: pl.Int64,
    SiennaACBusCol.NAME: pl.Utf8,
}

BUS_MEMBERS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaACBusCol.NAME: pl.Utf8,
    REGION: pl.Utf8,
    FUEL: pl.Utf8,
}


class BusMembers(NamedTuple):
    """One bus, and the OSeMOSYS region and fuel that its name states.

    `component`, `attribute` and `value` are what an event names as the source of the region
    and the fuel: the name of a Sienna bus, or the `location` of a `bus` record where that
    field decided where the name of the fuel starts.
    """

    bus: str
    region: str
    fuel: str
    derivation: str
    component: str = SiennaComponent.AC_BUS
    attribute: str = SiennaACBusCol.NAME
    value: str | None = None


def list_bus_members(
    state: State, records: ExtensionLookup[BusExtension], recorder: ScopedRecorder
) -> list[BusMembers]:
    """One entry for each Sienna bus and for each bus that only a `bus` record holds."""
    buses = _list_bus_names(state)
    held = set(buses)
    stated = {record.name for record in records.list_records()}
    named = [*buses, *(name for name in sorted(stated) if name not in held)]
    members = [_build_member(records, name, stated, held=held) for name in named]
    _record_members(members, recorder)
    _report_shared_members(members, recorder)
    return members


def _build_member(
    records: ExtensionLookup[BusExtension], name: str, stated: set[str], held: set[str]
) -> BusMembers:
    """One bus, told which source of the system an event names as the source of its region.

    A bus that only a `bus` record holds is no `ACBus` of the system, so an event that named
    one would name a component that the system does not state.
    """
    members = build_bus_members(name, _find_location(records, name, stated))
    if name in held:
        return members
    return members._replace(component=ExtensionKind.BUS.value)


def _find_location(
    records: ExtensionLookup[BusExtension], name: str, stated: set[str]
) -> str | None:
    """The region that the `bus` record of one bus states, or None where no record holds it.

    A bus of the topology can have a record too, and the location of that record is exact
    where the name of a fuel holds the separator. `stated` holds the name of every record, so
    the reader builds that set once for the whole system and not once for each bus.
    """
    if name not in stated:
        return None
    return records.get_fields(name, BUS_MAPPED_FIELDS).location


def set_bus_members_table(state: State, members: list[BusMembers]) -> None:
    """The region and the fuel of each bus, which every later component group reads."""
    rows = [
        {SiennaACBusCol.NAME: member.bus, REGION: member.region, FUEL: member.fuel}
        for member in members
    ]
    state.destination_tables[BUS_MEMBERS_TABLE] = pl.DataFrame(rows, schema=BUS_MEMBERS_SCHEMA)


def _list_bus_names(state: State) -> list[str]:
    table = state.source_topology.get(SiennaTable.BUSES)
    if table is None:
        return []
    names = table.select(SiennaACBusCol.NAME).collect()
    return names[SiennaACBusCol.NAME].to_list()


def build_bus_members(name: str, location: str | None = None) -> BusMembers:
    """The region and the fuel that one bus name states, under the rule that named it."""
    if location and name.startswith(f"{location}{NAME_SEPARATOR}"):
        fuel = name[len(location) + len(NAME_SEPARATOR) :]
        return BusMembers(
            name, location, fuel, _LOCATED_DERIVATION, attribute=_LOCATION_FIELD, value=location
        )
    region, separator, fuel = name.rpartition(NAME_SEPARATOR)
    if separator:
        return BusMembers(name, region, fuel, _NAMED_DERIVATION.format(separator=NAME_SEPARATOR))
    return BusMembers(
        name, name, ELECTRICITY_CARRIER, _WHOLE_DERIVATION.format(fuel=ELECTRICITY_CARRIER)
    )


def _record_members(members: list[BusMembers], recorder: ScopedRecorder) -> None:
    for member in members:
        source = build_sienna_source(
            member.component, member.bus, member.attribute, value=member.value
        )
        destinations = [
            build_osemosys_member(REGION, member.region),
            build_osemosys_member(FUEL, member.fuel),
        ]
        recorder.append(build_derived([source], destinations, member.derivation))


def _report_shared_members(members: list[BusMembers], recorder: ScopedRecorder) -> None:
    """Say so where two names of buses state one region and one fuel between them.

    A later rename cannot tell the two balances apart, because they reach the model under one
    key, so the reader says what each pair costs rather than guessing which bus was meant.
    """
    grouped = _build_members_by_key(members)
    shared = sorted(
        (member for group in grouped.values() if len(group) > 1 for member in group),
        key=lambda one: one.bus,
    )
    for member in shared:
        others = [one.bus for one in grouped[(member.region, member.fuel)] if one.bus != member.bus]
        source = build_sienna_source(
            member.component, member.bus, member.attribute, value=member.value
        )
        note = _SHARED_MEMBERS_NOTE.format(others=name_a_few(sorted(others)))
        recorder.append(build_not_mapped([source], note))
    if shared:
        names = [member.bus for member in shared]
        log.warning(
            _SHARED_MEMBERS_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names)
        )


def _build_members_by_key(members: list[BusMembers]) -> dict[tuple[str, str], list[BusMembers]]:
    """The buses of the system, by the region and the fuel that each one states."""
    grouped: dict[tuple[str, str], list[BusMembers]] = {}
    for member in members:
        grouped.setdefault((member.region, member.fuel), []).append(member)
    return grouped


def find_bus_members(state: State) -> pl.DataFrame | None:
    """The region and the fuel of each bus, as the bus group wrote them; None where it wrote
    none."""
    return state.destination_tables.get(BUS_MEMBERS_TABLE)


def build_bus_ids(state: State) -> pl.DataFrame:
    """The name of each Sienna bus, by the integer id that a component names it under."""
    table = state.source_topology.get(SiennaTable.BUSES)
    if table is None:
        return pl.DataFrame(schema=BUS_IDS_SCHEMA)
    ids = table.select(SiennaACBusCol.ID, SiennaACBusCol.NAME).collect()
    return ids.rename({SiennaACBusCol.ID: BUS_ID}).cast(pl.Schema(BUS_IDS_SCHEMA))


def build_bus_members_by_name(members: pl.DataFrame | None) -> dict[str, BusMembers]:
    """The region and the fuel of each bus that the bus group placed."""
    if members is None:
        return {}
    return {
        row[SiennaACBusCol.NAME]: BusMembers(
            row[SiennaACBusCol.NAME], row[REGION], row[FUEL], _PLACED_DERIVATION
        )
        for row in members.iter_rows(named=True)
    }


def build_record_bus(bus: str, placed: Mapping[str, BusMembers]) -> BusMembers:
    """The bus group's own reading of the bus, or the same rule over the name alone.

    The bus group reads the location of a `bus` record, which the name alone cannot, so every
    writer of a fuel must come through here and not split the name itself.
    """
    return placed.get(bus) or build_bus_members(bus)
