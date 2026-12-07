"""Derive each OSeMOSYS set table from the parameter tables that the other steps wrote.

A set whose members a Sienna component states directly is written by the step that reads that
component, so the buses write the region and the fuel sets. Every other set exists only as the
key of a parameter, so this step builds it from the parameter tables and writes no member that
no parameter table names. The defaults table follows the same rule: a parameter the leg writes
states a default, so the written configuration states one number for it.

The model file refuses a floor above its own ceiling, and no component group sees the bound
that another group wrote, so the pass that drops a crossed floor runs here too. The pass that
drops a number that GNU MathProg cannot hold runs before it, over every parameter table. Both
run before the set tables, because a set holds no member that no parameter table names.

A name of the written model holds letters, digits and underscores alone, because GNU
MathProg ends a symbolic name at any other character, so this step renames each member
that a Sienna name gave another character to. The rename can give two members one name, so
the pass that keeps one row of each key runs after it and not before it.

The model file sums `YearSplit` over the timeslices of one year in the order that the data
file states that set, so the pass that reports a year of part of a year runs last of all.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from interop.core.pipeline import State, TranslationStep
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.sienna_osemosys_translations import (
    list_destination_parameter_tables,
    set_defaults_table,
    set_derived_set_tables,
    set_legal_member_names,
)
from interop.plugins.shared.sienna_osemosys_translations.crossed_bounds import (
    drop_crossed_bounds,
)
from interop.plugins.shared.sienna_osemosys_translations.part_year import (
    report_part_year,
)
from interop.plugins.shared.sienna_osemosys_translations.repeated_keys import (
    drop_repeated_keys,
)
from interop.plugins.shared.sienna_osemosys_translations.unheld_numbers import (
    drop_unheld_numbers,
)

_DROP_UNHELD = "sienna_to_osemosys_drop_unheld_numbers"
_DROP_CROSSED = "sienna_to_osemosys_drop_crossed_bounds"
_DROP_REPEATED = "sienna_to_osemosys_drop_repeated_keys"
_REPORT_PART_YEAR = "sienna_to_osemosys_report_part_year"


class SiennaToOsemosysRelateComponents(TranslationStep):
    name: ClassVar[str] = "sienna_to_osemosys_relate_components"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def __init__(self, recorder: ScopedRecorder) -> None:
        self._recorder = recorder

    def run(self, state: State, params: BaseModel | None) -> State:
        drop_unheld_numbers(state, ScopedRecorder(self._recorder, step=_DROP_UNHELD))
        drop_crossed_bounds(state, ScopedRecorder(self._recorder, step=_DROP_CROSSED))
        written = list(list_destination_parameter_tables(state))
        set_derived_set_tables(state, self._recorder)
        set_defaults_table(state, written, self._recorder)
        set_legal_member_names(state, self._recorder)
        drop_repeated_keys(state, ScopedRecorder(self._recorder, step=_DROP_REPEATED))
        report_part_year(state, ScopedRecorder(self._recorder, step=_REPORT_PART_YEAR))
        return state
