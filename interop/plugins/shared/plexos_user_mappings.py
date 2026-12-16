"""The `network` section of the mappings file a PLEXOS user writes, in PLEXOS words.

The section states the conventions of the model that the translator cannot read, which is
the unit and the base of an impedance today. It describes the PLEXOS model alone, so every
PLEXOS leg reads it, and it names no destination framework.

`plexos_sienna_user_mappings` holds the `carriers` section of the same file.
"""

from __future__ import annotations

from enum import StrEnum
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

from interop.core.user_mappings import UserMappings
from interop.plugins.shared.constants import UNIT_OHM, UNIT_PER_UNIT, UNIT_SIEMENS
from interop.plugins.shared.plexos_constants import PlexosProperty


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
    impedance_base_mva: float = Field(
        default=DEFAULT_IMPEDANCE_BASE_MVA, gt=0.0, allow_inf_nan=False
    )


class PlexosNetworkMappings(UserMappings):
    """The `network` section, where each field defaults to the PLEXOS convention."""

    is_optional: ClassVar[bool] = True

    network: PlexosNetworkConvention = Field(default_factory=PlexosNetworkConvention)


def build_impedance_unit(network: PlexosNetworkConvention) -> str:
    """The unit the model states a Resistance or a Reactance in."""
    if network.impedance_unit is PlexosImpedanceUnit.PER_UNIT:
        return UNIT_PER_UNIT
    return UNIT_OHM


def build_property_unit(plexos_property: str, network: PlexosNetworkConvention) -> str:
    """The unit the model states one impedance property in.

    A Susceptance is an admittance, so a model that states its impedance in ohms states its
    Susceptance in siemens.
    """
    if plexos_property == PlexosProperty.SUSCEPTANCE:
        if network.impedance_unit is PlexosImpedanceUnit.PER_UNIT:
            return UNIT_PER_UNIT
        return UNIT_SIEMENS
    return build_impedance_unit(network)
