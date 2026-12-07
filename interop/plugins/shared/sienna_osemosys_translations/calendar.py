"""The OSeMOSYS calendar of a Sienna system.

One timeslice covers one hour of one representative period, so its share of the year is the
weight of the period divided by the 8760 hours of a year. The season and the day type come
from the record, and the daily time bracket is the hour of the period. `DaysInDayType` comes
back as the record states it.

The sidecar is an optional input. With no representative period the leg invents one timeslice
for each snapshot of the series, each standing for an equal share of the year, and records
every value that it invents. Such a calendar states the window of the series as a whole year,
whatever that window covers, so the leg reports a window that is not one year.

`YearSplit` must sum to 1 over the timeslices of a year, because OSeMOSYS reads it as the
share of the year that a timeslice covers. The records of a sidecar can state a set of
periods that covers more or less than one year, so the leg reports a calendar whose shares do
not sum to 1 rather than changing a weight that a model stated.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from typing import NamedTuple

from interop.core.extensions import RepresentativePeriodExtension
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import ALL_COMPONENTS, HOURS_PER_YEAR
from interop.plugins.shared.osemosys_canonical.constants import DAY_TYPE, SEASON, TIMESLICE, YEAR
from interop.plugins.shared.osemosys_canonical.schema import load_canonical_schema
from interop.plugins.shared.osemosys_sienna_constants import DAYS_IN_DAY_TYPE
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    DAY_TYPE_FIELD,
    DAYS_FIELD,
    MEMBER_NAME_SEPARATOR,
    RECORD_KIND,
    SEASON_FIELD,
    SIENNA_TO_OSEMOSYS_PIPELINE,
    WEIGHT_FIELD,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_defaulted,
    build_derived,
    build_not_mapped,
    build_osemosys_member,
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.legal_names import (
    build_read_name,
    is_mathprog_number,
    normalise_member_name,
)
from interop.plugins.shared.sienna_osemosys_translations.series import SeriesWindow
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    build_stated_number,
    is_divisor_held,
    is_number_held,
)
from interop.plugins.shared.warning_text import name_a_few
from interop.ports.outbound.reporting import SourceField

log = logging.getLogger(__name__)

_HOURS_FIELD = "hours"
_TIMESTAMP_FIELD = "first_timestamp"
# A member of SEASON or of DAYTYPE reaches the model file as a double, because the file writes
# `ls-1`, and no double holds a number of more than 308 digits.
_UNUSABLE_REASON = (
    "states {hours} hour(s), which is no span of a whole number of hours above 0, so the leg "
    "leaves it out"
)
_UNUSABLE_WEIGHT_REASON = (
    "states a weight of {weight}, which is no share of a year above 0, so the leg leaves it out"
)
_SMALL_WEIGHT_REASON = (
    "states a weight of {weight}, and that weight over the {year:g} hours of a year is no "
    "share that a data file states, which the model file divides a demand by, so the leg "
    "leaves the record out"
)
_UNREACHABLE_REASON = (
    "states the first hour of {hours} hour(s) at {timestamp}, and the last of them is no "
    "timestamp that a calendar can hold, so the leg leaves the record out"
)
_ZONED_REASON = (
    "states the time zone of {timestamp}, and the snapshots of the series state none, so the "
    "leg leaves it out"
)
_PART_YEAR_NOTE = (
    "the representative periods of the sidecar cover {covered} hour(s), and not the {year} "
    "hours of a year, so the YearSplit of the written model does not sum to 1. The OSeMOSYS "
    "model file checks that sum against {lowest:g} and {highest:g} and refuses a sum outside "
    "them, so the model does not generate until a record covers the rest of the year"
)
_PART_YEAR_WARNING = (
    "%s: the representative periods of the sidecar cover %s hour(s), and not the %d hours of a "
    "year, so the YearSplit of the written model does not sum to 1 and the OSeMOSYS model file "
    "refuses that sum"
)
_UNUSABLE_WARNING = (
    "%s: %d representative period record(s) state no span of the year that the leg can read, "
    "so it leaves each out: %s"
)
_INVENTED_NOTE = (
    "the sidecar states no representative period, so the leg invented the calendar: one "
    "timeslice for each of the {snapshots} snapshot(s) of the series, each of an equal share "
    "of the year"
)
_INVENTED_WARNING = (
    "%s: the sidecar states no representative period, so the leg invented the calendar: one "
    "timeslice for each of the %d snapshot(s) of the series"
)
_WINDOW_NOTE = (
    "the series covers {covered} hour(s) from {first}, and not the {year} hours of a year, and "
    "each invented timeslice takes an equal share of a whole year, so the written model states "
    "that window as a whole year"
)
_WINDOW_WARNING = (
    "%s: the series covers %s hour(s) from %s, and not the %d hours of a year, so the written "
    "model states that window as a whole year"
)
# A window of whole hours sums its own step, so the check allows the rounding of that sum and
# nothing more: a window of 8759 hours is one hour short of the year and not rounding.
_WINDOW_TOLERANCE_HOURS = 1e-6
# The sum of YearSplit that the OSeMOSYS model file accepts. It checks the shares of each year
# against these two numbers, and a sum outside them stops the model before it generates.
_LOWEST_YEAR_SPLIT_SUM = 0.9999
_HIGHEST_YEAR_SPLIT_SUM = 1.0001
_MEMBER_DERIVATION = "the {field} of the representative period, as the record states it"
_UNREADABLE_MEMBER_NOTE = (
    "the {field} of the representative period is {value}, and the written model holds no "
    "whole number of it. GNU MathProg reads a name of digits as a number, with an exponent or "
    "without one, and the written model holds a member of letters, digits and underscores "
    "alone, so a point or a sign reaches it as an underscore and no number. The OSeMOSYS model "
    "file subtracts 1 from a season and takes the lowest day type, so a model that holds a "
    "storage and this member does not generate"
)
_ALIASED_MEMBER_NOTE = (
    "the {field} of the representative period is {value}, and another record states {held}, "
    "which is the same number. GNU MathProg reads a member of this set as a number, because "
    "the OSeMOSYS model file subtracts 1 from a season and takes the lowest day type, so the "
    "set holds one member for the two records, the rename pass gives both records the plainer "
    "of the two names, and the rows of this record repeat a key of the other one"
)
_ALIASED_MEMBER_WARNING = (
    "%s: %d representative period record(s) state a season or a day type that another record "
    "already states as the same number, so the set holds one member for the two: %s"
)
_BROKEN_YEAR_NOTE = (
    "the YEAR set of the written model holds no year {missing}. "
    "S5_and_S6_StorageLevelYearStart reads year y-1 for every year above the lowest, and "
    "S7_and_S8_StorageLevelYearFinish reads y+1 for every year below the highest, so a model "
    "that holds a storage and this gap does not generate"
)
_BROKEN_YEAR_WARNING = (
    "%s: the YEAR set of the written model leaves %d gap(s), so a model that holds a storage "
    "does not generate. The year(s) that the set holds no year below: %s"
)
_UNREADABLE_MEMBER_WARNING = (
    "%s: %d representative period record(s) state a season or a day type that is no whole "
    "number, so a written model that holds a storage does not generate: %s"
)
_NO_SLOT_NOTE = (
    "the calendar states no season or no day type for an hour of this representative period. "
    "OSeMOSYS indexes every level equation of a storage by the season, the day type and the "
    "daily time bracket, so the written model carries no storage level over those hours and a "
    "storage can put out energy that nothing put in"
)
_NO_SLOT_WARNING = (
    "%s: %d representative period record(s) state no season or no day type for %d hour(s) of "
    "the calendar, so the written model holds no storage level over those hours and a storage "
    "can put out energy that nothing put in: %s"
)
_BROKEN_SEQUENCE_NOTE = (
    "the {field} of the representative period is {value}, and the set holds no {field} "
    "{missing}, which the OSeMOSYS model file reads to carry the level of a storage, so a "
    "model that holds a storage and this member does not generate"
)
_BROKEN_SEQUENCE_WARNING = (
    "%s: %d representative period record(s) state a season or a day type that the set does not "
    "hold the one below, so a written model that holds a storage does not generate: %s"
)
_SHARED_SLOT_NOTE = (
    "another representative period already states the season, the day type and the daily time "
    "bracket of this one, and the storage equations bound every timeslice of one of those "
    "together, so the two share one charge rate and one discharge rate"
)
_SHARED_SLOT_WARNING = (
    "%s: %d representative period record(s) state a season, a day type and a daily time "
    "bracket that another record already states, so each pair shares one storage rate: %s"
)
_DISAGREEING_DAYS_WARNING = (
    "%s: %d representative period record(s) state a day count that another record of their "
    "season and day type already states, so the leg keeps the first of each: %s"
)
_DISAGREEING_DAYS_NOTE = (
    "another representative period of the same season and day type states {kept} days in the "
    "day type, so the leg leaves this value out"
)
_UNUSABLE_DAYS_WARNING = (
    "%s: %d representative period record(s) state a day count that the written model holds no "
    "row of, so the written model takes the default of DaysInDayType for each: %s"
)
_SLOTLESS_DAYS_WARNING = (
    "%s: %d representative period record(s) state a day count and no season or no day type, so "
    "the written model holds no DaysInDayType row of that count: %s"
)
_SLOTLESS_DAYS_NOTE = (
    "the representative period states {days} days in the day type and no season or no day "
    "type, so the leg writes no DaysInDayType row for it and the written model holds the day "
    "structure that the leg writes instead"
)
_ABSENT_DAYS_WARNING = (
    "%s: %d representative period record(s) state more than one day type between them and no "
    "day count, so the written model takes the default of DaysInDayType for each: %s"
)
_ABSENT_DAYS_NOTE = (
    "the representative period states no days_in_day_type, so the leg writes no DaysInDayType "
    "row for this season and day type, and the written model takes the default of {default}. "
    "S11_and_S12_StorageLevelDayTypeStart reads that count for a model that holds a storage, "
    "because the records state more than one day type"
)
_UNUSABLE_DAYS_NOTE = (
    "{days} is no count of days that the written model holds, so the leg writes no "
    "DaysInDayType row for this season and day type, and the written model takes the default "
    "of {default}"
)


class Timeslice(NamedTuple):
    """One hour of the calendar. `weight` is how many times that hour occurs in the year.

    `record` is the representative period that states the timeslice, and None for an invented
    one, so a report names the record of the sidecar and not the timeslice of the model.

    `timestamp` is the hour of the series that the timeslice covers, which a representative
    period states and an invented timeslice does not.
    """

    name: str
    weight: float
    season: str | None = None
    day_type: str | None = None
    bracket: str | None = None
    timestamp: datetime | None = None
    record: str | None = None

    @property
    def year_split(self) -> float:
        return self.weight / HOURS_PER_YEAR

    @property
    def is_slotted(self) -> bool:
        """Whether the timeslice states a season, a day type and a daily time bracket.

        `TIMESLICEofSDB` is the intersection of the three memberships, so a timeslice that
        states fewer than three sits in no slot of a storage equation.
        """
        return None not in (self.season, self.day_type, self.bracket)


class DayTypeDays(NamedTuple):
    """The days of one day type in one week of one season, as a record states them.

    `record` is the representative period that states the count, and None where the leg wrote
    the day structure itself, so an event names the record of the sidecar and not the season.
    """

    season: str
    day_type: str
    days: float
    record: str | None = None


class BracketLength(NamedTuple):
    """The share of the year that one occurrence of one daily time bracket covers, and why.

    OSeMOSYS reads `YearSplit` for the level of a storage at the start of a season and
    `DaySplit` times `DaysInDayType` for its level at the start of a day type, so this share
    times the days of the day type must give the `YearSplit` of the timeslice.
    """

    share: float
    note: str
    record: str | None = None
    weight: float | None = None


# One timeslice of a representative period covers one hour, and the period repeats over the
# days of its day type, so one occurrence of its bracket is one hour of the year.
HOUR_BRACKET = BracketLength(
    1.0 / HOURS_PER_YEAR,
    "one timeslice covers one hour, so every daily time bracket is one hour of the 8760 hours "
    "of a year and no Sienna field states its length",
)


class Calendar(NamedTuple):
    """Every hour of the model, and the days of each day type that a record states.

    `day_structure_note` says why the leg wrote the season, the day type and the daily time
    bracket of every timeslice itself, and None says that a record states them. A record can
    state the weight of a timeslice whose day structure the leg wrote, so the audit trail
    reads this field and not the record of a timeslice.
    """

    timeslices: tuple[Timeslice, ...]
    day_type_days: tuple[DayTypeDays, ...]
    bracket: BracketLength = HOUR_BRACKET
    day_structure_note: str | None = None

    @property
    def is_day_structure_invented(self) -> bool:
        """Whether the leg wrote the day structure of every timeslice itself."""
        return self.day_structure_note is not None


class _MemberField(NamedTuple):
    """One field of a record that names a member, the set that holds it, and how to read it."""

    name: str
    set_name: str
    read_member: Callable[[Timeslice], str | None]


_MEMBER_FIELDS = (
    _MemberField(SEASON_FIELD, SEASON, lambda timeslice: timeslice.season),
    _MemberField(DAY_TYPE_FIELD, DAY_TYPE, lambda timeslice: timeslice.day_type),
)


class _Member(NamedTuple):
    """One member of a set that the calendar states, and the record that states it."""

    record: str
    field: _MemberField
    value: str


def build_calendar(
    usable: list[RepresentativePeriodExtension],
    window: SeriesWindow | None,
    recorder: ScopedRecorder,
) -> Calendar:
    """The calendar of the model, from the records where they give one and invented where not.

    `list_usable_records` reports the records that this leg cannot read, so it runs first and
    the years of the model read the same list.
    """
    if not usable:
        return _build_invented_calendar(window, recorder)
    timeslices = tuple(
        timeslice for record in usable for timeslice in _list_period_timeslices(record)
    )
    _report_part_year_calendar(timeslices, recorder)
    return Calendar(timeslices, _build_day_type_days(usable, recorder))


def report_calendar_faults(
    calendar: Calendar, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    """Say so where the calendar or the years stop a model that holds a storage.

    Every check of the calendar reads the one that the leg writes, and not the records,
    because the day structure of the series replaces what a record states. A day structure
    that the leg writes holds no fault of the five kinds below, so such a calendar needs no
    check of them. The years come from the sidecar either way, so that check always runs.
    """
    _report_broken_years(years, recorder)
    if calendar.is_day_structure_invented:
        return
    _report_slotless_timeslices(calendar, recorder)
    _report_unreadable_members(calendar, recorder)
    _report_aliased_members(calendar, recorder)
    _report_broken_sequence(calendar, recorder)
    _report_shared_slots(calendar, recorder)


def _report_broken_years(years: Sequence[int], recorder: ScopedRecorder) -> None:
    """Say so where the YEAR set holds no year one below a year that it holds.

    `S5_and_S6_StorageLevelYearStart` reads year `y-1` for every year above the lowest, and
    `S7_and_S8_StorageLevelYearFinish` reads `y+1` for every year below the highest, so a set
    that leaves a gap puts a storage level of the model outside its own domain.
    """
    held = set(years)
    if not held:
        return
    broken = [year for year in sorted(held) if year > min(held) and year - 1 not in held]
    for year in broken:
        note = _BROKEN_YEAR_NOTE.format(missing=year - 1)
        destination = build_osemosys_member(YEAR, str(year))
        recorder.append(build_not_mapped([], note, [destination]))
    _warn_about_years(broken)


def _warn_about_years(
    broken: Sequence[int],
) -> None:
    """One warning naming a few of the years, where the list holds any."""
    if not broken:
        return
    names = [str(year) for year in broken]
    log.warning(_BROKEN_YEAR_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _report_slotless_timeslices(calendar: Calendar, recorder: ScopedRecorder) -> None:
    """Say so where a timeslice of the calendar states no complete day structure.

    `TIMESLICEofSDB` is the intersection of the three memberships, so such a timeslice sits in
    no slot of a storage equation and the dispatch of a storage over those hours moves no
    level.
    """
    slotless = [timeslice for timeslice in calendar.timeslices if not timeslice.is_slotted]
    empty = _list_empty_fields(slotless)
    _record_empty_fields(empty, recorder)
    _warn_about_empty_fields(empty, len(slotless))


def _record_empty_fields(empty: Sequence[tuple[str, str]], recorder: ScopedRecorder) -> None:
    """One event for each record and field that the calendar leaves empty."""
    for record, field in empty:
        source = build_sienna_source(RECORD_KIND, record, field, None)
        recorder.append(build_not_mapped([source], _NO_SLOT_NOTE))


def _warn_about_empty_fields(empty: Sequence[tuple[str, str]], hours: int) -> None:
    """One warning naming a few of the records, where the list holds any."""
    names = list(dict.fromkeys(record for record, _ in empty))
    if not names:
        return
    log.warning(_NO_SLOT_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), hours, name_a_few(names))


def _list_empty_fields(slotless: Sequence[Timeslice]) -> list[tuple[str, str]]:
    """The record and the empty field of each slotless timeslice, with no pair twice.

    A day structure that the leg writes fills every field of every timeslice, so a slotless
    timeslice always comes from a record.
    """
    pairs = [
        (timeslice.record, field.name)
        for timeslice in slotless
        if timeslice.record is not None
        for field in _MEMBER_FIELDS
        if field.read_member(timeslice) is None
    ]
    return list(dict.fromkeys(pairs))


def _report_unreadable_members(calendar: Calendar, recorder: ScopedRecorder) -> None:
    """Say so where the calendar names a season or a day type that is no number.

    `S9_and_S10_StorageLevelSeasonStart` reads season `ls-1` and `S11_and_S12` takes the lowest
    day type, so GNU MathProg refuses a member that it cannot read as a number.
    """
    faulted = [
        member
        for field in _MEMBER_FIELDS
        for member in _list_stated_members(calendar, field)
        if not _is_number(member.value)
    ]
    for member in faulted:
        note = _UNREADABLE_MEMBER_NOTE.format(field=member.field.name, value=member.value)
        _record_member_fault(member, note, recorder)
    _warn_about_members(faulted, _UNREADABLE_MEMBER_WARNING)


def _report_aliased_members(calendar: Calendar, recorder: ScopedRecorder) -> None:
    """Say so where two records state one member of a set between them.

    GNU MathProg reads a member of `SEASON` and of `DAYTYPE` as a number, so `01` and `1` are
    one member and the set holds that season one time for the two records.
    """
    faulted = [
        (member, held)
        for field in _MEMBER_FIELDS
        for member, held in _list_aliased_members(calendar, field)
    ]
    for member, held in faulted:
        note = _ALIASED_MEMBER_NOTE.format(field=member.field.name, value=member.value, held=held)
        _record_member_fault(member, note, recorder)
    _warn_about_members([member for member, _ in faulted], _ALIASED_MEMBER_WARNING)


def _list_aliased_members(calendar: Calendar, field: _MemberField) -> list[tuple[_Member, str]]:
    """Each member of one set that another member states as the same number, with that one.

    GNU MathProg reads a member of these sets as a double, so two members that hold different
    digits can still be one number of the set.
    """
    stated = [
        member for member in _list_stated_members(calendar, field) if _is_number(member.value)
    ]
    first: dict[float, str] = {}
    aliased = []
    for member in stated:
        held = first.setdefault(_read_number(member.value), member.value)
        if held != member.value:
            aliased.append((member, held))
    return aliased


def _list_stated_members(calendar: Calendar, field: _MemberField) -> list[_Member]:
    """The member that each record of the calendar states for one field, in calendar order.

    A timeslice that states no record, and one whose field is empty, states no member, so
    neither reaches the list and neither counts as the number 0.
    """
    found: dict[str, _Member] = {}
    for timeslice in calendar.timeslices:
        value = field.read_member(timeslice)
        if timeslice.record is not None and value is not None:
            found.setdefault(timeslice.record, _Member(timeslice.record, field, value))
    return list(found.values())


def _record_member_fault(member: _Member, note: str, recorder: ScopedRecorder) -> None:
    """One event against the member that the leg writes, which the record states as it is."""
    destination = build_osemosys_member(member.field.set_name, member.value)
    derivation = _MEMBER_DERIVATION.format(field=member.field.name)
    source = _build_member_source(member)
    recorder.append(build_derived([source], [destination], derivation, note))


def _is_number(member: str) -> bool:
    """Whether the written model holds the member as a whole number the model file reads.

    The check reads the name that the written model holds. The rename writes an underscore in
    place of each character that a symbolic name cannot hold. So `1.5` reaches the model as
    `1_5`, and `1e+3` reaches it as `1e_3`. Neither is a number there, and `1e3` is the
    number 1000.
    """
    name = normalise_member_name(member)
    return is_mathprog_number(name) and float(name).is_integer()


def _read_number(member: str) -> float:
    """The number that the model file reads the member as, off the name that the model holds."""
    return float(normalise_member_name(member))


def _parse_number(member: str) -> int:
    """The member as the number that the model file reads it as."""
    return int(_read_number(member))


def _report_broken_sequence(calendar: Calendar, recorder: ScopedRecorder) -> None:
    """Say so where a season or a day type has no member one below it.

    `S9_and_S10_StorageLevelSeasonStart` reads season `ls-1` for every season above the lowest,
    and `S11_and_S12_StorageLevelDayTypeStart` reads day type `ld-1`, so GNU MathProg refuses a
    set whose members leave a gap.
    """
    faulted = [member for field in _MEMBER_FIELDS for member in _list_gaps(calendar, field)]
    for member in faulted:
        missing = str(_parse_number(member.value) - 1)
        note = _BROKEN_SEQUENCE_NOTE.format(
            field=member.field.name, value=member.value, missing=missing
        )
        _record_member_fault(member, note, recorder)
    _warn_about_members(faulted, _BROKEN_SEQUENCE_WARNING)


def _list_gaps(calendar: Calendar, field: _MemberField) -> list[_Member]:
    """Each member of one set that the set holds no member one below, above its lowest."""
    stated = [
        member for member in _list_stated_members(calendar, field) if _is_number(member.value)
    ]
    held = {_parse_number(member.value) for member in stated}
    return [member for member in stated if _is_gap(_parse_number(member.value), held)]


def _is_gap(number: int, held: set[int]) -> bool:
    """Whether the set holds no member one below this one, which it must above its lowest."""
    return number > min(held) and number - 1 not in held


def _report_shared_slots(calendar: Calendar, recorder: ScopedRecorder) -> None:
    """Say so where two timeslices share one season, day type and daily time bracket.

    `SC5_MaxChargeConstraint` and `SC6_MaxDischargeConstraint` bound the sum over every
    timeslice of one slot, so two timeslices of one slot share one rate between them.
    """
    faulted = _list_shared_members(calendar)
    for member in faulted:
        _record_member_fault(member, _SHARED_SLOT_NOTE, recorder)
    _warn_about_members(faulted, _SHARED_SLOT_WARNING)


def _list_shared_members(calendar: Calendar) -> list[_Member]:
    """The season of each record that holds a timeslice of a slot another timeslice holds."""
    shared: dict[str, _Member] = {}
    for timeslice in _list_repeated_timeslices(calendar):
        if timeslice.record is not None and timeslice.season is not None:
            shared.setdefault(
                timeslice.record, _Member(timeslice.record, _MEMBER_FIELDS[0], timeslice.season)
            )
    return list(shared.values())


def _list_repeated_timeslices(calendar: Calendar) -> list[Timeslice]:
    """Each timeslice whose slot an earlier timeslice of the calendar already holds.

    A timeslice that sits in no slot shares none, so it reaches no report here.
    """
    held: set[_Slot] = set()
    repeated = []
    for timeslice in calendar.timeslices:
        if not timeslice.is_slotted:
            continue
        slot = build_slot(timeslice.season, timeslice.day_type, timeslice.bracket)
        if slot in held:
            repeated.append(timeslice)
        held.add(slot)
    return repeated


_Slot = tuple[str | None, str | None, str | None]


def build_slot(season: str | None, day_type: str | None, bracket: str | None) -> _Slot:
    """The slot of one timeslice, under the names that the written model holds.

    Two season records that state one number reach one member of the `SEASON` set, so two
    timeslices that those records keep apart sit in one slot of a storage equation. A member
    of the `DAILYTIMEBRACKET` set keeps its own name, because that set merges no number.
    """
    return (
        build_merged_member_name(season),
        build_merged_member_name(day_type),
        _build_kept_member_name(bracket),
    )


def build_merged_member_name(member: str | None) -> str | None:
    """The name under which a member of the `SEASON` or the `DAYTYPE` set reaches the model."""
    return None if member is None else build_read_name(normalise_member_name(member))


def _build_kept_member_name(member: str | None) -> str | None:
    """The name under which a member of every other set reaches the model."""
    return None if member is None else normalise_member_name(member)


def _build_member_source(member: _Member) -> SourceField:
    """The field of the record that an event names."""
    return build_sienna_source(RECORD_KIND, member.record, member.field.name, member.value)


def _warn_about_members(faulted: Sequence[_Member], warning: str) -> None:
    """One warning naming a few of the records, where the list holds any."""
    names = list(dict.fromkeys(member.record for member in faulted))
    if not names:
        return
    log.warning(warning, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _report_part_year_calendar(timeslices: tuple[Timeslice, ...], recorder: ScopedRecorder) -> None:
    """Say so where the timeslices of the records cover more or less than one year.

    OSeMOSYS reads `YearSplit` as the share of the year that a timeslice covers, so the shares
    of one year must sum to 1. The leg writes the weight that each record states, so a set of
    records of 24 hours and a weight of 1 covers 24 hours of the year and the activity of the
    written model covers 24 hours too. The user reads the hours and decides.
    """
    covered = sum(timeslice.weight for timeslice in timeslices)
    if _is_year_split_held(timeslices):
        return
    hours = f"{covered:g}"
    destination = build_osemosys_member(TIMESLICE, ALL_COMPONENTS)
    note = _PART_YEAR_NOTE.format(
        covered=hours,
        year=HOURS_PER_YEAR,
        lowest=_LOWEST_YEAR_SPLIT_SUM,
        highest=_HIGHEST_YEAR_SPLIT_SUM,
    )
    recorder.append(build_defaulted([destination], note))
    log.warning(_PART_YEAR_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, hours, HOURS_PER_YEAR)


def _is_year_split_held(timeslices: Sequence[Timeslice]) -> bool:
    """Whether the model file accepts the shares of a year that these timeslices state.

    The model file sums the share of each timeslice as a data file states it, which holds six
    significant digits, so the check sums the stated shares in that same order.
    """
    stated = NO_YEAR_SPLIT
    for timeslice in timeslices:
        stated += build_stated_number(timeslice.weight / HOURS_PER_YEAR)
    return _LOWEST_YEAR_SPLIT_SUM <= stated <= _HIGHEST_YEAR_SPLIT_SUM


class _RecordFault(NamedTuple):
    """Why one record states no span of hours that this leg can read."""

    field: str
    value: object
    reason: str


def list_usable_records(
    records: list[RepresentativePeriodExtension], recorder: ScopedRecorder
) -> list[RepresentativePeriodExtension]:
    """Each record that states a span of hours this leg can read, in time order.

    Every kept record states a timestamp of no time zone, so the caller can compare the
    timestamps of two records.
    """
    faults = [(record, _find_fault(record)) for record in records]
    _report_unusable_records([(record, fault) for record, fault in faults if fault], recorder)
    usable = [record for record, fault in faults if fault is None]
    return sorted(usable, key=lambda record: (record.first_timestamp, record.name))


def _find_fault(record: RepresentativePeriodExtension) -> _RecordFault | None:
    """The first fault of the record, or None where the leg can read its span."""
    return next(
        (rule.build_fault(record) for rule in _RECORD_FAULTS if not rule.is_held(record)), None
    )


class _RecordRule(NamedTuple):
    """One reason that this leg reads no span of hours from a record of the sidecar."""

    is_held: Callable[[RepresentativePeriodExtension], bool]
    build_fault: Callable[[RepresentativePeriodExtension], _RecordFault]


def _is_span_held(record: RepresentativePeriodExtension) -> bool:
    """Whether the record states a span of 1 hour or more."""
    return record.hours >= 1


def _build_span_fault(record: RepresentativePeriodExtension) -> _RecordFault:
    return _RecordFault(_HOURS_FIELD, record.hours, _UNUSABLE_REASON.format(hours=record.hours))


def _is_weight_held(record: RepresentativePeriodExtension) -> bool:
    """Whether the weight of the record is a number above 0."""
    return math.isfinite(record.weight) and record.weight > 0


def _build_weight_fault(record: RepresentativePeriodExtension) -> _RecordFault:
    return _RecordFault(
        WEIGHT_FIELD, record.weight, _UNUSABLE_WEIGHT_REASON.format(weight=record.weight)
    )


def _is_record_share_held(record: RepresentativePeriodExtension) -> bool:
    """Whether the share of the year that the weight of the record gives is above 0."""
    return _is_share_held(record.weight)


def _build_share_fault(record: RepresentativePeriodExtension) -> _RecordFault:
    return _RecordFault(
        WEIGHT_FIELD,
        record.weight,
        _SMALL_WEIGHT_REASON.format(weight=record.weight, year=HOURS_PER_YEAR),
    )


def _is_timestamp_plain(record: RepresentativePeriodExtension) -> bool:
    """Whether the first timestamp of the record states no time zone."""
    return record.first_timestamp.tzinfo is None


def _build_zone_fault(record: RepresentativePeriodExtension) -> _RecordFault:
    stated = record.first_timestamp.isoformat()
    return _RecordFault(_TIMESTAMP_FIELD, stated, _ZONED_REASON.format(timestamp=stated))


def _build_unreachable_fault(record: RepresentativePeriodExtension) -> _RecordFault:
    stated = record.first_timestamp.isoformat()
    reason = _UNREACHABLE_REASON.format(hours=record.hours, timestamp=stated)
    return _RecordFault(_TIMESTAMP_FIELD, stated, reason)


def _is_share_held(weight: float) -> bool:
    """Whether the share of the year that this weight gives is a number the model file holds.

    `EQ_SpecifiedDemand` divides an annual demand by `YearSplit`, so a share that a data file
    states as 0 stops GNU MathProg wherever a fuel of the model states a demand. The reader of
    GNU MathProg reads a number below the smallest double as 0.
    """
    share = weight / HOURS_PER_YEAR
    return share != NO_YEAR_SPLIT and is_divisor_held(share)


# The share of the year that stops the model file, which divides a demand by it.
NO_YEAR_SPLIT = 0.0


def _is_span_reachable(record: RepresentativePeriodExtension) -> bool:
    """Whether the last hour of the span of the record is a timestamp that Python can hold.

    `datetime` holds no year above 9999, so a record of the last hours of that year states a
    span whose last hour raises. A model's data never stops a translation, so the caller
    reports such a record and leaves it out.
    """
    try:
        record.first_timestamp + timedelta(hours=record.hours - 1)
    except OverflowError:
        return False
    return True


_RECORD_FAULTS: tuple[_RecordRule, ...] = (
    _RecordRule(_is_span_held, _build_span_fault),
    _RecordRule(_is_weight_held, _build_weight_fault),
    _RecordRule(_is_record_share_held, _build_share_fault),
    _RecordRule(_is_timestamp_plain, _build_zone_fault),
    _RecordRule(_is_span_reachable, _build_unreachable_fault),
)


def _report_unusable_records(
    unusable: list[tuple[RepresentativePeriodExtension, _RecordFault]], recorder: ScopedRecorder
) -> None:
    for record, fault in unusable:
        source = build_sienna_source(RECORD_KIND, record.name, fault.field, fault.value)
        recorder.append(build_not_mapped([source], fault.reason))
    if unusable:
        names = [record.name for record, _ in unusable]
        log.warning(_UNUSABLE_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _list_period_timeslices(record: RepresentativePeriodExtension) -> list[Timeslice]:
    return [
        Timeslice(
            name=f"{record.name}{MEMBER_NAME_SEPARATOR}{hour + 1}",
            weight=record.weight,
            season=record.season,
            day_type=record.day_type,
            bracket=str(hour + 1),
            timestamp=record.first_timestamp + timedelta(hours=hour),
            record=record.name,
        )
        for hour in range(record.hours)
    ]


def _build_day_type_days(
    records: list[RepresentativePeriodExtension], recorder: ScopedRecorder
) -> tuple[DayTypeDays, ...]:
    kept: dict[_DayTypeKey, DayTypeDays] = {}
    disagreeing = [
        record.name for record in records if _is_record_disagreeing(record, kept, recorder)
    ]
    _warn_about_disagreeing_days(disagreeing)
    _report_unusable_days(records, kept, recorder)
    _report_absent_days(records, kept, recorder)
    _report_slotless_days(records, recorder)
    return tuple(kept.values())


def _is_record_disagreeing(
    record: RepresentativePeriodExtension,
    kept: dict[_DayTypeKey, DayTypeDays],
    recorder: ScopedRecorder,
) -> bool:
    """Whether the record states other days for a day type that an earlier record states.

    The first record of each day type goes into `kept`, so a later record of that day type
    reads the days that the written model holds and states its own against them.
    """
    found = _find_record_days(record)
    if found is None:
        return False
    held = kept.setdefault(_build_day_type_key(found.season, found.day_type), found)
    if held.days == found.days:
        return False
    _record_disagreeing_days(record, held.days, recorder)
    return True


def _warn_about_disagreeing_days(disagreeing: list[str]) -> None:
    """One warning naming a few of the records that state other days for one day type."""
    if not disagreeing:
        return
    log.warning(
        _DISAGREEING_DAYS_WARNING,
        SIENNA_TO_OSEMOSYS_PIPELINE,
        len(disagreeing),
        name_a_few(sorted(disagreeing)),
    )


def _report_unusable_days(
    records: list[RepresentativePeriodExtension],
    kept: Mapping[_DayTypeKey, DayTypeDays],
    recorder: ScopedRecorder,
) -> None:
    """Say so where a record states a day count that the leg cannot write.

    `S11_and_S12_StorageLevelDayTypeStart` reads `DaysInDayType`, and the written model takes
    the default of the parameter where the leg writes no row, so a count that the leg cannot
    use changes the level of a storage with no word in the audit trail.
    """
    faulted = [record for record in records if _is_day_count_unusable(record, kept)]
    for record in faulted:
        _record_unusable_days(record, recorder)
    _warn_about_days(faulted, _UNUSABLE_DAYS_WARNING)


def _report_absent_days(
    records: list[RepresentativePeriodExtension],
    kept: Mapping[_DayTypeKey, DayTypeDays],
    recorder: ScopedRecorder,
) -> None:
    """Say so where a record of one of several day types states no day count.

    `S11_and_S12_StorageLevelDayTypeStart` reads `DaysInDayType` for each day type below the
    one that it holds, so a set of two day types reads a count that no record states.
    """
    if len({record.day_type for record in records if record.day_type is not None}) < 2:
        return
    faulted = [record for record in records if _is_day_count_absent(record, kept)]
    note = _ABSENT_DAYS_NOTE.format(default=_read_days_default())
    for record in faulted:
        source = build_sienna_source(RECORD_KIND, record.name, DAYS_FIELD, None)
        recorder.append(build_not_mapped([source], note))
    _warn_about_days(faulted, _ABSENT_DAYS_WARNING)


def _report_slotless_days(
    records: list[RepresentativePeriodExtension], recorder: ScopedRecorder
) -> None:
    """Say so where a record states a count of days and no season or no day type.

    `DaysInDayType` keys a season and a day type, so such a count reaches no row, and the
    written model holds the count of the day structure that the leg writes.
    """
    faulted = [record for record in records if _is_day_count_slotless(record)]
    for record in faulted:
        note = _SLOTLESS_DAYS_NOTE.format(days=record.days_in_day_type)
        source = build_sienna_source(RECORD_KIND, record.name, DAYS_FIELD, record.days_in_day_type)
        recorder.append(build_not_mapped([source], note))
    _warn_about_days(faulted, _SLOTLESS_DAYS_WARNING)


_DayTypeKey = tuple[str | None, str | None]


def _build_day_type_key(season: str | None, day_type: str | None) -> _DayTypeKey:
    """What one `DaysInDayType` row is keyed by, under the names that the model holds.

    Two records that state one season number reach one row, so the leg keeps the count of the
    first of them and reports the second.
    """
    return build_merged_member_name(season), build_merged_member_name(day_type)


def _is_day_count_slotless(record: RepresentativePeriodExtension) -> bool:
    """Whether the record states a count of days that keys no season and day type."""
    if record.days_in_day_type is None:
        return False
    return record.season is None or record.day_type is None


def _is_day_count_absent(
    record: RepresentativePeriodExtension, kept: Mapping[_DayTypeKey, DayTypeDays]
) -> bool:
    """Whether the record states a season and a day type and no count of days for them."""
    if record.season is None or record.day_type is None:
        return False
    if _build_day_type_key(record.season, record.day_type) in kept:
        return False
    return record.days_in_day_type is None


def _warn_about_days(faulted: Sequence[RepresentativePeriodExtension], warning: str) -> None:
    """One warning naming a few of the records, where the list holds any."""
    if not faulted:
        return
    names = sorted(record.name for record in faulted)
    log.warning(warning, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _is_day_count_unusable(
    record: RepresentativePeriodExtension, kept: Mapping[_DayTypeKey, DayTypeDays]
) -> bool:
    """Whether the record states a day count that the leg cannot write.

    A record that states no season or no day type reaches no `DaysInDayType` row either way,
    and `report_calendar_faults` names that record, so its count is no fault of its own. A
    record of a season and a day type that another record states a count for reaches the row
    of that count, so the written model takes no default there.
    """
    days = record.days_in_day_type
    if record.season is None or record.day_type is None or days is None:
        return False
    if _build_day_type_key(record.season, record.day_type) in kept:
        return False
    return not _is_day_count_held(days)


def _record_unusable_days(record: RepresentativePeriodExtension, recorder: ScopedRecorder) -> None:
    source = build_sienna_source(RECORD_KIND, record.name, DAYS_FIELD, record.days_in_day_type)
    note = _UNUSABLE_DAYS_NOTE.format(days=record.days_in_day_type, default=_read_days_default())
    recorder.append(build_not_mapped([source], note))


def _read_days_default() -> float | None:
    """The default that the written model takes where it holds no `DaysInDayType` row."""
    return load_canonical_schema().parameters[DAYS_IN_DAY_TYPE].default


def _find_record_days(record: RepresentativePeriodExtension) -> DayTypeDays | None:
    """The days of the day type that one record states, or None where it states none it can.

    A count of days that is not a number above 0 that the written model holds is no count of
    days, so it reaches no `DaysInDayType` row.
    """
    days = record.days_in_day_type
    if record.season is None or record.day_type is None or days is None:
        return None
    if not _is_day_count_held(days):
        return None
    return DayTypeDays(record.season, record.day_type, days, record.name)


# The count of days of a day type that is no count of days.
NO_DAYS = 0.0


def _is_day_count_held(days: float) -> bool:
    """Whether the written model holds this count of days of one day type.

    `S11_and_S12_StorageLevelDayTypeStart` multiplies the count, so a count outside the range
    of a written number stops GNU MathProg where the model holds a storage.
    """
    return days > NO_DAYS and is_number_held(days)


def _record_disagreeing_days(
    record: RepresentativePeriodExtension, kept: float, recorder: ScopedRecorder
) -> None:
    source = build_sienna_source(RECORD_KIND, record.name, DAYS_FIELD, record.days_in_day_type)
    recorder.append(build_not_mapped([source], _DISAGREEING_DAYS_NOTE.format(kept=kept)))


def _build_invented_calendar(window: SeriesWindow | None, recorder: ScopedRecorder) -> Calendar:
    snapshots = 1 if window is None else window.snapshots
    weight = HOURS_PER_YEAR / snapshots
    timeslices = tuple(Timeslice(name=str(hour + 1), weight=weight) for hour in range(snapshots))
    _report_invented_calendar(snapshots, recorder)
    _report_part_year_window(window, recorder)
    return Calendar(timeslices, ())


def _report_invented_calendar(snapshots: int, recorder: ScopedRecorder) -> None:
    destination = build_osemosys_member(TIMESLICE, ALL_COMPONENTS)
    recorder.append(build_defaulted([destination], _INVENTED_NOTE.format(snapshots=snapshots)))
    log.warning(_INVENTED_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, snapshots)


def _report_part_year_window(window: SeriesWindow | None, recorder: ScopedRecorder) -> None:
    """Say so where the series covers a window that is not one year.

    Each invented timeslice takes an equal share of a whole year, whatever the series covers,
    so a window of one month becomes a whole year of the written model. The user reads the
    window and decides whether the model answers their question.
    """
    if window is None or _is_one_year(window):
        return
    covered = f"{window.covered_hours:g}"
    first = window.first_timestamp.isoformat()
    destination = build_osemosys_member(TIMESLICE, ALL_COMPONENTS)
    note = _WINDOW_NOTE.format(covered=covered, first=first, year=HOURS_PER_YEAR)
    recorder.append(build_defaulted([destination], note))
    log.warning(_WINDOW_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, covered, first, HOURS_PER_YEAR)


def _is_one_year(window: SeriesWindow) -> bool:
    return abs(window.covered_hours - HOURS_PER_YEAR) <= _WINDOW_TOLERANCE_HOURS
