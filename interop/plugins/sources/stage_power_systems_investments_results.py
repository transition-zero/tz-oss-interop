"""Stage the output of a PowerSystemsInvestments.jl solve beside the series document it solved.

The solve indexes its investment periods from one and states each hour of a representative day
once. The series document beside the portfolio, ``portfolio_series.json``, states the period of
each year and the weight of each representative day, so the step can give each period its year
and each hour its weight.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import ClassVar, NamedTuple

import polars as pl
from pydantic import BaseModel, Field, ValidationError

from interop.core.pipeline import StagedSource, State
from interop.plugins.shared.constants import SECONDS_PER_HOUR
from interop.plugins.shared.csv_input import has_readable_column, read_csv_tolerantly
from interop.plugins.shared.json_input import read_json_object
from interop.plugins.shared.parse_faults import ParseFaultLog
from interop.plugins.shared.power_systems_investments_results_constants import (
    HOUR_WEIGHTS_KEY,
    INVESTMENT_RESULT_CSVS,
    INVESTMENT_RESULTS_KEY,
    OBJECTIVE_KEY,
    OBJECTIVE_VALUE_COLUMN,
    OPERATIONS_RESULT_CSVS,
    OPERATIONS_RESULTS_KEY,
    OPTIMIZER_STATS_CSV,
    PERIOD_YEARS_KEY,
    STORAGE_TECHNOLOGIES,
    SUPPLY_TECHNOLOGIES,
    TRANSPORT_TECHNOLOGIES,
    UNIT_SIZES_KEY,
    ResultCsvs,
    ResultsCsvCol,
    StagedResultCol,
)
from interop.plugins.shared.power_systems_investments_schema import (
    PortfolioComponent,
    PortfolioEnvelope,
)
from interop.ports.errors import MissingInputError, UserInputError
from interop.ports.outbound.expansion import (
    INVESTMENT_FORMULATIONS,
    InvestmentTreatment,
    OperationalSlice,
    PortfolioSeries,
)
from interop.ports.outbound.filesystem import (
    FilesystemPort,
    InputDirectory,
    InputFile,
)

_STAGING_SUBDIR = "power_systems_investments_results"
_RESULTS_DIR_DESCRIPTION = "expansion results directory"
_SERIES_DESCRIPTION = "series document"
_PORTFOLIO_DESCRIPTION = "portfolio"
_INTEGER_FORMULATION = INVESTMENT_FORMULATIONS[InvestmentTreatment.INTEGER]
_FIRST_PERIOD = 1
_DATE_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S%.f"

_INVESTMENT_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    StagedResultCol.RESULT: pl.Utf8,
    StagedResultCol.TECHNOLOGY: pl.Utf8,
    StagedResultCol.FORMULATION: pl.Utf8,
    StagedResultCol.COMPONENT: pl.Utf8,
    StagedResultCol.PERIOD: pl.Int64,
    StagedResultCol.VALUE: pl.Float64,
}
_OPERATIONS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    StagedResultCol.RESULT: pl.Utf8,
    StagedResultCol.TECHNOLOGY: pl.Utf8,
    StagedResultCol.COMPONENT: pl.Utf8,
    StagedResultCol.SNAPSHOT: pl.Datetime("us"),
    StagedResultCol.VALUE: pl.Float64,
}
_UNIT_SIZES_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    StagedResultCol.TECHNOLOGY: pl.Utf8,
    StagedResultCol.COMPONENT: pl.Utf8,
    StagedResultCol.UNIT_SIZE: pl.Float64,
}

# The technology part of each result file name that a portfolio type can take.
_FILE_TECHNOLOGIES: dict[str, tuple[str, ...]] = {
    PortfolioComponent.SUPPLY_TECHNOLOGY: SUPPLY_TECHNOLOGIES,
    PortfolioComponent.STORAGE_TECHNOLOGY: STORAGE_TECHNOLOGIES,
    PortfolioComponent.AGGREGATE_TRANSPORT_TECHNOLOGY: TRANSPORT_TECHNOLOGIES,
}


class StagePowerSystemsInvestmentsResultsParams(BaseModel):
    results_dir: InputDirectory = Field(description="the directory that the expansion solve wrote")
    series_json_path: InputFile = Field(
        description="the series document beside the portfolio that the solve read"
    )
    portfolio_json_path: InputFile = Field(
        description=(
            "the portfolio that the solve read; an integer solve reads the unit size of each "
            "technology from it"
        )
    )


class ResultFile(NamedTuple):
    """One file that the solve can write: its result, technology, formulation and path."""

    result: str
    technology: str
    formulation: str
    path: str


class _ComponentType(BaseModel):
    type: str


class _PortfolioTechnology(BaseModel):
    """One component of the portfolio envelope, with the MW of one unit that it builds."""

    name: str
    metadata: _ComponentType = Field(validation_alias=PortfolioEnvelope.METADATA_KEY)
    unit_size: float | None = None
    unit_size_discharge: float | None = None

    @property
    def build_unit_size(self) -> float | None:
        """The MW of one unit: the discharge power of a storage technology, else the unit size."""
        if self.metadata.type == PortfolioComponent.STORAGE_TECHNOLOGY:
            return self.unit_size_discharge
        return self.unit_size


class _PortfolioData(BaseModel):
    components: list[_PortfolioTechnology]


class _Portfolio(BaseModel):
    data: _PortfolioData


class StagePowerSystemsInvestmentsResults(StagedSource):
    name: ClassVar[str] = "stage_power_systems_investments_results"
    params_schema: ClassVar[type[BaseModel] | None] = StagePowerSystemsInvestmentsResultsParams
    prefix: ClassVar[str] = "power-systems-investments-results"

    def __init__(self, fs: FilesystemPort) -> None:
        self._fs = fs
        self._faults = ParseFaultLog(self.name)

    def load_into_state(self, params: BaseModel | None, staging_dir: Path) -> State:
        if not isinstance(params, StagePowerSystemsInvestmentsResultsParams):
            raise TypeError(
                f"{type(self).__name__} requires "
                f"{StagePowerSystemsInvestmentsResultsParams.__name__}, "
                f"got {type(params).__name__}"
            )
        # One run of a source is one report, so each run starts its own log.
        self._faults = ParseFaultLog(self.name)
        series = self._read_series_document(params.series_json_path, self._faults)
        investment = self._read_results(
            params.results_dir, INVESTMENT_RESULT_CSVS, _reshape_investment_rows
        )
        operations = self._read_results(
            params.results_dir, OPERATIONS_RESULT_CSVS, _reshape_operations_rows
        )
        if not investment.has_result_file and not operations.has_result_file:
            raise MissingInputError(self.name, _RESULTS_DIR_DESCRIPTION, f"{params.results_dir}")
        unit_sizes = (
            _build_unit_sizes(self._read_portfolio(params.portfolio_json_path, self._faults))
            if _has_unit_counts(investment.frames)
            else []
        )
        directory = staging_dir / _STAGING_SUBDIR
        directory.mkdir(parents=True, exist_ok=True)
        topology = {
            INVESTMENT_RESULTS_KEY: _write(
                investment.frames,
                _INVESTMENT_SCHEMA,
                directory / f"{INVESTMENT_RESULTS_KEY}.parquet",
            ),
            PERIOD_YEARS_KEY: _write(
                _build_period_years(series), None, directory / f"{PERIOD_YEARS_KEY}.parquet"
            ),
            HOUR_WEIGHTS_KEY: _write(
                _build_hour_weights(series), None, directory / f"{HOUR_WEIGHTS_KEY}.parquet"
            ),
            UNIT_SIZES_KEY: _write(
                unit_sizes, _UNIT_SIZES_SCHEMA, directory / f"{UNIT_SIZES_KEY}.parquet"
            ),
            **self._stage_objective(params.results_dir, directory),
        }
        return State(
            staging_dir=staging_dir,
            source_topology=topology,
            source_time_series={
                OPERATIONS_RESULTS_KEY: _write(
                    operations.frames, _OPERATIONS_SCHEMA, directory / "operations.parquet"
                )
            },
            validation_errors=self._faults.errors,
        )

    def _read_series_document(self, path: Path | str, faults: ParseFaultLog) -> PortfolioSeries:
        document = self._read_json(path, _SERIES_DESCRIPTION, faults)
        try:
            return PortfolioSeries.model_validate(document)
        except ValidationError as exc:
            raise UserInputError(
                f"The file at {path} is not a {_SERIES_DESCRIPTION}:\n{exc}"
            ) from exc

    def _read_portfolio(self, path: Path | str, faults: ParseFaultLog) -> _Portfolio:
        document = self._read_json(path, _PORTFOLIO_DESCRIPTION, faults)
        try:
            return _Portfolio.model_validate(document)
        except ValidationError as exc:
            raise UserInputError(
                f"The file at {path} is not a {_PORTFOLIO_DESCRIPTION}:\n{exc}"
            ) from exc

    def _read_json(self, path: Path | str, description: str, faults: ParseFaultLog) -> object:
        if not self._fs.can_read(path):
            raise MissingInputError(self.name, description, f"{path}")
        with self._fs.open_read(path) as handle:
            return read_json_object(handle, faults.build_faults(str(path)))

    def _read_results(
        self,
        results_dir: Path,
        csvs: tuple[ResultCsvs, ...],
        read: Callable[[pl.DataFrame, ResultFile], pl.DataFrame],
    ) -> _ReadResults:
        """Every result file that the solve wrote, each tagged with what its name states.

        A file that states no row gives no frame, and the read still states that the file
        was there, so a directory of empty files is no missing directory.
        """
        frames: list[pl.DataFrame] = []
        found = False
        for result_file in _list_result_files(csvs):
            path = results_dir / result_file.path
            if not self._fs.can_read(path):
                continue
            found = True
            raw = self._read_csv(path)
            if has_readable_column(raw):
                frames.append(read(raw, result_file))
        return _ReadResults(frames, found)

    def _read_csv(self, path: Path) -> pl.DataFrame:
        return read_csv_tolerantly(self._fs.read_bytes(path), self._faults.build_faults(str(path)))

    def _stage_objective(self, results_dir: Path, directory: Path) -> dict[str, pl.LazyFrame]:
        path = results_dir / OPTIMIZER_STATS_CSV
        if not self._fs.can_read(path):
            return {}
        stats = self._read_csv(path)
        if OBJECTIVE_VALUE_COLUMN not in stats.columns or stats.is_empty():
            return {}
        objective = stats.select(pl.col(OBJECTIVE_VALUE_COLUMN).cast(pl.Float64).head(1))
        return {OBJECTIVE_KEY: _write([objective], None, directory / f"{OBJECTIVE_KEY}.parquet")}


def _list_result_files(csvs: tuple[ResultCsvs, ...]) -> list[ResultFile]:
    return [
        ResultFile(str(result_csvs.result), technology, formulation, relative)
        for result_csvs in csvs
        for formulation in result_csvs.formulations
        for technology, relative in result_csvs._replace(formulations=(formulation,)).list_paths()
    ]


def _reshape_investment_rows(raw: pl.DataFrame, result_file: ResultFile) -> pl.DataFrame:
    return raw.select(
        pl.lit(result_file.result).alias(StagedResultCol.RESULT),
        pl.lit(result_file.technology).alias(StagedResultCol.TECHNOLOGY),
        pl.lit(result_file.formulation).alias(StagedResultCol.FORMULATION),
        pl.col(ResultsCsvCol.NAME).cast(pl.Utf8).alias(StagedResultCol.COMPONENT),
        pl.col(ResultsCsvCol.TIME_INDEX).cast(pl.Int64).alias(StagedResultCol.PERIOD),
        pl.col(ResultsCsvCol.VALUE).cast(pl.Float64).alias(StagedResultCol.VALUE),
    )


def _reshape_operations_rows(raw: pl.DataFrame, result_file: ResultFile) -> pl.DataFrame:
    return raw.select(
        pl.lit(result_file.result).alias(StagedResultCol.RESULT),
        pl.lit(result_file.technology).alias(StagedResultCol.TECHNOLOGY),
        pl.col(ResultsCsvCol.NAME).cast(pl.Utf8).alias(StagedResultCol.COMPONENT),
        pl.col(ResultsCsvCol.DATE_TIME)
        .cast(pl.Utf8)
        .str.to_datetime(_DATE_TIME_FORMAT, time_unit="us")
        .alias(StagedResultCol.SNAPSHOT),
        pl.col(ResultsCsvCol.VALUE).cast(pl.Float64).alias(StagedResultCol.VALUE),
    )


class _ReadResults(NamedTuple):
    """The frames one group of result files gave, and whether the directory held one at all."""

    frames: list[pl.DataFrame]
    has_result_file: bool


def _has_unit_counts(investment: list[pl.DataFrame]) -> bool:
    """Whether an integer solve wrote a result, whose builds count units rather than MW."""
    return any(
        not frame.is_empty() and frame[StagedResultCol.FORMULATION][0] == _INTEGER_FORMULATION
        for frame in investment
    )


def _build_unit_sizes(portfolio: _Portfolio) -> list[pl.DataFrame]:
    """The MW of one unit of each technology, under each file name its type can take."""
    rows = [
        (technology, component.name, component.build_unit_size)
        for component in portfolio.data.components
        for technology in _FILE_TECHNOLOGIES.get(component.metadata.type, ())
    ]
    keys = [StagedResultCol.TECHNOLOGY, StagedResultCol.COMPONENT]
    # A name that one type states twice has no one unit size, so neither row is kept.
    table = pl.DataFrame(rows, schema=_UNIT_SIZES_SCHEMA, orient="row").unique(keys, keep="none")
    return [table]


def _build_period_years(series: PortfolioSeries) -> list[pl.DataFrame]:
    """The year of each investment period, which the solve indexes from one in order."""
    return [
        pl.DataFrame(
            {
                StagedResultCol.PERIOD: [
                    _FIRST_PERIOD + index for index in range(len(series.periods))
                ],
                StagedResultCol.YEAR: [period.start.year for period in series.periods],
            },
            schema={StagedResultCol.PERIOD: pl.Int64, StagedResultCol.YEAR: pl.Int32},
        )
    ]


class SliceHour(NamedTuple):
    """One hour of one slice that the solve ran, and the weight and length of its value."""

    snapshot: datetime
    year: int
    representative_day: int
    weight: float
    hours: float


def _build_hour_weights(series: PortfolioSeries) -> list[pl.DataFrame]:
    """Each hour of each slice that the solve ran, in the order the solve reads the slices."""
    value_hours = _list_value_hours(series)
    rows = [
        hour
        for one in series.list_slices()
        for hour in _list_slice_hours(one, value_hours[(one.year, one.rep_day)])
    ]
    return [
        pl.DataFrame(
            rows,
            schema={
                StagedResultCol.SNAPSHOT: pl.Datetime("us"),
                StagedResultCol.YEAR: pl.Int32,
                StagedResultCol.REPRESENTATIVE_DAY: pl.Int64,
                StagedResultCol.WEIGHT: pl.Float64,
                StagedResultCol.HOURS: pl.Float64,
            },
            orient="row",
        )
    ]


def _list_value_hours(series: PortfolioSeries) -> dict[tuple[str, int], float]:
    """The hours that one value of each slice lasts, from the first record of the slice."""
    value_hours: dict[tuple[str, int], float] = {}
    for record in series.records:
        value_hours.setdefault(
            (record.year, record.rep_day), record.resolution_seconds / SECONDS_PER_HOUR
        )
    return value_hours


def _list_slice_hours(one: OperationalSlice, value_hours: float) -> list[SliceHour]:
    return [
        SliceHour(snapshot, int(one.year), one.rep_day, one.weight, value_hours)
        for snapshot in one.timestamps
    ]


def _write(
    frames: list[pl.DataFrame],
    schema: dict[str, pl.DataType | type[pl.DataType]] | None,
    path: Path,
) -> pl.LazyFrame:
    table = pl.concat(frames) if frames else pl.DataFrame(schema=schema)
    table.write_parquet(path)
    return pl.scan_parquet(path)
