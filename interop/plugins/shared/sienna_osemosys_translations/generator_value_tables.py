"""The canonical parameter table of each cost, each emission rate and each bound.

The canonical schema states the key columns of each parameter, so one writer serves them all:
it takes the columns that the schema names, and it writes one row for each year of the model
where the parameter has a year column and the value holds in every year.

A value that equals the default of its parameter needs no row, because OSeMOSYS reads the
default where a model states nothing. So a generator that costs nothing to run writes no
`VariableCost` row, and a rate of 0 writes no `EmissionActivityRatio` row.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple

import polars as pl

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.constants import (
    REGION,
    TECHNOLOGY,
    VALUE_COL,
    YEAR,
)
from interop.plugins.shared.osemosys_canonical.schema import load_canonical_schema
from interop.plugins.shared.osemosys_sienna_constants import (
    ActivityParameter,
    InvestmentParameter,
    SupplyParameter,
)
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
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_columns import (
    SOURCE_COMPONENT,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_flows import (
    PARAMETER,
    SOURCE_ATTRIBUTE,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_values import (
    UNIT,
    build_generator_values,
)
from interop.plugins.shared.sienna_osemosys_translations.generators import GeneratorSources
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    LIFE_PARAMETERS,
    LONG_LIFE_WARNING,
    NO_LIFE_WARNING,
    SMALLEST_LIFE,
    UNHELD_NUMBER_WARNING,
    UNHELD_YEAR_WARNING,
    ZERO_DIVISOR_WARNING,
    build_largest_life,
    build_long_life_note,
    build_no_life_note,
    build_smallest_life,
    build_unheld_number_note,
    build_unheld_year_note,
    build_zero_divisor_note,
    express_is_number_held,
    read_life_rate,
)
from interop.plugins.shared.warning_text import name_a_few
from interop.ports.outbound.reporting import SourceField

log = logging.getLogger(__name__)

# Every parameter that a cost, an emission rate or a bound of a technology fills.
GENERATOR_VALUE_PARAMETERS: tuple[str, ...] = (
    SupplyParameter.VARIABLE_OPERATION_COST,
    SupplyParameter.FIXED_COST,
    InvestmentParameter.CAPITAL_COST,
    InvestmentParameter.LIFETIME,
    SupplyParameter.EMISSION_RATE,
    SupplyParameter.AVAILABILITY_FACTOR,
    SupplyParameter.ACTIVITY_LOWER_LIMIT,
    SupplyParameter.ACTIVITY_UPPER_LIMIT,
    ActivityParameter.MODEL_PERIOD_LOWER_LIMIT,
    ActivityParameter.MODEL_PERIOD_UPPER_LIMIT,
    ActivityParameter.BY_MODE_UPPER_LIMIT,
    ActivityParameter.BY_MODE_LOWER_LIMIT,
    ActivityParameter.DECREASE_BY_MODE_LIMIT,
)

_DERIVATION = (
    "the value of the record, which already divides by the electricity output ratio of the "
    "technology"
)


def set_generator_value_tables(
    state: State, sources: GeneratorSources, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    """Write the cost, the emission rate and the bound of each technology, over every year."""
    if sources.table.height == 0:
        return
    values = build_generator_values(sources, years)
    _report_unheld_years(values.unheld, recorder)
    written = _drop_unusable(values.held, recorder)
    for parameter in GENERATOR_VALUE_PARAMETERS:
        stated = _build_stated(written, parameter)
        append_parameter_rows(state, parameter, _list_rows(stated, parameter, years))
        _record_values(stated, parameter, recorder)


def _report_unheld_years(unheld: Sequence[dict[str, Any]], recorder: ScopedRecorder) -> None:
    """One `NOT_MAPPED` event for each value that no canonical table keys, and one warning.

    The year column of a canonical table is an `Int64`, so a value of a wider year reaches no
    table. The leg leaves that one value out and keeps every other value of the technology.
    """
    if not unheld:
        return
    for row in unheld:
        note = build_unheld_year_note(row[PARAMETER], row[YEAR])
        recorder.append(build_not_mapped([_build_source(row)], note))
    names = [f"{row[PARAMETER]} {_build_name(row, row[PARAMETER])}" for row in unheld]
    log.warning(UNHELD_YEAR_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


class _ValueFault(NamedTuple):
    """One reason that the written model holds no row of a value, and what a report says."""

    express_is_held: Callable[[], pl.Expr]
    build_note: Callable[[str, float], str]
    warning: str


def _express_is_number_held() -> pl.Expr:
    """Whether a data file of the written model states the value of the row."""
    return express_is_number_held(VALUE_COL)


def _express_is_life_held() -> pl.Expr:
    """Whether the value is a life that a component of a model can hold."""
    return _express_is_other_parameter() | (pl.col(VALUE_COL) > SMALLEST_LIFE)


def _express_is_long_life_held() -> pl.Expr:
    """Whether the model file can raise 1 plus the discount rate to the power of this life."""
    largest = _express_life_limit(build_largest_life)
    return _express_is_other_parameter() | (pl.col(VALUE_COL) <= largest)


def _express_is_divisor_held() -> pl.Expr:
    """Whether the divisor of the model file holds a number other than 0 at this life."""
    smallest = _express_life_limit(build_smallest_life)
    return _express_is_other_parameter() | (pl.col(VALUE_COL) >= smallest)


def _express_life_limit(build_limit: Callable[[float], float]) -> pl.Expr:
    """One limit for each row, over the rate that the model file raises for that life.

    The model file raises the storage rate to a storage life and the technology rate to a
    technology life, so one limit of one rate would be the limit of the wrong power.
    """
    limit = pl.lit(None, dtype=pl.Float64)
    for parameter in sorted(str(name) for name in LIFE_PARAMETERS):
        stated = pl.lit(build_limit(read_life_rate(parameter)))
        limit = pl.when(pl.col(PARAMETER) == parameter).then(stated).otherwise(limit)
    return limit


def _express_is_other_parameter() -> pl.Expr:
    """Whether the row states a parameter that holds no life, which no life rule applies to."""
    return ~pl.col(PARAMETER).is_in(sorted(str(parameter) for parameter in LIFE_PARAMETERS))


_VALUE_FAULTS: tuple[_ValueFault, ...] = (
    _ValueFault(_express_is_number_held, build_unheld_number_note, UNHELD_NUMBER_WARNING),
    _ValueFault(_express_is_life_held, build_no_life_note, NO_LIFE_WARNING),
    _ValueFault(_express_is_long_life_held, build_long_life_note, LONG_LIFE_WARNING),
    _ValueFault(_express_is_divisor_held, build_zero_divisor_note, ZERO_DIVISOR_WARNING),
)


def _drop_unusable(values: pl.DataFrame, recorder: ScopedRecorder) -> pl.DataFrame:
    """Each value that the written model holds a row of, with a report for each other value.

    A Sienna field can state a cost or a bound whose number no datafile holds, and it can state
    a life that the model file divides by. The leg leaves that one value out and keeps every
    other value of the technology.
    """
    kept = values
    for fault in _VALUE_FAULTS:
        held = fault.express_is_held().fill_null(False)  # noqa: FBT003
        _report_fault(kept.filter(~held), fault, recorder)
        kept = kept.filter(held)
    return kept


def _report_fault(faulty: pl.DataFrame, fault: _ValueFault, recorder: ScopedRecorder) -> None:
    """One `NOT_MAPPED` event for each value of one fault, and one warning for the lot."""
    if faulty.height == 0:
        return
    rows = list(faulty.iter_rows(named=True))
    for row in rows:
        note = fault.build_note(row[PARAMETER], row[VALUE_COL])
        recorder.append(build_not_mapped([_build_source(row)], note))
    names = [f"{row[PARAMETER]} {_build_name(row, row[PARAMETER])}" for row in rows]
    log.warning(fault.warning, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _build_stated(values: pl.DataFrame, parameter: str) -> pl.DataFrame:
    """The rows of one parameter whose value the default of that parameter does not already
    state."""
    default = load_canonical_schema().parameters[parameter].default
    stated = values.filter(pl.col(PARAMETER) == parameter)
    if default is None:
        return stated
    return stated.filter(pl.col(VALUE_COL) != default)


def _list_rows(stated: pl.DataFrame, parameter: str, years: Sequence[int]) -> ParameterRows:
    """The key columns that the schema names, over the years that the row holds in."""
    columns = [
        column
        for column in load_canonical_schema().parameters[parameter].column_names
        if column != YEAR
    ]
    return [
        row_of_year
        for row in stated.iter_rows(named=True)
        for row_of_year in build_rows_over_years(
            parameter,
            {column: row[column] for column in columns},
            row[VALUE_COL],
            _list_row_years(row, years),
        )
    ]


def _list_row_years(row: dict[str, Any], years: Sequence[int]) -> Sequence[int]:
    """A value that the record keys by one year holds in that year and in no other."""
    return [row[YEAR]] if row[YEAR] is not None else years


def _record_values(stated: pl.DataFrame, parameter: str, recorder: ScopedRecorder) -> None:
    """One event for each value, and not one for each year that a value holds in."""
    for row in stated.iter_rows(named=True):
        destination = build_osemosys_parameter(
            parameter, _build_name(row, parameter), row[VALUE_COL], row[UNIT]
        )
        recorder.append(build_derived([_build_source(row)], [destination], _DERIVATION))


def _build_source(row: dict[str, Any]) -> SourceField:
    """The Sienna field behind one value of a technology."""
    return build_sienna_source(
        row[SOURCE_COMPONENT],
        row[TECHNOLOGY],
        row[SOURCE_ATTRIBUTE],
        value=row[VALUE_COL],
        unit=row[UNIT],
    )


def _build_name(row: dict[str, Any], parameter: str) -> str:
    """A value is named by its region, its technology and each other key that the schema
    names."""
    columns = load_canonical_schema().parameters[parameter].column_names
    keys = [column for column in columns if column not in (REGION, TECHNOLOGY, YEAR)]
    parts = [row[REGION], row[TECHNOLOGY], *(str(row[column]) for column in keys)]
    return NAME_SEPARATOR.join(parts)
