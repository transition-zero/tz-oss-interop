"""The columns of the lines table, which every Sienna branch type fills.

A `Line` states its rating as a share of its own base power and carries that rating each way.
A `TwoTerminalGenericHVDCLine` bounds each direction on its own, through its ratings and its
operational flow limit, and it states them in megawatts or as a share of its own base power,
whichever its `power_units` names. Both fill the columns below, so every step after the two
routes reads these columns alone.
"""

from __future__ import annotations

import polars as pl

from interop.plugins.shared.constants import EXTENSIONS_PREFIX
from interop.plugins.shared.osemosys_canonical.constants import REGION, TECHNOLOGY
from interop.plugins.shared.sienna_constants import (
    OperationalFlowLimitField,
    SiennaLinkCol,
    SiennaStructField,
)

# The region and the fuel of each end of the line, under names that no Sienna field has.
SOURCE_REGION = "source_region"
SOURCE_FUEL = "source_fuel"
DESTINATION_REGION = "destination_region"
DESTINATION_FUEL = "destination_fuel"
# MW. What the line carries from its first bus to its second, and what it carries back.
FORWARD_MW = "forward_mw"
REVERSE_MW = "reverse_mw"
# Per unit. The share of what the line takes in that reaches the other end.
EFFICIENCY = "efficiency"
# MW. A loss that does not scale with the flow, which OSeMOSYS has no home for.
CONSTANT_LOSS_MW = "constant_loss_mw"
# Per unit of a whole year. The share of its capacity that the record lets the line use.
AVAILABILITY = "availability"
# $/MWh. What one MWh that the line sends costs, where the record states a cost.
MARGINAL_COST_MWH = "marginal_cost_mwh"
# Whether the record states that the rating of the line never binds.
IS_STAND_IN = "is_stand_in"
# How many operating modes of its own the record of the line states.
MODE_COUNT = "mode_count"
# The operating mode of each direction that the line can carry.
FORWARD_MODE = "forward_mode"
REVERSE_MODE = "reverse_mode"
# The Sienna type that an event names as the source of the technology.
SOURCE_COMPONENT = "source_component"
# Whether the rating of the component is a share of its base power.
WANTS_COMPONENT_BASE = "wants_component_base"
# The power basis that the component states, which fixes what its rating means.
POWER_BASIS = "power_basis"

# The fields that an event names as the source of a value of the line.
FORWARD_LIMIT_ATTRIBUTE = (
    f"{SiennaLinkCol.OPERATIONAL_FLOW_LIMIT}.{OperationalFlowLimitField.FROM_TO_MAX}"
)
REVERSE_LIMIT_ATTRIBUTE = (
    f"{SiennaLinkCol.OPERATIONAL_FLOW_LIMIT}.{OperationalFlowLimitField.TO_FROM_MAX}"
)
LOSS_ATTRIBUTE = (
    f"{SiennaLinkCol.LOSS}.{SiennaStructField.VALUE_CURVE}."
    f"{SiennaStructField.FUNCTION_DATA}.{SiennaStructField.PROPORTIONAL_TERM}"
)
CONSTANT_LOSS_ATTRIBUTE = (
    f"{SiennaLinkCol.LOSS}.{SiennaStructField.VALUE_CURVE}."
    f"{SiennaStructField.FUNCTION_DATA}.{SiennaStructField.CONSTANT_TERM}"
)
RATING_ATTRIBUTE = SiennaLinkCol.RATING
RECORD_AVAILABILITY_ATTRIBUTE = f"{EXTENSIONS_PREFIX}p_max_pu"
RECORD_COST_ATTRIBUTE = f"{EXTENSIONS_PREFIX}marginal_cost"
RECORD_STAND_IN_ATTRIBUTE = f"{EXTENSIONS_PREFIX}has_stand_in_limit"
RECORD_MODES_ATTRIBUTE = f"{EXTENSIONS_PREFIX}operating_modes"
RECORD_SHARE_ATTRIBUTE = f"{EXTENSIONS_PREFIX}p_max_pu_series"

# The record fields that a line takes from the sidecar.
LINE_MAPPED_FIELDS = (
    "p_max_pu",
    "marginal_cost",
    "has_stand_in_limit",
    "p_max_pu_series",
    "operating_modes",
)

# What a warning of the line group counts.
LINE_COUNTED_NOUN = "line(s)"

LINES_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    TECHNOLOGY: pl.Utf8,
    REGION: pl.Utf8,
    SOURCE_REGION: pl.Utf8,
    SOURCE_FUEL: pl.Utf8,
    DESTINATION_REGION: pl.Utf8,
    DESTINATION_FUEL: pl.Utf8,
    FORWARD_MW: pl.Float64,
    REVERSE_MW: pl.Float64,
    EFFICIENCY: pl.Float64,
    CONSTANT_LOSS_MW: pl.Float64,
    AVAILABILITY: pl.Float64,
    MARGINAL_COST_MWH: pl.Float64,
    IS_STAND_IN: pl.Boolean,
    MODE_COUNT: pl.Int64,
    FORWARD_MODE: pl.Utf8,
    REVERSE_MODE: pl.Utf8,
    SOURCE_COMPONENT: pl.Utf8,
    WANTS_COMPONENT_BASE: pl.Boolean,
    POWER_BASIS: pl.Utf8,
}
