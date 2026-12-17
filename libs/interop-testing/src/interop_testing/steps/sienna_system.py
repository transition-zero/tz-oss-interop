"""pytest-bdd vocabulary for Sienna systems, as a pipeline's input and its output.

The Given steps build a system through the ``sienna_system_builder`` fixture that
``Given a Sienna system`` creates. The Then steps read a written system back: the
SiennaSchemas JSON document, its HDF5 time-series companion, and its
``extensions.json`` sidecar.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, parsers, then

from interop.plugins.shared.sienna_constants import SiennaComponent
from interop_testing.builders.sienna_documents import (
    find_sienna_component,
    list_attributes_for,
    read_stored_series,
    sienna_components_of_type,
)
from interop_testing.builders.sienna_systems import (
    HydroLimits,
    ReservoirLevels,
    SiennaSystemBuilder,
)
from interop_testing.files import navigate_json, read_json
from interop_testing.steps.sienna_schema import (
    SYSTEM_PATH,
    assert_no_problems,
    list_type_problems,
)

# Separates the count of a run of values from its value, as in `6 × 0.5`.
RUN_SEPARATOR = "×"


@given("a Sienna system", target_fixture="sienna_system_builder")
def given_sienna_system() -> SiennaSystemBuilder:
    return SiennaSystemBuilder()


@given(parsers.parse('the system contains an area "{name}"'))
def given_system_contains_area(sienna_system_builder: SiennaSystemBuilder, name: str) -> None:
    sienna_system_builder.add_area(name)


@given(parsers.parse('the system contains a bus "{name}"'))
def given_system_contains_bus(sienna_system_builder: SiennaSystemBuilder, name: str) -> None:
    sienna_system_builder.add_bus(name)


@given(parsers.parse('the system contains a bus "{name}" at {base_voltage:g} kV'))
def given_system_contains_bus_at_voltage(
    sienna_system_builder: SiennaSystemBuilder, name: str, base_voltage: float
) -> None:
    sienna_system_builder.add_bus(name, base_voltage=base_voltage)


@given(parsers.parse('the system contains a load zone "{name}"'))
def given_system_contains_load_zone(sienna_system_builder: SiennaSystemBuilder, name: str) -> None:
    sienna_system_builder.add_load_zone(name)


@given(parsers.parse('the system contains a bus "{name}" in load zone "{load_zone}"'))
def given_system_contains_bus_in_load_zone(
    sienna_system_builder: SiennaSystemBuilder, name: str, load_zone: str
) -> None:
    sienna_system_builder.add_bus(name, load_zone=load_zone)


@given(
    parsers.parse(
        'the {sienna_type} "{name}" has a forced outage of {minutes:g} minutes'
        " at probability {probability:g}"
    )
)
def given_component_has_forced_outage(
    sienna_system_builder: SiennaSystemBuilder,
    sienna_type: str,
    name: str,
    minutes: float,
    probability: float,
) -> None:
    sienna_system_builder.add_forced_outage(sienna_type, name, minutes, probability)


@given(parsers.parse('the system contains an OnlineReserve "{name}" in direction {direction}'))
def given_system_contains_online_reserve(
    sienna_system_builder: SiennaSystemBuilder, name: str, direction: str
) -> None:
    sienna_system_builder.add_online_reserve(name, direction)


@given(parsers.parse('the {sienna_type} "{name}" contributes to the OnlineReserve "{reserve}"'))
def given_component_contributes_to_reserve(
    sienna_system_builder: SiennaSystemBuilder, sienna_type: str, name: str, reserve: str
) -> None:
    sienna_system_builder.add_service_member("OnlineReserve", reserve, sienna_type, name)


@given(
    parsers.parse(
        'the system contains a HydroReservoir "{name}" with max_level {max_level:g} '
        "initial_level {initial_level:g} inflow {inflow:g}"
    )
)
def given_system_contains_hydro_reservoir(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    max_level: float,
    initial_level: float,
    inflow: float,
) -> None:
    sienna_system_builder.add_hydro_reservoir(
        name, ReservoirLevels(max_level, initial_level, inflow)
    )


@given(parsers.parse('the HydroReservoir "{name}" states "{field}" set to {value}'))
def given_hydro_reservoir_states_field(
    sienna_system_builder: SiennaSystemBuilder, name: str, field: str, value: str
) -> None:
    """One field of a HydroReservoir that the add step does not take, stated as JSON."""
    sienna_system_builder.set_reservoir_field(name, field, json.loads(value))


@given(parsers.parse('the HydroReservoir "{name}" feeds the HydroTurbine "{turbine}"'))
def given_hydro_reservoir_feeds_turbine(
    sienna_system_builder: SiennaSystemBuilder, name: str, turbine: str
) -> None:
    sienna_system_builder.add_reservoir_turbine(name, turbine)


@given(parsers.parse('the HydroReservoir "{name}" has a per-unit {series} series {values}'))
def given_hydro_reservoir_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, series: str, values: str
) -> None:
    sienna_system_builder.add_reservoir_time_series(
        name, series, [float(value) for value in values.split()]
    )


@given(parsers.parse('the HydroReservoir "{name}" has an inflow series {values} in "{units}"'))
def given_hydro_reservoir_inflow_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, values: str, units: str
) -> None:
    sienna_system_builder.add_reservoir_inflow_series(
        name, [float(value) for value in values.split()], units
    )


@given(parsers.parse('the system contains a bus "{name}" in area "{area}"'))
def given_system_contains_bus_in_area(
    sienna_system_builder: SiennaSystemBuilder, name: str, area: str
) -> None:
    sienna_system_builder.add_bus(name, area=area)


@given(
    parsers.parse(
        'a Sienna system file "{system_path}" with ACBus "{name}" '
        'base_voltage {base_voltage:g} bustype "{bustype}" in area "{area}"'
    )
)
def given_sienna_system_file_with_bus_in_area(
    system_path: str, name: str, base_voltage: float, bustype: str, area: str
) -> None:
    builder = SiennaSystemBuilder()
    builder.add_area(area)
    builder.add_bus(name, area=area)
    builder.set_bus_base_voltage(name, base_voltage)
    builder.set_bus_type(name, bustype)
    builder.save(Path(system_path))


@given(
    parsers.parse(
        'a Sienna system file "{system_path}" with ACBus "{name}" '
        'base_voltage {base_voltage:g} bustype "{bustype}" and no area'
    )
)
def given_sienna_system_file_with_bus_and_no_area(
    system_path: str, name: str, base_voltage: float, bustype: str
) -> None:
    builder = SiennaSystemBuilder()
    builder.add_bus(name)
    builder.set_bus_base_voltage(name, base_voltage)
    builder.set_bus_type(name, bustype)
    builder.save(Path(system_path))


@given(
    parsers.parse(
        'the system contains a ThermalStandard "{name}" on bus "{bus}" '
        "with base_power {base_power:g} rating {rating:g} "
        "active_power_min {active_power_min:g} active_power_max {active_power_max:g} "
        'marginal_cost {marginal_cost:g} prime_mover "{prime_mover}" fuel "{fuel}"'
    )
)
def given_system_contains_thermal_standard(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    bus: str,
    base_power: float,
    rating: float,
    active_power_min: float,
    active_power_max: float,
    marginal_cost: float,
    prime_mover: str,
    fuel: str,
) -> None:
    sienna_system_builder.add_thermal_standard(
        name,
        bus,
        base_power,
        rating,
        active_power_min,
        active_power_max,
        marginal_cost,
        prime_mover,
        fuel,
    )


@given(
    parsers.parse(
        'the system contains a RenewableDispatch "{name}" on bus "{bus}" '
        "with base_power {base_power:g} rating {rating:g} active_power {active_power:g} "
        'marginal_cost {marginal_cost:g} prime_mover "{prime_mover}"'
    )
)
def given_system_contains_renewable_dispatch(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    bus: str,
    base_power: float,
    rating: float,
    active_power: float,
    marginal_cost: float,
    prime_mover: str,
) -> None:
    sienna_system_builder.add_renewable_dispatch(
        name, bus, base_power, rating, active_power, marginal_cost, prime_mover
    )


@given(
    parsers.parse(
        'the system contains a RenewableNonDispatch "{name}" on bus "{bus}" '
        "with base_power {base_power:g} rating {rating:g} active_power {active_power:g} "
        'prime_mover "{prime_mover}"'
    )
)
def given_system_contains_renewable_non_dispatch(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    bus: str,
    base_power: float,
    rating: float,
    active_power: float,
    prime_mover: str,
) -> None:
    sienna_system_builder.add_renewable_non_dispatch(
        name, bus, base_power, rating, active_power, prime_mover
    )


@given(
    parsers.parse(
        'the system contains a HydroDispatch "{name}" on bus "{bus}" '
        "with base_power {base_power:g} rating {rating:g} "
        "active_power_min {active_power_min:g} active_power_max {active_power_max:g} "
        "marginal_cost {marginal_cost:g}"
    )
)
def given_system_contains_hydro_dispatch(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    bus: str,
    base_power: float,
    rating: float,
    active_power_min: float,
    active_power_max: float,
    marginal_cost: float,
) -> None:
    sienna_system_builder.add_hydro_dispatch(
        name, bus, base_power, rating, active_power_min, active_power_max, marginal_cost
    )


@given(
    parsers.parse(
        'the system contains an EnergyReservoirStorage "{name}" on bus "{bus}" '
        "with base_power {base_power:g} storage_capacity {storage_capacity:g} "
        "initial_level {initial_level:g} rating {rating:g} "
        "input_max {input_max:g} output_max {output_max:g} "
        "efficiency_in {efficiency_in:g} efficiency_out {efficiency_out:g} "
        "discharge_cost {discharge_cost:g}"
    )
)
def given_system_contains_energy_reservoir_storage(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    bus: str,
    base_power: float,
    storage_capacity: float,
    initial_level: float,
    rating: float,
    input_max: float,
    output_max: float,
    efficiency_in: float,
    efficiency_out: float,
    discharge_cost: float,
) -> None:
    sienna_system_builder.add_energy_reservoir_storage(
        name,
        bus,
        base_power,
        storage_capacity,
        initial_level,
        rating,
        input_max,
        output_max,
        efficiency_in,
        efficiency_out,
        discharge_cost,
    )


@given(parsers.parse('the RenewableDispatch "{name}" has a max_active_power series {series}'))
def given_renewable_dispatch_max_active_power_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, series: str
) -> None:
    values = [float(v) for v in series.split()]
    sienna_system_builder.add_time_series("RenewableDispatch", name, "max_active_power", values)


@given(
    parsers.parse(
        'the RenewableDispatch "{name}" states a max_active_power series from "{start}" of {series}'
    )
)
def given_renewable_dispatch_max_active_power_series_from(
    sienna_system_builder: SiennaSystemBuilder, name: str, start: str, series: str
) -> None:
    values = [float(value) for value in series.split()]
    sienna_system_builder.add_time_series_from(
        "RenewableDispatch", name, "max_active_power", values, start
    )


@given(parsers.parse('the ThermalStandard "{name}" has a max_active_power series {series}'))
def given_thermal_standard_max_active_power_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, series: str
) -> None:
    values = [float(v) for v in series.split()]
    sienna_system_builder.add_time_series("ThermalStandard", name, "max_active_power", values)


@given(
    parsers.parse(
        'the system contains a Line "{name}" from "{from_bus}" to "{to_bus}" with rating {rating:g}'
    )
)
def given_system_contains_line(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    from_bus: str,
    to_bus: str,
    rating: float,
) -> None:
    sienna_system_builder.add_line(name, from_bus, to_bus, rating)


@given(
    parsers.parse(
        'the system contains a Line "{name}" from "{from_bus}" to "{to_bus}" '
        "with rating {rating:g} r {r:g} x {x:g}"
    )
)
def given_system_contains_line_with_impedance(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    from_bus: str,
    to_bus: str,
    rating: float,
    r: float,
    x: float,
) -> None:
    sienna_system_builder.add_line(name, from_bus, to_bus, rating, r, x)


@given(
    parsers.parse(
        'the system contains a Line "{name}" from "{from_bus}" to "{to_bus}" '
        "with rating {rating:g} r {r:g} x {x:g} b {b:g} g {g:g}"
    )
)
def given_system_contains_line_with_shunt(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    from_bus: str,
    to_bus: str,
    rating: float,
    r: float,
    x: float,
    b: float,
    g: float,
) -> None:
    sienna_system_builder.add_line(name, from_bus, to_bus, rating, r, x, b, g)


@given(
    parsers.parse(
        'the {sienna_type} "{name}" has ext length {length:g} and num_parallel {num_parallel:g}'
    )
)
def given_component_has_ext_length(
    sienna_system_builder: SiennaSystemBuilder,
    sienna_type: str,
    name: str,
    length: float,
    num_parallel: float,
) -> None:
    sienna_system_builder.add_ext(
        sienna_type, name, {"length": length, "num_parallel": num_parallel}
    )


@given(parsers.parse('the Line "{name}" is unavailable'))
def given_line_unavailable(sienna_system_builder: SiennaSystemBuilder, name: str) -> None:
    sienna_system_builder.set_line_available(name, available=False)


@given(parsers.parse('the Line "{name}" has angle_limits min {min_rad:g} max {max_rad:g}'))
def given_line_angle_limits(
    sienna_system_builder: SiennaSystemBuilder, name: str, min_rad: float, max_rad: float
) -> None:
    sienna_system_builder.set_line_angle_limits(name, min_rad, max_rad)


@given(parsers.parse('the Line "{name}" has base_power {base_power:g}'))
def given_line_base_power(
    sienna_system_builder: SiennaSystemBuilder, name: str, base_power: float
) -> None:
    sienna_system_builder.set_line_base_power(name, base_power)


@given(parsers.parse('the Line "{name}" states power_units {power_units}'))
def given_line_power_units(
    sienna_system_builder: SiennaSystemBuilder, name: str, power_units: str
) -> None:
    sienna_system_builder.set_line_power_units(name, power_units)


@given(parsers.parse('the Line "{name}" is extendable in ext'))
def given_line_extendable_in_ext(sienna_system_builder: SiennaSystemBuilder, name: str) -> None:
    sienna_system_builder.add_ext("Line", name, {"s_nom_extendable": True})


@given(
    parsers.parse(
        'the system contains a transformer "{name}" from "{from_bus}" to "{to_bus}" '
        "with rating {rating:g} r {r:g} x {x:g}"
    )
)
def given_system_contains_transformer(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    from_bus: str,
    to_bus: str,
    rating: float,
    r: float,
    x: float,
) -> None:
    sienna_system_builder.add_transformer(name, from_bus, to_bus, rating, r, x)


@given(parsers.parse('the transformer "{name}" has tap {tap:g}'))
def given_transformer_tap(
    sienna_system_builder: SiennaSystemBuilder, name: str, tap: float
) -> None:
    sienna_system_builder.set_transformer_tap(name, tap)


@given(parsers.parse('the transformer "{name}" names circuit {circuit_id:d}'))
def given_transformer_names_circuit(
    sienna_system_builder: SiennaSystemBuilder, name: str, circuit_id: int
) -> None:
    sienna_system_builder.set_transformer_circuit(name, circuit_id)


@given(parsers.parse('the transformer "{name}" states power_units {power_units}'))
def given_transformer_power_units(
    sienna_system_builder: SiennaSystemBuilder, name: str, power_units: str
) -> None:
    sienna_system_builder.set_transformer_power_units(name, power_units)


@given(parsers.parse('the transformer "{name}" states parameter_units {parameter_units}'))
def given_transformer_parameter_units(
    sienna_system_builder: SiennaSystemBuilder, name: str, parameter_units: str
) -> None:
    sienna_system_builder.set_transformer_parameter_units(name, parameter_units)


@given(parsers.parse('the transformer "{name}" has base_power {base_power:g}'))
def given_transformer_base_power(
    sienna_system_builder: SiennaSystemBuilder, name: str, base_power: float
) -> None:
    sienna_system_builder.set_transformer_base_power(name, base_power)


@given(parsers.parse('the transformer "{name}" has alpha {alpha:g} radians'))
def given_transformer_alpha(
    sienna_system_builder: SiennaSystemBuilder, name: str, alpha: float
) -> None:
    sienna_system_builder.set_transformer_alpha(name, alpha)


@given(parsers.parse('the transformer "{name}" names arc {arc_id:d}'))
def given_transformer_names_arc(
    sienna_system_builder: SiennaSystemBuilder, name: str, arc_id: int
) -> None:
    sienna_system_builder.set_transformer_arc(name, arc_id)


@given(parsers.parse('the transformer "{name}" has a magnetizing shunt of {real:g} and {imag:g}'))
def given_transformer_magnetizing_shunt(
    sienna_system_builder: SiennaSystemBuilder, name: str, real: float, imag: float
) -> None:
    sienna_system_builder.set_transformer_magnetizing_shunt(name, real, imag)


@given(parsers.parse('the transformer "{name}" states {field} {base_voltage:g} kV'))
def given_transformer_base_voltage(
    sienna_system_builder: SiennaSystemBuilder, name: str, field: str, base_voltage: float
) -> None:
    sienna_system_builder.set_transformer_base_voltage(name, field, base_voltage)


@given(
    parsers.parse(
        'the transformer "{name}" has a magnetizing shunt that states {field} {value:g} alone'
    )
)
def given_transformer_magnetizing_shunt_part(
    sienna_system_builder: SiennaSystemBuilder, name: str, field: str, value: float
) -> None:
    sienna_system_builder.set_transformer_magnetizing_shunt_part(name, field, value)


@given(parsers.parse('the transformer "{name}" states no {field}'))
def given_transformer_states_no_field(
    sienna_system_builder: SiennaSystemBuilder, name: str, field: str
) -> None:
    sienna_system_builder.drop_transformer_circuit_field(name, field)


@given(
    parsers.parse(
        'the system contains a TransformerCircuit from "{from_bus}" to "{to_bus}" '
        "with rating {rating:g} that no transformer names"
    )
)
def given_system_contains_unnamed_circuit(
    sienna_system_builder: SiennaSystemBuilder, from_bus: str, to_bus: str, rating: float
) -> None:
    sienna_system_builder.add_unnamed_transformer_circuit(from_bus, to_bus, rating)


@given(parsers.parse('the HVDC line "{name}" is unavailable'))
def given_hvdc_line_unavailable(sienna_system_builder: SiennaSystemBuilder, name: str) -> None:
    sienna_system_builder.set_link_available(name, available=False)


@given(parsers.parse('the HVDC line "{name}" states no operational flow limit'))
def given_hvdc_line_without_flow_limit(
    sienna_system_builder: SiennaSystemBuilder, name: str
) -> None:
    sienna_system_builder.drop_link_operational_flow_limit(name)


@given(
    parsers.parse(
        'the HVDC line "{name}" has converter ratings {rating_from:g} at the from bus '
        "and {rating_to:g} at the to bus"
    )
)
def given_hvdc_line_converter_ratings(
    sienna_system_builder: SiennaSystemBuilder, name: str, rating_from: float, rating_to: float
) -> None:
    sienna_system_builder.set_link_converter_ratings(name, rating_from, rating_to)


@given(
    parsers.parse(
        'the HVDC line "{name}" carries {from_to_max:g} MW forward and {to_from_max:g} MW back'
    )
)
def given_hvdc_line_flow_limit(
    sienna_system_builder: SiennaSystemBuilder, name: str, from_to_max: float, to_from_max: float
) -> None:
    sienna_system_builder.set_link_flow_limit(name, from_to_max, to_from_max)


@given(parsers.parse('the HVDC line "{name}" has a p_max_pu series {series}'))
def given_hvdc_line_p_max_pu_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, series: str
) -> None:
    """The share of its capacity that the line may use in each hour, in its companion
    parquet."""
    sienna_system_builder.add_companion_series(
        "TwoTerminalGenericHVDCLine",
        name,
        "p_max_pu_series",
        [float(value) for value in series.split()],
    )


@given(parsers.parse('the HVDC line "{name}" states a p_max_pu series from "{start}" of {series}'))
def given_hvdc_line_p_max_pu_series_from(
    sienna_system_builder: SiennaSystemBuilder, name: str, start: str, series: str
) -> None:
    """The share of each hour that the companion parquet states, from the hour of `start`."""
    sienna_system_builder.add_companion_series_from(
        "TwoTerminalGenericHVDCLine",
        name,
        "p_max_pu_series",
        [float(value) for value in series.split()],
        start,
    )


@given(parsers.parse('the HVDC line "{name}" has a constant loss of {megawatts:g} MW'))
def given_hvdc_line_constant_loss(
    sienna_system_builder: SiennaSystemBuilder, name: str, megawatts: float
) -> None:
    sienna_system_builder.set_link_constant_loss(name, megawatts)


@given(parsers.parse('the HVDC line "{name}" is extendable in ext'))
def given_hvdc_line_extendable_in_ext(
    sienna_system_builder: SiennaSystemBuilder, name: str
) -> None:
    sienna_system_builder.add_ext("TwoTerminalGenericHVDCLine", name, {"p_nom_extendable": True})


@given(parsers.parse('the HVDC line "{name}" has ext p_max_pu {value:g}'))
def given_hvdc_line_ext_p_max_pu(
    sienna_system_builder: SiennaSystemBuilder, name: str, value: float
) -> None:
    sienna_system_builder.add_ext("TwoTerminalGenericHVDCLine", name, {"p_max_pu": value})


@given(parsers.parse('the HVDC line "{name}" has ext p_min_pu {value:g}'))
def given_hvdc_line_ext_p_min_pu(
    sienna_system_builder: SiennaSystemBuilder, name: str, value: float
) -> None:
    sienna_system_builder.add_ext("TwoTerminalGenericHVDCLine", name, {"p_min_pu": value})


@given(
    parsers.parse(
        'the system contains an HVDC line "{name}" from "{from_bus}" to "{to_bus}" '
        "with p_nom {p_nom:g} efficiency {efficiency:g}"
    )
)
def given_system_contains_hvdc_line(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    from_bus: str,
    to_bus: str,
    p_nom: float,
    efficiency: float,
) -> None:
    sienna_system_builder.add_link(name, from_bus, to_bus, p_nom, efficiency)


@given(parsers.parse('the Arc of the Line "{line}" has a per-unit {series_name} series {series}'))
def given_arc_per_unit_series(
    sienna_system_builder: SiennaSystemBuilder, line: str, series_name: str, series: str
) -> None:
    values = [float(v) for v in series.split()]
    sienna_system_builder.add_arc_time_series(line, series_name, values)


@given(parsers.parse('the PowerLoad "{name}" has a max_active_power series {series}'))
def given_power_load_max_active_power_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, series: str
) -> None:
    values = [float(v) for v in series.split()]
    sienna_system_builder.add_time_series("PowerLoad", name, "max_active_power", values)


@given(
    parsers.parse(
        'the PowerLoad "{name}" states a max_active_power series of {series} every {hours:d} hours'
    )
)
def given_power_load_max_active_power_series_every_hours(
    sienna_system_builder: SiennaSystemBuilder, name: str, hours: int, series: str
) -> None:
    """Replace the series of this load with one whose step is `hours` and not one hour."""
    values = [float(v) for v in series.split()]
    sienna_system_builder.set_time_series_resolution(
        "PowerLoad", name, "max_active_power", values, hours
    )


@given(
    parsers.parse(
        'the PowerLoad "{name}" states a max_active_power series from "{start}" of {series}'
    )
)
def given_power_load_max_active_power_series_from(
    sienna_system_builder: SiennaSystemBuilder, name: str, start: str, series: str
) -> None:
    values = [float(v) for v in series.split()]
    sienna_system_builder.add_time_series_from("PowerLoad", name, "max_active_power", values, start)


@given(parsers.parse('the EnergyReservoirStorage "{name}" states "{field}" set to {value}'))
def given_energy_reservoir_storage_states_field(
    sienna_system_builder: SiennaSystemBuilder, name: str, field: str, value: str
) -> None:
    """One field of an EnergyReservoirStorage that the add step does not take, as JSON."""
    sienna_system_builder.set_storage_field(name, field, json.loads(value))


@given(parsers.parse('the EnergyReservoirStorage "{name}" has a {series_name} series {series}'))
def given_energy_reservoir_storage_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, series_name: str, series: str
) -> None:
    values = [float(v) for v in series.split()]
    sienna_system_builder.add_time_series("EnergyReservoirStorage", name, series_name, values)


@given(parsers.parse('the PowerLoad "{name}" states power_units {power_units}'))
def given_power_load_power_units(
    sienna_system_builder: SiennaSystemBuilder, name: str, power_units: str
) -> None:
    sienna_system_builder.set_load_power_units(name, power_units)


@given(
    parsers.parse(
        'the system contains a HydroTurbine "{name}" on bus "{bus}" '
        "with base_power {base_power:g} rating {rating:g} "
        "active_power_min {active_power_min:g} active_power_max {active_power_max:g} "
        "marginal_cost {marginal_cost:g}"
    )
)
def given_system_contains_hydro_turbine(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    bus: str,
    base_power: float,
    rating: float,
    active_power_min: float,
    active_power_max: float,
    marginal_cost: float,
) -> None:
    limits = HydroLimits(base_power, rating, active_power_min, active_power_max, marginal_cost)
    sienna_system_builder.add_hydro_turbine(name, bus, limits)


@given(parsers.parse('the HydroTurbine "{name}" states "{field}" set to {value}'))
def given_hydro_turbine_states_field(
    sienna_system_builder: SiennaSystemBuilder, name: str, field: str, value: str
) -> None:
    """One field of a HydroTurbine that a HydroDispatch does not state, stated as JSON."""
    sienna_system_builder.set_turbine_field(name, field, json.loads(value))


@given(parsers.parse('the system contains {count:d} HydroDispatch units on bus "{bus}"'))
def given_system_contains_hydro_dispatch_units(
    sienna_system_builder: SiennaSystemBuilder, count: int, bus: str
) -> None:
    """Many plain HydroDispatch units, named hydro_1 to hydro_<count>."""
    limits = HydroLimits(100.0, 100.0, 0.0, 100.0, 0.0)
    for number in range(1, count + 1):
        sienna_system_builder.add_hydro_dispatch(f"hydro_{number}", bus, *limits)


@given(parsers.parse('the HydroTurbine "{name}" has a hydro_budget series {series}'))
def given_hydro_turbine_budget_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, series: str
) -> None:
    values = [float(v) for v in series.split()]
    sienna_system_builder.add_time_series("HydroTurbine", name, "hydro_budget", values)


@given(parsers.parse('the HydroDispatch "{name}" has a hydro_budget series {series}'))
def given_hydro_dispatch_budget_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, series: str
) -> None:
    values = [float(v) for v in series.split()]
    sienna_system_builder.add_time_series("HydroDispatch", name, "hydro_budget", values)


@given(parsers.parse('the HydroDispatch "{name}" states power_units {power_units}'))
def given_hydro_dispatch_power_units(
    sienna_system_builder: SiennaSystemBuilder, name: str, power_units: str
) -> None:
    sienna_system_builder.set_generator_power_units(name, power_units)


@given(
    parsers.parse(
        'the system contains a PowerLoad "{name}" on bus "{bus}" '
        "with max_active_power {max_active_power:g}"
    )
)
def given_system_contains_power_load(
    sienna_system_builder: SiennaSystemBuilder, name: str, bus: str, max_active_power: float
) -> None:
    sienna_system_builder.add_power_load(name, bus, max_active_power)


@given(
    parsers.parse(
        'the {sienna_type} "{name}" prices its activity on a curve that bends by {term:g}'
    )
)
def given_generator_curve_bends(
    sienna_system_builder: SiennaSystemBuilder, sienna_type: str, name: str, term: float
) -> None:
    """A quadratic term on the variable cost curve of a generator."""
    sienna_system_builder.set_generator_quadratic_term(name, term)


@given(parsers.parse('the {sienna_type} "{name}" prices its activity on a curve of fuel'))
def given_generator_curve_is_fuel(
    sienna_system_builder: SiennaSystemBuilder, sienna_type: str, name: str
) -> None:
    """A curve whose proportional term is fuel for each MWh, and not dollars."""
    sienna_system_builder.set_generator_cost_curve_field(name, "variable_cost_type", "FUEL")


@given(parsers.parse('the {sienna_type} "{name}" prices its activity on its own base power'))
def given_generator_curve_is_per_unit(
    sienna_system_builder: SiennaSystemBuilder, sienna_type: str, name: str
) -> None:
    """A curve whose proportional term is dollars for each per unit hour of the base power."""
    sienna_system_builder.set_generator_cost_curve_field(name, "power_units", "COMPONENT_BASE")


@given(parsers.parse('the {sienna_type} "{name}" states a vom_cost of {cost:g}'))
def given_generator_own_cost(
    sienna_system_builder: SiennaSystemBuilder, sienna_type: str, name: str, cost: float
) -> None:
    sienna_system_builder.set_generator_own_cost(name, cost)


@given(parsers.parse('the {sienna_type} "{name}" has ext carrier "{carrier}"'))
def given_component_has_ext_carrier(
    sienna_system_builder: SiennaSystemBuilder, sienna_type: str, name: str, carrier: str
) -> None:
    sienna_system_builder.add_ext(sienna_type, name, {"carrier": carrier})


@given(
    parsers.parse(
        'the {sienna_type} "{name}" has ext emission rate {rate:g} t/MWh of "{pollutant}"'
    )
)
def given_component_has_ext_emission_rate(
    sienna_system_builder: SiennaSystemBuilder,
    sienna_type: str,
    name: str,
    rate: float,
    pollutant: str,
) -> None:
    sienna_system_builder.add_emission_rate(sienna_type, name, pollutant, rate)


@given(
    parsers.parse(
        'the system has a representative period "{name}" from "{first_timestamp}" '
        "of {hours:d} hours with weight {weight:g}"
    )
)
def given_system_has_representative_period(
    sienna_system_builder: SiennaSystemBuilder,
    name: str,
    first_timestamp: str,
    hours: int,
    weight: float,
) -> None:
    sienna_system_builder.add_representative_period(name, first_timestamp, hours, weight)


@given(parsers.parse('the {sienna_type} "{name}" has ext "{field}" set to {value}'))
def given_component_has_ext_field(
    sienna_system_builder: SiennaSystemBuilder, sienna_type: str, name: str, field: str, value: str
) -> None:
    """One field of a component's sidecar record, stated as JSON."""
    sienna_system_builder.add_ext(sienna_type, name, {field: json.loads(value)})


@given(
    parsers.parse('the system has a {kind} extension record "{name}" with "{field}" set to {value}')
)
def given_system_has_extension_record(
    sienna_system_builder: SiennaSystemBuilder, kind: str, name: str, field: str, value: str
) -> None:
    """One field of a sidecar record that no component owns, stated as JSON."""
    sienna_system_builder.add_record(kind, name, {field: json.loads(value)})


@given(
    parsers.parse(
        'the system has a load record "{name}" on bus "{bus}" with a p_set series {series}'
    )
)
def given_system_has_load_record_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, bus: str, series: str
) -> None:
    """A load that only the sidecar holds, whose MW in each hour sit in the companion parquet."""
    sienna_system_builder.add_ext("PowerLoad", name, {"bus": bus})
    sienna_system_builder.add_companion_series(
        "PowerLoad",
        name,
        "p_set_series",
        [float(value) for value in series.split()],
    )


@given(parsers.parse('the {sienna_type} "{name}" has an ext "{field}" series {series}'))
def given_component_has_ext_series(
    sienna_system_builder: SiennaSystemBuilder,
    sienna_type: str,
    name: str,
    field: str,
    series: str,
) -> None:
    """A record field that names the companion parquet, which holds one value for each hour."""
    sienna_system_builder.add_companion_series(
        sienna_type, name, field, [float(value) for value in series.split()]
    )


@given(
    parsers.parse(
        'the {sienna_type} "{name}" has an ext "{field}" series {series} at hours "{hours}"'
    )
)
def given_component_has_ext_series_at_hours(
    sienna_system_builder: SiennaSystemBuilder,
    sienna_type: str,
    name: str,
    field: str,
    series: str,
    hours: str,
) -> None:
    """A companion series that holds one value at each named hour and none between."""
    values = [float(value) for value in series.split()]
    at = [int(hour.strip()) for hour in hours.split(",")]
    sienna_system_builder.add_companion_series_at_hours(
        sienna_type, name, field, dict(zip(at, values, strict=True))
    )


@given(parsers.parse('the HVDC line "{name}" has an ext p_max_pu series {series}'))
def given_hvdc_line_has_ext_p_max_pu_series(
    sienna_system_builder: SiennaSystemBuilder, name: str, series: str
) -> None:
    sienna_system_builder.add_companion_series(
        "TwoTerminalGenericHVDCLine",
        name,
        "p_max_pu_series",
        [float(value) for value in series.split()],
    )


@given(parsers.parse('the {sienna_type} "{name}" is committable in ext'))
def given_component_committable_in_ext(
    sienna_system_builder: SiennaSystemBuilder, sienna_type: str, name: str
) -> None:
    sienna_system_builder.add_ext(sienna_type, name, {"committable": True})


@given(parsers.parse('the {sienna_type} "{name}" is p_nom_extendable in ext'))
def given_component_p_nom_extendable_in_ext(
    sienna_system_builder: SiennaSystemBuilder, sienna_type: str, name: str
) -> None:
    sienna_system_builder.add_ext(sienna_type, name, {"p_nom_extendable": True})


@given(parsers.parse('the ThermalStandard "{name}" has ramp_limits up {up:g} down {down:g}'))
def given_thermal_ramp_limits(
    sienna_system_builder: SiennaSystemBuilder, name: str, up: float, down: float
) -> None:
    sienna_system_builder.set_thermal_ramp_limits(name, up, down)


@given(parsers.parse('the ThermalStandard "{name}" states power_units {power_units}'))
def given_thermal_power_units(
    sienna_system_builder: SiennaSystemBuilder, name: str, power_units: str
) -> None:
    sienna_system_builder.set_generator_power_units(name, power_units)


@given(parsers.parse('the ThermalStandard "{name}" has time_limits up {up:g} down {down:g}'))
def given_thermal_time_limits(
    sienna_system_builder: SiennaSystemBuilder, name: str, up: float, down: float
) -> None:
    sienna_system_builder.set_thermal_time_limits(name, up, down)


@given(parsers.parse('the ThermalStandard "{name}" has time_at_status {hours:g}'))
def given_thermal_time_at_status(
    sienna_system_builder: SiennaSystemBuilder, name: str, hours: float
) -> None:
    sienna_system_builder.set_thermal_time_at_status(name, hours)


@given(
    parsers.parse(
        'the ThermalStandard "{name}" has start_up_cost {start_up:g} shut_down_cost {shut_down:g}'
    )
)
def given_thermal_start_stop_costs(
    sienna_system_builder: SiennaSystemBuilder, name: str, start_up: float, shut_down: float
) -> None:
    sienna_system_builder.set_thermal_start_stop_costs(name, start_up, shut_down)


@given(parsers.parse('the ThermalStandard "{name}" has no {field}'))
def given_thermal_standard_lacks_field(
    sienna_system_builder: SiennaSystemBuilder, name: str, field: str
) -> None:
    sienna_system_builder.remove_generator_field(name, field)


@given(parsers.parse('the Line "{name}" states its arc as text'))
def given_line_states_arc_as_text(sienna_system_builder: SiennaSystemBuilder, name: str) -> None:
    sienna_system_builder.set_line_arc_as_text(name)


@given(parsers.parse('the Arc of the Line "{name}" has no {field}'))
def given_line_arc_lacks_field(
    sienna_system_builder: SiennaSystemBuilder, name: str, field: str
) -> None:
    sienna_system_builder.drop_line_arc_field(name, field)


@given(parsers.parse('the bus "{name}" has bustype "{bustype}"'))
def given_bus_has_bustype(
    sienna_system_builder: SiennaSystemBuilder, name: str, bustype: str
) -> None:
    sienna_system_builder.set_bus_type(name, bustype)


@given(parsers.parse('the system has a component "{name}" of the unknown type "{type_name}"'))
def given_system_has_unknown_component(
    sienna_system_builder: SiennaSystemBuilder, name: str, type_name: str
) -> None:
    sienna_system_builder.add_unknown_component(type_name, name)


@given(parsers.parse('the system states schema_version "{schema_version}"'))
def given_system_states_schema_version(
    sienna_system_builder: SiennaSystemBuilder, schema_version: str
) -> None:
    sienna_system_builder.set_schema_version(schema_version)


@given(parsers.parse('the system is saved as "{json_path}"'))
def given_system_is_saved_as(sienna_system_builder: SiennaSystemBuilder, json_path: str) -> None:
    sienna_system_builder.save(Path(json_path))


# ---------- Assertions on a written system ----------


@then(
    parsers.re(
        r'the file "(?P<path>[^"]+)" parses as JSON with '
        r'(?P<count>\d+) components? of type "(?P<sienna_type>[^"]+)"'
    )
)
def assert_sienna_component_count(path: str, count: str, sienna_type: str) -> None:
    data = read_json(path)
    actual = sienna_components_of_type(data, sienna_type)
    assert len(actual) == int(count), (
        f"expected {count} components of type {sienna_type!r} in {path}, "
        f"got {len(actual)}: {[c.get('name') for c in actual]}"
    )


@then(
    parsers.parse(
        'the file "{path}" parses as JSON with component "{sienna_type}" named "{name}"'
        ' having "{field_path}" set to {value}'
    )
)
def assert_sienna_component_field(
    path: str, sienna_type: str, name: str, field_path: str, value: str
) -> None:
    expected = json.loads(value)
    data = read_json(path)
    component = find_sienna_component(data, sienna_type, name)
    actual = navigate_json(component, field_path, f"{path}[{sienna_type}:{name}]")
    assert actual == expected, (
        f"expected [{sienna_type}:{name}].{field_path!r} = {expected!r} in {path}, got {actual!r}"
    )


@then(
    parsers.re(
        r'the file "(?P<path>[^"]+)" parses as JSON with component "(?P<sienna_type>[^"]+)"'
        r' named "(?P<name>[^"]+)" listing (?P<listed_type>\w+) "(?P<listed>[^"]+)"'
        r' in "(?P<field>[^"]+)"'
    )
)
def assert_sienna_component_lists(
    path: str, sienna_type: str, name: str, listed_type: str, listed: str, field: str
) -> None:
    """A field that holds the ids of other components, named here by their names."""
    data = read_json(path)
    component = find_sienna_component(data, sienna_type, name)
    expected = [
        find_sienna_component(data, listed_type, one.strip())["id"] for one in listed.split(",")
    ]
    actual = component.get(field)
    assert actual == expected, (
        f"expected [{sienna_type}:{name}].{field} = {expected!r} ({listed}) in {path}, "
        f"got {actual!r}"
    )


@then(
    parsers.parse(
        'the file "{path}" parses as JSON with component "{sienna_type}" named "{name}"'
        ' having "{field_path}" close to {value:g}'
    )
)
def assert_sienna_component_field_close(
    path: str, sienna_type: str, name: str, field_path: str, value: float
) -> None:
    component = find_sienna_component(read_json(path), sienna_type, name)
    actual = navigate_json(component, field_path, f"{path}[{sienna_type}:{name}]")
    assert actual == pytest.approx(value), (
        f"expected [{sienna_type}:{name}].{field_path!r} ≈ {value!r} in {path}, got {actual!r}"
    )


@then(
    parsers.parse(
        'the written Sienna transformer "{name}" names a circuit with "{field_path}" set to {value}'
    )
)
def assert_sienna_transformer_circuit(name: str, field_path: str, value: str) -> None:
    """A TwoWindingTransformer holds its name alone; its circuit holds the electrical data."""
    document = read_json(SYSTEM_PATH)
    transformer = find_sienna_component(document, SiennaComponent.TWO_WINDING_TRANSFORMER, name)
    circuits = sienna_components_of_type(document, SiennaComponent.TRANSFORMER_CIRCUIT)
    circuit = next((row for row in circuits if row["id"] == transformer["circuit"]), None)
    assert circuit is not None, (
        f"transformer {name!r} names circuit {transformer['circuit']!r}, "
        f"and the document holds circuits {[row['id'] for row in circuits]}"
    )
    actual = navigate_json(circuit, field_path, f"{SYSTEM_PATH}[circuit of {name}]")
    assert actual == json.loads(value), (
        f"expected the circuit of {name!r} to state {field_path!r} = {value}, got {actual!r}"
    )


@then(
    parsers.parse(
        'the file "{path}" parses as JSON with component "{sienna_type}" named "{name}"'
        ' without field "{field_path}"'
    )
)
def assert_sienna_component_field_absent(
    path: str, sienna_type: str, name: str, field_path: str
) -> None:
    """A field the component does not hold, named by a dotted path into its nested structs."""
    component = find_sienna_component(read_json(path), sienna_type, name)
    context = f"{path}[{sienna_type}:{name}]"
    parent_path, _, field = field_path.rpartition(".")
    holder = navigate_json(component, parent_path, context) if parent_path else component
    assert field not in holder, (
        f"expected field {field_path!r} absent from {context}, got {holder!r}"
    )


@then(
    parsers.parse(
        'the h5 file "{path}" has a time series for component "{sienna_type}" named "{name}"'
        ' attribute "{attribute}" with length {length:d}'
    )
)
def assert_h5_ts_length(
    path: str, sienna_type: str, name: str, attribute: str, length: int
) -> None:
    actual = len(read_stored_series(path, sienna_type, name, attribute))
    assert actual == length, f"expected length {length}, got {actual}"


@then(
    parsers.parse(
        'the h5 file "{path}" has a time series for component "{sienna_type}" named "{name}"'
        ' attribute "{attribute}" with values {values}'
    )
)
def assert_h5_ts_values(
    path: str, sienna_type: str, name: str, attribute: str, values: str
) -> None:
    expected = [float(v) for v in values.split()]
    actual = read_stored_series(path, sienna_type, name, attribute)
    assert len(actual) == len(expected), f"expected {expected}, got {actual}"
    for actual_value, expected_value in zip(actual, expected, strict=True):
        assert math.isclose(actual_value, expected_value, rel_tol=1e-9, abs_tol=1e-9), (
            f"expected values {expected}, got {actual}"
        )


@then(
    parsers.parse(
        'the h5 file "{path}" has a time series for component "{sienna_type}" named "{name}"'
        ' attribute "{attribute}" with runs of values {runs}'
    )
)
def assert_h5_ts_runs(path: str, sienna_type: str, name: str, attribute: str, runs: str) -> None:
    """`runs` is a comma-separated list of `<count> × <value>`, in the order of the series."""
    expected = [float(value) for run in runs.split(",") for value in _expand_run(run)]
    assert_h5_ts_values(path, sienna_type, name, attribute, " ".join(map(repr, expected)))


def _expand_run(run: str) -> list[str]:
    count, _, value = run.partition(RUN_SEPARATOR)
    return [value.strip()] * int(count)


@then(parsers.parse('the Sienna systems "{first}" and "{second}" state the same components'))
def assert_same_components(first: str, second: str) -> None:
    """An ensemble states one set of components, so two replications must not disagree."""
    expected = read_json(first)["components"]
    assert expected, f"expected {first} to state components"
    assert read_json(second)["components"] == expected, (
        f"expected {first} and {second} to state the same components"
    )


@then(
    parsers.parse(
        'the Sienna systems "{first}" and "{second}" state the same time series associations'
    )
)
def assert_same_time_series_associations(first: str, second: str) -> None:
    """One association table serves every companion, so the rows must be identical.

    The two fields a store derives from the values are the exception: replications hold
    different values, so their ``uri`` and ``data_hash`` differ.
    """
    key = "time_series_associations"
    expected = _without_value_hashes(read_json(first)[key])
    assert expected, f"expected {first} to state {key}"
    assert _without_value_hashes(read_json(second)[key]) == expected, (
        f"expected {first} and {second} to state the same {key}"
    )


def _without_value_hashes(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in row.items() if k not in ("uri", "data_hash")} for row in rows]


@then("every time series association in the written Sienna system is valid SiennaSchemas 0.2")
def assert_system_series_rows() -> None:
    rows = read_json(SYSTEM_PATH).get("time_series_associations", [])
    assert rows, f"{SYSTEM_PATH} holds no time series association"
    assert_no_problems(list_type_problems("SingleTimeSeries", rows), SYSTEM_PATH)


def _find_extension_records(path: str, kind: str, name: str) -> list[Any]:
    document: dict[str, Any] = read_json(path)
    return [r for r in document.get(kind, []) if r["name"] == name]


@then(
    parsers.parse(
        'the file "{path}" parses as JSON {kind} extension record for "{name}"'
        ' having "{field}" set to {value}'
    )
)
def assert_extension_record_field(path: str, kind: str, name: str, field: str, value: str) -> None:
    expected = json.loads(value)
    matching = _find_extension_records(path, kind, name)
    assert len(matching) == 1, (
        f"expected 1 {kind} record for {name!r} in {path}, got {len(matching)}"
    )
    record = matching[0]
    assert field in record, f"field {field!r} not in record: {record!r}"
    assert record[field] == expected, f"expected {field}={expected!r}, got {record[field]!r}"


@then(
    parsers.parse(
        'the file "{path}" parses as JSON {kind} extension record for "{name}"'
        ' having "{field}" close to {value:g}'
    )
)
def assert_extension_record_field_close(
    path: str, kind: str, name: str, field: str, value: float
) -> None:
    """A number that a translation computes, equal to `value` within a relative 1e-6."""
    matching = _find_extension_records(path, kind, name)
    assert len(matching) == 1, (
        f"expected 1 {kind} record for {name!r} in {path}, got {len(matching)}"
    )
    actual = matching[0].get(field)
    assert isinstance(actual, int | float), f"expected a number in {field!r}, got {actual!r}"
    assert math.isclose(actual, value, rel_tol=1e-6), f"expected {field}≈{value}, got {actual}"


@then(
    parsers.parse('the file "{path}" parses as JSON with no {kind} extension record for "{name}"')
)
def assert_no_extension_record(path: str, kind: str, name: str) -> None:
    matching = _find_extension_records(path, kind, name)
    assert len(matching) == 0, f"expected no {kind} record for {name!r} in {path}, got {matching!r}"


@then(
    parsers.parse(
        'the file "{path}" parses as JSON {kind} extension record for "{name}"'
        ' without field "{field}"'
    )
)
def assert_extension_record_without_field(path: str, kind: str, name: str, field: str) -> None:
    matching = _find_extension_records(path, kind, name)
    assert len(matching) == 1, (
        f"expected 1 {kind} record for {name!r} in {path}, got {len(matching)}"
    )
    record = matching[0]
    assert field not in record, f"expected {field!r} absent from record, got {record!r}"


@then(
    parsers.parse(
        'the file "{path}" parses as JSON where TimeSeriesAssociation for component'
        ' "{owner_type}" owner id {owner_id:d} has resolution "{expected_resolution}"'
    )
)
def assert_ts_association_resolution(
    path: str, owner_type: str, owner_id: int, expected_resolution: str
) -> None:
    actual = _find_ts_association(path, owner_type, owner_id).get("resolution")
    assert actual == expected_resolution, (
        f"expected resolution {expected_resolution!r}, got {actual!r}"
    )


@then(
    parsers.parse(
        'the file "{path}" parses as JSON where TimeSeriesAssociation for component'
        ' "{owner_type}" owner id {owner_id:d} starts at "{expected_start}"'
    )
)
def assert_ts_association_initial_timestamp(
    path: str, owner_type: str, owner_id: int, expected_start: str
) -> None:
    actual = _find_ts_association(path, owner_type, owner_id).get("initial_timestamp")
    assert actual == expected_start, (
        f"expected initial_timestamp {expected_start!r}, got {actual!r}"
    )


@then(
    parsers.parse(
        'the file "{path}" parses as JSON where TimeSeriesAssociation for component'
        ' "{owner_type}" owner id {owner_id:d} has unit_system "{expected_unit_system}"'
    )
)
def assert_ts_association_unit_system(
    path: str, owner_type: str, owner_id: int, expected_unit_system: str
) -> None:
    actual = _find_ts_association(path, owner_type, owner_id).get("unit_system")
    assert actual == expected_unit_system, (
        f"expected unit_system {expected_unit_system!r}, got {actual!r}"
    )


@then(
    parsers.parse(
        'the file "{path}" parses as JSON where TimeSeriesAssociation for component'
        ' "{owner_type}" owner id {owner_id:d} is named "{expected_name}"'
    )
)
def assert_ts_association_name(
    path: str, owner_type: str, owner_id: int, expected_name: str
) -> None:
    actual = _find_ts_association(path, owner_type, owner_id).get("name")
    assert actual == expected_name, f"expected series name {expected_name!r}, got {actual!r}"


@then(
    parsers.parse(
        'the file "{path}" parses as JSON where component "{owner_type}" owner id {owner_id:d}'
        ' has a TimeSeriesAssociation named "{expected_name}"'
    )
)
def assert_ts_association_named(
    path: str, owner_type: str, owner_id: int, expected_name: str
) -> None:
    """An owner can carry several series, so this looks at each of its associations."""
    associations: list[dict[str, Any]] = read_json(path).get("time_series_associations", [])
    names = [
        a.get("name")
        for a in associations
        if a.get("owner_type") == owner_type and a.get("owner_id") == owner_id
    ]
    assert expected_name in names, f"expected a series named {expected_name!r}, got {names!r}"


def _find_ts_association(path: str, owner_type: str, owner_id: int) -> dict[str, Any]:
    associations: list[dict[str, Any]] = read_json(path).get("time_series_associations", [])
    matching = [
        a
        for a in associations
        if a.get("owner_type") == owner_type and a.get("owner_id") == owner_id
    ]
    assert matching, (
        f"no TimeSeriesAssociation for owner_type={owner_type!r} owner_id={owner_id} in {path}"
    )
    return matching[0]


# The SiennaSchemas 0.2 document key, and the two fields of one row under it.
_SERVICE_ASSOCIATIONS = "service_associations"
_SERVICE_ID = "service_id"
_ENTITY_ID = "entity_id"


def list_service_members(data: dict[str, Any], service_type: str, service: str) -> list[int]:
    """The ids of every component that the written system joins to one service."""
    service_id = find_sienna_component(data, service_type, service)["id"]
    return [
        row[_ENTITY_ID]
        for row in data.get(_SERVICE_ASSOCIATIONS, [])
        if row[_SERVICE_ID] == service_id
    ]


@then(
    parsers.parse(
        'the written Sienna system associates the {service_type} "{service}"'
        ' with the {entity_type} "{entity}"'
    )
)
def assert_service_association(
    service_type: str, service: str, entity_type: str, entity: str
) -> None:
    data = read_json(SYSTEM_PATH)
    entity_id = find_sienna_component(data, entity_type, entity)["id"]
    members = list_service_members(data, service_type, service)
    assert entity_id in members, (
        f"expected [{entity_type}:{entity}] (id {entity_id}) to join [{service_type}:{service}]"
        f" in {SYSTEM_PATH}, got member ids {members}"
    )


@then(
    parsers.re(
        r"the written Sienna system associates (?P<count>\d+) units? with the "
        r'(?P<service_type>\w+) "(?P<service>[^"]+)"'
    )
)
def assert_service_member_count(count: str, service_type: str, service: str) -> None:
    members = list_service_members(read_json(SYSTEM_PATH), service_type, service)
    assert len(members) == int(count), (
        f"expected {count} members of [{service_type}:{service}] in {SYSTEM_PATH}, got {members}"
    )


@then(
    parsers.parse(
        'the written Sienna system times the "{series}" series of the {owner_type} "{owner}"'
        ' from "{start}" over {length:d} steps'
    )
)
def assert_series_timing(series: str, owner_type: str, owner: str, start: str, length: int) -> None:
    data = read_json(SYSTEM_PATH)
    owner_id = find_sienna_component(data, owner_type, owner)["id"]
    association = _find_ts_association(SYSTEM_PATH, owner_type, owner_id)
    actual = (association.get("name"), association.get("initial_timestamp"))
    actual_length = association.get("length")
    assert actual == (series, start) and actual_length == length, (
        f"expected [{owner_type}:{owner}] to time {series!r} from {start!r} over {length} steps,"
        f" got {actual!r} over {actual_length!r} steps"
    )


def read_written_attributes(
    attribute_type: str, sienna_type: str, name: str
) -> list[dict[str, Any]]:
    """The attributes of one type that the written system joins to one named component."""
    data = read_json(SYSTEM_PATH)
    component = find_sienna_component(data, sienna_type, name)
    return list_attributes_for(data, attribute_type, sienna_type, component["id"])


def read_one_written_attribute(attribute_type: str, sienna_type: str, name: str) -> dict[str, Any]:
    attributes = read_written_attributes(attribute_type, sienna_type, name)
    assert len(attributes) == 1, (
        f"expected 1 {attribute_type!r} for {sienna_type}:{name} in {SYSTEM_PATH}, "
        f"got {attributes!r}"
    )
    return attributes[0]


@then(parsers.parse('the written Sienna system puts bus "{bus}" in load zone "{load_zone}"'))
def assert_bus_in_load_zone(bus: str, load_zone: str) -> None:
    data = read_json(SYSTEM_PATH)
    zone = find_sienna_component(data, "LoadZone", load_zone)
    actual = find_sienna_component(data, "ACBus", bus).get("load_zone")
    assert actual == zone["id"], (
        f"expected ACBus {bus!r} load_zone {zone['id']} ({load_zone!r}), got {actual!r}"
    )


@then(
    parsers.parse(
        'the written Sienna system states a "{attribute_type}" attribute for "{sienna_type}"'
        ' "{name}" with "{field}" set to {value}'
    )
)
def assert_attribute_field(
    attribute_type: str, sienna_type: str, name: str, field: str, value: str
) -> None:
    attribute = read_one_written_attribute(attribute_type, sienna_type, name)
    expected = json.loads(value)
    assert attribute.get(field) == expected, (
        f"expected {attribute_type}.{field} = {expected!r} for {sienna_type}:{name}, "
        f"got {attribute.get(field)!r}"
    )


@then(
    parsers.parse(
        'the written Sienna system states a "{attribute_type}" attribute for "{sienna_type}"'
        ' "{name}" with "{field}" close to {value:g}'
    )
)
def assert_attribute_field_close(
    attribute_type: str, sienna_type: str, name: str, field: str, value: float
) -> None:
    attribute = read_one_written_attribute(attribute_type, sienna_type, name)
    actual = attribute.get(field)
    assert isinstance(actual, float) and math.isclose(actual, value, rel_tol=1e-6), (
        f"expected {attribute_type}.{field} close to {value!r} for {sienna_type}:{name}, "
        f"got {actual!r}"
    )


@then(
    parsers.parse(
        'the written Sienna system states no "{attribute_type}" attribute for "{sienna_type}"'
        ' "{name}"'
    )
)
def assert_no_attribute(attribute_type: str, sienna_type: str, name: str) -> None:
    attributes = read_written_attributes(attribute_type, sienna_type, name)
    assert not attributes, (
        f"expected no {attribute_type!r} for {sienna_type}:{name}, got {attributes!r}"
    )
