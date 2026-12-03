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
from typing import NamedTuple

from interop.plugins.shared.sienna_osemosys_translations.constants import CAPACITY_TO_ACTIVITY
from interop.ports.outbound.reporting import SourceField

# The name of the first operating mode of a model, which OSeMOSYS numbers from 1.
FIRST_MODE = "1"

# The largest value that the written model holds. `CAa4_Constraint_Capacity` multiplies a
# capacity by `CapacityToActivityUnit`, so a product above the largest double stops the model.
LARGEST_VALUE = sys.float_info.max / CAPACITY_TO_ACTIVITY


def is_writable_number(number: float) -> bool:
    """Whether the written model holds this number, which the model file must still multiply."""
    return math.isfinite(number) and abs(number) <= LARGEST_VALUE


class StatedField(NamedTuple):
    """The Sienna field behind one written value: its name, its value and its unit.

    A field states a number in nearly every case, and the name of a bus where the value that
    the field holds is that name.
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
