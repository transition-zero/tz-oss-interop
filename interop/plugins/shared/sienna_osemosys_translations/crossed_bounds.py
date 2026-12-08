"""Keep the floors of the written model under its ceilings, which the model file demands.

The model file states eight `check` statements over the data of a model. GNU MathProg stops
before it generates the model where one of them fails. Two of the eight read a pair of bounds
that this leg writes:

- the annual activity check, which refuses a floor of one year above the ceiling of that year;
- the model period activity check, which refuses a floor of the whole horizon below the sum of
  the floors of the years.

Each component group writes its own rows, so no group sees the bound that another group wrote.
A sidecar can state a floor above a ceiling of one technology. Two components can also reach
one key, and `drop_repeated_keys` runs after this pass and keeps the first row of each key, so
the pass reads the first row of each key and not every row of it. Four of the other six checks
read `TotalAnnualMinCapacityInvestment` and `TotalAnnualMaxCapacity`, which no step of this leg
writes. The last two check the sum of `YearSplit`. `part_year.py` reports a year that fails
one of those two, and it changes no share, so such a model still reaches the user.

This pass runs over the finished tables and drops the floor of each pair that crosses. The
ceiling stays, because a ceiling bounds the model where a floor forces it. The default of a
floor is 0, which every check holds. A finished table holds no Sienna component, so a report
names the key of the row and not the component that wrote it.

The pass writes each bound that it compares as GNU MathProg reads it before it reads the pair,
and it reports each value that it changes. Two steps move such a value. otoole writes a CSV
file at the full precision of a double and reads it back with pandas, which parses a long
decimal to a near double, so a value a few bits from a six digit boundary can reach GNU
MathProg one step of its sixth digit from the number that this pass read. The reader of GNU
MathProg then reads a magnitude below the smallest double other than a subnormal one as 0. A
value that holds six digits and that magnitude travels through both steps unchanged, so the
pass compares the numbers that the model file compares and the written model states them.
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
from interop.plugins.shared.osemosys_canonical.constants import VALUE_COL, YEAR, TableKind
from interop.plugins.shared.osemosys_sienna_constants import ActivityParameter, SupplyParameter
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    NAME_SEPARATOR,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.destination import (
    list_destination_parameter_tables,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_derived,
    build_not_mapped,
    build_osemosys_parameter,
)
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    SMALLEST_READ_NUMBER,
    build_read_number,
    build_read_table,
    build_stated_text,
    is_read_as_zero,
)
from interop.plugins.shared.warning_text import name_a_few
from interop.ports.outbound.reporting import DestinationField

log = logging.getLogger(__name__)

_FLOOR = SupplyParameter.ACTIVITY_LOWER_LIMIT.value
_CEILING = SupplyParameter.ACTIVITY_UPPER_LIMIT.value
_HORIZON_FLOOR = ActivityParameter.MODEL_PERIOD_LOWER_LIMIT.value

# The ceiling that states that a technology holds no ceiling of its own.
_NO_CEILING = -1.0
# The value of a bound that every check of the model file holds, whatever the other bound.
_NO_BOUND = 0.0

# The bounds that a check of the model file compares, which the pass states as it reads them.
_COMPARED_BOUNDS = (_FLOOR, _CEILING, _HORIZON_FLOOR)

# The columns that mark one row while the pass reads it, which no canonical table holds.
_OTHER_VALUE = "other_value"
_PARAMETER = "parameter"
_NOTE = "note"
_PLACE = "place"
_MARK_COLUMNS = (VALUE_COL, _OTHER_VALUE, _PARAMETER, _NOTE, _PLACE)

# The place of the row of a key that the written model holds, which is the first row of it.
_FIRST_PLACE = 0

_STATED_NOTE = (
    "the source states {value} and GNU MathProg reads six significant digits of a bound that "
    "the annual activity check or the model period activity check compares, so the written "
    "model states this value in those six digits"
)
_UNDERFLOW_NOTE = (
    "the source states {value!r} and a data file states six digits of it, which is {stated}. "
    "GNU MathProg reads a magnitude below {smallest!r} as 0, so the written model states this "
    "bound as 0"
)
_REPEATED_NOTE = (
    "an earlier row of this table states this key, and the written model holds no row of that "
    "key, because a check of the model file refuses the bound of that row. So this value is "
    "left out"
)
_REPEATED_WARNING = (
    "%s: %d row(s) repeat the key of a bound that this pass drops, so the written model holds "
    "no row for each: %s"
)
_RESTATED_WARNING = (
    "%s: GNU MathProg reads %d bound(s) as a number other than the source states, so the "
    "written model states each as GNU MathProg reads it: %s"
)
_CROSSED_NOTE = (
    f"{_CEILING} at this key states {{other}}, and the model file refuses a floor of one year "
    "above the ceiling of that year, so this value is left out"
)
_CROSSED_WARNING = (
    "%s: %d floor(s) of one year sit above the ceiling of that year, which the model file "
    "refuses, so the written model holds no row for each: %s"
)
_LOW_HORIZON_NOTE = (
    "the floors of the years of this technology sum to {other}, and the model file refuses a "
    "floor of the whole horizon below that sum, so this value is left out"
)
_LOW_HORIZON_WARNING = (
    "%s: %d floor(s) of the whole horizon sit below the sum of the floors of the years, which "
    "the model file refuses, so the written model holds no row for each: %s"
)


def drop_crossed_bounds(state: State, recorder: ScopedRecorder) -> None:
    """Drop each floor that the written model cannot hold beside its own ceiling."""
    restated = _set_read_bounds(state)
    dropped = [*_drop_crossed_floors(state), *_drop_low_horizon_floors(state)]
    _report_dropped(dropped, recorder)
    _report_read_bounds(_list_kept(restated, dropped), recorder)


def _drop_crossed_floors(state: State) -> list[dict[str, Any]]:
    """Drop each floor of one year that sits above the ceiling of that year."""
    tables = list_destination_parameter_tables(state)
    floors = _find_table(tables, _FLOOR)
    ceilings = _find_table(tables, _CEILING)
    if floors is None or ceilings is None:
        return []
    keys = _list_keys(floors)
    read = _build_read_rows(floors)
    crossed = _build_filled(_build_beside(read, _build_read_rows(ceilings), keys)).filter(
        _express_is_crossed()
    )
    _set_table(state, _FLOOR, _build_without_keys(floors, crossed, keys), floors.columns)
    return _list_dropped(_build_removed(floors, crossed, keys), _FLOOR, _CROSSED_NOTE)


def _express_is_crossed() -> pl.Expr:
    """Whether the floor of the row sits above a ceiling that the model file reads.

    Both bounds hold the number that GNU MathProg reads, so a floor that rounds onto its own
    ceiling stays in the written model and reaches GNU MathProg as that ceiling.
    """
    read = (pl.col(_OTHER_VALUE) != _NO_CEILING) & (pl.col(_OTHER_VALUE) != _NO_BOUND)
    return read & (pl.col(VALUE_COL) != _NO_BOUND) & (pl.col(VALUE_COL) > pl.col(_OTHER_VALUE))


def _drop_low_horizon_floors(state: State) -> list[dict[str, Any]]:
    """Drop each floor of the whole horizon that sits below the sum of the floors of the years."""
    tables = list_destination_parameter_tables(state)
    horizons = _find_table(tables, _HORIZON_FLOOR)
    if horizons is None:
        return []
    keys = _list_keys(horizons)
    sums = _build_year_sums(_find_table(tables, _FLOOR), horizons)
    read = _build_read_rows(horizons)
    low = _build_filled(_build_beside(read, sums, keys)).filter(_express_is_low())
    _set_table(state, _HORIZON_FLOOR, _build_without_keys(horizons, low, keys), horizons.columns)
    return _list_dropped(_build_removed(horizons, low, keys), _HORIZON_FLOOR, _LOW_HORIZON_NOTE)


def _set_read_bounds(state: State) -> list[dict[str, Any]]:
    """Write each bound that a check compares as GNU MathProg reads it, and say which changed.

    GNU MathProg reads a bound that way whatever the CSV file holds, so the written model gives
    up no bound here, and the pass then compares the numbers that the check compares.
    """
    tables = list_destination_parameter_tables(state)
    restated: list[dict[str, Any]] = []
    for parameter in _COMPARED_BOUNDS:
        table = _find_table(tables, parameter)
        if table is not None:
            _set_table(state, parameter, build_read_table(table), table.columns)
            restated.extend(_list_restated(_build_read_rows(table), parameter))
    return restated


def _list_restated(table: pl.DataFrame, parameter: str) -> list[dict[str, Any]]:
    """One entry for each row whose value GNU MathProg reads as another number."""
    return [
        {**row, _PARAMETER: parameter, _NOTE: _build_restated_note(row[VALUE_COL])}
        for row in table.iter_rows(named=True)
        if row[VALUE_COL] is not None and build_read_number(row[VALUE_COL]) != row[VALUE_COL]
    ]


def _build_restated_note(value: float) -> str:
    """What `decisions.md` carries against one bound that GNU MathProg reads another way."""
    if is_read_as_zero(value):
        stated = build_stated_text(value)
        return _UNDERFLOW_NOTE.format(value=value, stated=stated, smallest=SMALLEST_READ_NUMBER)
    return _STATED_NOTE.format(value=value)


def _list_kept(
    restated: list[dict[str, Any]], dropped: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Each restated bound that the written model still holds a row for.

    A bound that the pass drops reaches no file, so a report of its own value would name a row
    that no reader of the written model finds.
    """
    gone = {(row[_PARAMETER], _build_key(row)) for row in dropped}
    return [row for row in restated if (row[_PARAMETER], _build_key(row)) not in gone]


def _report_read_bounds(restated: list[dict[str, Any]], recorder: ScopedRecorder) -> None:
    """One event for each bound that the pass restated, and one warning for the lot."""
    for row in restated:
        recorder.append(build_derived([], [_build_read_field(row)], str(row[_NOTE])))
    names = [f"{row[_PARAMETER]} {_build_name(row)}" for row in restated]
    if names:
        log.warning(_RESTATED_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _build_read_field(row: dict[str, Any]) -> DestinationField:
    """The field of the written model that a report of one restated bound names."""
    read = build_read_number(float(row[VALUE_COL]))
    return build_osemosys_parameter(str(row[_PARAMETER]), _build_name(row), read)


def _build_read_rows(table: pl.DataFrame) -> pl.DataFrame:
    """One row for each key of a table, which is the row that the written model holds.

    `drop_repeated_keys` keeps the first row of each key, and it runs after this pass, so a
    read of every row would read a value that no file of the written model states.
    """
    return table.unique(subset=_list_keys(table), keep="first", maintain_order=True)


def _build_filled(beside: pl.DataFrame) -> pl.DataFrame:
    """Each row, with an absent other value read as 0.

    The model file sums over the years that state a floor, and a sum of no year is 0, so a
    technology with no annual floor still fails the check where its horizon floor is below 0.
    """
    return beside.with_columns(pl.col(_OTHER_VALUE).fill_null(_NO_BOUND))


def _express_is_low() -> pl.Expr:
    """Whether the floor of the horizon sits below the sum that the model file reads."""
    return (pl.col(VALUE_COL) != _NO_BOUND) & (pl.col(VALUE_COL) < pl.col(_OTHER_VALUE))


def _build_year_sums(floors: pl.DataFrame | None, horizons: pl.DataFrame) -> pl.DataFrame:
    """The sum of the floors of the years of each key, as the model file sums them.

    GNU MathProg adds the floors one year at a time, over the years in order, and it adds the
    value that the data file states. A compensated sum gives another number for the same rows.
    """
    keys = _list_keys(horizons)
    empty = horizons.select(keys).clear().with_columns(pl.lit(_NO_BOUND).alias(VALUE_COL))
    sums = _list_year_sums(floors, keys)
    rows = [{**dict(zip(keys, key, strict=True)), VALUE_COL: total} for key, total in sums.items()]
    return pl.DataFrame(rows, schema=empty.schema) if rows else empty


def _list_year_sums(floors: pl.DataFrame | None, keys: list[str]) -> dict[tuple[Any, ...], float]:
    """One running sum for each key, over the floors that the check of the model file reads.

    The leg writes no table of annual floors where no technology states one, and the sum of no
    year is 0, so every key of the horizon table then reads a sum of 0. Each floor already
    holds the number that GNU MathProg reads, so the sum holds the rounding and the underflow
    that GNU MathProg reaches.
    """
    sums: dict[tuple[Any, ...], float] = {}
    for row in _build_sorted_floors(floors).iter_rows(named=True):
        floor = row[VALUE_COL]
        if floor == _NO_BOUND:
            continue
        key = tuple(row[column] for column in keys)
        sums[key] = sums.get(key, _NO_BOUND) + floor
    return sums


def _build_sorted_floors(floors: pl.DataFrame | None) -> pl.DataFrame:
    """The annual floors in the order that the check of the model file sums them.

    The check sums the floors of the years in order, so the sum that the leg compares holds
    the same rounding that GNU MathProg reaches. It sums one floor of each key, because the
    written model holds one row of each key.
    """
    if floors is None:
        return pl.DataFrame({VALUE_COL: []}, schema={VALUE_COL: pl.Float64})
    read = _build_read_rows(floors)
    return read.sort(YEAR) if YEAR in read.columns else read


def _find_table(tables: dict[str, pl.LazyFrame], parameter: str) -> pl.DataFrame | None:
    """One finished parameter table, or `None` where the leg wrote no row of it."""
    table = tables.get(parameter)
    if table is None:
        return None
    whole = table.collect()
    return whole if whole.height > 0 else None


def _build_beside(table: pl.DataFrame, other: pl.DataFrame, keys: list[str]) -> pl.DataFrame:
    """Each row of one table, beside the value that the other table holds at the same key."""
    named = other.select(*keys, pl.col(VALUE_COL).alias(_OTHER_VALUE))
    return table.join(named, on=keys, how="left", nulls_equal=True, maintain_order="left")


def _build_without_keys(table: pl.DataFrame, gone: pl.DataFrame, keys: list[str]) -> pl.DataFrame:
    """Each row of a table whose key no row of the other table states.

    Two components can write one key, so a key that a rule drops takes every row of that key
    with it. One row of the pair would otherwise reach the file in place of the dropped row.
    """
    return table.join(
        gone.select(keys), on=keys, how="anti", nulls_equal=True, maintain_order="left"
    )


def _list_keys(table: pl.DataFrame) -> list[str]:
    """The columns that key one row of a parameter table."""
    return [column for column in table.columns if column != VALUE_COL]


def _set_table(state: State, parameter: str, kept: pl.DataFrame, columns: list[str]) -> None:
    """Write back one table of the written model, in the columns that it holds."""
    set_destination_canonical_table(
        state, CanonicalTable(TableKind.PARAMETER, parameter, kept.select(columns).lazy())
    )


def _build_removed(table: pl.DataFrame, gone: pl.DataFrame, keys: list[str]) -> pl.DataFrame:
    """Each row that a rule takes out, with the value that it read and the place of the row.

    The rule reads the first row of each key, so a later row of a dropped key states a value
    that no check of the model file read, and a report of it names the first row instead.
    """
    named = gone.select([*keys, _OTHER_VALUE])
    beside = table.join(named, on=keys, how="inner", nulls_equal=True, maintain_order="left")
    return beside.with_columns(pl.int_range(pl.len()).over(keys).alias(_PLACE))


def _list_dropped(removed: pl.DataFrame, parameter: str, note: str) -> list[dict[str, Any]]:
    """One entry for each row that the pass drops, with the note that a report states."""
    return [
        {**row, _PARAMETER: parameter, _NOTE: _build_dropped_note(row, note)}
        for row in removed.iter_rows(named=True)
    ]


def _build_dropped_note(row: dict[str, Any], note: str) -> str:
    """What `decisions.md` carries against one row that the pass drops."""
    if row[_PLACE] != _FIRST_PLACE:
        return _REPEATED_NOTE
    return note.format(other=row[_OTHER_VALUE])


def _report_dropped(dropped: list[dict[str, Any]], recorder: ScopedRecorder) -> None:
    """One `NOT_MAPPED` event for each dropped row, and one warning for each of three rules."""
    for row in dropped:
        parameter = str(row[_PARAMETER])
        destination = build_osemosys_parameter(parameter, _build_name(row), row[VALUE_COL])
        recorder.append(build_not_mapped([], str(row[_NOTE]), destinations=[destination]))
    read = [row for row in dropped if row[_PLACE] == _FIRST_PLACE]
    _warn_dropped(read, _FLOOR, _CROSSED_WARNING)
    _warn_dropped(read, _HORIZON_FLOOR, _LOW_HORIZON_WARNING)
    _warn_repeated([row for row in dropped if row[_PLACE] != _FIRST_PLACE])


def _warn_dropped(dropped: list[dict[str, Any]], parameter: str, warning: str) -> None:
    """One warning that names a few of the rows that one rule dropped."""
    names = [_build_name(row) for row in dropped if row[_PARAMETER] == parameter]
    if names:
        log.warning(warning, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _warn_repeated(repeated: list[dict[str, Any]]) -> None:
    """One warning for the rows that left the written model with the key of an earlier row."""
    names = [f"{row[_PARAMETER]} {_build_name(row)}" for row in repeated]
    if names:
        log.warning(_REPEATED_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _build_key(row: dict[str, Any]) -> tuple[tuple[str, Any], ...]:
    """The key of one row, as a value that tells one key of a parameter from another.

    The name below joins the key columns, and two keys can join to one name, so a name states
    the key to a reader and no caller of this module matches one key against another by it.
    """
    return tuple(item for item in row.items() if item[0] not in _MARK_COLUMNS)


def _build_name(row: dict[str, Any]) -> str:
    """The key of one row, as the name that a reader of the written model reads it under."""
    return NAME_SEPARATOR.join(str(value) for _, value in _build_key(row))
