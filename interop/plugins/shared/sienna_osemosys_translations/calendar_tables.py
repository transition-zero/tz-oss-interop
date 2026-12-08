"""The canonical parameter tables of the calendar.

The leg builds a table only where the calendar gives it rows, so a model whose calendar states
no season holds no `Conversionls` table and declares no `SEASON` set. The sink then writes one
file for each parameter that the run declares, and a parameter with no table writes its column
names alone.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from typing import NamedTuple

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.constants import (
    DAILY_TIME_BRACKET,
    DAY_TYPE,
    SEASON,
    TIMESLICE,
    VALUE_COL,
    YEAR,
)
from interop.plugins.shared.sienna_osemosys_translations.calendar import (
    BracketLength,
    Calendar,
    DayTypeDays,
    Timeslice,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    DAY_TYPE_FIELD,
    DAYS_FIELD,
    HOURS_FIELD,
    MEMBERSHIP_FLAG,
    NAME_SEPARATOR,
    RECORD_KIND,
    SEASON_FIELD,
    WEIGHT_FIELD,
)
from interop.plugins.shared.sienna_osemosys_translations.destination import (
    ParameterRows,
    append_parameter_rows,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_defaulted,
    build_derived,
    build_osemosys_parameter,
    build_sienna_source,
)
from interop.ports.outbound.reporting import DestinationField, TranslationEvent

YEAR_SPLIT = "year_split"
DAY_SPLIT = "day_split"
DAYS_IN_DAY_TYPE = "days_in_day_type"
TIMESLICE_IN_SEASON = "timeslice_in_season"
TIMESLICE_IN_DAY_TYPE = "timeslice_in_day_type"
TIMESLICE_IN_DAILY_TIME_BRACKET = "timeslice_in_daily_time_bracket"

_YEAR_SPLIT_DERIVATION = "the weight of the representative period / the 8760 hours of a year"
_DAY_SPLIT_DERIVATION = (
    "the weight of the representative period / the 8760 hours of a year, because one timeslice "
    "of the day structure that the leg wrote covers one daily time bracket"
)
_INVENTED_YEAR_SPLIT_NOTE = (
    "the sidecar states no representative period, so the share of this timeslice is an equal "
    "share of the year and no Sienna field states it"
)
_DAYS_DERIVATION = "the days_in_day_type of the representative period, as it stands"
_INVENTED_DAYS_NOTE = (
    "no representative period states the day structure of the calendar, so the days of this "
    "day type are the weight of its timeslice over the step that one daily time bracket "
    "covers, and no Sienna field states them"
)


def set_calendar_tables(
    state: State, calendar: Calendar, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    """Write every calendar parameter table that the calendar gives rows for."""
    _set_year_split(state, calendar, years, recorder)
    _set_day_split(state, calendar, years, recorder)
    _set_days_in_day_type(state, calendar, years, recorder)
    _set_memberships(state, calendar, recorder)


def _set_year_split(
    state: State, calendar: Calendar, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    rows = [
        {TIMESLICE: timeslice.name, YEAR: year, VALUE_COL: timeslice.year_split}
        for timeslice in calendar.timeslices
        for year in years
    ]
    append_parameter_rows(state, YEAR_SPLIT, rows)
    for timeslice in calendar.timeslices:
        recorder.append(_build_year_split_event(timeslice))


def _build_year_split_event(timeslice: Timeslice) -> TranslationEvent:
    """The event names the record that states the weight, and an invented share states none."""
    destination = build_osemosys_parameter(YEAR_SPLIT, timeslice.name, timeslice.year_split)
    if timeslice.record is None:
        return build_defaulted([destination], _INVENTED_YEAR_SPLIT_NOTE)
    source = build_sienna_source(RECORD_KIND, timeslice.record, WEIGHT_FIELD, timeslice.weight)
    return build_derived([source], [destination], _YEAR_SPLIT_DERIVATION)


def _set_day_split(
    state: State, calendar: Calendar, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    brackets = _list_brackets(calendar)
    share = calendar.bracket.share
    append_parameter_rows(state, DAY_SPLIT, _list_day_split_rows(brackets, years, share))
    for bracket in brackets:
        destination = build_osemosys_parameter(DAY_SPLIT, bracket, share)
        recorder.append(_build_day_split_event(calendar.bracket, destination))


def _build_day_split_event(
    bracket: BracketLength, destination: DestinationField
) -> TranslationEvent:
    """The event names the record that states the weight behind the length of the bracket."""
    if bracket.record is None or bracket.weight is None:
        return build_defaulted([destination], bracket.note)
    source = build_sienna_source(RECORD_KIND, bracket.record, WEIGHT_FIELD, bracket.weight)
    return build_derived([source], [destination], _DAY_SPLIT_DERIVATION)


def _list_day_split_rows(
    brackets: Sequence[str], years: Sequence[int], share: float
) -> list[dict[str, object]]:
    """One row for each daily time bracket of each year, all of the same share."""
    return [
        {DAILY_TIME_BRACKET: bracket, YEAR: year, VALUE_COL: share}
        for bracket in brackets
        for year in years
    ]


def _list_brackets(calendar: Calendar) -> list[str]:
    found = {
        timeslice.bracket for timeslice in calendar.timeslices if timeslice.bracket is not None
    }
    return sorted(found, key=int)


def _set_days_in_day_type(
    state: State, calendar: Calendar, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    rows = [
        {SEASON: days.season, DAY_TYPE: days.day_type, YEAR: year, VALUE_COL: days.days}
        for days in calendar.day_type_days
        for year in years
    ]
    append_parameter_rows(state, DAYS_IN_DAY_TYPE, rows)
    for days in calendar.day_type_days:
        recorder.append(_build_days_event(days))


def _build_days_event(days: DayTypeDays) -> TranslationEvent:
    """The event names the record that states the count, and an invented day type states none."""
    name = f"{days.season}{NAME_SEPARATOR}{days.day_type}"
    destination = build_osemosys_parameter(DAYS_IN_DAY_TYPE, name, days.days)
    if days.record is None:
        return build_defaulted([destination], _INVENTED_DAYS_NOTE)
    source = build_sienna_source(RECORD_KIND, days.record, DAYS_FIELD, days.days)
    return build_derived([source], [destination], _DAYS_DERIVATION)


def _set_memberships(state: State, calendar: Calendar, recorder: ScopedRecorder) -> None:
    """Each flag that puts one timeslice in a season, a day type or a daily time bracket."""
    for membership in _MEMBERSHIPS:
        append_parameter_rows(
            state, membership.parameter, _list_membership_rows(calendar, membership)
        )
        for member, origin in _build_member_origins(calendar, membership).items():
            recorder.append(_build_membership_event(calendar, membership, member, origin))


class _MemberOrigin(NamedTuple):
    """The record that states one member, and the hours of the calendar that the record holds."""

    record: str | None
    hours: int


class _Membership(NamedTuple):
    """One parameter that puts a timeslice in a member of one set, and where the member comes
    from."""

    parameter: str
    column: str
    read_member: Callable[[Timeslice], str | None]
    field: str
    derivation: str
    build_source_value: Callable[[str, _MemberOrigin], object]


def _build_member_value(member: str, origin: _MemberOrigin) -> object:
    """A season and a day type are the member that the record states."""
    return member


def _build_hours_value(member: str, origin: _MemberOrigin) -> object:
    """A daily time bracket is one hour of the span that the `hours` of the record states."""
    return origin.hours


_MEMBERSHIPS = (
    _Membership(
        TIMESLICE_IN_SEASON,
        SEASON,
        lambda timeslice: timeslice.season,
        SEASON_FIELD,
        "the season of the representative period that holds the hour",
        _build_member_value,
    ),
    _Membership(
        TIMESLICE_IN_DAY_TYPE,
        DAY_TYPE,
        lambda timeslice: timeslice.day_type,
        DAY_TYPE_FIELD,
        "the day type of the representative period that holds the hour",
        _build_member_value,
    ),
    _Membership(
        TIMESLICE_IN_DAILY_TIME_BRACKET,
        DAILY_TIME_BRACKET,
        lambda timeslice: timeslice.bracket,
        HOURS_FIELD,
        "the hour of the representative period, as one timeslice covers one hour",
        _build_hours_value,
    ),
)


def _list_membership_rows(calendar: Calendar, membership: _Membership) -> ParameterRows:
    return [
        {
            TIMESLICE: timeslice.name,
            membership.column: membership.read_member(timeslice),
            VALUE_COL: MEMBERSHIP_FLAG,
        }
        for timeslice in calendar.timeslices
        if membership.read_member(timeslice) is not None
    ]


def _build_member_origins(calendar: Calendar, membership: _Membership) -> dict[str, _MemberOrigin]:
    """The first record that states each member of one set, in the order of the members."""
    hours = Counter(timeslice.record for timeslice in calendar.timeslices)
    found: dict[str, _MemberOrigin] = {}
    for timeslice in calendar.timeslices:
        member = membership.read_member(timeslice)
        if member is not None:
            found.setdefault(member, _MemberOrigin(timeslice.record, hours[timeslice.record]))
    return dict(sorted(found.items()))


def _build_membership_event(
    calendar: Calendar, membership: _Membership, member: str, origin: _MemberOrigin
) -> TranslationEvent:
    """One event for each member, because a model of 8760 hours holds few members and many
    rows."""
    destination = build_osemosys_parameter(membership.parameter, member, MEMBERSHIP_FLAG)
    note = calendar.day_structure_note
    if note is not None:
        return build_defaulted([destination], note)
    record = _require_record(origin)
    value = membership.build_source_value(member, origin)
    source = build_sienna_source(RECORD_KIND, record, membership.field, value)
    return build_derived([source], [destination], membership.derivation)


def _require_record(origin: _MemberOrigin) -> str:
    """The record behind one member of a calendar that the records give.

    Every timeslice of such a calendar comes from a record, and a calendar that the leg gives a
    day structure states a note, so a member with no record behind it is a fault of this code.
    """
    if origin.record is None:
        raise ValueError("a calendar that states no day structure note states a record")
    return origin.record
