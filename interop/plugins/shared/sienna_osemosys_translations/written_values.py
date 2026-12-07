"""One value of the written model, and one value that no field of the Sienna system states.

A component group reads its Sienna components and gives back the values that they state. Each
value names the canonical parameter that holds it and the key columns that name it, so one
writer serves every parameter of every group. `value_tables.py` holds that writer.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from typing import NamedTuple

from interop.plugins.shared.osemosys_canonical.schema import load_canonical_schema
from interop.plugins.shared.osemosys_sienna_constants import (
    InvestmentParameter,
    SupplyParameter,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import CAPACITY_TO_ACTIVITY
from interop.ports.outbound.reporting import SourceField

# The name of the first operating mode of a model, which OSeMOSYS numbers from 1.
FIRST_MODE = "1"

# The largest factor that the written model holds. `CAa4_Constraint_Capacity` and
# `CAb1_PlannedMaintenance` multiply the factor of a capacity by the 8760 of
# `CapacityToActivityUnit`, so a factor above this stops GNU MathProg.
LARGEST_FACTOR = sys.float_info.max / CAPACITY_TO_ACTIVITY

# Each parameter of a factor that the model file multiplies by `CapacityToActivityUnit`. Every
# other value of the written model meets a variable of the model there, and GNU MathProg holds
# the coefficient of a variable as it stands. `AvailabilityFactorTrade` stays out, because the
# model file does not declare it.
FACTOR_PARAMETERS: frozenset[str] = frozenset(
    {SupplyParameter.CAPACITY_FACTOR, SupplyParameter.AVAILABILITY_FACTOR}
)

# What a report says against one value that no data file of the written model holds.
UNWRITABLE_NOTE = (
    "the value of {parameter} comes to {value}, which is no number that a data file states, so "
    "the written model holds no row for this key"
)
UNWRITABLE_WARNING = (
    "%s: %d value(s) of the group come to a number that the written model cannot hold, so it "
    "holds no row for each: %s"
)

# What a report says against one factor whose product with 8760 is above the largest double.
LARGE_FACTOR_NOTE = (
    "the value of {parameter} comes to {value}, and the model file multiplies the factor of a "
    "capacity by the 8760 of CapacityToActivityUnit, which a factor above {largest} overflows, "
    "so the written model holds no row for this key"
)
LARGE_FACTOR_WARNING = (
    "%s: %d factor(s) of the group come to a number that the model file overflows where it "
    "multiplies by 8760, so the written model holds no row for each: %s"
)

# The smallest life that the written model holds. The model file states
# `CapitalRecoveryFactor` as a `param :=` of every region and every technology, and it divides
# by `1 - (1 + DiscountRateIdv) ^ -OperationalLife`, so a life that makes that divisor 0 stops
# GNU MathProg before it generates the model.
SMALLEST_LIFE = 0.0

# Each parameter that states the life of a component, which the model file divides by.
# `OperationalLifeStorage` and `OperationalLifeTrade` stay out: the model file declares no
# `CapitalRecoveryFactorStorage`, it divides by a storage life inside a conditional constraint
# alone, and it declares no trade life at all.
DIVISOR_PARAMETERS: frozenset[str] = frozenset({InvestmentParameter.LIFETIME})

# What a report says against one value of a life that no component holds.
NO_LIFE_NOTE = (
    "the value of {parameter} comes to {value}, and a life of {smallest:g} or below is no life "
    "of a component, so the written model holds no row for this key"
)
NO_LIFE_WARNING = (
    "%s: %d value(s) of the group state a life of 0 or below, which is no life of a component, "
    "so the written model holds no row for each: %s"
)

# What a report says against one life so small that the divisor of the model file rounds to 0.
ZERO_DIVISOR_NOTE = (
    "the value of {parameter} comes to {value}, and the model file divides by 1 less the "
    "discount rate of {rate:g} to the power of minus that life, which a double rounds to 1, so "
    "the written model holds no row for this key"
)
ZERO_DIVISOR_WARNING = (
    "%s: %d value(s) of the group state a life so small that the divisor of the model file "
    "rounds to 0, so the written model holds no row for each: %s"
)

# What a report says against one life that the model file cannot raise the discount rate to.
LONG_LIFE_NOTE = (
    "the value of {parameter} comes to {value}, and the model file raises 1 plus the discount "
    "rate of {rate:g} to the power of that life, which a life above {largest:d} overflows, so "
    "the written model holds no row for this key"
)
LONG_LIFE_WARNING = (
    "%s: %d value(s) of the group state a life that the model file cannot raise the discount "
    "rate to, so the written model holds no row for each: %s"
)

# What a report says against one value that no canonical table keys by its own year.
UNHELD_YEAR_NOTE = (
    "the value of {parameter} holds in the year {year}, and the written model holds no row of "
    "that year, so it holds no row for this key"
)
UNHELD_YEAR_WARNING = (
    "%s: %d value(s) of the group hold in a year that the written model holds no row of, so it "
    "holds no row for each: %s"
)


def build_unwritable_note(parameter: str, number: float) -> str:
    """What a report says against one value that no data file of the written model holds."""
    return UNWRITABLE_NOTE.format(parameter=parameter, value=number)


def build_large_factor_note(parameter: str, number: float) -> str:
    """What a report says against one factor whose product with 8760 is no number."""
    return LARGE_FACTOR_NOTE.format(parameter=parameter, value=number, largest=LARGEST_FACTOR)


def build_no_life_note(parameter: str, number: float) -> str:
    """What a report says against one life that no component of a model holds."""
    return NO_LIFE_NOTE.format(parameter=parameter, value=number, smallest=SMALLEST_LIFE)


def build_long_life_note(parameter: str, number: float) -> str:
    """What a report says against one life that the model file cannot raise the rate to."""
    return LONG_LIFE_NOTE.format(
        parameter=parameter,
        value=number,
        rate=read_written_discount_rate(),
        largest=build_largest_exponent(),
    )


def build_zero_divisor_note(parameter: str, number: float) -> str:
    """What a report says against one life whose divisor in the model file rounds to 0."""
    return ZERO_DIVISOR_NOTE.format(
        parameter=parameter, value=number, rate=read_written_discount_rate()
    )


def build_unheld_year_note(parameter: str, year: int | None) -> str:
    """What a report says against one value of a year that the written model holds no row of."""
    return UNHELD_YEAR_NOTE.format(parameter=parameter, year=year)


def is_writable_number(number: float) -> bool:
    """Whether a data file of the written model states this number.

    The leg sums two Sienna fields for one key of some parameters, and a sum of two numbers
    that each fit a double is not always one.
    """
    return math.isfinite(number)


def is_factor_held(parameter: str, number: float) -> bool:
    """Whether the product of this factor and `CapacityToActivityUnit` is still a number."""
    return parameter not in FACTOR_PARAMETERS or abs(number) <= LARGEST_FACTOR


def is_life_held(parameter: str, number: float) -> bool:
    """Whether the written model holds this life, which a component of a model can hold."""
    return parameter not in DIVISOR_PARAMETERS or number > SMALLEST_LIFE


def is_long_life_held(parameter: str, number: float) -> bool:
    """Whether the model file can raise 1 plus the discount rate to the power of this life.

    `SV1_SalvageValueAtEndOfPeriod1` and `SI8_SalvageValueStorageAtEndOfPeriod3` state that
    power, so a life above the limit stops GNU MathProg while it generates the model.
    """
    return parameter not in DIVISOR_PARAMETERS or number <= build_largest_exponent()


def is_divisor_held(parameter: str, number: float) -> bool:
    """Whether the divisor of the model file holds a number other than 0 at this life.

    The leg writes no `DiscountRate` row, so the written model states the default of the
    canonical schema and that one rate fixes the divisor of every technology.
    """
    if parameter not in DIVISOR_PARAMETERS:
        return True
    return build_life_divisor(number) != NO_DIVISOR


def build_life_divisor(life: float) -> float:
    """What `CapitalRecoveryFactor` divides by at the discount rate of the written model."""
    return float(1.0 - (1.0 + read_written_discount_rate()) ** (-life))


# The largest result that GNU MathProg holds for a power. GLPK refuses `2 ** 1023`, which is
# exactly half of the largest double, and it holds `1.05 ** 14533`, which is below that half.
LARGEST_POWER = sys.float_info.max / 2


@cache
def build_largest_exponent() -> int:
    """The largest whole exponent that 1 plus the discount rate holds under GNU MathProg.

    The model file raises that base to the span of the years of the model and to the life of a
    technology, so a wider exponent stops GNU MathProg before it writes the model.
    """
    rate = read_written_discount_rate()
    exponent = int(math.log(LARGEST_POWER) / math.log1p(rate))
    while not _is_power_held(rate, exponent):
        exponent -= 1
    while _is_power_held(rate, exponent + 1):
        exponent += 1
    return exponent


def _is_power_held(rate: float, exponent: int) -> bool:
    """Whether GNU MathProg holds 1 plus the rate to the power of this whole exponent."""
    try:
        return (1.0 + rate) ** exponent < LARGEST_POWER
    except OverflowError:
        return False


# The divisor that stops GNU MathProg where `CapitalRecoveryFactor` comes to it.
NO_DIVISOR = 0.0
_NO_RATE_MESSAGE = (
    f"the canonical schema states no default for {InvestmentParameter.DISCOUNT_RATE}, and the "
    "written model takes its discount rate from that default"
)


@cache
def read_written_discount_rate() -> float:
    """The discount rate that the written model states, which is the canonical default.

    The leg writes no `DiscountRate` row, so that one default is the rate of every region of
    the written model.
    """
    rate = load_canonical_schema().parameters[InvestmentParameter.DISCOUNT_RATE].default
    if rate is None:
        raise ValueError(_NO_RATE_MESSAGE)
    return float(rate)


# The unit of a field that states no quantity, such as the name of a bus or a flag.
NO_UNIT = ""


class StatedField(NamedTuple):
    """The Sienna field behind one written value: its name, its value and its unit.

    A field states a number in nearly every case, and the name of a bus or a flag where the
    value that the field holds is that name or that flag. A field that states no quantity
    takes `NO_UNIT`.
    """

    attribute: str
    value: float | str | None
    unit: str


class WrittenValue(NamedTuple):
    """One value of the written model, and the Sienna field behind it.

    `year` is the one year that the value holds in, where the Sienna field keys it by a year.
    A value with no year of its own holds in every year of the model. `other_sources` names
    each further field that the value reads, which a value that sums several components has.
    """

    parameter: str
    keys: Mapping[str, str]
    value: float
    unit: str
    source: SourceField
    derivation: str
    year: int | None = None
    other_sources: tuple[SourceField, ...] = ()

    @property
    def sources(self) -> list[SourceField]:
        """Every Sienna field behind this value, the first of which names its component.

        A value that sums the fields of several components names each one, so a reader of the
        audit trail reaches every number that went into it.
        """
        return [self.source, *self.other_sources]


class AbsentValue(NamedTuple):
    """One value that no field of the Sienna system states, so the model takes the default."""

    source: SourceField
    note: str


@dataclass(frozen=True)
class WrittenValues:
    """Each value that the components of one group state, and each value that none states."""

    values: tuple[WrittenValue, ...]
    absent: tuple[AbsentValue, ...]
