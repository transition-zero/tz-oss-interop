"""What each PLEXOS Fuel emits, in the unit a PyPSA Carrier states.

PLEXOS states the emissions of a fuel as a Production Rate, in kg of the Emission for each GJ
of the fuel, and the rate sits against the Fuel. PyPSA states ``Carrier.co2_emissions`` in t
of CO2 for each MWh of the fuel. Both PLEXOS legs read the same rate: the direct leg writes
the carriers table itself, and the leg into Sienna carries the number in the extensions
sidecar, because Sienna holds no carrier object.

A model prices that Emission into the marginal cost of a generator that burns the fuel
(``_generator_derivation.CarbonTerm``), so the rate a fuel states is the rate of the carbon
the fuel releases here too, whatever the model named the Emission object.
"""

from __future__ import annotations

from collections.abc import Mapping

from interop.core.extensions import (
    CarrierExtension,
    ExtensionKind,
    append_extensions,
)
from interop.core.pipeline import State
from interop.core.reporting import EventRecorder
from interop.plugins.shared.constants import (
    UNIT_KG_PER_GJ,
    UNIT_TONNES_PER_MWH,
    Framework,
    require_extension_attribute,
)
from interop.plugins.shared.plexos_constants import PlexosClass, PlexosProperty
from interop.plugins.shared.plexos_pypsa_translations._generator_lookups import Lookups
from interop.plugins.shared.plexos_units import convert_kg_per_gj_to_tonnes_per_mwh
from interop.plugins.shared.pypsa_carriers import CarrierEmissions
from interop.ports.outbound.reporting import (
    DestinationField,
    EventKind,
    SourceField,
    TranslationEvent,
)

CO2_EMISSIONS_ATTRIBUTE = require_extension_attribute(CarrierExtension, "co2_emissions")

EMISSION_DERIVATION = (
    "production rate x 3.6 GJ/MWh / 1000 kg per tonne, which is tonnes of CO2 for each MWh "
    "of the fuel"
)


def build_fuel_emissions(lookups: Lookups) -> dict[str, CarrierEmissions]:
    """What each Fuel that states a Production Rate emits, keyed by the carrier it names.

    A Fuel is a carrier of the network by its own name, so the key is the Fuel name. A Fuel
    that states no Production Rate is absent, and the carrier then takes the default.
    """
    emissions = {}
    for fuel, properties in lookups.fuel_props.items():
        rate = properties.get(PlexosProperty.PRODUCTION_RATE)
        if rate is not None:
            emissions[fuel] = _build_emissions(rate, lookups.fuel_to_emission.get(fuel), fuel)
    return emissions


def _build_emissions(rate: float, emission: str | None, fuel: str) -> CarrierEmissions:
    """The emissions of one Fuel, beside the rate the model stated it with.

    PLEXOS states the rate as a property of the Emission against the Fuel, so the event names
    the Emission that holds it, and the Fuel alone where the model relates no Emission.
    """
    return CarrierEmissions(
        co2_emissions=convert_kg_per_gj_to_tonnes_per_mwh(rate),
        derivation=EMISSION_DERIVATION,
        sources=[
            SourceField(
                framework=Framework.PLEXOS,
                component=PlexosClass.FUEL if emission is None else PlexosClass.EMISSION,
                name=fuel if emission is None else emission,
                attribute=PlexosProperty.PRODUCTION_RATE,
                value=rate,
                unit=UNIT_KG_PER_GJ,
            )
        ],
    )


def map_fuel_emissions(
    state: State, emissions: Mapping[str, CarrierEmissions], recorder: EventRecorder
) -> None:
    """Carry what each Fuel emits to the destination sidecar, and record one event for each.

    Sienna holds no carrier object, so the number travels as a ``carrier`` record and the hop
    into PyPSA reads it back. A carrier the model states no rate for takes no record, and the
    PyPSA hop then gives it the default of no emissions.
    """
    records = []
    for carrier, stated in emissions.items():
        records.append(CarrierExtension(name=carrier, co2_emissions=stated.co2_emissions))
        recorder.append(_build_relay_event(carrier, stated))
    append_extensions(state.destination_extensions, ExtensionKind.CARRIER, records)


def _build_relay_event(carrier: str, stated: CarrierEmissions) -> TranslationEvent:
    """The event behind one sidecar carrier record: the rate, in the unit PyPSA states."""
    return TranslationEvent(
        kind=EventKind.VALUE_DERIVED,
        sources=stated.sources,
        destinations=[
            DestinationField(
                framework=Framework.SIENNA,
                component=ExtensionKind.CARRIER,
                name=carrier,
                attribute=CO2_EMISSIONS_ATTRIBUTE,
                value=stated.co2_emissions,
                unit=UNIT_TONNES_PER_MWH,
            )
        ],
        derivation=stated.derivation,
    )
