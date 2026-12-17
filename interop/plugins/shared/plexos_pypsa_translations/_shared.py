"""Reshaping helpers every PLEXOS component mapping starts from.

``stage_plexos_xml`` hands over two long tables — one row per property value and one
row per relationship — rather than a frame per component. These turn that shape into
the per-object lookups a mapping reads while it walks its class.
"""

from __future__ import annotations

from collections.abc import Iterator
from enum import Enum, auto
from typing import Any, NamedTuple, TypeVar

import polars as pl

from interop.core.pipeline import State
from interop.plugins.shared.plexos_constants import (
    PlexosClass,
    PlexosCollection,
    PlexosMembershipCol,
    PlexosProperty,
    PlexosPropertyCol,
    PlexosResolvedTable,
)
from interop.plugins.shared.plexos_pypsa_translations.constants import (
    FULL_AVAILABILITY,
    PERCENT,
)
from interop.plugins.shared.plexos_units import is_percent
from interop.plugins.shared.pypsa_constants import (
    PyPSABusCol,
    PyPSADestinationTable,
)
from interop.plugins.shared.pypsa_time_series import (
    metadata_row,
    series_components,
    series_timing,
)

# One object's property values, keyed by property name. A file-backed property states the
# placeholder the XML holds beside its data file, and ``read_unstaged_placeholders`` names
# the ones whose file did not stage.
ObjectProperties = dict[str, dict[str, float]]

# The unit each of an object's properties is stated in, keyed the same way.
ObjectUnits = dict[str, dict[str, str | None]]


class ClassMember(NamedTuple):
    """One object another object relates to, named with the class it belongs to.

    Two classes can hold an object of the same name, so a lookup that spans collections
    keys on the pair rather than on the name alone.
    """

    member_class: str
    name: str


# One member's property values on its membership, keyed by property name.
MemberProperties = dict[ClassMember, dict[str, float]]

# What a collapsed membership property is keyed on: a child's name, or the member itself.
_Child = TypeVar("_Child", str, ClassMember)


class MultiValueRule(Enum):
    """How to collapse a property that exports several values (bands) into one scalar.

    A banded property stages as several ``properties`` rows for the same object and
    property; which value applies depends on the property (doc: Special business rules).
    """

    FIRST = auto()
    LAST = auto()
    LOWEST = auto()
    HIGHEST = auto()


def _has_property_columns(properties: pl.LazyFrame) -> bool:
    """A model with no property values at all stages a column-less properties frame."""
    return PlexosPropertyCol.CHILD_CLASS in properties.collect_schema().names()


def _has_membership_columns(memberships: pl.LazyFrame) -> bool:
    """A model with no relationships at all stages a column-less memberships frame."""
    return PlexosMembershipCol.PARENT_CLASS in memberships.collect_schema().names()


def build_banded_properties(
    properties: pl.LazyFrame, plexos_class: PlexosClass
) -> dict[str, frozenset[str]]:
    """The properties of each object that state more than one band, keyed by object name.

    ``collapse_properties_by_object`` reduces the bands of such a property to one number, so
    a caller that needs to know a band was there asks here. A dated row repeats the band of
    the value that it dates, so the bands and never the rows are counted.
    """
    bands = _build_bands_by_property(properties, plexos_class)
    return {
        name: frozenset(
            property_name for property_name, seen in by_property.items() if len(seen) > 1
        )
        for name, by_property in bands.items()
    }


def _build_bands_by_property(
    properties: pl.LazyFrame, plexos_class: PlexosClass
) -> dict[str, dict[str, set[Any]]]:
    """Every band each property of each object states, which a dated row repeats."""
    bands: dict[str, dict[str, set[Any]]] = {}
    for row in read_property_rows(properties, plexos_class).iter_rows(named=True):
        by_property = bands.setdefault(row[PlexosPropertyCol.CHILD_OBJECT], {})
        by_property.setdefault(row[PlexosPropertyCol.PROPERTY], set()).add(
            row[PlexosPropertyCol.BAND]
        )
    return bands


def collapse_properties_by_object(
    properties: pl.LazyFrame,
    plexos_class: PlexosClass,
    rules: dict[str, MultiValueRule] | None = None,
    *,
    default: MultiValueRule = MultiValueRule.FIRST,
) -> ObjectProperties:
    """Per-object property values for one class, each banded property collapsed per its rule.

    A line's ``Max Flow`` takes the lowest band, ``Min Flow`` the highest, impedance the
    first, and a start cost the last band rather than the largest number in one. A property
    absent from ``rules`` uses ``default`` (first in band order). A row that states no value
    reaches no table, because the staging drops it and records it, so every band that the
    export states a number for takes part. A file-backed band states the placeholder beside
    its data file, which ``read_unstaged_placeholders`` names where the file did not stage.
    """
    rules = rules or {}
    banded: dict[str, dict[str, list[float]]] = {}
    for row in read_property_rows(properties, plexos_class).iter_rows(named=True):
        value = row[PlexosPropertyCol.VALUE]
        if value is not None:
            values = banded.setdefault(row[PlexosPropertyCol.CHILD_OBJECT], {})
            values.setdefault(row[PlexosPropertyCol.PROPERTY], []).append(value)
    return {
        name: {
            property_name: _reduce(values, rules.get(property_name, default))
            for property_name, values in by_property.items()
        }
        for name, by_property in banded.items()
    }


def _reduce(values: list[float], rule: MultiValueRule) -> float:
    match rule:
        case MultiValueRule.FIRST:
            return values[0]
        case MultiValueRule.LAST:
            return values[-1]
        case MultiValueRule.LOWEST:
            return min(values)
        case MultiValueRule.HIGHEST:
            return max(values)


def collapse_membership_properties(
    properties: pl.LazyFrame,
    parent_class: PlexosClass,
    collection: PlexosCollection,
    rule: MultiValueRule = MultiValueRule.FIRST,
) -> dict[str, ObjectProperties]:
    """One collection's property values, keyed by parent then by child then by property."""
    return _collapse_by_property(
        _read_membership_property_rows(properties, parent_class, collection), rule
    )


def collapse_member_properties(
    properties: pl.LazyFrame,
    parent_class: PlexosClass,
    rule: MultiValueRule = MultiValueRule.FIRST,
) -> dict[str, MemberProperties]:
    """Every property one class states on its memberships, whatever collection they sit in.

    Keyed by parent, then by member, then by property. A Constraint weights objects of
    any class, so it reads its coefficients this way rather than one collection at a time.
    """
    return _collapse_by_property(_read_member_property_rows(properties, parent_class), rule)


def _collapse_by_property(
    rows: Iterator[tuple[str, _Child, str, float]], rule: MultiValueRule
) -> dict[str, dict[_Child, dict[str, float]]]:
    """Group ``(parent, child, property, value)`` rows and collapse each property's bands.

    The child is whatever the caller's rows key on: a name where one collection is read,
    a ``ClassMember`` where every collection is.
    """
    banded: dict[str, dict[_Child, dict[str, list[float]]]] = {}
    for parent, child, property_name, value in rows:
        by_property = banded.setdefault(parent, {}).setdefault(child, {})
        by_property.setdefault(property_name, []).append(value)
    return {
        parent: {
            child: {
                property_name: _reduce(values, rule)
                for property_name, values in by_property.items()
            }
            for child, by_property in by_child.items()
        }
        for parent, by_child in banded.items()
    }


def _read_member_property_rows(
    properties: pl.LazyFrame, parent_class: PlexosClass
) -> Iterator[tuple[str, ClassMember, str, float]]:
    """(parent, member, property, value) for every membership of a class, in band order."""
    if not _has_property_columns(properties):
        return iter(())
    frame = (
        properties.filter(
            (pl.col(PlexosPropertyCol.PARENT_CLASS) == parent_class)
            & pl.col(PlexosPropertyCol.VALUE).is_not_null()
        )
        .select(
            PlexosPropertyCol.PARENT_OBJECT,
            PlexosPropertyCol.CHILD_CLASS,
            PlexosPropertyCol.CHILD_OBJECT,
            PlexosPropertyCol.PROPERTY,
            PlexosPropertyCol.VALUE,
            PlexosPropertyCol.BAND,
        )
        .sort(
            PlexosPropertyCol.PARENT_OBJECT,
            PlexosPropertyCol.CHILD_CLASS,
            PlexosPropertyCol.CHILD_OBJECT,
            PlexosPropertyCol.PROPERTY,
            # Bands are staged as text, so a lexicographic sort would put band 10 first.
            pl.col(PlexosPropertyCol.BAND).cast(pl.Int64, strict=False),
        )
        .collect()
    )
    return (
        (parent, ClassMember(child_class, child), property_name, value)
        for parent, child_class, child, property_name, value, _band in frame.iter_rows()
    )


def _read_membership_property_rows(
    properties: pl.LazyFrame, parent_class: PlexosClass, collection: PlexosCollection
) -> Iterator[tuple[str, str, str, float]]:
    """(parent, child, property, value) for one collection's properties, in band order."""
    if not _has_property_columns(properties):
        return iter(())
    frame = (
        properties.filter(
            (pl.col(PlexosPropertyCol.PARENT_CLASS) == parent_class)
            & (pl.col(PlexosPropertyCol.COLLECTION) == collection)
            & pl.col(PlexosPropertyCol.VALUE).is_not_null()
        )
        .sort(
            PlexosPropertyCol.PARENT_OBJECT,
            PlexosPropertyCol.CHILD_OBJECT,
            PlexosPropertyCol.PROPERTY,
            # Bands are staged as text, so a lexicographic sort would put band 10 first.
            pl.col(PlexosPropertyCol.BAND).cast(pl.Int64, strict=False),
        )
        .select(
            PlexosPropertyCol.PARENT_OBJECT,
            PlexosPropertyCol.CHILD_OBJECT,
            PlexosPropertyCol.PROPERTY,
            PlexosPropertyCol.VALUE,
        )
        .collect()
    )
    return frame.iter_rows()


def read_as_rate(stated: float | None, stated_unit: str | None) -> float | None:
    """A rate the model writes as a percentage, read as the fraction the destination wants."""
    if stated is None:
        return None
    return stated / PERCENT if is_percent(stated_unit) else stated


def collapse_units_by_object(properties: pl.LazyFrame, plexos_class: PlexosClass) -> ObjectUnits:
    """The unit each object states each of its properties in, first band winning.

    A value converts to the unit interop reads it in as it stages, so a mapping asks this
    only where the stated unit decides what the value means at all.
    """
    units: ObjectUnits = {}
    for row in read_property_rows(properties, plexos_class).iter_rows(named=True):
        by_property = units.setdefault(row[PlexosPropertyCol.CHILD_OBJECT], {})
        by_property.setdefault(row[PlexosPropertyCol.PROPERTY], row[PlexosPropertyCol.UNIT])
    return units


def read_property_rows(properties: pl.LazyFrame, plexos_class: PlexosClass) -> pl.DataFrame:
    """One class's resolved properties, one row per object per property per band.

    Keeps every band, the stated unit, and the ``data_file`` path that
    ``collapse_properties_by_object`` drops, for a mapping that must carry a property as
    PLEXOS states it rather than as one value.
    """
    if not _has_property_columns(properties):
        return pl.DataFrame()
    return (
        properties.filter(pl.col(PlexosPropertyCol.CHILD_CLASS) == plexos_class)
        .select(
            PlexosPropertyCol.CHILD_OBJECT,
            PlexosPropertyCol.PROPERTY,
            PlexosPropertyCol.BAND,
            PlexosPropertyCol.VALUE,
            PlexosPropertyCol.UNIT,
            PlexosPropertyCol.DATA_FILE,
        )
        .sort(
            PlexosPropertyCol.CHILD_OBJECT,
            PlexosPropertyCol.PROPERTY,
            # Bands are staged as text, so a lexicographic sort would put band 10 first.
            pl.col(PlexosPropertyCol.BAND).cast(pl.Int64, strict=False),
        )
        .collect()
    )


def read_property_data_files(
    properties: pl.LazyFrame, plexos_class: PlexosClass, plexos_property: str
) -> dict[str, str]:
    """The data file each object of a class names for one property, by object.

    The path is the one the XML spells, so a report names the file the model asked for.
    """
    rows = read_property_rows(properties, plexos_class)
    if rows.is_empty():
        return {}
    named = rows.filter(
        (pl.col(PlexosPropertyCol.PROPERTY) == plexos_property)
        & pl.col(PlexosPropertyCol.DATA_FILE).is_not_null()
    )
    return {
        row[PlexosPropertyCol.CHILD_OBJECT]: row[PlexosPropertyCol.DATA_FILE]
        for row in named.iter_rows(named=True)
    }


def read_file_backed_properties(
    properties: pl.LazyFrame, plexos_class: PlexosClass
) -> dict[str, list[str]]:
    """Which properties of each object of a class are file-backed.

    A file-backed property has no scalar value; its values live in
    ``State.source_time_series`` under ``(class, property)``.
    """
    if not _has_property_columns(properties):
        return {}
    frame = (
        properties.filter(
            (pl.col(PlexosPropertyCol.CHILD_CLASS) == plexos_class)
            & pl.col(PlexosPropertyCol.DATA_FILE).is_not_null()
        )
        .select(PlexosPropertyCol.CHILD_OBJECT, PlexosPropertyCol.PROPERTY)
        .unique()
        .collect()
    )
    result: dict[str, list[str]] = {}
    for name, property_name in frame.iter_rows():
        result.setdefault(name, []).append(property_name)
    return result


def read_unstaged_placeholders(state: State, plexos_class: PlexosClass) -> dict[str, list[str]]:
    """Each object's file-backed properties whose series did not stage for that object.

    The XML holds a placeholder beside a value that reads a data file, so where the file did
    not stage, the placeholder is the only number the run has, and the model never meant it.
    """
    file_backed = read_file_backed_properties(
        state.source_topology[PlexosResolvedTable.PROPERTIES], plexos_class
    )
    staged = _build_staged_components(state, plexos_class, file_backed)
    unstaged: dict[str, list[str]] = {}
    for name, property_names in file_backed.items():
        missing = sorted(p for p in property_names if name not in staged.get(p, set()))
        if missing:
            unstaged[name] = missing
    return unstaged


def _build_staged_components(
    state: State, plexos_class: PlexosClass, file_backed: dict[str, list[str]]
) -> dict[str, set[str]]:
    """The objects each file-backed property of a class staged a series for."""
    property_names = {name for names in file_backed.values() for name in names}
    staged: dict[str, set[str]] = {}
    for property_name in property_names:
        table = state.source_time_series.get((plexos_class, property_name))
        if table is not None:
            staged[property_name] = set(series_components(table))
    return staged


def relate_children(
    memberships: pl.LazyFrame,
    parent_class: PlexosClass,
    collection: PlexosCollection,
) -> dict[str, list[str]]:
    """Every child each object of ``parent_class`` relates to under ``collection``.

    The collection is part of the key because one pair of classes can be related more
    than once: a pumped-storage generator reaches one Storage as its ``Head Storage``
    and another as its ``Tail Storage``.
    """
    result: dict[str, list[str]] = {}
    for parent, child in _membership_pairs(memberships, parent_class, collection):
        children = result.setdefault(parent, [])
        if child not in children:
            children.append(child)
    return result


def relate_all_children(
    memberships: pl.LazyFrame,
    parent_class: PlexosClass,
) -> dict[str, list[ClassMember]]:
    """Every object each object of ``parent_class`` relates to, whatever the collection.

    Each member carries its own class, since a Constraint can name objects of any of them.
    """
    if not _has_membership_columns(memberships):
        return {}
    frame = (
        memberships.filter(pl.col(PlexosMembershipCol.PARENT_CLASS) == parent_class)
        .select(
            PlexosMembershipCol.PARENT_OBJECT,
            PlexosMembershipCol.CHILD_CLASS,
            PlexosMembershipCol.CHILD_OBJECT,
        )
        .collect()
    )
    result: dict[str, list[ClassMember]] = {}
    for parent, child_class, child in frame.iter_rows():
        members = result.setdefault(parent, [])
        member = ClassMember(child_class, child)
        if member not in members:
            members.append(member)
    return result


def relate_child(
    memberships: pl.LazyFrame,
    parent_class: PlexosClass,
    collection: PlexosCollection,
) -> dict[str, str]:
    """The one child each object of ``parent_class`` relates to under ``collection``."""
    related = relate_children(memberships, parent_class, collection)
    return {parent: children[0] for parent, children in related.items()}


def relate_parent(
    memberships: pl.LazyFrame,
    parent_class: PlexosClass,
    collection: PlexosCollection,
) -> dict[str, str]:
    """The ``parent_class`` object each child belongs to under ``collection``."""
    return dict(
        (child, parent)
        for parent, child in _membership_pairs(memberships, parent_class, collection)
    )


def _membership_pairs(
    memberships: pl.LazyFrame,
    parent_class: PlexosClass,
    collection: PlexosCollection,
) -> Iterator[tuple[str, str]]:
    if not _has_membership_columns(memberships):
        return iter(())
    frame = (
        memberships.filter(
            (pl.col(PlexosMembershipCol.PARENT_CLASS) == parent_class)
            & (pl.col(PlexosMembershipCol.COLLECTION) == collection)
        )
        .select(PlexosMembershipCol.PARENT_OBJECT, PlexosMembershipCol.CHILD_OBJECT)
        .collect()
    )
    return frame.iter_rows()


def built_bus_names(state: State) -> set[str]:
    """Names of the buses the bus mapping actually wrote.

    Every later mapping resolves its bus references against this set rather than
    re-deriving which PLEXOS Nodes are buses.
    """
    buses = state.destination_tables.get(PyPSADestinationTable.BUSES)
    if buses is None:
        return set()
    return set(buses[PyPSABusCol.NAME].to_list())


def outage_time_series(
    state: State,
    owner_class: PlexosClass,
    destination_table: str,
    attribute: str,
    units_by_object: dict[str, float],
) -> list[dict[str, Any]]:
    """The trace counts units unavailable, so the fraction still available is one less the
    count over the object's unit count. It compounds with any rating profile already emitted
    for the same attribute rather than replacing it.
    """
    frame = state.source_time_series.get((owner_class, PlexosProperty.UNITS_OUT))
    if frame is None:
        return []
    timing = series_timing(frame)
    present = set(series_components(frame))
    return [
        metadata_row(
            component_table=destination_table,
            component_name=name,
            attribute=attribute,
            source_owner_type=owner_class,
            source_series_name=PlexosProperty.UNITS_OUT,
            scaling_factor=-1.0 / units,
            offset=FULL_AVAILABILITY,
            timing=timing,
        )
        for name, units in sorted(units_by_object.items())
        if name in present and units
    ]
