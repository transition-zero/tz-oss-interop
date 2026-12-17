"""PLEXOS Fuel -> PyPSA Carrier, as a sub-step of the composite mapping step."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from interop.core.pipeline import State, TranslationStep
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.plexos_carriers import build_fuel_emissions
from interop.plugins.shared.plexos_pypsa_translations._generator_lookups import build_lookups
from interop.plugins.shared.pypsa_carriers import write_carriers


class PlexosToPypsaMapCarriers(TranslationStep):
    """Writes one PyPSA carrier for each carrier the written components name."""

    name: ClassVar[str] = "plexos_to_pypsa_map_carriers"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def __init__(self, recorder: ScopedRecorder) -> None:
        self._recorder = recorder

    def run(self, state: State, params: BaseModel | None) -> State:
        write_carriers(state, build_fuel_emissions(build_lookups(state)), self._recorder)
        return state
