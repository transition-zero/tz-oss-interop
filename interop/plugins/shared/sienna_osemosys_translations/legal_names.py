"""Every member name of the written model, in the form that GNU MathProg can read.

A symbolic name in a GNU MathProg datafile holds letters, digits and underscores, and it ends
at any other character. A Sienna name holds whatever its own model gave it, so a technology
called `AD3/charge` reaches `glpsol` as `AD3` and the datafile stops there. Each such name
takes an underscore in place of each character that a name cannot hold, and a name that another
member already holds takes a number after it. GNU MathProg reads a name of digits alone as a
double, so `001` and `1` are one member of the written model and one of the two takes a number
too.

The rename runs over the sets and the parameter tables together, after every component group
has written its rows, so one member keeps one name everywhere in the written model.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from typing import NamedTuple

import polars as pl

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.canonical_stage import (
    CanonicalTable,
    list_destination_canonical_tables,
    set_destination_canonical_table,
)
from interop.plugins.shared.osemosys_canonical.constants import VALUE_COL, TableKind
from interop.plugins.shared.osemosys_canonical.schema import CanonicalSchema, load_canonical_schema
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    MEMBER_NAME_SEPARATOR,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_derived,
    build_osemosys_member,
    build_sienna_source,
)
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

# What a name of the written model can hold, which is what a GNU MathProg symbolic name holds.
_ILLEGAL_CHARACTERS = re.compile(r"[^A-Za-z0-9_]")
# A name that GNU MathProg reads as a number and not as a symbolic name. A name that a point
# or a sign holds is not one, because the normaliser writes an underscore in place of each.
_MATHPROG_NUMBER = re.compile(r"[0-9]+([eE][+-]?[0-9]+)?")
_RECORD_KIND = "name"
_FIELD = "name"
_DERIVATION = "the name that GNU MathProg can read, which holds letters, digits and underscores"
_UNIQUE_DERIVATION = (
    "the name that GNU MathProg can read, with a number because another member took it first"
)
_WARNING = (
    "%s: %d member name(s) hold a character that GNU MathProg cannot read, so each one is "
    "renamed. Members: %s"
)
_NUMBER_WARNING = (
    "%s: %d member name(s) state a number that another member of the same set states too, and "
    "GNU MathProg reads a number and not the name, so each one takes a number after it. "
    "Members: %s"
)


class _Rename(NamedTuple):
    """One member of one set, under its Sienna name and its name in the written model."""

    set_name: str
    source: str
    legal: str


def normalise_member_name(name: str) -> str:
    """One name with an underscore in place of each character that GNU MathProg cannot read."""
    return _ILLEGAL_CHARACTERS.sub(MEMBER_NAME_SEPARATOR, name)


def build_read_name(name: str) -> str:
    """One name as GNU MathProg reads it, which reads a name of digits alone as a double.

    `001` and `1` are two names and one member of the written model, so a member whose name
    is a number takes the name of every other member that states the same number.
    """
    if _MATHPROG_NUMBER.fullmatch(name) is None:
        return name
    return repr(float(name))


def build_legal_names(members: Sequence[str]) -> dict[str, str]:
    """The name of each member in the written model, where no two members share one name.

    A member that GNU MathProg can already read keeps its name, so a renamed member never
    takes the name of a member that another Sienna component states. A member whose name
    another member already states as GNU MathProg reads it takes a number, legal or not.
    """
    legal_names: dict[str, str] = {}
    taken: set[str] = set()
    for member in _list_legal_first(members):
        chosen = _choose_free_name(normalise_member_name(member), taken)
        legal_names[member] = chosen
        taken.add(build_read_name(chosen))
    return legal_names


def _list_legal_first(members: Sequence[str]) -> list[str]:
    """Each member once, with the members that GNU MathProg can already read at the front."""
    held = list(dict.fromkeys(members))
    return [*(m for m in held if _is_legal(m)), *(m for m in held if not _is_legal(m))]


def _choose_free_name(wanted: str, taken: set[str]) -> str:
    """The wanted name, or that name and the lowest number that no other member holds."""
    if build_read_name(wanted) not in taken:
        return wanted
    number = 2
    while build_read_name(f"{wanted}{MEMBER_NAME_SEPARATOR}{number}") in taken:
        number += 1
    return f"{wanted}{MEMBER_NAME_SEPARATOR}{number}"


def set_legal_member_names(state: State, recorder: ScopedRecorder) -> None:
    """Rename every member that GNU MathProg cannot read, in each table that names it."""
    renames = _list_renames(state)
    if not renames:
        return
    _set_renamed_tables(state, _build_maps_by_set(renames))
    _report_renames(renames, recorder)


def _list_renames(state: State) -> list[_Rename]:
    """Each member whose name in the written model differs from the name that Sienna gave it."""
    renames: list[_Rename] = []
    for canonical in list_destination_canonical_tables(state):
        if canonical.kind is not TableKind.SET:
            continue
        members = canonical.table.collect()[VALUE_COL].to_list()
        legal_names = build_legal_names(members)
        renames.extend(
            _Rename(canonical.name, member, legal)
            for member, legal in legal_names.items()
            if member != legal
        )
    return renames


def _build_maps_by_set(renames: Sequence[_Rename]) -> dict[str, dict[str, str]]:
    maps: dict[str, dict[str, str]] = {}
    for rename in renames:
        maps.setdefault(rename.set_name, {})[rename.source] = rename.legal
    return maps


def _set_renamed_tables(state: State, maps: Mapping[str, Mapping[str, str]]) -> None:
    schema = load_canonical_schema()
    for canonical in list_destination_canonical_tables(state):
        renamed = _build_renamed_table(schema, canonical, maps)
        if renamed is not None:
            set_destination_canonical_table(state, renamed)


def _build_renamed_table(
    schema: CanonicalSchema, canonical: CanonicalTable, maps: Mapping[str, Mapping[str, str]]
) -> CanonicalTable | None:
    """The table with each renamed member in its new name, or None where it names none."""
    columns = _build_renamed_columns(schema, canonical, maps)
    if not columns:
        return None
    return CanonicalTable(
        canonical.kind, canonical.name, canonical.table.with_columns(list(columns))
    )


def _build_renamed_columns(
    schema: CanonicalSchema, canonical: CanonicalTable, maps: Mapping[str, Mapping[str, str]]
) -> list[pl.Expr]:
    if canonical.kind is TableKind.SET:
        names = maps.get(canonical.name)
        return [pl.col(VALUE_COL).replace(names)] if names else []
    return [
        pl.col(column).replace(maps[set_name])
        for column, set_name in _build_sets_by_column(schema, canonical).items()
        if set_name in maps
    ]


def _build_sets_by_column(schema: CanonicalSchema, canonical: CanonicalTable) -> dict[str, str]:
    """The set that each key column of one table names, by column."""
    if canonical.kind is TableKind.EXTENSION:
        held = frozenset(schema.sets)
        return {
            column: column for column in canonical.table.collect_schema().names() if column in held
        }
    entry = schema.parameters.get(canonical.name)
    if entry is None:
        return {}
    return {column: entry.get_column_set(column) for column in entry.column_names}


def _report_renames(renames: Sequence[_Rename], recorder: ScopedRecorder) -> None:
    for rename in renames:
        source = build_sienna_source(_RECORD_KIND, rename.source, _FIELD, rename.source)
        destination = build_osemosys_member(rename.set_name, rename.legal)
        recorder.append(build_derived([source], [destination], _build_derivation(rename)))
    _warn_about_renames([r for r in renames if not _is_legal(r.source)], _WARNING)
    _warn_about_renames([r for r in renames if _is_legal(r.source)], _NUMBER_WARNING)


def _warn_about_renames(renames: Sequence[_Rename], warning: str) -> None:
    """One warning naming a few of the members, where any member took that name for that
    reason."""
    if not renames:
        return
    names = [rename.source for rename in renames]
    log.warning(warning, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _is_legal(name: str) -> bool:
    """Whether GNU MathProg reads this name as it stands, as a symbolic name or a number."""
    return normalise_member_name(name) == name


def _build_derivation(rename: _Rename) -> str:
    if rename.legal == normalise_member_name(rename.source):
        return _DERIVATION
    return _UNIQUE_DERIVATION
