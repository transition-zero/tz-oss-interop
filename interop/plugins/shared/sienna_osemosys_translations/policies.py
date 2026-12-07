"""Sienna `constraint` record -> one OSeMOSYS limit, target or margin.

An operations system has no emission limit, no renewable target and no reserve margin, so the
forward leg wrote each one as a `constraint` record of the sidecar. The `type` of the record
names the policy, its `limits` hold one right-hand side for each span, and its `members` name
what the weighted sum counts.

A record whose members name regions is a policy of a region group, which OSeMOSYS keys by
`REGIONGROUP`. Every other record is a policy of one region. The leg reads the region of an
emission limit from its technology members, from its name and from the one region of a model
that holds one, in that order, because the forward leg named such a record after its region
only where two regions held a limit on that pollutant.

`policy_specs.py` holds the kinds of policy and the shapes around them, and
`policy_members.py` turns the members into the memberships of a region group and the tag rows
of a renewable target and of a reserve margin.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

import polars as pl

from interop.core.extensions import (
    ConstraintExtension,
    ConstraintLimit,
    ConstraintPeriod,
    ExtensionKind,
    ExtensionLookup,
)
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import EXTENSIONS_PREFIX, Framework
from interop.plugins.shared.osemosys_canonical.constants import REGION, TECHNOLOGY
from interop.plugins.shared.osemosys_canonical.schema import load_canonical_schema
from interop.plugins.shared.sienna_osemosys_translations.buses import (
    build_bus_members_by_name,
    find_bus_members,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    NAME_SEPARATOR,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.destination import (
    list_destination_parameter_tables,
)
from interop.plugins.shared.sienna_osemosys_translations.policy_members import (
    build_member_values,
)
from interop.plugins.shared.sienna_osemosys_translations.policy_specs import (
    POLICY_SPECS,
    PolicyPlaces,
    PolicyRow,
    PolicySpec,
)
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    NO_UNIT,
    AbsentValue,
    StatedField,
    WrittenValue,
    WrittenValues,
)
from interop.plugins.shared.translation_runner import (
    SkipReport,
    SkipRule,
    drop_skipped,
    report_not_mapped,
)

# The name of the record, and what the leg reads off it before it keeps the record.
POLICY_NAME = "policy_name"
HAS_POLICY = "has_policy"
HAS_POLLUTANT = "has_pollutant"
HAS_SENSE = "has_sense"
HAS_KEY = "has_key"
# The span of one limit, the parameter that holds it, and the value and the year that it states.
SPAN = "span"
LIMIT_PARAMETER = "limit_parameter"
LIMIT_INDEX = "limit_index"
LIMIT_VALUE = "limit_value"

# The record fields that a policy comes from.
POLICY_MAPPED_FIELDS = ("type", "carrier_attribute", "sense", "limits", "members")

# The field of the record that holds the right-hand sides, which an event names.
LIMITS_FIELD = "limits"
# What a warning of the policy group counts.
POLICY_COUNTED_NOUN = "constraint record(s)"
LIMIT_COUNTED_NOUN = "constraint limit(s)"

POLICIES_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    POLICY_NAME: pl.Utf8,
    HAS_POLICY: pl.Boolean,
    HAS_POLLUTANT: pl.Boolean,
    HAS_SENSE: pl.Boolean,
    HAS_KEY: pl.Boolean,
}

LIMITS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    POLICY_NAME: pl.Utf8,
    SPAN: pl.Utf8,
    LIMIT_PARAMETER: pl.Utf8,
    LIMIT_INDEX: pl.Int64,
    LIMIT_VALUE: pl.Float64,
}

_LIMIT_DERIVATION = "the right-hand side of the constraint record, for the span that it names"
_EXOGENOUS_NOTE = (
    "the forward leg merged {parameter} into the limit as one number, so no Sienna field states "
    "the exogenous emission on its own and the written model takes the default of 0"
)

_NO_POLICY_NOTE = (
    "OSeMOSYS holds an emission limit, a renewable target and a reserve margin, and the type of "
    "the record names none of them"
)
_NO_POLLUTANT_NOTE = (
    "OSeMOSYS keys an emission limit by its pollutant, and the record names no "
    "carrier_attribute to key the limit by"
)
_WRONG_SENSE_NOTE = (
    "OSeMOSYS holds the sum of this policy one way only, and the record holds its sum the other "
    "way, so no parameter can hold the record"
)
_NO_KEY_NOTE = (
    "OSeMOSYS keys this policy by one region or by one region group, and neither the members of "
    "the record nor its name state one"
)
_NO_SPAN_NOTE = (
    "OSeMOSYS holds a limit of one year and a limit of the whole model period, and the limit "
    "names another span"
)


def build_policy_sources(
    state: State, records: ExtensionLookup[ConstraintExtension], recorder: ScopedRecorder
) -> WrittenValues:
    """Each policy of the sidecar, as the values of the written model that it states."""
    places = _build_places(state)
    policies = _list_policies(records, places, recorder)
    values = [
        *_list_limit_values(policies, recorder),
        *build_member_values(policies, places, recorder),
    ]
    return WrittenValues(tuple(values), tuple(_list_absent(policies)))


# --- where the written model holds a policy -------------------------------------


def _build_places(state: State) -> PolicyPlaces:
    """The regions, the technologies and the buses that the written model already states."""
    buses = build_bus_members_by_name(find_bus_members(state))
    regions = sorted({member.region for member in buses.values()})
    return PolicyPlaces(regions, _build_technology_regions(state), buses)


def _build_technology_regions(state: State) -> dict[str, frozenset[str]]:
    """The regions of each technology name that a parameter table of the written model names.

    Sienna names a component once for each concrete type, so two technologies of one name can
    balance in two regions, and a name of two regions places no member.
    """
    regions: dict[str, set[str]] = {}
    for table in list_destination_parameter_tables(state).values():
        columns = table.collect_schema().names()
        if REGION in columns and TECHNOLOGY in columns:
            rows = table.select(REGION, TECHNOLOGY).unique().collect()
            for row in rows.iter_rows(named=True):
                regions.setdefault(row[TECHNOLOGY], set()).add(row[REGION])
    return {name: frozenset(found) for name, found in regions.items()}


# --- the records that hold a policy ---------------------------------------------


def _list_policies(
    records: ExtensionLookup[ConstraintExtension],
    places: PolicyPlaces,
    recorder: ScopedRecorder,
) -> list[PolicyRow]:
    """Each record that OSeMOSYS has a parameter for, keyed by its region or its region group."""
    held = [
        records.get_fields(record.name, POLICY_MAPPED_FIELDS) for record in records.list_records()
    ]
    found = {record.name: _find_policy(record, places) for record in held}
    rows = [_build_row(record, found[record.name]) for record in held]
    kept = drop_skipped(pl.DataFrame(rows, schema=POLICIES_SCHEMA), _list_policy_rules(), recorder)
    placed = [found[row[POLICY_NAME]] for row in kept.iter_rows(named=True)]
    return [policy for policy in placed if policy is not None]


def _build_row(record: ConstraintExtension, policy: PolicyRow | None) -> dict[str, Any]:
    spec = _choose_spec(record)
    return {
        POLICY_NAME: record.name,
        HAS_POLICY: spec is not None,
        HAS_POLLUTANT: spec is None or not spec.wants_pollutant or _is_named(record),
        HAS_SENSE: spec is None or record.sense is None or record.sense is spec.sense,
        HAS_KEY: policy is not None,
    }


def _is_named(record: ConstraintExtension) -> bool:
    """Whether the record names the pollutant that OSeMOSYS keys its emission limit by."""
    return bool(record.carrier_attribute)


def _find_policy(record: ConstraintExtension, places: PolicyPlaces) -> PolicyRow | None:
    """The policy that the record states, or None where the leg cannot place the record."""
    spec = _choose_spec(record)
    if spec is None or (spec.wants_pollutant and not _is_named(record)):
        return None
    if record.sense is not None and record.sense is not spec.sense:
        return None
    key = _find_key(record, spec, places)
    return None if key is None else PolicyRow(record.name, spec, key, record)


def _choose_spec(record: ConstraintExtension) -> PolicySpec | None:
    """The spec of the record: the one of its type that agrees on whether it names regions."""
    matching = [spec for spec in POLICY_SPECS if record.type == str(spec.policy)]
    grouped = any(member.member_class == REGION for member in record.members)
    for spec in matching:
        if spec.is_grouped == grouped:
            return spec
    return matching[0] if matching else None


def _find_key(record: ConstraintExtension, spec: PolicySpec, places: PolicyPlaces) -> str | None:
    """The region group or the region that OSeMOSYS keys this policy by."""
    if spec.is_grouped:
        return _find_name_prefix(record.name, _build_group_suffix(record, spec))
    if spec.wants_pollutant:
        return _find_limit_region(record, places)
    prefix = _find_name_prefix(record.name, str(spec.policy))
    return prefix if prefix in places.regions else None


def _build_group_suffix(record: ConstraintExtension, spec: PolicySpec) -> str:
    """The part of the name of the record after its region group."""
    if spec.wants_pollutant:
        return str(record.carrier_attribute)
    return str(spec.policy)


def _find_limit_region(record: ConstraintExtension, places: PolicyPlaces) -> str | None:
    """The region of the technology members, else the name of the record, else the one region."""
    regions = {
        region
        for member in record.members
        if member.member_class == TECHNOLOGY
        for region in places.technologies.get(member.name, frozenset())
    }
    if len(regions) == 1:
        return regions.pop()
    prefix = _find_name_prefix(record.name, str(record.carrier_attribute))
    if prefix in places.regions:
        return prefix
    return places.regions[0] if len(places.regions) == 1 else None


def _find_name_prefix(name: str, suffix: str) -> str | None:
    """The part of the name before `/<suffix>`, or None where the name does not end with it."""
    head, separator, tail = name.rpartition(NAME_SEPARATOR)
    return head if separator and tail == suffix and head else None


def _list_policy_rules() -> list[SkipRule]:
    """A model's data never stops a translation, so each unreadable record goes alone."""
    return [
        SkipRule(pl.col(HAS_POLICY), _build_report("state no policy that OSeMOSYS holds")),
        SkipRule(pl.col(HAS_POLLUTANT), _build_report("name no pollutant", _NO_POLLUTANT_NOTE)),
        SkipRule(
            pl.col(HAS_SENSE), _build_report("hold their sum the other way", _WRONG_SENSE_NOTE)
        ),
        SkipRule(pl.col(HAS_KEY), _build_report("name no region of the model", _NO_KEY_NOTE)),
    ]


def _build_report(reason: str, note: str = _NO_POLICY_NOTE) -> SkipReport:
    return SkipReport(
        pipeline=SIENNA_TO_OSEMOSYS_PIPELINE,
        framework=Framework.SIENNA,
        component=ExtensionKind.CONSTRAINT.value,
        name_col=POLICY_NAME,
        reason=reason,
        counted_noun=POLICY_COUNTED_NOUN,
        note=note,
    )


# --- the limits of one policy ---------------------------------------------------


def _list_limit_values(
    policies: Sequence[PolicyRow], recorder: ScopedRecorder
) -> Iterator[WrittenValue]:
    """One value for each right-hand side that an OSeMOSYS parameter holds.

    The year of a limit stays out of the table, because a sidecar can state a year that no
    `Int64` column holds and a model's data never stops a translation. The table carries the
    place of the limit instead, and `value_tables.py` reports a year that no row keys.
    """
    by_name = {policy.name: policy for policy in policies}
    limits = [(policy, limit) for policy in policies for limit in policy.record.limits]
    rows = [_build_limit_row(place, policy, limit) for place, (policy, limit) in enumerate(limits)]
    kept, _ = report_not_mapped(
        pl.DataFrame(rows, schema=LIMITS_SCHEMA),
        pl.col(LIMIT_PARAMETER).is_not_null(),
        _build_limit_report(),
        recorder,
    )
    for row in kept.iter_rows(named=True):
        _, limit = limits[row[LIMIT_INDEX]]
        yield _build_limit_value(by_name[row[POLICY_NAME]], row, limit)


def _build_limit_row(place: int, policy: PolicyRow, limit: ConstraintLimit) -> dict[str, Any]:
    return {
        POLICY_NAME: policy.name,
        SPAN: _build_span(limit),
        LIMIT_PARAMETER: _find_limit_parameter(policy.spec, limit),
        LIMIT_INDEX: place,
        LIMIT_VALUE: limit.value,
    }


def _build_span(limit: ConstraintLimit) -> str:
    """The span of the limit, which names it in the `limits` field of the record."""
    if limit.period is ConstraintPeriod.YEAR and limit.investment_period is not None:
        return f"{limit.period} {limit.investment_period}"
    return str(limit.period)


def _find_limit_parameter(spec: PolicySpec, limit: ConstraintLimit) -> str | None:
    """The parameter that holds a limit of this span, or None where OSeMOSYS holds none.

    A limit of a year that names no year of its own holds in no one year, and a value of no
    year of its own holds in every year of the model, so the leg reports it instead.
    """
    if limit.period is ConstraintPeriod.YEAR:
        return spec.yearly if limit.investment_period is not None else None
    return spec.horizon if limit.period is ConstraintPeriod.HORIZON else None


def _build_limit_value(
    policy: PolicyRow, row: dict[str, Any], limit: ConstraintLimit
) -> WrittenValue:
    stated = StatedField(f"{LIMITS_FIELD}.{row[SPAN]}", row[LIMIT_VALUE], policy.spec.unit)
    return WrittenValue(
        row[LIMIT_PARAMETER],
        policy.limit_keys,
        row[LIMIT_VALUE],
        policy.spec.unit,
        policy.build_source(stated),
        _LIMIT_DERIVATION,
        year=_find_limit_year(limit),
    )


def _find_limit_year(limit: ConstraintLimit) -> int | None:
    """The one year that the limit holds in, or `None` where it holds in every year."""
    if limit.period is ConstraintPeriod.YEAR:
        return limit.investment_period
    return None


def _build_limit_report() -> SkipReport:
    return SkipReport(
        pipeline=SIENNA_TO_OSEMOSYS_PIPELINE,
        framework=Framework.SIENNA,
        component=ExtensionKind.CONSTRAINT.value,
        name_col=POLICY_NAME,
        reason="state a span that no OSeMOSYS parameter holds",
        counted_noun=LIMIT_COUNTED_NOUN,
        note=_NO_SPAN_NOTE,
        attribute_col=SPAN,
        attribute_name=f"{EXTENSIONS_PREFIX}{LIMITS_FIELD}",
    )


# --- the exogenous emission that the forward leg merged into the limit -----------


def _list_absent(policies: Sequence[PolicyRow]) -> Iterator[AbsentValue]:
    """One entry for each emission limit, because its exogenous emission reaches no row."""
    for policy in policies:
        parameter = policy.spec.exogenous
        if parameter is not None:
            yield AbsentValue(
                policy.build_source(StatedField(LIMITS_FIELD, None, NO_UNIT)),
                _EXOGENOUS_NOTE.format(parameter=_get_osemosys_name(parameter)),
            )


def _get_osemosys_name(parameter: str) -> str:
    return load_canonical_schema().parameters[parameter].osemosys_name
