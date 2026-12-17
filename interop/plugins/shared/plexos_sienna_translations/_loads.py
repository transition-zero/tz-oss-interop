"""PLEXOS Load -> Sienna PowerLoad translation.

PLEXOS states demand in three places. A Region states a ``Load``, which becomes one load on
each Node that Region holds; a Node states its own ``Load``, which becomes a load of the
Node's name; an object of the Load class states a ``Load`` and joins one Node, and becomes
a load of its own name on that Node. Each may state a number or name a data file, and a
file-backed Load becomes a time series the sink streams from the PLEXOS frame.

A Region of several Nodes gives one load for each, named ``<Region>_load_<Node>``, and
each carries an equal share of the Region's demand and of its profile. PLEXOS states no
share for each Node, so the equal division is the translator's choice and each such load
carries an event that says so.

One reading still leaves a Region's demand out. Region Loads that are each in (0, 1] and
sum to one across the model are participation shares of a system-wide profile rather than
megawatts, and writing them as megawatts would give a network with one megawatt of demand.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, NamedTuple

import polars as pl

from interop.core.extensions import LoadExtension
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import UNIT_DOLLARS_PER_MWH, UNIT_MW, Framework
from interop.plugins.shared.plexos_constants import (
    PlexosClass,
    PlexosCollection,
    PlexosProperty,
    PlexosResolvedTable,
)
from interop.plugins.shared.plexos_pypsa_translations._shared import (
    collapse_properties_by_object,
    read_file_backed_properties,
    read_property_data_files,
    relate_child,
)
from interop.plugins.shared.plexos_sienna_translations._shared import (
    ID_NOTE,
    dropped,
    plexos_field,
    record,
    skipped,
)
from interop.plugins.shared.pypsa_constants import PYPSA_LOAD_SIGN
from interop.plugins.shared.series_earliest import build_earliest_values
from interop.plugins.shared.sienna_constants import (
    LOAD_CONFORMITY_DTYPE,
    LOAD_UNITS_NOTE,
    TIME_SERIES_ASSOCIATION_SCHEMA,
    UNIT_SYSTEM_DTYPE,
    LoadConformity,
    SiennaComponent,
    SiennaLoadCol,
    SiennaTimeSeriesAssociationCol,
    SiennaUnitSystem,
)
from interop.plugins.shared.sienna_events import (
    build_defaulted,
    build_derived,
    build_sienna_field,
    build_sienna_source,
)
from interop.plugins.shared.sienna_time_series import (
    UNSCALABLE_LOAD_SERIES_NOTE,
    TimeSeriesInfo,
    build_ts_info,
    is_unscalable_load_series,
    warn_unscalable_load_series,
)
from interop.plugins.shared.staged_samples import choose_reference_sample, filter_to_sample
from interop.plugins.shared.translation_runner import (
    SkipReport,
    SkipRule,
    Translation,
    drop_skipped,
    express_document_id,
)
from interop.ports.warning_text import name_a_few

log = logging.getLogger(__name__)

# One row per load, in PLEXOS words, before any Sienna column exists.
LOAD_NAME = "load_name"
LOAD_OWNER = "load_owner"
LOAD_OWNER_CLASS = "load_owner_class"
LOAD_BUS = "load_bus"
LOAD_DEMAND = "load_demand"
LOAD_PEAK = "load_peak"
LOAD_LOWEST = "load_lowest"
LOAD_FIRST = "load_first"
LOAD_NODE_COUNT = "load_node_count"

_SOURCE_SCHEMA: dict[str, Any] = {
    LOAD_NAME: pl.Utf8,
    LOAD_OWNER: pl.Utf8,
    LOAD_OWNER_CLASS: pl.Utf8,
    LOAD_BUS: pl.Utf8,
    LOAD_DEMAND: pl.Float64,
    LOAD_PEAK: pl.Float64,
    LOAD_LOWEST: pl.Float64,
    LOAD_FIRST: pl.Float64,
    LOAD_NODE_COUNT: pl.Int64,
}

# The frames stage_plexos_xml keys a file-backed Load by, one per owning class.
REGION_LOAD_SERIES_KEY = (PlexosClass.REGION, PlexosProperty.LOAD)
NODE_LOAD_SERIES_KEY = (PlexosClass.NODE, PlexosProperty.LOAD)
LOAD_OBJECT_SERIES_KEY = (PlexosClass.LOAD, PlexosProperty.LOAD)
LOAD_SERIES_KEYS = (REGION_LOAD_SERIES_KEY, NODE_LOAD_SERIES_KEY, LOAD_OBJECT_SERIES_KEY)

# A Sienna load states its rating in MVA, and a zero rating divides nothing, so a load with
# no demand still takes a floor.
MIN_BASE_POWER_MVA: float = 0.1

_NO_DEMAND = 0.0
_NO_REACTIVE_POWER = 0.0

# Several Region Loads each in (0, 1] and summing to one are shares, not megawatts.
_PARTICIPATION_FRACTION_SUM = 1.0
_PARTICIPATION_FRACTION_TOLERANCE = 1e-6
_PARTICIPATION_REGIONS_MINIMUM = 2

# A Region of one Node needs no share, so the whole demand reaches its one load.
_WHOLE_DEMAND_SHARE = 1.0
_ONE_NODE = 1

_AVAILABLE_NOTE = "PLEXOS states no Load availability; every load is available"
_BUS_NAME_NOTE = "bus string name; the sink resolves it to an ACBus id"
_REACTIVE_POWER_NOTE = "PLEXOS states no reactive demand; reactive_power defaults to 0.0"
_MAX_REACTIVE_POWER_NOTE = "PLEXOS states no reactive demand; max_reactive_power defaults to 0.0"
_CONFORMITY_NOTE = "PLEXOS has no load conformity concept"
_BASE_POWER_DERIVATION = f"max(max_active_power, {MIN_BASE_POWER_MVA}) MVA"
_NAME_DERIVATION = "<Region>_load"
_SPLIT_NAME_DERIVATION = "<Region>_load_<Node>"
_NODE_NAME_DERIVATION = "the Node's own name"
_LOAD_OBJECT_NAME_DERIVATION = "the Load object's own name"
_BUS_DERIVATION = "the Node the Region contains -> bus"
_NODE_BUS_DERIVATION = "the Node stating the Load -> bus"
_LOAD_OBJECT_BUS_DERIVATION = "the Node the Load object joins -> bus"
_ACTIVE_POWER_DERIVATION = "the Load"
_SPLIT_SUFFIX = ", divided equally over the Nodes the Region holds"
_ACTIVE_POWER_PROFILE_DERIVATION = "the Load profile at its first snapshot"
_ACTIVE_POWER_NOTE = "the object carries no scalar Load; active_power defaults to 0.0"
_MAX_ACTIVE_POWER_DERIVATION = "the Load"
_SPLIT_SUFFIX = ", divided equally over the Nodes the Region holds"
_MAX_ACTIVE_POWER_PROFILE_DERIVATION = "the peak of the Load profile"
_MAX_ACTIVE_POWER_NOTE = "the object carries no scalar Load; max_active_power defaults to 0.0"
_PROFILE_DERIVATION = "file-backed Load profile -> a max_active_power time series"
_UNREAD_PROFILE_NOTE = (
    "names the Data File {file} for its Load, which staged no series for it. The number the "
    "XML states beside that reference is a placeholder, so the demand is left out"
)
_UNNAMED_FILE = "that the model does not name"
_BUSLESS_NOTE = "Region contains no Node, so its demand has no bus"
_SHARE_NOTE = (
    "the Region {region} holds {count} Nodes and PLEXOS states no share of the Region's "
    "demand for each one, so tz-oss-interop divides the demand equally and places 1/{count} "
    "of it on this load"
)
_NODE_BUSLESS_NOTE = "the Node was not translated to a bus, so its demand has no home"
_LOAD_OBJECT_SCHEMA: dict[str, Any] = {
    LOAD_NAME: pl.Utf8,
    LOAD_BUS: pl.Utf8,
    LOAD_DEMAND: pl.Float64,
}
_LOAD_OBJECT_BUSLESS_REPORT = SkipReport(
    pipeline=Framework.PLEXOS,
    framework=Framework.PLEXOS,
    component=PlexosClass.LOAD,
    name_col=LOAD_NAME,
    reason="join no Node that became a bus",
    counted_noun="Load object(s)",
    note="the Load object joins no Node that became a bus, so its demand has no home",
    attribute_col=LOAD_DEMAND,
    attribute_name=PlexosProperty.LOAD,
)
_LOAD_OBJECT_DUPLICATE_REPORT = SkipReport(
    pipeline=Framework.PLEXOS,
    framework=Framework.PLEXOS,
    component=PlexosClass.LOAD,
    name_col=LOAD_NAME,
    reason="share a name with another load",
    counted_noun="Load object(s)",
    note=(
        "another load already takes the name of this Load object, and Sienna names each "
        "PowerLoad once"
    ),
    attribute_col=LOAD_DEMAND,
    attribute_name=PlexosProperty.LOAD,
)

# What each owner class names a load after, and the membership that gives it its bus.
_NAME_DERIVATIONS = {
    PlexosClass.REGION: _NAME_DERIVATION,
    PlexosClass.NODE: _NODE_NAME_DERIVATION,
    PlexosClass.LOAD: _LOAD_OBJECT_NAME_DERIVATION,
}
_BUS_DERIVATIONS = {
    PlexosClass.REGION: _BUS_DERIVATION,
    PlexosClass.NODE: _NODE_BUS_DERIVATION,
    PlexosClass.LOAD: _LOAD_OBJECT_BUS_DERIVATION,
}
_BUS_COLLECTIONS = {
    PlexosClass.REGION: PlexosCollection.NODES,
    PlexosClass.NODE: PlexosCollection.NODES,
    PlexosClass.LOAD: PlexosCollection.NODE,
}
_PARTICIPATION_SHARE_NOTE = (
    "the Region Loads are participation shares of a system-wide profile, not MW, and "
    "translating shares is not supported"
)

# Sienna prices a shortfall on the load rather than the bus, and nothing in this hop states
# which loads a solve may cut, so a Region price reaches no Sienna field.
DROPPED_REGION_PROPERTIES: tuple[str, ...] = (
    PlexosProperty.VOLL,
    PlexosProperty.PRICE_OF_DUMP_ENERGY,
)


def load_name_for(region: str) -> str:
    """The Sienna load a Region's demand becomes."""
    return f"{region}_load"


def split_load_name_for(region: str, node: str) -> str:
    """The Sienna load one Node's share of a Region's demand becomes."""
    return f"{load_name_for(region)}_{node}"


def build_loads_source_table(state: State, recorder: ScopedRecorder) -> pl.DataFrame:
    """One row per load the model states, in PLEXOS words, sorted so ids are stable."""
    _record_dropped_region_prices(state, recorder)
    rows = _build_region_load_rows(state, recorder) + _build_node_load_rows(state, recorder)
    rows += _build_load_object_rows(state, recorder, {row[LOAD_NAME] for row in rows})
    _report_unscalable_profiles(rows, recorder)
    return pl.DataFrame(rows, schema=_SOURCE_SCHEMA)


def build_load_extensions(loads: pl.DataFrame) -> list[LoadExtension]:
    """What a PyPSA Load states and Sienna's PowerLoad has no field for."""
    return [
        LoadExtension(name=name, carrier="", type="", sign=PYPSA_LOAD_SIGN)
        for name in loads[SiennaLoadCol.NAME].to_list()
    ]


# --- reading the staged PLEXOS tables ---------------------------------------


class _ProfileStats(NamedTuple):
    peak: float
    lowest: float
    first: float


def _report_unscalable_profiles(rows: list[dict[str, Any]], recorder: ScopedRecorder) -> None:
    """Record and warn about each load whose profile no association row carries."""
    unscalable = [row for row in rows if _is_unscalable(row)]
    for row in unscalable:
        record(
            recorder,
            dropped(
                [plexos_field(row[LOAD_OWNER_CLASS], row[LOAD_OWNER], PlexosProperty.LOAD)],
                UNSCALABLE_LOAD_SERIES_NOTE,
            ),
        )
    warn_unscalable_load_series([row[LOAD_NAME] for row in unscalable])


def _is_unscalable(row: dict[str, Any]) -> bool:
    return row[LOAD_PEAK] is not None and is_unscalable_load_series(
        row[LOAD_PEAK], row[LOAD_LOWEST]
    )


def _record_dropped_region_prices(state: State, recorder: ScopedRecorder) -> None:
    """Report each price a Region carries that this hop has nowhere to put."""
    region_properties = collapse_properties_by_object(
        state.source_topology[PlexosResolvedTable.PROPERTIES], PlexosClass.REGION
    )
    for region, properties in sorted(region_properties.items()):
        for plexos_property in DROPPED_REGION_PROPERTIES:
            value = properties.get(plexos_property)
            if value is None:
                continue
            record(
                recorder,
                dropped(
                    [
                        plexos_field(
                            PlexosClass.REGION,
                            region,
                            plexos_property,
                            value,
                            UNIT_DOLLARS_PER_MWH,
                        )
                    ],
                    f"Sienna has no home for a region {plexos_property}, so it is dropped",
                ),
            )


def _build_region_load_rows(state: State, recorder: ScopedRecorder) -> list[dict[str, Any]]:
    properties = state.source_topology[PlexosResolvedTable.PROPERTIES]
    demand_by_region = _drop_participation_shares(
        _demand_by_object(properties, PlexosClass.REGION), recorder
    )
    profiles = _read_load_profiles(
        state, properties, recorder, PlexosClass.REGION, REGION_LOAD_SERIES_KEY
    )
    profile_regions = profiles.staged
    regions = sorted((set(demand_by_region) | profile_regions) - profiles.unread)
    nodes_by_region = _nodes_by_region(state)
    buses = _bus_names(state)
    rows = []
    for region in regions:
        nodes = nodes_by_region.get(region, [])
        bussed = [node for node in nodes if node in buses]
        if not bussed:
            _record_busless_region(recorder, region, nodes[0] if nodes else None)
            continue
        rows += _build_region_rows_on(region, bussed, demand_by_region, profiles)
    return rows


def _build_region_rows_on(
    region: str,
    nodes: list[str],
    demand_by_region: dict[str, float],
    profiles: _LoadProfiles,
) -> list[dict[str, Any]]:
    """One row for each Node the Region holds, each naming how many ways the demand divides."""
    stats = profiles.stats.get(region) if region in profiles.staged else None
    return [
        _load_row(
            name=_region_load_name(region, node, len(nodes)),
            owner=region,
            owner_class=PlexosClass.REGION,
            bus=node,
            demand=demand_by_region.get(region),
            stats=stats,
            node_count=len(nodes),
        )
        for node in nodes
    ]


def _region_load_name(region: str, node: str, node_count: int) -> str:
    """The load's name, which states the Node only where the Region's demand divides."""
    if node_count > _ONE_NODE:
        return split_load_name_for(region, node)
    return load_name_for(region)


def _build_node_load_rows(state: State, recorder: ScopedRecorder) -> list[dict[str, Any]]:
    properties = state.source_topology[PlexosResolvedTable.PROPERTIES]
    demand_by_node = _demand_by_object(properties, PlexosClass.NODE)
    profiles = _read_load_profiles(
        state, properties, recorder, PlexosClass.NODE, NODE_LOAD_SERIES_KEY
    )
    profile_nodes = profiles.staged
    buses = _bus_names(state)
    stats = profiles.stats
    rows = []
    for node in sorted((set(demand_by_node) | profile_nodes) - profiles.unread):
        if node not in buses:
            _record_busless_node(recorder, node, demand_by_node.get(node))
            continue
        rows.append(
            _load_row(
                name=node,
                owner=node,
                owner_class=PlexosClass.NODE,
                bus=node,
                demand=demand_by_node.get(node),
                stats=stats.get(node) if node in profile_nodes else None,
            )
        )
    return rows


def _build_load_object_rows(
    state: State, recorder: ScopedRecorder, taken_names: set[str]
) -> list[dict[str, Any]]:
    """One row per Load object that joins a bus and whose name no other load takes."""
    properties = state.source_topology[PlexosResolvedTable.PROPERTIES]
    demand_by_load = _demand_by_object(properties, PlexosClass.LOAD)
    profiles = _read_load_profiles(
        state, properties, recorder, PlexosClass.LOAD, LOAD_OBJECT_SERIES_KEY
    )
    profile_loads = profiles.staged
    candidates = _build_load_object_table(
        state, _drop_unread(demand_by_load, profiles.unread), profile_loads
    )
    rules = (
        SkipRule(pl.col(LOAD_BUS).is_in(sorted(_bus_names(state))), _LOAD_OBJECT_BUSLESS_REPORT),
        SkipRule(~pl.col(LOAD_NAME).is_in(sorted(taken_names)), _LOAD_OBJECT_DUPLICATE_REPORT),
    )
    kept = drop_skipped(candidates, rules, recorder)
    stats = profiles.stats
    return [
        _load_row(
            name=row[LOAD_NAME],
            owner=row[LOAD_NAME],
            owner_class=PlexosClass.LOAD,
            bus=row[LOAD_BUS],
            demand=row[LOAD_DEMAND],
            stats=stats.get(row[LOAD_NAME]) if row[LOAD_NAME] in profile_loads else None,
        )
        for row in kept.iter_rows(named=True)
    ]


def _drop_unread(demand_by_load: dict[str, float], unread: set[str]) -> dict[str, float]:
    """The demand of each Load object whose own data file the source read."""
    return {name: demand for name, demand in demand_by_load.items() if name not in unread}


def _build_load_object_table(
    state: State, demand_by_load: dict[str, float], profile_loads: set[str]
) -> pl.DataFrame:
    """Every Load object that states a demand, with the Node it joins, sorted by name."""
    node_by_load = relate_child(
        state.source_topology[PlexosResolvedTable.MEMBERSHIPS],
        PlexosClass.LOAD,
        PlexosCollection.NODE,
    )
    rows = [
        {LOAD_NAME: name, LOAD_BUS: node_by_load.get(name), LOAD_DEMAND: demand_by_load.get(name)}
        for name in sorted(set(demand_by_load) | profile_loads)
    ]
    return pl.DataFrame(rows, schema=_LOAD_OBJECT_SCHEMA)


def _load_row(
    name: str,
    owner: str,
    owner_class: str,
    bus: str,
    demand: float | None,
    stats: _ProfileStats | None,
    node_count: int = _ONE_NODE,
) -> dict[str, Any]:
    return {
        LOAD_NODE_COUNT: node_count,
        LOAD_NAME: name,
        LOAD_OWNER: owner,
        LOAD_OWNER_CLASS: owner_class,
        LOAD_BUS: bus,
        LOAD_DEMAND: demand,
        LOAD_PEAK: None if stats is None else stats.peak,
        LOAD_LOWEST: None if stats is None else stats.lowest,
        LOAD_FIRST: None if stats is None else stats.first,
    }


def _demand_by_object(properties: pl.LazyFrame, plexos_class: PlexosClass) -> dict[str, float]:
    return {
        name: values[PlexosProperty.LOAD]
        for name, values in collapse_properties_by_object(properties, plexos_class).items()
        if PlexosProperty.LOAD in values
    }


def _bus_names(state: State) -> set[str]:
    table = state.destination_tables.get(SiennaComponent.AC_BUS)
    return set() if table is None else set(table[SiennaLoadCol.NAME].to_list())


def _series_stats(state: State, key: tuple[str, str]) -> dict[str, _ProfileStats]:
    """Each owner's profile peak, its lowest value and its value at the earliest snapshot.

    Each is one number per component, so the aggregation is safe to collect however many
    rows the staged frame holds.
    """
    frame = state.source_time_series.get(key)
    if frame is None:
        return {}
    extremes = (
        frame.group_by("component")
        .agg(pl.col("value").max().alias("peak"), pl.col("value").min().alias("lowest"))
        .collect(engine="streaming")
    )
    firsts = build_earliest_values(
        filter_to_sample(frame, choose_reference_sample(frame)),
        component="component",
        snapshot="snapshot",
        value="value",
    )
    first_by_name = dict(zip(firsts["component"], firsts["value"], strict=True))
    return {
        row["component"]: _ProfileStats(
            float(row["peak"]), float(row["lowest"]), float(first_by_name[row["component"]])
        )
        for row in extremes.iter_rows(named=True)
        if row["component"] in first_by_name and _has_numbers(row, first_by_name)
    }


def _has_numbers(row: dict[str, Any], first_by_name: dict[str, Any]) -> bool:
    """Whether the peak, the lowest value and the first value of one component are numbers.

    A profile of nulls alone states no demand, so the owner counts as one that staged no
    series and its demand is left out rather than read as 0 MW.
    """
    return all(
        value is not None for value in (row["peak"], row["lowest"], first_by_name[row["component"]])
    )


class _LoadProfiles(NamedTuple):
    """Which owners of a file-backed Load staged a series, and which named an unread file."""

    staged: set[str]
    unread: set[str]
    stats: dict[str, _ProfileStats]


def _read_load_profiles(
    state: State,
    properties: pl.LazyFrame,
    recorder: ScopedRecorder,
    owner_class: PlexosClass,
    series_key: tuple[str, str],
) -> _LoadProfiles:
    """Which objects of a class carry a Load profile that reached ``source_time_series``."""
    declared = {
        owner
        for owner, file_backed in read_file_backed_properties(properties, owner_class).items()
        if PlexosProperty.LOAD in file_backed
    }
    stats = _series_stats(state, series_key)
    staged = declared & set(stats)
    unread = declared - staged
    _report_unread_load_files(properties, recorder, owner_class, unread)
    return _LoadProfiles(staged=staged, unread=unread, stats=stats)


def _report_unread_load_files(
    properties: pl.LazyFrame,
    recorder: ScopedRecorder,
    owner_class: PlexosClass,
    unread: set[str],
) -> None:
    """Leave out each demand whose data file staged no series for it, and warn once.

    A demand of 0 MW that the model never stated solves as no demand at all, so a named gap
    is the safer answer. The file is absent, or it states no row, or its layout names no
    column for this owner, and the source reports which of the three it read.
    """
    if not unread:
        return
    files = read_property_data_files(properties, owner_class, PlexosProperty.LOAD)
    for owner in sorted(unread):
        record(
            recorder,
            skipped(
                [plexos_field(owner_class, owner, PlexosProperty.LOAD, files.get(owner))],
                _UNREAD_PROFILE_NOTE.format(file=files.get(owner, _UNNAMED_FILE)),
            ),
        )
    log.warning(
        "plexos: %d %s(s) name a Data File for their Load that staged no series, so "
        "each demand is left out: %s",
        len(unread),
        owner_class,
        name_a_few(sorted(unread)),
    )


def _drop_participation_shares(
    demand_by_region: dict[str, float], recorder: ScopedRecorder
) -> dict[str, float]:
    """The demands in MW, leaving out Region Loads that are participation shares instead."""
    if not _has_participation_shares(demand_by_region):
        return demand_by_region
    log.warning(
        "plexos: Region Loads %s sum to 1.0 with every value in (0, 1], so they are "
        "participation shares of a system-wide demand profile, not MW; translating "
        "participation shares is not supported, so these regions carry no demand",
        demand_by_region,
    )
    for region, share in demand_by_region.items():
        record(
            recorder,
            dropped(
                [plexos_field(PlexosClass.REGION, region, PlexosProperty.LOAD, share)],
                _PARTICIPATION_SHARE_NOTE,
            ),
        )
    return {}


def _has_participation_shares(demand_by_region: dict[str, float]) -> bool:
    demands = list(demand_by_region.values())
    if len(demands) < _PARTICIPATION_REGIONS_MINIMUM:
        return False
    if not all(0.0 < demand <= 1.0 for demand in demands):
        return False
    return abs(sum(demands) - _PARTICIPATION_FRACTION_SUM) <= _PARTICIPATION_FRACTION_TOLERANCE


def _nodes_by_region(state: State) -> dict[str, list[str]]:
    """Every Node each Region holds, sorted, so a split places its shares in a stable order."""
    region_by_node = relate_child(
        state.source_topology[PlexosResolvedTable.MEMBERSHIPS],
        PlexosClass.NODE,
        PlexosCollection.REGION,
    )
    nodes_by_region: dict[str, list[str]] = {}
    for node, region in sorted(region_by_node.items()):
        nodes_by_region.setdefault(region, []).append(node)
    return nodes_by_region


def _record_busless_region(recorder: ScopedRecorder, region: str, node: str | None) -> None:
    note = (
        _BUSLESS_NOTE if node is None else f"the Region's Node {node!r} was not translated to a bus"
    )
    record(
        recorder,
        skipped(
            [plexos_field(PlexosClass.REGION, region, PlexosProperty.LOAD, None, UNIT_MW)], note
        ),
    )


def _record_busless_node(recorder: ScopedRecorder, node: str, demand: float | None) -> None:
    record(
        recorder,
        skipped(
            [plexos_field(PlexosClass.NODE, node, PlexosProperty.LOAD, demand, UNIT_MW)],
            _NODE_BUSLESS_NOTE,
        ),
    )


# --- the time series a file-backed Load becomes ------------------------------


def build_load_ts_associations(
    source: pl.DataFrame, destination: pl.DataFrame, ts_info_by_owner: Mapping[str, TimeSeriesInfo]
) -> pl.DataFrame:
    """One association row per load whose Load is file-backed.

    The sink streams straight from the PLEXOS frame, so the row names the PLEXOS owner
    class and the PLEXOS property rather than anything Sienna states. The absolute MW
    profile is stored as a per-unit shape: ``scaling_factor`` carries the peak the sink
    divides by, and ``get_max_active_power`` reverses it on read. Each row takes the start,
    step and length of its own owner's series, since two data files can start on different days.
    """
    with_series = [
        row
        for row in source.iter_rows(named=True)
        if row[LOAD_PEAK] is not None and not _is_unscalable(row)
    ]
    if not with_series:
        return pl.DataFrame(schema=TIME_SERIES_ASSOCIATION_SCHEMA)
    id_by_name = dict(
        zip(
            destination[SiennaLoadCol.NAME].to_list(),
            destination[SiennaLoadCol.ID].to_list(),
            strict=True,
        )
    )
    no_series = build_ts_info(0, None, None)
    rows = [
        _build_load_association(
            row, id_by_name[row[LOAD_NAME]], ts_info_by_owner.get(row[LOAD_OWNER], no_series)
        )
        for row in with_series
    ]
    return pl.DataFrame(rows, schema=TIME_SERIES_ASSOCIATION_SCHEMA)


def _build_load_association(
    row: dict[str, Any], owner_id: int, ts_info: TimeSeriesInfo
) -> dict[str, Any]:
    col = SiennaTimeSeriesAssociationCol
    return {
        col.INITIAL_TIMESTAMP: (
            ts_info.initial_timestamp.isoformat() if ts_info.initial_timestamp is not None else None
        ),
        col.RESOLUTION: ts_info.resolution,
        col.LENGTH: ts_info.length,
        col.NAME: SiennaLoadCol.MAX_ACTIVE_POWER,
        col.OWNER_ID: owner_id,
        col.OWNER_TYPE: SiennaComponent.POWER_LOAD,
        col.COMPONENT_NAME: row[LOAD_OWNER],
        col.SOURCE_TABLE: row[LOAD_OWNER_CLASS],
        col.SOURCE_ATTRIBUTE: PlexosProperty.LOAD,
        # An all-zero profile has peak 0.0; divide by 1.0 to keep the stored zeros.
        col.SCALING_FACTOR: row[LOAD_PEAK] or 1.0,
    }


# --- Translation constants ---


def _load_dest(name: str, attribute: str, value: Any = None, unit: str | None = None) -> Any:
    return build_sienna_field(SiennaComponent.POWER_LOAD, name, attribute, value, unit)


def _is_split(row: dict[str, Any]) -> bool:
    """Whether this load carries one Node's share of a Region's demand."""
    return bool(row[LOAD_NODE_COUNT] > _ONE_NODE)


def _with_split(derivation: str, row: dict[str, Any]) -> str:
    """The derivation, stating the division where the Region's demand divides."""
    return f"{derivation}{_SPLIT_SUFFIX}" if _is_split(row) else derivation


def _express_share(column: str) -> pl.Expr:
    """The column divided by the count of Nodes the Region holds, which is 1 elsewhere."""
    return pl.col(column) / pl.col(LOAD_NODE_COUNT)


LOAD_ID = Translation(
    exprs=[express_document_id().alias(SiennaLoadCol.ID)],
    make_events=lambda old, new: build_defaulted(
        [_load_dest(new[LOAD_NAME], SiennaLoadCol.ID, new[SiennaLoadCol.ID])], ID_NOTE
    ),
)

LOAD_NAME_TRANSLATION = Translation(
    exprs=[pl.col(LOAD_NAME).alias(SiennaLoadCol.NAME)],
    make_events=lambda old, new: build_derived(
        [
            plexos_field(
                old[LOAD_OWNER_CLASS],
                old[LOAD_OWNER],
                (
                    PlexosCollection.REGIONS
                    if old[LOAD_OWNER_CLASS] == PlexosClass.REGION
                    else PlexosProperty.LOAD
                ),
                old[LOAD_OWNER],
            )
        ],
        [_load_dest(new[SiennaLoadCol.NAME], SiennaLoadCol.NAME, new[SiennaLoadCol.NAME])],
        (_SPLIT_NAME_DERIVATION if _is_split(old) else _NAME_DERIVATIONS[old[LOAD_OWNER_CLASS]]),
    ),
)

LOAD_AVAILABLE = Translation(
    exprs=[pl.lit(True).alias(SiennaLoadCol.AVAILABLE)],
    make_events=lambda old, new: build_defaulted(
        [_load_dest(new[LOAD_NAME], SiennaLoadCol.AVAILABLE, new[SiennaLoadCol.AVAILABLE])],
        _AVAILABLE_NOTE,
    ),
)

LOAD_BUS_NAME = Translation(
    exprs=[pl.col(LOAD_BUS).alias(SiennaLoadCol.BUS_NAME)],
    make_events=lambda old, new: build_derived(
        [
            plexos_field(
                old[LOAD_OWNER_CLASS],
                old[LOAD_OWNER],
                _BUS_COLLECTIONS[old[LOAD_OWNER_CLASS]],
                old[LOAD_BUS],
            )
        ],
        [_load_dest(new[LOAD_NAME], SiennaLoadCol.BUS_NAME, new[SiennaLoadCol.BUS_NAME])],
        _BUS_DERIVATIONS[old[LOAD_OWNER_CLASS]],
    ),
)

LOAD_ACTIVE_POWER = Translation(
    exprs=[
        pl.when(pl.col(LOAD_FIRST).is_not_null())
        .then(_express_share(LOAD_FIRST))
        .otherwise(_express_share(LOAD_DEMAND).fill_null(_NO_DEMAND))
        .alias(SiennaLoadCol.ACTIVE_POWER)
    ],
    make_events=lambda old, new: (
        build_defaulted(
            [
                _load_dest(
                    new[LOAD_NAME],
                    SiennaLoadCol.ACTIVE_POWER,
                    new[SiennaLoadCol.ACTIVE_POWER],
                    UNIT_MW,
                )
            ],
            _ACTIVE_POWER_NOTE,
        )
        if old[LOAD_FIRST] is None and old[LOAD_DEMAND] is None
        else build_derived(
            [
                plexos_field(
                    old[LOAD_OWNER_CLASS],
                    old[LOAD_OWNER],
                    PlexosProperty.LOAD,
                    old[LOAD_DEMAND] if old[LOAD_FIRST] is None else None,
                    UNIT_MW if old[LOAD_FIRST] is None else None,
                )
            ],
            [
                _load_dest(
                    new[LOAD_NAME],
                    SiennaLoadCol.ACTIVE_POWER,
                    new[SiennaLoadCol.ACTIVE_POWER],
                    UNIT_MW,
                )
            ],
            _with_split(
                (
                    _ACTIVE_POWER_DERIVATION
                    if old[LOAD_FIRST] is None
                    else _ACTIVE_POWER_PROFILE_DERIVATION
                ),
                old,
            ),
        )
    ),
)

LOAD_MAX_ACTIVE_POWER = Translation(
    exprs=[
        pl.when(pl.col(LOAD_PEAK).is_not_null())
        .then(_express_share(LOAD_PEAK))
        .otherwise(_express_share(LOAD_DEMAND).fill_null(_NO_DEMAND))
        .alias(SiennaLoadCol.MAX_ACTIVE_POWER)
    ],
    make_events=lambda old, new: (
        build_defaulted(
            [
                _load_dest(
                    new[LOAD_NAME],
                    SiennaLoadCol.MAX_ACTIVE_POWER,
                    new[SiennaLoadCol.MAX_ACTIVE_POWER],
                    UNIT_MW,
                )
            ],
            _MAX_ACTIVE_POWER_NOTE,
        )
        if old[LOAD_PEAK] is None and old[LOAD_DEMAND] is None
        else build_derived(
            [
                plexos_field(
                    old[LOAD_OWNER_CLASS],
                    old[LOAD_OWNER],
                    PlexosProperty.LOAD,
                    old[LOAD_DEMAND] if old[LOAD_PEAK] is None else None,
                    UNIT_MW if old[LOAD_PEAK] is None else None,
                )
            ],
            [
                _load_dest(
                    new[LOAD_NAME],
                    SiennaLoadCol.MAX_ACTIVE_POWER,
                    new[SiennaLoadCol.MAX_ACTIVE_POWER],
                    UNIT_MW,
                )
            ],
            _with_split(
                (
                    _MAX_ACTIVE_POWER_DERIVATION
                    if old[LOAD_PEAK] is None
                    else _MAX_ACTIVE_POWER_PROFILE_DERIVATION
                ),
                old,
            ),
        )
    ),
)

LOAD_REACTIVE_POWER = Translation(
    exprs=[pl.lit(_NO_REACTIVE_POWER).alias(SiennaLoadCol.REACTIVE_POWER)],
    make_events=lambda old, new: build_defaulted(
        [
            _load_dest(
                new[LOAD_NAME],
                SiennaLoadCol.REACTIVE_POWER,
                new[SiennaLoadCol.REACTIVE_POWER],
                UNIT_MW,
            )
        ],
        _REACTIVE_POWER_NOTE,
    ),
)

LOAD_MAX_REACTIVE_POWER = Translation(
    exprs=[pl.lit(_NO_REACTIVE_POWER).alias(SiennaLoadCol.MAX_REACTIVE_POWER)],
    make_events=lambda old, new: build_defaulted(
        [
            _load_dest(
                new[LOAD_NAME],
                SiennaLoadCol.MAX_REACTIVE_POWER,
                new[SiennaLoadCol.MAX_REACTIVE_POWER],
                UNIT_MW,
            )
        ],
        _MAX_REACTIVE_POWER_NOTE,
    ),
)

LOAD_CONFORMITY = Translation(
    exprs=[
        pl.lit(LoadConformity.UNDEFINED).cast(LOAD_CONFORMITY_DTYPE).alias(SiennaLoadCol.CONFORMITY)
    ],
    make_events=lambda old, new: build_defaulted(
        [_load_dest(new[LOAD_NAME], SiennaLoadCol.CONFORMITY, new[SiennaLoadCol.CONFORMITY])],
        _CONFORMITY_NOTE,
    ),
)

LOAD_PROFILE = Translation(
    exprs=[],
    make_events=lambda old, new: (
        build_derived(
            [plexos_field(old[LOAD_OWNER_CLASS], old[LOAD_OWNER], PlexosProperty.LOAD)],
            [_load_dest(new[LOAD_NAME], f"{SiennaLoadCol.MAX_ACTIVE_POWER} time series")],
            _with_split(_PROFILE_DERIVATION, old),
        )
        if old[LOAD_PEAK] is not None and not _is_unscalable(old)
        else []
    ),
)

# base_power reads the max_active_power an earlier translation wrote, so it runs in a batch
# of its own after them.
LOAD_BASE_POWER = Translation(
    exprs=[
        pl.max_horizontal(pl.col(SiennaLoadCol.MAX_ACTIVE_POWER), pl.lit(MIN_BASE_POWER_MVA)).alias(
            SiennaLoadCol.BASE_POWER
        )
    ],
    make_events=lambda old, new: build_derived(
        [
            build_sienna_source(
                SiennaComponent.POWER_LOAD,
                old[SiennaLoadCol.NAME],
                SiennaLoadCol.MAX_ACTIVE_POWER,
                old[SiennaLoadCol.MAX_ACTIVE_POWER],
                UNIT_MW,
            )
        ],
        [
            _load_dest(
                old[SiennaLoadCol.NAME],
                SiennaLoadCol.BASE_POWER,
                new[SiennaLoadCol.BASE_POWER],
                "MVA",
            )
        ],
        _BASE_POWER_DERIVATION,
    ),
)

# A share this writes is the translator's, not the model's, so each such load says so.
LOAD_REGION_SHARE = Translation(
    exprs=[],
    make_events=lambda old, new: (
        build_defaulted(
            [
                _load_dest(
                    new[LOAD_NAME],
                    SiennaLoadCol.MAX_ACTIVE_POWER,
                    new[SiennaLoadCol.MAX_ACTIVE_POWER],
                    UNIT_MW,
                )
            ],
            _SHARE_NOTE.format(region=old[LOAD_OWNER], count=old[LOAD_NODE_COUNT]),
        )
        if _is_split(old)
        else []
    ),
)

LOAD_POWER_UNITS = Translation(
    exprs=[
        pl.lit(SiennaUnitSystem.NATURAL_UNITS, dtype=UNIT_SYSTEM_DTYPE).alias(
            SiennaLoadCol.POWER_UNITS
        )
    ],
    make_events=lambda old, new: build_defaulted(
        [_load_dest(new[LOAD_NAME], SiennaLoadCol.POWER_UNITS, new[SiennaLoadCol.POWER_UNITS])],
        LOAD_UNITS_NOTE,
    ),
)

LOAD_TRANSLATIONS: list[Translation] = [
    LOAD_ID,
    LOAD_NAME_TRANSLATION,
    LOAD_AVAILABLE,
    LOAD_POWER_UNITS,
    LOAD_BUS_NAME,
    LOAD_ACTIVE_POWER,
    LOAD_REACTIVE_POWER,
    LOAD_MAX_ACTIVE_POWER,
    LOAD_REGION_SHARE,
    LOAD_MAX_REACTIVE_POWER,
    LOAD_CONFORMITY,
    LOAD_PROFILE,
]

LOAD_BASE_POWER_TRANSLATIONS: list[Translation] = [LOAD_BASE_POWER]
