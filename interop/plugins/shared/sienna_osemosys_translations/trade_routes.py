"""Sienna `conversion` record of two regions -> one OSeMOSYS trade route.

OSeMOSYS moves a fuel from one region to another with a trade route, and no Sienna component
holds a route. So the forward leg wrote each route as a `conversion` record of the sidecar,
whose `bus0` and `bus1` name the region and the fuel of each end as `<region>/<fuel>`.

A record whose two buses balance in two regions is therefore a trade route, and a record whose
two buses balance in one region is a technology. OSeMOSYS keys a route by one fuel, so a record
that joins two fuels of two regions reaches no route.

`TradeRoute` opens the route in one year, and its default of 0 closes it. So the leg writes one
row for each year that the `active` field of the record states the route as active in, and no
row for a year that it states the route as not active in.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from typing import Any, NamedTuple

import polars as pl

from interop.core.extensions import ConversionExtension, ExtensionKind, ExtensionLookup
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import (
    EXTENSIONS_PREFIX,
    HOURS_PER_YEAR,
    UNIT_DOLLARS_PER_MW,
    UNIT_MW,
    UNIT_MWH,
    UNIT_MWH_PER_MW,
    UNIT_PER_UNIT,
    UNIT_YEARS,
    Framework,
)
from interop.plugins.shared.osemosys_canonical.constants import (
    END_REGION,
    FUEL,
    REGION,
    START_REGION,
)
from interop.plugins.shared.osemosys_sienna_constants import TradeParameter
from interop.plugins.shared.sienna_constants import SiennaACBusCol
from interop.plugins.shared.sienna_osemosys_translations.buses import (
    BusMembers,
    build_bus_members,
    find_bus_members,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import build_sienna_source
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    StatedField,
    WrittenValue,
    WrittenValues,
)
from interop.plugins.shared.translation_runner import SkipReport, SkipRule, drop_skipped
from interop.ports.outbound.reporting import SourceField

# The name of the record, and the region and the fuel of each of its two ends.
ROUTE_NAME = "route_name"
START_FUEL = "start_fuel"
END_FUEL = "end_fuel"

# The record fields that a trade route comes from.
ROUTE_MAPPED_FIELDS = (
    "bus0",
    "bus1",
    "active",
    "efficiency",
    "p_nom",
    "p_max_pu",
    "overnight_cost_per_mw",
    "lifetime_years",
    "discount_rate",
    "max_growth",
    "e_sum_min",
    "e_sum_max",
    "capacity_factor_min",
    "capacity_to_activity_unit",
)

# The flag that opens a route in one year, and the flag that closes it.
ROUTE_OPEN = 1.0
ROUTE_CLOSED = 0.0
# The whole share of a flow, which 1 less the loss of the route gives.
WHOLE_FLOW = 1.0
# What a warning of the trade group counts.
ROUTE_COUNTED_NOUN = "trade route(s)"

ROUTES_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    ROUTE_NAME: pl.Utf8,
    START_REGION: pl.Utf8,
    START_FUEL: pl.Utf8,
    END_REGION: pl.Utf8,
    END_FUEL: pl.Utf8,
}

_ROUTE_DERIVATION = (
    "1 in a year that the record states the route as active in; a year that it states the route "
    "as not active in takes the default of 0, which closes the route"
)
_LOSS_DERIVATION = (
    "1 less the share of the flow that reaches the other end, because OSeMOSYS states the share "
    "that the route loses"
)
_RECORD_DERIVATION = "the value of the conversion record"
_ACTIVITY_DERIVATION = (
    "8760 MWh for each MW, because every value of a Sienna system is in MW and MWh, so one MW "
    "of the capacity of the route moves the energy of a whole year"
)

_TWO_FUELS_NOTE = (
    "OSeMOSYS keys a trade route by one fuel, so a record that takes one fuel out of a region "
    "and puts another fuel into the next has no fuel to key a route by"
)

# How the bus group read a bus that it placed, which the bus group has already recorded.
_PLACED_DERIVATION = "the region and the fuel of the bus, as the bus group read them"


class RouteValue(NamedTuple):
    """One trade parameter of a route: the record field behind it, its unit and its scale."""

    parameter: str
    field: str
    unit: str | None
    read: Callable[[float], float] = float


# Each trade parameter that a record states, with the field that states it.
_ROUTE_VALUES: tuple[RouteValue, ...] = (
    RouteValue(TradeParameter.RESIDUAL_CAPACITY, "p_nom", UNIT_MW),
    RouteValue(TradeParameter.AVAILABILITY_FACTOR, "p_max_pu", UNIT_PER_UNIT),
    RouteValue(TradeParameter.CAPITAL_COST, "overnight_cost_per_mw", UNIT_DOLLARS_PER_MW),
    RouteValue(TradeParameter.LIFETIME, "lifetime_years", UNIT_YEARS),
    RouteValue(TradeParameter.DISCOUNT_RATE, "discount_rate", UNIT_PER_UNIT),
    RouteValue(TradeParameter.MIN_CAPACITY_FACTOR, "capacity_factor_min", UNIT_PER_UNIT),
    RouteValue(
        TradeParameter.CAPACITY_TO_ACTIVITY_UNIT, "capacity_to_activity_unit", UNIT_MWH_PER_MW
    ),
)
# Each trade parameter that a record keys by the year.
_YEARLY_VALUES: tuple[RouteValue, ...] = (
    RouteValue(TradeParameter.MAX_INVESTMENT, "max_growth", UNIT_MW),
    RouteValue(TradeParameter.ACTIVITY_LOWER_LIMIT, "e_sum_min", UNIT_MWH),
    RouteValue(TradeParameter.ACTIVITY_UPPER_LIMIT, "e_sum_max", UNIT_MWH),
)


class RouteRow(NamedTuple):
    """One trade route of the written model, and the record that states it."""

    name: str
    start_region: str
    end_region: str
    fuel: str
    record: ConversionExtension

    @property
    def route_keys(self) -> dict[str, str]:
        """The key columns of a trade parameter, other than the year."""
        return {
            START_REGION: self.start_region,
            END_REGION: self.end_region,
            FUEL: self.fuel,
        }

    def build_source(self, stated: StatedField) -> SourceField:
        """The record field of this route that an event names."""
        return build_sienna_source(
            ExtensionKind.CONVERSION.value,
            self.name,
            f"{EXTENSIONS_PREFIX}{stated.attribute}",
            value=stated.value,
            unit=stated.unit or None,
        )


def build_trade_route_sources(
    state: State, records: ExtensionLookup[ConversionExtension], recorder: ScopedRecorder
) -> WrittenValues:
    """Each trade route of the sidecar, as the values of the written model that it states."""
    routes = _list_routes(state, records, recorder)
    values = [value for route in routes for value in _list_values(route)]
    return WrittenValues(tuple(values), ())


# --- the records that hold a trade route ----------------------------------------


def _list_routes(
    state: State, records: ExtensionLookup[ConversionExtension], recorder: ScopedRecorder
) -> list[RouteRow]:
    """Each record whose two buses balance in two regions, keyed by the fuel that it moves."""
    placed = build_bus_members_by_name(find_bus_members(state))
    held = [
        records.get_fields(record.name, ROUTE_MAPPED_FIELDS)
        for record in records.list_records()
        if is_trade_route(record, placed)
    ]
    table = pl.DataFrame([_build_row(record, placed) for record in held], schema=ROUTES_SCHEMA)
    kept = drop_skipped(table, [_build_fuel_rule()], recorder)
    by_name = {record.name: record for record in held}
    return [
        RouteRow(
            row[ROUTE_NAME], row[START_REGION], row[END_REGION], row[START_FUEL], by_name[name]
        )
        for row in kept.iter_rows(named=True)
        if (name := row[ROUTE_NAME]) in by_name
    ]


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


def is_trade_route(record: ConversionExtension, placed: Mapping[str, BusMembers]) -> bool:
    """Whether the two buses of the record balance in two regions, which a route joins."""
    if record.bus0 is None or record.bus1 is None:
        return False
    return (
        read_record_bus(record.bus0, placed).region != read_record_bus(record.bus1, placed).region
    )


def read_record_bus(bus: str, placed: Mapping[str, BusMembers]) -> BusMembers:
    """The bus group's own reading of the bus, or the same rule over the name alone."""
    return placed.get(bus) or build_bus_members(bus)


def _build_row(record: ConversionExtension, placed: Mapping[str, BusMembers]) -> dict[str, Any]:
    start = read_record_bus(str(record.bus0), placed)
    end = read_record_bus(str(record.bus1), placed)
    return {
        ROUTE_NAME: record.name,
        START_REGION: start.region,
        START_FUEL: start.fuel,
        END_REGION: end.region,
        END_FUEL: end.fuel,
    }


def _build_fuel_rule() -> SkipRule:
    """A model's data never stops a translation, so each unreadable record goes alone."""
    report = SkipReport(
        pipeline=SIENNA_TO_OSEMOSYS_PIPELINE,
        framework=Framework.SIENNA,
        component=ExtensionKind.CONVERSION.value,
        name_col=ROUTE_NAME,
        reason="join two fuels",
        counted_noun=ROUTE_COUNTED_NOUN,
        note=_TWO_FUELS_NOTE,
        attribute_col=END_FUEL,
        attribute_name=f"{EXTENSIONS_PREFIX}bus1",
    )
    return SkipRule(pl.col(START_FUEL) == pl.col(END_FUEL), report)


# --- the values of one trade route ----------------------------------------------


def _list_values(route: RouteRow) -> Iterator[WrittenValue]:
    """The years that the route is open in, its loss, and each trade value that it states."""
    yield from _list_flag_values(route)
    yield from _list_loss_values(route)
    yield from _list_stated_values(route)
    yield from _list_yearly_values(route)
    yield _build_activity_value(route)


def _list_flag_values(route: RouteRow) -> Iterator[WrittenValue]:
    """One row for each year that the record names, because the default closes a route."""
    for year, is_open in sorted((route.record.active or {}).items()):
        stated = StatedField("active", None, "")
        yield WrittenValue(
            TradeParameter.ROUTE,
            route.route_keys,
            ROUTE_OPEN if is_open else ROUTE_CLOSED,
            UNIT_PER_UNIT,
            route.build_source(stated),
            _ROUTE_DERIVATION,
            year=year,
        )


def _list_loss_values(route: RouteRow) -> Iterator[WrittenValue]:
    """The share of the flow that the route loses, which the record states the other way."""
    efficiency = route.record.efficiency
    if efficiency is None:
        return
    stated = StatedField("efficiency", efficiency, UNIT_PER_UNIT)
    yield WrittenValue(
        TradeParameter.LOSS,
        route.route_keys,
        WHOLE_FLOW - float(efficiency),
        UNIT_PER_UNIT,
        route.build_source(stated),
        _LOSS_DERIVATION,
    )


def _list_stated_values(route: RouteRow) -> Iterator[WrittenValue]:
    """Each trade value that the record states for every year of the model."""
    for value in _ROUTE_VALUES:
        stated = getattr(route.record, value.field)
        if stated is not None:
            yield _build_value(route, value, value.read(stated))


def _list_yearly_values(route: RouteRow) -> Iterator[WrittenValue]:
    """Each trade value that the record keys by its own year."""
    for value in _YEARLY_VALUES:
        for year, stated in sorted((getattr(route.record, value.field) or {}).items()):
            yield _build_value(route, value, value.read(stated), year=year)


def _build_value(
    route: RouteRow, value: RouteValue, number: float, year: int | None = None
) -> WrittenValue:
    stated = StatedField(value.field, number, value.unit or "")
    return WrittenValue(
        value.parameter,
        route.route_keys,
        number,
        value.unit or UNIT_PER_UNIT,
        route.build_source(stated),
        _RECORD_DERIVATION,
        year=year,
    )


def _build_activity_value(route: RouteRow) -> WrittenValue:
    """The energy that one MW of the capacity of the route moves in a whole year."""
    stated = StatedField("capacity_to_activity_unit", None, UNIT_MWH_PER_MW)
    return WrittenValue(
        TradeParameter.CAPACITY_TO_ACTIVITY_UNIT,
        route.route_keys,
        float(route.record.capacity_to_activity_unit or HOURS_PER_YEAR),
        UNIT_MWH_PER_MW,
        route.build_source(stated),
        _ACTIVITY_DERIVATION,
    )
