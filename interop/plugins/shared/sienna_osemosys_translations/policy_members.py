"""The members of a Sienna `constraint` record -> the memberships and the tags of OSeMOSYS.

A record names what its weighted sum counts, and OSeMOSYS holds each kind of member in a
parameter of its own:

- a region of a region group reaches `RegionGroupTagRegion`, which states the membership of
  one year as a flag;
- a technology or a fuel that a renewable target or a reserve margin weights reaches the tag
  of that policy;
- a technology that an emission limit names reaches no parameter, because OSeMOSYS holds an
  emission limit over the whole region and not over the technologies that the record names.

A tag is keyed by the region of its member. So a member of a policy of one region takes the
region of that policy, a fuel member of a region group takes the region of its bus, and a
technology member of a region group takes the region that a parameter table of the written
model already states for it.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import polars as pl

from interop.core.extensions import ConstraintMember, ExtensionKind
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import EXTENSIONS_PREFIX, UNIT_PER_UNIT, Framework
from interop.plugins.shared.osemosys_canonical.constants import (
    FUEL,
    REGION,
    REGION_GROUP,
    TECHNOLOGY,
)
from interop.plugins.shared.osemosys_sienna_constants import PolicyParameter
from interop.plugins.shared.sienna_osemosys_translations.buses import build_record_bus
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    MEMBERSHIP_FLAG,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.policy_specs import (
    PolicyPlaces,
    PolicyRow,
)
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    StatedField,
    WrittenValue,
)
from interop.plugins.shared.translation_runner import SkipReport, report_not_mapped

# The record that names the member, the member itself, and what the leg reads off it.
POLICY_NAME = "policy_name"
MEMBER = "member"
MEMBER_CLASS = "member_class"
MEMBER_PARAMETER = "member_parameter"
MEMBER_REGION = "member_region"
MEMBER_KEY = "member_key"
MEMBER_COEFFICIENT = "member_coefficient"

# The field of the record that holds the members, which an event names.
MEMBERS_FIELD = "members"
# The share that a member the record does not weight counts under.
WHOLE_SHARE = 1.0
# What a warning of the members counts.
MEMBER_COUNTED_NOUN = "constraint member(s)"

MEMBERS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    POLICY_NAME: pl.Utf8,
    MEMBER: pl.Utf8,
    MEMBER_CLASS: pl.Utf8,
    MEMBER_PARAMETER: pl.Utf8,
    MEMBER_REGION: pl.Utf8,
    MEMBER_KEY: pl.Utf8,
    MEMBER_COEFFICIENT: pl.Float64,
}

_MEMBERSHIP_DERIVATION = (
    "1, because the record names the region as a member of the region group and OSeMOSYS states "
    "the membership of one year as a flag"
)
_TAG_DERIVATION = (
    "the coefficient that the record weights the member by, which OSeMOSYS holds as the tag of "
    "the member in each year of the model"
)
_WHOLE_SHARE_DERIVATION = (
    "1, because the record names the member without weighting it, so the whole of the member "
    "counts toward the policy"
)

_NO_PARAMETER_NOTE = (
    "OSeMOSYS holds no tag of this policy for a member of this class, so the member names "
    "nothing that a parameter of the written model keys"
)
_NO_REGION_NOTE = (
    "OSeMOSYS keys the tag of a member by the region of that member, and no parameter table of "
    "the written model states a region for it"
)


def build_member_values(
    policies: Sequence[PolicyRow], places: PolicyPlaces, recorder: ScopedRecorder
) -> list[WrittenValue]:
    """The membership and the tag of each member that a parameter of the written model holds."""
    by_name = {policy.name: policy for policy in policies}
    rows = [
        _build_row(policy, member, places)
        for policy in policies
        for member in policy.record.members
    ]
    kept = _report_members(pl.DataFrame(rows, schema=MEMBERS_SCHEMA), recorder)
    return [_build_value(by_name[row[POLICY_NAME]], row) for row in kept.iter_rows(named=True)]


def _report_members(members: pl.DataFrame, recorder: ScopedRecorder) -> pl.DataFrame:
    """Each member that no parameter holds, and each member that no region places."""
    held, _ = report_not_mapped(
        members,
        pl.col(MEMBER_PARAMETER).is_not_null(),
        _build_report("name a member that no tag of the policy holds", _NO_PARAMETER_NOTE),
        recorder,
    )
    placed, _ = report_not_mapped(
        held,
        pl.col(MEMBER_REGION).is_not_null(),
        _build_report("name no region of the written model", _NO_REGION_NOTE),
        recorder,
    )
    return placed


def _build_report(reason: str, note: str) -> SkipReport:
    return SkipReport(
        pipeline=SIENNA_TO_OSEMOSYS_PIPELINE,
        framework=Framework.SIENNA,
        component=ExtensionKind.CONSTRAINT.value,
        name_col=POLICY_NAME,
        reason=reason,
        counted_noun=MEMBER_COUNTED_NOUN,
        note=note,
        attribute_col=MEMBER,
        attribute_name=f"{EXTENSIONS_PREFIX}{MEMBERS_FIELD}",
    )


# --- what the leg reads off one member ------------------------------------------


def _build_row(policy: PolicyRow, member: ConstraintMember, places: PolicyPlaces) -> dict[str, Any]:
    return {
        POLICY_NAME: policy.name,
        MEMBER: member.name,
        MEMBER_CLASS: member.member_class,
        MEMBER_PARAMETER: _find_parameter(policy, member),
        MEMBER_REGION: _find_region(policy, member, places),
        MEMBER_KEY: _build_key(member, places),
        MEMBER_COEFFICIENT: member.coefficient,
    }


# The classes of member that OSeMOSYS keys a tag of a policy by.
_MEMBER_CLASSES: tuple[str, ...] = (REGION, FUEL, TECHNOLOGY)


def _find_parameter(policy: PolicyRow, member: ConstraintMember) -> str | None:
    """The parameter that holds this member, or None where OSeMOSYS holds none.

    A class that is not one of `_MEMBER_CLASSES` keys no column of the written model, so the
    member reaches no parameter and the leg reports it.
    """
    if member.member_class not in _MEMBER_CLASSES:
        return None
    if member.member_class == REGION:
        return PolicyParameter.REGION_GROUP_TAG_REGION if policy.spec.is_grouped else None
    if member.member_class == FUEL:
        return policy.spec.fuel_tag
    return policy.spec.technology_tag


def _find_region(policy: PolicyRow, member: ConstraintMember, places: PolicyPlaces) -> str | None:
    """The region that OSeMOSYS keys the parameter of this member by."""
    if member.member_class == REGION:
        return member.name
    if not policy.spec.is_grouped:
        return policy.key
    if member.member_class == FUEL:
        region = build_record_bus(member.name, places.buses).region
        return region if region in places.regions else None
    return places.find_technology_region(member.name)


def _build_key(member: ConstraintMember, places: PolicyPlaces) -> str:
    """The set member that the parameter keys by, which a fuel states as the name of its bus."""
    if member.member_class == FUEL:
        return build_record_bus(member.name, places.buses).fuel
    return member.name


# --- the value of one member ----------------------------------------------------


def _build_value(policy: PolicyRow, row: dict[str, Any]) -> WrittenValue:
    stated = StatedField(f"{MEMBERS_FIELD}.{row[MEMBER]}", row[MEMBER_COEFFICIENT], UNIT_PER_UNIT)
    return WrittenValue(
        row[MEMBER_PARAMETER],
        _build_keys(policy, row),
        _build_share(row),
        UNIT_PER_UNIT,
        policy.build_source(stated),
        _choose_derivation(row),
    )


def _build_keys(policy: PolicyRow, row: dict[str, Any]) -> dict[str, str]:
    """The key columns of the parameter that holds one member, other than the year."""
    if row[MEMBER_CLASS] == REGION:
        return {REGION_GROUP: policy.key, REGION: row[MEMBER_KEY]}
    return {REGION: row[MEMBER_REGION], row[MEMBER_CLASS]: row[MEMBER_KEY]}


def _build_share(row: dict[str, Any]) -> float:
    """The coefficient of the member, or the whole share where the record states none."""
    if row[MEMBER_CLASS] == REGION:
        return MEMBERSHIP_FLAG
    stated = row[MEMBER_COEFFICIENT]
    return WHOLE_SHARE if stated is None else float(stated)


def _choose_derivation(row: dict[str, Any]) -> str:
    if row[MEMBER_CLASS] == REGION:
        return _MEMBERSHIP_DERIVATION
    return _WHOLE_SHARE_DERIVATION if row[MEMBER_COEFFICIENT] is None else _TAG_DERIVATION
