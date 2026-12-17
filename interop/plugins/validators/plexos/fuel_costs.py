"""Each PLEXOS generator that burns a fuel and still prices at its VO&M charge alone.

A PLEXOS thermal generator prices at the fuel price times the heat rate, plus the VO&M
charge, plus a carbon term. Where one input of the fuel term is absent, the translation
reads the model correctly and the generator prices at the VO&M charge alone, so it
dispatches near the bottom of the merit order. Nothing in the audit trail looks wrong,
because a marginal cost derived from a VO&M charge is what the model states.

Three readings of a model give that, and this validator tells them apart:

- The generator joins a Fuel and reads no heat rate, or reads one of 0. The fuel term and
  the carbon term both vanish, because the carbon term multiplies by the heat rate. The
  translation reads `Heat Rate Incr`, then `Heat Rate`, then a `Heat Rate Base` spread over
  the `Max Capacity`, so a generator of a base alone and no capacity reads none of the three.
- The Fuel states no `Price`, as a value and as a series, so the fuel term reads 0. A
  carbon term of its own still stands.
- The Fuel is priced and names an Emission, and states no `Production Rate`, or states it
  as 0, so the carbon term alone vanishes.

A value below zero removes no term, so it takes a reading of its own: the generator prices
below its VO&M charge, or its carbon term is negative.

The validator reads the fuel that the translation burns, which is the first Fuel the
generator names. A second Fuel reaches no marginal cost, so this names none of them.

Each finding is a WARNING. A model's data never stops a translation, so the user reads what
the model leaves out and decides what to add.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import ClassVar, NamedTuple

from pydantic import BaseModel

from interop.core.pipeline import State, Validator
from interop.plugins.shared.plexos_constants import PlexosClass, PlexosProperty
from interop.plugins.shared.plexos_pypsa_translations._generator_lookups import (
    Lookups,
    build_lookups,
)
from interop.plugins.shared.plexos_pypsa_translations._heat_rate import read_heat_rate
from interop.ports.outbound.validation import ValidationSeverity
from interop.ports.warning_text import name_a_few

log = logging.getLogger(__name__)

_NO_HEAT_RATE_MESSAGE = (
    "burns fuel {fuel} and the heat rate that the translation reads is not above 0, so its "
    "fuel cost and its carbon cost are both left out and it prices at its VO&M charge alone"
)
_NO_PRICE_MESSAGE = (
    "is burnt by {count} generator(s) and states no Price, as a value and as a series, so "
    "each of them prices its fuel at 0 and loses the fuel term of its marginal cost"
)
_NEGATIVE_HEAT_RATE_MESSAGE = (
    "burns fuel {fuel} and the heat rate that the translation reads is below 0, which is no "
    "rate of use, so each term of its marginal cost that multiplies the heat rate changes sign"
)
_NO_PRODUCTION_RATE_MESSAGE = (
    "is priced, names the Emission {emission} and states no Production Rate above 0, so the "
    "carbon cost of each generator that burns it is left out"
)

_NEGATIVE_PRODUCTION_RATE_MESSAGE = (
    "is priced, names the Emission {emission} and states a Production Rate below 0, which is "
    "no rate of production, so the carbon term of each generator that burns it changes sign "
    "where the Emission states a Price"
)

_NEGATIVE_HEAT_RATE_WARNING = (
    "plexos: %d Generator(s) burn a fuel and read a heat rate below 0, so each term of the "
    "marginal cost that multiplies it changes sign: %s"
)
_NEGATIVE_PRODUCTION_RATE_WARNING = (
    "plexos: %d priced Fuel(s) name an Emission and state a Production Rate below 0, so the "
    "carbon term of each generator that burns them changes sign: %s"
)
_NO_HEAT_RATE_WARNING = (
    "plexos: %d Generator(s) burn a fuel and read no heat rate above 0, so each prices at "
    "its VO&M charge alone: %s"
)
_NO_PRICE_WARNING = (
    "plexos: %d Fuel(s) that a generator burns state no price, so each such generator prices "
    "its fuel at 0: %s"
)
_NO_PRODUCTION_RATE_WARNING = (
    "plexos: %d priced Fuel(s) name an Emission and state no Production Rate above 0, so "
    "the carbon cost of each generator that burns them is left out: %s"
)


class PlexosFuelCosts(Validator):
    """Flag each generator whose marginal cost loses its fuel term or its carbon term.

    A generator that burns a fuel and prices at its VO&M charge alone sits at the bottom of
    the merit order, and the model gives no sign of why. This names the input the model
    leaves out, so the user knows which of the three readings they are looking at.
    """

    name: ClassVar[str] = "plexos_fuel_costs"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def validate(self, state: State, params: BaseModel | None) -> None:
        if state.source_topology.get(PlexosClass.GENERATOR) is None:
            return
        lookups = build_lookups(state)
        self._report_generators_without_a_heat_rate(state, lookups)
        self._report_fuels_without_a_price(state, lookups)
        self._report_fuels_without_a_production_rate(state, lookups)

    def _report_generators_without_a_heat_rate(self, state: State, lookups: Lookups) -> None:
        """Name each generator that joins a Fuel and reads no heat rate above zero."""
        self._report_heat_rate_readings(
            state,
            _list_generators_without_a_heat_rate(lookups),
            _NO_HEAT_RATE_MESSAGE,
            _NO_HEAT_RATE_WARNING,
        )
        self._report_heat_rate_readings(
            state,
            _list_generators_with_a_negative_heat_rate(lookups),
            _NEGATIVE_HEAT_RATE_MESSAGE,
            _NEGATIVE_HEAT_RATE_WARNING,
        )

    def _report_heat_rate_readings(
        self, state: State, named: list[_HeatRateReading], message: str, warning: str
    ) -> None:
        """Name each generator of one heat rate reading, and write the warning of that reading."""
        for reading in named:
            self.emit_validation_error(
                state,
                ValidationSeverity.WARNING,
                str(PlexosClass.GENERATOR),
                reading.name,
                message.format(fuel=reading.fuel),
                attribute=reading.plexos_property,
            )
        _warn(warning, [reading.name for reading in named])

    def _report_fuels_without_a_price(self, state: State, lookups: Lookups) -> None:
        """Name each fuel a generator burns that states no price, as a value or a series."""
        counts = _build_unpriced_fuel_users(lookups)
        for fuel, count in counts.items():
            self.emit_validation_error(
                state,
                ValidationSeverity.WARNING,
                str(PlexosClass.FUEL),
                fuel,
                _NO_PRICE_MESSAGE.format(count=count),
                attribute=PlexosProperty.PRICE,
            )
        _warn(_NO_PRICE_WARNING, sorted(counts))

    def _report_fuels_without_a_production_rate(self, state: State, lookups: Lookups) -> None:
        """Name each priced fuel that names an Emission and states no production rate above zero."""
        self._report_production_rate_readings(
            state,
            _list_fuels_without_a_production_rate(lookups),
            _NO_PRODUCTION_RATE_MESSAGE,
            _NO_PRODUCTION_RATE_WARNING,
        )
        self._report_production_rate_readings(
            state,
            _list_fuels_with_a_negative_production_rate(lookups),
            _NEGATIVE_PRODUCTION_RATE_MESSAGE,
            _NEGATIVE_PRODUCTION_RATE_WARNING,
        )

    def _report_production_rate_readings(
        self, state: State, named: list[tuple[str, str]], message: str, warning: str
    ) -> None:
        """Name each fuel of one production rate reading, and write the warning of that reading."""
        for fuel, emission in named:
            self.emit_validation_error(
                state,
                ValidationSeverity.WARNING,
                str(PlexosClass.FUEL),
                fuel,
                message.format(emission=emission),
                attribute=PlexosProperty.PRODUCTION_RATE,
            )
        _warn(warning, [fuel for fuel, _ in named])


def _warn(template: str, names: list[str]) -> None:
    """One warning for one reading, naming a few of the components it holds."""
    if names:
        log.warning(template, len(names), name_a_few(sorted(names)))


class _HeatRateReading(NamedTuple):
    """One generator of a heat rate reading: the fuel it burns, and the property it read."""

    name: str
    fuel: str
    plexos_property: str


def _list_generators_without_a_heat_rate(lookups: Lookups) -> list[_HeatRateReading]:
    """Each generator that names a fuel and reads a heat rate of zero, or none at all.

    A heat rate below zero removes no term of the marginal cost, so it takes the reading of
    its own and never this one.
    """
    return sorted(
        _build_heat_rate_reading(name, fuels[0], lookups)
        for name, fuels in lookups.gen_fuels.items()
        if fuels
        and not _has_heat_rate(lookups.gen_props.get(name, {}))
        and not _is_below_zero(_find_heat_rate(lookups.gen_props.get(name, {})))
    )


def _list_generators_with_a_negative_heat_rate(lookups: Lookups) -> list[_HeatRateReading]:
    """Each generator that names a fuel and reads a heat rate below zero, with that fuel."""
    return sorted(
        _build_heat_rate_reading(name, fuels[0], lookups)
        for name, fuels in lookups.gen_fuels.items()
        if fuels and _is_below_zero(_find_heat_rate(lookups.gen_props.get(name, {})))
    )


def _build_heat_rate_reading(name: str, fuel: str, lookups: Lookups) -> _HeatRateReading:
    """One generator of a reading, against the heat rate property that the value came from."""
    return _HeatRateReading(name, fuel, _choose_heat_rate_property(lookups.gen_props.get(name, {})))


def _choose_heat_rate_property(properties: dict[str, float]) -> str:
    """The heat rate property the translation read, or Heat Rate where it states none."""
    heat_rate = read_heat_rate(properties)
    return heat_rate.property_name if heat_rate is not None else PlexosProperty.HEAT_RATE


def _is_below_zero(stated: float | None) -> bool:
    """Whether the model states this value, and states it below zero."""
    return stated is not None and stated < 0.0


def _find_heat_rate(properties: dict[str, float]) -> float | None:
    """The heat rate the translation reads, which is the first one the generator states.

    A generator that states a Heat Rate Base alone reads the base spread over its rated
    capacity, so the rate it burns its fuel at is that average.
    """
    heat_rate = read_heat_rate(properties)
    return heat_rate.value if heat_rate is not None else None


def _has_heat_rate(properties: dict[str, float]) -> bool:
    """Whether the heat rate that the translation reads states a value above zero.

    The translation reads the first heat rate that the generator states, so a Heat Rate Incr
    of 0 prices the fuel at 0 whatever the Heat Rate of the same generator says. A heat rate
    of zero burns no fuel, so it costs the generator what an absent heat rate costs it.
    """
    stated = _find_heat_rate(properties)
    return stated is not None and stated > 0.0


def _find_burnt_fuel(name: str, lookups: Lookups) -> str | None:
    """The fuel the translation burns for one generator, which is the first one it names.

    The translation burns the fuel at every heat rate the generator states, so a heat rate
    below zero burns it too. A heat rate of zero reads no fuel at all, because the fuel term
    multiplies by it.
    """
    fuels = lookups.gen_fuels.get(name, [])
    if not fuels or not _is_burnt(lookups.gen_props.get(name, {})):
        return None
    return fuels[0]


def _is_burnt(properties: dict[str, float]) -> bool:
    """Whether the heat rate that the translation reads burns the fuel at all."""
    stated = _find_heat_rate(properties)
    return stated is not None and stated != 0.0


def _list_burnt_fuels(lookups: Lookups) -> list[str]:
    """The fuel each generator of the model burns, one entry for each generator."""
    burnt = (_find_burnt_fuel(name, lookups) for name in lookups.gen_fuels)
    return [fuel for fuel in burnt if fuel is not None]


def _build_unpriced_fuel_users(lookups: Lookups) -> dict[str, int]:
    """How many generators burn each fuel that states no price at all, by fuel name."""
    counts: dict[str, int] = {}
    for fuel in _list_burnt_fuels(lookups):
        if not _has_price(fuel, lookups):
            counts[fuel] = counts.get(fuel, 0) + 1
    return counts


def _has_price(fuel: str, lookups: Lookups) -> bool:
    """Whether the model prices one fuel, as a value of its own or as a staged series."""
    if fuel in lookups.dated_fuel_prices:
        return True
    return PlexosProperty.PRICE in lookups.fuel_props.get(fuel, {})


def _list_fuels_without_a_production_rate(lookups: Lookups) -> list[tuple[str, str]]:
    """Each priced fuel that names an Emission and states no production rate at all, or zero."""
    return _list_priced_fuels(lookups, lambda rate: rate == 0.0)


def _list_fuels_with_a_negative_production_rate(lookups: Lookups) -> list[tuple[str, str]]:
    """Each priced fuel that names an Emission and states a production rate below zero."""
    return _list_priced_fuels(lookups, lambda rate: rate < 0.0)


def _list_priced_fuels(
    lookups: Lookups, wants_rate: Callable[[float], bool]
) -> list[tuple[str, str]]:
    """Each priced fuel that names an Emission and whose production rate `wants_rate` keeps."""
    return sorted(
        (fuel, lookups.fuel_to_emission[fuel])
        for fuel in set(_list_burnt_fuels(lookups))
        if fuel in lookups.fuel_to_emission
        and _has_price(fuel, lookups)
        and wants_rate(lookups.fuel_props.get(fuel, {}).get(PlexosProperty.PRODUCTION_RATE, 0.0))
    )
