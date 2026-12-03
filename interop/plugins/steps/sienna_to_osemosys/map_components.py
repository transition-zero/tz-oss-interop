"""One pipeline node that builds every canonical table of the written model.

Each group runs under a recorder of its own, so its decisions keep the name of the group
rather than the name of this node.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from interop.core.pipeline import State, TranslationStep
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.sienna_osemosys_translations import (
    build_calendar_hours,
    set_frame_parameters,
    set_units_table,
)
from interop.plugins.shared.sienna_osemosys_translations.repeated_keys import (
    drop_repeated_keys,
)
from interop.plugins.shared.sienna_osemosys_translations.unheld import report_unheld
from interop.plugins.steps.sienna_to_osemosys.map_buses import map_buses
from interop.plugins.steps.sienna_to_osemosys.map_calendar import map_calendar
from interop.plugins.steps.sienna_to_osemosys.map_conversions import map_conversions
from interop.plugins.steps.sienna_to_osemosys.map_demands import map_demands
from interop.plugins.steps.sienna_to_osemosys.map_generators import map_generators
from interop.plugins.steps.sienna_to_osemosys.map_lines import map_lines
from interop.plugins.steps.sienna_to_osemosys.map_policies import map_policies
from interop.plugins.steps.sienna_to_osemosys.map_reservoirs import map_reservoirs
from interop.plugins.steps.sienna_to_osemosys.map_storages import map_storages
from interop.plugins.steps.sienna_to_osemosys.map_trade import map_trade

_MAP_BUSES = "sienna_to_osemosys_map_buses"
_MAP_CALENDAR = "sienna_to_osemosys_map_calendar"
_MAP_DEMANDS = "sienna_to_osemosys_map_demands"
_MAP_GENERATORS = "sienna_to_osemosys_map_generators"
_MAP_STORAGES = "sienna_to_osemosys_map_storages"
_MAP_RESERVOIRS = "sienna_to_osemosys_map_reservoirs"
_MAP_LINES = "sienna_to_osemosys_map_lines"
_MAP_TRADE = "sienna_to_osemosys_map_trade"
_MAP_CONVERSIONS = "sienna_to_osemosys_map_conversions"
_MAP_POLICIES = "sienna_to_osemosys_map_policies"
_MAP_FRAME = "sienna_to_osemosys_map_frame"
_REPORT_UNHELD = "sienna_to_osemosys_report_unheld"
_DROP_REPEATED = "sienna_to_osemosys_drop_repeated_keys"


class SiennaToOsemosysMapComponents(TranslationStep):
    name: ClassVar[str] = "sienna_to_osemosys_map_components"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def __init__(self, recorder: ScopedRecorder) -> None:
        self._recorder = recorder

    def run(self, state: State, params: BaseModel | None) -> State:
        reader = state.extension_reader(self._recorder)
        self._map_frame(state)
        map_buses(state, self._build_recorder(_MAP_BUSES), reader)
        mapped = map_calendar(state, self._build_recorder(_MAP_CALENDAR), reader)
        hours = build_calendar_hours(state, mapped.calendar, self._build_recorder(_MAP_CALENDAR))
        map_demands(state, self._build_recorder(_MAP_DEMANDS), reader, hours, mapped.years)
        generators = map_generators(
            state, self._build_recorder(_MAP_GENERATORS), reader, hours, mapped.years
        )
        map_storages(state, self._build_recorder(_MAP_STORAGES), reader, mapped.years)
        map_reservoirs(state, self._build_recorder(_MAP_RESERVOIRS), generators, mapped.years)
        map_lines(state, self._build_recorder(_MAP_LINES), reader, hours, mapped.years)
        map_trade(state, self._build_recorder(_MAP_TRADE), reader, mapped.years)
        map_conversions(state, self._build_recorder(_MAP_CONVERSIONS), reader, mapped.years)
        map_policies(state, self._build_recorder(_MAP_POLICIES), reader, mapped.years)
        report_unheld(state, self._build_recorder(_REPORT_UNHELD))
        drop_repeated_keys(state, self._build_recorder(_DROP_REPEATED))
        return state

    def _map_frame(self, state: State) -> None:
        """The units of the written model, and the two parameters that those units fix."""
        recorder = self._build_recorder(_MAP_FRAME)
        set_units_table(state, recorder)
        set_frame_parameters(state, recorder)

    def _build_recorder(self, step: str) -> ScopedRecorder:
        return ScopedRecorder(self._recorder, step=step)
