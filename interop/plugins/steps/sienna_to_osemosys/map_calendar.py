"""The OSeMOSYS calendar and the years of the model, from the sidecar and the series.

One timeslice covers one hour of one representative period. With no representative period the
leg invents one timeslice for each hour of the series, which is what gives a system from PLEXOS
or from PyPSA a calendar.

A calendar that states no season gives no storage level equation, so a system that holds a
storage takes the day structure of its own series: the season is the date of each snapshot,
the day type is 1 and the daily time bracket is the step of that date. A record that states a
season or a day type of its own keeps it. A system that holds no storage keeps the smaller
calendar, because the three sets multiply the rows of the written model and nothing else reads
them.

The leg reports the faults of the calendar that it writes, and not of the records, because the
day structure of the series replaces what a record states.
"""

from __future__ import annotations

from typing import NamedTuple

from interop.core.extensions import ExtensionReader, RepresentativePeriodExtension
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.sienna_osemosys_translations import (
    Calendar,
    build_calendar,
    build_day_calendar,
    build_model_years,
    find_series_window,
    is_storage_held,
    list_series_snapshots,
    list_usable_records,
    report_calendar_faults,
    report_slotless_timeslices,
    set_calendar_tables,
)
from interop.plugins.shared.sienna_osemosys_translations.series import SeriesWindow


class MappedCalendar(NamedTuple):
    """The calendar of the written model, and the years that the model holds."""

    calendar: Calendar
    years: list[int]


def map_calendar(
    state: State, recorder: ScopedRecorder, extensions: ExtensionReader
) -> MappedCalendar:
    """Write the calendar tables, and give back the calendar and the years of the model."""
    records = list_usable_records(
        extensions.read(RepresentativePeriodExtension).read_all(), recorder
    )
    window = find_series_window(state)
    years = build_model_years(extensions, records, window, recorder)
    calendar = _build_dispatch_calendar(state, records, window, recorder)
    set_calendar_tables(state, calendar, years, recorder)
    return MappedCalendar(calendar, years)


def _build_dispatch_calendar(
    state: State,
    records: list[RepresentativePeriodExtension],
    window: SeriesWindow | None,
    recorder: ScopedRecorder,
) -> Calendar:
    """The calendar, under the day structure of the series where a storage needs one.

    `build_day_calendar` keeps a calendar where a record states a season or a day type, so a
    set of records that states neither reaches the day structure of the series as an invented
    calendar does. Both reports read the calendar that comes back from it.
    """
    calendar = build_calendar(records, window, recorder)
    if not is_storage_held(state):
        return calendar
    dispatched = build_day_calendar(calendar, list_series_snapshots(state))
    report_slotless_timeslices(dispatched, recorder)
    report_calendar_faults(dispatched, recorder)
    return dispatched
