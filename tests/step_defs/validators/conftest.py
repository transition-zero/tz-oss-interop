from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from interop_testing.builders.sienna_documents import (
    sienna_extensions_filename,
    sienna_h5_filename,
)
from interop_testing.builders.sienna_systems import SiennaSystemBuilder
from pytest_bdd import parsers, when

from tests.step_defs.conftest import invoke_validate

_SYSTEM_PATH = Path("inputs/system.json")


@pytest.fixture(autouse=True)
def pipeline_user_mappings() -> None:
    """Provide a minimal user_mappings.yaml for the validator runs.

    The pypsa-to-sienna pipeline's translation step declares a CarrierMappings requirement, so
    `validate` loads a user mappings file even though the validators themselves do not use it.
    A minimal file satisfies the loader; validate never runs the translation step.
    """
    Path("user_mappings.yaml").write_text(
        yaml.dump(
            {
                "carriers": [
                    {
                        "pypsa_carrier": "coal",
                        "sienna_component_type": "ThermalStandard",
                        "sienna_fuel_type": "COAL",
                        "sienna_prime_mover_type": "ST",
                    }
                ]
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )


@when(parsers.parse('I validate the Sienna system against the pipeline "{pipeline}"'))
def run_validate_sienna(
    monkeypatch: pytest.MonkeyPatch,
    sienna_system_builder: SiennaSystemBuilder,
    pipeline: str,
) -> None:
    """Write the built system and its companions, then run validate over them."""
    sienna_system_builder.save(_SYSTEM_PATH)
    directory = _SYSTEM_PATH.parent
    sidecar = directory / sienna_extensions_filename(_SYSTEM_PATH)
    answers: dict[str, str] = {
        "source_system_json_path": str(_SYSTEM_PATH),
        "source_time_series_h5_path": str(directory / sienna_h5_filename(_SYSTEM_PATH)),
    }
    if sidecar.is_file():
        answers["source_extensions_json_path"] = str(sidecar)
    invoke_validate(monkeypatch, "sienna", "osemosys-csv", pipeline, **answers)


@when(parsers.parse('I run validate against "{nc_path}" pipeline "{pipeline}"'))
def run_validate_pypsa(
    monkeypatch: pytest.MonkeyPatch,
    nc_path: str,
    pipeline: str,
) -> None:
    invoke_validate(
        monkeypatch,
        "pypsa",
        "sienna",
        pipeline,
        user_mappings_path="user_mappings.yaml",
        source_path=str(Path(nc_path)),
    )
