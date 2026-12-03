"""The season, the day type and the daily time bracket of a calendar that no record states.

OSeMOSYS indexes the level of a storage by all three, so a calendar that states none of them
gives no level equation at all and lets a storage discharge energy that nothing charged. An
invented calendar holds one timeslice for each snapshot of the series, and the timestamp of
each snapshot states all three: the season is the date of the snapshot, the day type is the
one kind of day that a series holds, and the daily time bracket is the step of that date.

This is the one reading of a series that keeps the order of the hours, because OSeMOSYS
carries the level of a storage from one season to the next and from one bracket of a day to
the next.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import NamedTuple

from interop.plugins.shared.sienna_osemosys_translations.calendar import (
    BracketLength,
    Calendar,
    DayTypeDays,
    Timeslice,
)

# A series states one kind of day and no other, so every date of it is the same day type.
ONE_DAY_TYPE = "1"
# Each date of the series occurs one time, so its day type holds one day.
_DAYS_IN_ONE_DATE = 1.0
_BRACKET_NOTE = (
    "one timeslice covers one step of one date of the series, so a daily time bracket covers "
    "the share of the year that its timeslice covers and no Sienna field states its length"
)


class _DayMember(NamedTuple):
    """The season and the daily time bracket that one snapshot of the series belongs to."""

    season: str
    bracket: str


def build_day_calendar(calendar: Calendar, snapshots: Sequence[datetime]) -> Calendar:
    """The calendar again, with the day structure that the snapshots of the series state.

    The calendar comes back unchanged where the snapshots do not pair with its timeslices,
    which is the case for a system that states no series at all.
    """
    if not calendar.timeslices or len(snapshots) != len(calendar.timeslices):
        return calendar
    members = _build_day_members(snapshots)
    timeslices = tuple(
        _build_dated_timeslice(timeslice, members[snapshot])
        for timeslice, snapshot in zip(calendar.timeslices, snapshots, strict=True)
    )
    return Calendar(timeslices, _list_day_type_days(timeslices), _build_bracket(timeslices))


def _build_day_members(snapshots: Sequence[datetime]) -> dict[datetime, _DayMember]:
    """The season and the bracket of each snapshot, both counted from 1 in time order."""
    seasons: dict[date, str] = {}
    steps: dict[date, int] = {}
    members = {}
    for snapshot in sorted(snapshots):
        day = snapshot.date()
        seasons.setdefault(day, str(len(seasons) + 1))
        steps[day] = steps.get(day, 0) + 1
        members[snapshot] = _DayMember(seasons[day], str(steps[day]))
    return members


def _build_dated_timeslice(timeslice: Timeslice, member: _DayMember) -> Timeslice:
    """The timeslice again, under the day structure of its own snapshot."""
    return timeslice._replace(season=member.season, day_type=ONE_DAY_TYPE, bracket=member.bracket)


def _list_day_type_days(timeslices: Sequence[Timeslice]) -> tuple[DayTypeDays, ...]:
    """One day in the day type of each season, because each date of the series occurs once."""
    seasons = dict.fromkeys(
        timeslice.season for timeslice in timeslices if timeslice.season is not None
    )
    return tuple(DayTypeDays(season, ONE_DAY_TYPE, _DAYS_IN_ONE_DATE) for season in seasons)


def _build_bracket(timeslices: Sequence[Timeslice]) -> BracketLength:
    """The share of the year that one bracket covers, which its timeslice covers too.

    Every invented timeslice takes an equal share of the year, so every bracket of such a
    calendar covers the same share and `DaysInDayType` is 1.
    """
    return BracketLength(timeslices[0].year_split, _BRACKET_NOTE)
