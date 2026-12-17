"""A Region's demand over the Nodes it holds, over both PLEXOS routes."""

from pathlib import Path

from pytest_bdd import scenarios

FEATURE = (
    Path(__file__).resolve().parents[2]
    / "features"
    / "plexos_to_pypsa"
    / "region_demand_split.feature"
)
scenarios(str(FEATURE))
