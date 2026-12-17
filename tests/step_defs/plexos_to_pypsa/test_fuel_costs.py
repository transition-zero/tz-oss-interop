"""The fuel cost of a generator that states a base rate or several fuels."""

from pathlib import Path

from pytest_bdd import scenarios

FEATURE = (
    Path(__file__).resolve().parents[2] / "features" / "plexos_to_pypsa" / "fuel_costs.feature"
)
scenarios(str(FEATURE))
