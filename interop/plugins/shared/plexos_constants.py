"""PLEXOS vocabulary shared across pipelines reading PLEXOS models.

Class, collection, column, and property names are PLEXOS's own and are kept verbatim:
they are the keys ``stage_plexos_xml`` writes into ``State.source_topology`` and the
values it writes into the resolved ``memberships`` and ``properties`` tables. This is
the single home for that contract, so the source imports these names rather than
declaring its own.
"""

from __future__ import annotations

from enum import StrEnum


class PlexosClass(StrEnum):
    """PLEXOS class names, the keys of ``State.source_topology``.

    One frame per class, one row per object of that class.
    """

    NODE = "Node"
    REGION = "Region"
    ZONE = "Zone"
    LOAD = "Load"
    LINE = "Line"
    TRANSFORMER = "Transformer"
    INTERFACE = "Interface"
    GENERATOR = "Generator"
    BATTERY = "Battery"
    STORAGE = "Storage"
    WATERWAY = "Waterway"
    FUEL = "Fuel"
    EMISSION = "Emission"
    RESERVE = "Reserve"
    MARKET = "Market"
    CONSTRAINT = "Constraint"
    DECISION_VARIABLE = "Decision Variable"
    DATA_FILE = "Data File"
    TIMESLICE = "Timeslice"
    MODEL = "Model"
    SCENARIO = "Scenario"
    VARIABLE = "Variable"
    # The class of the one object that every top-level membership hangs from.
    SYSTEM = "System"


class PlexosResolvedTable:
    """Keys of the long tables ``stage_plexos_xml`` resolves from the raw ``t_*`` tables."""

    MEMBERSHIPS = "memberships"
    PROPERTIES = "properties"
    DATED_PROPERTIES = "dated_properties"


class PlexosObjectCol:
    """Columns present on every per-class object frame in ``State.source_topology``.

    The frame carries the raw ``t_object`` tags; ``category`` is the category name the
    source resolves from ``category_id`` so a mapping can read it without the ``t_category``
    table.
    """

    NAME = "name"
    CATEGORY = "category"


class PlexosMembershipCol:
    """Columns of the resolved ``memberships`` table: one row per parent-child relationship."""

    MEMBERSHIP_ID = "membership_id"
    PARENT_CLASS = "parent_class"
    PARENT_OBJECT = "parent_object"
    COLLECTION = "collection"
    CHILD_CLASS = "child_class"
    CHILD_OBJECT = "child_object"


class PlexosPropertyCol:
    """Columns of the resolved ``properties`` table.

    One row per (membership, property, band) winner after Scenario overlays are
    applied, so a step reads already-resolved values and never sees the losing rows.
    ``band`` discriminates the rows of a banded property, such as the segments of a
    heat-rate curve, and is the value each mapping selects or aggregates over.
    ``value`` is null where the property is file-backed; ``data_file`` then holds the
    CSV path and the values live in ``State.source_time_series``. ``unit`` is the unit
    the model stated, which the value has already been converted out of where interop
    reads that property in one of its own (see ``plexos_units``).
    """

    PARENT_CLASS = "parent_class"
    PARENT_OBJECT = "parent_object"
    COLLECTION = "collection"
    CHILD_CLASS = "child_class"
    CHILD_OBJECT = "child_object"
    PROPERTY = "property"
    BAND = "band"
    VALUE = "value"
    UNIT = "unit"
    DATA_FILE = "data_file"
    SCALING = "scaling"
    # The name a data file gives this value's rows: the Variable it reads through, else the object.
    ROW_NAME = "row_name"
    # The Variable whose profile escalates a value that a data file states, else null.
    ESCALATOR = "escalator"


class PlexosDatedPropertyCol(PlexosPropertyCol):
    """Columns of the resolved ``dated_properties`` table.

    The ``properties`` columns, plus the dates the value on the row applies between. Every
    row of a property the model dates is here, whether or not the window being translated
    covers its band, so a mapping reading a schedule sees the years the model states rather
    than one value.
    """

    DATE_FROM = "date_from"
    DATE_TO = "date_to"


# The columns of each resolved table, so a table that staged no row still states them. A step
# that reads a column must find it, rather than fail on a table of no columns.
MEMBERSHIP_COLUMNS: tuple[str, ...] = (
    PlexosMembershipCol.MEMBERSHIP_ID,
    PlexosMembershipCol.PARENT_CLASS,
    PlexosMembershipCol.PARENT_OBJECT,
    PlexosMembershipCol.COLLECTION,
    PlexosMembershipCol.CHILD_CLASS,
    PlexosMembershipCol.CHILD_OBJECT,
)

PROPERTY_COLUMNS: tuple[str, ...] = (
    PlexosPropertyCol.PARENT_CLASS,
    PlexosPropertyCol.PARENT_OBJECT,
    PlexosPropertyCol.COLLECTION,
    PlexosPropertyCol.CHILD_CLASS,
    PlexosPropertyCol.CHILD_OBJECT,
    PlexosPropertyCol.PROPERTY,
    PlexosPropertyCol.BAND,
    PlexosPropertyCol.VALUE,
    PlexosPropertyCol.UNIT,
    PlexosPropertyCol.DATA_FILE,
    PlexosPropertyCol.SCALING,
    PlexosPropertyCol.ROW_NAME,
    PlexosPropertyCol.ESCALATOR,
)

DATED_PROPERTY_COLUMNS: tuple[str, ...] = (
    *PROPERTY_COLUMNS,
    PlexosDatedPropertyCol.DATE_FROM,
    PlexosDatedPropertyCol.DATE_TO,
)


class PlexosCsvCol:
    """Headers of a PLEXOS data file, in the spelling that the source reads them in.

    PLEXOS reads a header without letter case, so the source normalises each header that it
    knows to this spelling before it reads the file.
    """

    NAME = "Name"
    YEAR = "Year"
    MONTH = "Month"
    DAY = "Day"
    PERIOD = "Period"
    VALUE = "Value"
    DATETIME = "DateTime"
    PATTERN = "Pattern"


class PlexosCollection(StrEnum):
    """PLEXOS collection names, the relationship kind on a ``memberships`` row.

    A collection names the role the child plays for the parent, so the same pair of
    classes can be related more than once (a pumped-storage generator has both a
    ``Head Storage`` and a ``Tail Storage``). As with ``PlexosProperty``, the set here
    covers the relationships the mapping document names, not only those read today.
    """

    NODES = "Nodes"
    REGIONS = "Regions"
    # A Node's membership to its containing Region uses the singular collection name.
    REGION = "Region"
    # A Load object's membership to its Node uses the singular collection name too.
    NODE = "Node"
    ZONES = "Zones"
    # A Node names the Zone it sits in through the singular collection.
    ZONE = "Zone"
    GENERATORS = "Generators"
    FUELS = "Fuels"
    START_FUELS = "Start Fuels"
    EMISSIONS = "Emissions"
    NODE_FROM = "Node From"
    NODE_TO = "Node To"
    HEAD_STORAGE = "Head Storage"
    TAIL_STORAGE = "Tail Storage"
    STORAGE_FROM = "Storage From"
    STORAGE_TO = "Storage To"
    LINES = "Lines"
    BATTERIES = "Batteries"
    STORAGES = "Storages"
    MARKETS = "Markets"
    DATA_FILES = "Data Files"


class PlexosProperty(StrEnum):
    """PLEXOS property names the PyPSA mappings read, or are documented to read.

    PLEXOS defines far more properties per class than these. The set here is the one the
    PLEXOS -> PyPSA mapping document names, so a component mapping finds its properties
    already spelled; only some of them have a mapping reading them today.
    """

    # Node
    VOLTAGE = "Voltage"
    IS_SLACK_BUS = "Is Slack Bus"
    # Region
    LOAD = "Load"
    VOLL = "VoLL"
    PRICE_OF_DUMP_ENERGY = "Price of Dump Energy"
    # Generator
    MAX_CAPACITY = "Max Capacity"
    UNITS = "Units"
    UNITS_OUT = "Units Out"
    MIN_STABLE_LEVEL = "Min Stable Level"
    MIN_STABLE_FACTOR = "Min Stable Factor"
    MIN_PUMP_LOAD = "Min Pump Load"
    LOAD_POINT = "Load Point"
    RATING = "Rating"
    RATING_FACTOR = "Rating Factor"
    OUTAGE_FACTOR = "Outage Factor"
    OUTAGE_RATING = "Outage Rating"
    FORCED_OUTAGE_RATE = "Forced Outage Rate"
    MEAN_TIME_TO_REPAIR = "Mean Time to Repair"
    HEAT_RATE = "Heat Rate"
    HEAT_RATE_BASE = "Heat Rate Base"
    HEAT_RATE_INCR = "Heat Rate Incr"
    VOM_CHARGE = "VO&M Charge"
    START_COST = "Start Cost"
    OFFTAKE_AT_START = "Offtake at Start"
    MAX_RAMP_UP = "Max Ramp Up"
    MAX_RAMP_DOWN = "Max Ramp Down"
    MIN_UP_TIME = "Min Up Time"
    MIN_DOWN_TIME = "Min Down Time"
    PUMP_EFFICIENCY = "Pump Efficiency"
    PUMP_LOAD = "Pump Load"
    # Expansion, which a Generator and a Battery state alike
    BUILD_COST = "Build Cost"
    MAX_UNITS_BUILT = "Max Units Built"
    WACC = "WACC"
    ECONOMIC_LIFE = "Economic Life"
    TECHNICAL_LIFE = "Technical Life"
    FOM_CHARGE = "FO&M Charge"
    # Battery
    CAPACITY = "Capacity"
    MAX_POWER = "Max Power"
    CHARGE_EFFICIENCY = "Charge Efficiency"
    DISCHARGE_EFFICIENCY = "Discharge Efficiency"
    INITIAL_SOC = "Initial SoC"
    MIN_SOC = "Min SoC"
    MAX_SOC = "Max SoC"
    DURATION = "Duration"
    # Storage (hydro reservoir)
    MAX_VOLUME = "Max Volume"
    MIN_VOLUME = "Min Volume"
    INITIAL_VOLUME = "Initial Volume"
    NATURAL_INFLOW = "Natural Inflow"
    END_EFFECTS_METHOD = "End Effects Method"
    # Line
    MAX_FLOW = "Max Flow"
    MIN_FLOW = "Min Flow"
    MAX_RATING = "Max Rating"
    ENFORCE_LIMITS = "Enforce Limits"
    RESISTANCE = "Resistance"
    REACTANCE = "Reactance"
    SUSCEPTANCE = "Susceptance"
    LENGTH = "Length"
    CIRCUITS = "Circuits"
    WHEELING_CHARGE = "Wheeling Charge"
    WHEELING_CHARGE_BACK = "Wheeling Charge Back"
    # Reserve
    MIN_PROVISION = "Min Provision"
    VALUE_OF_RESERVE_SHORTAGE = "VoRS"
    MUTUALLY_EXCLUSIVE = "Mutually Exclusive"
    RESERVE_TYPE = "Type"
    IS_ENABLED = "Is Enabled"
    # Fuel / Emission
    PRICE = "Price"
    PRODUCTION_RATE = "Production Rate"
    # Constraint
    SENSE = "Sense"
    RHS = "RHS"
    RHS_HOUR = "RHS Hour"
    RHS_DAY = "RHS Day"
    RHS_WEEK = "RHS Week"
    RHS_MONTH = "RHS Month"
    RHS_YEAR = "RHS Year"
    INCLUDE = "Include"
    # Data File, Variable
    FILENAME = "Filename"
    PROFILE = "Profile"
    EFFICIENCY_INCR = "Efficiency Incr"
    INCLUDE_IN_LT_PLAN = "Include in LT Plan"


# The heat rates that drive marginal cost, in the order the translation reads them. A
# generator that states the first of them prices on that one, whatever the next one says.
HEAT_RATE_PROPERTIES: tuple[str, ...] = (
    PlexosProperty.HEAT_RATE_INCR,
    PlexosProperty.HEAT_RATE,
)


def is_plexos_true(value: float) -> bool:
    """PLEXOS marks a boolean property with 0 for false and any other value for true."""
    return value != 0.0
