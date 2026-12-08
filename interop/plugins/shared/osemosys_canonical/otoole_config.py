from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from enum import StrEnum
from string import ascii_uppercase
from typing import Annotated, NamedTuple

import yaml
from pydantic import AfterValidator, BaseModel, Field, TypeAdapter

from interop.plugins.shared.osemosys_canonical.raw_stage import RawDeclaration

CSV_SUFFIX = ".csv"
YAML_SUFFIXES = (".yaml", ".yml")
# Every value of a parameter is a number, and every member of a set is text.
PARAMETER_DTYPE = "float"
SET_DTYPE = "str"
_TYPE_KEY = "type"
_INDICES_KEY = "indices"
_DTYPE_KEY = "dtype"
_DEFAULT_KEY = "default"
_SHORT_NAME_KEY = "short_name"
# The longest table name that otoole takes without a `short_name`.
MAX_NAME_LENGTH = 31
# What a word of a table name looks like, where a capital letter opens each word.
_WORD_PATTERN = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+")
# A digit of a table name, which a short name must not carry.
_DIGIT_PATTERN = re.compile(r"[0-9]")
# The word that stands for a table name of digits alone, which leaves no word behind.
_DIGITLESS_WORD = "Table"
# The letters that mark apart two names that the walk over the endings leaves the same.
_CLASH_LETTERS = ascii_uppercase
# A table name becomes a file name in the staging directory, so it must not leave it.
_UNSAFE_NAME_PARTS = ("/", "\\", "..")


class OtooleEntryType(StrEnum):
    SET = "set"
    PARAM = "param"


def _normalise_table_name(name: str) -> str:
    unsafe = [part for part in _UNSAFE_NAME_PARTS if part in name]
    if unsafe:
        raise ValueError(
            f"the name {name!r} holds {' and '.join(unsafe)}, which a file name cannot"
        )
    return name


TableName = Annotated[str, AfterValidator(_normalise_table_name)]


class OtooleEntry(BaseModel):
    type: str
    indices: list[str] = Field(default_factory=list)
    default: float | None = None
    short_name: TableName | None = None


class OtooleConfig(NamedTuple):
    sets: list[str]
    declarations: dict[str, RawDeclaration]
    short_names: dict[str, str]


_CONFIG_ADAPTER = TypeAdapter(dict[TableName, OtooleEntry])


def parse_otoole_config(text: bytes) -> OtooleConfig:
    """Raises `yaml.YAMLError` or `pydantic.ValidationError` for a file that is not a config."""
    entries = _CONFIG_ADAPTER.validate_python(yaml.safe_load(text))
    parameters = {
        name: entry for name, entry in entries.items() if entry.type == OtooleEntryType.PARAM
    }
    return OtooleConfig(
        sets=[name for name, entry in entries.items() if entry.type == OtooleEntryType.SET],
        declarations=_build_declarations(parameters),
        short_names=_build_short_names(parameters),
    )


def _build_declarations(parameters: dict[str, OtooleEntry]) -> dict[str, RawDeclaration]:
    return {
        name: RawDeclaration(name, entry.indices, entry.default)
        for name, entry in parameters.items()
    }


def _build_short_names(parameters: dict[str, OtooleEntry]) -> dict[str, str]:
    return {name: entry.short_name for name, entry in parameters.items() if entry.short_name}


class OtooleTableEntry(NamedTuple):
    """One entry to write; a set states no indices and no default."""

    name: str
    type: OtooleEntryType
    indices: list[str]
    default: float | None


def build_otoole_config(entries: Sequence[OtooleTableEntry]) -> bytes:
    """The sets come first, so a reader meets each set before a parameter indexes by it."""
    ordered = sorted(entries, key=_build_entry_order)
    short_names = build_short_names([entry.name for entry in ordered])
    document = {
        entry.name: _build_written_entry(entry, short_names.get(entry.name)) for entry in ordered
    }
    text: str = yaml.safe_dump(document, sort_keys=False)
    return text.encode("utf-8")


def build_short_names(names: Sequence[str]) -> dict[str, str]:
    """The short name of each name that is too long for otoole, where no two names share one.

    otoole refuses a configuration that names a table in more than `MAX_NAME_LENGTH`
    characters and states no `short_name`, and it refuses a short name that holds a digit. So
    the short name is built of the whole words of the long name, with every digit taken out:
    the last word of the name, after as many of its first words as fit. Two names of one
    family differ in their last words, such as `LowerLimit` against `UpperLimit`, so a name
    that another name takes keeps one more word of its end.

    An extension table carries a publisher's own name, which can hold a digit and can hold no
    word boundary at all, so the walk over the endings can leave two names the same and can
    leave one name empty. `_build_unique_names` settles both.
    """
    taken = {name for name in names if len(name) <= MAX_NAME_LENGTH}
    endings = {name: 1 for name in sorted(names) if len(name) > MAX_NAME_LENGTH}
    short_names = _build_names_by_ending(endings)
    for _ in range(MAX_NAME_LENGTH):
        clashing = _list_clashing(short_names, taken)
        if not clashing:
            break
        for name in clashing:
            endings[name] += 1
        short_names = _build_names_by_ending(endings)
    return _build_unique_names(short_names, taken)


def _build_unique_names(short_names: Mapping[str, str], taken: set[str]) -> dict[str, str]:
    """One short name for each name, where no two are the same and none is empty.

    The walk over the endings separates two names of one family. It cannot separate two names
    that hold one word each, so a name that another name still takes grows a tail of letters.
    """
    held = set(taken)
    unique = {}
    for name, short in sorted(short_names.items()):
        chosen = _choose_free_name(short or _DIGITLESS_WORD, held)
        held.add(chosen)
        unique[name] = chosen
    return unique


def _choose_free_name(short: str, held: set[str]) -> str:
    """The short name, or that name under the first tail that no other name holds.

    The walk ends, because a tail of one more letter gives 26 times as many names as the last
    one, so some length of tail gives more names than `held` holds.
    """
    chosen = short
    attempt = 0
    while chosen in held:
        attempt += 1
        chosen = _build_lettered_name(short, attempt)
    return chosen


def _build_lettered_name(short: str, attempt: int) -> str:
    """The short name again, under a tail that marks it apart from the name that it clashed
    with. otoole refuses a short name that holds a digit, so the tail holds letters alone."""
    tail = _build_letter_tail(attempt)
    return f"{short[: MAX_NAME_LENGTH - len(tail)]}{tail}"


def _build_letter_tail(attempt: int) -> str:
    """The number of the attempt, written in the letters of the alphabet and in no digit."""
    tail = ""
    while attempt > 0:
        attempt, letter = divmod(attempt - 1, len(_CLASH_LETTERS))
        tail = f"{_CLASH_LETTERS[letter]}{tail}"
    return tail


def _build_names_by_ending(endings: Mapping[str, int]) -> dict[str, str]:
    return {name: _build_short_name(_list_words(name), ending) for name, ending in endings.items()}


def _list_clashing(short_names: Mapping[str, str], taken: set[str]) -> list[str]:
    """Each name whose short name another short name or another table name already holds."""
    counted = Counter(short_names.values())
    return [name for name, short in short_names.items() if counted[short] > 1 or short in taken]


def _list_words(name: str) -> list[str]:
    """The words of a name that joins each word to the next with a capital letter.

    otoole refuses a short name that holds a digit, so no digit of the name reaches a word.
    """
    digitless = _DIGIT_PATTERN.sub("", name)
    return _WORD_PATTERN.findall(digitless) or [digitless]


def _build_short_name(words: Sequence[str], ending: int) -> str:
    """The last `ending` words of the name, after as many of its first words as fit.

    A name of one long word leaves no head and no tail, so the name itself stands in for both.
    """
    tail = "".join(words[max(len(words) - ending, 1) :])
    head = ""
    for word in words[: max(len(words) - ending, 1)]:
        if len(head) + len(word) + len(tail) > MAX_NAME_LENGTH:
            break
        head += word
    return f"{head}{tail}"[:MAX_NAME_LENGTH] or "".join(words)[:MAX_NAME_LENGTH]


def _build_entry_order(entry: OtooleTableEntry) -> tuple[bool, str]:
    return entry.type != OtooleEntryType.SET, entry.name


def _build_written_entry(entry: OtooleTableEntry, short_name: str | None) -> dict[str, object]:
    if entry.type == OtooleEntryType.SET:
        return _build_written_set(entry, short_name)
    return _build_written_parameter(entry, short_name)


def _build_written_set(entry: OtooleTableEntry, short_name: str | None) -> dict[str, object]:
    """otoole reads the name length rule over a set as well, so a long set name keeps its
    short name."""
    written: dict[str, object] = {_TYPE_KEY: str(entry.type), _DTYPE_KEY: SET_DTYPE}
    if short_name is not None:
        written[_SHORT_NAME_KEY] = short_name
    return written


def _build_written_parameter(entry: OtooleTableEntry, short_name: str | None) -> dict[str, object]:
    """A parameter that the canonical schema gives no default leaves the key out, which the
    reader takes as no default."""
    written: dict[str, object] = {
        _TYPE_KEY: str(entry.type),
        _INDICES_KEY: list(entry.indices),
        _DTYPE_KEY: PARAMETER_DTYPE,
    }
    if entry.default is not None:
        written[_DEFAULT_KEY] = entry.default
    if short_name is not None:
        written[_SHORT_NAME_KEY] = short_name
    return written
