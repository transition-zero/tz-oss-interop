from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar, NamedTuple

import polars as pl
from pydantic import BaseModel, DirectoryPath

from interop.core.pipeline import StagedSource, State
from interop.plugins.shared.constants import StagedTimeSeriesCol
from interop.plugins.shared.csv_input import has_readable_column, read_csv_tolerantly
from interop.plugins.shared.extensions_sidecar import StagesExtensionsSidecar
from interop.plugins.shared.parse_faults import ParseFaultLog
from interop.plugins.shared.results_constants import ResultsUnit
from interop.plugins.shared.sienna_document import read_system_document
from interop.plugins.shared.sienna_results_constants import (
    OBJECTIVE_VALUE_COLUMN,
    OBJECTIVE_VALUE_FIELD,
    OPTIMIZER_STATS_CSV,
    RESULTS_OBJECTIVE_KEY,
    SNAPSHOT_COLUMN,
    WIDE_RESULT_SERIES,
    ResultSeriesKey,
)
from interop.plugins.sources.stage_sienna_system_json import stage_topology
from interop.ports.errors import MissingInputError
from interop.ports.outbound.filesystem import FilesystemPort, InputFile, Location

_RESULTS_STAGING_SUBDIR = "results"


class _ResultCsv(NamedTuple):
    """One result CSV the solve wrote: the name it states, and the bytes it holds."""

    name: str
    content: bytes


class StageSiennaResultsParams(BaseModel):
    system_json_path: InputFile
    # What the hop before this one set aside; a system this translator did not write has none.
    extensions_json_path: InputFile | None = None
    results_dir: DirectoryPath


class StageSiennaResults(StagesExtensionsSidecar, StagedSource):
    """Stage a PowerSimulations.jl solve output together with its system JSON and extensions.

    The system topology and extensions feed the reused Sienna to PyPSA mapping steps, which
    recover PyPSA names and carriers. The wide solve CSVs are unpivoted to the long
    ``(snapshot, component, value)`` contract and staged lazily, so the normalisation step
    reads them the same way it reads any staged series. The source makes no decisions: sign
    normalisation and the storage out-minus-in are the step's job.
    """

    name: ClassVar[str] = "stage_sienna_results"
    params_schema: ClassVar[type[BaseModel] | None] = StageSiennaResultsParams
    prefix: ClassVar[str] = "sienna-results"

    def __init__(self, fs: FilesystemPort) -> None:
        self._fs = fs

    def load_into_state(self, params: BaseModel | None, staging_dir: Path) -> State:
        if not isinstance(params, StageSiennaResultsParams):
            raise TypeError(
                f"{type(self).__name__} requires {StageSiennaResultsParams.__name__}, "
                f"got {type(params).__name__}"
            )
        if not self._fs.can_read(params.system_json_path):
            raise MissingInputError(self.name, "system JSON", f"{params.system_json_path}")
        faults = ParseFaultLog(self.name)
        system = self._read_system(params.system_json_path, faults)
        topology = stage_topology(system, staging_dir)
        extensions = self._stage_extensions_sidecar(params.extensions_json_path, faults)

        time_series = self._stage_result_series(params.results_dir, staging_dir, faults)
        objective = self._stage_objective_value(params.results_dir, staging_dir, faults)
        if objective is not None:
            topology[RESULTS_OBJECTIVE_KEY] = objective

        return State(
            staging_dir=staging_dir,
            source_topology=topology,
            source_time_series=time_series,
            source_extensions=extensions,
            validation_errors=faults.errors,
        )

    def _read_system(self, system_path: Location, faults: ParseFaultLog) -> dict[str, Any]:
        with self._fs.open_read(system_path) as system_file:
            return read_system_document(system_file, faults.build_faults(str(system_path)))

    def _stage_result_series(
        self, results_dir: Path, staging_dir: Path, faults: ParseFaultLog
    ) -> dict[tuple[str, str], pl.LazyFrame]:
        frames: dict[tuple[str, str], pl.LazyFrame] = {}
        for series in WIDE_RESULT_SERIES:
            found = self._find_first_existing(results_dir, series.candidate_csvs)
            if found is None:
                continue
            staged = self._stage_series_from_wide_csv(found, staging_dir, series.key, faults)
            if staged is not None:
                frames[series.key] = staged
        return frames

    def _find_first_existing(
        self, results_dir: Path, candidate_paths: tuple[str, ...]
    ) -> _ResultCsv | None:
        for candidate in candidate_paths:
            try:
                return _ResultCsv(candidate, self._fs.read_bytes(results_dir / candidate))
            except FileNotFoundError:
                continue
        return None

    def _stage_series_from_wide_csv(
        self, found: _ResultCsv, staging_dir: Path, key: ResultSeriesKey, faults: ParseFaultLog
    ) -> pl.LazyFrame | None:
        """The series the file states, or None where the file states no row at all."""
        wide = read_csv_tolerantly(found.content, faults.build_faults(found.name))
        if not has_readable_column(wide):
            return None
        long = wide.unpivot(
            index=SNAPSHOT_COLUMN,
            variable_name=StagedTimeSeriesCol.COMPONENT,
            value_name=StagedTimeSeriesCol.VALUE,
        ).with_columns(
            pl.col(SNAPSHOT_COLUMN)
            .str.to_datetime(time_unit="us")
            .alias(StagedTimeSeriesCol.SNAPSHOT)
        )
        out = staging_dir / _RESULTS_STAGING_SUBDIR / f"{key.owner_type}__{key.series_name}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        long.select(
            [
                StagedTimeSeriesCol.SNAPSHOT,
                StagedTimeSeriesCol.COMPONENT,
                StagedTimeSeriesCol.VALUE,
            ]
        ).write_parquet(out)
        return pl.scan_parquet(out)

    def _stage_objective_value(
        self, results_dir: Path, staging_dir: Path, faults: ParseFaultLog
    ) -> pl.LazyFrame | None:
        found = self._find_first_existing(results_dir, (OPTIMIZER_STATS_CSV,))
        if found is None:
            return None
        stats = read_csv_tolerantly(found.content, faults.build_faults(found.name))
        if OBJECTIVE_VALUE_COLUMN not in stats.columns or stats.height == 0:
            return None
        value = float(stats[OBJECTIVE_VALUE_COLUMN][0])
        out = staging_dir / _RESULTS_STAGING_SUBDIR / f"objective_{ResultsUnit.COST}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame({OBJECTIVE_VALUE_FIELD: [value]}).write_parquet(out)
        return pl.scan_parquet(out)
