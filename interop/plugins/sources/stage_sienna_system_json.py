from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import IO, Any, ClassVar, NamedTuple

import numpy as np
import pandas as pd
import polars as pl
from infrastore import Store
from numpy.typing import NDArray
from pydantic import BaseModel

from interop.core.pipeline import StagedSource, State
from interop.plugins.shared.binary_input import INFRASTORE_COMPANION, read_binary_container
from interop.plugins.shared.constants import StagedTimeSeriesCol
from interop.plugins.shared.extensions_sidecar import StagesExtensionsSidecar
from interop.plugins.shared.parse_faults import ParseFaultLog
from interop.plugins.shared.sienna_constants import (
    SIENNA_ID_COLUMN,
    SIENNA_NAME_COLUMN,
    SIENNA_SOURCE_AREAS_SCHEMA,
    SIENNA_SOURCE_ATTRIBUTE_OWNERS_SCHEMA,
    SIENNA_SOURCE_BUSES_SCHEMA,
    SIENNA_SOURCE_OTHER_COMPONENTS_SCHEMA,
    SIENNA_SOURCE_SERVICE_MEMBERS_SCHEMA,
    InfraStoreSidecar,
    SiennaACBusCol,
    SiennaArcCol,
    SiennaAreaCol,
    SiennaAttributeAssociationCol,
    SiennaComponent,
    SiennaGeneratorCol,
    SiennaLineCol,
    SiennaSchemasSystem,
    SiennaServiceAssociationCol,
    SiennaStagedAssociationCol,
    SiennaTable,
    SiennaTransformerCircuitCol,
    SiennaTwoWindingTransformerCol,
    SiennaUnitSystem,
    TimeSeriesAssociationCol,
)
from interop.plugins.shared.sienna_document import read_system_document
from interop.plugins.shared.sienna_time_series import build_capacity_by_owner, has_series_capacity
from interop.plugins.shared.warning_text import name_a_few
from interop.ports.errors import MissingInputError
from interop.ports.outbound.filesystem import (
    FilesystemPort,
    InputFile,
    Location,
    location_name,
)

log = logging.getLogger(__name__)

# Rows of one series read and written per block, which bounds peak memory. One block is one
# parquet file, so a long series becomes a few files that are scanned back as one frame.
_TIME_SERIES_CHUNK_ROWS = 1_000_000

# SiennaSchemas types routed to each reverse intermediate table. Each is a key in the
# top-level type->list container.
_GENERATOR_TYPES = (
    SiennaComponent.THERMAL_STANDARD,
    SiennaComponent.RENEWABLE_DISPATCH,
    SiennaComponent.RENEWABLE_NON_DISPATCH,
    SiennaComponent.HYDRO_DISPATCH,
    SiennaComponent.HYDRO_TURBINE,
)
_STORAGE_TYPES = (SiennaComponent.ENERGY_RESERVOIR_STORAGE,)
_LOAD_TYPES = (SiennaComponent.POWER_LOAD, SiennaComponent.INTERRUPTIBLE_POWER_LOAD)
_LINE_TYPES = (SiennaComponent.LINE, SiennaComponent.MONITORED_LINE)
_LINK_TYPES = (SiennaComponent.TWO_TERMINAL_GENERIC_HVDC_LINE,)
# A transformer names a circuit, and the circuit holds the electrical data, so one staged
# row joins the two.
_TRANSFORMER_TYPES = (
    SiennaComponent.TWO_WINDING_TRANSFORMER,
    SiennaComponent.TRANSFORMER_CIRCUIT,
)
# Every field a staged transformer row takes from its circuit.
_TRANSFORMER_CIRCUIT_FIELDS: tuple[str, ...] = (
    SiennaTransformerCircuitCol.AVAILABLE,
    SiennaTransformerCircuitCol.ARC,
    SiennaTransformerCircuitCol.R,
    SiennaTransformerCircuitCol.X,
    SiennaTransformerCircuitCol.TAP,
    SiennaTransformerCircuitCol.ALPHA,
    SiennaTransformerCircuitCol.RATING,
    SiennaTransformerCircuitCol.POWER_UNITS,
    SiennaTransformerCircuitCol.PARAMETER_UNITS,
    SiennaTransformerCircuitCol.BASE_POWER,
    SiennaTransformerCircuitCol.BASE_VOLTAGE_PRIMARY,
    SiennaTransformerCircuitCol.BASE_VOLTAGE_SECONDARY,
)
_RESERVOIR_TYPES = (SiennaComponent.HYDRO_RESERVOIR,)
# A reservoir series is a level or a flow, not a share of a capacity, so it stays as stated.
_STATED_UNIT_OWNER_TYPES = frozenset(_RESERVOIR_TYPES)
# The types that a table above holds, or that staging folds into another row.
_HELD_TYPES = frozenset(
    {
        SiennaComponent.AREA,
        SiennaComponent.AC_BUS,
        SiennaComponent.ARC,
        *_GENERATOR_TYPES,
        *_STORAGE_TYPES,
        *_LOAD_TYPES,
        *_LINE_TYPES,
        *_LINK_TYPES,
        *_TRANSFORMER_TYPES,
        *_RESERVOIR_TYPES,
    }
)


class StageSiennaSystemJsonParams(BaseModel):
    system_json_path: InputFile
    time_series_h5_path: InputFile
    # What the hop before this one set aside. Only this translator writes a sidecar, so a
    # SiennaSchemas system from a partner is the system JSON and its HDF5 companion and
    # nothing more.
    extensions_json_path: InputFile | None = None


class StageSiennaSystemJson(StagesExtensionsSidecar, StagedSource):
    name: ClassVar[str] = "stage_sienna_system_json"
    params_schema: ClassVar[type[BaseModel] | None] = StageSiennaSystemJsonParams
    prefix: ClassVar[str] = "sienna"

    def __init__(self, fs: FilesystemPort) -> None:
        self._fs = fs

    def load_into_state(self, params: BaseModel | None, staging_dir: Path) -> State:
        if not isinstance(params, StageSiennaSystemJsonParams):
            raise TypeError(
                f"{type(self).__name__} requires {StageSiennaSystemJsonParams.__name__}, "
                f"got {type(params).__name__}"
            )
        if not self._fs.can_read(params.system_json_path):
            raise MissingInputError(self.name, "system JSON", f"{params.system_json_path}")
        if not self._fs.can_read(params.time_series_h5_path):
            raise MissingInputError(self.name, "HDF5 companion", f"{params.time_series_h5_path}")
        faults = ParseFaultLog(self.name)
        system = self._read_system(params.system_json_path, faults)
        staged = self._stage_system(system, params.time_series_h5_path, staging_dir)
        extensions = self._stage_extensions_sidecar(params.extensions_json_path, faults)
        return State(
            staging_dir=staging_dir,
            source_topology=staged.topology,
            source_time_series=staged.time_series,
            source_extensions=extensions,
            source_extension_series=self._stage_extension_companions(
                params.extensions_json_path, extensions
            ),
            validation_errors=faults.errors,
        )

    def _read_system(self, system_path: Location, faults: ParseFaultLog) -> dict[str, Any]:
        with self._fs.open_read(system_path) as system_file:
            return read_system_document(system_file, faults.build_faults(str(system_path)))

    def _stage_system(
        self, system: dict[str, Any], h5_path: Location, staging_dir: Path
    ) -> StagedSystem:
        with self._fs.open_read(h5_path) as h5_file:
            return stage_system(system, h5_file, staging_dir, location_name(h5_path))


class StagedSystem(NamedTuple):
    """One Sienna system staged onto disk: its tables, and its series by owner and name."""

    topology: dict[str, pl.LazyFrame]
    time_series: dict[tuple[str, str], pl.LazyFrame]


def stage_system(
    system: dict[str, Any], h5_file: IO[bytes], staging_dir: Path, h5_name: str
) -> StagedSystem:
    """Stage one system JSON and its HDF5 companion into lazy scans under ``staging_dir``.

    Every frame it returns scans a path under ``staging_dir``, so two systems staged into
    one directory would each read whichever wrote last. An ensemble gives each replication
    a directory of its own.

    ``h5_name`` names the companion in the fault of a read that stopped. Only the reads of
    the companion carry that name, so a write that fails under ``staging_dir`` keeps its own
    type and names the scratch file that it could not write.
    """
    topology = stage_topology(system, staging_dir)
    time_series = _stage_time_series(system, h5_file, staging_dir, h5_name)
    return StagedSystem(topology=topology, time_series=time_series)


def stage_topology(system: dict[str, Any], staging_dir: Path) -> dict[str, pl.LazyFrame]:
    components = system.get(SiennaSchemasSystem.COMPONENTS, {})

    area_name_by_id = _build_name_by_id(components, SiennaComponent.AREA)

    frames: dict[str, pl.LazyFrame] = {}
    area_rows = [
        {SiennaAreaCol.ID: area_id, SiennaAreaCol.NAME: area_name}
        for area_id, area_name in area_name_by_id.items()
    ]
    _stage_table(area_rows, SIENNA_SOURCE_AREAS_SCHEMA, SiennaTable.AREAS, staging_dir, frames)

    bus_groups = _BusGroupNames(
        area_name_by_id, _build_name_by_id(components, SiennaComponent.LOAD_ZONE)
    )
    bus_rows = [_bus_row(c, bus_groups) for c in components.get(SiennaComponent.AC_BUS, [])]
    _stage_table(bus_rows, SIENNA_SOURCE_BUSES_SCHEMA, SiennaTable.BUSES, staging_dir, frames)

    generator_rows = [
        _component_row(c, sienna_type)
        for sienna_type in _GENERATOR_TYPES
        for c in components.get(sienna_type, [])
    ]
    _stage_table(generator_rows, None, SiennaTable.GENERATORS, staging_dir, frames)

    storage_rows = [
        _component_row(c, sienna_type)
        for sienna_type in _STORAGE_TYPES
        for c in components.get(sienna_type, [])
    ]
    _stage_table(storage_rows, None, SiennaTable.STORAGE, staging_dir, frames)

    load_rows = [
        _component_row(c, sienna_type)
        for sienna_type in _LOAD_TYPES
        for c in components.get(sienna_type, [])
    ]
    _stage_table(load_rows, None, SiennaTable.LOADS, staging_dir, frames)

    arc_endpoints = {
        arc[SiennaArcCol.ID]: (arc[SiennaArcCol.FROM], arc[SiennaArcCol.TO])
        for arc in components.get(SiennaComponent.ARC, [])
    }
    line_rows = [
        _line_row(c, sienna_type, arc_endpoints)
        for sienna_type in _LINE_TYPES
        for c in components.get(sienna_type, [])
    ]
    _stage_table(line_rows, None, SiennaTable.LINES, staging_dir, frames)

    transformer_rows = _build_transformer_rows(components, arc_endpoints)
    _stage_table(transformer_rows, None, SiennaTable.TRANSFORMERS, staging_dir, frames)

    link_rows = [
        _line_row(c, sienna_type, arc_endpoints)
        for sienna_type in _LINK_TYPES
        for c in components.get(sienna_type, [])
    ]
    _stage_table(link_rows, None, SiennaTable.LINKS, staging_dir, frames)

    reservoir_rows = [
        _component_row(c, sienna_type)
        for sienna_type in _RESERVOIR_TYPES
        for c in components.get(sienna_type, [])
    ]
    _stage_table(reservoir_rows, None, SiennaTable.RESERVOIRS, staging_dir, frames)
    _stage_unheld(system, staging_dir, frames)
    return frames


def _stage_unheld(
    system: dict[str, Any], staging_dir: Path, frames: dict[str, pl.LazyFrame]
) -> None:
    """Stage by name each component, service member and attribute that no table above holds."""
    components = system.get(SiennaSchemasSystem.COMPONENTS, {})
    owner_by_id = {
        component[SIENNA_ID_COLUMN]: (sienna_type, component.get(SIENNA_NAME_COLUMN))
        for sienna_type, rows in components.items()
        for component in rows
    }
    other_rows = [
        {
            SiennaGeneratorCol.SIENNA_TYPE: sienna_type,
            SIENNA_ID_COLUMN: component[SIENNA_ID_COLUMN],
            SIENNA_NAME_COLUMN: component.get(SIENNA_NAME_COLUMN),
        }
        for sienna_type, rows in components.items()
        if sienna_type not in _HELD_TYPES
        for component in rows
    ]
    other_rows.extend(_list_unnamed_circuits(components))
    _stage_table(
        other_rows,
        SIENNA_SOURCE_OTHER_COMPONENTS_SCHEMA,
        SiennaTable.OTHER_COMPONENTS,
        staging_dir,
        frames,
    )
    _stage_table(
        _build_service_member_rows(system, owner_by_id),
        SIENNA_SOURCE_SERVICE_MEMBERS_SCHEMA,
        SiennaTable.SERVICE_MEMBERS,
        staging_dir,
        frames,
    )
    _stage_table(
        _build_attribute_owner_rows(system, owner_by_id),
        SIENNA_SOURCE_ATTRIBUTE_OWNERS_SCHEMA,
        SiennaTable.ATTRIBUTE_OWNERS,
        staging_dir,
        frames,
    )


def _build_service_member_rows(
    system: dict[str, Any], owner_by_id: dict[int, tuple[str, str | None]]
) -> list[dict[str, Any]]:
    """Each service association whose service and member are both kept, by type and name."""
    rows: list[dict[str, Any]] = []
    for association in system.get(SiennaSchemasSystem.SERVICE_ASSOCIATIONS, []):
        service = owner_by_id.get(association[SiennaServiceAssociationCol.SERVICE_ID])
        member = owner_by_id.get(association[SiennaServiceAssociationCol.ENTITY_ID])
        if service is not None and member is not None:
            rows.append(
                {
                    SiennaStagedAssociationCol.SERVICE_TYPE: service[0],
                    SiennaStagedAssociationCol.SERVICE_NAME: service[1],
                    SiennaStagedAssociationCol.COMPONENT_TYPE: member[0],
                    SiennaStagedAssociationCol.COMPONENT_NAME: member[1],
                }
            )
    return rows


def _build_attribute_owner_rows(
    system: dict[str, Any], owner_by_id: dict[int, tuple[str, str | None]]
) -> list[dict[str, Any]]:
    """Each supplemental attribute association whose component is kept, by component name."""
    rows: list[dict[str, Any]] = []
    for association in system.get(SiennaSchemasSystem.SUPPLEMENTAL_ATTRIBUTE_ASSOCIATIONS, []):
        owner = owner_by_id.get(association[SiennaAttributeAssociationCol.COMPONENT_ID])
        if owner is not None:
            rows.append(
                {
                    SiennaStagedAssociationCol.ATTRIBUTE_TYPE: association[
                        SiennaAttributeAssociationCol.ATTRIBUTE_TYPE
                    ],
                    SiennaStagedAssociationCol.COMPONENT_TYPE: owner[0],
                    SiennaStagedAssociationCol.COMPONENT_NAME: owner[1],
                }
            )
    return rows


def _list_unnamed_circuits(components: dict[str, Any]) -> list[dict[str, Any]]:
    """Each TransformerCircuit that no TwoWindingTransformer names, as an unheld row.

    A transformer row reaches its circuit by the id the transformer states, so a circuit no
    transformer names reaches no table. The unheld report names it by its id, because a
    TransformerCircuit states no name.
    """
    named = {
        transformer[SiennaTwoWindingTransformerCol.CIRCUIT]
        for transformer in components.get(SiennaComponent.TWO_WINDING_TRANSFORMER, [])
    }
    return [
        {
            SiennaGeneratorCol.SIENNA_TYPE: SiennaComponent.TRANSFORMER_CIRCUIT.value,
            SIENNA_ID_COLUMN: circuit[SiennaTransformerCircuitCol.ID],
            SIENNA_NAME_COLUMN: circuit.get(SIENNA_NAME_COLUMN),
        }
        for circuit in components.get(SiennaComponent.TRANSFORMER_CIRCUIT, [])
        if circuit[SiennaTransformerCircuitCol.ID] not in named
    ]


def _build_transformer_rows(
    components: dict[str, Any], arc_endpoints: dict[int, tuple[int, int]]
) -> list[dict[str, Any]]:
    """One row for each TwoWindingTransformer, holding the fields of the circuit it names.

    A transformer whose circuit the document does not state keeps its row, with no circuit
    field, so the step drops it with an event rather than the source losing it in silence.
    """
    circuits = {
        circuit[SiennaTransformerCircuitCol.ID]: circuit
        for circuit in components.get(SiennaComponent.TRANSFORMER_CIRCUIT, [])
    }
    return [
        _build_transformer_row(
            transformer,
            circuits.get(transformer[SiennaTwoWindingTransformerCol.CIRCUIT]),
            arc_endpoints,
        )
        for transformer in components.get(SiennaComponent.TWO_WINDING_TRANSFORMER, [])
    ]


def _build_transformer_row(
    transformer: dict[str, Any],
    circuit: dict[str, Any] | None,
    arc_endpoints: dict[int, tuple[int, int]],
) -> dict[str, Any]:
    """Join one transformer to its circuit, and denormalise the Arc to bus0/bus1 ids.

    Every column stands in every row, so a transformer with no circuit states nulls rather
    than making the staged table a different shape. A field the document leaves out also
    stands as a null, which lets the step record the default that SiennaSchemas states.
    """
    stated = circuit or {}
    bus0_id, bus1_id = _find_arc_endpoints(stated, arc_endpoints)
    row: dict[str, Any] = {field: stated.get(field) for field in _TRANSFORMER_CIRCUIT_FIELDS}
    row[SIENNA_ID_COLUMN] = transformer[SiennaTwoWindingTransformerCol.ID]
    row[SIENNA_NAME_COLUMN] = transformer[SiennaTwoWindingTransformerCol.NAME]
    row[SiennaTwoWindingTransformerCol.CIRCUIT] = transformer[
        SiennaTwoWindingTransformerCol.CIRCUIT
    ]
    row[SiennaTwoWindingTransformerCol.MAGNETIZING_SHUNT] = transformer.get(
        SiennaTwoWindingTransformerCol.MAGNETIZING_SHUNT
    )
    row[SiennaTransformerCircuitCol.BUS0] = bus0_id
    row[SiennaTransformerCircuitCol.BUS1] = bus1_id
    return row


def _find_arc_endpoints(
    circuit: dict[str, Any], arc_endpoints: dict[int, tuple[int, int]]
) -> tuple[int | None, int | None]:
    """The two bus ids of the Arc a circuit names, or two nulls where it names none."""
    arc_id = circuit.get(SiennaTransformerCircuitCol.ARC)
    if arc_id is None:
        return None, None
    return arc_endpoints.get(arc_id, (None, None))


def _line_row(
    component: dict[str, Any], sienna_type: str, arc_endpoints: dict[int, tuple[int, int]]
) -> dict[str, Any]:
    """Tag a Line/MonitoredLine with its type and denormalise its Arc to bus0/bus1 ids."""
    row = dict(component)
    row[SiennaLineCol.SIENNA_TYPE] = sienna_type
    bus0_id, bus1_id = arc_endpoints[component[SiennaLineCol.ARC]]
    row[SiennaLineCol.BUS0] = bus0_id
    row[SiennaLineCol.BUS1] = bus1_id
    return row


def _build_name_by_id(components: dict[str, Any], sienna_type: str) -> dict[int, str]:
    return {
        component[SIENNA_ID_COLUMN]: component[SIENNA_NAME_COLUMN]
        for component in components.get(sienna_type, [])
    }


class _BusGroupNames(NamedTuple):
    """The names of the areas and the load zones that a bus refers to by id."""

    area_name_by_id: dict[int, str]
    load_zone_name_by_id: dict[int, str]

    def find_area_name(self, component: dict[str, Any]) -> str | None:
        return _find_name(self.area_name_by_id, component.get(SiennaACBusCol.AREA))

    def find_load_zone_name(self, component: dict[str, Any]) -> str | None:
        return _find_name(self.load_zone_name_by_id, component.get(SiennaACBusCol.LOAD_ZONE))


def _find_name(name_by_id: dict[int, str], component_id: int | None) -> str | None:
    return None if component_id is None else name_by_id.get(component_id)


def _bus_row(component: dict[str, Any], groups: _BusGroupNames) -> dict[str, Any]:
    return {
        SiennaACBusCol.ID: component[SiennaACBusCol.ID],
        SiennaACBusCol.NAME: component[SiennaACBusCol.NAME],
        SiennaACBusCol.NUMBER: component[SiennaACBusCol.NUMBER],
        SiennaACBusCol.AVAILABLE: component[SiennaACBusCol.AVAILABLE],
        SiennaACBusCol.BUSTYPE: component[SiennaACBusCol.BUSTYPE],
        SiennaACBusCol.ANGLE: component.get(SiennaACBusCol.ANGLE),
        SiennaACBusCol.MAGNITUDE: component.get(SiennaACBusCol.MAGNITUDE),
        SiennaACBusCol.VOLTAGE_LIMITS: component.get(SiennaACBusCol.VOLTAGE_LIMITS),
        SiennaACBusCol.BASE_VOLTAGE: float(component[SiennaACBusCol.BASE_VOLTAGE]),
        SiennaACBusCol.AREA: groups.find_area_name(component),
        SiennaACBusCol.LOAD_ZONE: groups.find_load_zone_name(component),
    }


def _component_row(component: dict[str, Any], sienna_type: str) -> dict[str, Any]:
    """Tag one generator/storage object with its type.

    SiennaSchemas objects are already flat with an integer ``bus`` id, so the only thing
    to add is ``sienna_type`` (implied by the container key, not stored on the object), so
    the downstream steps dispatch on type the same way regardless of source serialisation.
    """
    row = dict(component)
    row[SiennaGeneratorCol.SIENNA_TYPE] = sienna_type
    return row


def _stage_table(
    rows: list[dict[str, Any]],
    schema: dict[str, pl.DataType | type[pl.DataType]] | None,
    name: str,
    staging_dir: Path,
    frames: dict[str, pl.LazyFrame],
) -> None:
    if not rows:
        return
    out = staging_dir / "topology" / f"{name}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    # Polars otherwise reads the columns from the first 100 rows and drops a later field.
    pl.DataFrame(rows, schema=schema, infer_schema_length=None).write_parquet(out)
    frames[name] = pl.scan_parquet(out)


def _stage_time_series(
    system: dict[str, Any], h5_file: IO[bytes], staging_dir: Path, h5_name: str
) -> dict[tuple[str, str], pl.LazyFrame]:
    """Read the JSON TimeSeriesAssociation records plus the InfraStore sidecar and stage one
    parquet per (owner type, series name).

    The associations are a sibling list in the system document. The values live in the
    InfraStore file beside it, and each association names its series by ``association_id``.
    Each association's integer ``owner_id`` is resolved back to its component name so
    downstream steps see the same ``(snapshot, component, value)`` contract regardless of
    where the values were stored.
    """
    associations = system.get(SiennaSchemasSystem.TIME_SERIES_ASSOCIATIONS, [])
    if not associations:
        return {}

    name_by_owner = _name_by_owner(system)
    associations = _drop_unnamed_owners(_drop_unconvertible(associations), name_by_owner)
    capacity_by_owner = _capacity_by_owner(system, associations)
    key_dirs: dict[tuple[str, str], Path] = {}
    scratch_path = write_series_scratch(h5_file, staging_dir / InfraStoreSidecar.STAGING_DIRECTORY)
    with read_binary_container(
        lambda: load_series_store(scratch_path, associations),
        h5_name,
        INFRASTORE_COMPANION,
    ) as store:
        for association in associations:
            length = association[TimeSeriesAssociationCol.LENGTH]
            if length == 0:
                continue
            key = (
                association[TimeSeriesAssociationCol.OWNER_TYPE],
                association[TimeSeriesAssociationCol.NAME],
            )
            owner = (
                association[TimeSeriesAssociationCol.OWNER_TYPE],
                association[TimeSeriesAssociationCol.OWNER_ID],
            )
            key_dir = staging_dir / "time_series" / key[0] / key[1]
            key_dir.mkdir(parents=True, exist_ok=True)
            _stream_series_to_parquet(
                store,
                association,
                capacity=capacity_by_owner.get(owner),
                component=name_by_owner[owner],
                key_dir=key_dir,
                h5_name=h5_name,
            )
            key_dirs[key] = key_dir

    return {key: pl.scan_parquet(key_dir / "*.parquet") for key, key_dir in key_dirs.items()}


def _is_natural_units(association: dict[str, Any]) -> bool:
    return association.get(TimeSeriesAssociationCol.UNIT_SYSTEM) == SiennaUnitSystem.NATURAL_UNITS


def _is_per_unit_shape(association: dict[str, Any]) -> bool:
    """Whether a natural-units row stands for a share of its owner's capacity."""
    return _is_natural_units(association) and (
        association[TimeSeriesAssociationCol.OWNER_TYPE] not in _STATED_UNIT_OWNER_TYPES
    )


def _drop_unconvertible(associations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the rows that can be staged, and warn once about the natural-units rows that cannot.

    A natural-units row needs its owner's capacity to reach the per-unit shape. An owner type
    with no capacity rule leaves its series out.
    """
    kept: list[dict[str, Any]] = []
    left_out: list[str] = []
    for association in associations:
        owner_type = association[TimeSeriesAssociationCol.OWNER_TYPE]
        if _is_per_unit_shape(association) and not has_series_capacity(owner_type):
            left_out.append(f"{owner_type} {association[TimeSeriesAssociationCol.NAME]}")
        else:
            kept.append(association)
    if left_out:
        log.warning(
            "%d series in natural units have an owner type with no capacity to convert by, "
            "so each is left out: %s",
            len(left_out),
            name_a_few(left_out),
        )
    return kept


def _drop_unnamed_owners(
    associations: list[dict[str, Any]], name_by_owner: dict[tuple[str, int], str]
) -> list[dict[str, Any]]:
    """Keep the rows whose owner has a name, and warn once about the rows whose owner has none.

    A staged series names its component, so a series on an Arc, which has no name, is left out.
    """
    kept: list[dict[str, Any]] = []
    left_out: list[str] = []
    for association in associations:
        owner = (
            association[TimeSeriesAssociationCol.OWNER_TYPE],
            association[TimeSeriesAssociationCol.OWNER_ID],
        )
        if owner in name_by_owner:
            kept.append(association)
        else:
            left_out.append(f"{owner[0]} {owner[1]} {association[TimeSeriesAssociationCol.NAME]}")
    if left_out:
        log.warning(
            "%d series belong to a component with no name, so each is left out: %s",
            len(left_out),
            name_a_few(left_out),
        )
    return kept


def _convert_to_per_unit(values: NDArray[Any], capacity: float | None) -> NDArray[Any]:
    """A natural-units array divided by its owner's capacity; any other array as stored.

    A zero capacity gives no per-unit shape, so its series reads as zeros.
    """
    if capacity is None:
        return values
    return values / capacity if capacity else np.zeros_like(values)


def _capacity_by_owner(
    system: dict[str, Any], associations: list[dict[str, Any]]
) -> dict[tuple[str, int], float]:
    """The capacity that turns each owner's stored megawatts back into its per-unit shape."""
    owners = {
        (
            association[TimeSeriesAssociationCol.OWNER_TYPE],
            association[TimeSeriesAssociationCol.OWNER_ID],
        )
        for association in associations
        if _is_per_unit_shape(association)
    }
    return build_capacity_by_owner(owners, system.get(SiennaSchemasSystem.COMPONENTS, {}))


def write_series_scratch(h5_file: IO[bytes], store_dir: Path) -> Path:
    """Copy the sidecar stream to a file of ``store_dir``, and give back its path.

    The file arrives as a stream and the store needs a path. The copy stays outside
    ``read_binary_container``, because a disk that is full is no fault of the input.
    """
    store_dir.mkdir(parents=True, exist_ok=True)
    path = store_dir / InfraStoreSidecar.SCRATCH_FILENAME
    with path.open("wb") as scratch:
        shutil.copyfileobj(h5_file, scratch)
    return path


def load_series_store(path: Path, associations: list[dict[str, Any]]) -> Store:
    """Open the file at ``path`` as a store that holds the rows of the document.

    The sidecar holds arrays only, and its catalog is the document's rows.
    """
    store = Store.open_without_catalog(str(path))
    store.import_time_series_associations_openapi(json.dumps(associations))
    return store


def _stream_series_to_parquet(
    store: Store,
    association: dict[str, Any],
    *,
    capacity: float | None,
    component: str,
    key_dir: Path,
    h5_name: str,
) -> None:
    """Write one series to parquet a block at a time, one file per block.

    Only ``_TIME_SERIES_CHUNK_ROWS`` rows are read and converted at once. Each block becomes
    its own parquet file in the per-key directory, which is scanned back as one lazy frame.
    Each read of the companion names it, and each write keeps the fault of the write.
    """
    series_id = association[TimeSeriesAssociationCol.ASSOCIATION_ID]
    length = association[TimeSeriesAssociationCol.LENGTH]
    initial_time = pd.Timestamp(
        association[TimeSeriesAssociationCol.INITIAL_TIMESTAMP]
    ).tz_localize(None)
    step = pd.Timedelta(association[TimeSeriesAssociationCol.RESOLUTION])
    for offset in range(0, length, _TIME_SERIES_CHUNK_ROWS):
        block_start = initial_time + step * offset
        block = _convert_to_per_unit(
            _read_block(
                store,
                series_id=series_id,
                start=block_start.to_pydatetime(),
                count=min(_TIME_SERIES_CHUNK_ROWS, length - offset),
                h5_name=h5_name,
            ),
            capacity,
        )
        snapshots = pd.date_range(start=block_start, periods=len(block), freq=step)
        pl.DataFrame(
            {
                StagedTimeSeriesCol.SNAPSHOT: snapshots.to_numpy(),
                StagedTimeSeriesCol.VALUE: block,
            }
        ).with_columns(pl.lit(component).alias(StagedTimeSeriesCol.COMPONENT)).write_parquet(
            key_dir / f"{series_id}_{offset}.parquet"
        )


def _read_block(store: Store, *, series_id: Any, start: datetime, count: int, h5_name: str) -> Any:
    """One block of one series of the companion, or a fault that names the companion."""
    return read_binary_container(
        lambda: store.read_by_id(series_id, start_time=start, len=count).data,
        h5_name,
        INFRASTORE_COMPANION,
    )


def _name_by_owner(system: dict[str, Any]) -> dict[tuple[str, int], str]:
    """Map each named component's ``(type, id)`` to its name, for resolving association owners.

    A nameless component, such as an Arc, is not indexed.
    """
    return {
        (sienna_type, component[SiennaACBusCol.ID]): component[SiennaACBusCol.NAME]
        for sienna_type, components in system.get(SiennaSchemasSystem.COMPONENTS, {}).items()
        for component in components
        if SiennaACBusCol.NAME in component
    }
