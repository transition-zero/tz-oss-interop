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
from collections.abc import Sequence
from typing import NamedTuple, get_args, get_origin

from pydantic import BaseModel

from interop.core.extension_records import ByYear, ExtensionRecord, FlagByYear
from interop.core.extensions import ExtensionReader, Extensions
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    build_largest_exponent,
)

_YEAR_KEYED = (ByYear, FlagByYear)
# The field that a nested record names one year of its own under.
_STATED_YEAR_FIELD = "investment_period"
# The widest year that the written model holds. GNU MathProg reads the name of a year as a
# double, and two years above this one take one name, which the rename pass cannot settle.
LARGEST_YEAR = 2**53
SMALLEST_YEAR = -(2**53)


class RecordYear(NamedTuple):
    """One year that one record of the sidecar states, and the record that states it."""

    kind: str
    name: str
    year: int


class SidecarYears(NamedTuple):
    """The years that the sidecar names: the ones the written model holds, and the rest.

    `unheld` holds each year that no canonical table keys. `wide` holds each year that sits so
    far from the first year of the model that GNU MathProg cannot raise the discount rate to
    the span between them.
    """

    held: list[int]
    unheld: list[RecordYear]
    wide: list[RecordYear]


def list_sidecar_years(reader: ExtensionReader) -> SidecarYears:
    """The years of the whole sidecar, in order. Reading them marks no record as read."""
    stated = _list_stated_years_of_sidecar(reader)
    unheld = [record for record in stated if not is_year_held(record.year)]
    inside = [record for record in stated if is_year_held(record.year)]
    first = min((record.year for record in inside), default=None)
    wide = [record for record in inside if not _is_span_held(first, record.year)]
    held = {record.year for record in inside} - {record.year for record in wide}
    return SidecarYears(sorted(held), unheld, wide)


def _list_stated_years_of_sidecar(reader: ExtensionReader) -> list[RecordYear]:
    """One entry for each year that each record of the sidecar states."""
    return [
        RecordYear(kind, record.name, year)
        for kind, model in _build_models_by_kind().items()
        for record in reader.read(model).list_records()
        for year in sorted(_list_record_years(record))
    ]


def is_year_held(year: int | None) -> bool:
    """Whether a canonical table keys this year under a name of its own.

    A value with no year of its own holds in every year of the model, so every table keys it.
    """
    return year is None or SMALLEST_YEAR <= year <= LARGEST_YEAR


def is_year_written(year: int | None, years: Sequence[int]) -> bool:
    """Whether the written model holds a row of this year.

    A value with no year of its own holds in every year of the model, so every table keys it.
    """
    return year is None or year in years


def _is_span_held(first: int | None, year: int) -> bool:
    """Whether GNU MathProg can raise the discount rate to the span from the first year."""
    return first is None or year - first <= build_largest_span()


def build_largest_span() -> int:
    """The widest span of years that GNU MathProg holds, at the rate the written model states.

    `SV4_SalvageValueDiscountedToStartYear` and `SI9_SalvageValueStorageDiscountedToStartYear`
    raise 1 plus the discount rate to the power of 1 more than that span.
    """
    return build_largest_exponent() - 1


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
