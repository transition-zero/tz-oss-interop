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

from collections.abc import Callable, Sequence
from typing import Any, NamedTuple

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
# The flag that a binary tag of the written model holds for a member that counts for nothing.
NO_MEMBERSHIP_FLAG = 0.0
# The range that the OSeMOSYS model file declares for a share, which it states as `>= 0 <= 1`.
SMALLEST_SHARE = 0.0
LARGEST_SHARE = 1.0
# Each parameter that the model file declares a share of that range, and no other number.
_SHARE_PARAMETERS: tuple[str, ...] = (PolicyParameter.RESERVE_MARGIN_TAG_TECHNOLOGY,)
# Each parameter that the OSeMOSYS model file declares binary, which holds 0 or 1 alone.
_BINARY_PARAMETERS: tuple[str, ...] = (
    PolicyParameter.RENEWABLE_TAG_TECHNOLOGY,
    PolicyParameter.RENEWABLE_TAG_FUEL,
    PolicyParameter.RESERVE_MARGIN_TAG_FUEL,
)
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
_BINARY_TAG_DERIVATION = (
    "1 for a coefficient above 0 and 0 for a coefficient below it, because the OSeMOSYS model "
    "file declares this tag binary and refuses another number, so the whole of a member that "
    "the record weights counts toward the policy"
)

_NO_PARAMETER_NOTE = (
    "OSeMOSYS holds no tag of this policy for a member of this class, so the member names "
    "nothing that a parameter of the written model keys"
)
_NO_REGION_NOTE = (
    "OSeMOSYS keys the tag of a member by the region of that member, and no parameter table of "
    "the written model states a region for it"
)
_UNHELD_REGION_NOTE = (
    "OSeMOSYS keys the tag of a region group by a region of the written model, and no bus of "
    "the system places a region of this name, so the row would add a region that nothing else "
    "of the model defines"
)
_BINARY_TAG_NOTE = (
    "the OSeMOSYS model file declares this tag binary and refuses another number, so the "
    "written model counts the whole of the member and the coefficient of the record reaches "
    "no parameter"
)
_SHARE_RANGE_NOTE = (
    "the record weights the member at {coefficient}, and the OSeMOSYS model file declares this "
    "tag a share of {smallest:g} to {largest:g} and refuses another number, so the member "
    "reaches no row of the written model"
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
    _report_binary_tags(kept, recorder)
    return [_build_value(by_name[row[POLICY_NAME]], row) for row in kept.iter_rows(named=True)]


def _report_binary_tags(members: pl.DataFrame, recorder: ScopedRecorder) -> None:
    """Each member whose coefficient a tag that the written model declares binary cannot hold."""
    flags = [MEMBERSHIP_FLAG, NO_MEMBERSHIP_FLAG]
    keep = (
        ~pl.col(MEMBER_PARAMETER).is_in(_BINARY_PARAMETERS)
        | pl.col(MEMBER_COEFFICIENT).is_null()
        | pl.col(MEMBER_COEFFICIENT).is_in(flags)
    )
    report = _build_report(
        "state a coefficient that a tag of the written model cannot hold", _BINARY_TAG_NOTE
    )
    report_not_mapped(members, keep, report, recorder)


def _report_members(members: pl.DataFrame, recorder: ScopedRecorder) -> pl.DataFrame:
    """Each member that reaches a row, of the three that keep a member out of the model."""
    kept = members
    for rule in _MEMBER_RULES:
        kept, _ = report_not_mapped(kept, rule.keep, rule.report, recorder)
    return kept


def _express_is_share_held() -> pl.Expr:
    """Whether the coefficient of the member sits in the range that its own tag declares."""
    stated = pl.col(MEMBER_COEFFICIENT)
    return (
        ~pl.col(MEMBER_PARAMETER).is_in(_SHARE_PARAMETERS)
        | stated.is_null()
        | ((stated >= SMALLEST_SHARE) & (stated <= LARGEST_SHARE))
    )


class _MemberRule(NamedTuple):
    """One reason that a member of a policy reaches no row, and what a report says."""

    keep: pl.Expr
    report: SkipReport


def _build_region_note(row: dict[str, Any]) -> str:
    """What `decisions.md` carries against a member that reaches no region of the model."""
    if row[MEMBER_CLASS] == REGION:
        return _UNHELD_REGION_NOTE
    return _NO_REGION_NOTE


def _build_share_note(row: dict[str, Any]) -> str:
    return _SHARE_RANGE_NOTE.format(
        coefficient=row[MEMBER_COEFFICIENT], smallest=SMALLEST_SHARE, largest=LARGEST_SHARE
    )


def _build_report(reason: str, note: str | Callable[[dict[str, Any]], str]) -> SkipReport:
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
    """The region that OSeMOSYS keys the parameter of this member by.

    A region that no bus of the system places is no region of the written model, and the
    derived set tables read every region that a parameter names, so such a member would put a
    region into the `REGION` set that nothing else defines.
    """
    if member.member_class == REGION:
        return member.name if member.name in places.regions else None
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
    """The coefficient of the member, the whole share, or the flag that a binary tag holds."""
    if row[MEMBER_CLASS] == REGION:
        return MEMBERSHIP_FLAG
    stated = row[MEMBER_COEFFICIENT]
    if stated is None:
        return WHOLE_SHARE
    if _is_binary_tag(row):
        return MEMBERSHIP_FLAG if float(stated) > 0 else NO_MEMBERSHIP_FLAG
    return float(stated)


# Each reason that a member of a policy reaches no row of the written model, in order.
_MEMBER_RULES: tuple[_MemberRule, ...] = (
    _MemberRule(
        pl.col(MEMBER_PARAMETER).is_not_null(),
        _build_report("name a member that no tag of the policy holds", _NO_PARAMETER_NOTE),
    ),
    _MemberRule(
        pl.col(MEMBER_REGION).is_not_null(),
        _build_report("name no region of the written model", _build_region_note),
    ),
    _MemberRule(
        _express_is_share_held(),
        _build_report(
            "state a weight that a share of the written model cannot hold", _build_share_note
        ),
    ),
)


def _is_binary_tag(row: dict[str, Any]) -> bool:
    """Whether the parameter of the member holds 0 or 1 alone, whatever the record states."""
    return row[MEMBER_PARAMETER] in _BINARY_PARAMETERS


def _choose_derivation(row: dict[str, Any]) -> str:
    if row[MEMBER_CLASS] == REGION:
        return _MEMBERSHIP_DERIVATION
    if row[MEMBER_COEFFICIENT] is None:
        return _WHOLE_SHARE_DERIVATION
    return _BINARY_TAG_DERIVATION if _is_binary_tag(row) else _TAG_DERIVATION
