"""The canonical parameter tables of one component group, and the events of each value.

Each value of the group names the parameter that holds it and the keys that name it, so one
writer serves them all: it groups the values by parameter and writes one row for each year of
the model where the parameter takes a year.

A value that equals the default of its parameter needs no row, because OSeMOSYS reads the
default where a model states nothing. So a storage that may empty writes no `MinStorageCharge`
row.

An OSeMOSYS CSV file holds one row for each key of its parameter, so the writer gives each key
one row. An activity ratio states how much of one fuel one unit of the activity moves, and a
component can move one fuel through two ports, so the values of one key sum. Every other
parameter states one fact about one key, so the writer keeps the first value of each key and
writes no second row for it. Two `constraint` records that name
one member reach this, because OSeMOSYS keys the tag of a member by the member and not by the
policy. Two values of one key that agree cost the written model nothing, so the writer reports
only a later value that states a different number.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import NamedTuple

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.constants import YEAR, FlowParameter
from interop.plugins.shared.osemosys_canonical.schema import load_canonical_schema
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    NAME_SEPARATOR,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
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
    LONG_LIFE_WARNING,
    NO_LIFE_WARNING,
    UNHELD_NUMBER_WARNING,
    UNHELD_YEAR_WARNING,
    ZERO_DIVISOR_WARNING,
    AbsentValue,
    WrittenValue,
    WrittenValues,
    build_long_life_note,
    build_no_life_note,
    build_unheld_number_note,
    build_unheld_year_note,
    build_zero_divisor_note,
    is_life_divisor_held,
    is_life_held,
    is_long_life_held,
    is_number_held,
)
from interop.plugins.shared.sienna_osemosys_translations.years import is_year_written
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

# What keys one row of a parameter table: the parameter, its key columns and its own year.
_ValueKey = tuple[str, tuple[tuple[str, str], ...], int | None]

_REPEATED_NOTE = (
    "another component of the group states {kept:g} for this key of {parameter}, and an "
    "OSeMOSYS CSV file holds one row for each key, so the written model keeps that value"
)
# The parameters whose values of one key sum, because each states a part of one quantity: a
# technology can take one fuel in through two ports, and OSeMOSYS holds one ratio for the fuel.
_SUMMED_PARAMETERS: frozenset[str] = frozenset(
    {FlowParameter.INPUT_ACTIVITY_RATIO, FlowParameter.OUTPUT_ACTIVITY_RATIO}
)
_ABSENT_WARNING = "%s: %d value(s) reach no row of the written model: %s. Each one: %s"
_REPEATED_WARNING = (
    "%s: %d value(s) state another number for a key of a parameter that a value of the group "
    "already states, so the written model keeps the first of each: %s"
)


def set_value_tables(
    state: State, sources: WrittenValues, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    """Write each value that the group states, over every year that its parameter keys."""
    held = _drop_faulty(sources.values, recorder)
    written = _drop_unwritten_years(held, years, recorder)
    for parameter in _list_parameters(written):
        stated = [value for value in written if _is_stated(value, parameter)]
        single = _list_single_values(stated, recorder)
        append_parameter_rows(state, parameter, _list_rows(single.written, years))
        _record_values(single.recorded, recorder)
    _report_absent(sources, recorder)


class _ValueFault(NamedTuple):
    """One reason that the written model holds no row of a value, and what a report says."""

    is_faulty: Callable[[WrittenValue], bool]
    build_note: Callable[[str, float], str]
    warning: str


def _is_number_unheld(value: WrittenValue) -> bool:
    """A Sienna field can state a number whose own units reach the written model as a number
    that no data file holds, or that the model file overflows where it multiplies it."""
    return not is_number_held(value.value)


def _is_life_unheld(value: WrittenValue) -> bool:
    """A life of 0 or below is no life of a component of a model."""
    return not is_life_held(value.parameter, value.value)


def _is_long_life_unheld(value: WrittenValue) -> bool:
    """A life that the model file cannot raise the discount rate to stops GNU MathProg."""
    return not is_long_life_held(value.parameter, value.value)


def _is_divisor_unheld(value: WrittenValue) -> bool:
    """A life so small that the divisor of the model file rounds to 0 stops GNU MathProg."""
    return not is_life_divisor_held(value.parameter, value.value)


_VALUE_FAULTS: tuple[_ValueFault, ...] = (
    _ValueFault(_is_number_unheld, build_unheld_number_note, UNHELD_NUMBER_WARNING),
    _ValueFault(_is_life_unheld, build_no_life_note, NO_LIFE_WARNING),
    _ValueFault(_is_long_life_unheld, build_long_life_note, LONG_LIFE_WARNING),
    _ValueFault(_is_divisor_unheld, build_zero_divisor_note, ZERO_DIVISOR_WARNING),
)


def _drop_faulty(values: Sequence[WrittenValue], recorder: ScopedRecorder) -> list[WrittenValue]:
    """Each value that the written model holds a row of, with a report for each other value.

    The leg leaves one faulty value out and keeps every other value of its component.
    """
    found = [(value, _find_fault(value)) for value in values]
    for fault in _VALUE_FAULTS:
        _report_fault([value for value, held in found if held is fault], fault, recorder)
    return [value for value, held in found if held is None]


def _drop_unwritten_years(
    values: Sequence[WrittenValue], years: Sequence[int], recorder: ScopedRecorder
) -> list[WrittenValue]:
    """Each value of a year that the written model holds, with a report for each other value.

    The leg drops a year that no canonical table keys and a year that sits too far from the
    first year of the model, so a value of such a year reaches no row.
    """
    unwritten = [value for value in values if not is_year_written(value.year, years)]
    for value in unwritten:
        note = build_unheld_year_note(value.parameter, value.year)
        recorder.append(build_not_mapped(value.sources, note))
    if unwritten:
        names = [f"{value.parameter} {_build_name(value)}" for value in unwritten]
        log.warning(UNHELD_YEAR_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))
    return [value for value in values if is_year_written(value.year, years)]


def _find_fault(value: WrittenValue) -> _ValueFault | None:
    """The first reason that the written model holds no row of the value, where one holds."""
    return next((fault for fault in _VALUE_FAULTS if fault.is_faulty(value)), None)


def _report_fault(
    faulty: Sequence[WrittenValue], fault: _ValueFault, recorder: ScopedRecorder
) -> None:
    """One `NOT_MAPPED` event for each value of one fault, and one warning for the lot."""
    if not faulty:
        return
    for value in faulty:
        note = fault.build_note(value.parameter, value.value)
        recorder.append(build_not_mapped(value.sources, note))
    names = [f"{value.parameter} {_build_name(value)}" for value in faulty]
    log.warning(fault.warning, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _list_parameters(values: Sequence[WrittenValue]) -> list[str]:
    """Each parameter that a value of the group fills, in the order that the values state it."""
    return list(dict.fromkeys(value.parameter for value in values))


class _SingleValues(NamedTuple):
    """The value that each key writes, and each value whose own field reached a written row.

    A second value of one key that states the same number reached that row, so it keeps its
    event. A second value that states another number reached nothing, so it takes the report
    of `_report_repeated` and no event of its own.
    """

    written: list[WrittenValue]
    recorded: list[WrittenValue]


def _list_single_values(values: Sequence[WrittenValue], recorder: ScopedRecorder) -> _SingleValues:
    """The first value of each key, and a report of every later one of another number.

    The values that reach here state a number that the default of their parameter does not
    hold, so each one writes a row and two of one key would write two rows of it.
    """
    keyed = _build_keyed_values(values)
    _report_repeated(keyed.repeated, recorder)
    written = list(keyed.kept.values())
    return _SingleValues(written, [*written, *keyed.agreed])


class _KeyedValues(NamedTuple):
    """The value that each key holds, and each later value of a key that one already holds.

    `agreed` holds each later value that states the number that its key already holds, and
    `repeated` pairs each later value that states another number with the value that it reads.
    """

    kept: dict[_ValueKey, WrittenValue]
    agreed: list[WrittenValue]
    repeated: list[tuple[WrittenValue, WrittenValue]]


def _build_keyed_values(values: Sequence[WrittenValue]) -> _KeyedValues:
    """Each value of the group, against the key that it writes a row of."""
    keyed = _KeyedValues({}, [], [])
    for value in values:
        key = _build_key(value)
        if key not in keyed.kept or value.parameter in _SUMMED_PARAMETERS:
            keyed.kept[key] = _build_summed_value(keyed.kept.get(key), value)
        elif keyed.kept[key].value == value.value:
            keyed.agreed.append(value)
        else:
            keyed.repeated.append((value, keyed.kept[key]))
    return keyed


def _build_summed_value(held: WrittenValue | None, value: WrittenValue) -> WrittenValue:
    """The value that one key holds once this value joins it, which names every field behind it.

    A technology can take one fuel in through two ports, and OSeMOSYS holds one ratio for the
    fuel, so the two values of that key sum.
    """
    if held is None:
        return value
    return held._replace(
        value=held.value + value.value,
        other_sources=(*held.other_sources, *value.sources),
    )


def _build_key(value: WrittenValue) -> _ValueKey:
    """What one row of the written model is keyed by: its parameter, its keys and its year."""
    return value.parameter, tuple(sorted(value.keys.items())), value.year


def _report_repeated(
    repeated: Sequence[tuple[WrittenValue, WrittenValue]], recorder: ScopedRecorder
) -> None:
    for value, held in repeated:
        note = _REPEATED_NOTE.format(kept=held.value, parameter=value.parameter)
        recorder.append(build_not_mapped([value.source], note))
    if repeated:
        names = [f"{value.parameter} {_build_name(value)}" for value, _ in repeated]
        log.warning(_REPEATED_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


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
    """One event for each value, and not one for each year that the value holds in.

    A value that states another number for a key that an earlier value wrote reaches no row
    of the written model, so `_list_single_values` leaves it out and it takes the report of
    `_report_repeated` instead.
    """
    for value in stated:
        destination = build_osemosys_parameter(
            value.parameter, _build_name(value), value.value, value.unit
        )
        recorder.append(build_derived(value.sources, [destination], value.derivation))


def _build_name(value: WrittenValue) -> str:
    """A value is named by each key member that the schema names, and by its own year."""
    members = [key for column, key in value.keys.items() if column != YEAR]
    if value.year is not None:
        members.append(str(value.year))
    return NAME_SEPARATOR.join(members)


def _report_absent(sources: WrittenValues, recorder: ScopedRecorder) -> None:
    """One `NOT_MAPPED` event for each value of the group that no Sienna field states.

    The console reads one warning for each note, and not one for each value, because a real
    model states one cause hundreds of times.
    """
    for absent in sources.absent:
        recorder.append(build_not_mapped([absent.source], absent.note))
    _warn_absent(sources.absent)


def _warn_absent(absent: Sequence[AbsentValue]) -> None:
    by_note: dict[str, list[str]] = {}
    for value in absent:
        by_note.setdefault(value.note, []).append(_build_absent_name(value))
    for note, names in sorted(by_note.items()):
        log.warning(
            _ABSENT_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), note, name_a_few(names)
        )


def _build_absent_name(absent: AbsentValue) -> str:
    """How a warning names one value, which is the component and the field behind it."""
    return f"{absent.source.name}.{absent.source.attribute}"
