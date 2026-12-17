"""PLEXOS Fuel -> the carrier records of the extensions sidecar, as a sub-step."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from interop.core.pipeline import State, TranslationStep
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.plexos_carriers import build_fuel_emissions, map_fuel_emissions
from interop.plugins.shared.plexos_pypsa_translations._generator_lookups import build_lookups


class PlexosToSiennaMapCarriers(TranslationStep):
    """Carries what each Fuel emits to the sidecar, because Sienna holds no carrier."""

    name: ClassVar[str] = "plexos_to_sienna_map_carriers"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def __init__(self, recorder: ScopedRecorder) -> None:
        self._recorder = recorder

    def run(self, state: State, params: BaseModel | None) -> State:
        map_fuel_emissions(state, build_fuel_emissions(build_lookups(state)), self._recorder)
        return state
