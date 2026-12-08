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

from interop.plugins.shared.osemosys_canonical.constants import VALUE_COL
from interop.plugins.shared.osemosys_canonical.schema import load_canonical_schema
from interop.plugins.shared.osemosys_sienna_constants import InvestmentParameter
from interop.ports.outbound.reporting import SourceField

# The name of the first operating mode of a model, which OSeMOSYS numbers from 1.
FIRST_MODE = "1"

# The number of significant digits that a data file of the written model states. otoole writes
# the data file with the format `%g`, which states six of them, so a written value reaches GNU
# MathProg rounded and every limit below holds for the rounded value.
WRITTEN_DIGITS = 6

# The smallest magnitude that the reader of GNU MathProg reads as the data file states it, which
# is the smallest double other than a subnormal one. It reads `2.2e-308` as 0 and `2.3e-308` as
# itself, so a bound below this magnitude reaches a check of the model file as 0.
SMALLEST_READ_NUMBER = sys.float_info.min

# The largest result that GNU MathProg holds for a product. GLPK refuses a product above
# `0.999` of the largest double: it holds `8.97e307 * 2` and refuses `8.98e307 * 2`.
PRODUCT_LIMIT = 0.999 * sys.float_info.max

# The longest run of data file values that one term of the model file multiplies. The
# 'Minimum Annual activity' check states the longest: it multiplies `CapacityFactor`,
# `YearSplit`, `TotalAnnualMaxCapacity`, `AvailabilityFactor` and `CapacityToActivityUnit`.
LONGEST_PRODUCT = 5

# The longest run of data file values that one term of the model file divides by one value.
# `EQ_SpecifiedDemand` states the longest: it divides `SpecifiedAnnualDemand` times
# `SpecifiedDemandProfile` by `YearSplit`. Every other division by a value of a data file
# divides a span of years, or a variable, by `OperationalLife`, `OperationalLifeStorage` or
# `DiscountRate`.
LONGEST_DIVIDEND = 2


def build_stated_text(number: float) -> str:
    """The number as a data file of the written model writes it, in six significant digits."""
    return f"{number:g}"


def build_stated_number(number: float) -> float:
    """The number as a data file of the written model states it, in six significant digits.

    A subnormal number holds fewer digits than that, so the text that the data file writes can
    hold digits that this number does not, and a report of the text calls `build_stated_text`.
    """
    return float(build_stated_text(number))


def is_read_as_zero(number: float) -> bool:
    """Whether GNU MathProg reads this number of a data file as 0.

    The data file states six significant digits, and those six digits can fall below the
    threshold that the number itself holds, so the test reads the digits of the data file.
    """
    return 0.0 < abs(build_stated_number(number)) < SMALLEST_READ_NUMBER


def build_read_number(number: float) -> float:
    """The number as GNU MathProg reads it from a data file of the written model."""
    if is_read_as_zero(number):
        return 0.0
    return build_stated_number(number)


def build_read_table(table: pl.DataFrame) -> pl.DataFrame:
    """One parameter table, with each value as GNU MathProg reads it from a data file.

    The leg compares a written value with another written value in several places, so the table
    holds the number that the model file reads and no caller models the reader of a data file.
    """
    read = [None if value is None else build_read_number(value) for value in table[VALUE_COL]]
    return table.with_columns(pl.Series(VALUE_COL, read, dtype=pl.Float64))


def build_digit_step(number: float) -> float:
    """One unit of the last digit that a data file of the written model states."""
    return 10.0 ** (math.floor(math.log10(abs(number))) - WRITTEN_DIGITS + 1)


def _build_largest_held(start: float, is_held: Callable[[float], bool]) -> float:
    """The largest number that a data file states and that the rule holds, from a first guess."""
    number = build_stated_number(start)
    while not is_held(number):
        number = build_stated_number(number - build_digit_step(number))
    while is_held(build_stated_number(number + build_digit_step(number))):
        number = build_stated_number(number + build_digit_step(number))
    return number


def _build_smallest_held(start: float, is_held: Callable[[float], bool]) -> float:
    """The smallest number that a data file states and that the rule holds, from a first guess."""
    number = build_stated_number(start)
    while not is_held(number):
        number = build_stated_number(number + build_digit_step(number))
    while is_held(build_stated_number(number - build_digit_step(number))):
        number = build_stated_number(number - build_digit_step(number))
    return number


def _is_product_held(number: float) -> bool:
    """Whether GNU MathProg holds the longest product of this number with itself."""
    try:
        return number**LONGEST_PRODUCT <= PRODUCT_LIMIT
    except OverflowError:
        return False


# The largest magnitude that the written model holds. The model file multiplies up to
# `LONGEST_PRODUCT` values of a data file in one term, so a magnitude up to this makes every
# such product a number.
LARGEST_NUMBER = _build_largest_held(PRODUCT_LIMIT ** (1.0 / LONGEST_PRODUCT), _is_product_held)


def _is_quotient_held(number: float) -> bool:
    """Whether GNU MathProg holds the longest dividend of the largest number over this number."""
    try:
        return LARGEST_NUMBER**LONGEST_DIVIDEND / number <= PRODUCT_LIMIT
    except (OverflowError, ZeroDivisionError):
        return False


# The smallest magnitude that the written model holds for a value that the model file divides
# by. A divisor at this magnitude or above holds the longest such quotient, and it stays above
# the smallest double, which the reader of GNU MathProg reads as 0. A smaller magnitude that
# the model file multiplies is a number of the written model, because GLPK holds a product
# that underflows as 0.
SMALLEST_NUMBER = _build_smallest_held(
    LARGEST_NUMBER**LONGEST_DIVIDEND / PRODUCT_LIMIT, _is_quotient_held
)

# What a report says against one value that the written model holds no row for.
UNHELD_NUMBER_NOTE = (
    "the value of {parameter} comes to {value}, which the written model holds no row for. The "
    "model file multiplies up to {longest:d} values of a data file in one term, so the written "
    "model holds a magnitude of {largest:g} or below"
)
UNHELD_NUMBER_WARNING = (
    "%s: %d value(s) of the group come to a number that the written model cannot hold, so it "
    "holds no row for each: %s"
)

# The life that is no life of a component, which every life of the written model is above.
SMALLEST_LIFE = 0.0

# Each parameter that states a life. The model file divides by a term that 1 plus a discount
# rate to the power of a life gives, and it raises that power itself, so a life has a smallest
# value and a largest value of its own. `OperationalLifeTrade` stays out, because the model
# file declares no trade life.
LIFE_PARAMETERS: frozenset[str] = frozenset(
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
    "the value of {parameter} comes to {value}, and the model file divides by a term that 1 "
    "plus the discount rate of {rate:g} to the power of that life gives. That term falls below "
    "the step of a double at 1 for a life near 0, so a double states it as 0. The limit of "
    "{smallest:g} holds one step above the largest life that a double states that way, so the "
    "written model holds no row below it"
)
ZERO_DIVISOR_WARNING = (
    "%s: %d value(s) of the group state a life so small that the divisor of the model file "
    "reaches the step of a double at 1, so the written model holds no row for each: %s"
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
        parameter=parameter, value=number, longest=LONGEST_PRODUCT, largest=LARGEST_NUMBER
    )


def build_no_life_note(parameter: str, number: float) -> str:
    """What a report says against one life that no component of a model holds."""
    return NO_LIFE_NOTE.format(parameter=parameter, value=number, smallest=SMALLEST_LIFE)


def build_long_life_note(parameter: str, number: float) -> str:
    """What a report says against one life that the model file cannot raise the rate to."""
    rate = read_life_rate(parameter)
    return LONG_LIFE_NOTE.format(
        parameter=parameter, value=number, rate=rate, largest=build_largest_life(rate)
    )


def build_zero_divisor_note(parameter: str, number: float) -> str:
    """What a report says against one life whose divisor in the model file rounds to 0."""
    rate = read_life_rate(parameter)
    return ZERO_DIVISOR_NOTE.format(
        parameter=parameter, value=number, rate=rate, smallest=build_smallest_life(rate)
    )


def build_unheld_year_note(parameter: str, year: int | None) -> str:
    """What a report says against one value of a year that the written model holds no row of."""
    return UNHELD_YEAR_NOTE.format(parameter=parameter, year=year)


def is_number_held(number: float) -> bool:
    """Whether a data file of the written model states this number.

    The leg sums two Sienna fields for one key of some parameters, and a sum of two numbers
    that each fit a double is not always one. A magnitude above the largest stops GNU MathProg
    where the model file multiplies the value.
    """
    return math.isfinite(number) and abs(number) <= LARGEST_NUMBER


def is_divisor_held(number: float) -> bool:
    """Whether a data file of the written model states this number, which the model divides by.

    A magnitude below the smallest makes a quotient of the model file overflow, and the reader
    of GNU MathProg reads a magnitude below the smallest double as 0.
    """
    return is_number_held(number) and abs(number) >= SMALLEST_NUMBER


def express_is_number_held(column: str) -> pl.Expr:
    """Whether a data file of the written model states the number in this column of a table."""
    return pl.col(column).is_finite() & (pl.col(column).abs() <= LARGEST_NUMBER)


def is_life_held(parameter: str, number: float) -> bool:
    """Whether the written model holds this life, which a component of a model can hold."""
    return parameter not in LIFE_PARAMETERS or number > SMALLEST_LIFE


def is_long_life_held(parameter: str, number: float) -> bool:
    """Whether the model file can raise 1 plus the discount rate to the power of this life.

    `SV1_SalvageValueAtEndOfPeriod1` and `SI8_SalvageValueStorageAtEndOfPeriod3` state that
    power, so a life above the limit stops GNU MathProg while it generates the model.
    """
    if parameter not in LIFE_PARAMETERS:
        return True
    return number <= build_largest_life(read_life_rate(parameter))


def is_life_divisor_held(parameter: str, number: float) -> bool:
    """Whether the divisor of the model file holds a number other than 0 at this life.

    The leg writes no `DiscountRate` row, so the written model states the default of the
    canonical schema and that one rate fixes the divisor of every technology.
    """
    if parameter not in LIFE_PARAMETERS:
        return True
    return number >= build_smallest_life(read_life_rate(parameter))


def build_life_divisor(life: float) -> float:
    """What `CapitalRecoveryFactor` divides by at the discount rate of the written model."""
    return float(1.0 - (1.0 + read_written_discount_rate()) ** (-life))


# The largest logarithm that GNU MathProg holds for a power. GLPK reads a power through the
# logarithm of its base, and it refuses a power whose exponent times that logarithm is above
# `0.999` of the logarithm of the largest double: it holds `1.05 ** 14533.1` and refuses
# `1.05 ** 14533.2`.
LARGEST_LOGARITHM = 0.999 * math.log(sys.float_info.max)


# The parameter whose discount rate the model file raises to the power of each life. `SV1` and
# `SV3` raise `1 + DiscountRate` to the life of a technology, and `SI8` and `SI9` raise
# `1 + DiscountRateStorage` to the life of a storage, so each life reads its own rate.
_LIFE_RATES: Mapping[str, str] = {
    InvestmentParameter.LIFETIME: InvestmentParameter.DISCOUNT_RATE,
    InvestmentParameter.STORAGE_LIFETIME: InvestmentParameter.STORAGE_DISCOUNT_RATE,
}


def read_life_rate(parameter: str) -> float:
    """The discount rate that the model file raises to the power of this life."""
    return read_written_rate(_LIFE_RATES[parameter])


@cache
def build_largest_life(rate: float) -> float:
    """The largest life that 1 plus the discount rate holds as a power under GNU MathProg.

    The model file raises that base to the life of a technology and to the life of a storage,
    and a life states a fraction of a year, so the limit is no whole number.
    """
    start = LARGEST_LOGARITHM / math.log1p(rate)
    return _build_largest_held(start, lambda life: _is_power_held(rate, life))


@cache
def build_smallest_life(rate: float) -> float:
    """The smallest life whose divisor in the model file is a number other than 0.

    1 plus the discount rate to the power of minus a life near 0 rounds to 1, so the divisor
    `1 - that power` falls below the step of a double at 1 and comes to 0. The limit holds one
    step of a double above the largest life that rounds that way, so the divisor is a number
    other than 0 at the limit and at every life above it, under any rounding of a power.
    """
    return _build_smallest_stated(sys.float_info.epsilon / math.log1p(rate))


def _build_smallest_stated(number: float) -> float:
    """The smallest number that a data file of the written model states at this number or above."""
    stated = build_stated_number(number)
    if stated >= number:
        return stated
    return build_stated_number(stated + build_digit_step(stated))


@cache
def build_largest_exponent() -> int:
    """The largest whole exponent that 1 plus the discount rate holds under GNU MathProg.

    The model file raises that base to the span of the years of the model, which is whole.
    """
    return int(build_largest_life(read_written_discount_rate()))


def _is_power_held(rate: float, exponent: float) -> bool:
    """Whether GNU MathProg holds 1 plus the rate to the power of this exponent."""
    return abs(exponent * math.log1p(rate)) <= LARGEST_LOGARITHM


# The divisor that stops GNU MathProg where `CapitalRecoveryFactor` comes to it.
NO_DIVISOR = 0.0
_NO_RATE_MESSAGE = (
    "the canonical schema states no default for {parameter}, and the written model takes that "
    "rate from the default"
)


def read_written_discount_rate() -> float:
    """The discount rate that the written model states, which is the canonical default."""
    return read_written_rate(InvestmentParameter.DISCOUNT_RATE)


@cache
def read_written_rate(parameter: str) -> float:
    """One rate that the written model states, which is the default of the canonical schema.

    The leg writes no row of a discount rate, so that one default is the rate of every region
    of the written model.
    """
    rate = load_canonical_schema().parameters[parameter].default
    if rate is None:
        raise ValueError(_NO_RATE_MESSAGE.format(parameter=parameter))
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
