"""The carriers of a PyPSA network, over both PLEXOS routes."""

from pathlib import Path

from pytest_bdd import scenarios

FEATURE = Path(__file__).resolve().parents[2] / "features" / "plexos_to_pypsa" / "carriers.feature"
scenarios(str(FEATURE))
