from pathlib import Path

from pytest_bdd import scenarios

FEATURE = (
    Path(__file__).resolve().parents[2] / "features" / "plexos_to_pypsa" / "parse_faults.feature"
)
scenarios(str(FEATURE))
