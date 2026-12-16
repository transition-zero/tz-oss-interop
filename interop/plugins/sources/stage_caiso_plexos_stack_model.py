"""Stage the CAISO stack-model and appendix CSVs a user supplies, for the results pipeline.

Both CSVs are written from CAISO's published assessment rather than shipped here.
`docs/case_studies/caiso-sa26.md` says which document each one comes from and which
columns it must carry.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import polars as pl
from pydantic import BaseModel, Field

from interop.core.pipeline import StagedSource, State
from interop.plugins.shared.caiso_plexos_constants import (
    CAISO_APPENDIX_STAGING_PARQUET,
    CAISO_APPENDIX_TABLE,
    CAISO_STACK_STAGING_PARQUET,
    CAISO_STACK_TABLE,
)
from interop.plugins.shared.csv_input import read_csv_tolerantly
from interop.plugins.shared.parse_faults import ParseFaultLog
from interop.ports.outbound.filesystem import FilesystemPort, InputFile, Location

_STAGING_SUBDIR = "caiso"


class StageCaisoPlexosStackModelParams(BaseModel):
    stack_model_path: InputFile = Field(
        description="the hourly stack-model CSV taken from the published assessment"
    )
    appendix_path: InputFile = Field(
        description="the monthly capacity-by-fuel CSV taken from the same assessment"
    )


class StageCaisoPlexosStackModel(StagedSource):
    name: ClassVar[str] = "stage_caiso_plexos_stack_model"
    params_schema: ClassVar[type[BaseModel] | None] = StageCaisoPlexosStackModelParams
    prefix: ClassVar[str] = "caiso-plexos"

    def __init__(self, fs: FilesystemPort) -> None:
        self._fs = fs
        self._faults = ParseFaultLog(self.name)

    def load_into_state(self, params: BaseModel | None, staging_dir: Path) -> State:
        if not isinstance(params, StageCaisoPlexosStackModelParams):
            raise TypeError(
                f"{type(self).__name__} requires {StageCaisoPlexosStackModelParams.__name__}, "
                f"got {type(params).__name__}"
            )
        # One run of a source is one report, so each run starts its own log.
        self._faults = ParseFaultLog(self.name)
        staged = (
            (
                CAISO_STACK_TABLE,
                self._stage_csv(params.stack_model_path, CAISO_STACK_STAGING_PARQUET, staging_dir),
            ),
            (
                CAISO_APPENDIX_TABLE,
                self._stage_csv(params.appendix_path, CAISO_APPENDIX_STAGING_PARQUET, staging_dir),
            ),
        )
        topology = {table: frame for table, frame in staged if frame is not None}
        return State(
            staging_dir=staging_dir,
            source_topology=topology,
            validation_errors=self._faults.errors,
        )

    def _stage_csv(
        self, path: Location, parquet_name: str, staging_dir: Path
    ) -> pl.LazyFrame | None:
        """The rows of one CSV, or None where the file states no row the reader could read.

        The reader states such a file as a table of no column, which no step can read, so the
        table stays out of the state and the run finishes with the finding the reader wrote.
        """
        raw = self._fs.read_bytes(path)
        frame = read_csv_tolerantly(raw, self._faults.build_faults(str(path)))
        if frame.width == 0:
            return None
        out = staging_dir / _STAGING_SUBDIR / parquet_name
        out.parent.mkdir(parents=True, exist_ok=True)
        frame.write_parquet(out)
        return pl.scan_parquet(out)
