"""Turn the canonical OSeMOSYS tables back into the files of an otoole model.

The canonical schema states the OSeMOSYS name and the column order of each parameter, so each
rename here is the rename of the reader, read the other way. An extension table keeps the raw
name it came in under, and each of its columns takes the OSeMOSYS name of the set that the
reader matched it to.

A set that no parameter the run asks for could ever key is left out. A run that asks for the
core OSeMOSYS parameter set alone therefore writes no `REGIONGROUP` file, because every
parameter of the canonical schema that keys by a region group comes from outside that set and
GNU MathProg refuses a datafile that names a symbol its model file does not declare. The rule
reads the schema and not the tables of one model, so a sparse model whose only parameter the
run leaves out still declares every set that its model file holds.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import polars as pl

from interop.plugins.shared.osemosys_canonical.canonical_stage import CanonicalTable
from interop.plugins.shared.osemosys_canonical.constants import (
    CORE_OSEMOSYS_ORIGIN,
    END_REGION,
    OSEMOSYS_SECOND_REGION,
    RAW_VALUE_COL,
    REGION,
    START_REGION,
    VALUE_COL,
    YEAR,
    MetadataColumn,
    MetadataTable,
    TableKind,
)
from interop.plugins.shared.osemosys_canonical.mappings import Units
from interop.plugins.shared.osemosys_canonical.otoole_config import (
    OtooleEntryType,
    OtooleTableEntry,
)
from interop.plugins.shared.osemosys_canonical.schema import (
    CanonicalParameter,
    CanonicalSchema,
    load_canonical_schema,
)

CORE_ORIGINS = frozenset({CORE_OSEMOSYS_ORIGIN})

HeldTables = dict[TableKind, dict[str, pl.LazyFrame]]


class OtooleFile(NamedTuple):
    """One CSV file of an otoole model: `stem` names it, and `entry` declares it."""

    stem: str
    table: pl.LazyFrame
    entry: OtooleTableEntry


class TableDefaults(NamedTuple):
    """The default of each parameter and of each extension table, by canonical name."""

    parameters: dict[str, float | None]
    extensions: dict[str, float | None]


# What a report calls the canonical table that already writes a file of one name.
_SET_HOLDER = "a set of the written model"
_PARAMETER_HOLDER = "a parameter of the written model"
_EXTENSION_HOLDER = "the extension table {name}"


class OtooleModel(NamedTuple):
    """`left_out` names the parameter set that the model does not declare, by its origin.

    `clashed` names each extension table that the model leaves out, by the canonical table
    whose file it would overwrite.
    """

    files: list[OtooleFile]
    units: Units
    left_out: dict[str, str]
    clashed: dict[str, str]


def build_schema_origins() -> frozenset[str]:
    """Every origin that the canonical schema states, which asks for every parameter."""
    return frozenset(entry.origin for entry in load_canonical_schema().parameters.values())


def build_otoole_model(tables: Sequence[CanonicalTable], origins: frozenset[str]) -> OtooleModel:
    schema = load_canonical_schema()
    held = _build_tables_by_kind(tables)
    defaults = _build_table_defaults(held)
    parameters = held[TableKind.PARAMETER]
    sets = held[TableKind.SET]
    taken = _build_taken_stems(schema, sets, parameters, origins)
    own = _build_own_extensions(held[TableKind.EXTENSION], taken)
    declared = _list_declared_sets(schema, origins) | _list_extension_sets(schema, own.tables)
    files = [
        *_build_set_files(schema, sets, declared),
        *_build_parameter_files(schema, defaults, parameters, origins),
        *_build_extension_files(schema, defaults, own.tables),
    ]
    units = _build_units(held)
    return OtooleModel(files, units, _build_left_out(schema, parameters, origins), own.clashed)


class _OwnExtensions(NamedTuple):
    """The extension tables that the model writes, and the ones that a canonical name takes.

    `clashed` names each table that the model leaves out, by the canonical table that already
    writes a file of that name.
    """

    tables: dict[str, pl.LazyFrame]
    clashed: dict[str, str]


def _build_own_extensions(
    extensions: dict[str, pl.LazyFrame], taken: dict[str, str]
) -> _OwnExtensions:
    """The extension tables whose name no canonical set and no written parameter already holds.

    One otoole model holds one file and one declaration for one name. An extension keeps the
    name of the raw table that no canonical name matched, so a mappings file that reads the
    canonical parameter from another raw table leaves a raw table of the canonical name behind.
    Writing both states one name twice, and the second write wins in the directory and in the
    configuration, so the model would hold the raw table under the name of the canonical one.

    An extension that the model writes takes its own name too, so two extension tables whose
    names differ in case alone do not write one file either.
    """
    kept: dict[str, pl.LazyFrame] = {}
    clashed: dict[str, str] = {}
    held = dict(taken)
    for name, table in extensions.items():
        key = _build_clash_key(name)
        if key in held:
            clashed[name] = held[key]
            continue
        kept[name] = table
        held[key] = _EXTENSION_HOLDER.format(name=name)
    return _OwnExtensions(tables=kept, clashed=clashed)


def _build_clash_key(stem: str) -> str:
    """The key that two file names clash under, which ignores the case of each letter.

    A filesystem that holds `CapitalCost.csv` and `capitalcost.csv` as one file is common, so
    two names that differ in case alone write one file there.
    """
    return stem.casefold()


def _build_taken_stems(
    schema: CanonicalSchema,
    sets: dict[str, pl.LazyFrame],
    parameters: dict[str, pl.LazyFrame],
    origins: frozenset[str],
) -> dict[str, str]:
    """The name of each file that a canonical table can write, and what writes it.

    Every canonical set of the stage takes its name, and not only the sets that a parameter of
    the run keys by. A set that an extension table keys by is declared too, so a set that the
    parameters leave out can still write a file, and the extensions that decide it are the ones
    that this reader has not chosen yet.
    """
    set_stems = {_build_clash_key(schema.get_osemosys_set_name(name)): _SET_HOLDER for name in sets}
    parameter_stems = {
        _build_clash_key(schema.parameters[name].osemosys_name): _PARAMETER_HOLDER
        for name in schema.parameters
        if _is_written_parameter(schema, name, origins)
    }
    return {**set_stems, **parameter_stems}


def _build_tables_by_kind(tables: Sequence[CanonicalTable]) -> HeldTables:
    held: HeldTables = {kind: {} for kind in TableKind}
    for canonical in tables:
        held[canonical.kind][canonical.name] = canonical.table
    return held


def _build_table_defaults(held: HeldTables) -> TableDefaults:
    table = held[TableKind.METADATA].get(MetadataTable.DEFAULTS)
    if table is None:
        return TableDefaults({}, {})
    rows = table.collect()
    return TableDefaults(
        parameters=_build_defaults_of_kind(rows, TableKind.PARAMETER),
        extensions=_build_defaults_of_kind(rows, TableKind.EXTENSION),
    )


def _build_defaults_of_kind(rows: pl.DataFrame, kind: TableKind) -> dict[str, float | None]:
    matching = rows.filter(pl.col(MetadataColumn.KIND) == kind)
    names = matching[MetadataColumn.PARAMETER]
    return dict(zip(names, matching[MetadataColumn.DEFAULT], strict=True))


def _build_units(held: HeldTables) -> Units:
    """A stage with no units table states no units, which a Sienna leg fills before this runs."""
    table = held[TableKind.METADATA].get(MetadataTable.UNITS)
    if table is None:
        return Units()
    rows = table.collect()
    quantities = rows[MetadataColumn.QUANTITY]
    return Units.model_validate(dict(zip(quantities, rows[MetadataColumn.UNIT], strict=True)))


def _build_set_files(
    schema: CanonicalSchema, sets: dict[str, pl.LazyFrame], declared: frozenset[str]
) -> list[OtooleFile]:
    return [
        _build_set_file(schema, name, table) for name, table in sets.items() if name in declared
    ]


def _list_declared_sets(schema: CanonicalSchema, origins: frozenset[str]) -> frozenset[str]:
    """Each set that a parameter the run asks for keys by, whether this model fills it or not."""
    return frozenset(
        entry.get_column_set(column)
        for name, entry in schema.parameters.items()
        if _is_written_parameter(schema, name, origins)
        for column in entry.column_names
    )


def _list_extension_sets(
    schema: CanonicalSchema, extensions: dict[str, pl.LazyFrame]
) -> frozenset[str]:
    """Each set that an extension table of the stage keys by, which the run writes whole.

    The sink writes every extension table, whatever the origins the run asks for, and each
    column of one takes the OSeMOSYS name of the set that the reader matched it to. So a set
    that an extension keys by is a symbol of the datafile and the model must declare it.
    """
    held = frozenset(schema.sets)
    return frozenset(
        column
        for table in extensions.values()
        for column in table.collect_schema().names()
        if column in held
    )


def _build_set_file(schema: CanonicalSchema, name: str, table: pl.LazyFrame) -> OtooleFile:
    stem = schema.get_osemosys_set_name(name)
    members = table.rename({VALUE_COL: RAW_VALUE_COL}).select(RAW_VALUE_COL)
    return OtooleFile(stem, members, OtooleTableEntry(stem, OtooleEntryType.SET, [], None))


def _build_parameter_files(
    schema: CanonicalSchema,
    defaults: TableDefaults,
    parameters: dict[str, pl.LazyFrame],
    origins: frozenset[str],
) -> list[OtooleFile]:
    """One file for each parameter of the asked set, and not only the ones that hold a row.

    GNU MathProg needs a value for each parameter that its model file declares and gives no
    default of its own, so a parameter that this model states no row of writes an empty file
    and a declaration of its default. A reader then takes that default at every key.
    """
    return [
        _build_parameter_file(schema, defaults, name, parameters.get(name))
        for name in schema.parameters
        if _is_written_parameter(schema, name, origins)
    ]


def _build_parameter_file(
    schema: CanonicalSchema, defaults: TableDefaults, name: str, table: pl.LazyFrame | None
) -> OtooleFile:
    parameter = schema.parameters[name]
    stem = parameter.osemosys_name
    held = _build_empty_table(parameter) if table is None else table
    rows = held.rename(_build_parameter_column_names(parameter)).select(
        [*parameter.osemosys_columns, RAW_VALUE_COL]
    )
    entry = OtooleTableEntry(
        stem, OtooleEntryType.PARAM, parameter.osemosys_columns, defaults.parameters.get(name)
    )
    return OtooleFile(stem, rows, entry)


def _build_empty_table(parameter: CanonicalParameter) -> pl.LazyFrame:
    """A table of the columns of one parameter and no row, which writes a header and nothing."""
    columns: dict[str, pl.DataType | type[pl.DataType]] = {
        column: pl.Int64 if parameter.get_column_set(column) == YEAR else pl.Utf8
        for column in parameter.column_names
    }
    return pl.LazyFrame(schema={**columns, VALUE_COL: pl.Float64})


def _build_parameter_column_names(parameter: CanonicalParameter) -> dict[str, str]:
    names = dict(zip(parameter.column_names, parameter.osemosys_columns, strict=True))
    return {**names, VALUE_COL: RAW_VALUE_COL}


def _build_extension_files(
    schema: CanonicalSchema, defaults: TableDefaults, extensions: dict[str, pl.LazyFrame]
) -> list[OtooleFile]:
    return [
        _build_extension_file(schema, defaults, name, table) for name, table in extensions.items()
    ]


def _build_extension_file(
    schema: CanonicalSchema, defaults: TableDefaults, name: str, table: pl.LazyFrame
) -> OtooleFile:
    columns = _build_extension_column_names(schema, table.collect_schema().names())
    entry = _build_extension_entry(name, list(columns.values()), defaults)
    return OtooleFile(name, table.rename(columns), entry)


def _build_extension_entry(
    name: str, columns: list[str], defaults: TableDefaults
) -> OtooleTableEntry:
    """A raw set that no canonical set matches holds its members alone, so it stays a set."""
    if name not in defaults.extensions:
        return OtooleTableEntry(name, OtooleEntryType.SET, [], None)
    indices = [column for column in columns if column != RAW_VALUE_COL]
    return OtooleTableEntry(name, OtooleEntryType.PARAM, indices, defaults.extensions[name])


def _build_extension_column_names(schema: CanonicalSchema, columns: list[str]) -> dict[str, str]:
    names = _build_osemosys_column_names(schema)
    return {column: names.get(column, column) for column in columns}


def _build_osemosys_column_names(schema: CanonicalSchema) -> dict[str, str]:
    """`start_region` and `end_region` both come from the region set, under its two names."""
    names = {canonical: osemosys for osemosys, canonical in schema.osemosys_set_columns.items()}
    return {
        **names,
        START_REGION: schema.get_osemosys_set_name(REGION),
        END_REGION: OSEMOSYS_SECOND_REGION,
        VALUE_COL: RAW_VALUE_COL,
    }


def _is_written_parameter(schema: CanonicalSchema, name: str, origins: frozenset[str]) -> bool:
    return schema.parameters[name].origin in origins


def _build_left_out(
    schema: CanonicalSchema, parameters: dict[str, pl.LazyFrame], origins: frozenset[str]
) -> dict[str, str]:
    return {
        schema.parameters[name].osemosys_name: schema.parameters[name].origin
        for name in parameters
        if not _is_written_parameter(schema, name, origins)
    }
