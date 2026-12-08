"""pytest-bdd vocabulary for reading a written OSeMOSYS model with otoole and glpsol.

Loading this plugin adds two `Then` steps. Each one needs the `otoole` command, the `glpsol`
command and a cached copy of the stock OSeMOSYS model file. A scenario that reaches one of
the steps with any of the three absent is left out, so a clone that holds none of them still
runs the rest of the suite.

Set `INTEROP_REQUIRE_OSEMOSYS_SOLVER` to make an absent tool fail the scenario instead. CI
sets it, because there an absent tool is a fault of the job and not of the machine.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import NoReturn

import pytest
from pytest_bdd import parsers, then

from interop_testing.osemosys_model_file import OSEMOSYS_TAG, find_osemosys_model_file
from interop_testing.osemosys_solver import (
    GLPSOL_COMMAND,
    OTOOLE_COMMAND,
    list_absent_commands,
    reject_unheld_osemosys_model,
    solve_osemosys_model,
    write_osemosys_datafile,
)

# Set where the gate must run, so an absent tool reports a failure and not a silent pass.
REQUIRE_SOLVER_VARIABLE = "INTEROP_REQUIRE_OSEMOSYS_SOLVER"
# Each value of that variable that leaves the gate optional, with the empty value among them.
_OPTIONAL_VALUES = frozenset({"", "0", "false", "no"})
# Names the stock model file for a developer who keeps it outside the cache.
MODEL_FILE_VARIABLE = "INTEROP_OSEMOSYS_MODEL_FILE"

# Beside the model it came from, so a failed scenario leaves it where the output sits.
_DATAFILE_NAME = "model.txt"
_NO_COMMAND_NOTE = "the solve gate needs {commands}, which this environment does not hold"
_NO_MODEL_FILE_NOTE = (
    "the solve gate needs the stock OSeMOSYS {tag} model file, and no copy is cached. Run "
    "`make osemosys-model-file`, or name a copy in {variable}."
)


@pytest.fixture
def osemosys_commands() -> tuple[str, str]:
    """The two commands that read a written model, once this environment holds both."""
    absent = list_absent_commands()
    if absent:
        _reject_absent_tool(_NO_COMMAND_NOTE.format(commands=" and ".join(absent)))
    return OTOOLE_COMMAND, GLPSOL_COMMAND


@pytest.fixture
def osemosys_model_file(
    request: pytest.FixtureRequest,
    osemosys_commands: tuple[str, str],
) -> Path:
    """The stock model file that the gate reads a written model with."""
    named = os.environ.get(MODEL_FILE_VARIABLE)
    found = Path(named) if named else find_osemosys_model_file(request.config.rootpath)
    if found is None or not found.is_file():
        note = _NO_MODEL_FILE_NOTE.format(tag=OSEMOSYS_TAG, variable=MODEL_FILE_VARIABLE)
        _reject_absent_tool(note)
    return found


@then(
    parsers.parse(
        'the otoole model of config "{config_path}" and directory "{csv_dir}" '
        "loads under GNU MathProg"
    )
)
def assert_written_model_loads(config_path: str, csv_dir: str, osemosys_model_file: Path) -> None:
    """GNU MathProg holds every value of the model and generates it."""
    datafile = _write_datafile(Path(config_path), Path(csv_dir))
    reject_unheld_osemosys_model(osemosys_model_file, datafile)


@then(
    parsers.parse(
        'the otoole model of config "{config_path}" and directory "{csv_dir}" '
        "solves under GNU MathProg"
    )
)
def assert_written_model_solves(config_path: str, csv_dir: str, osemosys_model_file: Path) -> None:
    """GNU MathProg generates the model, solves it and writes its results."""
    config = Path(config_path)
    datafile = _write_datafile(config, Path(csv_dir))
    solve_osemosys_model(osemosys_model_file, datafile, config.parent)


def _write_datafile(config_path: Path, csv_dir: Path) -> Path:
    """The GNU MathProg data file of one written model, beside the model that it came from."""
    datafile = config_path.parent / _DATAFILE_NAME
    write_osemosys_datafile(csv_dir, config_path, datafile)
    return datafile


def _reject_absent_tool(note: str) -> NoReturn:
    """Stop the scenario where a tool of the gate is absent: leave it out, or fail it.

    The caller reaches this only where a tool is absent, so the call never returns.

    A value of `0`, `false` or `no` under the variable states that the gate may skip, so a
    shell that sets the variable to that value reads as a shell that sets none.
    """
    if os.environ.get(REQUIRE_SOLVER_VARIABLE, "").strip().lower() not in _OPTIONAL_VALUES:
        raise AssertionError(note)
    pytest.skip(note)
