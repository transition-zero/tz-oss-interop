"""The names of the technologies that move the energy of one OSeMOSYS storage.

A storage reaches OSeMOSYS as a member of `STORAGE`, which holds its energy, and as the
technologies that move that energy in and out of it. No Sienna field names those technologies,
so each one takes the name of its storage, an `_` and one word.
"""

from __future__ import annotations

from interop.plugins.shared.sienna_osemosys_translations.constants import MEMBER_NAME_SEPARATOR

# What a warning of the storage group counts, and what one of the reservoir group counts.
STORAGE_COUNTED_NOUN = "storage(s)"
RESERVOIR_COUNTED_NOUN = "reservoir(s)"

# The part that the name of an invented technology takes after the name of its storage.
CHARGE_NAME_PART = "charge"
DISCHARGE_NAME_PART = "discharge"
INFLOW_NAME_PART = "inflow"
# The storage link of such a technology: one unit of its activity moves one MWh of the energy.
WHOLE_LINK = 1.0


def build_charge_technology(storage: str) -> str:
    """The name of the technology that charges one storage."""
    return f"{storage}{MEMBER_NAME_SEPARATOR}{CHARGE_NAME_PART}"


def build_discharge_technology(storage: str) -> str:
    """The name of the technology that discharges one storage."""
    return f"{storage}{MEMBER_NAME_SEPARATOR}{DISCHARGE_NAME_PART}"


def build_inflow_technology(storage: str) -> str:
    """The name of the technology that puts the inflow of one reservoir into its storage."""
    return f"{storage}{MEMBER_NAME_SEPARATOR}{INFLOW_NAME_PART}"
