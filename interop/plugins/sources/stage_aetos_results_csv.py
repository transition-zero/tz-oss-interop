"""Stage the published AETOS results CSV beside the canonical stage of the model that made it.

The results step needs the output activity ratios, the carrier of each fuel and the units of
the model, so this source stages the otoole model as `stage_osemosys_csv` does.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import polars as pl
from pydantic import BaseModel, Field

from interop.core.pipeline import StagedSource, State
from interop.plugins.shared.constants import Framework
from interop.plugins.shared.csv_input import CSV_RECORD
from interop.plugins.shared.osemosys_sienna_translations._canonical import list_model_years
from interop.plugins.shared.parse_faults import ParseFaults
from interop.plugins.shared.text_repair import repair_text_bytes
from interop.plugins.shared.yearly_results_csv_constants import (
    YEARLY_RESULTS_KEY,
    YEARLY_RESULTS_STAGING_PARQUET,
)
from interop.plugins.shared.yearly_results_csv_rows import (
    ReportedSource,
    find_value_count,
    parse_results_rows,
    report_left_out_rows,
)
from interop.plugins.sources.stage_osemosys_csv import StageOsemosysCsv, StageOsemosysCsvParams
from interop.ports.errors import MissingInputError, UserInputError
from interop.ports.outbound.filesystem import InputFile

_RESULTS_CSV_DESCRIPTION = "results CSV"


class StageAetosResultsCsvParams(StageOsemosysCsvParams):
    results_csv_path: InputFile = Field(
        description="the published results CSV, with one value for each model year in a row"
    )
    first_year: int = Field(description="the model year of the first value in each row")


# The plugin inheritance lint follows bases in this directory only, so name StagedSource too.
class StageAetosResultsCsv(StageOsemosysCsv, StagedSource):
    name: ClassVar[str] = "stage_aetos_results_csv"
    params_schema: ClassVar[type[BaseModel] | None] = StageAetosResultsCsvParams
    prefix: ClassVar[str] = "aetos"

    def load_into_state(self, params: BaseModel | None, staging_dir: Path) -> State:
        results_params = _require_results_params(params)
        state = super().load_into_state(results_params, staging_dir)
        model_years = list_model_years(state)
        _reject_unknown_first_year(model_years, results_params.first_year)
        faults = self._faults.build_faults(str(results_params.results_csv_path))
        raw = self._read_results_csv(results_params.results_csv_path, faults)
        value_years = _list_value_years(model_years, results_params.first_year)
        _reject_wrong_first_year(model_years, value_years, find_value_count(raw))
        parsed = parse_results_rows(raw, value_years)
        report_left_out_rows(parsed, ReportedSource(Framework.AETOS, self._recorder))
        state.source_time_series[YEARLY_RESULTS_KEY] = _write_rows(parsed.rows, staging_dir)
        # The model files are read before this one, so this file's faults join the state here.
        state.validation_errors.extend(faults.errors)
        return state

    def _read_results_csv(self, results_csv_path: Path | str, faults: ParseFaults) -> bytes:
        if not self._fs.can_read(results_csv_path):
            raise MissingInputError(self.name, _RESULTS_CSV_DESCRIPTION, f"{results_csv_path}")
        raw = repair_text_bytes(self._fs.read_bytes(results_csv_path), faults, CSV_RECORD).data
        faults.warn()
        if not raw.strip():
            raise UserInputError(
                f"Source node {self.name!r} read an empty {_RESULTS_CSV_DESCRIPTION}: "
                f"{results_csv_path}. Check that the solve wrote its results to this file."
            )
        return raw


def _require_results_params(params: BaseModel | None) -> StageAetosResultsCsvParams:
    if not isinstance(params, StageAetosResultsCsvParams):
        raise TypeError(
            f"{StageAetosResultsCsv.__name__} requires {StageAetosResultsCsvParams.__name__}, "
            f"got {type(params).__name__}"
        )
    return params


def _reject_unknown_first_year(model_years: list[int], first_year: int) -> None:
    if first_year not in model_years:
        stated = ", ".join(str(year) for year in model_years) or "none"
        raise UserInputError(
            f"first_year is {first_year}, which is not a year of the model. "
            f"The model years are: {stated}."
        )


def _reject_wrong_first_year(
    model_years: list[int], value_years: list[int], value_count: int | None
) -> None:
    """Stop where the rows hold a number of values that a different first_year gives."""
    if value_count is None or value_count == len(value_years):
        return
    fits = (
        f" The values fit first_year {model_years[-value_count]}."
        if 0 < value_count <= len(model_years)
        else ""
    )
    raise UserInputError(
        f"first_year is {value_years[0]}, so each row of the results CSV must hold "
        f"{len(value_years)} value(s), one for each model year from {value_years[0]}. The rows "
        f"of TotalCapacityAnnual, NewCapacity, TotalAnnualTechnologyActivityByMode and "
        f"AnnualEmissions hold {value_count}.{fits}"
    )


def _list_value_years(model_years: list[int], first_year: int) -> list[int]:
    """The model years from `first_year` on, which the value fields of a row follow."""
    return [year for year in model_years if year >= first_year]


def _write_rows(rows: pl.DataFrame, staging_dir: Path) -> pl.LazyFrame:
    path = staging_dir / YEARLY_RESULTS_STAGING_PARQUET
    path.parent.mkdir(parents=True, exist_ok=True)
    rows.write_parquet(path)
    return pl.scan_parquet(path)
