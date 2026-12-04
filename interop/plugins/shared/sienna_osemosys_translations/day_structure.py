"""The season, the day type and the daily time bracket of a calendar that no record states.

OSeMOSYS indexes the level of a storage by all three, so a calendar that states none of them
gives no level equation at all and lets a storage discharge energy that nothing charged. Each
timeslice states the hour that it covers, and that hour states all three: the season is the
date of the hour, the day type is the one kind of day that a calendar holds, and the daily
time bracket is the step of that date. A representative period states the hour of each of its
timeslices, and an invented timeslice takes the hour of the snapshot that sits at its own
place in the series.

This is the one reading of a calendar that keeps the order of the hours, because OSeMOSYS
carries the level of a storage from one season to the next and from one bracket of a day to
the next.

A calendar that the leg cannot date every timeslice of takes one season of one day whose
brackets are its timeslices. The level equations then balance the storage over the whole year,
which is the one span that such a calendar holds. A system that states no series reaches that
reading, because it holds one timeslice and no hour.

`DaySplit` states what one occurrence of a daily time bracket covers, and `S4_NetChargeWithinDay`
reads it as the length of one step of the day. So a dated calendar writes the real step of the
series, which is one hour for an hourly series, and the days of the day type carry the weight of
the timeslice. An undated calendar gives one bracket to a whole timeslice, so its bracket covers
the `YearSplit` of that timeslice and its day type holds one day. Either way the product of the
two is the `YearSplit` of the timeslice, which `S3_NetChargeWithinYear` reads.

`_is_structure_wanted` states every calendar that comes back unchanged.
`report_calendar_faults` names each hour that such a calendar leaves outside the storage
equations.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import NamedTuple

from interop.plugins.shared.constants import HOURS_PER_YEAR, SECONDS_PER_HOUR
from interop.plugins.shared.sienna_osemosys_translations.calendar import (
    BracketLength,
    Calendar,
    DayTypeDays,
    Timeslice,
)

# A series states one kind of day and no other, so every date of it is the same day type.
_ONE_DAY_TYPE = "1"
# A calendar that no snapshot dates holds one season, because a storage needs a season.
_ONE_SEASON = "1"
# A calendar that states one hour of each date covers one hour, so one step of it is that hour.
_ONE_SNAPSHOT_HOURS = 1.0
_DATED_STRUCTURE_NOTE = (
    "no representative period states the day structure of the calendar, so the leg wrote the "
    "season, the day type and the daily time bracket of each timeslice from the hour that the "
    "timeslice covers. A representative period states that hour, and an invented timeslice "
    "takes the hour of the snapshot that sits at its own place in the series. The season is "
    "the date of the hour, the day type is 1 and the bracket is the step of that date"
)
_UNDATED_STRUCTURE_NOTE = (
    "no representative period states the day structure of the calendar, and the leg cannot "
    "date every timeslice of it, so the leg wrote one season of one day whose daily time "
    "brackets are the timeslices themselves"
)
_DATED_BRACKET_NOTE = (
    "one daily time bracket covers one step of the series, so it covers that many of the 8760 "
    "hours of a year and the days of its day type carry the weight of the timeslice. No Sienna "
    "field states the length of the bracket"
)
_UNDATED_BRACKET_NOTE = (
    "one timeslice covers one step of the calendar, so a daily time bracket covers the share "
    "of the year that its timeslice covers and no Sienna field states its length"
)


class _DayMember(NamedTuple):
    """The season and the daily time bracket that one hour of the calendar belongs to."""

    season: str
    bracket: str


class _DayStructure(NamedTuple):
    """The season and the bracket of each timeslice, and why the leg wrote them.

    `step_hours` is the hours that one occurrence of a daily time bracket covers: one step of
    the series for a dated calendar, and a whole timeslice for an undated one.
    """

    members: list[_DayMember]
    step_hours: float
    note: str
    bracket: BracketLength


def build_day_calendar(calendar: Calendar, snapshots: Sequence[datetime]) -> Calendar:
    """The calendar again, with the day structure that the hours of its timeslices state.

    A calendar that the leg cannot date takes one season of one day, because a storage needs a
    season either way.
    """
    if not _is_structure_wanted(calendar):
        return calendar
    structure = _build_day_structure(calendar.timeslices, snapshots)
    timeslices = _build_dated_timeslices(calendar, structure.members)
    return Calendar(
        timeslices,
        _build_day_type_days(timeslices, structure.step_hours),
        structure.bracket,
        day_structure_note=structure.note,
    )


def _build_dated_timeslices(
    calendar: Calendar, members: Sequence[_DayMember]
) -> tuple[Timeslice, ...]:
    """Each timeslice of the calendar, under the day structure of its own hour."""
    return tuple(
        _build_dated_timeslice(timeslice, member)
        for timeslice, member in zip(calendar.timeslices, members, strict=True)
    )


def _is_structure_wanted(calendar: Calendar) -> bool:
    """Whether the leg writes a day structure over the calendar that it holds.

    It does so for a calendar that holds a timeslice, where no record states a season or a day
    type, where every timeslice covers the same share of the year, and where no two timeslices
    cover one hour. Every other calendar keeps what it states.
    """
    return (
        bool(calendar.timeslices)
        and _is_day_structure_absent(calendar)
        and _is_share_shared(calendar.timeslices)
        and not _is_hour_shared(calendar.timeslices)
    )


def _is_hour_shared(timeslices: Sequence[Timeslice]) -> bool:
    """Whether two timeslices of the calendar cover one hour.

    This structure gives one daily time bracket to each hour of a date, so two timeslices of
    one hour would take one bracket and share one storage rate between them.
    """
    hours = [timeslice.timestamp for timeslice in timeslices if timeslice.timestamp is not None]
    return len(set(hours)) != len(hours)


def _is_day_structure_absent(calendar: Calendar) -> bool:
    """Whether no timeslice of the calendar states a season and none states a day type.

    Every record gives its timeslices a daily time bracket, which is the hour of the record,
    so the bracket says nothing about what a record states.
    """
    return all(
        timeslice.season is None and timeslice.day_type is None for timeslice in calendar.timeslices
    )


def _is_share_shared(timeslices: Sequence[Timeslice]) -> bool:
    """Whether every timeslice covers the same share of the year.

    `DaySplit` states one share for each daily time bracket, and this structure makes one
    bracket of each timeslice, so a calendar of two shares would state one of them wrongly.
    """
    shares = {timeslice.year_split for timeslice in timeslices}
    return len(shares) == 1


def _build_day_structure(
    timeslices: Sequence[Timeslice], snapshots: Sequence[datetime]
) -> _DayStructure:
    """The season and the bracket of each timeslice, in the order of the calendar.

    A timeslice of a representative period states the hour that it covers, so the leg reads
    that hour and not the series. An invented timeslice states none, and takes the hour of the
    snapshot that sits at its own place in the series. A calendar that the leg cannot date
    takes one season whose brackets are the timeslices themselves.
    """
    hours = _find_timeslice_hours(timeslices, snapshots)
    if hours is None:
        return _build_undated_structure(timeslices)
    return _build_dated_structure(hours)


def _build_undated_structure(timeslices: Sequence[Timeslice]) -> _DayStructure:
    """One season of one day whose daily time brackets are the timeslices themselves.

    One occurrence of such a bracket covers the whole weight of its timeslice, so the bracket
    covers the `YearSplit` of that timeslice and the day type holds one day.
    """
    first = timeslices[0]
    steps = [_DayMember(_ONE_SEASON, str(step)) for step in range(1, len(timeslices) + 1)]
    bracket = BracketLength(first.year_split, _UNDATED_BRACKET_NOTE, first.record, first.weight)
    return _DayStructure(steps, first.weight, _UNDATED_STRUCTURE_NOTE, bracket)


def _build_dated_structure(hours: Sequence[datetime]) -> _DayStructure:
    """One season for each date of the series, and one bracket for each step of a date."""
    step_hours = _build_step_hours(hours)
    bracket = BracketLength(step_hours / HOURS_PER_YEAR, _DATED_BRACKET_NOTE)
    return _DayStructure(_build_day_members(hours), step_hours, _DATED_STRUCTURE_NOTE, bracket)


def _build_step_hours(hours: Sequence[datetime]) -> float:
    """The hours from one hour of a date to the next, which one daily time bracket covers.

    A bracket is a step inside one day, so two hours of two dates state no step and the walk
    reads the pairs of one date alone. The shortest of those pairs is the step, because a
    longer one would give a day of more than the hours that a day holds. A calendar that
    states one hour of each date covers that one hour, as the series window reads it too.
    """
    ordered = sorted(set(hours))
    steps = [
        (later - earlier).total_seconds() / SECONDS_PER_HOUR
        for earlier, later in zip(ordered, ordered[1:], strict=False)
        if earlier.date() == later.date()
    ]
    return min(steps, default=_ONE_SNAPSHOT_HOURS)


def _find_timeslice_hours(
    timeslices: Sequence[Timeslice], snapshots: Sequence[datetime]
) -> list[datetime] | None:
    """The hour of each timeslice, or None where the leg cannot date every one of them."""
    stated = [timeslice.timestamp for timeslice in timeslices]
    if all(hour is not None for hour in stated):
        return [hour for hour in stated if hour is not None]
    if len(snapshots) == len(timeslices):
        return list(snapshots)
    return None


def _build_day_members(hours: Sequence[datetime]) -> list[_DayMember]:
    """The season and the bracket of each hour, in the order of the calendar."""
    seasons = _build_seasons(hours)
    brackets = _build_brackets(hours)
    return [_DayMember(seasons[hour.date()], brackets[hour]) for hour in hours]


def _build_seasons(hours: Sequence[datetime]) -> dict[date, str]:
    """One season for each date of the calendar, counted from 1 in date order."""
    dates = sorted({hour.date() for hour in hours})
    return {day: str(number) for number, day in enumerate(dates, 1)}


def _build_brackets(hours: Sequence[datetime]) -> dict[datetime, str]:
    """The step of each hour within its own date, counted from 1 in time order."""
    steps: dict[date, int] = {}
    brackets = {}
    for hour in sorted(set(hours)):
        steps[hour.date()] = steps.get(hour.date(), 0) + 1
        brackets[hour] = str(steps[hour.date()])
    return brackets


def _build_dated_timeslice(timeslice: Timeslice, member: _DayMember) -> Timeslice:
    """The timeslice again, under the day structure of its own hour."""
    return timeslice._replace(season=member.season, day_type=_ONE_DAY_TYPE, bracket=member.bracket)


def _build_day_type_days(
    timeslices: Sequence[Timeslice], step_hours: float
) -> tuple[DayTypeDays, ...]:
    """The days that each season holds, which carry the weight of one timeslice of it.

    One occurrence of a daily time bracket covers one step, and the timeslice of that bracket
    weighs more than one step, so the day type holds the steps that its weight states.
    """
    seasons = dict.fromkeys(
        timeslice.season for timeslice in timeslices if timeslice.season is not None
    )
    days = timeslices[0].weight / step_hours
    return tuple(DayTypeDays(season, _ONE_DAY_TYPE, days) for season in seasons)
