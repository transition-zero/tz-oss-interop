"""Each fuel of a Sienna system that a demand draws from and that nothing supplies.

OSeMOSYS states no unserved energy variable, so a region that cannot meet its demand for a
fuel makes the whole written model infeasible. A Sienna bus is one OSeMOSYS region and one
OSeMOSYS fuel, so this validator names each bus that a demand sits on and that no component
and no sidecar record puts energy into. The user adds a producer of that fuel, or accepts a
model that does not solve.

The finding is a WARNING and not a CRITICAL one. A model's data never stops a translation:
the written model holds what the system holds, and the user chooses what to add.

A Sienna system that a tz-oss-interop OSeMOSYS run wrote carries a `generator` record for each
producer of a fuel that is not electricity, including a producer that its own model cannot
run, so this validator finds no fault in it. A system from another source, for example a
PLEXOS run, carries no such record, and that is the case this validator reports.

A branch is a supply of each of its two buses, but only where both of them balance in one
OSeMOSYS region. OSeMOSYS keys a technology by one region, so the lines group writes no
technology for a branch that joins two regions, and such a branch moves nothing in the written
model. A branch that the lines group leaves out for another reason, for example a rating of 0
both ways, still counts as a supply here.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar, NamedTuple, TypeVar

import polars as pl
from pydantic import BaseModel

from interop.core.extension_records import ExtensionRecord
from interop.core.extensions import (
    BusExtension,
    ConversionExtension,
    ExtensionKind,
    GeneratorExtension,
    LoadExtension,
    StagedExtensions,
)
from interop.core.pipeline import State, Validator
from interop.plugins.shared.osemosys_canonical.constants import FUEL
from interop.plugins.shared.sienna_constants import (
    SIENNA_NAME_COLUMN,
    SiennaACBusCol,
    SiennaGeneratorCol,
    SiennaLineCol,
    SiennaLoadCol,
    SiennaTable,
)
from interop.plugins.shared.sienna_osemosys_translations.buses import build_bus_members
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.warning_text import name_a_few
from interop.ports.outbound.validation import ValidationSeverity

log = logging.getLogger(__name__)

_Record = TypeVar("_Record", bound=ExtensionRecord)


class _BusColumns(NamedTuple):
    """One staged table, and the columns of it that name a bus by its integer id."""

    table: str
    columns: tuple[str, ...]


# Each component that sits on one bus and puts energy into it. A storage is no supply, because
# it puts out no more energy over the year than it took in.
_SUPPLIES: tuple[_BusColumns, ...] = (
    _BusColumns(SiennaTable.GENERATORS, (SiennaGeneratorCol.BUS,)),
)
# Each table of branches that the leg writes a technology for. Both ends of a branch take
# energy from the one region and put it into the other, so each end is a supply of its own
# bus, where both ends balance in one region. The leg writes no technology for a transformer,
# so a transformer supplies nothing.
_BRANCHES: tuple[str, ...] = (SiennaTable.LINES, SiennaTable.LINKS)
_BRANCH_COLUMNS: tuple[str, ...] = (SiennaLineCol.BUS0, SiennaLineCol.BUS1)
_DEMANDS = _BusColumns(SiennaTable.LOADS, (SiennaLoadCol.BUS,))
# The columns that name each Sienna generator and the integer id of its bus.
_GENERATOR_COLUMNS = (SIENNA_NAME_COLUMN, SiennaGeneratorCol.BUS)

# The column that holds the bus ids of one table while they explode into one id per row.
_BUS_IDS = "bus_ids"
# A further port of a conversion takes its fuel in at a negative efficiency, so a port above
# this puts a fuel out.
_NO_FLOW = 0.0

_MESSAGE = (
    "has a demand and no component or record that supplies it, so an OSeMOSYS model of this "
    "system cannot meet that demand and does not solve"
)
_WARNING = (
    "%s: %d fuel(s) have a demand and nothing that supplies them, so a written OSeMOSYS model "
    "does not solve. Fuels: %s"
)


class SiennaFuelSupply(Validator):
    """Flag each bus of the system that a demand draws from and that nothing supplies.

    A Sienna bus is `<region>/<fuel>` in OSeMOSYS words, so a bus with no supply is a fuel
    that no technology makes in its region. OSeMOSYS has no unserved energy variable, so one
    such fuel makes the whole written model infeasible.
    """

    name: ClassVar[str] = "sienna_fuel_supply"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def validate(self, state: State, params: BaseModel | None) -> None:
        unsupplied = _list_unsupplied_buses(state)
        for bus in unsupplied:
            self.emit_validation_error(state, ValidationSeverity.WARNING, FUEL, bus, _MESSAGE)
        _warn_unsupplied(unsupplied)


def _list_unsupplied_buses(state: State) -> list[str]:
    """Each bus that a demand sits on and that nothing supplies, by name and in name order.

    A system that states no bus of its own can still hold a demand, because a `load` record
    names its bus by name, so the reader of the demands runs whether or not the topology holds
    a bus table.

    The written model balances a fuel over a region, and two bus names can reach one balance:
    a bus named `R1` reaches the electricity of `R1`, as `R1/electricity` does. So the reader
    compares the balance of each bus and not its name, and names the bus in the warning.
    """
    buses = _read_bus_names(state)
    locations = _build_record_locations(state)
    supplied = {
        _build_balance(name, locations) for name in _list_supplied_buses(state, buses, locations)
    }
    demanded = _list_demanded_buses(state, buses)
    return sorted(name for name in demanded if _build_balance(name, locations) not in supplied)


class _Balance(NamedTuple):
    """The fuel of one region, which is what the written model balances."""

    region: str
    fuel: str


def _build_balance(bus: str, locations: dict[str, str]) -> _Balance:
    """The region and the fuel that one bus reaches, under the rule of the bus group."""
    members = build_bus_members(bus, locations.get(bus))
    return _Balance(members.region, members.fuel)


def _warn_unsupplied(unsupplied: list[str]) -> None:
    if unsupplied:
        log.warning(_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(unsupplied), name_a_few(unsupplied))


def _read_bus_names(state: State) -> dict[int, str]:
    """The name of each Sienna bus, by the integer id a component names it under."""
    table = state.source_topology.get(SiennaTable.BUSES)
    if table is None:
        return {}
    rows = table.select(SiennaACBusCol.ID, SiennaACBusCol.NAME).collect()
    return {int(key): str(name) for key, name in rows.rows()}


def _list_demanded_buses(state: State, buses: dict[int, str]) -> set[str]:
    """Each bus that a Sienna load sits on, and each bus that a `load` record names."""
    records = _read_records(state, ExtensionKind.LOAD, LoadExtension)
    named = {str(record.bus) for record in records if record.bus is not None}
    return _list_named_buses(state, _DEMANDS, buses) | named


def _list_supplied_buses(
    state: State, buses: dict[int, str], locations: dict[str, str]
) -> set[str]:
    """Each bus that a component or a sidecar record puts energy into."""
    held: set[str] = set()
    for supply in _SUPPLIES:
        held |= _list_named_buses(state, supply, buses)
    branches = _list_branch_buses(state, buses, locations)
    return held | branches | _list_record_buses(state, buses, locations)


def _list_branch_buses(state: State, buses: dict[int, str], locations: dict[str, str]) -> set[str]:
    """Both buses of each branch whose two ends balance in one OSeMOSYS region."""
    regions = _build_bus_regions(buses, locations)
    held: set[str] = set()
    for table in _BRANCHES:
        held |= _list_balanced_ends(state, table, buses, regions)
    return held


def _list_balanced_ends(
    state: State, table: str, buses: dict[int, str], regions: dict[str, str]
) -> set[str]:
    """The buses of one branch table that a branch of one region names."""
    ends = [
        (buses.get(first), buses.get(second)) for first, second in _read_branch_ends(state, table)
    ]
    return {
        bus for pair in ends if _is_one_region(pair, regions) for bus in pair if bus is not None
    }


def _read_branch_ends(state: State, table: str) -> list[tuple[Any, Any]]:
    """The two bus ids of each row of one staged branch table."""
    staged = state.source_topology.get(table)
    if staged is None:
        return []
    rows = staged.collect()
    if any(column not in rows.columns for column in _BRANCH_COLUMNS):
        return []
    return list(rows.select(*_BRANCH_COLUMNS).iter_rows())


def _is_one_region(pair: tuple[str | None, str | None], regions: dict[str, str]) -> bool:
    """Whether both ends of one branch are known and balance in the same region."""
    first, second = pair
    if first is None or second is None:
        return False
    return regions[first] == regions[second]


def _build_bus_regions(buses: dict[int, str], locations: dict[str, str]) -> dict[str, str]:
    """The OSeMOSYS region of each bus, under the rule that the bus group applies."""
    return {name: _build_balance(name, locations).region for name in buses.values()}


def _list_named_buses(state: State, held: _BusColumns, buses: dict[int, str]) -> set[str]:
    """The names of the buses that one staged table names by their integer ids."""
    staged = state.source_topology.get(held.table)
    if staged is None:
        return set()
    rows = staged.collect()
    columns = [column for column in held.columns if column in rows.columns]
    if not columns:
        return set()
    ids = rows.select(pl.concat_list(columns).alias(_BUS_IDS)).explode(_BUS_IDS).drop_nulls()
    return {buses[key] for key in ids[_BUS_IDS].to_list() if key in buses}


def _list_record_buses(state: State, buses: dict[int, str], locations: dict[str, str]) -> set[str]:
    """Each bus that a `generator` record puts a fuel out at, and each output of a `conversion`."""
    held: set[str] = set()
    own_buses = _build_generator_buses(state, buses)
    for generator in _read_records(state, ExtensionKind.GENERATOR, GeneratorExtension):
        held |= _list_generator_outputs(generator, own_buses, locations)
    for conversion in _read_records(state, ExtensionKind.CONVERSION, ConversionExtension):
        if conversion.bus0 is not None:
            held |= _list_conversion_outputs(conversion, locations)
    return held


def _build_generator_buses(state: State, buses: dict[int, str]) -> dict[str, str]:
    """The name of the bus of each Sienna generator, by the name of the generator."""
    staged = state.source_topology.get(SiennaTable.GENERATORS)
    if staged is None:
        return {}
    rows = staged.collect()
    if any(column not in rows.columns for column in _GENERATOR_COLUMNS):
        return {}
    named = rows.select(*_GENERATOR_COLUMNS).iter_rows()
    return {str(name): buses[key] for name, key in named if key in buses}


def _build_record_locations(state: State) -> dict[str, str]:
    """The location that each `bus` record states, by the name of its bus."""
    return {
        record.name: record.location
        for record in _read_records(state, ExtensionKind.BUS, BusExtension)
        if record.location is not None
    }


def _list_generator_outputs(
    record: GeneratorExtension, own_buses: dict[str, str], locations: dict[str, str]
) -> set[str]:
    """Each bus that the record puts a fuel out at, in the region of its own technology.

    The leg writes the output of an `output_buses` port only where the bus of that port
    balances in the region of the technology, so this reader agrees with the leg or a fuel
    that nothing supplies passes the validator. The bus of the technology is the one that the
    record states, or the bus of the Sienna generator of that name where the record states
    none.
    """
    own = record.bus or own_buses.get(record.name)
    ports = [bus for bus, flow in (record.output_buses or {}).items() if flow > _NO_FLOW]
    if own is None:
        return {str(bus) for bus in ports}
    home = _build_balance(str(own), locations).region
    return {str(own)} | {
        str(bus) for bus in ports if _build_balance(str(bus), locations).region == home
    }


def _list_conversion_outputs(record: ConversionExtension, locations: dict[str, str]) -> set[str]:
    """Each port of the record that the leg writes an output activity ratio for.

    The leg writes the output of a port only where the record states the share that reaches it
    and the bus of the port balances in the region of the technology, so this reader agrees
    with the leg or a fuel that nothing supplies passes the validator.
    """
    held = _build_balance(str(record.bus0), locations).region
    ports = (
        (record.bus1, record.efficiency),
        (record.bus2, record.efficiency2),
        (record.bus3, record.efficiency3),
    )
    return {
        str(bus)
        for bus, flow in ports
        if bus is not None
        and flow is not None
        and flow > _NO_FLOW
        and _build_balance(str(bus), locations).region == held
    }


def _read_records(state: State, kind: ExtensionKind, model: type[_Record]) -> list[_Record]:
    """The records of one kind of the sidecar, read without marking any field as consumed."""
    held: StagedExtensions = state.source_extensions
    return [record for record in held.get(kind, []) if isinstance(record, model)]
