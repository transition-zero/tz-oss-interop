"""Keep every row of the written model to a number that GNU MathProg holds.

`written_values.py` states the range of a written number, and the writer of a component group
reports each value of a component that falls outside it. A group that writes a table of its
own reaches no such writer, so this pass reads the finished tables and drops what is left.

The demand of a load is the one value of the leg that a group derives over a whole series, and
`EQ_SpecifiedDemand` divides it by `YearSplit`, so a rate of megawatts that no model holds
reaches GNU MathProg through it. A finished table holds no Sienna component, so a report names
the key of the row and not the component that wrote it.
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
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    build_unheld_number_note,
    express_is_number_held,
)
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

_UNHELD_WARNING = (
    "%s: %d row(s) of the written model state a number that GNU MathProg cannot hold, so it "
    "holds no row for each: %s"
)


def drop_unheld_numbers(state: State, recorder: ScopedRecorder) -> None:
    """Drop each row of the finished tables whose value the written model cannot hold."""
    dropped: list[tuple[str, dict[str, Any]]] = []
    for parameter, table in list_destination_parameter_tables(state).items():
        dropped.extend(_drop_unheld_rows(state, parameter, table))
    _report_dropped(dropped, recorder)


def _drop_unheld_rows(
    state: State, parameter: str, table: pl.LazyFrame
) -> list[tuple[str, dict[str, Any]]]:
    """Write back the rows of one table that the written model holds, and name the rest."""
    held = _express_is_held()
    unheld = table.filter(~held).collect()
    if unheld.height == 0:
        return []
    set_destination_canonical_table(
        state, CanonicalTable(TableKind.PARAMETER, parameter, table.filter(held))
    )
    return [(parameter, row) for row in unheld.iter_rows(named=True)]


def _express_is_held() -> pl.Expr:
    """Whether the written model holds the value of the row, which a null leaves to its own rule."""
    return express_is_number_held(VALUE_COL).fill_null(value=True)


def _report_dropped(dropped: list[tuple[str, dict[str, Any]]], recorder: ScopedRecorder) -> None:
    """One `NOT_MAPPED` event for each dropped row, and one warning for the lot."""
    if not dropped:
        return
    for parameter, row in dropped:
        note = build_unheld_number_note(parameter, row[VALUE_COL])
        destination = build_osemosys_parameter(parameter, _build_name(row), row[VALUE_COL])
        recorder.append(build_not_mapped([], note, destinations=[destination]))
    names = [f"{parameter} {_build_name(row)}" for parameter, row in dropped]
    log.warning(_UNHELD_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _build_name(row: dict[str, Any]) -> str:
    """The key of one row, as the name that a reader of the written model reads it under."""
    members = [str(value) for column, value in row.items() if column != VALUE_COL]
    return NAME_SEPARATOR.join(members)
