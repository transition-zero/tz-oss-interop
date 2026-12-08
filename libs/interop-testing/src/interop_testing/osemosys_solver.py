"""Read a written OSeMOSYS model with the tools that a user of one reads it with.

A scenario that asserts on the written CSV files proves the rule that the author wrote into
it. It cannot find the rule that nobody wrote yet, because GNU MathProg states the arithmetic
and the scenario states only the text. So this module hands the written model to otoole and
to `glpsol`, and a model that those two refuse fails the scenario.

`otoole` turns the CSV directory into the GNU MathProg data file. `glpsol` reads that data
file together with the stock model file: `--check` generates the model and stops, and a plain
run solves it. Neither command ships with this harness, and `list_absent_commands` names each
one that an environment leaves out.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

# The two commands that read a written model. Neither is a Python import: a user of the
# written model runs both from a shell, and the gate runs what the user runs.
OTOOLE_COMMAND = "otoole"
GLPSOL_COMMAND = "glpsol"

# The model file writes its result files into this directory of the working directory, and
# it states the name itself, so a solve that finds no such directory stops after it solves.
RESULTS_DIRECTORY = "results"
# The one file that the postsolve of the stock model file writes under that directory.
RESULTS_FILENAME = "SelectedResults.csv"

# What glpsol prints once it holds every value of the model. `--check` stops here.
_GENERATED_MESSAGE = "Model has been successfully generated"
# What glpsol prints once the postsolve of the model file has written its results.
_PROCESSED_MESSAGE = "Model has been successfully processed"
# glpsol leaves its exit code at 0 for a model that holds no feasible point, so an exit code
# alone proves no solve. Each line that states a solved model holds this word, and no line
# that states a failure holds it: GNU GLPK writes "OPTIMAL LP SOLUTION FOUND", or
# "INTEGER OPTIMAL SOLUTION FOUND", against "PROBLEM HAS NO PRIMAL FEASIBLE SOLUTION".
_OPTIMAL_MESSAGE = "OPTIMAL"

# A model of a scenario holds one region and a few hours, so five minutes is many times over.
_RUN_TIMEOUT_SECONDS = 300
# Enough of the output to carry the fault, and little enough to read in a test report.
_REPORTED_LINES = 25

_FAILED_MESSAGE = "`{command}` stopped with the exit code {code}:\n\n{output}"
_NO_MESSAGE = "`{command}` printed no `{expected}`:\n\n{output}"
_NO_RESULTS_MESSAGE = "`{command}` wrote no results in `{path}`:\n\n{output}"


class OsemosysModelError(AssertionError):
    """The written model did not get through otoole and GNU MathProg."""


def list_absent_commands() -> list[str]:
    """Each command of this module that the environment does not hold, in the order above."""
    commands = (OTOOLE_COMMAND, GLPSOL_COMMAND)
    return [command for command in commands if shutil.which(command) is None]


def write_osemosys_datafile(csv_dir: Path, config_path: Path, datafile_path: Path) -> None:
    """Turn a written CSV model into the GNU MathProg data file that glpsol reads."""
    datafile_path.parent.mkdir(parents=True, exist_ok=True)
    converted = _list_absolute_paths(csv_dir, datafile_path, config_path)
    arguments = [OTOOLE_COMMAND, "convert", "csv", "datafile", *converted]
    _read_command_output(arguments, datafile_path.parent)


def reject_unheld_osemosys_model(model_file: Path, datafile_path: Path) -> None:
    """Raise where GNU MathProg does not hold the model and refuses to generate it.

    Generating the model runs every check that a solve runs first.
    """
    model, datafile = _list_absolute_paths(model_file, datafile_path)
    arguments = [GLPSOL_COMMAND, "-m", model, "-d", datafile, "--check"]
    output = _read_command_output(arguments, datafile_path.parent)
    _reject_absent_message(output, _GENERATED_MESSAGE, arguments)


def solve_osemosys_model(model_file: Path, datafile_path: Path, run_dir: Path) -> None:
    """Solve the model under GNU MathProg, and write its results under the run directory."""
    results = run_dir / RESULTS_DIRECTORY
    results.mkdir(parents=True, exist_ok=True)
    model, datafile = _list_absolute_paths(model_file, datafile_path)
    arguments = [GLPSOL_COMMAND, "-m", model, "-d", datafile]
    output = _read_command_output(arguments, run_dir)
    _reject_absent_message(output, _OPTIMAL_MESSAGE, arguments)
    _reject_absent_message(output, _PROCESSED_MESSAGE, arguments)
    _reject_absent_results(results / RESULTS_FILENAME, arguments, output)


def _reject_absent_results(written: Path, arguments: Sequence[str], output: str) -> None:
    """A solve that reached its optimum runs the postsolve, which writes this file."""
    if written.is_file() and written.stat().st_size > 0:
        return
    note = _NO_RESULTS_MESSAGE.format(
        command=_build_command_note(arguments), path=written, output=_build_tail(output)
    )
    raise OsemosysModelError(note)


def _list_absolute_paths(*paths: Path) -> list[str]:
    """Each path in full, because each command below runs in a directory of its own."""
    return [str(path.resolve()) for path in paths]


def _read_command_output(arguments: Sequence[str], run_dir: Path) -> str:
    """What one command of the gate printed, or a stop that carries that output."""
    finished = _read_finished_command(arguments, run_dir)
    output = f"{finished.stdout}{finished.stderr}"
    if finished.returncode != 0:
        raise OsemosysModelError(_build_failed_note(arguments, finished.returncode, output))
    return output


def _read_finished_command(
    arguments: Sequence[str], run_dir: Path
) -> subprocess.CompletedProcess[str]:
    """One command of the gate, run to its end, whatever it returned."""
    return subprocess.run(
        arguments,
        cwd=run_dir,
        capture_output=True,
        text=True,
        timeout=_RUN_TIMEOUT_SECONDS,
        check=False,
    )


def _reject_absent_message(output: str, expected: str, arguments: Sequence[str]) -> None:
    """Stop where the output leaves out the line that states the command got through."""
    if expected in output:
        return
    raise OsemosysModelError(
        _NO_MESSAGE.format(
            command=_build_command_note(arguments), expected=expected, output=_build_tail(output)
        )
    )


def _build_failed_note(arguments: Sequence[str], exit_code: int, output: str) -> str:
    return _FAILED_MESSAGE.format(
        command=_build_command_note(arguments), code=exit_code, output=_build_tail(output)
    )


def _build_command_note(arguments: Sequence[str]) -> str:
    return " ".join(arguments)


def _build_tail(output: str) -> str:
    """The last lines of the output, which hold the fault that stopped the command."""
    return "\n".join(output.splitlines()[-_REPORTED_LINES:])
