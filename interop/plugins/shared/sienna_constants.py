"""Sienna vocabulary shared across pipelines reading and writing Sienna systems."""

from __future__ import annotations

from enum import StrEnum

import polars as pl
from power_openapi_models.operations.models import OperationalStates

from interop.plugins.shared.constants import UNIT_MW


class SiennaTable:
    """Sienna table keys used by the reverse pipeline (State.source_topology)."""

    BUSES = "buses"
    AREAS = "areas"
    LOADS = "loads"
    GENERATORS = "generators"
    STORAGE = "storage"
    LINES = "lines"
    # Each TwoWindingTransformer, with the fields of the TransformerCircuit it names.
    TRANSFORMERS = "transformers"
    LINKS = "links"
    RESERVOIRS = "reservoirs"
    # Each component of a type that no table above holds, by type and name.
    OTHER_COMPONENTS = "other_components"
    # Each service association and each supplemental attribute association, by name.
    SERVICE_MEMBERS = "service_members"
    ATTRIBUTE_OWNERS = "attribute_owners"


class SiennaSchemasSystem:
    """Top-level keys of a SiennaSchemas system document.

    The document is a JSON object with a ``components`` sub-object mapping each Sienna type
    name to a list of that type's component objects, plus the time-series association list.
    The SDK writes the rest of the envelope.
    """

    SCHEMA_VERSION = "schema_version"
    COMPONENTS = "components"
    TIME_SERIES_ASSOCIATIONS = "time_series_associations"
    SERVICE_ASSOCIATIONS = "service_associations"
    SUPPLEMENTAL_ATTRIBUTES = "supplemental_attributes"
    SUPPLEMENTAL_ATTRIBUTE_ASSOCIATIONS = "supplemental_attribute_associations"


class SiennaCompanionFilename(StrEnum):
    """Default filenames under which the Sienna sink writes the companion files
    (the HDF5 value store and the ``extensions.json`` sidecar) beside the system JSON."""

    TIME_SERIES_H5 = "system_time_series_storage.h5"
    EXTENSIONS_JSON = "extensions.json"


class TimeSeriesAssociationCol:
    """Fields of a SiennaSchemas ``TimeSeriesAssociation`` record (Core/TimeSeries)."""

    ASSOCIATION_ID = "association_id"
    OWNER_TYPE = "owner_type"
    OWNER_ID = "owner_id"
    NAME = "name"
    RESOLUTION = "resolution"
    INITIAL_TIMESTAMP = "initial_timestamp"
    LENGTH = "length"
    UNIT_SYSTEM = "unit_system"
    FEATURES = "features"


class InfraStoreSidecar:
    """The InfraStore file that holds the time-series values a system document names."""

    SCRATCH_FILENAME = "time_series.h5"
    STAGING_DIRECTORY = "time_series_store"


class InfraStoreSeriesLabel:
    """What a stored power series states about its values."""

    UNIT_SYSTEM_NATURAL = "natural_units"
    UNIT_SYSTEM_COMPONENT_BASE = "component_base"
    UNITS_POWER = UNIT_MW
    QUANTITY_ACTIVE_POWER = "ActivePower"
    UNITS_FLOW = "m3/s"
    QUANTITY_INFLOW = "Inflow"


class SiennaComponent(StrEnum):
    AC_BUS = "ACBus"
    AREA = "Area"
    LOAD_ZONE = "LoadZone"
    ARC = "Arc"
    POWER_LOAD = "PowerLoad"
    INTERRUPTIBLE_POWER_LOAD = "InterruptiblePowerLoad"
    THERMAL_STANDARD = "ThermalStandard"
    TIME_SERIES_ASSOCIATION = "TimeSeriesAssociation"
    RENEWABLE_DISPATCH = "RenewableDispatch"
    RENEWABLE_NON_DISPATCH = "RenewableNonDispatch"
    HYDRO_DISPATCH = "HydroDispatch"
    HYDRO_TURBINE = "HydroTurbine"
    HYDRO_RESERVOIR = "HydroReservoir"
    ENERGY_RESERVOIR_STORAGE = "EnergyReservoirStorage"
    LINE = "Line"
    MONITORED_LINE = "MonitoredLine"
    TWO_TERMINAL_GENERIC_HVDC_LINE = "TwoTerminalGenericHVDCLine"
    TWO_WINDING_TRANSFORMER = "TwoWindingTransformer"
    TRANSFORMER_CIRCUIT = "TransformerCircuit"
    ONLINE_RESERVE = "OnlineReserve"
    OFFLINE_RESERVE = "OfflineReserve"


SIENNA_TYPE_ATTRIBUTE = "type"
"""Attribute name used in event-only sienna_type Translation objects."""

SIENNA_NAME_COLUMN = "name"

SIENNA_ID_COLUMN = "id"

SIENNA_REGION_NAME_COLUMN = "region_name"

SIENNA_REGION_COLUMN = "region"


class SiennaACBusCol:
    """Sienna ACBus column names."""

    ID = "id"
    NAME = "name"
    NUMBER = "number"
    AVAILABLE = "available"
    BUSTYPE = "bustype"
    ANGLE = "angle"
    MAGNITUDE = "magnitude"
    VOLTAGE_LIMITS = "voltage_limits"
    BASE_VOLTAGE = "base_voltage"
    AREA = "area"
    LOAD_ZONE = "load_zone"


class ACBusType(StrEnum):
    """Sienna ``ACBusType`` (source: ``SiennaSchemas/Core/common.json``)."""

    PQ = "PQ"
    PV = "PV"
    REF = "REF"
    ISOLATED = "ISOLATED"
    SLACK = "SLACK"


class SiennaAreaCol:
    """Sienna Area destination table column names."""

    POWER_UNITS = "power_units"
    BASE_POWER = "base_power"

    ID = "id"
    NAME = "name"


class SiennaReserveCol:
    """Sienna OnlineReserve and OfflineReserve column names. An OfflineReserve has no direction."""

    ID = "id"
    NAME = "name"
    AVAILABLE = "available"
    TIME_FRAME = "time_frame"
    REQUIREMENT = "requirement"
    SUSTAINED_TIME = "sustained_time"
    MAX_OUTPUT_FRACTION = "max_output_fraction"
    MAX_PARTICIPATION_FACTOR = "max_participation_factor"
    DEPLOYED_FRACTION = "deployed_fraction"
    RESERVE_DIRECTION = "reserve_direction"


class SiennaReserveDirection(StrEnum):
    """Sienna ``ReserveDirection`` (source: ``power_openapi_models.operations.models``)."""

    UP = "UP"
    DOWN = "DOWN"
    SYMMETRIC = "SYMMETRIC"


class SiennaServiceAssociationCol:
    """One row of the ``service_associations`` list: a unit that contributes to a service."""

    SERVICE_ID = "service_id"
    ENTITY_ID = "entity_id"


class SiennaStagedAssociationCol:
    """Columns of a staged table that joins a service or an attribute to a component by name."""

    SERVICE_TYPE = "service_type"
    SERVICE_NAME = "service_name"
    ATTRIBUTE_TYPE = "attribute_type"
    COMPONENT_TYPE = "component_type"
    COMPONENT_NAME = "component_name"


class SiennaLoadZoneCol:
    """Sienna LoadZone destination table column names."""

    ID = "id"
    NAME = "name"
    PEAK_ACTIVE_POWER = "peak_active_power"
    PEAK_REACTIVE_POWER = "peak_reactive_power"
    BASE_POWER = "base_power"
    POWER_UNITS = "power_units"


class SiennaSupplementalAttribute(StrEnum):
    """The SiennaSchemas supplemental attribute types the translator writes."""

    GEOMETRIC_DISTRIBUTION_FORCED_OUTAGE = "GeometricDistributionForcedOutage"


class SiennaForcedOutageCol:
    """Columns of a GeometricDistributionForcedOutage attribute table."""

    ID = "id"
    MEAN_TIME_TO_RECOVERY = "mean_time_to_recovery"
    OUTAGE_TRANSITION_PROBABILITY = "outage_transition_probability"
    MONITORED_COMPONENTS = "monitored_components"
    IDENTIFIER = "identifier"


class SiennaAttributeAssociationCol:
    """Columns of a SiennaSchemas ``SupplementalAttributeAssociation`` row."""

    COMPONENT_ID = "component_id"
    COMPONENT_TYPE = "component_type"
    ATTRIBUTE_ID = "attribute_id"
    ATTRIBUTE_TYPE = "attribute_type"


class SiennaLoadCol:
    """Sienna PowerLoad destination table column names."""

    ID = "id"
    NAME = "name"
    # The Sienna type of a staged row, such as PowerLoad or InterruptiblePowerLoad.
    SIENNA_TYPE = "sienna_type"
    AVAILABLE = "available"
    BUS = "bus"
    BUS_NAME = "bus_name"
    ACTIVE_POWER = "active_power"
    REACTIVE_POWER = "reactive_power"
    BASE_POWER = "base_power"
    MAX_ACTIVE_POWER = "max_active_power"
    MAX_REACTIVE_POWER = "max_reactive_power"
    CONFORMITY = "conformity"
    POWER_UNITS = "power_units"
    # InterruptiblePowerLoad only: the price the solve pays for the load it does serve, which
    # is the only field a PowerLoad does not also carry.
    OPERATION_COST = "operation_cost"


class SiennaArcCol:
    """Sienna Arc column names (topology element joining two buses by integer id)."""

    ID = "id"
    FROM = "from_id"
    TO = "to_id"


class FromToField:
    """Field names of the Sienna ``FromTo`` struct (e.g. a Line's b/g shunt split)."""

    FROM = "from"
    TO = "to"


class MinMaxField:
    """Field names of the Sienna ``MinMax`` struct (e.g. a Line's angle_limits)."""

    MIN = "min"
    MAX = "max"


class OperationalFlowLimitField:
    """Field names of the Sienna ``OperationalFlowLimit`` struct, each a flow of 0 or more."""

    FROM_TO_MIN = "from_to_min"
    FROM_TO_MAX = "from_to_max"
    TO_FROM_MIN = "to_from_min"
    TO_FROM_MAX = "to_from_max"


class SiennaLineCol:
    """Sienna Line/MonitoredLine column names.

    ``bus0``/``bus1`` hold the endpoint *names* in the PyPSA -> Sienna direction (the sink
    resolves them to the shared Arc's integer ``from``/``to``) and the endpoint *ids*
    denormalised onto the row in the reverse direction.
    """

    ID = "id"
    NAME = "name"
    AVAILABLE = "available"
    ACTIVE_POWER_FLOW = "active_power_flow"
    REACTIVE_POWER_FLOW = "reactive_power_flow"
    ARC = "arc"
    R = "r"
    X = "x"
    B = "b"
    G = "g"
    RATING = "rating"
    RATING_B = "rating_b"
    RATING_C = "rating_c"
    PARAMETER_UNITS = "parameter_units"
    POWER_UNITS = "power_units"
    BASE_POWER = "base_power"
    ANGLE_LIMITS = "angle_limits"
    BUS0 = "bus0"
    BUS1 = "bus1"
    SIENNA_TYPE = "sienna_type"


class SiennaTwoWindingTransformerCol:
    """Sienna TwoWindingTransformer column names.

    The type holds the name alone. Its electrical data sits on the TransformerCircuit that
    ``circuit`` names.
    """

    ID = "id"
    NAME = "name"
    CIRCUIT = "circuit"
    MAGNETIZING_SHUNT = "magnetizing_shunt"


class SiennaTransformerCircuitCol:
    """Sienna TransformerCircuit column names.

    ``bus0``/``bus1`` hold the endpoint names, as a Line does, and the sink resolves them to
    the shared Arc and drops them.
    """

    ID = "id"
    AVAILABLE = "available"
    ARC = "arc"
    R = "r"
    X = "x"
    TAP = "tap"
    ALPHA = "alpha"
    RATING = "rating"
    POWER_UNITS = "power_units"
    PARAMETER_UNITS = "parameter_units"
    BASE_POWER = "base_power"
    BASE_VOLTAGE_PRIMARY = "base_voltage_primary"
    BASE_VOLTAGE_SECONDARY = "base_voltage_secondary"
    BUS0 = "bus0"
    BUS1 = "bus1"


class SiennaLinkCol:
    """Sienna TwoTerminalGenericHVDCLine column names.

    ``bus0``/``bus1`` hold the endpoint *names* in the PyPSA -> Sienna direction (the sink
    resolves them to the shared Arc) and the endpoint *ids* denormalised onto the row in the
    reverse direction.
    """

    ID = "id"
    NAME = "name"
    AVAILABLE = "available"
    ACTIVE_POWER_FLOW = "active_power_flow"
    ARC = "arc"
    RATING = "rating"
    RATING_FROM = "rating_from"
    RATING_TO = "rating_to"
    OPERATIONAL_FLOW_LIMIT = "operational_flow_limit"
    REACTIVE_POWER_LIMITS_FROM = "reactive_power_limits_from"
    REACTIVE_POWER_LIMITS_TO = "reactive_power_limits_to"
    LOSS = "loss"
    POWER_UNITS = "power_units"
    BASE_POWER = "base_power"
    BUS0 = "bus0"
    BUS1 = "bus1"
    SIENNA_TYPE = "sienna_type"


class SiennaGeneratorCol:
    """Field names read from Sienna generator rows (StaticInjection generators)."""

    ID = "id"
    SIENNA_TYPE = "sienna_type"
    NAME = "name"
    AVAILABLE = "available"
    BUS = "bus"
    BASE_POWER = "base_power"
    RATING = "rating"
    ACTIVE_POWER = "active_power"
    ACTIVE_POWER_LIMITS = "active_power_limits"
    OPERATION_COST = "operation_cost"
    PRIME_MOVER_TYPE = "prime_mover_type"
    FUEL = "fuel"
    STATUS = "status"
    RAMP_LIMITS = "ramp_limits"
    TIME_LIMITS = "time_limits"
    TIME_AT_STATUS = "time_at_status"


class SiennaStorageCol:
    """Field names read from Sienna EnergyReservoirStorage rows."""

    ID = "id"
    SIENNA_TYPE = "sienna_type"
    NAME = "name"
    BUS = "bus"
    BASE_POWER = "base_power"
    STORAGE_CAPACITY = "storage_capacity"
    INITIAL_STORAGE_CAPACITY_LEVEL = "initial_storage_capacity_level"
    RATING = "rating"
    INPUT_ACTIVE_POWER_LIMITS = "input_active_power_limits"
    OUTPUT_ACTIVE_POWER_LIMITS = "output_active_power_limits"
    STORAGE_LEVEL_LIMITS = "storage_level_limits"
    EFFICIENCY = "efficiency"
    OPERATION_COST = "operation_cost"
    PRIME_MOVER_TYPE = "prime_mover_type"
    STORAGE_TARGET = "storage_target"


class SiennaStructField:
    """Nested struct field names within Sienna component objects."""

    MIN = "min"
    MAX = "max"
    FROM = "from"
    TO = "to"
    IN = "in"
    OUT = "out"
    UP = "up"
    DOWN = "down"
    START_UP = "start_up"
    SHUT_DOWN = "shut_down"
    VARIABLE_OPERATION_COST = "variable_operation_cost"
    DISCHARGE_VARIABLE_COST = "discharge_variable_cost"
    CHARGE_VARIABLE_COST = "charge_variable_cost"
    VALUE_CURVE = "value_curve"
    FUNCTION_DATA = "function_data"
    PROPORTIONAL_TERM = "proportional_term"
    CONSTANT_TERM = "constant_term"
    QUADRATIC_TERM = "quadratic_term"
    INPUT_AT_ZERO = "input_at_zero"
    POWER_UNITS = "power_units"
    VOM_COST = "vom_cost"
    ENERGY_SHORTAGE_COST = "energy_shortage_cost"
    ENERGY_SURPLUS_COST = "energy_surplus_cost"
    LEVEL_SHORTAGE_COST = "level_shortage_cost"
    LEVEL_SURPLUS_COST = "level_surplus_cost"
    SPILLAGE_COST = "spillage_cost"
    REAL = "real"
    IMAG = "imag"
    # operation cost top-level discriminator / scalar fields
    COST_TYPE = "cost_type"
    VARIABLE_COST_TYPE = "variable_cost_type"
    CURVE_TYPE = "curve_type"
    FUNCTION_TYPE = "function_type"
    FIXED = "fixed"


class SiennaTimeSeriesField:
    """Field names within an inline Sienna time_series entry."""

    OWNER_TYPE = "owner_type"
    OWNER_NAME = "owner_name"
    NAME = "name"
    RESOLUTION_SECONDS = "resolution_seconds"
    INITIAL_TIME = "initial_time"
    VALUES = "values"


class SiennaTimeSeriesAssociationCol:
    """Column names for the time_series_association destination table.

    Every column is internal. The sidecar sink turns a row into a stored series, and the store
    states the association row that reaches the system document.
    """

    INITIAL_TIMESTAMP = "initial_timestamp"
    RESOLUTION = "resolution"
    LENGTH = "length"
    NAME = "name"
    OWNER_ID = "owner_id"
    OWNER_TYPE = "owner_type"

    # Locate the staged values the sink reads.
    COMPONENT_NAME = "component_name"
    SOURCE_TABLE = "source_table"
    SOURCE_ATTRIBUTE = "source_attribute"
    # Divisor the sink applies to reach the per-unit shape before it multiplies by the
    # component capacity: stored array = source values / scaling_factor * capacity.
    # 1.0 for sources that are already per-unit (e.g. p_max_pu).
    SCALING_FACTOR = "scaling_factor"
    # Optional: a JSON object of the tags the store keeps with the series, such as its year.
    FEATURES = "features"
    # Optional: the basis of a series whose owner has no capacity rule. COMPONENT_BASE if absent.
    UNIT_SYSTEM = "unit_system"
    # Optional: the unit and the quantity a series states, where it is not active power.
    UNITS = "units"
    QUANTITY_KIND = "quantity_kind"


SiennaTimeSeriesMetadataCol = SiennaTimeSeriesAssociationCol  # backwards-compat alias


class SiennaSeriesName(StrEnum):
    """Sienna SingleTimeSeries names this pipeline reverses."""

    MAX_ACTIVE_POWER = "max_active_power"
    HYDRO_BUDGET = "hydro_budget"
    INFLOW = "inflow"


class LoadConformity(StrEnum):
    """Sienna ``LoadConformity`` enum (source: ``SiennaSchemas/Core/common.json``)."""

    UNDEFINED = "UNDEFINED"
    CONFORMING = "CONFORMING"
    NON_CONFORMING = "NON_CONFORMING"


class PrimeMover(StrEnum):
    """Sienna PrimeMovers values the reverse carrier mapping reads.

    Every value SiennaSchemas states, because any of them can reach this hop. A pair this
    pipeline names no canonical PyPSA carrier for still reads back, through the carrier the
    sidecar carries.
    """

    ST = "ST"
    CC = "CC"
    GT = "GT"
    BT = "BT"
    PVE = "PVe"
    WT = "WT"
    WS = "WS"
    HY = "HY"
    PS = "PS"
    BA = "BA"
    CA = "CA"
    CE = "CE"
    CP = "CP"
    CS = "CS"
    CT = "CT"
    ES = "ES"
    FC = "FC"
    FW = "FW"
    HA = "HA"
    HB = "HB"
    HK = "HK"
    IC = "IC"
    OT = "OT"


class ThermalFuel(StrEnum):
    """Sienna ThermalFuels values the reverse carrier mapping reads.

    Every value SiennaSchemas states, because any of them can reach this hop. A pair this
    pipeline names no canonical PyPSA carrier for still reads back, through the carrier the
    sidecar carries.
    """

    ANTHRACITE_COAL = "ANTHRACITE_COAL"
    BITUMINOUS_COAL = "BITUMINOUS_COAL"
    LIGNITE_COAL = "LIGNITE_COAL"
    SUBBITUMINOUS_COAL = "SUBBITUMINOUS_COAL"
    WASTE_COAL = "WASTE_COAL"
    REFINED_COAL = "REFINED_COAL"
    SYNTHESIS_GAS_COAL = "SYNTHESIS_GAS_COAL"
    DISTILLATE_FUEL_OIL = "DISTILLATE_FUEL_OIL"
    JET_FUEL = "JET_FUEL"
    KEROSENE = "KEROSENE"
    PETROLEUM_COKE = "PETROLEUM_COKE"
    RESIDUAL_FUEL_OIL = "RESIDUAL_FUEL_OIL"
    PROPANE = "PROPANE"
    SYNTHESIS_GAS_PETROLEUM_COKE = "SYNTHESIS_GAS_PETROLEUM_COKE"
    WASTE_OIL = "WASTE_OIL"
    BLAST_FURNACE_GAS = "BLAST_FURNACE_GAS"
    NATURAL_GAS = "NATURAL_GAS"
    OTHER_GAS = "OTHER_GAS"
    AG_BYPRODUCT = "AG_BYPRODUCT"
    MUNICIPAL_WASTE = "MUNICIPAL_WASTE"
    OTHER_BIOMASS_SOLIDS = "OTHER_BIOMASS_SOLIDS"
    WOOD_WASTE_SOLIDS = "WOOD_WASTE_SOLIDS"
    OTHER_BIOMASS_LIQUIDS = "OTHER_BIOMASS_LIQUIDS"
    SLUDGE_WASTE = "SLUDGE_WASTE"
    BLACK_LIQUOR = "BLACK_LIQUOR"
    WOOD_WASTE_LIQUIDS = "WOOD_WASTE_LIQUIDS"
    LANDFILL_GAS = "LANDFILL_GAS"
    OTHER_BIOMASS_GAS = "OTHER_BIOMASS_GAS"
    NUCLEAR = "NUCLEAR"
    WASTE_HEAT = "WASTE_HEAT"
    TIRE_DERIVED_FUEL = "TIRE_DERIVED_FUEL"
    COAL = "COAL"
    GEOTHERMAL = "GEOTHERMAL"
    OTHER = "OTHER"


class SiennaThermalGeneratorCol:
    """Sienna ThermalStandard destination table column names."""

    ID = "id"
    POWER_UNITS = "power_units"
    NAME = "name"
    AVAILABLE = "available"
    STATUS = "status"
    BUS = "bus"
    BUS_NAME = "bus_name"
    ACTIVE_POWER = "active_power"
    REACTIVE_POWER = "reactive_power"
    RATING = "rating"
    ACTIVE_POWER_LIMITS = "active_power_limits"
    REACTIVE_POWER_LIMITS = "reactive_power_limits"
    RAMP_LIMITS = "ramp_limits"
    OPERATION_COST = "operation_cost"
    BASE_POWER = "base_power"
    PRIME_MOVER_TYPE = "prime_mover_type"
    FUEL = "fuel"
    TIME_LIMITS = "time_limits"
    TIME_AT_STATUS = "time_at_status"


class SiennaRenewableGeneratorCol:
    """Sienna RenewableDispatch destination table column names."""

    ID = "id"
    POWER_UNITS = "power_units"
    NAME = "name"
    AVAILABLE = "available"
    BUS = "bus"
    BUS_NAME = "bus_name"
    ACTIVE_POWER = "active_power"
    REACTIVE_POWER = "reactive_power"
    RATING = "rating"
    PRIME_MOVER_TYPE = "prime_mover_type"
    REACTIVE_POWER_LIMITS = "reactive_power_limits"
    POWER_FACTOR = "power_factor"
    OPERATION_COST = "operation_cost"
    BASE_POWER = "base_power"


class SiennaEnergyReservoirStorageCol:
    """Sienna EnergyReservoirStorage destination table column names."""

    ID = "id"
    NAME = "name"
    AVAILABLE = "available"
    BUS = "bus"
    BUS_NAME = "bus_name"
    PRIME_MOVER_TYPE = "prime_mover_type"
    STORAGE_TECHNOLOGY_TYPE = "storage_technology_type"
    STORAGE_CAPACITY = "storage_capacity"
    STORAGE_LEVEL_LIMITS = "storage_level_limits"
    INITIAL_STORAGE_CAPACITY_LEVEL = "initial_storage_capacity_level"
    RATING = "rating"
    ACTIVE_POWER = "active_power"
    INPUT_ACTIVE_POWER_LIMITS = "input_active_power_limits"
    OUTPUT_ACTIVE_POWER_LIMITS = "output_active_power_limits"
    EFFICIENCY = "efficiency"
    REACTIVE_POWER = "reactive_power"
    BASE_POWER = "base_power"
    OPERATION_COST = "operation_cost"
    CONVERSION_FACTOR = "conversion_factor"
    STORAGE_TARGET = "storage_target"
    CYCLE_LIMITS = "cycle_limits"
    POWER_UNITS = "power_units"


class SiennaHydroGeneratorCol:
    """Sienna HydroDispatch destination table column names (required fields only)."""

    ID = "id"
    POWER_UNITS = "power_units"
    NAME = "name"
    AVAILABLE = "available"
    BUS = "bus"
    BUS_NAME = "bus_name"
    ACTIVE_POWER = "active_power"
    REACTIVE_POWER = "reactive_power"
    RATING = "rating"
    PRIME_MOVER_TYPE = "prime_mover_type"
    ACTIVE_POWER_LIMITS = "active_power_limits"
    BASE_POWER = "base_power"
    OPERATION_COST = "operation_cost"


class SiennaHydroTurbineCol(SiennaHydroGeneratorCol):
    """Sienna HydroTurbine destination table column names: the HydroDispatch ones and its own."""

    CONVERSION_FACTOR = "conversion_factor"
    EFFICIENCY = "efficiency"


class SiennaHydroReservoirCol:
    """Sienna HydroReservoir destination table column names."""

    ID = "id"
    NAME = "name"
    AVAILABLE = "available"
    STORAGE_LEVEL_LIMITS = "storage_level_limits"
    INITIAL_LEVEL = "initial_level"
    INFLOW = "inflow"
    OUTFLOW = "outflow"
    INTAKE_ELEVATION = "intake_elevation"
    HEAD_TO_VOLUME_FACTOR = "head_to_volume_factor"
    UPSTREAM_TURBINES = "upstream_turbines"
    DOWNSTREAM_TURBINES = "downstream_turbines"
    UPSTREAM_RESERVOIRS = "upstream_reservoirs"
    OPERATION_COST = "operation_cost"
    LEVEL_DATA_TYPE = "level_data_type"


class SiennaLevelDataType(StrEnum):
    """Sienna ``LevelDataType``: what a HydroReservoir level measures, and so its units."""

    USABLE_VOLUME = "USABLE_VOLUME"
    TOTAL_VOLUME = "TOTAL_VOLUME"
    HEAD = "HEAD"
    ENERGY = "ENERGY"


class SiennaPrimeMovers(StrEnum):
    """Sienna ``PrimeMovers`` enum (source: ``SiennaSchemas/Core/common.json``)."""

    BA = "BA"
    BT = "BT"
    CA = "CA"
    CC = "CC"
    CE = "CE"
    CP = "CP"
    CS = "CS"
    CT = "CT"
    ES = "ES"
    FC = "FC"
    FW = "FW"
    GT = "GT"
    HA = "HA"
    HB = "HB"
    HK = "HK"
    HY = "HY"
    IC = "IC"
    PS = "PS"
    OT = "OT"
    ST = "ST"
    PVe = "PVe"
    WT = "WT"
    WS = "WS"


class SiennaThermalFuels(StrEnum):
    """Sienna ``ThermalFuels`` enum (source: ``SiennaSchemas/Core/common.json``)."""

    ANTHRACITE_COAL = "ANTHRACITE_COAL"
    BITUMINOUS_COAL = "BITUMINOUS_COAL"
    LIGNITE_COAL = "LIGNITE_COAL"
    SUBBITUMINOUS_COAL = "SUBBITUMINOUS_COAL"
    WASTE_COAL = "WASTE_COAL"
    REFINED_COAL = "REFINED_COAL"
    SYNTHESIS_GAS_COAL = "SYNTHESIS_GAS_COAL"
    DISTILLATE_FUEL_OIL = "DISTILLATE_FUEL_OIL"
    JET_FUEL = "JET_FUEL"
    KEROSENE = "KEROSENE"
    PETROLEUM_COKE = "PETROLEUM_COKE"
    RESIDUAL_FUEL_OIL = "RESIDUAL_FUEL_OIL"
    PROPANE = "PROPANE"
    SYNTHESIS_GAS_PETROLEUM_COKE = "SYNTHESIS_GAS_PETROLEUM_COKE"
    WASTE_OIL = "WASTE_OIL"
    BLAST_FURNACE_GAS = "BLAST_FURNACE_GAS"
    NATURAL_GAS = "NATURAL_GAS"
    OTHER_GAS = "OTHER_GAS"
    AG_BYPRODUCT = "AG_BYPRODUCT"
    MUNICIPAL_WASTE = "MUNICIPAL_WASTE"
    OTHER_BIOMASS_SOLIDS = "OTHER_BIOMASS_SOLIDS"
    WOOD_WASTE_SOLIDS = "WOOD_WASTE_SOLIDS"
    OTHER_BIOMASS_LIQUIDS = "OTHER_BIOMASS_LIQUIDS"
    SLUDGE_WASTE = "SLUDGE_WASTE"
    BLACK_LIQUOR = "BLACK_LIQUOR"
    WOOD_WASTE_LIQUIDS = "WOOD_WASTE_LIQUIDS"
    LANDFILL_GAS = "LANDFILL_GAS"
    OTHER_BIOMASS_GAS = "OTHER_BIOMASS_GAS"
    NUCLEAR = "NUCLEAR"
    WASTE_HEAT = "WASTE_HEAT"
    TIRE_DERIVED_FUEL = "TIRE_DERIVED_FUEL"
    COAL = "COAL"
    GEOTHERMAL = "GEOTHERMAL"
    OTHER = "OTHER"


class SiennaCostType(StrEnum):
    """Discriminator for Sienna generation cost types."""

    THERMAL = "THERMAL"
    RENEWABLE = "RENEWABLE"
    HYDRO_GEN = "HYDRO_GEN"
    HYDRO_RES = "HYDRO_RES"
    STORAGE = "STORAGE"
    LOAD = "LOAD"


class SiennaStorageTech(StrEnum):
    """Sienna ``StorageTech`` enum (source: ``SiennaSchemas/Core/common.json``)."""

    PTES = "PTES"
    LIB = "LIB"
    LAB = "LAB"
    FLWB = "FLWB"
    SIB = "SIB"
    ZIB = "ZIB"
    HGS = "HGS"
    LAES = "LAES"
    OTHER_CHEM = "OTHER_CHEM"
    OTHER_MECH = "OTHER_MECH"
    OTHER_THERM = "OTHER_THERM"


class SiennaVariableCostType(StrEnum):
    """Discriminator for Sienna variable cost curve types."""

    COST = "COST"
    FUEL = "FUEL"


class SiennaUnitSystem(StrEnum):
    """Sienna ``UnitSystem`` (source: SiennaSchemas): the basis of a component's power fields."""

    COMPONENT_BASE = "COMPONENT_BASE"
    NATURAL_UNITS = "NATURAL_UNITS"


LINE_UNITS_NOTE = (
    "line rating and impedance are per unit on the base_power, so the units are COMPONENT_BASE"
)
LINK_UNITS_NOTE = "link power limits are in MW, so the units are NATURAL_UNITS"
LOAD_UNITS_NOTE = "load power values are in MW, so the units are NATURAL_UNITS"
STORAGE_UNITS_NOTE = (
    "storage rating and limits are per unit on the base_power, so the units are COMPONENT_BASE"
)


class SiennaCurveType(StrEnum):
    """Discriminator for Sienna value curve types."""

    INPUT_OUTPUT = "INPUT_OUTPUT"
    INCREMENTAL = "INCREMENTAL"
    AVERAGE_RATE = "AVERAGE_RATE"


class SiennaFunctionType(StrEnum):
    """Discriminator for Sienna function data types."""

    LINEAR = "LINEAR"
    QUADRATIC = "QUADRATIC"
    PIECEWISE_LINEAR = "PIECEWISE_LINEAR"


# System MVA base for per-unit conversions. PyPSA stores branch impedance in absolute
# ohms/siemens and has no network power base; Sienna stores it per-unit on a chosen base.
# 100 MVA matches the PyPSA2PowerSystems.jl convention.
SYSTEM_BASE_MVA: float = 100.0

# A per-unit time series whose peak-to-trough range falls below this is treated as flat:
# it carries no information beyond the static rating already on the component, so no time
# series is emitted. Matches the np.ptp < 1e-9 test in the translation doc.
FLAT_TIME_SERIES_EPSILON: float = 1e-9

# Sienna reads a unit that has never run as having run for this long, which is the schema's
# own way of saying the commitment history is unknown.
TIME_AT_STATUS_SENTINEL: float = 10000.0

# Polars Enum dtypes
BUSTYPE_DTYPE: pl.DataType = pl.Enum([t.value for t in ACBusType])
LOAD_CONFORMITY_DTYPE: pl.DataType = pl.Enum([c.value for c in LoadConformity])
UNIT_SYSTEM_DTYPE: pl.DataType = pl.Enum([u.value for u in SiennaUnitSystem])
PRIME_MOVERS_DTYPE: pl.DataType = pl.Enum([p.value for p in SiennaPrimeMovers])
THERMAL_FUELS_DTYPE: pl.DataType = pl.Enum([f.value for f in SiennaThermalFuels])
VOLTAGE_LIMIT_DTYPE: pl.DataType = pl.Struct({"min": pl.Float64, "max": pl.Float64})

# The bus values that a Sienna consumer assumes when a source states no voltage, in per unit.
DEFAULT_BUS_BASE_VOLTAGE: float = 1.0
DEFAULT_BUS_MAGNITUDE: float = 1.0
DEFAULT_BUS_ANGLE: float = 0.0
BUS_VOLTAGE_LIMIT_MIN: float = 0.9
BUS_VOLTAGE_LIMIT_MAX: float = 1.1
FROM_TO_DTYPE: pl.DataType = pl.Struct({FromToField.FROM: pl.Float64, FromToField.TO: pl.Float64})
MIN_MAX_DTYPE: pl.DataType = pl.Struct({MinMaxField.MIN: pl.Float64, MinMaxField.MAX: pl.Float64})
OPERATIONAL_FLOW_LIMIT_DTYPE: pl.DataType = pl.Struct(
    {
        OperationalFlowLimitField.FROM_TO_MIN: pl.Float64,
        OperationalFlowLimitField.FROM_TO_MAX: pl.Float64,
        OperationalFlowLimitField.TO_FROM_MIN: pl.Float64,
        OperationalFlowLimitField.TO_FROM_MAX: pl.Float64,
    }
)

# Destination table schemas
ARCS_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaArcCol.ID: pl.Int64,
    SiennaArcCol.FROM: pl.Int64,
    SiennaArcCol.TO: pl.Int64,
}

LINES_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaLineCol.ID: pl.Int64,
    SiennaLineCol.NAME: pl.Utf8,
    SiennaLineCol.AVAILABLE: pl.Boolean,
    SiennaLineCol.ACTIVE_POWER_FLOW: pl.Float64,
    SiennaLineCol.REACTIVE_POWER_FLOW: pl.Float64,
    # Endpoint names; the sink resolves these to the shared Arc and drops them.
    SiennaLineCol.BUS0: pl.Utf8,
    SiennaLineCol.BUS1: pl.Utf8,
    SiennaLineCol.R: pl.Float64,
    SiennaLineCol.X: pl.Float64,
    SiennaLineCol.B: FROM_TO_DTYPE,
    SiennaLineCol.G: FROM_TO_DTYPE,
    SiennaLineCol.RATING: pl.Float64,
    SiennaLineCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
    SiennaLineCol.BASE_POWER: pl.Float64,
    SiennaLineCol.RATING_B: pl.Float64,
    SiennaLineCol.RATING_C: pl.Float64,
    SiennaLineCol.ANGLE_LIMITS: MIN_MAX_DTYPE,
}
BUSES_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaACBusCol.ID: pl.Int64,
    SiennaACBusCol.NAME: pl.Utf8,
    SiennaACBusCol.NUMBER: pl.Int64,
    SiennaACBusCol.AVAILABLE: pl.Boolean,
    SiennaACBusCol.BUSTYPE: BUSTYPE_DTYPE,
    SiennaACBusCol.ANGLE: pl.Float64,
    SiennaACBusCol.MAGNITUDE: pl.Float64,
    SiennaACBusCol.VOLTAGE_LIMITS: VOLTAGE_LIMIT_DTYPE,
    SiennaACBusCol.BASE_VOLTAGE: pl.Float64,
    SiennaACBusCol.AREA: pl.Utf8,
    SiennaACBusCol.LOAD_ZONE: pl.Utf8,
}

SIENNA_SOURCE_BUSES_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaACBusCol.ID: pl.Int64,
    SiennaACBusCol.NAME: pl.Utf8,
    SiennaACBusCol.NUMBER: pl.Int64,
    SiennaACBusCol.AVAILABLE: pl.Boolean,
    SiennaACBusCol.BUSTYPE: pl.Utf8,
    SiennaACBusCol.ANGLE: pl.Float64,
    SiennaACBusCol.MAGNITUDE: pl.Float64,
    SiennaACBusCol.VOLTAGE_LIMITS: VOLTAGE_LIMIT_DTYPE,
    SiennaACBusCol.BASE_VOLTAGE: pl.Float64,
    SiennaACBusCol.AREA: pl.Utf8,
    SiennaACBusCol.LOAD_ZONE: pl.Utf8,
}

AREAS_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaAreaCol.ID: pl.Int64,
    SiennaAreaCol.NAME: pl.Utf8,
    SiennaAreaCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
    SiennaAreaCol.BASE_POWER: pl.Float64,
}

OFFLINE_RESERVE_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaReserveCol.ID: pl.Int64,
    SiennaReserveCol.NAME: pl.Utf8,
    SiennaReserveCol.AVAILABLE: pl.Boolean,
    SiennaReserveCol.TIME_FRAME: pl.Float64,
    SiennaReserveCol.REQUIREMENT: pl.Float64,
    SiennaReserveCol.SUSTAINED_TIME: pl.Float64,
    SiennaReserveCol.MAX_OUTPUT_FRACTION: pl.Float64,
    SiennaReserveCol.MAX_PARTICIPATION_FACTOR: pl.Float64,
    SiennaReserveCol.DEPLOYED_FRACTION: pl.Float64,
}

ONLINE_RESERVE_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    **OFFLINE_RESERVE_DESTINATION_SCHEMA,
    SiennaReserveCol.RESERVE_DIRECTION: pl.Utf8,
}

SERVICE_ASSOCIATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaServiceAssociationCol.SERVICE_ID: pl.Int64,
    SiennaServiceAssociationCol.ENTITY_ID: pl.Int64,
}

LOAD_ZONES_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaLoadZoneCol.ID: pl.Int64,
    SiennaLoadZoneCol.NAME: pl.Utf8,
    SiennaLoadZoneCol.PEAK_ACTIVE_POWER: pl.Float64,
    SiennaLoadZoneCol.PEAK_REACTIVE_POWER: pl.Float64,
    SiennaLoadZoneCol.BASE_POWER: pl.Float64,
    SiennaLoadZoneCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
}

FORCED_OUTAGES_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaForcedOutageCol.ID: pl.Int64,
    SiennaForcedOutageCol.MEAN_TIME_TO_RECOVERY: pl.Float64,
    SiennaForcedOutageCol.OUTAGE_TRANSITION_PROBABILITY: pl.Float64,
    SiennaForcedOutageCol.MONITORED_COMPONENTS: pl.List(pl.Int64),
    SiennaForcedOutageCol.IDENTIFIER: pl.Utf8,
}

ATTRIBUTE_ASSOCIATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaAttributeAssociationCol.COMPONENT_ID: pl.Int64,
    SiennaAttributeAssociationCol.COMPONENT_TYPE: pl.Utf8,
    SiennaAttributeAssociationCol.ATTRIBUTE_ID: pl.Int64,
    SiennaAttributeAssociationCol.ATTRIBUTE_TYPE: pl.Utf8,
}

# The portfolio keeps its own association table, so the system lists take keys of their own.
SYSTEM_ATTRIBUTES_TABLE = "system_supplemental_attributes"
SYSTEM_ATTRIBUTE_ASSOCIATIONS_TABLE = "system_supplemental_attribute_associations"

LOADS_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaLoadCol.ID: pl.Int64,
    SiennaLoadCol.NAME: pl.Utf8,
    SiennaLoadCol.AVAILABLE: pl.Boolean,
    SiennaLoadCol.BUS_NAME: pl.Utf8,
    SiennaLoadCol.ACTIVE_POWER: pl.Float64,
    SiennaLoadCol.REACTIVE_POWER: pl.Float64,
    SiennaLoadCol.BASE_POWER: pl.Float64,
    SiennaLoadCol.MAX_ACTIVE_POWER: pl.Float64,
    SiennaLoadCol.MAX_REACTIVE_POWER: pl.Float64,
    SiennaLoadCol.CONFORMITY: LOAD_CONFORMITY_DTYPE,
    SiennaLoadCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
}

_SIENNA_COMPONENT_DTYPE: pl.DataType = pl.Enum([c.value for c in SiennaComponent])

TIME_SERIES_ASSOCIATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaTimeSeriesAssociationCol.INITIAL_TIMESTAMP: pl.Utf8,
    SiennaTimeSeriesAssociationCol.RESOLUTION: pl.Utf8,
    SiennaTimeSeriesAssociationCol.LENGTH: pl.Int64,
    SiennaTimeSeriesAssociationCol.NAME: pl.Utf8,
    SiennaTimeSeriesAssociationCol.OWNER_ID: pl.Int64,
    SiennaTimeSeriesAssociationCol.OWNER_TYPE: _SIENNA_COMPONENT_DTYPE,
    SiennaTimeSeriesAssociationCol.COMPONENT_NAME: pl.Utf8,
    SiennaTimeSeriesAssociationCol.SOURCE_TABLE: pl.Utf8,
    SiennaTimeSeriesAssociationCol.SOURCE_ATTRIBUTE: pl.Utf8,
    SiennaTimeSeriesAssociationCol.SCALING_FACTOR: pl.Float64,
    SiennaTimeSeriesAssociationCol.UNIT_SYSTEM: pl.Utf8,
    SiennaTimeSeriesAssociationCol.UNITS: pl.Utf8,
    SiennaTimeSeriesAssociationCol.QUANTITY_KIND: pl.Utf8,
}

TIME_SERIES_METADATA_SCHEMA = TIME_SERIES_ASSOCIATION_SCHEMA  # backwards-compat alias

# ThermalStandard struct dtypes — built bottom-up
ACTIVE_POWER_LIMITS_DTYPE: pl.DataType = pl.Struct({"min": pl.Float64, "max": pl.Float64})
REACTIVE_POWER_LIMITS_DTYPE: pl.DataType = pl.Struct({"min": pl.Float64, "max": pl.Float64})
RAMP_LIMITS_DTYPE: pl.DataType = pl.Struct({"up": pl.Float64, "down": pl.Float64})
TIME_LIMITS_DTYPE: pl.DataType = pl.Struct({"up": pl.Float64, "down": pl.Float64})

# Private enum dtypes used only within the nested cost struct hierarchy
FUNCTION_TYPE_DTYPE: pl.DataType = pl.Enum([f.value for f in SiennaFunctionType])
CURVE_TYPE_DTYPE: pl.DataType = pl.Enum([c.value for c in SiennaCurveType])
VARIABLECOST_TYPE_DTYPE: pl.DataType = pl.Enum([c.value for c in SiennaVariableCostType])
COST_TYPE_DTYPE: pl.DataType = pl.Enum([c.value for c in SiennaCostType])
OPERATIONAL_STATE_DTYPE: pl.DataType = pl.Enum([state.value for state in OperationalStates])

LINEAR_FUNC_DTYPE: pl.DataType = pl.Struct(
    {
        "function_type": FUNCTION_TYPE_DTYPE,
        "proportional_term": pl.Float64,
        "constant_term": pl.Float64,
    }
)
IO_CURVE_DTYPE: pl.DataType = pl.Struct(
    {
        "curve_type": CURVE_TYPE_DTYPE,
        "function_data": LINEAR_FUNC_DTYPE,
        "input_at_zero": pl.Float64,
    }
)
LOSS_CURVE_DTYPE: pl.DataType = pl.Struct(
    {
        SiennaStructField.POWER_UNITS: UNIT_SYSTEM_DTYPE,
        SiennaStructField.VALUE_CURVE: IO_CURVE_DTYPE,
    }
)
COST_CURVE_DTYPE: pl.DataType = pl.Struct(
    {
        "variable_cost_type": VARIABLECOST_TYPE_DTYPE,
        "power_units": UNIT_SYSTEM_DTYPE,
        "value_curve": IO_CURVE_DTYPE,
        "vom_cost": IO_CURVE_DTYPE,
    }
)
THERMAL_GENERATION_COST_DTYPE: pl.DataType = pl.Struct(
    {
        "cost_type": COST_TYPE_DTYPE,
        "fixed": pl.Float64,
        "shut_down": pl.Float64,
        "start_up": pl.Float64,
        SiennaStructField.VARIABLE_OPERATION_COST: COST_CURVE_DTYPE,
    }
)

THERMAL_GENERATORS_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaThermalGeneratorCol.ID: pl.Int64,
    SiennaThermalGeneratorCol.NAME: pl.Utf8,
    SiennaThermalGeneratorCol.AVAILABLE: pl.Boolean,
    SiennaThermalGeneratorCol.STATUS: OPERATIONAL_STATE_DTYPE,
    SiennaThermalGeneratorCol.BUS_NAME: pl.Utf8,
    SiennaThermalGeneratorCol.ACTIVE_POWER: pl.Float64,
    SiennaThermalGeneratorCol.REACTIVE_POWER: pl.Float64,
    SiennaThermalGeneratorCol.RATING: pl.Float64,
    SiennaThermalGeneratorCol.ACTIVE_POWER_LIMITS: ACTIVE_POWER_LIMITS_DTYPE,
    SiennaThermalGeneratorCol.REACTIVE_POWER_LIMITS: REACTIVE_POWER_LIMITS_DTYPE,
    SiennaThermalGeneratorCol.RAMP_LIMITS: RAMP_LIMITS_DTYPE,
    SiennaThermalGeneratorCol.OPERATION_COST: THERMAL_GENERATION_COST_DTYPE,
    SiennaThermalGeneratorCol.BASE_POWER: pl.Float64,
    SiennaThermalGeneratorCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
    SiennaThermalGeneratorCol.PRIME_MOVER_TYPE: PRIME_MOVERS_DTYPE,
    SiennaThermalGeneratorCol.FUEL: THERMAL_FUELS_DTYPE,
    SiennaThermalGeneratorCol.TIME_LIMITS: TIME_LIMITS_DTYPE,
    SiennaThermalGeneratorCol.TIME_AT_STATUS: pl.Float64,
}

LOAD_COST_DTYPE: pl.DataType = pl.Struct(
    {
        "cost_type": COST_TYPE_DTYPE,
        "fixed": pl.Float64,
        SiennaStructField.VARIABLE_OPERATION_COST: COST_CURVE_DTYPE,
    }
)

# A PowerLoad plus the one field that makes it interruptible.
INTERRUPTIBLE_LOADS_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    **LOADS_DESTINATION_SCHEMA,
    SiennaLoadCol.OPERATION_COST: LOAD_COST_DTYPE,
}

RENEWABLE_GENERATION_COST_DTYPE: pl.DataType = pl.Struct(
    {
        "cost_type": COST_TYPE_DTYPE,
        SiennaStructField.VARIABLE_OPERATION_COST: COST_CURVE_DTYPE,
        "fixed": pl.Float64,
    }
)

RENEWABLE_DISPATCH_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaRenewableGeneratorCol.ID: pl.Int64,
    SiennaRenewableGeneratorCol.NAME: pl.Utf8,
    SiennaRenewableGeneratorCol.AVAILABLE: pl.Boolean,
    SiennaRenewableGeneratorCol.BUS_NAME: pl.Utf8,
    SiennaRenewableGeneratorCol.ACTIVE_POWER: pl.Float64,
    SiennaRenewableGeneratorCol.REACTIVE_POWER: pl.Float64,
    SiennaRenewableGeneratorCol.RATING: pl.Float64,
    SiennaRenewableGeneratorCol.PRIME_MOVER_TYPE: PRIME_MOVERS_DTYPE,
    SiennaRenewableGeneratorCol.REACTIVE_POWER_LIMITS: REACTIVE_POWER_LIMITS_DTYPE,
    SiennaRenewableGeneratorCol.POWER_FACTOR: pl.Float64,
    SiennaRenewableGeneratorCol.OPERATION_COST: RENEWABLE_GENERATION_COST_DTYPE,
    SiennaRenewableGeneratorCol.BASE_POWER: pl.Float64,
    SiennaRenewableGeneratorCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
}

HYDRO_GENERATION_COST_DTYPE: pl.DataType = pl.Struct(
    {
        "cost_type": COST_TYPE_DTYPE,
        SiennaStructField.VARIABLE_OPERATION_COST: COST_CURVE_DTYPE,
        "fixed": pl.Float64,
    }
)

# Only HydroDispatch's required fields are emitted; ramp_limits, time_limits, status,
# time_at_status, and reactive_power_limits have no PyPSA StorageUnit source and are omitted.
HYDRO_DISPATCH_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaHydroGeneratorCol.ID: pl.Int64,
    SiennaHydroGeneratorCol.NAME: pl.Utf8,
    SiennaHydroGeneratorCol.AVAILABLE: pl.Boolean,
    SiennaHydroGeneratorCol.BUS_NAME: pl.Utf8,
    SiennaHydroGeneratorCol.ACTIVE_POWER: pl.Float64,
    SiennaHydroGeneratorCol.REACTIVE_POWER: pl.Float64,
    SiennaHydroGeneratorCol.RATING: pl.Float64,
    SiennaHydroGeneratorCol.PRIME_MOVER_TYPE: PRIME_MOVERS_DTYPE,
    SiennaHydroGeneratorCol.ACTIVE_POWER_LIMITS: ACTIVE_POWER_LIMITS_DTYPE,
    SiennaHydroGeneratorCol.BASE_POWER: pl.Float64,
    SiennaHydroGeneratorCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
    SiennaHydroGeneratorCol.OPERATION_COST: HYDRO_GENERATION_COST_DTYPE,
}

# A HydroTurbine states every field a HydroDispatch states, and the energy its water gives.
HYDRO_TURBINE_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    **HYDRO_DISPATCH_DESTINATION_SCHEMA,
    SiennaHydroTurbineCol.CONVERSION_FACTOR: pl.Float64,
}

HYDRO_RESERVOIR_COST_DTYPE: pl.DataType = pl.Struct(
    {
        SiennaStructField.COST_TYPE: COST_TYPE_DTYPE,
        SiennaStructField.LEVEL_SHORTAGE_COST: pl.Float64,
        SiennaStructField.LEVEL_SURPLUS_COST: pl.Float64,
        SiennaStructField.SPILLAGE_COST: pl.Float64,
    }
)

HYDRO_RESERVOIR_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaHydroReservoirCol.ID: pl.Int64,
    SiennaHydroReservoirCol.NAME: pl.Utf8,
    SiennaHydroReservoirCol.AVAILABLE: pl.Boolean,
    SiennaHydroReservoirCol.STORAGE_LEVEL_LIMITS: MIN_MAX_DTYPE,
    SiennaHydroReservoirCol.INITIAL_LEVEL: pl.Float64,
    SiennaHydroReservoirCol.INFLOW: pl.Float64,
    SiennaHydroReservoirCol.OUTFLOW: pl.Float64,
    SiennaHydroReservoirCol.INTAKE_ELEVATION: pl.Float64,
    SiennaHydroReservoirCol.HEAD_TO_VOLUME_FACTOR: LINEAR_FUNC_DTYPE,
    SiennaHydroReservoirCol.UPSTREAM_TURBINES: pl.List(pl.Int64),
    SiennaHydroReservoirCol.DOWNSTREAM_TURBINES: pl.List(pl.Int64),
    SiennaHydroReservoirCol.UPSTREAM_RESERVOIRS: pl.List(pl.Int64),
    SiennaHydroReservoirCol.OPERATION_COST: HYDRO_RESERVOIR_COST_DTYPE,
    SiennaHydroReservoirCol.LEVEL_DATA_TYPE: pl.Utf8,
}

# EnergyReservoirStorage (PHS) dtypes and schema.
EFFICIENCY_DTYPE: pl.DataType = pl.Struct(
    {SiennaStructField.IN: pl.Float64, SiennaStructField.OUT: pl.Float64}
)
STORAGE_COST_DTYPE: pl.DataType = pl.Struct(
    {
        "cost_type": COST_TYPE_DTYPE,
        "charge_variable_cost": COST_CURVE_DTYPE,
        "discharge_variable_cost": COST_CURVE_DTYPE,
        "fixed": pl.Float64,
        "start_up": pl.Float64,
        "shut_down": pl.Float64,
        "energy_shortage_cost": pl.Float64,
        "energy_surplus_cost": pl.Float64,
    }
)

# Symmetric shortage/surplus penalty that makes storage_target a hard end-of-horizon
# constraint when a PHS unit is cyclic; 0 otherwise.
CYCLIC_ENERGY_PENALTY: float = 1_000_000.0
# EnergyReservoirStorage.cycle_limits; unused because storage_target covers the cyclic boundary.
DEFAULT_CYCLE_LIMITS: int = 10000

ENERGY_RESERVOIR_STORAGE_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaEnergyReservoirStorageCol.ID: pl.Int64,
    SiennaEnergyReservoirStorageCol.NAME: pl.Utf8,
    SiennaEnergyReservoirStorageCol.AVAILABLE: pl.Boolean,
    SiennaEnergyReservoirStorageCol.BUS_NAME: pl.Utf8,
    SiennaEnergyReservoirStorageCol.PRIME_MOVER_TYPE: PRIME_MOVERS_DTYPE,
    SiennaEnergyReservoirStorageCol.STORAGE_TECHNOLOGY_TYPE: pl.Utf8,
    SiennaEnergyReservoirStorageCol.STORAGE_CAPACITY: pl.Float64,
    SiennaEnergyReservoirStorageCol.STORAGE_LEVEL_LIMITS: MIN_MAX_DTYPE,
    SiennaEnergyReservoirStorageCol.INITIAL_STORAGE_CAPACITY_LEVEL: pl.Float64,
    SiennaEnergyReservoirStorageCol.RATING: pl.Float64,
    SiennaEnergyReservoirStorageCol.ACTIVE_POWER: pl.Float64,
    SiennaEnergyReservoirStorageCol.INPUT_ACTIVE_POWER_LIMITS: MIN_MAX_DTYPE,
    SiennaEnergyReservoirStorageCol.OUTPUT_ACTIVE_POWER_LIMITS: MIN_MAX_DTYPE,
    SiennaEnergyReservoirStorageCol.EFFICIENCY: EFFICIENCY_DTYPE,
    SiennaEnergyReservoirStorageCol.REACTIVE_POWER: pl.Float64,
    SiennaEnergyReservoirStorageCol.BASE_POWER: pl.Float64,
    SiennaEnergyReservoirStorageCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
    SiennaEnergyReservoirStorageCol.OPERATION_COST: STORAGE_COST_DTYPE,
    SiennaEnergyReservoirStorageCol.CONVERSION_FACTOR: pl.Float64,
    SiennaEnergyReservoirStorageCol.STORAGE_TARGET: pl.Float64,
    SiennaEnergyReservoirStorageCol.CYCLE_LIMITS: pl.Int64,
}

# RenewableNonDispatch is the must-take variant: no operation_cost, no reactive_power_limits.
RENEWABLE_NON_DISPATCH_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaRenewableGeneratorCol.ID: pl.Int64,
    SiennaRenewableGeneratorCol.NAME: pl.Utf8,
    SiennaRenewableGeneratorCol.AVAILABLE: pl.Boolean,
    SiennaRenewableGeneratorCol.BUS_NAME: pl.Utf8,
    SiennaRenewableGeneratorCol.ACTIVE_POWER: pl.Float64,
    SiennaRenewableGeneratorCol.REACTIVE_POWER: pl.Float64,
    SiennaRenewableGeneratorCol.RATING: pl.Float64,
    SiennaRenewableGeneratorCol.PRIME_MOVER_TYPE: PRIME_MOVERS_DTYPE,
    SiennaRenewableGeneratorCol.POWER_FACTOR: pl.Float64,
    SiennaRenewableGeneratorCol.BASE_POWER: pl.Float64,
    SiennaRenewableGeneratorCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
}

HVDC_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaLinkCol.ID: pl.Int64,
    SiennaLinkCol.NAME: pl.Utf8,
    SiennaLinkCol.AVAILABLE: pl.Boolean,
    SiennaLinkCol.ACTIVE_POWER_FLOW: pl.Float64,
    # Endpoint names; the sink resolves these to the shared Arc and drops them.
    SiennaLinkCol.BUS0: pl.Utf8,
    SiennaLinkCol.BUS1: pl.Utf8,
    SiennaLinkCol.RATING: pl.Float64,
    SiennaLinkCol.OPERATIONAL_FLOW_LIMIT: OPERATIONAL_FLOW_LIMIT_DTYPE,
    SiennaLinkCol.REACTIVE_POWER_LIMITS_FROM: MIN_MAX_DTYPE,
    SiennaLinkCol.REACTIVE_POWER_LIMITS_TO: MIN_MAX_DTYPE,
    SiennaLinkCol.LOSS: LOSS_CURVE_DTYPE,
    SiennaLinkCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
    SiennaLinkCol.BASE_POWER: pl.Float64,
}

TWO_WINDING_TRANSFORMERS_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaTwoWindingTransformerCol.ID: pl.Int64,
    SiennaTwoWindingTransformerCol.NAME: pl.Utf8,
    SiennaTwoWindingTransformerCol.CIRCUIT: pl.Int64,
}

TRANSFORMER_CIRCUITS_DESTINATION_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaTransformerCircuitCol.ID: pl.Int64,
    SiennaTransformerCircuitCol.AVAILABLE: pl.Boolean,
    # Endpoint names; the sink resolves these to the shared Arc and drops them.
    SiennaTransformerCircuitCol.BUS0: pl.Utf8,
    SiennaTransformerCircuitCol.BUS1: pl.Utf8,
    SiennaTransformerCircuitCol.R: pl.Float64,
    SiennaTransformerCircuitCol.X: pl.Float64,
    SiennaTransformerCircuitCol.TAP: pl.Float64,
    SiennaTransformerCircuitCol.RATING: pl.Float64,
    SiennaTransformerCircuitCol.POWER_UNITS: UNIT_SYSTEM_DTYPE,
    SiennaTransformerCircuitCol.BASE_POWER: pl.Float64,
    SiennaTransformerCircuitCol.BASE_VOLTAGE_PRIMARY: pl.Float64,
    SiennaTransformerCircuitCol.BASE_VOLTAGE_SECONDARY: pl.Float64,
}


SIENNA_SOURCE_AREAS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaAreaCol.ID: pl.Int64,
    SiennaAreaCol.NAME: pl.Utf8,
}
"""An Area as a reverse pipeline stages it: the id a portfolio names it by, and its name."""

SIENNA_SOURCE_OTHER_COMPONENTS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaGeneratorCol.SIENNA_TYPE: pl.Utf8,
    SIENNA_ID_COLUMN: pl.Int64,
    SIENNA_NAME_COLUMN: pl.Utf8,
}
"""A component of a type that no other reverse table holds: its type, its id and its name."""

SIENNA_SOURCE_SERVICE_MEMBERS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaStagedAssociationCol.SERVICE_TYPE: pl.Utf8,
    SiennaStagedAssociationCol.SERVICE_NAME: pl.Utf8,
    SiennaStagedAssociationCol.COMPONENT_TYPE: pl.Utf8,
    SiennaStagedAssociationCol.COMPONENT_NAME: pl.Utf8,
}
"""A service association as a reverse pipeline stages it: the service and its member, by name."""

SIENNA_SOURCE_ATTRIBUTE_OWNERS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    SiennaStagedAssociationCol.ATTRIBUTE_TYPE: pl.Utf8,
    SiennaStagedAssociationCol.COMPONENT_TYPE: pl.Utf8,
    SiennaStagedAssociationCol.COMPONENT_NAME: pl.Utf8,
}
"""A supplemental attribute association as a reverse pipeline stages it, by component name."""
