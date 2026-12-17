"""Stage a PLEXOS input XML into the resolved dataset for the selected Model.

Parses the ``<MasterDataSet>`` XML into its ``t_*`` tables, then stages:

- one ``topology/<class>.parquet`` per PLEXOS class (verbatim class names, e.g.
  ``Node``, ``Region``, ``Generator``), one row per object of that class;
- ``topology/memberships.parquet``, the ``t_membership`` relationships with
  their class, object, and collection ids resolved back to names;
- ``topology/properties.parquet``, each property resolved to its winning
  ``t_data`` value under the selected Model's Scenario overlays (highest Read
  Order wins, base value otherwise), with a ``data_file`` path where the value
  is file-backed;
- ``topology/dated_properties.parquet``, every row of a property the model dates
  before it is narrowed to the window, each beside the dates it applies between;
- one ``source_time_series`` frame per (owner class, property) whose value comes
  from an external CSV, streamed in as ``(snapshot, component, sample, value)`` rows.
  ``sample`` is null except where the CSV carries one column per Monte Carlo
  replication.

A row pointing at an id no other table defines is dropped and recorded as a
validation error, so a partial export stages the records it can resolve.

Each staging concern with a life of its own sits in a sibling module: the chronology in
``plexos_horizon``, the Scenario overlay in ``plexos_scenarios``, the data file a value
reads in ``plexos_profiles``, the dated-property windowing in ``plexos_dated_properties``,
the files of dated values in ``plexos_dated_files``, the CSV layouts in
``plexos_csv_layouts``, and the units a property is stated in with the rest of the unit
vocabulary in ``plexos_units``.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import IO, Any, ClassVar, NamedTuple

import polars as pl
from pydantic import BaseModel, Field

from interop.core.pipeline import StagedSource, State
from interop.plugins.shared.csv_input import (
    has_readable_row,
    scan_csv_tolerantly,
    write_repaired_csv,
)
from interop.plugins.shared.parse_faults import FaultKind, ParseFault, ParseFaultLog
from interop.plugins.shared.plexos_constants import (
    DATED_PROPERTY_COLUMNS,
    MEMBERSHIP_COLUMNS,
    PROPERTY_COLUMNS,
    PlexosMembershipCol,
    PlexosObjectCol,
    PlexosPropertyCol,
    PlexosResolvedTable,
)
from interop.plugins.shared.plexos_dates import UNDATED, DateBand
from interop.plugins.shared.plexos_units import (
    UNIT_ID,
    UNIT_TABLE,
    StatedValue,
    UnitConversions,
    is_percent,
    stated_units,
)
from interop.plugins.shared.warning_text import name_a_few
from interop.plugins.shared.xml_records import XmlRecord, read_xml_records, repair_xml_bytes
from interop.plugins.sources.plexos_csv_layouts import (
    LayoutContext,
    SampleScope,
    build_unreadable_value_count,
    drop_undated_rows,
    drop_unreadable_values,
    is_supported_layout,
    normalise_header,
    report_unreadable_values,
    reshape_for_file,
    warn_no_series,
    warn_undated_rows,
    warn_unstageable_layout,
)
from interop.plugins.sources.plexos_dated_files import DatedFiles, build_rows_from_dated_files
from interop.plugins.sources.plexos_dated_properties import (
    DatedRow,
    apply_window,
    build_stepped_series,
    date_bands,
    drop_file_components,
    read_dated_rows,
)
from interop.plugins.sources.plexos_escalators import build_escalated_series
from interop.plugins.sources.plexos_horizon import Chronology, Window, reindex_onto
from interop.plugins.sources.plexos_patterns import PatternCalendar, build_calendar
from interop.plugins.sources.plexos_profiles import (
    ProfileRef,
    build_profile_refs,
    build_row_name,
    build_scaling,
    build_stated_name,
)
from interop.plugins.sources.plexos_repeated_rows import (
    NO_REPEATED_ROWS,
    RepeatedRows,
    warn_repeated_rows,
)
from interop.plugins.sources.plexos_scenarios import (
    Priority,
    ScenarioOverlay,
    build_scenario_overlay,
    report_unread_read_orders,
)
from interop.plugins.sources.plexos_tables import (
    CLASS_ID,
    CLASS_TABLE,
    DATA_ID,
    DATA_TABLE,
    MEMBERSHIP_ID,
    MEMBERSHIP_TABLE,
    NAME,
    OBJECT_ID,
    OBJECT_TABLE,
    PROPERTY_ID,
    PROPERTY_TABLE,
    TAG_TABLE,
    TEXT_TABLE,
    VALUE,
    DroppedRecords,
    Lookup,
    Reference,
    RowsByTable,
    build_data_reference,
    build_name_lookup,
)
from interop.plugins.sources.plexos_timeslices import TimesliceSource, is_timeslice_include
from interop.ports.outbound.filesystem import FilesystemPort, Location

log = logging.getLogger(__name__)

_INCOMPLETE_RECORD_WARNING = (
    "plexos: %d record(s) of the export state too few fields for a later step to resolve "
    "them, so each one is dropped: %s"
)
_DANGLING_TAG_WARNING = (
    "plexos: %d tag(s) name an object that the export does not hold, so each value that "
    "carries one is dropped rather than read as a value of the base model: %s"
)
_UNTAGGED_VALUE_WARNING = (
    "plexos: %d value(s) carry a tag that names neither a Scenario nor a Data File, so each "
    "one is dropped rather than read as a value of the base model: %s"
)

_TOPOLOGY_SUBDIR = "topology"

# What one record of a PLEXOS XML is, where the reader does not yet know its t_ table.
_XML_RECORD = "record"

# The columns each resolved table keeps even where the model staged no row of it.
_RESOLVED_COLUMNS: dict[str, tuple[str, ...]] = {
    PlexosResolvedTable.MEMBERSHIPS: MEMBERSHIP_COLUMNS,
    PlexosResolvedTable.PROPERTIES: PROPERTY_COLUMNS,
    PlexosResolvedTable.DATED_PROPERTIES: DATED_PROPERTY_COLUMNS,
}
# The columns of the resolved properties table that hold a number and not a name.
_NUMERIC_PROPERTY_COLUMNS = (PlexosPropertyCol.VALUE, PlexosPropertyCol.SCALING)

_CATEGORY_TABLE = "t_category"
_COLLECTION_TABLE = "t_collection"
_CATEGORY_ID = "category_id"
_COLLECTION_ID = "collection_id"

_MEMBERSHIP_NAME_COLUMNS = (
    PlexosMembershipCol.PARENT_CLASS,
    PlexosMembershipCol.PARENT_OBJECT,
    PlexosMembershipCol.COLLECTION,
    PlexosMembershipCol.CHILD_CLASS,
    PlexosMembershipCol.CHILD_OBJECT,
)
# The foreign-key columns of t_membership.
_PARENT_CLASS_ID = "parent_class_id"
_PARENT_OBJECT_ID = "parent_object_id"
_CHILD_CLASS_ID = "child_class_id"
_CHILD_OBJECT_ID = "child_object_id"

_BAND_TABLE = "t_band"
_BAND_ID = "band_id"

_ATTRIBUTE_TABLE = "t_attribute"
_ATTRIBUTE_DATA_TABLE = "t_attribute_data"
_ATTRIBUTE_ID = "attribute_id"
_DATE_FROM_TABLE = "t_date_from"
_DATE_TO_TABLE = "t_date_to"

# The fields each consumed ``t_`` record must state before anything resolves it. A record
# of a filtered or hand-edited export can state a subset of them, and a reader that indexes
# a field the record does not hold would stop the run.
# A field whose element must state text, because a reader of it reads a number from it.
_VALUED_FIELDS: dict[str, tuple[str, ...]] = {DATA_TABLE: (VALUE,)}

_REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    CLASS_TABLE: (CLASS_ID, NAME),
    _COLLECTION_TABLE: (_COLLECTION_ID, NAME),
    _CATEGORY_TABLE: (_CATEGORY_ID, NAME),
    OBJECT_TABLE: (OBJECT_ID, CLASS_ID, NAME),
    MEMBERSHIP_TABLE: (
        MEMBERSHIP_ID,
        _PARENT_CLASS_ID,
        _PARENT_OBJECT_ID,
        _COLLECTION_ID,
        _CHILD_CLASS_ID,
        _CHILD_OBJECT_ID,
    ),
    PROPERTY_TABLE: (PROPERTY_ID, NAME),
    DATA_TABLE: (DATA_ID, MEMBERSHIP_ID, PROPERTY_ID, VALUE),
    _BAND_TABLE: (DATA_ID, _BAND_ID),
    TEXT_TABLE: (DATA_ID, VALUE),
    TAG_TABLE: (DATA_ID, OBJECT_ID),
    _ATTRIBUTE_TABLE: (_ATTRIBUTE_ID, NAME),
    _ATTRIBUTE_DATA_TABLE: (_ATTRIBUTE_ID, OBJECT_ID, VALUE),
    _DATE_FROM_TABLE: (DATA_ID,),
    _DATE_TO_TABLE: (DATA_ID,),
    UNIT_TABLE: (UNIT_ID,),
}

# What the source found where it looked for a Data File, as the validation report words it.
_READ_NO_FILE = "read no file there"
_READ_NO_ROW = "read the file there and it states no row"

_TIME_SERIES_SUBDIR = "time_series"
_STEPPED_SUBDIR = "stepped"
_CSV_SUBDIR = "csv"
_ESCALATED_SUBDIR = "escalated"


_Rows = list[dict[str, Any]]
_RowsByClass = dict[str, _Rows]


class _WinnerKey(NamedTuple):
    """What a t_data row competes for: one value per property per band of a membership.

    Dated rows do not compete with each other, so the date they apply from is part of the
    key; a Scenario override still displaces the base value it shares a date with.
    """

    membership_id: Any
    property_id: Any
    band: Any
    date_from: datetime | None


class _Candidate(NamedTuple):
    """One t_data row in the running, with what it competes for and how strongly."""

    key: _WinnerKey
    priority: Priority
    data: dict[str, Any]


class _WinningRow(NamedTuple):
    """The t_data row that won a band, carried with the band and dates so the row can name them."""

    band: Any
    dates: DateBand
    data: dict[str, Any]


class StagePlexosXmlParams(BaseModel):
    path: Location = Field(description="the PLEXOS <MasterDataSet> input XML")
    model: str | None = Field(
        default=None,
        description="which PLEXOS Model to translate; its Horizon sets the snapshots and its "
        "Scenario overlays are applied. Blank applies no overlays",
    )
    horizon_year: int | None = Field(
        default=None,
        description="a four-digit year such as 2026: the calendar year to translate. Its "
        "snapshots are the model's Horizon narrowed to that year, every dated value is the "
        "one in force during it, and profile rows carrying only Month/Day/Period are dated "
        "into it. Blank keeps the whole Horizon and takes each dated value as it stood when "
        "the Horizon opened",
    )


class StagePlexosXml(StagedSource):
    name: ClassVar[str] = "stage_plexos_xml"
    params_schema: ClassVar[type[BaseModel] | None] = StagePlexosXmlParams
    prefix: ClassVar[str] = "plexos"
    sample_scope: ClassVar[SampleScope] = SampleScope.FIRST

    def __init__(self, fs: FilesystemPort) -> None:
        self._fs = fs

    def load_into_state(self, params: BaseModel | None, staging_dir: Path) -> State:
        plexos_params = self._require_params(params)
        dropped = DroppedRecords(StagePlexosXml.name)
        faults = ParseFaultLog(type(self).name)
        tables = self._parse_tables(plexos_params.path, faults, dropped)
        chronology = Chronology.of(tables, plexos_params.model, plexos_params.horizon_year)
        overlay = build_scenario_overlay(tables, plexos_params.model)
        spool = _Spool(self._fs, plexos_params.path, staging_dir / _CSV_SUBDIR, faults)
        selection = _Selection(overlay, chronology.window)
        resolved = _resolve_dataset(tables, selection, dropped, DatedFiles(spool.find_scan))
        package = _Package(tables, overlay, spool)
        return State(
            staging_dir=staging_dir,
            source_topology=self._stage_topology(resolved, staging_dir),
            source_time_series=self._stage_all_series(
                resolved, package, staging_dir, chronology, dropped
            ),
            validation_errors=(
                faults.errors
                + dropped.errors
                + report_unread_read_orders(overlay, StagePlexosXml.name)
            ),
        )

    def _stage_all_series(
        self,
        resolved: _ResolvedDataset,
        package: _Package,
        staging_dir: Path,
        chronology: Chronology,
        dropped: DroppedRecords,
    ) -> dict[tuple[str, str], pl.LazyFrame]:
        """Both kinds of series a model states: read from a Data File, and dated in the XML."""
        context = LayoutContext(
            chronology.profile_year,
            self.sample_scope,
            _build_pattern_calendar(resolved.properties, package, chronology),
        )
        series = self._stage_time_series(
            resolved, package.spool, staging_dir, context, chronology, dropped
        )
        for key, steps in build_stepped_series(resolved.stepped_properties).items():
            series[key] = self._stage_steps(
                key, steps, series.get(key), staging_dir, chronology.index
            )
        return build_escalated_series(
            series, resolved.properties, staging_dir / _ESCALATED_SUBDIR, chronology.index
        )

    def _require_params(self, params: BaseModel | None) -> StagePlexosXmlParams:
        if not isinstance(params, StagePlexosXmlParams):
            raise TypeError(
                f"{type(self).__name__} requires {StagePlexosXmlParams.__name__}, "
                f"got {type(params).__name__}"
            )
        return params

    def _parse_tables(
        self, path: Location, faults_log: ParseFaultLog, dropped: DroppedRecords
    ) -> RowsByTable:
        """Every record of the XML, by table, with each fault repaired or left out.

        A fault in the bytes of an export never stops the staging run, so the document is
        repaired first and a record that is still not well formed is left out on its own.
        A record that states no field at all carries nothing a later step can resolve.
        """
        faults = faults_log.build_faults(str(path))
        with self._fs.open_read(path) as xml_file:
            data = xml_file.read()
        tables: RowsByTable = {}
        for record in read_xml_records(repair_xml_bytes(data, faults, _XML_RECORD), faults):
            if not record.fields:
                faults.record(_build_empty_record_fault(record))
                continue
            tables.setdefault(record.name, []).append(dict(record.fields))
        faults.warn()
        return _drop_incomplete_records(tables, dropped)

    def _stage_topology(
        self, resolved: _ResolvedDataset, staging_dir: Path
    ) -> dict[str, pl.LazyFrame]:
        topology = self._stage(resolved.objects_by_class, staging_dir)
        memberships = PlexosResolvedTable.MEMBERSHIPS
        properties = PlexosResolvedTable.PROPERTIES
        dated = PlexosResolvedTable.DATED_PROPERTIES
        topology[memberships] = self._stage_table(memberships, resolved.memberships, staging_dir)
        topology[properties] = self._stage_table(properties, resolved.properties, staging_dir)
        topology[dated] = self._stage_table(dated, resolved.dated_properties, staging_dir)
        return topology

    def _stage(self, objects_by_class: _RowsByClass, staging_dir: Path) -> dict[str, pl.LazyFrame]:
        return {
            class_name: self._stage_table(class_name, rows, staging_dir)
            for class_name, rows in objects_by_class.items()
        }

    def _stage_table(self, name: str, rows: _Rows, staging_dir: Path) -> pl.LazyFrame:
        out = staging_dir / _TOPOLOGY_SUBDIR / f"{name}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        # PLEXOS exports omit optional elements; without scanning every row, a
        # key first appearing after the inference window is silently dropped.
        table = pl.DataFrame(rows, infer_schema_length=None) if rows else _build_empty_table(name)
        table.write_parquet(out)
        return pl.scan_parquet(out)

    def _stage_time_series(
        self,
        resolved: _ResolvedDataset,
        spool: _Spool,
        staging_dir: Path,
        context: LayoutContext,
        chronology: Chronology,
        dropped: DroppedRecords,
    ) -> dict[tuple[str, str], pl.LazyFrame]:
        """Read the CSV behind each file-backed property once, reshaping it for every object.

        Property rows are grouped by the Data File they read, so each CSV is spooled,
        layout-checked, and reshaped exactly once no matter how many objects read it: a
        layout that names its own objects (a Name column, or one column per object)
        reshapes straight into every object's rows; a layout with one shared value column,
        or one column per replication, carries no object identity, so its rows are joined
        against the objects that reference it and each gets its own share. A layout the
        reshaper does not handle (a timeslice Pattern or a scalar by-name file) is deferred
        once with a warning. A file the source read as dated values by object stages no
        series. Each series is reconciled onto the Horizon ``index`` when one is known, so
        mixed-resolution files share one snapshot window. One frame per (owner class,
        property); each row is (snapshot, component, sample, value).
        """
        rows_by_file = _group_by_data_file(resolved.properties)
        parts: dict[tuple[str, str], list[pl.LazyFrame]] = {}
        reported: set[tuple[str, tuple[str, str]]] = set()
        missing: list[_MissingFile] = []
        for relative, rows in rows_by_file.items():
            if relative in resolved.dated_file_paths:
                _warn_objects_without_a_row(relative, rows)
                continue
            if relative in resolved.files_without_a_filename:
                missing.append(_MissingFile(relative, None, rows, has_no_filename=True))
                continue
            scan = spool.find_scan(relative)
            if scan is None:
                missing.append(
                    _MissingFile(
                        relative,
                        spool.find_attempt(relative),
                        rows,
                        spool.has_no_readable_row(relative),
                    )
                )
                continue
            if not _has_readable_row(scan):
                _report_file_without_a_row(relative, rows, dropped)
                reported |= {(relative, key) for key in _group_by_series_key(rows)}
                continue
            if not is_supported_layout(scan, context):
                warn_unstageable_layout(scan, relative, context)
                continue
            reshaped_file = _reshape_by_series_key(scan, relative, rows, context, dropped)
            for key, frame in reshaped_file.frames.items():
                parts.setdefault(key, []).append(frame)
            reported |= {(relative, key) for key in reshaped_file.empty_keys}
        missing += _list_missing_timeslice_files(
            resolved.properties, spool, resolved.files_without_a_filename
        )
        _report_missing_data_files(missing, dropped)
        _warn_about_names_read_beside_the_xml(spool.list_names_read_beside_the_xml())
        staged = {
            key: self._sink_series(key, frames, staging_dir / _TIME_SERIES_SUBDIR, chronology.index)
            for key, frames in parts.items()
        }
        return _drop_empty_series(staged, rows_by_file, dropped, reported)

    def _stage_steps(
        self,
        key: tuple[str, str],
        steps: pl.LazyFrame,
        file_series: pl.LazyFrame | None,
        staging_dir: Path,
        index: pl.DataFrame | None,
    ) -> pl.LazyFrame:
        """The steps of one property, in the same series as the Data File values of it.

        A component that reads a Data File keeps the file's values. Every other component
        keeps its own steps. The two parts stay in two files, and one lazy frame reads both.
        """
        if file_series is None:
            return self._sink_series(key, [steps], staging_dir / _TIME_SERIES_SUBDIR, index)
        kept = drop_file_components(steps, file_series)
        stepped = self._sink_series(key, [kept], staging_dir / _STEPPED_SUBDIR, index)
        return pl.concat([file_series, stepped], how="diagonal_relaxed")

    def _sink_series(
        self,
        key: tuple[str, str],
        frames: list[pl.LazyFrame],
        series_dir: Path,
        index: pl.DataFrame | None,
    ) -> pl.LazyFrame:
        out = series_dir / key[0]
        out.mkdir(parents=True, exist_ok=True)
        combined = pl.concat(frames)
        if index is None:
            path = out / f"{key[1]}.parquet"
            combined.sink_parquet(path)
            return pl.scan_parquet(path)
        return reindex_onto(combined, out, key[1], index)


class StagePlexosXmlEnsemble(StagePlexosXml):
    """Stages every replication of a sampled profile, for the ensemble pipeline.

    Identical to ``StagePlexosXml`` in every other respect; only ``sample_scope`` differs,
    so a later step or sink can fan out one network per replication.
    """

    name: ClassVar[str] = "stage_plexos_xml_ensemble"
    prefix: ClassVar[str] = "plexos-ensemble"
    sample_scope: ClassVar[SampleScope] = SampleScope.ALL


class _FileAttempt(NamedTuple):
    """Where the source looked for one Data File, and under which reading of its name."""

    relative: str
    location: Location
    by_file_name: bool


def _is_absolute_filename(relative: str) -> bool:
    """Whether the name states a path of its own machine rather than one beside the XML."""
    return PureWindowsPath(relative).is_absolute() or relative.startswith(("/", "\\"))


class _Spool:
    """Each data file beside the XML, copied to local scratch once and scanned from there.

    A published model routinely ships its traces as separate downloads, so a Data File the
    export names but the package omits leaves out that one profile rather than stopping the
    translation.

    A fault in the bytes of a data file, and a row of it that states more fields than its
    header, are both repaired and named here, because Polars would otherwise refuse the
    whole file from inside a later step.
    """

    def __init__(
        self, fs: FilesystemPort, xml_path: Location, scratch_dir: Path, faults: ParseFaultLog
    ) -> None:
        self._fs = fs
        self._xml_path = xml_path
        self._scratch_dir = scratch_dir
        self._faults = faults
        self._scans: dict[str, pl.LazyFrame | None] = {}
        self._attempts: dict[str, _FileAttempt] = {}
        self._without_a_row: set[str] = set()

    def find_scan(self, relative: str) -> pl.LazyFrame | None:
        """The scanned data file, or None where the package omits it. The first call stages it."""
        if relative not in self._scans:
            self._scans[relative] = self._find_staged_scan(relative)
        return self._scans[relative]

    def has_no_readable_row(self, relative: str) -> bool:
        """Whether the source read this Data File and it states no row that a scan reads."""
        return relative in self._without_a_row

    def find_attempt(self, relative: str) -> _FileAttempt | None:
        """Where the source last looked for one Data File, so a report names that path."""
        return self._attempts.get(relative)

    def list_names_read_beside_the_xml(self) -> list[str]:
        """Each Data File the source read by its file name, because the model states a path."""
        return sorted(
            relative
            for relative, attempt in self._attempts.items()
            if attempt.by_file_name and self._scans.get(relative) is not None
        )

    def _find_staged_scan(self, relative: str) -> pl.LazyFrame | None:
        """Read the file under each name this reference can take, in order."""
        target = self._scratch_dir / f"{len(self._scans)}.csv"
        for attempt in self._list_attempts(relative):
            self._attempts[relative] = attempt
            with ExitStack() as open_file:
                try:
                    source = open_file.enter_context(self._fs.open_read(attempt.location))
                except OSError:
                    continue
                self._stage_csv(source, attempt.relative, target)
            scan = _find_scan(target)
            if scan is None:
                self._without_a_row.add(relative)
            return scan
        return None

    def _list_attempts(self, relative: str) -> list[_FileAttempt]:
        """Each name the source reads one Data File reference by, in the order it tries them.

        A model exported on one machine states a path that the reader's machine does not
        hold, so the last element of such a name is read beside the XML as well.
        """
        beside = _FileAttempt(relative, self._fs.resolve(self._xml_path, relative), False)
        attempts = [beside]
        if _is_absolute_filename(relative):
            file_name = PureWindowsPath(relative).name
            location = self._fs.resolve(self._xml_path, file_name)
            attempts.append(_FileAttempt(relative, location, True))
        return attempts

    def _stage_csv(self, source: IO[bytes], relative: str, target: Path) -> None:
        """Stage the open data file to scratch, repaired.

        The caller opens the file, so an absent file raises there and a failure of the
        scratch write raises here, where no reader reads it as an absent file.
        """
        write_repaired_csv(source, target, self._faults.build_faults(relative))


def _find_scan(path: Path) -> pl.LazyFrame | None:
    """The scanned data file, or None where it states no row that a scan can read.

    Polars refuses a file of no row, and it refuses it from inside the step that collects
    the scan rather than here.
    """
    if not has_readable_row(path):
        return None
    return normalise_header(scan_csv_tolerantly(path))


def _build_empty_table(name: str) -> pl.DataFrame:
    """A table of no rows, holding the columns of the resolved table of that name.

    Each column takes the type the same column takes in a table that holds rows, so a
    step reading a table that staged no row finds the column it expects: a key column
    joins against a column of names, and a value column compares against a number.
    """
    columns = _RESOLVED_COLUMNS.get(name, ())
    return pl.DataFrame(schema={column: _build_column_type(name, column) for column in columns})


def _build_column_type(table: str, column: str) -> pl.DataType:
    is_numeric = table == PlexosResolvedTable.PROPERTIES and column in _NUMERIC_PROPERTY_COLUMNS
    return pl.Float64() if is_numeric else pl.String()


def _drop_incomplete_records(tables: RowsByTable, dropped: DroppedRecords) -> RowsByTable:
    """Every record of every consumed table that states each field a reader of it indexes.

    A record that states fewer fields is left out on its own and recorded, because the rest
    of the model still resolves without it. A value whose own tag is such a record goes with
    it: the tag names the Scenario or the Data File that the value belongs to, so a value
    that keeps it would read as a value of the base model and win over the base value.
    """
    incomplete_tags: set[Any] = set()
    incomplete: list[str] = []
    for table, required in _REQUIRED_FIELDS.items():
        rows = tables.get(table)
        if rows is None:
            continue
        kept = []
        for row in rows:
            missing = _list_missing_fields(table, row, required)
            if not missing:
                kept.append(row)
                continue
            incomplete.append(_record_incomplete_record(table, row, required, dropped))
            if table == TAG_TABLE and DATA_ID in row:
                incomplete_tags.add(row[DATA_ID])
        tables[table] = kept
    _warn_dropped_records(_INCOMPLETE_RECORD_WARNING, incomplete)
    untagged = _drop_dangling_tags(tables, dropped)
    return _drop_untagged_values(tables, incomplete_tags | untagged, dropped)


def _drop_dangling_tags(tables: RowsByTable, dropped: DroppedRecords) -> set[Any]:
    """Each ``t_data`` id whose own tag names an object that the export does not hold.

    Such a tag names no Scenario and no Data File that a reader can find, so the value that
    carries it would read as a value of the base model and win over the base value.
    """
    rows = tables.get(TAG_TABLE)
    if rows is None:
        return set()
    objects = Lookup(OBJECT_TABLE, {row[OBJECT_ID]: row for row in tables.get(OBJECT_TABLE, [])})
    dangling = [row for row in rows if row[OBJECT_ID] not in objects.by_id]
    for row in dangling:
        dropped.resolve(objects, Reference(TAG_TABLE, row[DATA_ID], OBJECT_ID, row[OBJECT_ID]))
    _warn_dropped_records(_DANGLING_TAG_WARNING, [str(row[OBJECT_ID]) for row in dangling])
    tables[TAG_TABLE] = [row for row in rows if row[OBJECT_ID] in objects.by_id]
    return {row[DATA_ID] for row in dangling}


def _warn_dropped_records(template: str, names: list[str]) -> None:
    """One warning for the records of the export that one rule drops, naming a few of them."""
    if names:
        log.warning(template, len(names), name_a_few(sorted(names)))


def _drop_untagged_values(
    tables: RowsByTable, incomplete_tags: set[Any], dropped: DroppedRecords
) -> RowsByTable:
    """Every ``t_data`` row but the ones whose own tag states too few fields to resolve."""
    rows = tables.get(DATA_TABLE)
    if not incomplete_tags or rows is None:
        return tables
    untagged = [str(row[DATA_ID]) for row in rows if row[DATA_ID] in incomplete_tags]
    for name in untagged:
        dropped.record_untagged_value(name)
    _warn_dropped_records(_UNTAGGED_VALUE_WARNING, untagged)
    tables[DATA_TABLE] = [row for row in rows if row[DATA_ID] not in incomplete_tags]
    return tables


def _list_missing_fields(table: str, row: dict[str, Any], required: tuple[str, ...]) -> list[str]:
    """Each field that a reader of the table indexes and that this record does not state.

    An element that states no text states no value either, so a field of ``_VALUED_FIELDS``
    counts as a field the record leaves out. A ``t_data`` row of no number would otherwise
    reach a staged series as a null, and the share of one snapshot would state nothing.
    """
    valued = _VALUED_FIELDS.get(table, ())
    return [
        field
        for field in required
        if field not in row or (field in valued and not str(row[field]).strip())
    ]


def _record_incomplete_record(
    table: str, row: dict[str, Any], required: tuple[str, ...], dropped: DroppedRecords
) -> str:
    """Record one record that leaves out a field a reader indexes, and name it for the warning."""
    name = _find_record_id(row, required)
    dropped.record_incomplete_record(table, name, _list_missing_fields(table, row, required))
    return f"{table} {name}"


def _find_record_id(row: dict[str, Any], required: tuple[str, ...]) -> str:
    """How a report names one record, which is the first id field the record does state."""
    for field in required:
        if field in row:
            return str(row[field])
    return _XML_RECORD


def _build_empty_record_fault(record: XmlRecord) -> ParseFault:
    return ParseFault(
        place=record.place or "the record itself",
        character=f"<{record.name}/>",
        reason="the record states no field",
        outcome="the record is left out, because no later step can resolve it",
        kind=FaultKind.SKIPPED,
        unit=record.name,
    )


def _build_pattern_calendar(
    properties: _Rows, package: _Package, chronology: Chronology
) -> PatternCalendar | None:
    """What a value by pattern expands onto, or None where the Horizon sets no snapshots."""
    if chronology.index is None:
        return None
    source = TimesliceSource(package.tables, package.overlay, properties)
    return build_calendar(chronology.index, source, package.spool.find_scan)


@dataclass(frozen=True)
class _ResolvedDataset:
    """The staged topology tables, resolved from the raw ``t_*`` tables.

    ``properties`` holds one row per property, the value in force when the window opens.
    ``stepped_properties`` holds every value a property takes within the window, and only
    for the properties that take more than one, so a consumer can read the shape.
    ``dated_properties`` holds every row of a property the model dates, with the dates it
    applies between, narrowed to no window at all. ``dated_file_paths`` names each data
    file that the source read as dated values by object, which stages no series.
    ``files_without_a_filename`` names each Data File that states no file name, which the
    source reads nowhere on disk.
    """

    objects_by_class: _RowsByClass
    memberships: _Rows
    properties: _Rows
    stepped_properties: _Rows
    dated_properties: _Rows
    dated_file_paths: set[str]
    files_without_a_filename: set[str]


class _Package(NamedTuple):
    """The parsed tables of a model, the Scenario overlay it reads, and its data files."""

    tables: RowsByTable
    overlay: ScenarioOverlay
    spool: _Spool


class _Selection(NamedTuple):
    """What the user asked to translate: the overlay of one Model, over one window of time."""

    overlay: ScenarioOverlay
    window: Window


def _resolve_dataset(
    tables: RowsByTable, selection: _Selection, dropped: DroppedRecords, dated_files: DatedFiles
) -> _ResolvedDataset:
    memberships = _resolve_memberships(tables, dropped)
    units = UnitConversions(stated_units(tables))
    properties = _resolve_properties(tables, memberships, selection.overlay, dropped, units)
    from_files = build_rows_from_dated_files(
        properties.rows, dated_files, units, properties.files_without_a_filename
    )
    units.warn()
    in_force, stepped = apply_window(from_files.rows, selection.window)
    return _ResolvedDataset(
        objects_by_class=_resolve_object_classes(tables, dropped),
        memberships=memberships,
        properties=in_force,
        stepped_properties=stepped,
        dated_properties=read_dated_rows(from_files.rows),
        dated_file_paths=from_files.dated_file_paths,
        files_without_a_filename=properties.files_without_a_filename,
    )


@dataclass(frozen=True)
class _ResolvedColumn:
    """An id column, the table its ids resolve in, and the column the name is written to."""

    id_column: str
    lookup: Lookup
    name_column: str


def _resolve_memberships(tables: RowsByTable, dropped: DroppedRecords) -> _Rows:
    """Resolve each ``t_membership`` row's class, object, and collection ids to names."""
    columns = _membership_id_columns(tables)
    rows = (_membership_row(row, columns, dropped) for row in tables.get(MEMBERSHIP_TABLE, []))
    return [row for row in rows if row is not None]


def _membership_id_columns(tables: RowsByTable) -> tuple[_ResolvedColumn, ...]:
    classes = build_name_lookup(tables, CLASS_TABLE, CLASS_ID)
    objects = build_name_lookup(tables, OBJECT_TABLE, OBJECT_ID)
    collections = build_name_lookup(tables, _COLLECTION_TABLE, _COLLECTION_ID)
    return (
        _ResolvedColumn(_PARENT_CLASS_ID, classes, PlexosMembershipCol.PARENT_CLASS),
        _ResolvedColumn(_PARENT_OBJECT_ID, objects, PlexosMembershipCol.PARENT_OBJECT),
        _ResolvedColumn(_COLLECTION_ID, collections, PlexosMembershipCol.COLLECTION),
        _ResolvedColumn(_CHILD_CLASS_ID, classes, PlexosMembershipCol.CHILD_CLASS),
        _ResolvedColumn(_CHILD_OBJECT_ID, objects, PlexosMembershipCol.CHILD_OBJECT),
    )


def _membership_row(
    row: dict[str, Any], columns: tuple[_ResolvedColumn, ...], dropped: DroppedRecords
) -> dict[str, Any] | None:
    """One membership with its ids resolved, or None if any of them dangles."""
    membership_id = row[MEMBERSHIP_ID]
    resolved: dict[str, Any] = {PlexosMembershipCol.MEMBERSHIP_ID: membership_id}
    for column in columns:
        reference = Reference(
            MEMBERSHIP_TABLE, membership_id, column.id_column, row[column.id_column]
        )
        name = dropped.resolve(column.lookup, reference)
        if name is None:
            return None
        resolved[column.name_column] = name
    return resolved


class _ResolvedProperties(NamedTuple):
    """Each property row of the model, and each Data File name that states no file name."""

    rows: list[DatedRow]
    files_without_a_filename: set[str]


@dataclass(frozen=True)
class _PropertyLookups:
    """The three tables a ``t_data`` row is resolved against."""

    memberships: Lookup
    property_names: Lookup
    profiles: dict[str, ProfileRef]


def _resolve_properties(
    tables: RowsByTable,
    memberships: _Rows,
    overlay: ScenarioOverlay,
    dropped: DroppedRecords,
    units: UnitConversions,
) -> _ResolvedProperties:
    """Resolve each property to its winning ``t_data`` value under the model's Scenario overlays.

    Among the rows for one (membership, property, band, date) the winner is the highest
    Read Order override active for the selected model, or the base value if none. A dated
    property keeps one row per date here; narrowing those to a window is ``apply_window``.
    The function reads only the tables, and no data file.
    """
    property_names = build_name_lookup(tables, PROPERTY_TABLE, PROPERTY_ID)
    refs = build_profile_refs(tables, property_names, overlay, dropped)
    lookups = _PropertyLookups(
        memberships=Lookup(
            MEMBERSHIP_TABLE,
            {row[PlexosMembershipCol.MEMBERSHIP_ID]: row for row in memberships},
        ),
        property_names=property_names,
        profiles=refs.by_data_id,
    )
    rows = [
        row
        for winner in _winning_data_rows(tables, overlay)
        for row in _build_property_rows(winner, lookups, dropped, units)
    ]
    return _ResolvedProperties(rows, refs.files_without_a_filename)


def _winning_data_rows(tables: RowsByTable, overlay: ScenarioOverlay) -> list[_WinningRow]:
    """The ``t_data`` row that wins each (membership, property, band, date) for the model."""
    dates = date_bands(tables)
    winners: dict[_WinnerKey, tuple[Priority, dict[str, Any]]] = {}
    for key, priority, data in _property_candidates(tables, overlay, dates):
        if key not in winners or priority >= winners[key][0]:
            winners[key] = (priority, data)
    return [
        _WinningRow(key.band, dates.get(data[DATA_ID], UNDATED), data)
        for key, (_, data) in winners.items()
    ]


def _property_candidates(
    tables: RowsByTable, overlay: ScenarioOverlay, dates: dict[str, DateBand]
) -> Iterator[_Candidate]:
    """Every ``t_data`` row the model reads, with its (membership, property, band, date) key."""
    band_by_data = {row[DATA_ID]: row[_BAND_ID] for row in tables.get(_BAND_TABLE, [])}
    for data in tables.get(DATA_TABLE, []):
        priority = overlay.find_priority(data[DATA_ID])
        if priority is not None:
            key = _WinnerKey(
                data[MEMBERSHIP_ID],
                data[PROPERTY_ID],
                band_by_data.get(data[DATA_ID]),
                dates.get(data[DATA_ID], UNDATED).date_from,
            )
            yield _Candidate(key, priority, data)


def _build_property_rows(
    winner: _WinningRow,
    lookups: _PropertyLookups,
    dropped: DroppedRecords,
    units: UnitConversions,
) -> list[DatedRow]:
    """The resolved row of one ``t_data`` row, and none where its references dangle."""
    data = winner.data
    membership = dropped.resolve(lookups.memberships, build_data_reference(data, MEMBERSHIP_ID))
    property_name = dropped.resolve(lookups.property_names, build_data_reference(data, PROPERTY_ID))
    if membership is None or property_name is None:
        return []
    stated = StatedValue(
        value=_to_float(data[VALUE]),
        unit=units.unit_of(data[PROPERTY_ID]),
        collection=membership[PlexosMembershipCol.COLLECTION],
        property_name=property_name,
    )
    profile = lookups.profiles.get(data[DATA_ID])
    naming = {
        **{column: membership[column] for column in _MEMBERSHIP_NAME_COLUMNS},
        PlexosPropertyCol.PROPERTY: property_name,
        PlexosPropertyCol.BAND: winner.band,
        PlexosPropertyCol.ROW_NAME: build_row_name(profile, membership),
    }
    return [DatedRow(winner.dates, {**naming, **_build_value_columns(stated, profile, units)})]


def _build_value_columns(
    stated: StatedValue, profile: ProfileRef | None, units: UnitConversions
) -> dict[str, Any]:
    """The value in the unit interop reads it in, the unit the model stated, and the CSV."""
    value = units.convert(stated)
    return {
        PlexosPropertyCol.VALUE: value,
        PlexosPropertyCol.UNIT: stated.unit,
        PlexosPropertyCol.DATA_FILE: profile.path if profile is not None else None,
        PlexosPropertyCol.SCALING: build_scaling(profile, value, is_percent(stated.unit)),
        PlexosPropertyCol.ESCALATOR: profile.escalator if profile is not None else None,
    }


def _group_by_timeslice_file(properties: _Rows) -> dict[str, _Rows]:
    """The property rows that read each data file through a Timeslice Include."""
    rows_by_file: dict[str, _Rows] = {}
    for row in properties:
        relative = row[PlexosPropertyCol.DATA_FILE]
        if relative is not None and is_timeslice_include(row):
            rows_by_file.setdefault(relative, []).append(row)
    return rows_by_file


def _group_by_data_file(properties: _Rows) -> dict[str, _Rows]:
    """The property rows that read each data file, other than a Timeslice's Include."""
    rows_by_file: dict[str, _Rows] = {}
    for row in properties:
        relative = row[PlexosPropertyCol.DATA_FILE]
        if relative is not None and not is_timeslice_include(row):
            rows_by_file.setdefault(relative, []).append(row)
    return rows_by_file


def _has_readable_row(scan: pl.LazyFrame) -> bool:
    """Whether a staged Data File states one row under its header.

    A file of a header alone states each of its columns as text, and a reshape that reads a
    date out of such a column would end the translation over a file that holds no value.
    Reading one row is a column-scale check.
    """
    return bool(scan.limit(1).collect().height)


def _report_file_without_a_row(relative: str, rows: _Rows, dropped: DroppedRecords) -> None:
    """Record one Data File that states no row, once for each series that reads it."""
    for owners in _group_by_series_key(rows).values():
        dropped.record_series_without_a_row(relative, _list_readers(owners))
        warn_no_series(relative, owners)


class _ReshapedFile(NamedTuple):
    """What one Data File gave each series, and the series it gave no row at all."""

    frames: dict[tuple[str, str], pl.LazyFrame]
    empty_keys: set[tuple[str, str]]


def _reshape_by_series_key(
    scan: pl.LazyFrame,
    relative: str,
    rows: _Rows,
    context: LayoutContext,
    dropped: DroppedRecords,
) -> _ReshapedFile:
    """The dated series that one Data File gives each (owner class, property) that reads it.

    Each key reshapes the file again, so the warnings about the file come once, after them.
    """
    frames: dict[tuple[str, str], pl.LazyFrame] = {}
    repeated = NO_REPEATED_ROWS
    unreadable = 0
    owners_by_key = _group_by_series_key(rows)
    for key, owners in owners_by_key.items():
        reshaped = reshape_for_file(scan, relative, owners, context)
        if reshaped is None:
            warn_no_series(relative, owners)
            continue
        warn_undated_rows(reshaped.frame, relative)
        unreadable = max(unreadable, build_unreadable_value_count(reshaped.frame))
        frames[key] = drop_unreadable_values(drop_undated_rows(reshaped.frame))
        repeated = RepeatedRows(
            repeated.names | reshaped.repeated.names,
            max(repeated.date_count, reshaped.repeated.date_count),
        )
    report_unreadable_values(relative, unreadable, dropped)
    warn_repeated_rows(relative, repeated)
    return _ReshapedFile(frames, _report_empty_frames(relative, frames, owners_by_key, dropped))


def _report_empty_frames(
    relative: str,
    frames: dict[tuple[str, str], pl.LazyFrame],
    owners_by_key: dict[tuple[str, str], _Rows],
    dropped: DroppedRecords,
) -> set[tuple[str, str]]:
    """Record each series that this one file gave no row, and name the file in the warning.

    Another Data File can give the same series its rows, so a check after the files are
    combined would report none of this. Reading one row is a column-scale check.
    """
    empty = {key for key, frame in frames.items() if not frame.limit(1).collect().height}
    for key in empty:
        dropped.record_series_without_a_row(relative, _list_readers(owners_by_key[key]))
        warn_no_series(relative, owners_by_key[key])
    return empty


def _group_by_series_key(rows: _Rows) -> dict[tuple[str, str], _Rows]:
    """Group one Data File's owning property rows by the (owner class, property) series they
    feed.
    """
    grouped: dict[tuple[str, str], _Rows] = {}
    for row in rows:
        grouped.setdefault(_build_group_key(row), []).append(row)
    return grouped


def _drop_empty_series(
    staged: dict[tuple[str, str], pl.LazyFrame],
    rows_by_file: dict[str, _Rows],
    dropped: DroppedRecords,
    reported: set[tuple[str, tuple[str, str]]],
) -> dict[tuple[str, str], pl.LazyFrame]:
    """The staged series that hold a row. A series of no rows is no series, and is named.

    Reading one row is a column-scale check, so it is safe on a long series.
    """
    kept: dict[tuple[str, str], pl.LazyFrame] = {}
    for key, table in staged.items():
        if table.limit(1).collect().height:
            kept[key] = table
        else:
            _report_empty_series(key, rows_by_file, dropped, reported)
    return kept


def _report_empty_series(
    key: tuple[str, str],
    rows_by_file: dict[str, _Rows],
    dropped: DroppedRecords,
    reported: set[tuple[str, tuple[str, str]]],
) -> None:
    """Record each Data File that reached no row of this series, and warn once for each.

    A file that already reported this series as empty keeps its one report.
    """
    for relative, rows in rows_by_file.items():
        owners = [row for row in rows if _build_group_key(row) == key]
        if owners and (relative, key) not in reported:
            dropped.record_series_without_a_row(relative, _list_readers(owners))
            warn_no_series(relative, owners)


def _build_group_key(row: dict[str, Any]) -> tuple[str, str]:
    return (row[PlexosPropertyCol.CHILD_CLASS], row[PlexosPropertyCol.PROPERTY])


def _warn_objects_without_a_row(relative: str, rows: _Rows) -> None:
    """Name the objects that read a file of dated values which has no row for them."""
    names = sorted({row[PlexosPropertyCol.CHILD_OBJECT] for row in rows})
    log.warning(
        "plexos: %s has no row for %d object(s) that read it, so their values are left out: %s",
        relative,
        len(names),
        name_a_few(names),
    )


class _MissingFile(NamedTuple):
    """One Data File the source read no row from, and the property rows that read it."""

    relative: str
    attempt: _FileAttempt | None
    rows: _Rows
    has_no_readable_row: bool = False
    has_no_filename: bool = False


def _report_missing_data_files(missing: list[_MissingFile], dropped: DroppedRecords) -> None:
    """Record each Data File the source read no row from, and warn about all of them once."""
    merged = _build_merged_files(missing)
    for file in merged:
        _record_missing_file(file, dropped)
    _warn_missing_data_files(merged)


def _record_missing_file(file: _MissingFile, dropped: DroppedRecords) -> None:
    """Record one Data File the source read no row from, as the fault of that file words it."""
    readers = _list_readers(file.rows)
    if file.has_no_filename:
        dropped.record_data_file_without_a_filename(build_stated_name(file.relative), readers)
        return
    looked_in = file.relative if file.attempt is None else str(file.attempt.location)
    dropped.record_unread_data_file(file.relative, looked_in, readers, _build_reading(file))


def _build_merged_files(missing: list[_MissingFile]) -> list[_MissingFile]:
    """One entry for each Data File, holding every property row that reads it, by file name.

    A Timeslice Include and a property of another class read one file between them, and the
    report names such a file once.
    """
    merged: dict[str, _MissingFile] = {}
    for file in missing:
        held = merged.get(file.relative)
        if held is None:
            merged[file.relative] = file
            continue
        merged[file.relative] = held._replace(rows=[*held.rows, *file.rows])
    return [merged[relative] for relative in sorted(merged)]


def _build_reading(file: _MissingFile) -> str:
    """What the source found at the place it looked, as the report words it."""
    if file.has_no_readable_row:
        return _READ_NO_ROW
    return _READ_NO_FILE


def _list_missing_timeslice_files(
    properties: _Rows, spool: _Spool, without_a_filename: set[str]
) -> list[_MissingFile]:
    """Each Data File that a Timeslice Include names and the source read no row from.

    The calendar reads such a file itself, so it reaches no series and the loop over the
    series files names it nowhere. A Data File that states no file name reads no file at
    all, so the stand-in path of it is no file the source looked for.
    """
    return [
        _MissingFile(
            relative, spool.find_attempt(relative), rows, spool.has_no_readable_row(relative)
        )
        for relative, rows in _group_by_timeslice_file(properties).items()
        if relative not in without_a_filename and spool.find_scan(relative) is None
    ]


def _list_readers(rows: _Rows) -> list[str]:
    """Each object and property that reads one Data File, as the report names them."""
    return sorted(
        {
            f"{row[PlexosPropertyCol.CHILD_CLASS]} {row[PlexosPropertyCol.CHILD_OBJECT]} "
            f"{row[PlexosPropertyCol.PROPERTY]}"
            for row in rows
        }
    )


def _warn_about_names_read_beside_the_xml(names: list[str]) -> None:
    """Name each Data File the source read by its file name rather than by its stated path."""
    if not names:
        return
    log.warning(
        "plexos: %d Data File(s) state a path of the machine the model was exported on, so "
        "each one is read by its file name beside the XML: %s",
        len(names),
        name_a_few(names),
    )


def _warn_missing_data_files(missing: list[_MissingFile]) -> None:
    """One warning for every Data File the source read no row from, merged by file name."""
    if not missing:
        return
    log.warning(
        "plexos: %d Data File(s) named by the model gave the source no row, "
        "so their profiles are left out: %s",
        len(missing),
        name_a_few([_build_missing_description(file) for file in missing]),
    )


def _build_missing_description(file: _MissingFile) -> str:
    """One Data File of no row, as the model names it and as the source looked for it."""
    if file.attempt is None:
        return build_stated_name(file.relative)
    if file.has_no_readable_row:
        return f"{file.relative} (the source read {file.attempt.location} and it states no row)"
    reading = " by its file name" if file.attempt.by_file_name else ""
    return f"{file.relative} (the source looked{reading} in {file.attempt.location})"


def _to_float(value: str) -> float | None:
    """PLEXOS scalar values are numeric text; file-backed rows carry no scalar."""
    try:
        return float(value)
    except ValueError:
        return None


def _resolve_object_classes(tables: RowsByTable, dropped: DroppedRecords) -> _RowsByClass:
    """Group the object rows by their resolved PLEXOS class name.

    Each row gains a ``category`` column, its ``category_id`` resolved to the
    ``t_category`` name, so a mapping reads the free-text grouping (the carrier hint
    and, for demand response, the resource kind) without re-resolving the id itself.
    """
    classes = build_name_lookup(tables, CLASS_TABLE, CLASS_ID)
    categories = build_name_lookup(tables, _CATEGORY_TABLE, _CATEGORY_ID)
    objects_by_class: _RowsByClass = {}
    for row in tables.get(OBJECT_TABLE, []):
        reference = Reference(OBJECT_TABLE, row[OBJECT_ID], CLASS_ID, row[CLASS_ID])
        class_name = dropped.resolve(classes, reference)
        if class_name is not None:
            resolved = {
                **row,
                PlexosObjectCol.CATEGORY: categories.by_id.get(row.get(_CATEGORY_ID)),
            }
            objects_by_class.setdefault(class_name, []).append(resolved)
    return objects_by_class
