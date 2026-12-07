"""Every member name of the written model, in the form that GNU MathProg can read.

A symbolic name in a GNU MathProg datafile holds letters, digits and underscores, and it ends
at any other character. A Sienna name holds whatever its own model gave it, so a technology
called `AD3/charge` reaches `glpsol` as `AD3` and the datafile stops there. Each such name
takes an underscore in place of each character that a name cannot hold, and a name that another
member already holds takes a number after it. GNU MathProg reads a name of digits alone as a
double, so `001` and `1` are one member of the written model and the second of the two takes a
number too.

The `SEASON` and the `DAYTYPE` sets break that last rule. The OSeMOSYS model file subtracts 1
from a season and takes the lowest day type, so a member of either set must stay a number, and
a numbered name such as `01_2` stops the model. Two spellings of one number take the plainer of
the two names there, and the set holds one member for the pair.

Two further rules come from `glpsol` itself. It reads a name of 100 characters and refuses a
longer one, so a long name loses its tail. It reads a name of digits alone as a double and
refuses a number above the largest double, so a name such as `1e309` takes an underscore
before it, which makes `glpsol` read it as a name.

The rename runs over the sets and the parameter tables together, after every component group
has written its rows, so one member keeps one name everywhere in the written model.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable, Mapping, Sequence
from typing import NamedTuple

import polars as pl

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.osemosys_canonical.canonical_stage import (
    CanonicalTable,
    list_destination_canonical_tables,
    set_destination_canonical_table,
)
from interop.plugins.shared.osemosys_canonical.constants import (
    DAY_TYPE,
    SEASON,
    VALUE_COL,
    YEAR,
    TableKind,
)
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
# A name that GNU MathProg reads as a number and not as a symbolic name.
_MATHPROG_NUMBER = re.compile(r"[0-9]+([eE][+-]?[0-9]+)?")
# The longest name that GNU MathProg reads. A longer one stops `glpsol` with "symbol too long".
MAX_NAME_LENGTH = 100
# The name that the written model holds for a member whose Sienna name holds no character. A
# blank field of a datafile states no member, so GNU MathProg stops on a missing item.
_EMPTY_NAME = MEMBER_NAME_SEPARATOR
# The sets whose members the OSeMOSYS model file counts, so each must stay a number.
_SHARED_NUMBER_SETS = frozenset({SEASON, DAY_TYPE})
# The set whose members state a number of the arithmetic of the model file. The model file adds
# a life to a year and takes the largest year of the set, and a year that the leg writes states
# a whole number, so this pass renames no member of it. A minus sign is no character of a
# symbolic name, so a rename would turn the year -1 into the name _1 and the column of years
# holds no such value.
_NUMBER_SET = YEAR
# What marks a name that states a number with an exponent, such as `1e3`.
_EXPONENT = "e"
_RECORD_KIND = "name"
_FIELD = "name"
_DERIVATION = "the name that GNU MathProg can read, which holds letters, digits and underscores"
_UNIQUE_DERIVATION = (
    "the name that GNU MathProg can read, with a number because another member took it first"
)
_SHARED_DERIVATION = (
    "the name of the member that states the same number, because the OSeMOSYS model file counts "
    "a member of this set and the written model holds one member of one number"
)
_CHARACTER_WARNING = (
    "%s: %d member name(s) hold a character that GNU MathProg cannot read, so each one is "
    "renamed. Members: %s"
)
_LENGTH_WARNING = (
    "%s: %d member name(s) hold more than 100 characters, which GNU MathProg refuses, so each "
    "one loses its tail. Members: %s"
)
_EMPTY_WARNING = (
    "%s: %d member name(s) hold no character, and a blank field of a datafile states no member, "
    "so each one takes an underscore. Members: %s"
)
_RANGE_WARNING = (
    "%s: %d member name(s) state a number above the largest double, which GNU MathProg refuses, "
    "so each one takes an underscore before it. Members: %s"
)
_NUMBER_WARNING = (
    "%s: %d member name(s) state a number that another member of the same set states too, and "
    "GNU MathProg reads a number and not the name, so each one takes a number after it. "
    "Members: %s"
)
_SHARED_WARNING = (
    "%s: %d member name(s) state a number that another member of the same set states too, and "
    "the OSeMOSYS model file counts a member of that set, so the written model holds one member "
    "of that number and each one takes the name of it. Members: %s"
)


class _Rename(NamedTuple):
    """One member of one set, under its Sienna name and its name in the written model."""

    set_name: str
    source: str
    legal: str


def normalise_member_name(name: str) -> str:
    """One name that GNU MathProg reads, in place of one that it cannot.

    Each character that a symbolic name cannot hold becomes an underscore, a name of more than
    `MAX_NAME_LENGTH` characters loses its tail, and a name that states a number above the
    largest double takes an underscore before it. A name that holds no character takes an
    underscore of its own, because a datafile states no member in a blank field.
    """
    legal = _ILLEGAL_CHARACTERS.sub(MEMBER_NAME_SEPARATOR, name)[:MAX_NAME_LENGTH] or _EMPTY_NAME
    if _is_unholdable_number(legal):
        return f"{MEMBER_NAME_SEPARATOR}{legal}"[:MAX_NAME_LENGTH]
    return legal


def is_mathprog_number(name: str) -> bool:
    """Whether GNU MathProg reads this name as a number, and not as a symbolic name.

    It reads a name of digits, with an exponent or without one, so `1e3` is a number and
    `1_5` is a name. The caller asks about the name that the written model holds, which
    `normalise_member_name` gives, because a name that a point or a sign holds reaches the
    model with an underscore in place of each and is no number there.
    """
    return _MATHPROG_NUMBER.fullmatch(name) is not None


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
    return _build_named_after(members, frozenset())


def _build_named_after(members: Sequence[str], taken: frozenset[str]) -> dict[str, str]:
    """The name of each member, where no member takes a name that `taken` already holds."""
    legal_names: dict[str, str] = {}
    held = set(taken)
    for member in _list_legal_first(members):
        chosen = _choose_free_name(normalise_member_name(member), held)
        legal_names[member] = chosen
        held.add(build_read_name(chosen))
    return legal_names


def build_shared_legal_names(members: Sequence[str]) -> dict[str, str]:
    """The name of each member, where two members of one number take one name.

    GNU MathProg reads a member of these sets as a number, so a numbered name such as `01_2`
    is no number and a model that holds a storage does not generate. So two spellings of one
    number take the plainer of the two names, and the set holds one member for the pair. The
    rows of the other then repeat a key of that member, which `drop_repeated_keys` drops and
    reports.

    A member that the written model holds under a name and not a number keeps the rule of
    `build_legal_names`. Two such members are two members, and nothing states that the number
    of one is the number of the other.
    """
    held = list(dict.fromkeys(members))
    shared = _build_shared_numbers([member for member in held if _is_number_name(member)])
    named = [member for member in held if not _is_number_name(member)]
    taken = frozenset(build_read_name(name) for name in shared.values())
    return {**shared, **_build_named_after(named, taken)}


def _is_number_name(member: str) -> bool:
    """Whether the written model holds this member under a number, and not under a name."""
    return is_mathprog_number(normalise_member_name(member))


def _build_shared_numbers(members: Sequence[str]) -> dict[str, str]:
    """The plainer name of each number, for each member that states that number."""
    held: dict[str, str] = {}
    for member in members:
        chosen = normalise_member_name(member)
        read = build_read_name(chosen)
        if read not in held or _is_plainer(chosen, held[read]):
            held[read] = chosen
    return {member: held[build_read_name(normalise_member_name(member))] for member in members}


def _is_plainer(name: str, held: str) -> bool:
    """Whether this spelling of one number is the plainer of the two."""
    return _build_plainness(name) < _build_plainness(held)


def _build_plainness(name: str) -> tuple[bool, int, str]:
    """How plain one spelling of a number is: a name of digits alone first, then the shortest.

    `1000` is plainer than `1e3`, and `1` is plainer than `01`.
    """
    return (_EXPONENT in name.lower(), len(name), name)


def _list_legal_first(members: Sequence[str]) -> list[str]:
    """Each member once, with the members that GNU MathProg can already read at the front."""
    held = list(dict.fromkeys(members))
    return [*(m for m in held if _is_legal(m)), *(m for m in held if not _is_legal(m))]


def _choose_free_name(wanted: str, taken: set[str]) -> str:
    """The wanted name, or that name and the lowest number that no other member holds."""
    if build_read_name(wanted) not in taken:
        return wanted
    number = 2
    while build_read_name(_build_numbered_name(wanted, number)) in taken:
        number += 1
    return _build_numbered_name(wanted, number)


def _build_numbered_name(wanted: str, number: int) -> str:
    """The name and a number after it, within the longest name that GNU MathProg reads."""
    suffix = f"{MEMBER_NAME_SEPARATOR}{number}"
    return f"{wanted[: MAX_NAME_LENGTH - len(suffix)]}{suffix}"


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
        if canonical.kind is not TableKind.SET or canonical.name == _NUMBER_SET:
            continue
        members = canonical.table.collect()[VALUE_COL].to_list()
        legal_names = _build_set_names(canonical.name, members)
        renames.extend(
            _Rename(canonical.name, member, legal)
            for member, legal in legal_names.items()
            if member != legal
        )
    return renames


def _build_set_names(set_name: str, members: Sequence[str]) -> dict[str, str]:
    """The name of each member of one set in the written model.

    The OSeMOSYS model file subtracts 1 from a season and takes the lowest day type, so every
    member of those two sets must stay a number and two spellings of one number become one
    member. Every other set keeps two members apart under two names.
    """
    if set_name in _SHARED_NUMBER_SETS:
        return build_shared_legal_names(members)
    return build_legal_names(members)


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
    renamed = canonical.table.with_columns(list(columns))
    kept = _drop_repeated_members(canonical, renamed)
    return CanonicalTable(canonical.kind, canonical.name, kept)


def _drop_repeated_members(canonical: CanonicalTable, renamed: pl.LazyFrame) -> pl.LazyFrame:
    """One row of each member of a set, because two spellings of one number take one name."""
    if canonical.kind is not TableKind.SET:
        return renamed
    return renamed.unique(subset=[VALUE_COL], keep="first", maintain_order=True)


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
    _warn_about_faults(renames)


class _NameFault(NamedTuple):
    """One reason that GNU MathProg cannot read a Sienna name, and the warning that says so."""

    is_faulty: Callable[[str], bool]
    warning: str


def _is_long(name: str) -> bool:
    """Whether the name holds more characters than GNU MathProg reads."""
    return len(name) > MAX_NAME_LENGTH


def _is_unholdable_number(name: str) -> bool:
    """Whether GNU MathProg reads the name as a number that no double holds."""
    return _MATHPROG_NUMBER.fullmatch(name) is not None and not math.isfinite(float(name))


def _has_illegal_character(name: str) -> bool:
    """Whether the name holds a character that a symbolic name cannot hold."""
    return _ILLEGAL_CHARACTERS.search(name) is not None


def _is_empty(name: str) -> bool:
    """Whether the name holds no character, so no field of a datafile states the member."""
    return not name


_NAME_FAULTS: tuple[_NameFault, ...] = (
    _NameFault(_is_empty, _EMPTY_WARNING),
    _NameFault(_is_long, _LENGTH_WARNING),
    _NameFault(_is_unholdable_number, _RANGE_WARNING),
    _NameFault(_has_illegal_character, _CHARACTER_WARNING),
)


def _choose_fault(name: str) -> _NameFault | None:
    """The reason that GNU MathProg cannot read this name, or None where it reads it."""
    return next((fault for fault in _NAME_FAULTS if fault.is_faulty(name)), None)


def _warn_about_faults(renames: Sequence[_Rename]) -> None:
    """One warning for each reason that a member of the lot took a new name."""
    for fault in _NAME_FAULTS:
        held = [r for r in renames if _choose_fault(r.source) is fault]
        _warn_about_renames(held, fault.warning)
    readable = [r for r in renames if _choose_fault(r.source) is None]
    _warn_about_renames([r for r in readable if _is_shared(r)], _SHARED_WARNING)
    _warn_about_renames([r for r in readable if not _is_shared(r)], _NUMBER_WARNING)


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


def _is_shared(rename: _Rename) -> bool:
    """Whether the member took the name of another member that states the same number."""
    normalised = normalise_member_name(rename.source)
    return rename.legal != normalised and build_read_name(rename.legal) == build_read_name(
        normalised
    )


def _build_derivation(rename: _Rename) -> str:
    if rename.legal == normalise_member_name(rename.source):
        return _DERIVATION
    return _SHARED_DERIVATION if _is_shared(rename) else _UNIQUE_DERIVATION
