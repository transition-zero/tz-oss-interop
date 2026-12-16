"""``SiennaSystemBuilder``: assemble a Sienna system in a test and serialise it.

The builder is plain Python, so it can be driven directly. The matching
pytest-bdd vocabulary lives in ``interop_testing.steps.sienna_system``, and the
document primitives it writes through in ``interop_testing.builders.sienna_documents``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import polars as pl

from interop.core.extensions import ExtensionKind, get_companion
from interop_testing.builders.sienna_documents import (
    KIND_BY_SIENNA_TYPE,
    TIME_SERIES_INITIAL_TIME,
    TIME_SERIES_RESOLUTION_SECONDS,
    ac_bus,
    hydro_generation_cost,
    per_unit_time_series,
    renewable_generation_cost,
    single_time_series,
    stated_unit_time_series,
    storage_cost,
    thermal_generation_cost,
    write_sienna_system,
)


class HydroLimits(NamedTuple):
    """The ratings and the cost a hydro generator states."""

    base_power: float
    rating: float
    active_power_min: float
    active_power_max: float
    marginal_cost: float


class ReservoirLevels(NamedTuple):
    """The levels and the inflow a HydroReservoir states."""

    max_level: float
    initial_level: float
    inflow: float


def _build_series_key(row: dict[str, Any]) -> tuple[Any, Any, Any]:
    """What names one series of the document: its owner type, its owner and its own name."""
    return row.get("owner_type"), row.get("owner_name"), row.get("name")


def _choose_initial_time(held: list[dict[str, Any]]) -> str:
    """The start of the series that a replacement replaces, or the start of a new series."""
    if not held:
        return TIME_SERIES_INITIAL_TIME
    return str(held[0]["initial_time"])


class SiennaSystemBuilder:
    """Incrementally builds a Sienna system and serialises it once.

    Generators reference their bus by integer id, so the builder tracks the
    name-to-id mapping as buses are added and resolves it when components are
    attached.
    """

    def __init__(self) -> None:
        self._areas: list[dict[str, Any]] = []
        self._load_zones: list[dict[str, Any]] = []
        self._load_zone_ids: dict[str, int] = {}
        self._forced_outages: list[dict[str, Any]] = []
        self._buses: list[dict[str, Any]] = []
        self._generators: list[dict[str, Any]] = []
        self._storage: list[dict[str, Any]] = []
        self._loads: list[dict[str, Any]] = []
        self._arcs: list[dict[str, Any]] = []
        self._lines: list[dict[str, Any]] = []
        self._transformers: list[dict[str, Any]] = []
        self._transformer_circuits: list[dict[str, Any]] = []
        self._links: list[dict[str, Any]] = []
        self._time_series: list[dict[str, Any]] = []
        self._ext: dict[tuple[str, str], dict[str, Any]] = {}
        self._kind_records: dict[tuple[str, str], dict[str, Any]] = {}
        self._companions: dict[str, list[dict[str, Any]]] = {}
        self._area_ids: dict[str, int] = {}
        self._bus_ids: dict[str, int] = {}
        self._arc_by_endpoints: dict[tuple[int, int], int] = {}
        self._next_area_id: int = 1
        self._next_bus_id: int = 1
        self._next_component_id: int = 1
        self._unknown: list[dict[str, Any]] = []
        self._services: list[dict[str, Any]] = []
        self._service_members: list[dict[str, Any]] = []
        self._reservoirs: list[dict[str, Any]] = []
        self._schema_version: str | None = None
        self._saved: bool = False

    def _check_not_saved(self, component_desc: str) -> None:
        if self._saved:
            raise RuntimeError(f"Cannot add {component_desc}: system already saved.")

    def _next_id(self) -> int:
        component_id = self._next_component_id
        self._next_component_id += 1
        return component_id

    def add_area(self, name: str) -> None:
        self._check_not_saved(f"area {name!r}")
        area_id = self._next_area_id
        self._next_area_id += 1
        self._area_ids[name] = area_id
        self._areas.append(
            {"id": area_id, "name": name, "base_power": 100.0, "power_units": "NATURAL_UNITS"}
        )

    def add_load_zone(self, name: str) -> None:
        self._check_not_saved(f"load zone {name!r}")
        zone_id = self._next_id()
        self._load_zone_ids[name] = zone_id
        self._load_zones.append(
            {
                "id": zone_id,
                "name": name,
                "peak_active_power": 0.0,
                "peak_reactive_power": 0.0,
                "base_power": 100.0,
                "power_units": "NATURAL_UNITS",
            }
        )

    def add_bus(
        self,
        name: str,
        area: str | None = None,
        load_zone: str | None = None,
        base_voltage: float | None = None,
    ) -> None:
        self._check_not_saved(f"bus {name!r}")
        bus_id = self._next_bus_id
        self._next_bus_id += 1
        self._bus_ids[name] = bus_id
        bus = ac_bus(bus_id, name)
        if base_voltage is not None:
            bus["base_voltage"] = base_voltage
        if area is not None:
            bus["area"] = self._area_ids[area]
        if load_zone is not None:
            bus["load_zone"] = self._load_zone_ids[load_zone]
        self._buses.append(bus)

    def add_forced_outage(
        self, owner_type: str, owner_name: str, mean_time_to_recovery: float, probability: float
    ) -> None:
        """A GeometricDistributionForcedOutage attribute joined to one named component."""
        self._check_not_saved(f"forced outage for {owner_name!r}")
        self._forced_outages.append(
            {
                "owner_type": owner_type,
                "owner_name": owner_name,
                "attribute": {
                    "id": self._next_id(),
                    "mean_time_to_recovery": mean_time_to_recovery,
                    "outage_transition_probability": probability,
                    "monitored_components": [],
                    "identifier": owner_name,
                },
            }
        )

    def add_thermal_standard(
        self,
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
        self._check_not_saved(f"ThermalStandard {name!r}")
        self._generators.append(
            {
                "sienna_type": "ThermalStandard",
                "id": self._next_id(),
                "name": name,
                "available": True,
                "status": "ONLINE",
                "bus": self._bus_ids[bus],
                "active_power": active_power_min,
                "reactive_power": 0.0,
                "rating": rating,
                "active_power_limits": {"min": active_power_min, "max": active_power_max},
                "operation_cost": thermal_generation_cost(marginal_cost),
                "base_power": base_power,
                "power_units": "NATURAL_UNITS",
                "prime_mover_type": prime_mover,
                "fuel": fuel,
            }
        )

    def add_renewable_dispatch(
        self,
        name: str,
        bus: str,
        base_power: float,
        rating: float,
        active_power: float,
        marginal_cost: float,
        prime_mover: str,
    ) -> None:
        self._check_not_saved(f"RenewableDispatch {name!r}")
        self._generators.append(
            {
                "sienna_type": "RenewableDispatch",
                "id": self._next_id(),
                "name": name,
                "available": True,
                "bus": self._bus_ids[bus],
                "active_power": active_power,
                "reactive_power": 0.0,
                "rating": rating,
                "prime_mover_type": prime_mover,
                "power_factor": 1.0,
                "operation_cost": renewable_generation_cost(marginal_cost),
                "base_power": base_power,
                "power_units": "NATURAL_UNITS",
            }
        )

    def add_renewable_non_dispatch(
        self,
        name: str,
        bus: str,
        base_power: float,
        rating: float,
        active_power: float,
        prime_mover: str,
    ) -> None:
        self._check_not_saved(f"RenewableNonDispatch {name!r}")
        self._generators.append(
            {
                "sienna_type": "RenewableNonDispatch",
                "id": self._next_id(),
                "name": name,
                "available": True,
                "bus": self._bus_ids[bus],
                "active_power": active_power,
                "reactive_power": 0.0,
                "rating": rating,
                "prime_mover_type": prime_mover,
                "power_factor": 1.0,
                "base_power": base_power,
                "power_units": "NATURAL_UNITS",
            }
        )

    def add_hydro_dispatch(
        self,
        name: str,
        bus: str,
        base_power: float,
        rating: float,
        active_power_min: float,
        active_power_max: float,
        marginal_cost: float,
    ) -> None:
        limits = HydroLimits(base_power, rating, active_power_min, active_power_max, marginal_cost)
        self._add_hydro_generator("HydroDispatch", name, bus, limits)

    def add_hydro_turbine(self, name: str, bus: str, limits: HydroLimits) -> None:
        """A HydroTurbine stating only the fields a HydroDispatch also states."""
        self._add_hydro_generator("HydroTurbine", name, bus, limits)

    def _add_hydro_generator(
        self, sienna_type: str, name: str, bus: str, limits: HydroLimits
    ) -> None:
        self._check_not_saved(f"{sienna_type} {name!r}")
        base_power, rating, active_power_min, active_power_max, marginal_cost = limits
        self._generators.append(
            {
                "sienna_type": sienna_type,
                "id": self._next_id(),
                "name": name,
                "available": True,
                "bus": self._bus_ids[bus],
                "active_power": active_power_min,
                "reactive_power": 0.0,
                "rating": rating,
                "prime_mover_type": "HY",
                "active_power_limits": {"min": active_power_min, "max": active_power_max},
                "operation_cost": hydro_generation_cost(marginal_cost),
                "base_power": base_power,
                "power_units": "NATURAL_UNITS",
            }
        )

    def add_energy_reservoir_storage(
        self,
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
        self._check_not_saved(f"EnergyReservoirStorage {name!r}")
        self._storage.append(
            {
                "sienna_type": "EnergyReservoirStorage",
                "id": self._next_id(),
                "name": name,
                "available": True,
                "bus": self._bus_ids[bus],
                "prime_mover_type": "PS",
                "storage_technology_type": "OTHER_MECH",
                "storage_capacity": storage_capacity,
                "storage_level_limits": {"min": 0.0, "max": 1.0},
                "initial_storage_capacity_level": initial_level,
                "rating": rating,
                "active_power": 0.0,
                "input_active_power_limits": {"min": 0.0, "max": input_max},
                "output_active_power_limits": {"min": 0.0, "max": output_max},
                "efficiency": {"in": efficiency_in, "out": efficiency_out},
                "reactive_power": 0.0,
                "base_power": base_power,
                "operation_cost": storage_cost(discharge_cost, cyclic=True),
                "conversion_factor": 1.0,
                "storage_target": initial_level * storage_capacity,
                "cycle_limits": 10000,
                "power_units": "COMPONENT_BASE",
            }
        )

    def _get_storage(self, name: str) -> dict[str, Any]:
        for storage in self._storage:
            if storage["name"] == name:
                return storage
        raise KeyError(f"no storage {name!r} added yet")

    def set_storage_field(self, name: str, field: str, value: Any) -> None:
        """Set one field of an EnergyReservoirStorage that the add call does not take."""
        self._check_not_saved(f"{field} for EnergyReservoirStorage {name!r}")
        self._get_storage(name)[field] = value

    def _generator_by_name(self, name: str) -> dict[str, Any]:
        for generator in self._generators:
            if generator["name"] == name:
                return generator
        raise KeyError(f"no generator {name!r} added yet")

    def set_thermal_ramp_limits(self, name: str, up: float, down: float) -> None:
        self._check_not_saved(f"ramp_limits for ThermalStandard {name!r}")
        self._generator_by_name(name)["ramp_limits"] = {"up": up, "down": down}

    def set_turbine_field(self, name: str, field: str, value: Any) -> None:
        """Set one field of a HydroTurbine that a HydroDispatch does not state."""
        self._check_not_saved(f"{field} for HydroTurbine {name!r}")
        self._generator_by_name(name)[field] = value

    def set_generator_power_units(self, name: str, power_units: str) -> None:
        self._check_not_saved(f"power_units for generator {name!r}")
        self._generator_by_name(name)["power_units"] = power_units

    def set_thermal_time_limits(self, name: str, up: float, down: float) -> None:
        self._check_not_saved(f"time_limits for ThermalStandard {name!r}")
        self._generator_by_name(name)["time_limits"] = {"up": up, "down": down}

    def set_thermal_time_at_status(self, name: str, hours: float) -> None:
        self._check_not_saved(f"time_at_status for ThermalStandard {name!r}")
        self._generator_by_name(name)["time_at_status"] = hours

    def set_thermal_start_stop_costs(self, name: str, start_up: float, shut_down: float) -> None:
        self._check_not_saved(f"start/shut costs for ThermalStandard {name!r}")
        operation_cost = self._generator_by_name(name)["operation_cost"]
        operation_cost["start_up"] = start_up
        operation_cost["shut_down"] = shut_down

    def add_power_load(self, name: str, bus: str, max_active_power: float) -> None:
        self._check_not_saved(f"PowerLoad {name!r}")
        self._loads.append(
            {
                "sienna_type": "PowerLoad",
                "id": self._next_id(),
                "name": name,
                "available": True,
                "bus": self._bus_ids[bus],
                "active_power": max_active_power,
                "reactive_power": 0.0,
                "base_power": max_active_power,
                "max_active_power": max_active_power,
                "max_reactive_power": 0.0,
                "conformity": "UNDEFINED",
                "power_units": "NATURAL_UNITS",
            }
        )

    def set_generator_quadratic_term(self, name: str, term: float) -> None:
        """Bend the variable cost curve of one generator, which OSeMOSYS prices no activity by."""
        self._check_not_saved(f"cost curve of generator {name!r}")
        for row in self._generators:
            if row["name"] != name:
                continue
            curve = row["operation_cost"]["variable_operation_cost"]["value_curve"]
            curve["function_data"]["function_type"] = "QUADRATIC"
            curve["function_data"]["quadratic_term"] = term
            return
        raise KeyError(f"the system holds no generator named {name!r}")

    def set_generator_cost_curve_field(self, name: str, field: str, value: str) -> None:
        """Set one scalar field of the variable cost curve of a generator, such as its basis."""
        self._check_not_saved(f"cost curve of generator {name!r}")
        self._generator_cost_curve(name)[field] = value

    def set_generator_own_cost(self, name: str, cost: float) -> None:
        """The variable operation and maintenance cost of a generator, in dollars for each
        MWh."""
        self._check_not_saved(f"cost curve of generator {name!r}")
        curve = self._generator_cost_curve(name)
        curve["vom_cost"]["function_data"]["proportional_term"] = cost

    def _generator_cost_curve(self, name: str) -> dict[str, Any]:
        for row in self._generators:
            if row["name"] == name:
                curve: dict[str, Any] = row["operation_cost"]["variable_operation_cost"]
                return curve
        raise KeyError(f"the system holds no generator named {name!r}")

    def set_load_power_units(self, name: str, power_units: str) -> None:
        self._check_not_saved(f"power_units for PowerLoad {name!r}")
        self._load_by_name(name)["power_units"] = power_units

    def _load_by_name(self, name: str) -> dict[str, Any]:
        for load in self._loads:
            if load["name"] == name:
                return load
        raise KeyError(f"no PowerLoad {name!r} added yet")

    def add_line(
        self,
        name: str,
        from_bus: str,
        to_bus: str,
        rating: float,
        r: float = 0.0,
        x: float = 0.0,
        b: float = 0.0,
        g: float = 0.0,
    ) -> None:
        self._check_not_saved(f"Line {name!r}")
        arc_id = self._arc_id(from_bus, to_bus)
        self._lines.append(
            {
                "sienna_type": "Line",
                "id": self._next_id(),
                "name": name,
                "available": True,
                "active_power_flow": 0.0,
                "reactive_power_flow": 0.0,
                "arc": arc_id,
                "r": r,
                "x": x,
                "b": {"from": b / 2, "to": b / 2},
                "g": {"from": g / 2, "to": g / 2},
                "rating": rating,
                "base_power": 100.0,
                "power_units": "COMPONENT_BASE",
                "angle_limits": {"min": -1.5707963267948966, "max": 1.5707963267948966},
            }
        )

    def add_transformer(
        self,
        name: str,
        from_bus: str,
        to_bus: str,
        rating: float,
        r: float = 0.0,
        x: float = 0.0,
        tap: float = 1.0,
    ) -> None:
        """A TwoWindingTransformer and the TransformerCircuit that holds its electrical data.

        Both base voltages come from the two buses, which is what a voltage step means.
        """
        self._check_not_saved(f"TwoWindingTransformer {name!r}")
        circuit_id = self._next_id()
        self._transformer_circuits.append(
            {
                "sienna_type": "TransformerCircuit",
                "id": circuit_id,
                "available": True,
                "arc": self._arc_id(from_bus, to_bus),
                "r": r,
                "x": x,
                "tap": tap,
                "rating": rating,
                "base_power": 100.0,
                "power_units": "COMPONENT_BASE",
                "base_voltage_primary": self._base_voltage(from_bus),
                "base_voltage_secondary": self._base_voltage(to_bus),
            }
        )
        self._transformers.append(
            {
                "sienna_type": "TwoWindingTransformer",
                "id": self._next_id(),
                "name": name,
                "circuit": circuit_id,
            }
        )

    def set_transformer_circuit(self, name: str, circuit_id: int) -> None:
        """Point one transformer at a circuit id, which lets a test state a missing one."""
        self._check_not_saved(f"circuit for TwoWindingTransformer {name!r}")
        self._find_transformer(name)["circuit"] = circuit_id

    def set_transformer_tap(self, name: str, tap: float) -> None:
        self._check_not_saved(f"tap for TwoWindingTransformer {name!r}")
        self._find_transformer_circuit(name)["tap"] = tap

    def set_transformer_power_units(self, name: str, power_units: str) -> None:
        self._check_not_saved(f"power_units for TwoWindingTransformer {name!r}")
        self._find_transformer_circuit(name)["power_units"] = power_units

    def set_transformer_parameter_units(self, name: str, parameter_units: str) -> None:
        self._check_not_saved(f"parameter_units for TwoWindingTransformer {name!r}")
        self._find_transformer_circuit(name)["parameter_units"] = parameter_units

    def set_transformer_base_power(self, name: str, base_power: float) -> None:
        self._check_not_saved(f"base_power for TwoWindingTransformer {name!r}")
        self._find_transformer_circuit(name)["base_power"] = base_power

    def set_transformer_alpha(self, name: str, alpha: float) -> None:
        """The phase shift of the circuit, in radians, which PyPSA holds in degrees."""
        self._check_not_saved(f"alpha for TwoWindingTransformer {name!r}")
        self._find_transformer_circuit(name)["alpha"] = alpha

    def set_transformer_arc(self, name: str, arc_id: int) -> None:
        """Point the circuit at an arc id, which lets a test state one the document has not."""
        self._check_not_saved(f"arc for TwoWindingTransformer {name!r}")
        self._find_transformer_circuit(name)["arc"] = arc_id

    def set_transformer_base_voltage(self, name: str, field: str, base_voltage: float) -> None:
        """One base voltage of the circuit, which a test can set apart from the bus voltage."""
        self._check_not_saved(f"{field} for TwoWindingTransformer {name!r}")
        self._find_transformer_circuit(name)[field] = base_voltage

    def set_transformer_magnetizing_shunt(self, name: str, real: float, imag: float) -> None:
        self._check_not_saved(f"magnetizing_shunt for TwoWindingTransformer {name!r}")
        self._find_transformer(name)["magnetizing_shunt"] = {"real": real, "imag": imag}

    def set_transformer_magnetizing_shunt_part(self, name: str, field: str, value: float) -> None:
        """One part of the shunt alone, which SiennaSchemas allows, as both parts are optional."""
        self._check_not_saved(f"magnetizing_shunt for TwoWindingTransformer {name!r}")
        self._find_transformer(name)["magnetizing_shunt"] = {field: value}

    def drop_transformer_circuit_field(self, name: str, field: str) -> None:
        """Take one optional field out of the circuit, so the document states nothing for it."""
        self._check_not_saved(f"{field} for TwoWindingTransformer {name!r}")
        self._find_transformer_circuit(name).pop(field, None)

    def add_unnamed_transformer_circuit(self, from_bus: str, to_bus: str, rating: float) -> None:
        """A TransformerCircuit that no TwoWindingTransformer names, which reaches no table."""
        self._check_not_saved("an unnamed TransformerCircuit")
        self._transformer_circuits.append(
            {
                "sienna_type": "TransformerCircuit",
                "id": self._next_id(),
                "available": True,
                "arc": self._arc_id(from_bus, to_bus),
                "r": 0.0,
                "x": 0.0,
                "tap": 1.0,
                "rating": rating,
                "base_power": 100.0,
                "power_units": "COMPONENT_BASE",
                "base_voltage_primary": self._base_voltage(from_bus),
                "base_voltage_secondary": self._base_voltage(to_bus),
            }
        )

    def _find_transformer(self, name: str) -> dict[str, Any]:
        for transformer in self._transformers:
            if transformer["name"] == name:
                return transformer
        raise KeyError(f"no TwoWindingTransformer {name!r} added yet")

    def _find_transformer_circuit(self, name: str) -> dict[str, Any]:
        circuit_id = self._find_transformer(name)["circuit"]
        for circuit in self._transformer_circuits:
            if circuit["id"] == circuit_id:
                return circuit
        raise KeyError(f"no TransformerCircuit of TwoWindingTransformer {name!r} added yet")

    def _base_voltage(self, bus: str) -> float:
        for row in self._buses:
            if row["name"] == bus:
                return float(row["base_voltage"])
        raise KeyError(f"no bus {bus!r} added yet")

    def _arc_id(self, from_bus: str, to_bus: str) -> int:
        """The Arc between two buses, which several branches of the same pair share."""
        endpoints = (self._bus_ids[from_bus], self._bus_ids[to_bus])
        if endpoints not in self._arc_by_endpoints:
            arc_id = self._next_id()
            self._arcs.append(
                {
                    "sienna_type": "Arc",
                    "id": arc_id,
                    "from_id": endpoints[0],
                    "to_id": endpoints[1],
                }
            )
            self._arc_by_endpoints[endpoints] = arc_id
        return self._arc_by_endpoints[endpoints]

    def add_link(
        self, name: str, from_bus: str, to_bus: str, p_nom: float, efficiency: float
    ) -> None:
        self._check_not_saved(f"TwoTerminalGenericHVDCLine {name!r}")
        arc_id = self._next_id()
        self._arcs.append(
            {
                "sienna_type": "Arc",
                "id": arc_id,
                "from_id": self._bus_ids[from_bus],
                "to_id": self._bus_ids[to_bus],
            }
        )
        self._links.append(
            {
                "sienna_type": "TwoTerminalGenericHVDCLine",
                "id": self._next_id(),
                "name": name,
                "available": True,
                "active_power_flow": 0.0,
                "arc": arc_id,
                "rating": p_nom,
                "operational_flow_limit": {
                    "from_to_min": 0.0,
                    "from_to_max": p_nom,
                    "to_from_min": 0.0,
                    "to_from_max": 0.0,
                },
                "base_power": 100.0,
                "power_units": "NATURAL_UNITS",
                "reactive_power_limits_from": {"min": 0.0, "max": 0.0},
                "reactive_power_limits_to": {"min": 0.0, "max": 0.0},
                "loss": {
                    "power_units": "NATURAL_UNITS",
                    "value_curve": {
                        "curve_type": "INPUT_OUTPUT",
                        "function_data": {
                            "function_type": "LINEAR",
                            "proportional_term": 1.0 - efficiency,
                            "constant_term": 0.0,
                        },
                        "input_at_zero": None,
                    },
                },
            }
        )

    def _line_by_name(self, name: str) -> dict[str, Any]:
        for line in self._lines:
            if line["name"] == name:
                return line
        raise KeyError(f"no Line {name!r} added yet")

    def _link_by_name(self, name: str) -> dict[str, Any]:
        for link in self._links:
            if link["name"] == name:
                return link
        raise KeyError(f"no TwoTerminalGenericHVDCLine {name!r} added yet")

    def set_line_available(self, name: str, available: bool) -> None:
        self._check_not_saved(f"availability for Line {name!r}")
        self._line_by_name(name)["available"] = available

    def set_line_angle_limits(self, name: str, min_rad: float, max_rad: float) -> None:
        self._check_not_saved(f"angle_limits for Line {name!r}")
        self._line_by_name(name)["angle_limits"] = {"min": min_rad, "max": max_rad}

    def set_line_base_power(self, name: str, base_power: float) -> None:
        self._check_not_saved(f"base_power for Line {name!r}")
        self._line_by_name(name)["base_power"] = base_power

    def set_line_power_units(self, name: str, power_units: str) -> None:
        self._check_not_saved(f"power_units for Line {name!r}")
        self._line_by_name(name)["power_units"] = power_units

    def set_link_available(self, name: str, available: bool) -> None:
        self._check_not_saved(f"availability for HVDC line {name!r}")
        self._link_by_name(name)["available"] = available

    def remove_generator_field(self, name: str, field: str) -> None:
        self._check_not_saved(f"removal of {field!r} from {name!r}")
        del self._generator_by_name(name)[field]

    def add_online_reserve(self, name: str, direction: str) -> None:
        """An OnlineReserve that states only the fields SiennaSchemas requires."""
        self._check_not_saved(f"OnlineReserve {name!r}")
        self._services.append(
            {
                "sienna_type": "OnlineReserve",
                "id": self._next_id(),
                "name": name,
                "available": True,
                "time_frame": 0.0,
                "reserve_direction": direction,
            }
        )

    def add_service_member(
        self, service_type: str, service_name: str, owner_type: str, owner_name: str
    ) -> None:
        """A service association that names one component as a contributor to a service."""
        self._check_not_saved(f"member {owner_name!r} of {service_name!r}")
        self._service_members.append(
            {
                "service_type": service_type,
                "service_name": service_name,
                "owner_type": owner_type,
                "owner_name": owner_name,
            }
        )

    def add_hydro_reservoir(self, name: str, levels: ReservoirLevels) -> None:
        """A HydroReservoir that states its levels, its inflow and no cost."""
        self._check_not_saved(f"HydroReservoir {name!r}")
        self._reservoirs.append(
            {
                "sienna_type": "HydroReservoir",
                "id": self._next_id(),
                "name": name,
                "available": True,
                "storage_level_limits": {"min": 0.0, "max": levels.max_level},
                "initial_level": levels.initial_level,
                "inflow": levels.inflow,
                "outflow": 0.0,
                "intake_elevation": 0.0,
                "head_to_volume_factor": {
                    "function_type": "LINEAR",
                    "proportional_term": 1.0,
                    "constant_term": 0.0,
                },
                "operation_cost": {
                    "cost_type": "HYDRO_RES",
                    "level_shortage_cost": 0.0,
                    "level_surplus_cost": 0.0,
                    "spillage_cost": 0.0,
                },
            }
        )

    def _get_reservoir(self, name: str) -> dict[str, Any]:
        for reservoir in self._reservoirs:
            if reservoir["name"] == name:
                return reservoir
        raise KeyError(f"no reservoir {name!r} added yet")

    def set_reservoir_field(self, name: str, field: str, value: Any) -> None:
        """Set one field of a HydroReservoir that the add call does not take."""
        self._check_not_saved(f"{field} for HydroReservoir {name!r}")
        self._get_reservoir(name)[field] = value

    def add_reservoir_turbine(self, name: str, turbine: str) -> None:
        """Name one HydroTurbine among the downstream turbines of a HydroReservoir."""
        self._check_not_saved(f"downstream turbine {turbine!r} for HydroReservoir {name!r}")
        reservoir = self._get_reservoir(name)
        turbine_id = self._generator_by_name(turbine)["id"]
        downstream = reservoir.setdefault("downstream_turbines", [])
        if turbine_id in downstream:
            raise KeyError(f"HydroReservoir {name!r} already feeds {turbine!r}")
        downstream.append(turbine_id)

    def add_unknown_component(self, type_name: str, name: str) -> None:
        """Add a row under a type name that SiennaSchemas does not define."""
        self._check_not_saved(f"{type_name} {name!r}")
        self._unknown.append({"sienna_type": type_name, "id": self._next_id(), "name": name})

    def set_schema_version(self, schema_version: str) -> None:
        self._check_not_saved("a schema_version")
        self._schema_version = schema_version

    def set_line_arc_as_text(self, name: str) -> None:
        """Write the Arc id of a Line as a JSON string, which SiennaSchemas does not allow."""
        self._check_not_saved(f"arc for Line {name!r}")
        line = self._line_by_name(name)
        line["arc"] = str(line["arc"])

    def drop_line_arc_field(self, name: str, field: str) -> None:
        """Take one field out of the Arc that a Line points at."""
        self._check_not_saved(f"removal of {field!r} from the Arc of Line {name!r}")
        arc_id = self._line_by_name(name)["arc"]
        arc = next(arc for arc in self._arcs if arc["id"] == arc_id)
        del arc[field]

    def set_bus_base_voltage(self, name: str, base_voltage: float) -> None:
        self._check_not_saved(f"base_voltage for bus {name!r}")
        self._bus_by_name(name)["base_voltage"] = base_voltage

    def set_bus_type(self, name: str, bustype: str) -> None:
        self._check_not_saved(f"bustype for bus {name!r}")
        self._bus_by_name(name)["bustype"] = bustype

    def _bus_by_name(self, name: str) -> dict[str, Any]:
        for bus in self._buses:
            if bus["name"] == name:
                return bus
        raise KeyError(f"no bus {name!r} added yet")

    def drop_link_operational_flow_limit(self, name: str) -> None:
        self._check_not_saved(f"operational_flow_limit for HVDC line {name!r}")
        del self._link_by_name(name)["operational_flow_limit"]

    def set_link_converter_ratings(self, name: str, rating_from: float, rating_to: float) -> None:
        self._check_not_saved(f"converter ratings for HVDC line {name!r}")
        link = self._link_by_name(name)
        link["rating_from"] = rating_from
        link["rating_to"] = rating_to

    def set_link_flow_limit(self, name: str, from_to_max: float, to_from_max: float) -> None:
        """The megawatts that an HVDC line carries each way, which the add call sets to 0 back."""
        self._check_not_saved(f"operational flow limit for HVDC line {name!r}")
        limit = self._link_by_name(name)["operational_flow_limit"]
        limit["from_to_max"] = from_to_max
        limit["to_from_max"] = to_from_max

    def set_link_constant_loss(self, name: str, megawatts: float) -> None:
        self._check_not_saved(f"constant loss for HVDC line {name!r}")
        self._link_by_name(name)["loss"]["value_curve"]["function_data"]["constant_term"] = (
            megawatts
        )

    def add_time_series(
        self, owner_type: str, owner_name: str, name: str, values: list[float]
    ) -> None:
        self._check_not_saved(f"time series {name!r} for {owner_name!r}")
        self._time_series.append(single_time_series(owner_type, owner_name, name, values))

    def add_time_series_from(
        self, owner_type: str, owner_name: str, name: str, values: list[float], start: str
    ) -> None:
        """Add a series whose first value falls at ``start``, not at the default start."""
        self._check_not_saved(f"time series {name!r} for {owner_name!r}")
        self._time_series.append(single_time_series(owner_type, owner_name, name, values, start))

    def set_time_series_resolution(
        self, owner_type: str, owner_name: str, name: str, values: list[float], hours: int
    ) -> None:
        """Replace the series of one owner with one whose step is ``hours``.

        The replacement keeps the start of the series that it replaces, so a fixture that
        states its own start keeps that start and only its step changes.
        """
        self._check_not_saved(f"time series {name!r} for {owner_name!r}")
        key = (owner_type, owner_name, name)
        held = [row for row in self._time_series if _build_series_key(row) == key]
        self._time_series = [row for row in self._time_series if _build_series_key(row) != key]
        self._time_series.append(
            single_time_series(
                owner_type,
                owner_name,
                name,
                values,
                initial_time=_choose_initial_time(held),
                resolution_seconds=hours * TIME_SERIES_RESOLUTION_SECONDS,
            )
        )

    def add_arc_time_series(self, line: str, name: str, values: list[float]) -> None:
        """Add a per-unit series that the Arc of a Line owns, which has no name."""
        self._check_not_saved(f"time series {name!r} for the Arc of {line!r}")
        arc_id = self._line_by_name(line)["arc"]
        self._time_series.append(per_unit_time_series("Arc", arc_id, name, values))

    def add_reservoir_time_series(self, reservoir: str, name: str, values: list[float]) -> None:
        """Add a per-unit series that a HydroReservoir owns."""
        self._check_not_saved(f"time series {name!r} for HydroReservoir {reservoir!r}")
        reservoir_id = next(row["id"] for row in self._reservoirs if row["name"] == reservoir)
        self._time_series.append(per_unit_time_series("HydroReservoir", reservoir_id, name, values))

    def add_reservoir_inflow_series(self, reservoir: str, values: list[float], units: str) -> None:
        """Add an inflow series in natural units that a HydroReservoir owns."""
        self._check_not_saved(f"inflow series for HydroReservoir {reservoir!r}")
        reservoir_id = next(row["id"] for row in self._reservoirs if row["name"] == reservoir)
        self._time_series.append(
            stated_unit_time_series("HydroReservoir", reservoir_id, "inflow", values, units)
        )

    def add_ext(self, owner_type: str, owner_name: str, ext: dict[str, Any]) -> None:
        """Add (and merge) extensions.json fields for one component, keyed by owner."""
        self._check_not_saved(f"ext for {owner_name!r}")
        self._ext.setdefault((owner_type, owner_name), {}).update(ext)

    def add_emission_rate(
        self, owner_type: str, owner_name: str, pollutant: str, rate: float
    ) -> None:
        """Add one pollutant to the generator's ``emission_rates_t_per_mwh`` record field."""
        self._check_not_saved(f"emission rate for {owner_name!r}")
        ext = self._ext.setdefault((owner_type, owner_name), {})
        ext.setdefault("emission_rates_t_per_mwh", {})[pollutant] = rate

    def add_representative_period(
        self, name: str, first_timestamp: str, hours: int, weight: float
    ) -> None:
        """Add a ``representative_period`` record, which no component owns."""
        self.add_record(
            "representative_period",
            name,
            {"first_timestamp": first_timestamp, "hours": hours, "weight": weight},
        )

    def add_record(self, kind: str, name: str, fields: dict[str, Any]) -> None:
        """Add (and merge) the fields of a sidecar record that no component owns."""
        self._check_not_saved(f"{kind} record {name!r}")
        self._kind_records.setdefault((kind, name), {}).update(fields)

    def add_companion_series(
        self, owner_type: str, owner_name: str, field: str, values: list[float]
    ) -> None:
        """Name a companion parquet in a record, and write one value for each hour into it.

        The file and the value column are the ones that the kind of the owner states for the
        field, so a reader finds the values where it looks for them.
        """
        self.add_companion_series_from(
            owner_type, owner_name, field, values, TIME_SERIES_INITIAL_TIME
        )

    def add_companion_series_from(
        self, owner_type: str, owner_name: str, field: str, values: list[float], start: str
    ) -> None:
        """Add a companion series whose first value falls at ``start``, not at the default
        start."""
        companion = get_companion(ExtensionKind(KIND_BY_SIENNA_TYPE[owner_type]))
        filename = companion.filename
        column = companion.columns[field]
        self.add_ext(owner_type, owner_name, {field: filename})
        first = datetime.fromisoformat(start)
        step = timedelta(seconds=TIME_SERIES_RESOLUTION_SECONDS)
        self._companions.setdefault(filename, []).extend(
            {"snapshot": first + index * step, "name": owner_name, column: value}
            for index, value in enumerate(values)
        )

    def add_companion_series_at_hours(
        self, owner_type: str, owner_name: str, field: str, values: dict[int, float]
    ) -> None:
        """Add a companion series that holds one value at each named hour and none between.

        A series whose snapshots skip an hour states no step that one PyPSA column can hold.
        """
        companion = get_companion(ExtensionKind(KIND_BY_SIENNA_TYPE[owner_type]))
        column = companion.columns[field]
        self.add_ext(owner_type, owner_name, {field: companion.filename})
        first = datetime.fromisoformat(TIME_SERIES_INITIAL_TIME)
        step = timedelta(seconds=TIME_SERIES_RESOLUTION_SECONDS)
        self._companions.setdefault(companion.filename, []).extend(
            {"snapshot": first + hour * step, "name": owner_name, column: value}
            for hour, value in sorted(values.items())
        )

    def save(self, path: Path) -> None:
        if self._saved:
            raise RuntimeError("System already saved. Cannot call save() twice.")
        sections: dict[str, list[dict[str, Any]]] = {}
        if self._areas:
            sections["areas"] = self._areas
        if self._load_zones:
            sections["load_zones"] = self._load_zones
        if self._forced_outages:
            sections["forced_outages"] = self._forced_outages
        sections["buses"] = self._buses
        if self._generators:
            sections["generators"] = self._generators
        if self._storage:
            sections["storage"] = self._storage
        if self._loads:
            sections["loads"] = self._loads
        if self._arcs:
            sections["arcs"] = self._arcs
        if self._lines:
            sections["lines"] = self._lines
        if self._transformers:
            sections["transformers"] = self._transformers
        # A circuit that no transformer names is a document of its own, so it needs its own gate.
        if self._transformer_circuits:
            sections["transformer_circuits"] = self._transformer_circuits
        if self._links:
            sections["links"] = self._links
        if self._unknown:
            sections["unknown"] = self._unknown
        if self._services:
            sections["services"] = self._services
        if self._service_members:
            sections["service_members"] = self._service_members
        if self._reservoirs:
            sections["reservoirs"] = self._reservoirs
        if self._time_series:
            sections["time_series"] = self._time_series
        if self._ext or self._kind_records:
            sections["ext"] = [
                {"owner_type": owner_type, "owner_name": owner_name, "ext": ext}
                for (owner_type, owner_name), ext in self._ext.items()
            ] + [
                {"kind": kind, "owner_name": name, "ext": ext}
                for (kind, name), ext in self._kind_records.items()
            ]
        write_sienna_system(path, sections, schema_version=self._schema_version)
        for filename, rows in self._companions.items():
            pl.DataFrame(rows).write_parquet(path.parent / filename)
        self._saved = True
