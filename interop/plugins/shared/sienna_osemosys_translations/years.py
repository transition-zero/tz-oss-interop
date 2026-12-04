"""Every year that a field of the sidecar names.

A Sienna system states no year. The sidecar keys a yearly value by its year, so the years of
those keys are the years of the model. A record that holds a list of further records, such as
the operating modes of a technology, keys yearly values too, so the walk goes into it.

A nested record can also name one year as a field of its own: the limit of a constraint record
states the year that it holds in, so that year is a year of the model too.

A canonical table holds its years in an `Int64` column, and GNU MathProg reads the name of a
year as a double, so a year that no double states exactly takes the name of its neighbour. The
reader therefore gives a year outside the exact range back on its own, and the caller reports it.
"""

from __future__ import annotations

import functools
from typing import NamedTuple, get_args, get_origin

from pydantic import BaseModel

from interop.core.extension_records import ByYear, ExtensionRecord, FlagByYear
from interop.core.extensions import ExtensionReader, Extensions

_YEAR_KEYED = (ByYear, FlagByYear)
# The field that a nested record names one year of its own under.
_STATED_YEAR_FIELD = "investment_period"
# The widest year that the written model holds. GNU MathProg reads the name of a year as a
# double, and two years above this one take one name, which the rename pass cannot settle.
LARGEST_YEAR = 2**53
SMALLEST_YEAR = -(2**53)


class UnheldYear(NamedTuple):
    """One year that the written model holds no row of, and the record that states it."""

    kind: str
    name: str
    year: int


class SidecarYears(NamedTuple):
    """The years that the sidecar names: the ones the written model holds, and the rest."""

    held: list[int]
    unheld: list[UnheldYear]


def list_sidecar_years(reader: ExtensionReader) -> SidecarYears:
    """The years of the whole sidecar, in order. Reading them marks no record as read."""
    held: set[int] = set()
    unheld: list[UnheldYear] = []
    for kind, model in _build_models_by_kind().items():
        for record in reader.read(model).list_records():
            for year in sorted(_list_record_years(record)):
                _add_year(year, UnheldYear(kind, record.name, year), held, unheld)
    return SidecarYears(sorted(held), unheld)


def _add_year(year: int, unheld_year: UnheldYear, held: set[int], unheld: list[UnheldYear]) -> None:
    """Put the year with the ones the written model holds, or with the ones it does not."""
    if is_year_held(year):
        held.add(year)
    else:
        unheld.append(unheld_year)


def is_year_held(year: int | None) -> bool:
    """Whether the written model holds this year under a name of its own.

    A value with no year of its own holds in every year of the model, so every table keys it.
    """
    return year is None or SMALLEST_YEAR <= year <= LARGEST_YEAR


def _build_models_by_kind() -> dict[str, type[ExtensionRecord]]:
    """The record model of each kind of the sidecar, by the name of that kind."""
    return {
        kind: _get_item_model(field.annotation) for kind, field in Extensions.model_fields.items()
    }


def _get_item_model(annotation: object) -> type[ExtensionRecord]:
    model = get_args(annotation)[0]
    if not (isinstance(model, type) and issubclass(model, ExtensionRecord)):
        raise TypeError(f"the sidecar field {annotation} does not hold extension records")
    return model


def _list_record_years(record: BaseModel) -> set[int]:
    model = type(record)
    years = {year for name in _list_year_fields(model) for year in (getattr(record, name) or {})}
    years |= _list_stated_years(record)
    held = (value for name in _list_nested_fields(model) for value in (getattr(record, name) or ()))
    return years.union(*(_list_record_years(value) for value in held))


def _list_stated_years(record: BaseModel) -> set[int]:
    """The one year that a record names as a field of its own, where it names one."""
    year = getattr(record, _STATED_YEAR_FIELD, None)
    return {year} if isinstance(year, int) else set()


@functools.cache
def _list_year_fields(model: type[BaseModel]) -> tuple[str, ...]:
    return tuple(
        name for name, field in model.model_fields.items() if _is_year_keyed(field.annotation)
    )


@functools.cache
def _list_nested_fields(model: type[BaseModel]) -> tuple[str, ...]:
    """The name of each field that holds a list of further records, which keys years of its own."""
    return tuple(
        name
        for name, field in model.model_fields.items()
        if _find_nested_model(field.annotation) is not None
    )


def _is_year_keyed(annotation: object) -> bool:
    return annotation in _YEAR_KEYED or any(arg in _YEAR_KEYED for arg in get_args(annotation))


def _find_nested_model(annotation: object) -> type[BaseModel] | None:
    """The record model of a field that holds a list of further records; None for any other."""
    for candidate in (annotation, *get_args(annotation)):
        if get_origin(candidate) is list:
            held = get_args(candidate)[0]
            return held if isinstance(held, type) and issubclass(held, BaseModel) else None
    return None
