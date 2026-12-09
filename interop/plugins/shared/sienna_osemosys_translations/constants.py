"""The names, the columns and the fixed values of the Sienna to OSeMOSYS leg."""

from __future__ import annotations

from interop.plugins.shared.constants import HOURS_PER_YEAR

SIENNA_TO_OSEMOSYS_PIPELINE = "sienna-to-osemosys"

# The character between a region and a fuel in the name of a Sienna bus, and between the key
# members that an event names.
NAME_SEPARATOR = "/"

# The character between the parts of a name that this leg invents, such as the technology that
# charges a storage. GNU MathProg ends a symbolic name at a `/`, so no name of the written model
# can hold one.
MEMBER_NAME_SEPARATOR = "_"

# Every value of a Sienna system is in these units, so the written model states them.
CAPACITY_UNIT = "MW"
ENERGY_UNIT = "MWh"
CURRENCY_UNIT = "USD"
EMISSIONS_UNIT = "t"

# 1 puts a timeslice in a season, a day type or a daily time bracket.
MEMBERSHIP_FLAG = 1.0

# The one year of a model whose sidecar names no year and whose series states no timestamp.
UNDATED_YEAR = 1

# The kind that the sidecar holds a representative period record under.
RECORD_KIND = "representative_period"
# The fields of a representative period record that an event names.
WEIGHT_FIELD = "weight"
DAYS_FIELD = "days_in_day_type"
SEASON_FIELD = "season"
DAY_TYPE_FIELD = "day_type"
HOURS_FIELD = "hours"

# The activity of one unit of capacity over one year, which a rate in megawatts passes through
# because every rate parameter of OSeMOSYS bounds an activity.
CAPACITY_TO_ACTIVITY = HOURS_PER_YEAR

# The megawatts of new capacity that a technology the leg invents may build. OSeMOSYS reads
# the default of the parameter as no limit, so a technology that stands for a physical limit
# of the source model must state this.
NO_INVESTMENT = 0.0
