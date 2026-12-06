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
)
from interop.plugins.shared.sienna_osemosys_translations.constants import CAPACITY_TO_ACTIVITY
from interop.ports.outbound.reporting import SourceField

# The name of the first operating mode of a model, which OSeMOSYS numbers from 1.
FIRST_MODE = "1"

# The largest value that the written model holds. `CAa4_Constraint_Capacity` multiplies a
# capacity by `CapacityToActivityUnit`, so a product above the largest double stops the model.
LARGEST_VALUE = sys.float_info.max / CAPACITY_TO_ACTIVITY


# What a report says against one value that the written model cannot hold.
UNWRITABLE_NOTE = (
    "the value of {parameter} comes to {value}, and a value above {largest} overflows the "
    "model file, which multiplies a capacity by the 8760 of CapacityToActivityUnit, so the "
    "written model holds no row for this key"
)
UNWRITABLE_WARNING = (
    "%s: %d value(s) of the group come to a number that the written model cannot hold, so it "
    "holds no row for each: %s"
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

# What a report says against one value that no canonical table keys by its own year.
UNHELD_YEAR_NOTE = (
    "the value of {parameter} holds in the year {year}, and the written model holds no row of "
    "that year, so it holds no row for this key"
)
UNHELD_YEAR_WARNING = (
    "%s: %d value(s) of the group hold in a year that no canonical table keys, so the written "
    "model holds no row for each: %s"
)


def is_writable_number(number: float) -> bool:
    """Whether the written model holds this number, which the model file must still multiply."""
    return math.isfinite(number) and abs(number) <= LARGEST_VALUE


def is_life_held(parameter: str, number: float) -> bool:
    """Whether the written model holds this life, which a component of a model can hold."""
    return parameter not in DIVISOR_PARAMETERS or number > SMALLEST_LIFE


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
