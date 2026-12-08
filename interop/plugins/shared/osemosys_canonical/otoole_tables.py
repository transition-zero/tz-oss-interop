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

    `second_region` names each parameter that keys by a second region, with the number of rows
    that it leaves out.

    `inherited_default` names each parameter whose default the OSeMOSYS model file states, with
    the number of rows that it leaves out.
    """

    files: list[OtooleFile]
    units: Units
    left_out: dict[str, str]
    clashed: dict[str, str]
    second_region: dict[str, int]
    inherited_default: dict[str, int]


def build_schema_origins() -> frozenset[str]:
    """Every origin that the canonical schema states, which asks for every parameter."""
    return frozenset(entry.origin for entry in load_canonical_schema().parameters.values())


def build_otoole_model(tables: Sequence[CanonicalTable], origins: frozenset[str]) -> OtooleModel:
    schema = load_canonical_schema()
    held = _build_tables_by_kind(tables)
    defaults = _build_table_defaults(held)
    parameters = held[TableKind.PARAMETER]
    sets = held[TableKind.SET]
    written = _list_written_parameters(schema, origins)
    wants_second_region = origins != CORE_ORIGINS
    extensions = held[TableKind.EXTENSION]
    needs_second_region = wants_second_region or _has_second_region_extension(extensions)
    generated = _build_second_region_files(sets, needs_second_region)
    taken = {**_build_taken_stems(schema, written), **_build_generated_stems(generated)}
    own = _build_own_extensions(extensions, taken)
    declared = _build_declared_sets(schema, written) | _build_extension_sets(schema, own.tables)
    files = [
        *_build_set_files(schema, sets, declared),
        *generated,
        *_build_parameter_files(schema, defaults, parameters, written, wants_second_region),
        *_build_extension_files(schema, defaults, own.tables),
    ]
    units = _build_units(held)
    return OtooleModel(
        files,
        units,
        _build_left_out(schema, parameters, origins),
        own.clashed,
        _build_second_region_rows(schema, parameters, written, wants_second_region),
        _build_inherited_default_rows(schema, parameters, origins),
    )


def _list_written_parameters(schema: CanonicalSchema, origins: frozenset[str]) -> list[str]:
    """Each parameter of the asked set that the written model can declare.

    A parameter whose default the OSeMOSYS model file states is not one of them in a run that
    asks for the core parameter set alone. otoole writes one default into the datafile for
    every parameter that it writes, and GNU MathProg refuses a datafile that states a second
    default for such a parameter. The model file states the same default anyway, and the sink
    reports each row that the written model leaves out with the parameter.
    """
    return [
        name
        for name, entry in schema.parameters.items()
        if entry.origin in origins and (entry.default_from is None or origins != CORE_ORIGINS)
    ]


def _build_inherited_default_rows(
    schema: CanonicalSchema, parameters: dict[str, pl.LazyFrame], origins: frozenset[str]
) -> dict[str, int]:
    """The rows that a parameter of an inherited default leaves out, by the name of it.

    A parameter that this model states no row of loses nothing, because the OSeMOSYS model file
    declares it with the same default, so it reaches no report.
    """
    if origins != CORE_ORIGINS:
        return {}
    counted = {}
    for name, table in parameters.items():
        entry = schema.parameters[name]
        if entry.origin not in origins or entry.default_from is None:
            continue
        height = table.select(pl.len()).collect().item()
        if height:
            counted[entry.osemosys_name] = height
    return counted


def _has_second_region_extension(extensions: dict[str, pl.LazyFrame]) -> bool:
    """Whether an extension table of the stage keys by the second region.

    The sink writes every extension table, whatever the origins the run asks for, so such a
    table names the `_REGION` set of the datafile and the model must declare that set.
    """
    return any(END_REGION in table.collect_schema().names() for table in extensions.values())


def _build_second_region_files(
    sets: dict[str, pl.LazyFrame], needs_second_region: bool
) -> list[OtooleFile]:
    """The set of the second region, which otoole needs to read a table that keys by one.

    The members are the regions of the model, because a route runs between two of them. A
    stock OSeMOSYS model file declares no such set, so a run that asks for the core parameter
    set alone writes none, unless an extension table of the stage keys by it.
    """
    if not needs_second_region:
        return []
    members = sets.get(REGION, _build_empty_set_table())
    entry = OtooleTableEntry(OSEMOSYS_SECOND_REGION, OtooleEntryType.SET, [], None)
    return [
        OtooleFile(
            OSEMOSYS_SECOND_REGION,
            members.rename({VALUE_COL: RAW_VALUE_COL}).select(RAW_VALUE_COL),
            entry,
        )
    ]


def _build_second_region_rows(
    schema: CanonicalSchema,
    parameters: dict[str, pl.LazyFrame],
    written: Sequence[str],
    wants_second_region: bool,
) -> dict[str, int]:
    """The rows that a parameter of two regions leaves out, by the name of that parameter."""
    if wants_second_region:
        return {}
    counted = {}
    for name, table in parameters.items():
        entry = schema.parameters[name]
        if name not in written or not _has_second_region(entry):
            continue
        height = table.select(pl.len()).collect().item()
        if height:
            counted[entry.osemosys_name] = height
    return counted


def _has_second_region(parameter: CanonicalParameter) -> bool:
    """A parameter that one region and a second region key, such as a route between two."""
    return OSEMOSYS_SECOND_REGION in parameter.osemosys_columns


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


def _build_taken_stems(schema: CanonicalSchema, written: Sequence[str]) -> dict[str, str]:
    """The name of each file that a canonical table can write, and what writes it.

    Every canonical set of the schema takes its name, and not only the sets of the stage. A
    parameter of the run and an extension table both declare the sets that they key by, and a
    declared set writes a file even where no table of the stage fills it, so the name of every
    set of the schema can reach a file of the written model.
    """
    set_stems = {
        _build_clash_key(schema.get_osemosys_set_name(name)): _SET_HOLDER for name in schema.sets
    }
    parameter_stems = {
        _build_clash_key(schema.parameters[name].osemosys_name): _PARAMETER_HOLDER
        for name in written
    }
    return {**set_stems, **parameter_stems}


def _build_generated_stems(files: Sequence[OtooleFile]) -> dict[str, str]:
    """The name of each file that the leg writes beside the canonical tables of the stage.

    The set of the second region is such a file, so an extension table of that name would
    overwrite it.
    """
    return {_build_clash_key(file.stem): _SET_HOLDER for file in files}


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
    """One file for each set that the written model declares, and not only the filled ones.

    A parameter of the written model keys by its sets, and a reader of the model needs a file
    of each of them, so a set that this model holds no member of writes an empty file.
    """
    return [
        _build_set_file(schema, name, sets.get(name, _build_empty_set_table()))
        for name in sorted(declared)
    ]


def _build_empty_set_table() -> pl.LazyFrame:
    """A table of the one column of a set and no row, which writes a header and nothing."""
    return pl.LazyFrame(schema={VALUE_COL: pl.Utf8})


def _build_declared_sets(schema: CanonicalSchema, written: Sequence[str]) -> frozenset[str]:
    """Each set that a parameter the model declares keys by, whether this model fills it or not."""
    return frozenset(
        schema.parameters[name].get_column_set(column)
        for name in written
        for column in schema.parameters[name].column_names
    )


def _build_extension_sets(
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
    written: Sequence[str],
    wants_second_region: bool,
) -> list[OtooleFile]:
    """One file for each parameter of the asked set, and not only the ones that hold a row.

    GNU MathProg needs a value for each parameter that its model file declares and gives no
    default of its own, so a parameter that this model states no row of writes an empty file
    and a declaration of its default. A reader then takes that default at every key.
    """
    return [
        _build_parameter_file(schema, defaults, name, parameters.get(name), wants_second_region)
        for name in written
    ]


def _build_parameter_file(
    schema: CanonicalSchema,
    defaults: TableDefaults,
    name: str,
    table: pl.LazyFrame | None,
    wants_second_region: bool,
) -> OtooleFile:
    """One file and one declaration of a parameter, under the columns that otoole can read.

    A stock OSeMOSYS model file declares no set of the second region, so a run that asks for
    the core parameter set alone declares the one region of such a parameter and writes no
    row. A reader of that model takes the default of the parameter at every key.
    """
    parameter = schema.parameters[name]
    stem = parameter.osemosys_name
    columns = _list_otoole_columns(parameter, wants_second_region)
    held = table
    if held is None or (_has_second_region(parameter) and not wants_second_region):
        held = _build_empty_table(parameter)
    rows = held.rename(_build_parameter_column_names(parameter)).select(
        [*parameter.osemosys_columns, RAW_VALUE_COL]
    )
    entry = OtooleTableEntry(
        stem,
        OtooleEntryType.PARAM,
        columns,
        defaults.parameters.get(name),
    )
    return OtooleFile(stem, rows.select([*columns, RAW_VALUE_COL]), entry)


def _list_otoole_columns(parameter: CanonicalParameter, wants_second_region: bool) -> list[str]:
    """The index names of one parameter, where otoole reads one set for one name."""
    if wants_second_region:
        return list(parameter.osemosys_columns)
    return [name for name in parameter.osemosys_columns if name != OSEMOSYS_SECOND_REGION]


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
