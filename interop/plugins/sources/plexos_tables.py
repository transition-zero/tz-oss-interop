"""The PLEXOS XML's own table vocabulary, shared by everything that reads it.

A PLEXOS input file is a normalised relational schema: ``t_class`` names each class,
``t_object`` holds one row per object, and every other table keys off those ids. The
row types, the table and column names, and the id lookups here are what each staging
concern reads it through.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from interop.ports.outbound.validation import EnergyModelValidationError, ValidationSeverity
from interop.ports.warning_text import name_a_few

# The parsed XML as its own tables: one list of rows per ``t_*`` table, or per class.
Rows = list[dict[str, Any]]
RowsByTable = dict[str, Rows]
RowsByClass = dict[str, Rows]

# What the validation report calls a Data File record, and the field that names its path.
DATA_FILE_COMPONENT = "Data File"
FILENAME_ATTRIBUTE = "Filename"
VALUE_ATTRIBUTE = "Value"

OBJECT_TABLE = "t_object"
CLASS_TABLE = "t_class"
MEMBERSHIP_TABLE = "t_membership"
DATA_TABLE = "t_data"
PROPERTY_TABLE = "t_property"
TAG_TABLE = "t_tag"
TEXT_TABLE = "t_text"
CLASS_ID = "class_id"
OBJECT_ID = "object_id"
MEMBERSHIP_ID = "membership_id"
DATA_ID = "data_id"
PROPERTY_ID = "property_id"
CHILD_OBJECT_ID = "child_object_id"
NAME = "name"
# The raw payload column that t_data, t_text and t_attribute_data each carry.
VALUE = "value"


def objects_of_class(tables: RowsByTable, class_name: str) -> set[str]:
    """The object ids of every object of one PLEXOS class."""
    class_id = class_id_of(tables, class_name)
    return {row[OBJECT_ID] for row in tables.get(OBJECT_TABLE, []) if row[CLASS_ID] == class_id}


def class_id_of(tables: RowsByTable, class_name: str) -> str | None:
    """The id ``t_class`` gives one class name, or None where the file names no such class."""
    for row in tables.get(CLASS_TABLE, []):
        if row[NAME] == class_name:
            return str(row[CLASS_ID])
    return None


def build_child_by_membership(tables: RowsByTable) -> dict[Any, Any]:
    """The child object id of each membership, by the membership's id."""
    return {row[MEMBERSHIP_ID]: row[CHILD_OBJECT_ID] for row in tables.get(MEMBERSHIP_TABLE, [])}


@dataclass(frozen=True)
class Lookup:
    """One table's values by id, and the table's name for reporting."""

    table: str
    by_id: dict[Any, Any]


def build_name_lookup(tables: RowsByTable, table: str, id_column: str) -> Lookup:
    """One table's ``name`` column by id, to resolve the references into it."""
    return Lookup(table, {row[id_column]: row[NAME] for row in tables.get(table, [])})


@dataclass(frozen=True)
class Reference:
    """One row's pointer at another table: where it came from and the id it points at."""

    table: str
    row_id: Any
    column: str
    value: Any


def build_data_reference(data: dict[str, Any], column: str) -> Reference:
    """The pointer that one column of a ``t_data`` row holds."""
    return Reference(DATA_TABLE, data[DATA_ID], column, data[column])


class DroppedRecords:
    """Records what the staging run left out of the staged tables.

    A PLEXOS export can be filtered or hand-edited into referring to rows it no longer
    carries, and it can name a Data File that its package omits. Neither one stops the
    run: the record reaches the validation report and the rest of the model still stages.
    """

    def __init__(self, validator: str) -> None:
        self._validator = validator
        self._errors: list[EnergyModelValidationError] = []

    @property
    def errors(self) -> list[EnergyModelValidationError]:
        return list(self._errors)

    def resolve(self, lookup: Lookup, reference: Reference) -> Any | None:
        """The value the reference points at, or None once the dangling id is recorded."""
        if reference.value in lookup.by_id:
            return lookup.by_id[reference.value]
        self._record(lookup, reference)
        return None

    def record_unread_data_file(
        self, relative: str, looked_in: str, readers: list[str], reading: str
    ) -> None:
        """Record one Data File the source read no row from, naming where it looked.

        A user who reads the validation report and not the console needs the path, because
        a model states its file names relative to its own export folder. ``reading`` says
        what the source found at that path, because a file that is absent and a file that
        states no row leave the same gap and need different repairs.
        """
        self._errors.append(
            EnergyModelValidationError(
                validator=self._validator,
                severity=ValidationSeverity.WARNING,
                component=DATA_FILE_COMPONENT,
                name=relative,
                message=(
                    f"the source looked in {looked_in} and {reading}, so the values "
                    f"of {len(readers)} property reference(s) are left out: "
                    f"{name_a_few(readers)}"
                ),
                attribute=FILENAME_ATTRIBUTE,
                value=relative,
            )
        )

    def record_data_file_without_a_filename(self, name: str, readers: list[str]) -> None:
        """Record one Data File that states no Filename, whose values read a file all the same.

        The number that the export states beside such a reference is a placeholder, so each
        value that reads the Data File is left out rather than read as that number.
        """
        self._errors.append(
            EnergyModelValidationError(
                validator=self._validator,
                severity=ValidationSeverity.WARNING,
                component=DATA_FILE_COMPONENT,
                name=name,
                message=(
                    f"the Data File states no Filename, so the values of {len(readers)} "
                    f"property reference(s) are left out rather than read as the number "
                    f"beside them: {name_a_few(readers)}"
                ),
                attribute=FILENAME_ATTRIBUTE,
                value=None,
            )
        )

    def record_unreadable_values(self, relative: str, count: int) -> None:
        """Record the cells of one Data File that state no number a series can carry."""
        self._errors.append(
            EnergyModelValidationError(
                validator=self._validator,
                severity=ValidationSeverity.WARNING,
                component=DATA_FILE_COMPONENT,
                name=relative,
                message=(
                    f"{count} cell(s) of this file state no number, so each one is left out "
                    f"of the series and a Horizon then holds the value before it there"
                ),
                attribute=VALUE_ATTRIBUTE,
                value=None,
            )
        )

    def record_series_without_a_row(self, relative: str, readers: list[str]) -> None:
        """Record one Data File whose values reach no row of a series at all.

        A file of a header alone, and a layout that no reshaper reads, both leave the series
        empty, so the property of each reader keeps the value that the XML states.
        """
        self._errors.append(
            EnergyModelValidationError(
                validator=self._validator,
                severity=ValidationSeverity.WARNING,
                component=DATA_FILE_COMPONENT,
                name=relative,
                message=(
                    f"the file yields no row of a series, so the values of {len(readers)} "
                    f"property reference(s) keep the value the XML states beside them: "
                    f"{name_a_few(readers)}"
                ),
                attribute=VALUE_ATTRIBUTE,
                value=None,
            )
        )

    def record_incomplete_record(self, table: str, row_id: str, missing: list[str]) -> None:
        """Record one ``t_`` record that leaves out a field the readers of its table index."""
        self._errors.append(
            EnergyModelValidationError(
                validator=self._validator,
                severity=ValidationSeverity.WARNING,
                component=table,
                name=row_id,
                message=(
                    f"the record states no {name_a_few(missing)}, so nothing can resolve it "
                    f"and the record is dropped"
                ),
                attribute=missing[0],
                value=None,
            )
        )

    def record_untagged_value(self, row_id: str) -> None:
        """Record one value whose own tag states too few fields for anything to resolve it."""
        self._errors.append(
            EnergyModelValidationError(
                validator=self._validator,
                severity=ValidationSeverity.WARNING,
                component=DATA_TABLE,
                name=row_id,
                message=(
                    "the tag of this value states too few fields to name the Scenario or the "
                    "Data File it belongs to, so the value is dropped rather than read as a "
                    "value of the base model"
                ),
                attribute=DATA_ID,
                value=None,
            )
        )

    def _record(self, lookup: Lookup, reference: Reference) -> None:
        self._errors.append(
            EnergyModelValidationError(
                validator=self._validator,
                severity=ValidationSeverity.WARNING,
                component=reference.table,
                name=str(reference.row_id),
                message=(
                    f"{reference.column} {reference.value!r} is not defined "
                    f"in {lookup.table}; the row is dropped"
                ),
                attribute=reference.column,
                value=reference.value,
            )
        )
