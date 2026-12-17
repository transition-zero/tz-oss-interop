"""The carrier records of the sidecar -> PyPSA Carrier, as a sub-step."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from interop.core.extensions import CarrierExtension, ExtensionKind, ExtensionReader
from interop.core.pipeline import State, TranslationStep
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import (
    UNIT_TONNES_PER_MWH,
    Framework,
    require_extension_attribute,
)
from interop.plugins.shared.pypsa_carriers import CarrierEmissions, write_carriers
from interop.ports.outbound.reporting import SourceField

_CO2_EMISSIONS_ATTRIBUTE = require_extension_attribute(CarrierExtension, "co2_emissions")
_DERIVATION = f"{_CO2_EMISSIONS_ATTRIBUTE} (PyPSA round-trip)"


class SiennaToPypsaMapCarriers(TranslationStep):
    """Writes one PyPSA carrier for each carrier the written components name."""

    name: ClassVar[str] = "sienna_to_pypsa_map_carriers"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def __init__(self, recorder: ScopedRecorder, extensions: ExtensionReader) -> None:
        self._recorder = recorder
        self._extensions = extensions

    def run(self, state: State, params: BaseModel | None) -> State:
        write_carriers(state, self._build_emissions(), self._recorder)
        return state

    def _build_emissions(self) -> dict[str, CarrierEmissions]:
        """What each carrier record of the sidecar states, keyed by the carrier it names."""
        emissions = {}
        for record in self._extensions.read(CarrierExtension).read_all():
            if record.co2_emissions is not None:
                emissions[record.name] = _build_stated_emissions(record.name, record.co2_emissions)
        return emissions


def _build_stated_emissions(carrier: str, rate: float) -> CarrierEmissions:
    """One carrier's emissions, beside the sidecar field that stated them."""
    return CarrierEmissions(
        co2_emissions=rate,
        derivation=_DERIVATION,
        sources=[
            SourceField(
                framework=Framework.SIENNA,
                component=ExtensionKind.CARRIER,
                name=carrier,
                attribute=_CO2_EMISSIONS_ATTRIBUTE,
                value=rate,
                unit=UNIT_TONNES_PER_MWH,
            )
        ],
    )
