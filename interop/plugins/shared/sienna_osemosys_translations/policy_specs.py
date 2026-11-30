"""The kinds of policy that OSeMOSYS holds, and where the written model already holds a name.

A `PolicySpec` states one kind of policy: the key that OSeMOSYS holds it under, the parameter
of a limit of one year, the parameter of a limit of the whole model period, the parameter that
the forward leg took off an emission limit, and the two tag parameters that hold the members.

A `PolicyRow` is one record that the leg placed: the policy that the record states and the
region or the region group that OSeMOSYS keys it by. A `PolicyPlaces` states what the written
model already holds, which the leg reads a region off.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NamedTuple

from interop.core.extensions import ConstraintExtension, ConstraintSense, ExtensionKind
from interop.plugins.shared.constants import EXTENSIONS_PREFIX, UNIT_PER_UNIT, UNIT_TONNES
from interop.plugins.shared.osemosys_canonical.constants import (
    POLLUTANT,
    REGION,
    REGION_GROUP,
)
from interop.plugins.shared.osemosys_sienna_constants import (
    EmissionParameter,
    PolicyParameter,
    PolicyType,
)
from interop.plugins.shared.sienna_osemosys_translations.buses import BusMembers
from interop.plugins.shared.sienna_osemosys_translations.events import build_sienna_source
from interop.plugins.shared.sienna_osemosys_translations.written_values import StatedField
from interop.ports.outbound.reporting import SourceField


class PolicySpec(NamedTuple):
    """One kind of policy, and the OSeMOSYS parameters that hold it.

    `horizon` is the parameter of a limit over the whole model period, which only an emission
    limit of one region has. `exogenous` is the parameter that the forward leg took off the
    limit. `technology_tag` and `fuel_tag` hold the members that the policy weights.
    """

    policy: PolicyType
    sense: ConstraintSense
    key_column: str
    unit: str
    yearly: str
    horizon: str | None = None
    exogenous: str | None = None
    technology_tag: str | None = None
    fuel_tag: str | None = None

    @property
    def is_grouped(self) -> bool:
        """Whether OSeMOSYS keys this policy by a region group rather than by one region."""
        return self.key_column == REGION_GROUP

    @property
    def wants_pollutant(self) -> bool:
        """Whether OSeMOSYS keys this policy by a pollutant as well as by its region."""
        return self.exogenous is not None


POLICY_SPECS: tuple[PolicySpec, ...] = (
    PolicySpec(
        policy=PolicyType.EMISSION_LIMIT,
        sense=ConstraintSense.AT_MOST,
        key_column=REGION,
        unit=UNIT_TONNES,
        yearly=EmissionParameter.ANNUAL_EMISSION_LIMIT,
        horizon=EmissionParameter.MODEL_PERIOD_EMISSION_LIMIT,
        exogenous=EmissionParameter.ANNUAL_EXOGENOUS_EMISSION,
    ),
    PolicySpec(
        policy=PolicyType.EMISSION_LIMIT,
        sense=ConstraintSense.AT_MOST,
        key_column=REGION_GROUP,
        unit=UNIT_TONNES,
        yearly=PolicyParameter.REGION_GROUP_EMISSION_LIMIT,
        exogenous=PolicyParameter.REGION_GROUP_EXOGENOUS_EMISSION,
    ),
    PolicySpec(
        policy=PolicyType.RENEWABLE_SHARE,
        sense=ConstraintSense.AT_LEAST,
        key_column=REGION,
        unit=UNIT_PER_UNIT,
        yearly=PolicyParameter.GENERATION_FRACTION,
        technology_tag=PolicyParameter.RENEWABLE_TAG_TECHNOLOGY,
        fuel_tag=PolicyParameter.RENEWABLE_TAG_FUEL,
    ),
    PolicySpec(
        policy=PolicyType.RENEWABLE_SHARE,
        sense=ConstraintSense.AT_LEAST,
        key_column=REGION_GROUP,
        unit=UNIT_PER_UNIT,
        yearly=PolicyParameter.REGION_GROUP_GENERATION_FRACTION,
        technology_tag=PolicyParameter.RENEWABLE_TAG_TECHNOLOGY,
        fuel_tag=PolicyParameter.RENEWABLE_TAG_FUEL,
    ),
    PolicySpec(
        policy=PolicyType.RESERVE_MARGIN,
        sense=ConstraintSense.AT_LEAST,
        key_column=REGION,
        unit=UNIT_PER_UNIT,
        yearly=PolicyParameter.RESERVE_MARGIN,
        technology_tag=PolicyParameter.RESERVE_MARGIN_TAG_TECHNOLOGY,
        fuel_tag=PolicyParameter.RESERVE_MARGIN_TAG_FUEL,
    ),
)


class PolicyPlaces(NamedTuple):
    """What the written model already holds: its regions, its technologies and its buses."""

    regions: Sequence[str]
    # The regions of each technology name; a name of two regions places no member.
    technologies: Mapping[str, frozenset[str]]

    def find_technology_region(self, name: str) -> str | None:
        """The one region that a technology name balances in, or None where it has two."""
        found = self.technologies.get(name, frozenset())
        return next(iter(found)) if len(found) == 1 else None

    buses: Mapping[str, BusMembers]  # the region and the fuel of each bus, by bus


class PolicyRow(NamedTuple):
    """One policy of the written model, and the `constraint` record that states it."""

    name: str
    spec: PolicySpec
    key: str
    record: ConstraintExtension

    @property
    def limit_keys(self) -> dict[str, str]:
        """The key columns of a limit of this policy, other than the year."""
        keys = {self.spec.key_column: self.key}
        if self.spec.wants_pollutant:
            keys[POLLUTANT] = str(self.record.carrier_attribute)
        return keys

    def build_source(self, stated: StatedField) -> SourceField:
        """The record field of this policy that an event names."""
        return build_sienna_source(
            ExtensionKind.CONSTRAINT.value,
            self.name,
            f"{EXTENSIONS_PREFIX}{stated.attribute}",
            value=stated.value,
            unit=stated.unit or None,
        )
