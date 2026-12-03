"""The season, the day type and the daily time bracket of a calendar that no record states.

OSeMOSYS indexes the level of a storage by all three, so a calendar that states none of them
gives no level equation at all and lets a storage discharge energy that nothing charged. An
invented calendar holds one timeslice for each snapshot of the series, and the timestamp of
each snapshot states all three: the season is the date of the snapshot, the day type is the
one kind of day that a series holds, and the daily time bracket is the step of that date.

This is the one reading of a series that keeps the order of the hours, because OSeMOSYS
carries the level of a storage from one season to the next and from one bracket of a day to
the next.

A system that states no series holds one timeslice and no snapshot, so it takes one season of
one day whose brackets are its timeslices. The level equations then balance the storage over
the whole year, which is the one span that such a calendar holds.

`DaySplit` states one share for each daily time bracket, and this structure makes one bracket
of each timeslice, so a calendar whose timeslices cover two shares of the year comes back
unchanged. A calendar where one record states a season and another states none comes back
unchanged too, because a representative period states its own day structure and the leg does
not replace it. `report_slotless_timeslices` reports each timeslice that either case leaves
outside the storage equations.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date, datetime
from typing import NamedTuple

from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import ALL_COMPONENTS
from interop.plugins.shared.osemosys_canonical.constants import SEASON
from interop.plugins.shared.sienna_osemosys_translations.calendar import (
    BracketLength,
    Calendar,
    DayTypeDays,
    Timeslice,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_defaulted,
    build_osemosys_member,
)
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

# A series states one kind of day and no other, so every date of it is the same day type.
ONE_DAY_TYPE = "1"
# A calendar that no snapshot dates holds one season, because a storage needs a season.
_ONE_SEASON = "1"
# Each date of the series occurs one time, so its day type holds one day.
_DAYS_IN_ONE_DATE = 1.0
_BRACKET_NOTE = (
    "one timeslice covers one step of the calendar, so a daily time bracket covers the share "
    "of the year that its timeslice covers and no Sienna field states its length"
)


_NO_SLOT_NOTE = (
    "a timeslice of the calendar states no season, no day type or no daily time bracket, and "
    "OSeMOSYS indexes every level equation of a storage by all three, so the written model "
    "carries no storage level over those hours and a storage can put out energy that nothing "
    "put in"
)
_NO_SLOT_WARNING = (
    "%s: %d timeslice(s) of the calendar state no season, no day type or no daily time "
    "bracket, so the written model holds no storage level over those hours and a storage can "
    "put out energy that nothing put in: %s"
)


class _DayMember(NamedTuple):
    """The season and the daily time bracket that one snapshot of the series belongs to."""

    season: str
    bracket: str


def build_day_calendar(calendar: Calendar, snapshots: Sequence[datetime]) -> Calendar:
    """The calendar again, with the day structure that the snapshots of the series state.

    A calendar where a record states a season or a day type comes back unchanged, because a
    representative period states its own day structure. A calendar that the snapshots do not
    pair with takes one season of one day, because a storage needs a season either way.
    """
    if not calendar.timeslices or not _is_day_structure_absent(calendar):
        return calendar
    if not _is_share_shared(calendar.timeslices):
        return calendar
    members = _list_day_members(calendar.timeslices, snapshots)
    timeslices = tuple(
        _build_dated_timeslice(timeslice, member)
        for timeslice, member in zip(calendar.timeslices, members, strict=True)
    )
    return Calendar(
        timeslices,
        _list_day_type_days(timeslices),
        _build_bracket(timeslices),
        is_day_structure_invented=True,
    )


def report_slotless_timeslices(calendar: Calendar, recorder: ScopedRecorder) -> None:
    """Say so where a timeslice of the calendar states no complete day structure.

    `TIMESLICEofSDB` is the intersection of the three memberships, so such a timeslice sits in
    no slot of a storage equation and the dispatch of a storage over those hours moves no
    level.
    """
    slotless = [timeslice for timeslice in calendar.timeslices if not timeslice.is_slotted]
    if not slotless:
        return
    for component in _list_slotless_components(slotless):
        recorder.append(build_defaulted([build_osemosys_member(SEASON, component)], _NO_SLOT_NOTE))
    names = [timeslice.name for timeslice in slotless]
    log.warning(_NO_SLOT_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _list_slotless_components(slotless: Sequence[Timeslice]) -> list[str]:
    """The record that an event names for each slotless timeslice, or every component."""
    return list(dict.fromkeys(timeslice.record or ALL_COMPONENTS for timeslice in slotless))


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


def _list_day_members(
    timeslices: Sequence[Timeslice], snapshots: Sequence[datetime]
) -> list[_DayMember]:
    """The season and the bracket of each timeslice, in the order of the calendar.

    A system that states no series, and one whose snapshots the leg cannot pair with the
    timeslices, take one season whose brackets are the timeslices themselves.
    """
    if len(snapshots) != len(timeslices):
        return [_DayMember(_ONE_SEASON, str(step)) for step in range(1, len(timeslices) + 1)]
    dated = _build_day_members(snapshots)
    return [dated[snapshot] for snapshot in snapshots]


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
