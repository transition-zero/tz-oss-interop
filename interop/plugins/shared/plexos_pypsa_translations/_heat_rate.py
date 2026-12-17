"""The heat rate that prices a PLEXOS generator's fuel, and the properties it came from.

PLEXOS states the fuel input of a generator as two kinds of property. ``Heat Rate Incr`` and
``Heat Rate`` are GJ for each MWh of output, and ``Heat Rate Base`` is GJ for each hour that
the unit runs, whatever that output is. A generator that states a base alone therefore burns
fuel at a rate that does not vary with its output.

No destination of ours holds such a term. A PyPSA ``marginal_cost`` is for each MWh, and
``stand_by_cost`` reaches the committable generators alone, so a base left there would be
lost for every other generator. So the reading spreads one hour of the base over the rated
capacity, which gives GJ for each MWh. The value is exact at full output and too low below
it, because PLEXOS charges the whole base at every output.

The validators read this module too, so a reading that the translation makes and a finding
that names it cannot drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass

from interop.plugins.shared.plexos_constants import HEAT_RATE_PROPERTIES, PlexosProperty


@dataclass(frozen=True)
class SpreadBase:
    """A ``Heat Rate Base``, and the rated capacity that one hour of it is spread over."""

    base: float
    capacity: float


@dataclass(frozen=True)
class HeatRate:
    """The rate the fuel burns at, and which PLEXOS property stated it.

    ``spread`` holds the two properties behind an average rate, and is null where the
    generator states a rate for each MWh itself.
    """

    value: float
    property_name: str
    spread: SpreadBase | None = None


def read_heat_rate(properties: dict[str, float]) -> HeatRate | None:
    """The rate one generator burns its fuel at, in GJ for each MWh.

    A generator that states the first of the per-MWh properties prices on that one, whatever
    the next one says. A generator that states neither, and states a base and a capacity,
    prices on the base spread over that capacity.
    """
    for property_name in HEAT_RATE_PROPERTIES:
        value = properties.get(property_name)
        if value is not None:
            return HeatRate(float(value), property_name)
    return _build_spread_rate(properties)


def find_unspread_base(properties: dict[str, float]) -> float | None:
    """The ``Heat Rate Base`` of a generator that states no capacity to spread it over.

    Such a generator reads no heat rate at all, so its fuel reaches no cost.
    """
    if read_heat_rate(properties) is not None:
        return None
    base = properties.get(PlexosProperty.HEAT_RATE_BASE)
    return float(base) if base is not None else None


def _build_spread_rate(properties: dict[str, float]) -> HeatRate | None:
    """One hour of the base over the rated capacity, where both stand."""
    base = properties.get(PlexosProperty.HEAT_RATE_BASE)
    capacity = properties.get(PlexosProperty.MAX_CAPACITY)
    if base is None or capacity is None or capacity <= 0.0:
        return None
    spread = SpreadBase(float(base), float(capacity))
    return HeatRate(spread.base / spread.capacity, PlexosProperty.HEAT_RATE_BASE, spread)
