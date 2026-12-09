"""PLEXOS Line -> a Sienna Line, transformer or TwoTerminalGenericHVDCLine, as a sub-step."""

from __future__ import annotations

from typing import ClassVar

import polars as pl
from pydantic import BaseModel

from interop.core.extensions import ExtensionKind, append_extensions
from interop.core.pipeline import State, TranslationStep
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.plexos_sienna_translations import map_transmission
from interop.plugins.shared.plexos_sienna_user_mappings import PlexosSiennaNetworkMappings
from interop.plugins.shared.sienna_constants import (
    HVDC_DESTINATION_SCHEMA,
    LINES_DESTINATION_SCHEMA,
    TRANSFORMER_CIRCUITS_DESTINATION_SCHEMA,
    TWO_WINDING_TRANSFORMERS_DESTINATION_SCHEMA,
    SiennaComponent,
)


class PlexosToSiennaMapTransmission(TranslationStep):
    """Writes the Sienna branch each PLEXOS Line becomes, by what the Line states."""

    name: ClassVar[str] = "plexos_to_sienna_map_transmission"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def __init__(self, recorder: ScopedRecorder, network: PlexosSiennaNetworkMappings) -> None:
        self._recorder = recorder
        self._network = network.network

    def run(self, state: State, params: BaseModel | None) -> State:
        translated = map_transmission(state, self._recorder, self._network)
        if translated.lines:
            state.destination_tables[SiennaComponent.LINE] = pl.DataFrame(
                translated.lines, schema=LINES_DESTINATION_SCHEMA
            )
        if translated.links:
            state.destination_tables[SiennaComponent.TWO_TERMINAL_GENERIC_HVDC_LINE] = pl.DataFrame(
                translated.links, schema=HVDC_DESTINATION_SCHEMA
            )
        if translated.circuits:
            state.destination_tables[SiennaComponent.TRANSFORMER_CIRCUIT] = pl.DataFrame(
                translated.circuits, schema=TRANSFORMER_CIRCUITS_DESTINATION_SCHEMA
            )
            state.destination_tables[SiennaComponent.TWO_WINDING_TRANSFORMER] = pl.DataFrame(
                translated.transformers, schema=TWO_WINDING_TRANSFORMERS_DESTINATION_SCHEMA
            )
        append_extensions(
            state.destination_extensions, ExtensionKind.LINE, translated.line_extensions
        )
        append_extensions(
            state.destination_extensions,
            ExtensionKind.CONTROLLABLE_LINE,
            translated.link_extensions,
        )
        append_extensions(
            state.destination_extensions,
            ExtensionKind.TRANSFORMER,
            translated.transformer_extensions,
        )
        if translated.line_series is not None:
            state.destination_extension_series[ExtensionKind.LINE] = translated.line_series
        return state
