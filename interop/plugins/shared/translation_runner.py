"""Shared utilities for implementing translation pipeline steps.

A filter step can be broken down as:
1. Filtering source components with ``filter_component`` to select components by a condition,
    emit COMPONENT_SKIPPED events for the rest, and warn once naming a few of them.
    ``drop_skipped`` applies a sequence of ``SkipRule`` in order, and ``report_not_mapped``
    records NOT_MAPPED, not COMPONENT_SKIPPED, for a value that a component survives without.
2. One or more sequences of ``Translation``, each applied by ``apply_translations`` to create
    new columns and emit the corresponding DEFAULT_APPLIED or VALUE_DERIVED events.
3. ``finalise`` to select only the appropriate destination columns from the table, and
    null-initialise and emit NOT_MAPPED events for any column not created by a Translation.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import polars as pl

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import ALL_COMPONENTS, Framework
from interop.plugins.shared.sienna_constants import SiennaACBusCol
from interop.plugins.shared.warning_text import name_a_few
from interop.ports.outbound.reporting import (
    DestinationField,
    EventKind,
    SourceField,
    TranslationEvent,
)

log = logging.getLogger(__name__)

# Each component module binds these to a framework + component (e.g. PyPSA Generator,
# Sienna ThermalStandard) and passes them to the factory helpers below.
SourceFieldFactory = Callable[..., SourceField]
DestinationFieldFactory = Callable[..., DestinationField]


@dataclass
class Translation:
    exprs: list[pl.Expr]
    make_events: Callable[[dict[str, Any], dict[str, Any]], Sequence[TranslationEvent]]


def row_source_translation(
    source_field: SourceFieldFactory,
    dest_field: DestinationFieldFactory,
    *,
    name_col: str,
    source_col_of: Callable[[dict[str, Any]], str],
    dest_col: str,
    expr: pl.Expr,
    unit: str | None = None,
    derivation: str = "direct",
    note: str | None = None,
) -> Translation:
    """A VALUE_DERIVED translation whose expression reads a different column for each row.

    ``source_col_of`` reads the row and answers the column that row was read from, so the
    event names it rather than one column the whole table shares.
    """

    def make_events(old: dict[str, Any], new: dict[str, Any]) -> Sequence[TranslationEvent]:
        attribute = source_col_of(old)
        return [
            TranslationEvent(
                kind=EventKind.VALUE_DERIVED,
                sources=[source_field(old[name_col], attribute, old[attribute], unit)],
                destinations=[dest_field(old[name_col], dest_col, new[dest_col], unit)],
                derivation=derivation,
                note=note,
            )
        ]

    return Translation(exprs=[expr.alias(dest_col)], make_events=make_events)


def direct_translation(
    source_field: SourceFieldFactory,
    dest_field: DestinationFieldFactory,
    *,
    name_col: str,
    source_col: str,
    dest_col: str,
    expr: pl.Expr | None = None,
    unit: str | None = None,
    derivation: str = "direct",
    note: str | None = None,
) -> Translation:
    """A VALUE_DERIVED translation carrying one source column to one destination column.

    ``expr`` defaults to ``pl.col(source_col)`` for a verbatim copy; pass an expression for a
    computed value (the event still attributes it to ``source_col``). ``name_col`` is the source
    column holding the component instance name used in both the source and destination fields.
    ``note`` is what the report carries against the component beside the derivation.
    """
    return row_source_translation(
        source_field,
        dest_field,
        name_col=name_col,
        source_col_of=lambda _row: source_col,
        dest_col=dest_col,
        expr=pl.col(source_col) if expr is None else expr,
        unit=unit,
        derivation=derivation,
        note=note,
    )


def default_translation(
    dest_field: DestinationFieldFactory,
    *,
    name_col: str,
    dest_col: str,
    value: Any,
    note: str,
    dtype: pl.DataType | type[pl.DataType] | None = None,
    unit: str | None = None,
) -> Translation:
    """A TRANSLATOR_DEFAULT_APPLIED translation writing a constant to a destination column.

    ``dtype`` is required only when the literal alone is ambiguous (e.g. a null with a struct
    type). ``name_col`` is the source column holding the component instance name.
    """
    literal = pl.lit(value, dtype=dtype) if dtype is not None else pl.lit(value)

    def make_events(old: dict[str, Any], _new: dict[str, Any]) -> Sequence[TranslationEvent]:
        return [
            TranslationEvent(
                kind=EventKind.TRANSLATOR_DEFAULT_APPLIED,
                destinations=[dest_field(old[name_col], dest_col, value, unit)],
                note=note,
            )
        ]

    return Translation(exprs=[literal.alias(dest_col)], make_events=make_events)


def row_position_id_translation(
    dest_field: DestinationFieldFactory,
    *,
    dest_name_col: str,
    id_col: str,
    note: str,
    start: int = 1,
) -> Translation:
    """A TRANSLATOR_DEFAULT_APPLIED translation assigning a row-position integer id.

    ``dest_name_col`` is the destination name column (computed in the same batch) used to label
    the event. ``start`` is the id the first row takes, for a table that shares one counter
    with the tables written beside it rather than numbering from one of its own.
    """

    def make_events(_old: dict[str, Any], new: dict[str, Any]) -> Sequence[TranslationEvent]:
        return [
            TranslationEvent(
                kind=EventKind.TRANSLATOR_DEFAULT_APPLIED,
                destinations=[dest_field(new[dest_name_col], id_col, new[id_col])],
                note=note,
            )
        ]

    return Translation(
        exprs=[pl.int_range(start, start + pl.len(), dtype=pl.Int64).alias(id_col)],
        make_events=make_events,
    )


# A step adds this column to a source table. It holds the id that the first row takes.
FIRST_ID_COLUMN = "_first_id"


def build_first_free_id(state: State) -> int:
    """The id after every id that the component tables in ``state`` already hold.

    Ids are unique across the whole document, so each table counts on from the tables written
    before it. A component table is a table with an id column.
    """
    return 1 + sum(
        table.height
        for table in state.destination_tables.values()
        if SiennaACBusCol.ID in table.columns
    )


def enrich_first_id(table: pl.DataFrame, state: State) -> pl.DataFrame:
    """Add the ``FIRST_ID_COLUMN`` column that ``express_document_id`` reads."""
    first_id = pl.lit(build_first_free_id(state), dtype=pl.Int64)
    return table.with_columns(first_id.alias(FIRST_ID_COLUMN))


def express_document_id() -> pl.Expr:
    """Ids that count on from the first free id, one for each row."""
    return pl.col(FIRST_ID_COLUMN) + pl.int_range(0, pl.len(), dtype=pl.Int64)


def build_document_id_translation(
    dest_field: DestinationFieldFactory, *, dest_name_col: str, id_col: str, note: str
) -> Translation:
    """A TRANSLATOR_DEFAULT_APPLIED translation that numbers rows from the first free id."""
    position = row_position_id_translation(
        dest_field, dest_name_col=dest_name_col, id_col=id_col, note=note
    )
    return Translation(
        exprs=[express_document_id().alias(id_col)], make_events=position.make_events
    )


def fill_defaults(
    table: pl.DataFrame,
    float_defaults: list[tuple[str, float | None]],
    bool_defaults: list[tuple[str, bool]] | None = None,
    str_defaults: list[tuple[str, str]] | None = None,
) -> pl.DataFrame:
    """Add absent source columns at their PyPSA default and fill nan/null in present ones.

    A column missing entirely (all components shared the default, so PyPSA omitted it) is added
    as a literal. A present column has its nan/null entries filled to the default. A ``None``
    float default means "no default": the column is added/filled as null (nan coerced to null,
    nulls left in place). Bool and str columns are never nan, so only nulls are filled.
    """
    never_nan: list[tuple[str, bool | str]] = [*(bool_defaults or []), *(str_defaults or [])]
    table = _add_absent_columns(table, float_defaults, pl.Float64)
    table = _add_absent_columns(table, bool_defaults or [], pl.Boolean)
    table = _add_absent_columns(table, str_defaults or [], pl.String)
    return table.with_columns(
        [
            *_build_float_fills(float_defaults),
            *(pl.col(col).fill_null(value) for col, value in never_nan),
        ]
    )


def _add_absent_columns(
    table: pl.DataFrame, defaults: Sequence[tuple[str, Any]], dtype: pl.DataType | type[pl.DataType]
) -> pl.DataFrame:
    return table.with_columns(
        [
            pl.lit(value, dtype=dtype).alias(col)
            for col, value in defaults
            if col not in table.columns
        ]
    )


def _build_float_fills(defaults: Sequence[tuple[str, float | None]]) -> list[pl.Expr]:
    """A None default leaves nulls in place, so nan is coerced to null and nothing else moves."""
    return [
        pl.col(col).fill_nan(value)
        if value is None
        else pl.col(col).fill_nan(value).fill_null(value)
        for col, value in defaults
    ]


def apply_translations(
    table: pl.DataFrame,
    translations: list[Translation],
    recorder: ScopedRecorder,
) -> pl.DataFrame:
    """Apply one batch of translations: single with_columns then single iter_rows."""
    all_exprs = [e for t in translations for e in t.exprs]
    new_table = table.with_columns(all_exprs) if all_exprs else table
    for old_row, new_row in zip(
        table.iter_rows(named=True),
        new_table.iter_rows(named=True),
        strict=True,
    ):
        for t in translations:
            for event in t.make_events(old_row, new_row):
                recorder.append(event)
    return new_table


@dataclass(frozen=True)
class SkippedNames:
    """The values one warning lists, and the word that says what they are."""

    column: str
    label: str


# The warning already counts the components in the same sentence, so the default does not.
DROPPED_NAMES_LABEL = "Each one"


@dataclass(frozen=True)
class SkipReport:
    """One reason a filter drops rows or leaves out values, as the events and the warning read it.

    ``reason`` completes the sentence "N Generator(s) <reason>, so each is left out".
    ``counted_noun`` is what stands where "Generator(s)" does, already plural.
    ``note`` is what the report carries against each component; the callable form reads the
    row it names. ``listed`` overrides the column the warning lists and the word that says
    what those values are. ``attribute_col`` names the one source attribute a drop turns
    on, so the event carries that attribute and its value. ``attribute_name`` is what the
    source calls that column, where the rule reads it under another name; the callable form
    reads the row, for a table whose rows come from two kinds of source and state the name of
    the field in a column of their own. ``attribute_unit`` is the unit the source states that
    value in.
    """

    pipeline: str
    framework: str
    component: str
    name_col: str
    reason: str
    counted_noun: str
    note: str | Callable[[dict[str, Any]], str]
    listed: SkippedNames | None = None
    attribute_col: str | None = None
    attribute_name: str | Callable[[dict[str, Any]], str] | None = None
    attribute_unit: str | None = None

    @property
    def listing(self) -> SkippedNames:
        """What the warning lists, which is the components themselves unless stated."""
        return self.listed or SkippedNames(column=self.name_col, label=DROPPED_NAMES_LABEL)

    def build_event(self, row: dict[str, Any]) -> TranslationEvent:
        """The COMPONENT_SKIPPED event of a row that the translation leaves out."""
        return self._build_event(EventKind.COMPONENT_SKIPPED, row)

    def build_not_mapped_event(self, row: dict[str, Any]) -> TranslationEvent:
        """The NOT_MAPPED event of a row whose value the translation leaves out."""
        return self._build_event(EventKind.NOT_MAPPED, row)

    def _build_event(self, kind: EventKind, row: dict[str, Any]) -> TranslationEvent:
        return TranslationEvent(
            kind=kind,
            sources=[self._build_source_field(row)],
            note=self.note(row) if callable(self.note) else self.note,
        )

    def _build_source_field(self, row: dict[str, Any]) -> SourceField:
        if self.attribute_col is None:
            return SourceField(
                framework=self.framework, component=self.component, name=row[self.name_col]
            )
        return SourceField(
            framework=self.framework,
            component=self.component,
            name=row[self.name_col],
            attribute=self._build_attribute(row),
            value=row[self.attribute_col],
            unit=self.attribute_unit,
        )

    def _build_attribute(self, row: dict[str, Any]) -> str | None:
        """What the source calls the attribute of one row, which a column can state."""
        if callable(self.attribute_name):
            return self.attribute_name(row)
        return self.attribute_name or self.attribute_col


@dataclass(frozen=True)
class SkipRule:
    """Rows a filter cannot translate: which to keep, and how to report the rest."""

    keep: pl.Expr
    report: SkipReport


def filter_component(
    table: pl.DataFrame,
    condition: pl.Expr,
    report: SkipReport,
    recorder: ScopedRecorder,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Split table into (passing, skipped), record each skipped row, and warn once for the lot."""
    passing, skipped = _split_rows(table, condition)
    for row in skipped.iter_rows(named=True):
        recorder.append(report.build_event(row))
    _warn_dropped(report, skipped)
    return passing, skipped


def drop_skipped(
    table: pl.DataFrame, rules: Sequence[SkipRule], recorder: ScopedRecorder
) -> pl.DataFrame:
    """The rows that pass each rule, applied in order, each through ``filter_component``."""
    for rule in rules:
        table, _ = filter_component(table, rule.keep, rule.report, recorder)
    return table


def report_not_mapped(
    table: pl.DataFrame,
    condition: pl.Expr,
    report: SkipReport,
    recorder: ScopedRecorder,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Split table into (kept, not_mapped), record each row not mapped, and warn once for the lot.

    The twin of ``filter_component`` for a row whose component survives: each row the
    condition does not keep takes a ``NOT_MAPPED`` event rather than ``COMPONENT_SKIPPED``.
    """
    kept, not_mapped = _split_rows(table, condition)
    for row in not_mapped.iter_rows(named=True):
        recorder.append(report.build_not_mapped_event(row))
    _warn_not_mapped(report, not_mapped)
    return kept, not_mapped


def _split_rows(table: pl.DataFrame, condition: pl.Expr) -> tuple[pl.DataFrame, pl.DataFrame]:
    # A null in the filtered column keeps a row in neither half, so it must count as a drop.
    keep = condition.fill_null(False)  # noqa: FBT003
    return table.filter(keep), table.filter(~keep)


def _warn_not_mapped(report: SkipReport, not_mapped: pl.DataFrame) -> None:
    if not_mapped.is_empty():
        return
    listing = report.listing
    log.warning(
        "%s: %d %s %s. %s: %s",
        report.pipeline,
        not_mapped.height,
        report.counted_noun,
        report.reason,
        listing.label,
        name_a_few(_list_named(not_mapped, listing)),
    )


def _list_named(table: pl.DataFrame, listing: SkippedNames) -> list[str]:
    return sorted(str(value) for value in table[listing.column].unique().to_list())


def _warn_dropped(report: SkipReport, skipped: pl.DataFrame) -> None:
    if skipped.is_empty():
        return
    listing = report.listing
    named = _list_named(skipped, listing)
    log.warning(
        "%s: %d %s %s, so each is left out. %s: %s",
        report.pipeline,
        skipped.height,
        report.counted_noun,
        report.reason,
        listing.label,
        name_a_few(named),
    )


def finalise(
    table: pl.DataFrame,
    schema: dict[str, pl.DataType | type[pl.DataType]],
    recorder: ScopedRecorder,
    component: str,
) -> pl.DataFrame:
    """Null-initialise unmapped schema columns, emit NOT_MAPPED events, select to pure schema.

    Any column in ``schema`` not already present in ``table`` is added as null and recorded
    with a single ``NOT_MAPPED`` event per missing column (not per row — these are schema-level
    gaps, not instance-level decisions). The returned DataFrame contains only the schema columns,
    dropping all source and enrichment columns.
    """
    missing = {col: dtype for col, dtype in schema.items() if col not in table.columns}
    if missing:
        table = table.with_columns(
            [pl.lit(None, dtype=dtype).alias(col) for col, dtype in missing.items()]
        )
        for col in missing:
            recorder.append(
                TranslationEvent(
                    kind=EventKind.NOT_MAPPED,
                    destinations=[
                        DestinationField(
                            framework=Framework.SIENNA,
                            component=component,
                            name=ALL_COMPONENTS,
                            attribute=col,
                            value=None,
                        )
                    ],
                    note="no mapping defined for this field in v1",
                )
            )
    return table.select(list(schema))
