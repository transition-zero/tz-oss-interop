"""The hour of the series that each OSeMOSYS timeslice covers.

This is the forward leg's reshape read the other way. There the hours of each representative
period follow each other from the first timestamp of that period, so a timeslice of a period
states the one hour that it covers. An invented timeslice states none, so it takes the hour at
its own position in the series. A system that states no series at all keeps its one invented
timeslice with no hour, so a load of a flat value still reaches a demand.

A row also states how many hours of the year its timeslice covers, which is the weight of its
period. The demand of one timeslice is the megawatts of its hour times that number.

A record can state an hour that the series does not hold. The demand and the capacity factor
of such a timeslice read the series at that hour and find nothing, so the leg reports every
timeslice whose hour no snapshot of the series states.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime
from itertools import zip_longest

import polars as pl

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import StagedTimeSeriesCol
from interop.plugins.shared.osemosys_canonical.constants import TIMESLICE
from interop.plugins.shared.sienna_osemosys_translations.calendar import Calendar, Timeslice
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_not_mapped,
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.series import list_series_snapshots
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

_RECORD_KIND = "representative_period"
_TIMESTAMP_FIELD = "first_timestamp"
_OFF_THE_SERIES_NOTE = (
    "no snapshot of the series states the hour that the timeslice {timeslice} covers, so the "
    "written model holds no demand and no capacity factor of that hour"
)
_OFF_THE_SERIES_WARNING = (
    "%s: the series states no snapshot at the hour of %d timeslice(s), so the written model "
    "holds no demand and no capacity factor of those hours: %s"
)

# How many hours of the year the timeslice of the row covers.
TIMESLICE_HOURS = "timeslice_hours"

CALENDAR_HOURS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    StagedTimeSeriesCol.SNAPSHOT: pl.Datetime("us"),
    TIMESLICE: pl.Utf8,
    TIMESLICE_HOURS: pl.Float64,
}


def build_calendar_hours(
    state: State, calendar: Calendar, recorder: ScopedRecorder
) -> pl.DataFrame:
    """One row for each hour of the model, with the timeslice that covers it."""
    snapshots = list_series_snapshots(state)
    stated = [timeslice for timeslice in calendar.timeslices if timeslice.timestamp is not None]
    if stated:
        _report_hours_off_the_series(stated, snapshots, recorder)
        return _build_table(stated, [timeslice.timestamp for timeslice in stated])
    return _build_table(list(calendar.timeslices), snapshots)


def _report_hours_off_the_series(
    stated: Sequence[Timeslice], snapshots: Sequence[datetime], recorder: ScopedRecorder
) -> None:
    """Each timeslice whose hour no snapshot of the series states, which reads no value."""
    held = set(snapshots)
    missing = [timeslice for timeslice in stated if timeslice.timestamp not in held]
    if not missing or not snapshots:
        return
    for timeslice in missing:
        source = build_sienna_source(
            _RECORD_KIND,
            timeslice.record or timeslice.name,
            _TIMESTAMP_FIELD,
            _build_hour(timeslice),
        )
        note = _OFF_THE_SERIES_NOTE.format(timeslice=timeslice.name)
        recorder.append(build_not_mapped([source], note))
    names = [timeslice.name for timeslice in missing]
    log.warning(_OFF_THE_SERIES_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _build_hour(timeslice: Timeslice) -> str | None:
    """The hour that the timeslice covers, which the record states as its first hour plus one."""
    return None if timeslice.timestamp is None else timeslice.timestamp.isoformat()


def _build_table(
    timeslices: Sequence[Timeslice], snapshots: Sequence[datetime | None]
) -> pl.DataFrame:
    """One row for each timeslice; a timeslice that the series holds no hour for states none."""
    rows = [
        {
            StagedTimeSeriesCol.SNAPSHOT: snapshot,
            TIMESLICE: timeslice.name,
            TIMESLICE_HOURS: timeslice.weight,
        }
        for timeslice, snapshot in zip_longest(timeslices, snapshots[: len(timeslices)])
    ]
    return pl.DataFrame(rows, schema=CALENDAR_HOURS_SCHEMA)
