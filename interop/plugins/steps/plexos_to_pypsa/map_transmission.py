"""PLEXOS Line -> PyPSA Line or Link, as a sub-step of the composite mapping step."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from interop.core.pipeline import State, TranslationStep
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.plexos_pypsa_translations import map_transmission
from interop.plugins.shared.plexos_user_mappings import PlexosNetworkMappings


class PlexosToPypsaMapTransmission(TranslationStep):
    """Writes the PyPSA lines and links tables from the staged PLEXOS Lines."""

    name: ClassVar[str] = "plexos_to_pypsa_map_transmission"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def __init__(self, recorder: ScopedRecorder, network: PlexosNetworkMappings) -> None:
        self._recorder = recorder
        self._network = network.network

    def run(self, state: State, params: BaseModel | None) -> State:
        map_transmission(state, self._recorder, self._network)
        return state
