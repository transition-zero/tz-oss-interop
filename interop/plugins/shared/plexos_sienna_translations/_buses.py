"""PLEXOS Node -> Sienna ACBus translation.

Buses map first: every other component names its bus, and the set of buses this writes is
what the later mappings filter against. Every staged Node becomes one ACBus. A Node's
``Voltage`` becomes ``base_voltage``, ``Is Slack Bus`` becomes ``bustype``, the
containing Region name becomes ``area``, and the containing Zone name becomes
``load_zone``. ``sienna_relate_components`` turns those names into the Area and the
LoadZone tables. The Node attributes ``Latitude`` and ``Longitude`` have no ACBus field,
so they travel in the bus record of ``extensions.json``.
"""

from __future__ import annotations

from typing import Any

import polars as pl

from interop.core.extensions import BusExtension
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import UNIT_DEGREES, UNIT_KV, require_extension_attribute
from interop.plugins.shared.plexos_constants import (
    PlexosAttribute,
    PlexosClass,
    PlexosCollection,
    PlexosObjectCol,
    PlexosProperty,
    PlexosResolvedTable,
)
from interop.plugins.shared.plexos_pypsa_translations._shared import (
    collapse_properties_by_object,
    read_attribute_numbers,
    read_unstaged_placeholders,
    relate_child,
)
from interop.plugins.shared.plexos_pypsa_translations.constants import UNSTAGED_PLACEHOLDER_NOTE
from interop.plugins.shared.plexos_pypsa_translations.decisions import (
    report_unstaged_placeholders,
)
from interop.plugins.shared.plexos_sienna_translations._shared import (
    SiennaComponentReporter,
    plexos_field,
)
from interop.plugins.shared.pypsa_constants import PyPSACarrier
from interop.plugins.shared.sienna_constants import (
    BUS_VOLTAGE_LIMIT_MAX,
    BUS_VOLTAGE_LIMIT_MIN,
    BUSTYPE_DTYPE,
    DEFAULT_BUS_ANGLE,
    DEFAULT_BUS_BASE_VOLTAGE,
    DEFAULT_BUS_MAGNITUDE,
    VOLTAGE_LIMIT_DTYPE,
    ACBusType,
    SiennaACBusCol,
    SiennaComponent,
)
from interop.plugins.shared.sienna_events import build_defaulted, build_derived, build_sienna_field
from interop.plugins.shared.translation_runner import Translation
from interop.ports.outbound.reporting import TranslationEvent

# What a Node states in PLEXOS words, one row per Node, before any Sienna column exists.
NODE_NAME = "node_name"
NODE_VOLTAGE = "node_voltage"
NODE_VOLTAGE_IS_UNSTAGED = "node_voltage_is_unstaged"
NODE_IS_SLACK = "node_is_slack"
NODE_REGION = "node_region"
NODE_ZONE = "node_zone"
NODE_LONGITUDE = "node_longitude"
NODE_LATITUDE = "node_latitude"

_ID_NOTE = "assigned by 1-based row position in the ACBus table"
_NUMBER_NOTE = "assigned by 1-based row position in the ACBus table"
_AVAILABLE_NOTE = "PLEXOS states no Node availability; every bus is available"
_BASE_VOLTAGE_NOTE = "PLEXOS carries no nodal voltage, so the Sienna default is used"
_BUSTYPE_DERIVATION = "Is Slack Bus -> REF, else PQ"
_BUSTYPE_NOTE = "Node carries no Is Slack Bus; bustype defaults to PQ"
_ANGLE_NOTE = "PLEXOS states no nodal angle; angle defaults to 0.0"
_MAGNITUDE_NOTE = "PLEXOS states no nodal voltage magnitude; magnitude defaults to 1.0"
_VOLTAGE_LIMITS_NOTE = (
    "PLEXOS states no nodal voltage limits; the Sienna per-unit range 0.9 to 1.1 is used"
)
_AREA_DERIVATION = "containing Region name -> area"
_AREA_NOTE = "Node has no containing Region; area is left empty"
_LOAD_ZONE_DERIVATION = "containing Zone name -> load_zone"
_LOAD_ZONE_NOTE = "Node sits in no Zone; load_zone is left empty"

# PLEXOS marks no Node AC or DC, and every Node the translation reads is electrical.
_CARRIER_NOTE = "PLEXOS does not mark a Node AC or DC; carrier defaults to AC"

_LONGITUDE_FIELD = require_extension_attribute(BusExtension, "longitude")
_LATITUDE_FIELD = require_extension_attribute(BusExtension, "latitude")
_POSITION_NOTE = "the Node states no Latitude and no Longitude, so the bus carries no position"


def build_buses_source_table(state: State) -> pl.DataFrame:
    """One row per staged Node, in PLEXOS words, sorted by name so ids are stable."""
    properties = collapse_properties_by_object(
        state.source_topology[PlexosResolvedTable.PROPERTIES], PlexosClass.NODE
    )
    unstaged = read_unstaged_placeholders(state, PlexosClass.NODE)
    attributes = read_attribute_numbers(state, PlexosClass.NODE)
    memberships = state.source_topology[PlexosResolvedTable.MEMBERSHIPS]
    region_by_node = relate_child(memberships, PlexosClass.NODE, PlexosCollection.REGION)
    zone_by_node = relate_child(memberships, PlexosClass.NODE, PlexosCollection.ZONE)
    names = sorted(
        state.source_topology[PlexosClass.NODE]
        .select(PlexosObjectCol.NAME)
        .collect()[PlexosObjectCol.NAME]
    )
    return pl.DataFrame(
        [
            {
                NODE_NAME: name,
                NODE_VOLTAGE: _find_readable_value(
                    properties, unstaged, name, PlexosProperty.VOLTAGE
                ),
                NODE_VOLTAGE_IS_UNSTAGED: PlexosProperty.VOLTAGE in unstaged.get(name, []),
                NODE_IS_SLACK: _find_readable_value(
                    properties, unstaged, name, PlexosProperty.IS_SLACK_BUS
                ),
                NODE_REGION: region_by_node.get(name),
                NODE_ZONE: zone_by_node.get(name),
                NODE_LONGITUDE: attributes.get(name, {}).get(PlexosAttribute.LONGITUDE),
                NODE_LATITUDE: attributes.get(name, {}).get(PlexosAttribute.LATITUDE),
            }
            for name in names
        ],
        schema={
            NODE_NAME: pl.Utf8,
            NODE_VOLTAGE: pl.Float64,
            NODE_VOLTAGE_IS_UNSTAGED: pl.Boolean,
            NODE_IS_SLACK: pl.Float64,
            NODE_REGION: pl.Utf8,
            NODE_ZONE: pl.Utf8,
            NODE_LONGITUDE: pl.Float64,
            NODE_LATITUDE: pl.Float64,
        },
    )


def _find_readable_value(
    properties: dict[str, dict[str, float]],
    unstaged: dict[str, list[str]],
    name: str,
    plexos_property: str,
) -> float | None:
    """A node's value, or None where it is the placeholder for a data file that did not stage."""
    if plexos_property in unstaged.get(name, []):
        return None
    return properties.get(name, {}).get(plexos_property)


def report_unstaged_node_values(state: State, recorder: ScopedRecorder) -> None:
    """Record and warn about each node value whose data file did not stage."""
    reporter = SiennaComponentReporter(recorder, SiennaComponent.AC_BUS)
    unstaged = read_unstaged_placeholders(state, PlexosClass.NODE)
    report_unstaged_placeholders(reporter, PlexosClass.NODE, unstaged)


def build_bus_extensions(source: pl.DataFrame, buses: pl.DataFrame) -> list[BusExtension]:
    """The carrier and the position of each bus, which Sienna's ACBus has no field for."""
    node_by_name = {row[NODE_NAME]: row for row in source.iter_rows(named=True)}
    return [
        BusExtension(
            name=name,
            carrier=PyPSACarrier.AC,
            longitude=node_by_name[name][NODE_LONGITUDE],
            latitude=node_by_name[name][NODE_LATITUDE],
        )
        for name in buses[SiennaACBusCol.NAME].to_list()
    ]


BUS_ID = Translation(
    exprs=[pl.int_range(1, pl.len() + 1, dtype=pl.Int64).alias(SiennaACBusCol.ID)],
    make_events=lambda old, new: build_defaulted(
        [
            build_sienna_field(
                SiennaComponent.AC_BUS,
                new[NODE_NAME],
                SiennaACBusCol.ID,
                new[SiennaACBusCol.ID],
            )
        ],
        _ID_NOTE,
    ),
)

BUS_NAME = Translation(
    exprs=[pl.col(NODE_NAME).alias(SiennaACBusCol.NAME)],
    make_events=lambda old, new: build_derived(
        [plexos_field(PlexosClass.NODE, old[NODE_NAME], PlexosObjectCol.NAME, old[NODE_NAME])],
        [
            build_sienna_field(
                SiennaComponent.AC_BUS,
                new[SiennaACBusCol.NAME],
                SiennaACBusCol.NAME,
                new[SiennaACBusCol.NAME],
            )
        ],
        "direct",
    ),
)

BUS_NUMBER = Translation(
    exprs=[pl.int_range(1, pl.len() + 1, dtype=pl.Int64).alias(SiennaACBusCol.NUMBER)],
    make_events=lambda old, new: build_defaulted(
        [
            build_sienna_field(
                SiennaComponent.AC_BUS,
                new[NODE_NAME],
                SiennaACBusCol.NUMBER,
                new[SiennaACBusCol.NUMBER],
            )
        ],
        _NUMBER_NOTE,
    ),
)

BUS_AVAILABLE = Translation(
    exprs=[pl.lit(True).alias(SiennaACBusCol.AVAILABLE)],
    make_events=lambda old, new: build_defaulted(
        [
            build_sienna_field(
                SiennaComponent.AC_BUS,
                new[NODE_NAME],
                SiennaACBusCol.AVAILABLE,
                new[SiennaACBusCol.AVAILABLE],
            )
        ],
        _AVAILABLE_NOTE,
    ),
)


def _build_base_voltage_note(is_unstaged: bool) -> str:
    if is_unstaged:
        return UNSTAGED_PLACEHOLDER_NOTE.format(property=PlexosProperty.VOLTAGE)
    return _BASE_VOLTAGE_NOTE


BUS_BASE_VOLTAGE = Translation(
    exprs=[
        pl.col(NODE_VOLTAGE)
        .fill_null(DEFAULT_BUS_BASE_VOLTAGE)
        .cast(pl.Float64)
        .alias(SiennaACBusCol.BASE_VOLTAGE)
    ],
    make_events=lambda old, new: (
        build_defaulted(
            [
                build_sienna_field(
                    SiennaComponent.AC_BUS,
                    new[NODE_NAME],
                    SiennaACBusCol.BASE_VOLTAGE,
                    new[SiennaACBusCol.BASE_VOLTAGE],
                    UNIT_KV,
                )
            ],
            _build_base_voltage_note(old[NODE_VOLTAGE_IS_UNSTAGED]),
        )
        if old[NODE_VOLTAGE] is None
        else build_derived(
            [
                plexos_field(
                    PlexosClass.NODE,
                    old[NODE_NAME],
                    PlexosProperty.VOLTAGE,
                    old[NODE_VOLTAGE],
                    UNIT_KV,
                )
            ],
            [
                build_sienna_field(
                    SiennaComponent.AC_BUS,
                    new[NODE_NAME],
                    SiennaACBusCol.BASE_VOLTAGE,
                    new[SiennaACBusCol.BASE_VOLTAGE],
                    UNIT_KV,
                )
            ],
            "the node Voltage",
        )
    ),
)

BUS_TYPE = Translation(
    exprs=[
        # PLEXOS marks a boolean property with 0 for false and any other value for true,
        # which is what is_plexos_true states for a scalar.
        pl.when(pl.col(NODE_IS_SLACK).fill_null(0.0) != 0.0)
        .then(pl.lit(ACBusType.REF))
        .otherwise(pl.lit(ACBusType.PQ))
        .cast(BUSTYPE_DTYPE)
        .alias(SiennaACBusCol.BUSTYPE)
    ],
    make_events=lambda old, new: (
        build_defaulted(
            [
                build_sienna_field(
                    SiennaComponent.AC_BUS,
                    new[NODE_NAME],
                    SiennaACBusCol.BUSTYPE,
                    new[SiennaACBusCol.BUSTYPE],
                )
            ],
            _BUSTYPE_NOTE,
        )
        if old[NODE_IS_SLACK] is None
        else build_derived(
            [
                plexos_field(
                    PlexosClass.NODE,
                    old[NODE_NAME],
                    PlexosProperty.IS_SLACK_BUS,
                    old[NODE_IS_SLACK],
                )
            ],
            [
                build_sienna_field(
                    SiennaComponent.AC_BUS,
                    new[NODE_NAME],
                    SiennaACBusCol.BUSTYPE,
                    new[SiennaACBusCol.BUSTYPE],
                )
            ],
            _BUSTYPE_DERIVATION,
        )
    ),
)

BUS_ANGLE = Translation(
    exprs=[pl.lit(DEFAULT_BUS_ANGLE).alias(SiennaACBusCol.ANGLE)],
    make_events=lambda old, new: build_defaulted(
        [
            build_sienna_field(
                SiennaComponent.AC_BUS,
                new[NODE_NAME],
                SiennaACBusCol.ANGLE,
                new[SiennaACBusCol.ANGLE],
            )
        ],
        _ANGLE_NOTE,
    ),
)

BUS_MAGNITUDE = Translation(
    exprs=[pl.lit(DEFAULT_BUS_MAGNITUDE).alias(SiennaACBusCol.MAGNITUDE)],
    make_events=lambda old, new: build_defaulted(
        [
            build_sienna_field(
                SiennaComponent.AC_BUS,
                new[NODE_NAME],
                SiennaACBusCol.MAGNITUDE,
                new[SiennaACBusCol.MAGNITUDE],
            )
        ],
        _MAGNITUDE_NOTE,
    ),
)

BUS_VOLTAGE_LIMITS = Translation(
    exprs=[
        pl.struct(
            pl.lit(BUS_VOLTAGE_LIMIT_MIN).alias("min"), pl.lit(BUS_VOLTAGE_LIMIT_MAX).alias("max")
        )
        .cast(VOLTAGE_LIMIT_DTYPE)
        .alias(SiennaACBusCol.VOLTAGE_LIMITS)
    ],
    make_events=lambda old, new: build_defaulted(
        [
            build_sienna_field(
                SiennaComponent.AC_BUS,
                new[NODE_NAME],
                SiennaACBusCol.VOLTAGE_LIMITS,
                new[SiennaACBusCol.VOLTAGE_LIMITS],
            )
        ],
        _VOLTAGE_LIMITS_NOTE,
    ),
)

BUS_AREA = Translation(
    exprs=[pl.col(NODE_REGION).fill_null("").alias(SiennaACBusCol.AREA)],
    make_events=lambda old, new: (
        build_defaulted(
            [
                build_sienna_field(
                    SiennaComponent.AC_BUS,
                    new[NODE_NAME],
                    SiennaACBusCol.AREA,
                    new[SiennaACBusCol.AREA],
                )
            ],
            _AREA_NOTE,
        )
        if old[NODE_REGION] is None
        else build_derived(
            [
                plexos_field(
                    PlexosClass.REGION,
                    old[NODE_REGION],
                    PlexosCollection.REGION,
                    old[NODE_REGION],
                )
            ],
            [
                build_sienna_field(
                    SiennaComponent.AC_BUS,
                    new[NODE_NAME],
                    SiennaACBusCol.AREA,
                    new[SiennaACBusCol.AREA],
                )
            ],
            _AREA_DERIVATION,
        )
    ),
)

BUS_LOAD_ZONE = Translation(
    exprs=[pl.col(NODE_ZONE).alias(SiennaACBusCol.LOAD_ZONE)],
    make_events=lambda old, new: (
        build_defaulted(
            [
                build_sienna_field(
                    SiennaComponent.AC_BUS,
                    new[NODE_NAME],
                    SiennaACBusCol.LOAD_ZONE,
                    new[SiennaACBusCol.LOAD_ZONE],
                )
            ],
            _LOAD_ZONE_NOTE,
        )
        if old[NODE_ZONE] is None
        else build_derived(
            [plexos_field(PlexosClass.ZONE, old[NODE_ZONE], PlexosCollection.ZONE, old[NODE_ZONE])],
            [
                build_sienna_field(
                    SiennaComponent.AC_BUS,
                    new[NODE_NAME],
                    SiennaACBusCol.LOAD_ZONE,
                    new[SiennaACBusCol.LOAD_ZONE],
                )
            ],
            _LOAD_ZONE_DERIVATION,
        )
    ),
)

BUS_CARRIER = Translation(
    exprs=[],
    make_events=lambda old, new: build_defaulted(
        [
            build_sienna_field(
                SiennaComponent.AC_BUS,
                new[NODE_NAME],
                "extensions.carrier",
                PyPSACarrier.AC,
            )
        ],
        _CARRIER_NOTE,
    ),
)


def _build_position_events(row: dict[str, Any]) -> list[TranslationEvent]:
    """One event for each coordinate the Node states, or one for the pair it states not."""
    stated = [
        (PlexosAttribute.LONGITUDE, _LONGITUDE_FIELD, row[NODE_LONGITUDE]),
        (PlexosAttribute.LATITUDE, _LATITUDE_FIELD, row[NODE_LATITUDE]),
    ]
    name = row[NODE_NAME]
    if all(value is None for _, _, value in stated):
        fields = [build_sienna_field(SiennaComponent.AC_BUS, name, field) for _, field, _ in stated]
        return build_defaulted(fields, _POSITION_NOTE)
    return [
        event
        for attribute, field, value in stated
        if value is not None
        for event in _build_coordinate_events(name, attribute, field, value)
    ]


def _build_coordinate_events(
    name: str, attribute: PlexosAttribute, field: str, value: float
) -> list[TranslationEvent]:
    """One half of a node position, on its way to the sidecar."""
    return build_derived(
        [plexos_field(PlexosClass.NODE, name, attribute, value, UNIT_DEGREES)],
        [build_sienna_field(SiennaComponent.AC_BUS, name, field, value, UNIT_DEGREES)],
        "direct",
    )


BUS_POSITION = Translation(
    exprs=[],
    make_events=lambda old, new: _build_position_events(old),
)

BUS_TRANSLATIONS: list[Translation] = [
    BUS_ID,
    BUS_NAME,
    BUS_NUMBER,
    BUS_AVAILABLE,
    BUS_TYPE,
    BUS_ANGLE,
    BUS_MAGNITUDE,
    BUS_VOLTAGE_LIMITS,
    BUS_BASE_VOLTAGE,
    BUS_AREA,
    BUS_LOAD_ZONE,
    BUS_CARRIER,
    BUS_POSITION,
]
