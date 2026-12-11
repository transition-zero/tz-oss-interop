"""Source: read a SiennaSchemas portfolio and the operations system it expands.

The portfolio names what a plan may build; the operations system holds the fleet that
already runs, the network, and the profiles a technology's candidates are shaped by. The
package that reads the result opens both, so one source stages both.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import IO, Any, ClassVar, NamedTuple

import pandas as pd
import polars as pl
from infrastore import Store
from pydantic import BaseModel, Field

from interop.core.pipeline import StagedSource, State
from interop.core.reporting import EventRecorder
from interop.plugins.shared.binary_input import INFRASTORE_COMPANION, read_binary_container
from interop.plugins.shared.constants import Framework, StagedTimeSeriesCol
from interop.plugins.shared.extensions_sidecar import StagesExtensionsSidecar
from interop.plugins.shared.json_input import read_json_object
from interop.plugins.shared.parse_faults import ParseFaultLog
from interop.plugins.shared.power_systems_investments_schema import (
    PORTFOLIO_SERIES_YEAR,
    PortfolioColumn,
)
from interop.plugins.shared.sienna_constants import (
    MinMaxField,
    TimeSeriesAssociationCol,
)
from interop.plugins.shared.sienna_investments_constants import (
    BY_KEY_SUFFIX,
    LIMITS_BY_KEY,
    PORTFOLIO_DOCUMENT_SCHEMAS,
    PORTFOLIO_FINANCIAL_DATA_DESTINATION_SCHEMA,
    PORTFOLIO_FINANCIAL_DATA_TABLE,
    STAGED_EXISTING_DEVICES_SCHEMA,
    STAGED_EXISTING_DEVICES_TABLE,
    MinMaxByKeyField,
    PortfolioDocument,
    SiennaExistingDevicesCol,
    SiennaSupplementalAttribute,
)
from interop.plugins.shared.sienna_investments_constants import (
    SiennaSupplementalAttributeAssociationCol as Association,
)
from interop.plugins.shared.warning_text import name_a_few
from interop.plugins.sources.stage_sienna_system_json import (
    StagedSystem,
    load_series_store,
    stage_system,
)
from interop.ports.errors import MissingInputError
from interop.ports.outbound.filesystem import FilesystemPort, InputFile, Location, location_name
from interop.ports.outbound.reporting import EventKind, SourceField, TranslationEvent

log = logging.getLogger(__name__)

# The values the source holds in memory before it writes them to one parquet file.
_SERIES_BATCH_ROWS = 1_000_000

# Where the portfolio's store sits in staging, apart from the store of the base system.
_PORTFOLIO_STORE_DIRECTORY = "portfolio_time_series_store"

_UNOWNED_NOTE = "the portfolio holds no component of this type and id, so its series is left out"
_UNOWNED_WARNING = (
    "%s: %d portfolio series name an owner that the portfolio does not hold, so each is left "
    "out: %s"
)


class StageSiennaPortfolioJsonParams(BaseModel):
    portfolio_json_path: InputFile = Field(
        description="the SiennaSchemas portfolio document to read"
    )
    system_json_path: InputFile = Field(
        description="the SiennaSchemas system.json the portfolio expands"
    )
    time_series_h5_path: InputFile = Field(
        description="the InfraStore companion holding that system's time series"
    )
    # What the hop before this one set aside. Only this translator writes a sidecar, so a
    # portfolio from a partner is the two documents and the InfraStore companion and nothing more.
    extensions_json_path: InputFile | None = None
    # Absent, the source reads the file that the portfolio names, beside the portfolio.
    portfolio_time_series_h5_path: InputFile | None = Field(
        default=None, description="the InfraStore companion holding the portfolio's own time series"
    )


class StageSiennaPortfolioJson(StagesExtensionsSidecar, StagedSource):
    name: ClassVar[str] = "stage_sienna_portfolio_json"
    params_schema: ClassVar[type[BaseModel] | None] = StageSiennaPortfolioJsonParams
    prefix: ClassVar[str] = "sienna"

    def __init__(self, fs: FilesystemPort, recorder: EventRecorder) -> None:
        self._fs = fs
        self._recorder = recorder

    def load_into_state(self, params: BaseModel | None, staging_dir: Path) -> State:
        if not isinstance(params, StageSiennaPortfolioJsonParams):
            raise TypeError(
                f"{type(self).__name__} requires {StageSiennaPortfolioJsonParams.__name__}, "
                f"got {type(params).__name__}"
            )
        faults = ParseFaultLog(self.name)
        system = self._read_json(params.system_json_path, "system JSON", faults)
        portfolio = self._read_json(params.portfolio_json_path, "portfolio JSON", faults)
        if not self._fs.can_read(params.time_series_h5_path):
            raise MissingInputError(
                self.name, "InfraStore companion", f"{params.time_series_h5_path}"
            )

        staged = self._stage_system(system, params.time_series_h5_path, staging_dir)
        frames = {**staged.topology, **stage_portfolio(portfolio, staging_dir)}
        return State(
            staging_dir=staging_dir,
            source_topology=frames,
            source_time_series={
                **staged.time_series,
                **self._stage_portfolio_series(portfolio, params, staging_dir),
            },
            source_extensions=self._stage_extensions_sidecar(params.extensions_json_path, faults),
            validation_errors=faults.errors,
        )

    def _stage_system(
        self, system: dict[str, Any], h5_path: Location, staging_dir: Path
    ) -> StagedSystem:
        with self._fs.open_read(h5_path) as h5_file:
            return read_binary_container(
                lambda: stage_system(system, h5_file, staging_dir),
                location_name(h5_path),
                INFRASTORE_COMPANION,
            )

    def _stage_portfolio_series(
        self,
        portfolio: dict[str, Any],
        params: StageSiennaPortfolioJsonParams,
        staging_dir: Path,
    ) -> dict[tuple[str, str], pl.LazyFrame]:
        """The portfolio's own series, read from the InfraStore companion that it names."""
        if not portfolio.get(PortfolioDocument.TIME_SERIES_ASSOCIATIONS):
            return {}
        h5_path = params.portfolio_time_series_h5_path or self._fs.resolve(
            params.portfolio_json_path,
            portfolio.get(PortfolioDocument.TIME_SERIES_STORAGE_FILE, ""),
        )
        if not self._fs.can_read(h5_path):
            raise MissingInputError(self.name, "portfolio InfraStore companion", f"{h5_path}")
        with self._fs.open_read(h5_path) as h5_file:
            staged = stage_portfolio_series(portfolio, h5_file, staging_dir)
        self._report_unowned(staged.unowned)
        return staged.frames

    def _report_unowned(self, unowned: list[tuple[str, int]]) -> None:
        """Record and warn each series whose owner the portfolio does not hold."""
        for owner_type, owner_id in unowned:
            self._recorder.append(
                TranslationEvent(
                    kind=EventKind.NOT_MAPPED,
                    sources=[
                        SourceField(
                            Framework.SIENNA,
                            owner_type,
                            str(owner_id),
                            TimeSeriesAssociationCol.OWNER_ID,
                            owner_id,
                        )
                    ],
                    note=_UNOWNED_NOTE,
                )
            )
        if unowned:
            names = [f"{owner_type}/{owner_id}" for owner_type, owner_id in unowned]
            log.warning(_UNOWNED_WARNING, self.name, len(names), name_a_few(names))

    def _read_json(
        self, path: InputFile, description: str, faults: ParseFaultLog
    ) -> dict[str, Any]:
        if not self._fs.can_read(path):
            raise MissingInputError(self.name, description, f"{path}")
        with self._fs.open_read(path) as handle:
            document: dict[str, Any] = read_json_object(handle, faults.build_faults(str(path)))
        return document


def stage_portfolio(portfolio: dict[str, Any], staging_dir: Path) -> dict[str, pl.LazyFrame]:
    """One frame per investments type the portfolio holds, plus its portfolio-wide rates."""
    components = portfolio.get(PortfolioDocument.COMPONENTS, {})
    frames: dict[str, pl.LazyFrame] = {}
    for sienna_type, schema in PORTFOLIO_DOCUMENT_SCHEMAS.items():
        _stage_rows(components.get(sienna_type, []), schema, sienna_type, staging_dir, frames)
    _stage_rows(
        _list_existing_devices(portfolio),
        STAGED_EXISTING_DEVICES_SCHEMA,
        STAGED_EXISTING_DEVICES_TABLE,
        staging_dir,
        frames,
    )
    financial_data = portfolio.get(PortfolioDocument.FINANCIAL_DATA)
    _stage_rows(
        [financial_data] if financial_data else [],
        PORTFOLIO_FINANCIAL_DATA_DESTINATION_SCHEMA,
        PORTFOLIO_FINANCIAL_DATA_TABLE,
        staging_dir,
        frames,
    )
    return frames


def _stage_rows(
    rows: list[dict[str, Any]],
    schema: dict[str, pl.DataType | type[pl.DataType]],
    name: str,
    staging_dir: Path,
    frames: dict[str, pl.LazyFrame],
) -> None:
    """Write one parquet for a type the portfolio holds, filling what the document leaves out.

    A written portfolio omits a field it has no value for, rather than stating a null, so the
    schema decides what a row holds and a missing key becomes a null column.
    """
    if not rows:
        return
    limits = LIMITS_BY_KEY.get(name, ())
    filled = [
        {column: row.get(column) for column in schema} | _reshape_limits_by_key(row, limits)
        for row in rows
    ]
    out = staging_dir / "portfolio" / f"{name}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(filled, schema=schema).write_parquet(out)
    frames[name] = pl.scan_parquet(out)


def _list_existing_devices(portfolio: dict[str, Any]) -> list[dict[str, Any]]:
    """Each ExistingDevices attribute, with the type and the id of the technology it describes."""
    devices_by_id = {
        attribute[SiennaExistingDevicesCol.ID]: attribute[SiennaExistingDevicesCol.EXISTING_DEVICES]
        for attribute in portfolio.get(PortfolioDocument.SUPPLEMENTAL_ATTRIBUTES, [])
        if SiennaExistingDevicesCol.EXISTING_DEVICES in attribute
    }
    return [
        {
            Association.COMPONENT_TYPE: association[Association.COMPONENT_TYPE],
            Association.COMPONENT_ID: association[Association.COMPONENT_ID],
            SiennaExistingDevicesCol.EXISTING_DEVICES: devices_by_id[
                association[Association.ATTRIBUTE_ID]
            ],
        }
        for association in portfolio.get(PortfolioDocument.SUPPLEMENTAL_ATTRIBUTE_ASSOCIATIONS, [])
        if _is_existing_devices(association, devices_by_id)
    ]


def _is_existing_devices(association: dict[str, Any], devices_by_id: dict[int, Any]) -> bool:
    is_type = (
        association.get(Association.ATTRIBUTE_TYPE) == SiennaSupplementalAttribute.EXISTING_DEVICES
    )
    return is_type and association.get(Association.ATTRIBUTE_ID) in devices_by_id


def _reshape_limits_by_key(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    """Move each limit stated once for each key to its own column, as a list of entries."""
    split: dict[str, Any] = {}
    for field in fields:
        limit = row.get(field)
        if not isinstance(limit, dict) or _is_one_min_max(limit):
            continue
        split[field] = None
        split[f"{field}{BY_KEY_SUFFIX}"] = [
            {
                MinMaxByKeyField.KEY: key,
                MinMaxByKeyField.MIN: entry.get(MinMaxField.MIN),
                MinMaxByKeyField.MAX: entry.get(MinMaxField.MAX),
            }
            for key, entry in limit.items()
        ]
    return split


def _is_one_min_max(limit: dict[str, Any]) -> bool:
    return MinMaxField.MIN in limit or MinMaxField.MAX in limit


class StagedPortfolioSeries(NamedTuple):
    """The staged series of each key, and the owner of each series the portfolio does not hold."""

    frames: dict[tuple[str, str], pl.LazyFrame]
    unowned: list[tuple[str, int]]


def stage_portfolio_series(
    portfolio: dict[str, Any], h5_file: IO[bytes], staging_dir: Path
) -> StagedPortfolioSeries:
    """One lazy frame for each technology type and series name, with the year of each value.

    The year comes from the ``year`` feature of the association, which is how the package looks
    a series up.
    """
    writer = _SeriesWriter(staging_dir / "portfolio_time_series")
    name_by_owner = _build_name_by_owner(portfolio)
    unowned: list[tuple[str, int]] = []
    associations = portfolio[PortfolioDocument.TIME_SERIES_ASSOCIATIONS]
    store_dir = staging_dir / _PORTFOLIO_STORE_DIRECTORY
    with load_series_store(h5_file, associations, store_dir) as store:
        for association in associations:
            owner = (
                association[TimeSeriesAssociationCol.OWNER_TYPE],
                association[TimeSeriesAssociationCol.OWNER_ID],
            )
            if owner not in name_by_owner:
                unowned.append(owner)
                continue
            key = (owner[0], association[TimeSeriesAssociationCol.NAME])
            writer.write_frame(key, _read_association(association, store, name_by_owner[owner]))
    writer.write_all()
    return StagedPortfolioSeries(writer.build_frames(), unowned)


class _SeriesWriter:
    """Writes the series of each key in files of a bounded size, and scans each key back."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._pending: dict[tuple[str, str], list[pl.DataFrame]] = {}
        self._file_counts: dict[tuple[str, str], int] = {}

    def write_frame(self, key: tuple[str, str], frame: pl.DataFrame) -> None:
        pending = self._pending.setdefault(key, [])
        pending.append(frame)
        if sum(part.height for part in pending) >= _SERIES_BATCH_ROWS:
            self._write_pending(key)

    def write_all(self) -> None:
        for key in list(self._pending):
            self._write_pending(key)

    def build_frames(self) -> dict[tuple[str, str], pl.LazyFrame]:
        """One scan over the files of each key."""
        return {
            key: pl.scan_parquet(self._build_key_dir(key) / "*.parquet")
            for key in self._file_counts
        }

    def _write_pending(self, key: tuple[str, str]) -> None:
        pending = self._pending.pop(key, [])
        if not pending:
            return
        key_dir = self._build_key_dir(key)
        key_dir.mkdir(parents=True, exist_ok=True)
        index = self._file_counts.get(key, 0)
        pl.concat(pending).write_parquet(key_dir / f"{index}.parquet")
        self._file_counts[key] = index + 1

    def _build_key_dir(self, key: tuple[str, str]) -> Path:
        return self._directory / key[0] / key[1]


def _read_association(association: dict[str, Any], store: Store, component: str) -> pl.DataFrame:
    """The values of one association, each with its hour, its component and its year."""
    data = store.read_by_id(association[TimeSeriesAssociationCol.ASSOCIATION_ID]).data
    features = association.get(TimeSeriesAssociationCol.FEATURES) or {}
    snapshots = pd.date_range(
        start=pd.Timestamp(association[TimeSeriesAssociationCol.INITIAL_TIMESTAMP]).tz_localize(
            None
        ),
        periods=len(data),
        freq=pd.Timedelta(association[TimeSeriesAssociationCol.RESOLUTION]),
    )
    return pl.DataFrame(
        {
            StagedTimeSeriesCol.SNAPSHOT: snapshots.to_numpy(),
            StagedTimeSeriesCol.VALUE: data,
        }
    ).with_columns(
        pl.lit(component).alias(StagedTimeSeriesCol.COMPONENT),
        pl.lit(features.get(PORTFOLIO_SERIES_YEAR), dtype=pl.Utf8).alias(PORTFOLIO_SERIES_YEAR),
    )


def _build_name_by_owner(portfolio: dict[str, Any]) -> dict[tuple[str, int], str]:
    """The name of each component of the portfolio, keyed by its type and its integer id."""
    components = portfolio.get(PortfolioDocument.COMPONENTS, {})
    return {
        (sienna_type, component[PortfolioColumn.ID]): component[PortfolioColumn.NAME]
        for sienna_type, rows in components.items()
        for component in rows
    }
