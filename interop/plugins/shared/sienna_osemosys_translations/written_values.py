"""One value of the written model, and one value that no field of the Sienna system states.

A component group reads its Sienna components and gives back the values that they state. Each
value names the canonical parameter that holds it and the key columns that name it, so one
writer serves every parameter of every group. `value_tables.py` holds that writer.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache
from typing import NamedTuple

import polars as pl

from interop.plugins.shared.osemosys_canonical.schema import load_canonical_schema
from interop.plugins.shared.osemosys_sienna_constants import InvestmentParameter
from interop.ports.outbound.reporting import SourceField

# The name of the first operating mode of a model, which OSeMOSYS numbers from 1.
FIRST_MODE = "1"

# The number of significant digits that a data file of the written model states. otoole writes
# the data file with the format `%g`, which states six of them, so a written value reaches GNU
# MathProg rounded and every limit below holds for the rounded value.
WRITTEN_DIGITS = 6

# The largest result that GNU MathProg holds for a product. GLPK refuses a product above
# `0.999` of the largest double: it holds `8.97e307 * 2` and refuses `8.98e307 * 2`.
PRODUCT_LIMIT = 0.999 * sys.float_info.max

# The longest run of data file values that one term of the model file multiplies. The
# 'Minimum Annual activity' check states the longest: it multiplies `CapacityFactor`,
# `YearSplit`, `TotalAnnualMaxCapacity`, `AvailabilityFactor` and `CapacityToActivityUnit`.
LONGEST_PRODUCT = 5

# The value of a written number that every limit below holds, whatever the other numbers are.
NO_NUMBER = 0.0


def build_stated_number(number: float) -> float:
    """The number as a data file of the written model states it, in six significant digits."""
    return float(f"{number:g}")


def _build_digit_step(number: float) -> float:
    """One unit of the last digit that a data file of the written model states."""
    return 10.0 ** (math.floor(math.log10(abs(number))) - WRITTEN_DIGITS + 1)


def _build_largest_held(start: float, is_held: Callable[[float], bool]) -> float:
    """The largest number that a data file states and that the rule holds, from a first guess."""
    number = build_stated_number(start)
    while not is_held(number):
        number = build_stated_number(number - _build_digit_step(number))
    while is_held(build_stated_number(number + _build_digit_step(number))):
        number = build_stated_number(number + _build_digit_step(number))
    return number


def _is_product_held(number: float) -> bool:
    """Whether GNU MathProg holds the longest product of this number with itself."""
    try:
        return number**LONGEST_PRODUCT <= PRODUCT_LIMIT
    except OverflowError:
        return False


# The largest magnitude that the written model holds. The model file multiplies up to
# `LONGEST_PRODUCT` values of a data file in one term, and it divides one by another, so a
# magnitude up to this makes every such product and every such quotient a number.
LARGEST_NUMBER = _build_largest_held(PRODUCT_LIMIT ** (1.0 / LONGEST_PRODUCT), _is_product_held)

# The smallest magnitude that the written model holds, other than 0. The reciprocal of the
# largest keeps a quotient of two written numbers a number, and it sits far above the smallest
# double, which the reader of GNU MathProg reads as 0.
SMALLEST_NUMBER = 1.0 / LARGEST_NUMBER

# What a report says against one value that the written model holds no row for.
UNHELD_NUMBER_NOTE = (
    "the value of {parameter} comes to {value}, which the written model holds no row for. The "
    "model file multiplies up to {longest:d} values of a data file in one term. So the written "
    "model holds 0 alone, or a magnitude of {smallest:g} to {largest:g}"
)
UNHELD_NUMBER_WARNING = (
    "%s: %d value(s) of the group come to a number that the written model cannot hold, so it "
    "holds no row for each: %s"
)

# The smallest life that the written model holds. The model file states
# `CapitalRecoveryFactor` as a `param :=` of every region and every technology, and it divides
# by `1 - (1 + DiscountRateIdv) ^ -OperationalLife`, so a life that makes that divisor 0 stops
# GNU MathProg before it generates the model.
SMALLEST_LIFE = 0.0

# Each parameter that states a life that the model file divides by. `OperationalLifeStorage`
# and `OperationalLifeTrade` stay out: the model file declares no `CapitalRecoveryFactorStorage`
# and no trade life, and it divides by a storage life in `SI7_SalvageValueStorageAtEndOfPeriod2`
# alone, which runs where the storage discount rate is 0 and the written rate is above 0.
DIVISOR_PARAMETERS: frozenset[str] = frozenset({InvestmentParameter.LIFETIME})

# Each parameter that states a life that the model file raises the discount rate to the power
# of. `SV1_SalvageValueAtEndOfPeriod1` states that power over a technology life, and
# `SI8_SalvageValueStorageAtEndOfPeriod3` states it over a storage life. The written model
# states `DepreciationMethod` 1 and a storage rate above 0, so both constraints run.
EXPONENT_PARAMETERS: frozenset[str] = frozenset(
    {InvestmentParameter.LIFETIME, InvestmentParameter.STORAGE_LIFETIME}
)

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
    "the value of {parameter} comes to {value}, and the model file divides by 1 less 1 plus the "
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
    "rate of {rate:g} to the power of that life, which a life above {largest:g} overflows, so "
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


def build_unheld_number_note(parameter: str, number: float) -> str:
    """What a report says against one value that the written model holds no row for."""
    return UNHELD_NUMBER_NOTE.format(
        parameter=parameter,
        value=number,
        longest=LONGEST_PRODUCT,
        smallest=SMALLEST_NUMBER,
        largest=LARGEST_NUMBER,
    )


def build_no_life_note(parameter: str, number: float) -> str:
    """What a report says against one life that no component of a model holds."""
    return NO_LIFE_NOTE.format(parameter=parameter, value=number, smallest=SMALLEST_LIFE)


def build_long_life_note(parameter: str, number: float) -> str:
    """What a report says against one life that the model file cannot raise the rate to."""
    return LONG_LIFE_NOTE.format(
        parameter=parameter,
        value=number,
        rate=read_written_discount_rate(),
        largest=build_largest_life(),
    )


def build_zero_divisor_note(parameter: str, number: float) -> str:
    """What a report says against one life whose divisor in the model file rounds to 0."""
    return ZERO_DIVISOR_NOTE.format(
        parameter=parameter, value=number, rate=read_written_discount_rate()
    )


def build_unheld_year_note(parameter: str, year: int | None) -> str:
    """What a report says against one value of a year that the written model holds no row of."""
    return UNHELD_YEAR_NOTE.format(parameter=parameter, year=year)


def is_number_held(number: float) -> bool:
    """Whether a data file of the written model states this number.

    The leg sums two Sienna fields for one key of some parameters, and a sum of two numbers
    that each fit a double is not always one. A magnitude outside the range stops GNU MathProg
    where the model file multiplies or divides the value.
    """
    if not math.isfinite(number):
        return False
    return number == NO_NUMBER or SMALLEST_NUMBER <= abs(number) <= LARGEST_NUMBER


def express_is_number_held(column: str) -> pl.Expr:
    """Whether a data file of the written model states the number in this column of a table."""
    magnitude = pl.col(column).abs()
    inside = (magnitude >= SMALLEST_NUMBER) & (magnitude <= LARGEST_NUMBER)
    return pl.col(column).is_finite() & (inside | (pl.col(column) == NO_NUMBER))


def is_life_held(parameter: str, number: float) -> bool:
    """Whether the written model holds this life, which a component of a model can hold."""
    return parameter not in DIVISOR_PARAMETERS or number > SMALLEST_LIFE


def is_long_life_held(parameter: str, number: float) -> bool:
    """Whether the model file can raise 1 plus the discount rate to the power of this life.

    `SV1_SalvageValueAtEndOfPeriod1` and `SI8_SalvageValueStorageAtEndOfPeriod3` state that
    power, so a life above the limit stops GNU MathProg while it generates the model.
    """
    return parameter not in EXPONENT_PARAMETERS or number <= build_largest_life()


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


# The largest logarithm that GNU MathProg holds for a power. GLPK reads a power through the
# logarithm of its base, and it refuses a power whose exponent times that logarithm is above
# `0.999` of the logarithm of the largest double: it holds `1.05 ** 14533.1` and refuses
# `1.05 ** 14533.2`.
LARGEST_LOGARITHM = 0.999 * math.log(sys.float_info.max)


@cache
def build_largest_life() -> float:
    """The largest life that 1 plus the discount rate holds as a power under GNU MathProg.

    The model file raises that base to the life of a technology and to the life of a storage,
    and a life states a fraction of a year, so the limit is no whole number.
    """
    rate = read_written_discount_rate()
    start = LARGEST_LOGARITHM / math.log1p(rate)
    return _build_largest_held(start, lambda life: _is_power_held(rate, life))


@cache
def build_largest_exponent() -> int:
    """The largest whole exponent that 1 plus the discount rate holds under GNU MathProg.

    The model file raises that base to the span of the years of the model, which is whole.
    """
    return int(build_largest_life())


def _is_power_held(rate: float, exponent: float) -> bool:
    """Whether GNU MathProg holds 1 plus the rate to the power of this exponent."""
    return abs(exponent * math.log1p(rate)) <= LARGEST_LOGARITHM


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
