"""The mappings file a PLEXOS user writes, in PLEXOS words.

The file holds two sections. `carriers` names each string of the model and the Sienna type
it becomes. `network` states the conventions of the model that the translator cannot read,
which is the unit and the base of an impedance today. Each section is its own schema,
because a run that derives the carrier file replaces the user's own file for that schema,
and a `network` section inside it would go without a word.

Each row names a string from the PLEXOS model and the Sienna type it becomes. The
`plexos_concept` field says where that string comes from, because a Fuel named "Solar" and a
category named "Solar" are two different things.

Reservoir hydro, pumped storage and a Battery take a carrier the translator writes rather
than one the model states, so `derive-plexos-sienna-mappings` supplies a row for each. A
`storage_kind` row here replaces one of those.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, ClassVar

from pydantic import BaseModel, ConfigDict, Discriminator, Field, Tag

from interop.core.user_mappings import UserMappings
from interop.plugins.shared.pypsa_constants import PyPSACarrier
from interop.plugins.shared.sienna_carrier_targets import (
    OTHER_TAG,
    PRIME_MOVER_TAG,
    THERMAL_TAG,
    CarrierTarget,
    PrimeMoverTarget,
    ThermalTarget,
    carrier_target_discriminator,
)
from interop.plugins.shared.sienna_constants import SiennaComponent, SiennaPrimeMovers

# The State table holding the user's own rows, before they become carrier mappings rows.
PLEXOS_MAPPINGS_TABLE = "plexos_carrier_mappings"


class PlexosMappingCol:
    """Field names of one PLEXOS mappings row, as the YAML spells them."""

    PLEXOS_CONCEPT = "plexos_concept"
    PLEXOS_NAME = "plexos_name"


class PlexosConcept(StrEnum):
    """Where a row's `plexos_name` comes from in the model."""

    FUEL = "fuel"
    CATEGORY = "category"
    STORAGE_KIND = "storage_kind"


class PlexosStorageKind(StrEnum):
    """A PLEXOS unit whose carrier the translator writes rather than reads."""

    RESERVOIR_HYDRO = "reservoir_hydro"
    PUMPED_STORAGE = "pumped_storage"
    BATTERY = "battery"


# The carrier plexos-to-pypsa gives each of those units, which is what the PyPSA to Sienna
# leg then looks up.
CARRIER_BY_STORAGE_KIND: dict[PlexosStorageKind, str] = {
    PlexosStorageKind.RESERVOIR_HYDRO: PyPSACarrier.HYDRO,
    PlexosStorageKind.PUMPED_STORAGE: PyPSACarrier.PHS,
    PlexosStorageKind.BATTERY: PyPSACarrier.BATTERY,
}


# What each PLEXOS unit with a translator-written carrier becomes in Sienna, unless the
# user's file states a storage_kind row of its own.
DEFAULT_TARGET_BY_STORAGE_KIND: dict[
    PlexosStorageKind, tuple[SiennaComponent, SiennaPrimeMovers]
] = {
    PlexosStorageKind.RESERVOIR_HYDRO: (SiennaComponent.HYDRO_TURBINE, SiennaPrimeMovers.HY),
    PlexosStorageKind.PUMPED_STORAGE: (
        SiennaComponent.ENERGY_RESERVOIR_STORAGE,
        SiennaPrimeMovers.PS,
    ),
    PlexosStorageKind.BATTERY: (SiennaComponent.ENERGY_RESERVOIR_STORAGE, SiennaPrimeMovers.BA),
}


class _PlexosSource(BaseModel):
    plexos_concept: PlexosConcept
    plexos_name: str


class PlexosThermalMapping(_PlexosSource, ThermalTarget):
    pass


class PlexosPrimeMoverMapping(_PlexosSource, PrimeMoverTarget):
    pass


class PlexosSkippedMapping(_PlexosSource, CarrierTarget):
    pass


PlexosCarrierMapping = Annotated[
    Annotated[PlexosThermalMapping, Tag(THERMAL_TAG)]
    | Annotated[PlexosPrimeMoverMapping, Tag(PRIME_MOVER_TAG)]
    | Annotated[PlexosSkippedMapping, Tag(OTHER_TAG)],
    Discriminator(carrier_target_discriminator),
]


class PlexosSiennaCarrierMappings(UserMappings):
    carriers: list[PlexosCarrierMapping] = []

    def model_post_init(self, __context: Any) -> None:
        self._reject_unknown_storage_kinds()
        self._reject_duplicate_names()

    def _reject_unknown_storage_kinds(self) -> None:
        kinds = {kind.value for kind in PlexosStorageKind}
        unknown = sorted(
            row.plexos_name
            for row in self.carriers
            if row.plexos_concept is PlexosConcept.STORAGE_KIND and row.plexos_name not in kinds
        )
        if unknown:
            raise ValueError(
                f"Unknown storage_kind entries: {', '.join(unknown)}. "
                f"Valid names: {', '.join(sorted(kinds))}"
            )

    def _reject_duplicate_names(self) -> None:
        seen: set[tuple[str, str]] = set()
        duplicated: set[str] = set()
        for row in self.carriers:
            key = (row.plexos_concept.value, row.plexos_name)
            if key in seen:
                duplicated.add(f"{key[0]} {key[1]}")
            seen.add(key)
        if duplicated:
            raise ValueError(
                f"Duplicate entries in the PLEXOS mappings file: {', '.join(sorted(duplicated))}"
            )


class PlexosImpedanceUnit(StrEnum):
    """How a PLEXOS model states Line and Transformer Resistance, Reactance and Susceptance."""

    PER_UNIT = "per_unit"
    OHM = "ohm"


# What PLEXOS itself declares: each of the three properties carries the unit "pu", on the
# MVA Base attribute of the Transmission class, whose own default is 100.
DEFAULT_IMPEDANCE_UNIT = PlexosImpedanceUnit.PER_UNIT
DEFAULT_IMPEDANCE_BASE_MVA = 100.0


class PlexosNetworkConvention(BaseModel):
    """How one PLEXOS model states the electrical values that have more than one convention.

    A PLEXOS model holds one Transmission object for each study and only the chosen Model
    says which one applies, so the translator reads the MVA Base attribute nowhere and the
    user states the base here.

    A key the model does not know is refused, because every field states a default and a
    key the reader drops would leave the default in place without a word.
    """

    model_config = ConfigDict(extra="forbid")

    impedance_unit: PlexosImpedanceUnit = DEFAULT_IMPEDANCE_UNIT
    impedance_base_mva: float = Field(default=DEFAULT_IMPEDANCE_BASE_MVA, gt=0.0)


class PlexosSiennaNetworkMappings(UserMappings):
    """The `network` section, which every field of defaults to the PLEXOS convention."""

    is_optional: ClassVar[bool] = True

    network: PlexosNetworkConvention = Field(default_factory=PlexosNetworkConvention)
