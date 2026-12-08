"""Write the canonical OSeMOSYS stage as an otoole CSV model.

The model is a directory of CSV files, the otoole config YAML that declares them, and the
mappings file that states the units of the values. GNU MathProg refuses a datafile that sets a
parameter that its model file does not declare, so the written model holds the core OSeMOSYS
parameter set unless the run asks for every parameter.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, Field

from interop.core.pipeline import Sink, State
from interop.core.reporting import EventRecorder
from interop.core.user_mappings import UserMappingsOutput
from interop.plugins.shared.osemosys_canonical.canonical_stage import (
    list_destination_canonical_tables,
)
from interop.plugins.shared.osemosys_canonical.constants import TableKind
from interop.plugins.shared.osemosys_canonical.events import record_unwritten_table
from interop.plugins.shared.osemosys_canonical.mappings import (
    OsemosysCanonicalMappings,
    build_mappings_document,
)
from interop.plugins.shared.osemosys_canonical.otoole_config import (
    CSV_SUFFIX,
    build_otoole_config,
)
from interop.plugins.shared.osemosys_canonical.otoole_tables import (
    CORE_ORIGINS,
    OtooleFile,
    OtooleModel,
    build_otoole_model,
    build_schema_origins,
)
from interop.plugins.shared.warning_text import name_a_few
from interop.ports.outbound.filesystem import FilesystemPort, Location, OutputDirectory

log = logging.getLogger(__name__)

_LEFT_OUT_WARNING = (
    "%d parameter(s) come from outside the core OSeMOSYS parameter set, so the written model "
    "declares none of them: %s"
)
_SECOND_REGION_WARNING = (
    "%d parameter(s) key by two regions, which otoole reads as one index of one set, so the "
    "written model states the default of each one at every key and leaves its rows out: %s"
)
_INHERITED_DEFAULT_WARNING = (
    "%d parameter(s) take their default from another parameter, which the OSeMOSYS model file "
    "states itself, so the written model declares none of them: %s"
)
_CLASHED_WARNING = (
    "%d extension table(s) take the name of a canonical table that the written model already "
    "writes a file of, so each one is left out: %s"
)
_LEFT_OUT_NOTE = (
    "the parameter comes from {origin} and not from the core OSeMOSYS parameter set, so the "
    "written model declares no file of it"
)
_SECOND_REGION_NOTE = (
    "the parameter keys by two regions, which otoole reads as one index of one set, so the "
    "written model states the default of the parameter at every key and leaves its {rows} "
    "row(s) out"
)
_INHERITED_DEFAULT_NOTE = (
    "the parameter takes its default from another parameter, which the OSeMOSYS model file "
    "states itself, so the written model declares no file of it and leaves its {rows} row(s) out"
)
_CLASHED_NOTE = (
    "the extension table takes the name of the canonical table {holder}, which the written "
    "model already writes a file of, so the extension table is left out"
)


class EmitOsemosysCsvParams(BaseModel):
    output_config_path: Location = Field(
        description="the otoole config YAML that declares each set and parameter of the model"
    )
    output_csv_dir: OutputDirectory = Field(
        description="the directory to hold one CSV file for each set and parameter"
    )
    output_mappings_path: Location = Field(
        description="the mappings file that states the units of the written values"
    )
    wants_every_parameter: bool = Field(
        default=False,
        description=(
            "write every parameter of the canonical schema, and not only the ones that "
            "OSeMOSYS v1.0.1 declares"
        ),
    )


class EmitOsemosysCsv(Sink):
    name: ClassVar[str] = "emit_osemosys_csv"
    params_schema: ClassVar[type[BaseModel] | None] = EmitOsemosysCsvParams
    writes_user_mappings: ClassVar[UserMappingsOutput | None] = UserMappingsOutput(
        schema=OsemosysCanonicalMappings, path_param="output_mappings_path"
    )

    def __init__(self, fs: FilesystemPort, recorder: EventRecorder) -> None:
        self._fs = fs
        self._recorder = recorder

    def write(self, state: State, params: BaseModel | None) -> None:
        if not isinstance(params, EmitOsemosysCsvParams):
            raise TypeError(
                f"{type(self).__name__} requires {EmitOsemosysCsvParams.__name__}, "
                f"got {type(params).__name__}"
            )
        origins = build_schema_origins() if params.wants_every_parameter else CORE_ORIGINS
        tables = list_destination_canonical_tables(state)
        self._write_model(params, build_otoole_model(tables, origins))

    def _write_model(self, params: EmitOsemosysCsvParams, model: OtooleModel) -> None:
        for written in model.files:
            self._write_csv_file(params.output_csv_dir, written)
        entries = [written.entry for written in model.files]
        self._fs.write_bytes(params.output_config_path, build_otoole_config(entries))
        self._fs.write_bytes(params.output_mappings_path, build_mappings_document(model.units))
        _warn_left_out_parameters(model.left_out)
        _warn_clashed_extensions(model.clashed)
        _warn_second_region_rows(model.second_region)
        _warn_inherited_defaults(model.inherited_default)
        self._record_unwritten(model)

    def _record_unwritten(self, model: OtooleModel) -> None:
        """One event for each table that the written model holds no file of.

        The sink writes no value of its own, and it is the one place that knows which table
        reached no file, so the audit trail reads these four rules from here.
        """
        for name, origin in sorted(model.left_out.items()):
            self._record_parameter(name, _LEFT_OUT_NOTE.format(origin=origin))
        for name, rows in sorted(model.second_region.items()):
            self._record_parameter(name, _SECOND_REGION_NOTE.format(rows=rows))
        for name, rows in sorted(model.inherited_default.items()):
            self._record_parameter(name, _INHERITED_DEFAULT_NOTE.format(rows=rows))
        for name, holder in sorted(model.clashed.items()):
            note = _CLASHED_NOTE.format(holder=holder)
            record_unwritten_table(self._recorder, TableKind.EXTENSION, name, note)

    def _record_parameter(self, name: str, note: str) -> None:
        record_unwritten_table(self._recorder, TableKind.PARAMETER, name, note)

    def _write_csv_file(self, csv_dir: Path, written: OtooleFile) -> None:
        with self._fs.open_write(csv_dir / f"{written.stem}{CSV_SUFFIX}") as stream:
            written.table.sink_csv(stream)


def _warn_clashed_extensions(clashed: dict[str, str]) -> None:
    """One otoole model holds one file and one declaration of one name, so a clash leaves the
    extension table out."""
    if not clashed:
        return
    labels = [f"{name} ({holder})" for name, holder in sorted(clashed.items())]
    log.warning(_CLASHED_WARNING, len(labels), name_a_few(labels))


def _warn_second_region_rows(second_region: dict[str, int]) -> None:
    """otoole reads one set for one index name, so no file of such a parameter holds a row."""
    if not second_region:
        return
    labels = [f"{name} ({rows} row(s))" for name, rows in sorted(second_region.items())]
    log.warning(_SECOND_REGION_WARNING, len(labels), name_a_few(labels))


def _warn_inherited_defaults(inherited_default: dict[str, int]) -> None:
    """otoole writes one default for each parameter that it writes, and GNU MathProg refuses a
    second default for a parameter that its model file already defaults."""
    if not inherited_default:
        return
    labels = [f"{name} ({rows} row(s))" for name, rows in sorted(inherited_default.items())]
    log.warning(_INHERITED_DEFAULT_WARNING, len(labels), name_a_few(labels))


def _warn_left_out_parameters(left_out: dict[str, str]) -> None:
    if not left_out:
        return
    labels = [f"{name} ({origin})" for name, origin in sorted(left_out.items())]
    log.warning(_LEFT_OUT_WARNING, len(labels), name_a_few(labels))
