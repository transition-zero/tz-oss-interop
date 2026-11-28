"""The canonical parameter tables of one component group, and the events of each value.

Each value of the group names the parameter that holds it and the keys that name it, so one
writer serves them all: it groups the values by parameter and writes one row for each year of
the model where the parameter takes a year.

A value that equals the default of its parameter needs no row, because OSeMOSYS reads the
default where a model states nothing. So a storage that may empty writes no `MinStorageCharge`
row.
"""

from __future__ import annotations

from collections.abc import Sequence

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.constants import YEAR
from interop.plugins.shared.osemosys_canonical.schema import load_canonical_schema
from interop.plugins.shared.sienna_osemosys_translations.constants import NAME_SEPARATOR
from interop.plugins.shared.sienna_osemosys_translations.destination import (
    ParameterRows,
    append_parameter_rows,
    build_rows_over_years,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_derived,
    build_not_mapped,
    build_osemosys_parameter,
)
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    WrittenValue,
    WrittenValues,
)


def set_value_tables(
    state: State, sources: WrittenValues, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    """Write each value that the group states, over every year that its parameter keys."""
    for parameter in _list_parameters(sources):
        stated = [value for value in sources.values if _is_stated(value, parameter)]
        _append_rows(state, parameter, _list_rows(stated, years))
        _record_values(stated, recorder)
    _report_absent(sources, recorder)


def _list_parameters(sources: WrittenValues) -> list[str]:
    """Each parameter that a value of the group fills, in the order that the values state it."""
    return list(dict.fromkeys(value.parameter for value in sources.values))


def _is_stated(value: WrittenValue, parameter: str) -> bool:
    """Whether the value fills `parameter` with something that its default does not hold."""
    if value.parameter != parameter:
        return False
    default = load_canonical_schema().parameters[parameter].default
    return default is None or value.value != default


def _list_rows(stated: Sequence[WrittenValue], years: Sequence[int]) -> ParameterRows:
    return [
        row
        for value in stated
        for row in build_rows_over_years(
            value.parameter, value.keys, value.value, _list_years(value, years)
        )
    ]


def _list_years(value: WrittenValue, years: Sequence[int]) -> Sequence[int]:
    """The one year that the value states, or every year of the model where it states none."""
    return years if value.year is None else [value.year]


def _record_values(stated: Sequence[WrittenValue], recorder: ScopedRecorder) -> None:
    """One event for each value, and not one for each year that the value holds in."""
    for value in stated:
        destination = build_osemosys_parameter(
            value.parameter, _build_name(value), value.value, value.unit
        )
        recorder.append(build_derived([value.source], [destination], value.derivation))


def _build_name(value: WrittenValue) -> str:
    """A value is named by each key member that the schema names, and by its own year."""
    members = [key for column, key in value.keys.items() if column != YEAR]
    if value.year is not None:
        members.append(str(value.year))
    return NAME_SEPARATOR.join(members)


def _report_absent(sources: WrittenValues, recorder: ScopedRecorder) -> None:
    """One `NOT_MAPPED` event for each value of the group that no Sienna field states."""
    for absent in sources.absent:
        recorder.append(build_not_mapped([absent.source], absent.note))


def _append_rows(state: State, parameter: str, rows: ParameterRows) -> None:
    if rows:
        append_parameter_rows(state, parameter, rows)
