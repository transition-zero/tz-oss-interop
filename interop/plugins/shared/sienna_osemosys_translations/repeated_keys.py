"""Keep one row of each key of each parameter table of the written model.

Two Sienna components can reach one member of one set: a generator and a line of one name
both reach the `TECHNOLOGY` set, and the written model cannot tell them apart. Each component
group writes its own rows, so no group sees the row that another group wrote for the same
key. GNU MathProg refuses a datafile that gives one key two values, so the model does not
load at all.

This pass runs over the finished tables, keeps the first row of each key and reports each row
that it drops. A finished table holds no Sienna component, so a report names the key and the
value of the row and not the component that wrote it. Two records of one sidecar kind reach one
key too, such as two representative periods that state one season, so the row that the pass
keeps is not always the row of another component.
"""

from __future__ import annotations

import logging
from typing import Any

import polars as pl

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.canonical_stage import (
    CanonicalTable,
    set_destination_canonical_table,
)
from interop.plugins.shared.osemosys_canonical.constants import VALUE_COL, TableKind
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    NAME_SEPARATOR,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.destination import (
    list_destination_parameter_tables,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_not_mapped,
    build_osemosys_parameter,
)
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

_REPEATED_NOTE = (
    "an earlier row of {parameter} already states {kept} at this key, and the written model "
    "gives one key one value, so this value is left out"
)
_REPEATED_WARNING = (
    "%s: %d value(s) repeat a key that an earlier row of the same table already states, so "
    "each is left out: %s"
)
# The columns that mark one row while the pass reads it, which no canonical table holds.
_ROW_ORDER = "row_order"
_KEPT_ORDER = "kept_order"
_KEPT_VALUE = "kept_value"
_PARAMETER = "parameter"


def drop_repeated_keys(state: State, recorder: ScopedRecorder) -> None:
    """Keep the first row of each key of each parameter table, and report the rest."""
    dropped: list[dict[str, Any]] = []
    for parameter, table in list_destination_parameter_tables(state).items():
        whole = table.collect()
        kept = _drop_repeated(whole, parameter, dropped)
        if kept.height < whole.height:
            set_destination_canonical_table(
                state, CanonicalTable(TableKind.PARAMETER, parameter, kept.lazy())
            )
    _report_dropped(dropped, recorder)


def _drop_repeated(
    table: pl.DataFrame, parameter: str, dropped: list[dict[str, Any]]
) -> pl.DataFrame:
    """The rows of one table whose key no earlier row of the table holds."""
    keys = [column for column in table.columns if column != VALUE_COL]
    if not keys or table.height == 0:
        return table
    marked = _build_marked(table, keys)
    repeated = pl.col(_ROW_ORDER) != pl.col(_KEPT_ORDER)
    dropped.extend(
        {**row, _PARAMETER: parameter}
        for row in marked.filter(repeated).sort(_ROW_ORDER).iter_rows(named=True)
    )
    return marked.filter(~repeated).drop(_ROW_ORDER, _KEPT_ORDER, _KEPT_VALUE)


def _build_marked(table: pl.DataFrame, keys: list[str]) -> pl.DataFrame:
    """Each row of one table, with the order and the value of the first row of its key."""
    ordered = table.with_row_index(_ROW_ORDER)
    first = ordered.group_by(keys).agg(
        pl.col(_ROW_ORDER).min().alias(_KEPT_ORDER),
        pl.col(VALUE_COL).sort_by(_ROW_ORDER).first().alias(_KEPT_VALUE),
    )
    # A key column can hold a null, and a null that joins nothing would keep every row of it.
    return ordered.join(first, on=keys, how="left", nulls_equal=True, maintain_order="left")


def _report_dropped(dropped: list[dict[str, Any]], recorder: ScopedRecorder) -> None:
    for row in dropped:
        parameter = str(row[_PARAMETER])
        destination = build_osemosys_parameter(parameter, _build_name(row), row[VALUE_COL])
        note = _REPEATED_NOTE.format(kept=row[_KEPT_VALUE], parameter=parameter)
        recorder.append(build_not_mapped([], note, destinations=[destination]))
    if dropped:
        names = [f"{row[_PARAMETER]} {_build_name(row)}" for row in dropped]
        log.warning(_REPEATED_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _build_name(row: dict[str, Any]) -> str:
    """The key of one row, as the name that a reader of the written model reads it under."""
    members = [
        str(value)
        for column, value in row.items()
        if column not in (VALUE_COL, _ROW_ORDER, _KEPT_ORDER, _KEPT_VALUE, _PARAMETER)
    ]
    return NAME_SEPARATOR.join(members)
