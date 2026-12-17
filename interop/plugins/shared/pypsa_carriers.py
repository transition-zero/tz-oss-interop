"""The PyPSA carriers table, which every leg that writes a PyPSA network builds the same way.

A PyPSA network holds one Carrier for each carrier its components name, and PyPSA reads
``n.carriers.co2_emissions`` to build a limit on the CO2 of a whole run. A network that holds
no Carrier row therefore takes no such limit, and ``n.statistics`` groups nothing by carrier.

Two legs reach PyPSA, and each states the emissions of a carrier from a source of its own:
the PLEXOS leg reads the Production Rate of the Fuel, and the Sienna leg reads the
``carrier`` records of the extensions sidecar, because Sienna holds no carrier object. Both
hand the numbers here, so one rule writes the rows and one rule states what a carrier with no
number behind it takes.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from interop.core.pipeline import State
from interop.core.reporting import EventRecorder
from interop.plugins.shared.constants import UNIT_TONNES_PER_MWH, Framework
from interop.plugins.shared.pypsa_constants import (
    CARRIERS_DESTINATION_SCHEMA,
    PYPSA_CARRIER_DEFAULTS,
    PyPSABusCol,
    PyPSACarrierCol,
    PyPSAComponent,
    PyPSADestinationTable,
    PyPSAGeneratorCol,
    PyPSAStorageUnitCol,
)
from interop.plugins.shared.pypsa_destination import append_destination_rows
from interop.ports.outbound.reporting import (
    DestinationField,
    EventKind,
    SourceField,
    TranslationEvent,
)

NO_CO2_EMISSIONS = float(PYPSA_CARRIER_DEFAULTS[PyPSACarrierCol.CO2_EMISSIONS])

_NO_FACTOR_NOTE = (
    "no fuel of the source model states an emission rate for this carrier, so the carrier "
    "emits nothing and no CO2 limit of the network counts its output"
)

# Which column of which destination table names a carrier. A PyPSA CO2 limit counts the output
# of a generator and of a storage unit alone, so a carrier that only a load or a link names
# takes no row and PyPSA gives it a bare Carrier of its own.
_CARRIER_COLUMNS: tuple[tuple[str, str], ...] = (
    (PyPSADestinationTable.BUSES, PyPSABusCol.CARRIER),
    (PyPSADestinationTable.GENERATORS, PyPSAGeneratorCol.CARRIER),
    (PyPSADestinationTable.STORAGE_UNITS, PyPSAStorageUnitCol.CARRIER),
)


@dataclass(frozen=True)
class CarrierEmissions:
    """What one carrier emits, and the source values the number came from."""

    co2_emissions: float
    derivation: str
    sources: list[SourceField] = field(default_factory=list)


def list_named_carriers(state: State) -> list[str]:
    """Every carrier the written buses, generators and storage units name, each once.

    The order follows the tables and the rows inside them, so one model writes one table
    whichever order the mappings ran in.
    """
    named: dict[str, None] = {}
    for table, column in _CARRIER_COLUMNS:
        written = state.destination_tables.get(table)
        if written is None or column not in written.columns:
            continue
        for carrier in written[column].drop_nulls().to_list():
            named.setdefault(carrier, None)
    return list(named)


def write_carriers(
    state: State, emissions: Mapping[str, CarrierEmissions], recorder: EventRecorder
) -> None:
    """Write one carriers row for each carrier the network names, and one event for each.

    A carrier that ``emissions`` states a number for takes that number; every other carrier
    takes the PyPSA default of no emissions and says so, because a carrier of a generator
    category stands for a technology and no fuel of the model sits behind it.
    """
    carriers = list_named_carriers(state)
    rows = []
    for carrier in carriers:
        stated = emissions.get(carrier)
        value = NO_CO2_EMISSIONS if stated is None else stated.co2_emissions
        rows.append({PyPSACarrierCol.NAME: carrier, PyPSACarrierCol.CO2_EMISSIONS: value})
        recorder.append(_build_event(carrier, stated, value))
    append_destination_rows(
        state, PyPSADestinationTable.CARRIERS, rows, CARRIERS_DESTINATION_SCHEMA
    )


def _build_event(carrier: str, stated: CarrierEmissions | None, value: float) -> TranslationEvent:
    """The event behind one carriers row: the rate the source stated, or the default."""
    destination = DestinationField(
        framework=Framework.PYPSA,
        component=PyPSAComponent.CARRIER,
        name=carrier,
        attribute=PyPSACarrierCol.CO2_EMISSIONS,
        value=value,
        unit=UNIT_TONNES_PER_MWH,
    )
    if stated is None:
        return TranslationEvent(
            kind=EventKind.TRANSLATOR_DEFAULT_APPLIED,
            destinations=[destination],
            note=_NO_FACTOR_NOTE,
        )
    return TranslationEvent(
        kind=EventKind.VALUE_DERIVED,
        sources=stated.sources,
        destinations=[destination],
        derivation=stated.derivation,
    )
