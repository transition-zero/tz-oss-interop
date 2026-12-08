"""Sienna `conversion` record of one region -> one OSeMOSYS technology.

Sienna holds electricity only, so a technology that moves or converts another fuel, and a
technology that takes energy out of the model, have no Sienna component. Each one travels as a
`conversion` record of the sidecar, which states the bus of the fuel that it takes in, the bus
of each fuel that it puts out and the share of the first that reaches each of the others.

A record states each of its values for one megawatt hour of the fuel that it takes in at
`bus0`. So the leg writes the input ratio of that fuel as 1, which makes one unit of the
activity of the written technology one megawatt hour of that fuel, and it writes every other
value as the record states it.

A record whose two buses balance in two regions is a trade route, which `trade_routes.py`
writes, so this module reads a record of one region alone. A record that states no `bus1` takes
its fuel out of the model, and its technology puts nothing out.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any, NamedTuple

import polars as pl

from interop.core.extensions import ConversionExtension, ExtensionKind, ExtensionLookup
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import (
    EXTENSIONS_PREFIX,
    UNIT_DOLLARS_PER_MW,
    UNIT_DOLLARS_PER_MW_YEAR,
    UNIT_DOLLARS_PER_MWH,
    UNIT_MW,
    UNIT_MWH,
    UNIT_PER_UNIT,
    UNIT_TONNES_PER_MWH,
    UNIT_YEARS,
    Framework,
)
from interop.plugins.shared.osemosys_canonical.constants import (
    FUEL,
    OPERATING_MODE,
    POLLUTANT,
    REGION,
    TECHNOLOGY,
    FlowParameter,
)
from interop.plugins.shared.osemosys_sienna_constants import (
    InvestmentParameter,
    SupplyParameter,
)
from interop.plugins.shared.sienna_osemosys_translations.buses import (
    BusMembers,
    build_bus_members_by_name,
    build_record_bus,
    find_bus_members,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    NO_INVESTMENT,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import build_sienna_source
from interop.plugins.shared.sienna_osemosys_translations.generator_modes import (
    build_held_mode,
    list_mode_records,
)
from interop.plugins.shared.sienna_osemosys_translations.trade_routes import is_trade_route
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    NO_UNIT,
    AbsentValue,
    StatedField,
    WrittenValue,
    WrittenValues,
)
from interop.plugins.shared.translation_runner import (
    SkipReport,
    SkipRule,
    drop_skipped,
    report_not_mapped,
)
from interop.ports.outbound.reporting import SourceField

# The name of the record, and whether it states the bus that rates it.
CONVERSION_NAME = "conversion_name"
HAS_FIRST_BUS = "has_first_bus"
# How many operating modes of its own the record states.
MODE_COUNT = "mode_count"

# The record fields that a technology of one region comes from.
# The field that states whether the source model builds the technology itself.
_EXTENDABLE_FIELD = "p_nom_extendable"

CONVERSION_MAPPED_FIELDS = (
    _EXTENDABLE_FIELD,
    "bus0",
    "bus1",
    "bus2",
    "efficiency2",
    "bus3",
    "efficiency3",
    "efficiency",
    "p_nom",
    "p_max_pu",
    "marginal_cost",
    "emission_rates_t_per_mwh",
    "overnight_cost_per_mw",
    "fom_charge_per_mw_year",
    "lifetime_years",
    "e_sum_min",
    "e_sum_max",
    "operating_modes",
)

# The input ratio of the fuel that rates the record, which every other value divides by.
RATED_INPUT_RATIO = 1.0
# What a warning of the conversion group counts.
CONVERSION_COUNTED_NOUN = "conversion record(s)"

CONVERSIONS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    CONVERSION_NAME: pl.Utf8,
    HAS_FIRST_BUS: pl.Boolean,
    MODE_COUNT: pl.Int64,
}

_RATED_DERIVATION = (
    "1, because the record states each of its values for one MWh of the fuel that it takes in "
    "at bus0, so one unit of the activity of the technology is one MWh of that fuel"
)
_OUTPUT_DERIVATION = (
    "the share of the fuel that goes in that reaches this bus, which the record states for one "
    "MWh of the fuel that goes in"
)
_INPUT_DERIVATION = (
    "the share of the fuel that goes in that this bus gives up, which the record states as a "
    "share below 0, because PyPSA draws a fuel from its bus that way"
)
_RECORD_DERIVATION = "the value of the conversion record"

_NO_EFFICIENCY_NOTE = (
    "OSeMOSYS states what a technology puts out as a share of what it takes in, and the "
    "record states the bus of the fuel that it puts out and no {share}, so the written "
    "model holds no output activity ratio for that bus"
)
_OTHER_REGION_NOTE = (
    "OSeMOSYS keys each activity ratio of a technology by the region of that technology, and "
    "the bus of this port balances in another region, so the port reaches no activity ratio"
)

_NO_FIRST_BUS_NOTE = (
    "the record states no bus0, and a record states each of its values for one MWh of the fuel "
    "that it takes in at bus0, so there is no fuel to rate the technology on"
)
_MODES_NOTE = (
    "a record of a fuel that is not electricity travels once for each mode of its technology "
    "that has a flow, so the operating_modes of the record state a mode that the sidecar "
    "already holds as a record of its own"
)


_NO_INVESTMENT_DERIVATION = (
    "0, because p_nom is the fleet of the technology and the written model prices no new "
    "capacity of one, so a technology that a model could build would move its fuel at no cost"
)


class RecordValue(NamedTuple):
    """One parameter of a technology: the record field that states it, and its unit."""

    parameter: str
    field: str
    unit: str


# Each parameter that the record states for every year of the model.
_RECORD_VALUES: tuple[RecordValue, ...] = (
    RecordValue(SupplyParameter.RESIDUAL_CAPACITY, "p_nom", UNIT_MW),
    RecordValue(SupplyParameter.AVAILABILITY_FACTOR, "p_max_pu", UNIT_PER_UNIT),
    RecordValue(InvestmentParameter.CAPITAL_COST, "overnight_cost_per_mw", UNIT_DOLLARS_PER_MW),
    RecordValue(SupplyParameter.FIXED_COST, "fom_charge_per_mw_year", UNIT_DOLLARS_PER_MW_YEAR),
    RecordValue(InvestmentParameter.LIFETIME, "lifetime_years", UNIT_YEARS),
)
# Each parameter that the record keys by its own year.
_YEARLY_VALUES: tuple[RecordValue, ...] = (
    RecordValue(SupplyParameter.ACTIVITY_LOWER_LIMIT, "e_sum_min", UNIT_MWH),
    RecordValue(SupplyParameter.ACTIVITY_UPPER_LIMIT, "e_sum_max", UNIT_MWH),
)
# The bus and the share of each further fuel that the record states, in the order PyPSA keys
# them.
_FURTHER_PORTS = (("bus2", "efficiency2"), ("bus3", "efficiency3"))

# The bus and the share of every fuel that the record puts out, starting at the first one.
_OUTPUT_PORTS = (("bus1", "efficiency"), *_FURTHER_PORTS)


class ConversionRow(NamedTuple):
    """One technology that only a `conversion` record holds, and the record that states it."""

    name: str
    region: str
    rated_fuel: str
    mode: str
    record: ConversionExtension
    buses: Mapping[str, BusMembers]

    def build_port_bus(self, bus: str) -> BusMembers:
        """One bus of the record, as the bus group itself read that bus."""
        return build_record_bus(bus, self.buses)

    def is_own_region(self, bus: str) -> bool:
        """Whether the bus of one port balances in the region of this technology."""
        return self.build_port_bus(bus).region == self.region

    @property
    def technology_keys(self) -> dict[str, str]:
        """The key columns of a parameter that OSeMOSYS keys by the technology alone."""
        return {REGION: self.region, TECHNOLOGY: self.name}

    @property
    def mode_keys(self) -> dict[str, str]:
        """The key columns of a parameter that OSeMOSYS keys by the mode too."""
        return {**self.technology_keys, OPERATING_MODE: self.mode}

    def build_flow_keys(self, fuel: str) -> dict[str, str]:
        """The key columns of an activity ratio of one fuel at the mode of the technology."""
        return {**self.technology_keys, FUEL: fuel, OPERATING_MODE: self.mode}

    def build_source(self, stated: StatedField) -> SourceField:
        """The record field of this technology that an event names."""
        return build_sienna_source(
            ExtensionKind.CONVERSION.value,
            self.name,
            f"{EXTENSIONS_PREFIX}{stated.attribute}",
            value=stated.value,
            unit=stated.unit or None,
        )


def build_conversion_sources(
    state: State, records: ExtensionLookup[ConversionExtension], recorder: ScopedRecorder
) -> WrittenValues:
    """Each technology that a `conversion` record of one region states."""
    conversions = _list_conversions(state, records, recorder)
    values = [value for row in conversions for value in _list_values(row)]
    absent = [value for row in conversions for value in _list_absent_ports(row)]
    return WrittenValues(tuple(values), tuple(absent))


def build_conversion_technologies(
    state: State, records: ExtensionLookup[ConversionExtension]
) -> frozenset[str]:
    """Each name that a `conversion` record gives a technology of the written model.

    A record whose two buses balance in two regions is a trade route and names no technology,
    and a record that states no `bus0` reaches no row, so neither name is taken.
    """
    placed = build_bus_members_by_name(find_bus_members(state))
    return frozenset(
        record.name
        for record in records.list_records()
        if record.bus0 is not None and not is_trade_route(record, placed)
    )


def _build_bus_field(bus_field: str, bus: object) -> StatedField:
    """The record field of one port, whose value is the bus that the field names."""
    return StatedField(bus_field, str(bus), NO_UNIT)


def _list_absent_ports(row: ConversionRow) -> Iterator[AbsentValue]:
    """Each port of the record that reaches no activity ratio of the written model."""
    yield from _list_unshared_ports(row)
    yield from _list_other_region_ports(row)


def _list_unshared_ports(row: ConversionRow) -> Iterator[AbsentValue]:
    """Each port whose bus the record names and whose share it leaves out."""
    for bus_field, share_field in _OUTPUT_PORTS:
        bus = getattr(row.record, bus_field)
        if bus is None or getattr(row.record, share_field) is not None:
            continue
        yield AbsentValue(
            row.build_source(_build_bus_field(bus_field, bus)),
            _NO_EFFICIENCY_NOTE.format(share=share_field),
        )


def _list_other_region_ports(row: ConversionRow) -> Iterator[AbsentValue]:
    """Each further port whose bus balances in a region other than the one of the technology."""
    for bus_field, share_field in _FURTHER_PORTS:
        bus = getattr(row.record, bus_field)
        share = getattr(row.record, share_field)
        if bus is not None and share is not None and not row.is_own_region(str(bus)):
            yield AbsentValue(
                row.build_source(_build_bus_field(bus_field, bus)), _OTHER_REGION_NOTE
            )


# --- the records that hold a technology -----------------------------------------


def _list_conversions(
    state: State, records: ExtensionLookup[ConversionExtension], recorder: ScopedRecorder
) -> list[ConversionRow]:
    """Each record whose two buses balance in one region, keyed by the fuel that rates it."""
    placed = build_bus_members_by_name(find_bus_members(state))
    held = [
        records.get_fields(record.name, CONVERSION_MAPPED_FIELDS)
        for record in records.list_records()
        if not is_trade_route(record, placed)
    ]
    table = pl.DataFrame([_build_row(record) for record in held], schema=CONVERSIONS_SCHEMA)
    kept = drop_skipped(table, [_build_first_bus_rule()], recorder)
    _report_modes(kept, recorder)
    by_name = {record.name: record for record in held}
    return [
        _build_conversion(by_name[row[CONVERSION_NAME]], placed)
        for row in kept.iter_rows(named=True)
    ]


def _build_row(record: ConversionExtension) -> dict[str, Any]:
    return {
        CONVERSION_NAME: record.name,
        HAS_FIRST_BUS: record.bus0 is not None,
        MODE_COUNT: len(list_mode_records(record)),
    }


def _build_conversion(
    record: ConversionExtension, placed: Mapping[str, BusMembers]
) -> ConversionRow:
    rated = build_record_bus(str(record.bus0), placed)
    return ConversionRow(
        name=record.name,
        region=rated.region,
        rated_fuel=rated.fuel,
        mode=build_held_mode(list_mode_records(record)),
        record=record,
        buses=placed,
    )


def _build_first_bus_rule() -> SkipRule:
    """A model's data never stops a translation, so each unreadable record goes alone."""
    return SkipRule(pl.col(HAS_FIRST_BUS), _build_report("state no first bus", _NO_FIRST_BUS_NOTE))


def _report_modes(conversions: pl.DataFrame, recorder: ScopedRecorder) -> None:
    """One `NOT_MAPPED` event for each record that states an operating mode of its own."""
    report = _build_report("state an operating mode of their own", _MODES_NOTE)
    report_not_mapped(conversions, pl.col(MODE_COUNT) == 0, report, recorder)


def _build_report(reason: str, note: str) -> SkipReport:
    return SkipReport(
        pipeline=SIENNA_TO_OSEMOSYS_PIPELINE,
        framework=Framework.SIENNA,
        component=ExtensionKind.CONVERSION.value,
        name_col=CONVERSION_NAME,
        reason=reason,
        counted_noun=CONVERSION_COUNTED_NOUN,
        note=note,
    )


# --- the values of one technology -----------------------------------------------


def _list_values(row: ConversionRow) -> Iterator[WrittenValue]:
    """The flows of the technology, each value that the record states, and its emission rates."""
    yield from _list_flow_values(row)
    if not row.record.p_nom_extendable:
        yield _build_no_investment_value(row)
    yield from _list_record_values(row)
    yield from _list_yearly_values(row)
    yield from _list_cost_values(row)
    yield from _list_rate_values(row)


def _list_flow_values(row: ConversionRow) -> Iterator[WrittenValue]:
    """The fuel that rates the technology, the fuel that it puts out, and each further fuel."""
    yield _build_flow_value(
        row,
        FlowParameter.INPUT_ACTIVITY_RATIO,
        row.rated_fuel,
        RATED_INPUT_RATIO,
        StatedField("bus0", None, NO_UNIT),
        _RATED_DERIVATION,
    )
    if row.record.bus1 is not None and row.record.efficiency is not None:
        yield _build_port_value(row, "bus1", str(row.record.bus1), float(row.record.efficiency))
    for bus_field, share_field in _FURTHER_PORTS:
        bus = getattr(row.record, bus_field)
        share = getattr(row.record, share_field)
        if bus is not None and share is not None and row.is_own_region(str(bus)):
            yield _build_port_value(row, bus_field, str(bus), float(share))


def _build_port_value(row: ConversionRow, bus_field: str, bus: str, share: float) -> WrittenValue:
    """One further fuel of the record: a share above 0 goes out and a share below 0 goes in."""
    fuel = row.build_port_bus(bus).fuel
    stated = StatedField(bus_field, share, UNIT_PER_UNIT)
    if share < 0:
        return _build_flow_value(
            row,
            FlowParameter.INPUT_ACTIVITY_RATIO,
            fuel,
            -share,
            stated,
            _INPUT_DERIVATION,
        )
    return _build_flow_value(
        row, FlowParameter.OUTPUT_ACTIVITY_RATIO, fuel, share, stated, _OUTPUT_DERIVATION
    )


def _build_flow_value(
    row: ConversionRow,
    parameter: str,
    fuel: str,
    ratio: float,
    stated: StatedField,
    derivation: str,
) -> WrittenValue:
    return WrittenValue(
        parameter,
        row.build_flow_keys(fuel),
        ratio,
        UNIT_PER_UNIT,
        row.build_source(stated),
        derivation,
    )


def _build_no_investment_value(row: ConversionRow) -> WrittenValue:
    """The technology builds nothing, because the default of the parameter is no limit.

    `p_nom` is the fleet of the technology, and the written model prices no new capacity of
    one, so a technology that a model could build would move its fuel at no cost. A record
    that states `p_nom_extendable` true is one that the source model builds itself, either the
    producer that the forward leg relayed or a technology that the source model builds at no
    cost, so that one builds and reaches no limit at all.
    """
    stated = StatedField(_EXTENDABLE_FIELD, row.record.p_nom_extendable, NO_UNIT)
    return WrittenValue(
        InvestmentParameter.MAX_CAPACITY_INVESTMENT,
        row.technology_keys,
        NO_INVESTMENT,
        UNIT_MW,
        row.build_source(stated),
        _NO_INVESTMENT_DERIVATION,
    )


def _list_record_values(row: ConversionRow) -> Iterator[WrittenValue]:
    """Each value that the record states for every year of the model."""
    for value in _RECORD_VALUES:
        stated = getattr(row.record, value.field)
        if stated is not None:
            yield _build_value(row, value, row.technology_keys, float(stated))


def _list_yearly_values(row: ConversionRow) -> Iterator[WrittenValue]:
    """Each value that the record keys by its own year."""
    for value in _YEARLY_VALUES:
        for year, stated in sorted((getattr(row.record, value.field) or {}).items()):
            yield _build_value(row, value, row.technology_keys, float(stated), year=year)


def _list_cost_values(row: ConversionRow) -> Iterator[WrittenValue]:
    """What one MWh of the fuel that goes in costs, which OSeMOSYS prices against the mode."""
    cost = row.record.marginal_cost
    if cost is None:
        return
    value = RecordValue(
        SupplyParameter.VARIABLE_OPERATION_COST, "marginal_cost", UNIT_DOLLARS_PER_MWH
    )
    yield _build_value(row, value, row.mode_keys, float(cost))


def _list_rate_values(row: ConversionRow) -> Iterator[WrittenValue]:
    """The tonnes of each pollutant for one MWh of the fuel that goes in."""
    for pollutant, rate in sorted((row.record.emission_rates_t_per_mwh or {}).items()):
        value = RecordValue(
            SupplyParameter.EMISSION_RATE, "emission_rates_t_per_mwh", UNIT_TONNES_PER_MWH
        )
        keys = {**row.technology_keys, POLLUTANT: pollutant, OPERATING_MODE: row.mode}
        yield _build_value(row, value, keys, float(rate))


def _build_value(
    row: ConversionRow,
    value: RecordValue,
    keys: Mapping[str, str],
    number: float,
    year: int | None = None,
) -> WrittenValue:
    stated = StatedField(value.field, number, value.unit)
    return WrittenValue(
        value.parameter,
        keys,
        number,
        value.unit,
        row.build_source(stated),
        _RECORD_DERIVATION,
        year=year,
    )
