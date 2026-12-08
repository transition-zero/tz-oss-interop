"""Sienna generator -> the key of an OSeMOSYS technology, and the share of its fleet.

OSeMOSYS keys a technology by its region, so the bus of a generator states that region and
the electricity fuel that the generator puts out. The base power of the generator is the
capacity that already runs, which OSeMOSYS states as `ResidualCapacity`.

A staged series of a generator is a share of one capacity of its own, which differs by Sienna
type: the maximum of the active power limits of a `ThermalStandard`, the rating of a
`RenewableDispatch` and the base power of a `HydroDispatch`. One value of the series therefore
stands for that many megawatts, and the share of the whole fleet that the generator can use in
that hour is those megawatts over its base power.

A technology that supplies a fuel that is not electricity has no Sienna component, so it comes
from a `generator` record of the sidecar and fills the same columns.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import polars as pl

from interop.core.extensions import ExtensionLookup, GeneratorExtension
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import Framework, StagedTimeSeriesCol
from interop.plugins.shared.osemosys_canonical.constants import FUEL, REGION, TECHNOLOGY
from interop.plugins.shared.sienna_constants import (
    SiennaACBusCol,
    SiennaGeneratorCol,
    SiennaStructField,
    SiennaTable,
    SiennaUnitSystem,
    SiennaVariableCostType,
)
from interop.plugins.shared.sienna_osemosys_translations.buses import (
    BUS_ID,
    BusMembers,
    build_bus_ids,
    build_bus_members_by_name,
    find_bus_members,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_component_skipped,
    build_not_mapped,
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_columns import (
    AVAILABILITY,
    BASE_POWER_ATTRIBUTE,
    BASE_POWER_MW,
    BUS_FUEL,
    BUS_REGION,
    CAPACITY_ATTRIBUTE,
    CAPACITY_MW,
    COST_ATTRIBUTE,
    CURVE_COST_ATTRIBUTE,
    GENERATOR_COUNTED_NOUN,
    GENERATOR_SERIES_KEYS,
    GENERATORS_SCHEMA,
    HELD_MODE,
    IS_BUILT,
    NO_BASE_POWER_NOTE,
    NO_BASE_POWER_REASON,
    OUTPUT_LIMIT_ATTRIBUTE,
    RATED_BY_BASE_POWER,
    RATED_BY_RATING,
    SOURCE_COMPONENT,
    VARIABLE_COST_MWH,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_modes import (
    MODE_MAPPED_FIELDS,
    build_held_mode,
    list_mode_records,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_records import (
    build_record_generators,
)
from interop.plugins.shared.translation_runner import SkipReport, SkipRule, drop_skipped
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

_SERIES_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    StagedTimeSeriesCol.SNAPSHOT: pl.Datetime("us"),
    StagedTimeSeriesCol.COMPONENT: pl.Utf8,
    StagedTimeSeriesCol.VALUE: pl.Float64,
}


@dataclass(frozen=True)
class GeneratorSources:
    """One row for each generator that reaches the model, and the share of each of its hours.

    `record_technologies` holds the name of each technology that only a `generator` record of
    the sidecar states, as the group wrote them. A record that no technology came from is not
    one of them, so another component can hold its name.
    """

    table: pl.DataFrame
    series: pl.LazyFrame
    records: ExtensionLookup[GeneratorExtension]
    buses: Mapping[str, BusMembers]

    @property
    def technologies(self) -> frozenset[str]:
        """Each technology that the generator group wrote, under the name that it wrote."""
        return frozenset(self.table[TECHNOLOGY].to_list())


def build_generator_sources(
    state: State, records: ExtensionLookup[GeneratorExtension], recorder: ScopedRecorder
) -> GeneratorSources:
    """Each technology of the system, keyed by the region and the fuel of its bus."""
    members = find_bus_members(state)
    if members is None:
        return GeneratorSources(
            pl.DataFrame(schema=GENERATORS_SCHEMA), _build_empty_series(), records, {}
        )
    held = _build_component_generators(state, members, records, recorder)
    relayed = build_record_generators(records, _list_staged_names(state), members, recorder)
    table = pl.concat([held, relayed])
    _report_bent_curves(state, table, recorder)
    _report_unpriced_curves(state, table, recorder)
    placed = build_bus_members_by_name(members)
    return GeneratorSources(table, _build_series(state, table), records, placed)


_QUADRATIC_ATTRIBUTE = (
    f"{SiennaGeneratorCol.OPERATION_COST}.{SiennaStructField.VARIABLE_OPERATION_COST}"
    f".{SiennaStructField.VALUE_CURVE}.{SiennaStructField.FUNCTION_DATA}"
    f".{SiennaStructField.QUADRATIC_TERM}"
)
_NO_BUS_WARNING = (
    "%s: %d generator(s) name no bus of the system, and OSeMOSYS keys a technology by the "
    "region that its bus states, so each one is left out: %s"
)
_NO_BUS_NOTE = (
    "OSeMOSYS keys a technology by its region, which the bus of the generator states, and the "
    "system holds no bus of that id, so the generator reaches no technology"
)
_BENT_CURVE_NOTE = (
    "OSeMOSYS prices one unit of the activity of a mode with one number, so a cost curve "
    "that bends has no home and the written model holds its proportional term alone"
)
# The variable operation cost of a curve that states none.
_NO_OWN_COST = 0.0
_CURVE_ATTRIBUTE = (
    f"{SiennaGeneratorCol.OPERATION_COST}.{SiennaStructField.VARIABLE_OPERATION_COST}"
)
_FUEL_CURVE_NOTE = (
    "the curve of this generator states how much fuel one MWh of its activity burns, and "
    "VariableCost holds what one MWh costs, so the written model holds no cost of it"
)
_FUEL_TERM_NOTE = (
    "the curve of this generator states how much fuel one MWh of its activity burns, and "
    "VariableCost holds what one MWh costs, so the written model holds the vom_cost of the "
    "curve alone and no fuel cost"
)
_PER_UNIT_CURVE_NOTE = (
    "the curve of this generator states dollars for each per unit hour of its base power, and "
    "VariableCost holds dollars for each MWh, so the written model holds no cost of it"
)
_UNPRICED_CURVE_WARNING = (
    "%s: the cost curve of %d generator(s) states something other than dollars for each MWh, "
    "so the written model holds no cost from the curve itself: %s"
)
_BENT_CURVE_WARNING = (
    "%s: the cost curve of %d generator(s) bends, and OSeMOSYS prices one unit of activity "
    "with one number, so the written model holds the proportional term of each alone: %s"
)


# --- the generators that a Sienna component holds -------------------------------


def _build_component_generators(
    state: State,
    members: pl.DataFrame,
    records: ExtensionLookup[GeneratorExtension],
    recorder: ScopedRecorder,
) -> pl.DataFrame:
    """Each Sienna generator, whose integer bus id names the bus that states its region."""
    staged = state.source_topology.get(SiennaTable.GENERATORS)
    if staged is None:
        return pl.DataFrame(schema=GENERATORS_SCHEMA)
    rows = _drop_unusable(staged.collect(), recorder)
    keyed = rows.join(_build_bus_keys(state, members), on=SiennaGeneratorCol.BUS, how="inner")
    _report_unplaced(rows, keyed, recorder)
    table = keyed.select(_list_values(keyed)).with_columns(
        _build_held_modes(keyed, records), _build_curve_costs(keyed)
    )
    return table.select(list(GENERATORS_SCHEMA))


def _report_unplaced(rows: pl.DataFrame, keyed: pl.DataFrame, recorder: ScopedRecorder) -> None:
    """Each generator that the join of the buses dropped, which places no technology.

    The join keeps the generators whose bus id names a bus of the system. A generator of
    another id reaches no technology, and nothing of a model goes out in silence.
    """
    held = set(keyed[SiennaGeneratorCol.NAME].to_list())
    unplaced = [
        (
            str(row[SiennaGeneratorCol.NAME]),
            str(row[SiennaGeneratorCol.SIENNA_TYPE]),
            row[SiennaGeneratorCol.BUS],
        )
        for row in rows.iter_rows(named=True)
        if str(row[SiennaGeneratorCol.NAME]) not in held
    ]
    for name, sienna_type, bus in sorted(unplaced):
        source = build_sienna_source(sienna_type, name, SiennaGeneratorCol.BUS, bus)
        recorder.append(build_component_skipped([source], _NO_BUS_NOTE))
    if unplaced:
        names = [name for name, _, _ in sorted(unplaced)]
        log.warning(_NO_BUS_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _list_staged_names(state: State) -> list[str]:
    """Each Sienna generator, so a record of that name is read as that generator's own."""
    staged = state.source_topology.get(SiennaTable.GENERATORS)
    if staged is None:
        return []
    names = staged.select(SiennaGeneratorCol.NAME).collect()
    return names[SiennaGeneratorCol.NAME].to_list()


def _build_bus_keys(state: State, members: pl.DataFrame) -> pl.DataFrame:
    """The region and the fuel of each Sienna bus, by the id a generator names it under."""
    return (
        build_bus_ids(state)
        .join(members, on=SiennaACBusCol.NAME, how="inner")
        .select(
            pl.col(BUS_ID).alias(SiennaGeneratorCol.BUS),
            pl.col(REGION).alias(BUS_REGION),
            pl.col(FUEL).alias(BUS_FUEL),
        )
    )


def _list_values(table: pl.DataFrame) -> list[pl.Expr]:
    return [
        pl.col(SiennaGeneratorCol.NAME).alias(TECHNOLOGY),
        pl.col(BUS_REGION).alias(REGION),
        pl.col(BUS_FUEL).alias(FUEL),
        pl.col(SiennaGeneratorCol.BASE_POWER).cast(pl.Float64).alias(BASE_POWER_MW),
        pl.lit(SiennaGeneratorCol.BASE_POWER).alias(BASE_POWER_ATTRIBUTE),
        _express_capacity(table).alias(CAPACITY_MW),
        _express_capacity_attribute().alias(CAPACITY_ATTRIBUTE),
        pl.lit(CURVE_COST_ATTRIBUTE).alias(COST_ATTRIBUTE),
        pl.lit(None, dtype=pl.Float64).alias(AVAILABILITY),
        pl.lit(value=False).alias(IS_BUILT),
        pl.col(SiennaGeneratorCol.SIENNA_TYPE).alias(SOURCE_COMPONENT),
    ]


def _express_capacity(table: pl.DataFrame) -> pl.Expr:
    """The megawatts that one value of the staged series of the generator stands for."""
    sienna_type = pl.col(SiennaGeneratorCol.SIENNA_TYPE)
    rating = pl.col(SiennaGeneratorCol.RATING).cast(pl.Float64)
    base_power = pl.col(SiennaGeneratorCol.BASE_POWER).cast(pl.Float64)
    return (
        pl.when(sienna_type.is_in(list(RATED_BY_RATING)))
        .then(rating)
        .when(sienna_type.is_in(list(RATED_BY_BASE_POWER)))
        .then(base_power)
        .otherwise(_express_output_limit(table))
    )


def _express_capacity_attribute() -> pl.Expr:
    """The name of the field that stated the capacity, so an event says where it came from."""
    sienna_type = pl.col(SiennaGeneratorCol.SIENNA_TYPE)
    return (
        pl.when(sienna_type.is_in(list(RATED_BY_RATING)))
        .then(pl.lit(SiennaGeneratorCol.RATING))
        .when(sienna_type.is_in(list(RATED_BY_BASE_POWER)))
        .then(pl.lit(SiennaGeneratorCol.BASE_POWER))
        .otherwise(pl.lit(OUTPUT_LIMIT_ATTRIBUTE))
    )


def _express_output_limit(table: pl.DataFrame) -> pl.Expr:
    """The maximum of the active power limits, which a table of renewables alone does not
    hold."""
    if SiennaGeneratorCol.ACTIVE_POWER_LIMITS not in table.columns:
        return pl.lit(None, dtype=pl.Float64)
    return (
        pl.col(SiennaGeneratorCol.ACTIVE_POWER_LIMITS)
        .struct.field(SiennaStructField.MAX)
        .cast(pl.Float64)
    )


def _build_held_modes(
    table: pl.DataFrame, records: ExtensionLookup[GeneratorExtension]
) -> pl.Series:
    """The mode of each generator, in the row order of `table`, from the modes of its record."""
    names = table[SiennaGeneratorCol.NAME].to_list()
    held = [
        build_held_mode(list_mode_records(records.get_fields(name, MODE_MAPPED_FIELDS)))
        for name in names
    ]
    return pl.Series(HELD_MODE, held, dtype=pl.Utf8)


def _build_curve_costs(table: pl.DataFrame) -> pl.Series:
    """What one MWh of each generator costs, in the row order of `table`."""
    costs = [_find_curve_cost(row) for row in table.iter_rows(named=True)]
    return pl.Series(VARIABLE_COST_MWH, costs, dtype=pl.Float64)


def _find_curve_cost(row: dict[str, Any]) -> float | None:
    """What one MWh of the activity of one generator costs, in dollars.

    A curve on the base power of the component states dollars for each per unit hour, so no
    part of it is the number that `VariableCost` holds. A `FUEL` curve states how much fuel
    one MWh burns, and its own `vom_cost` still states dollars for each MWh, so that part of
    the price reaches the written model and `_report_unpriced_curves` names the rest.
    """
    if _is_per_unit_curve(row):
        return None
    own = _find_own_cost(row)
    if _is_fuel_curve(row):
        return own
    term = _build_curve_data(row).get(SiennaStructField.PROPORTIONAL_TERM)
    if term is None:
        return None
    return float(term) + (_NO_OWN_COST if own is None else own)


def _is_fuel_curve(row: dict[str, Any]) -> bool:
    """Whether the curve states how much fuel one MWh burns, and not what it costs."""
    kind = _build_variable_cost(row).get(SiennaStructField.VARIABLE_COST_TYPE)
    return bool(kind == SiennaVariableCostType.FUEL)


def _is_per_unit_curve(row: dict[str, Any]) -> bool:
    """Whether the curve states dollars for each per unit hour of the base power."""
    basis = _build_variable_cost(row).get(SiennaStructField.POWER_UNITS)
    return bool(basis == SiennaUnitSystem.COMPONENT_BASE)


def _find_own_cost(row: dict[str, Any]) -> float | None:
    """The `vom_cost` of the curve in dollars for each MWh; None where it states none."""
    vom = _build_variable_cost(row).get(SiennaStructField.VOM_COST) or {}
    data = vom.get(SiennaStructField.FUNCTION_DATA) or {}
    stated = data.get(SiennaStructField.PROPORTIONAL_TERM)
    return None if stated is None else float(stated)


def _build_variable_cost(row: dict[str, Any]) -> dict[str, Any]:
    """The variable cost curve of one generator, empty where it has none."""
    cost = row.get(SiennaGeneratorCol.OPERATION_COST) or {}
    return dict(cost.get(SiennaStructField.VARIABLE_OPERATION_COST) or {})


def _build_curve_data(row: dict[str, Any]) -> dict[str, Any]:
    """The function data of the variable cost curve of one generator, empty where it has none."""
    curve = _build_variable_cost(row).get(SiennaStructField.VALUE_CURVE) or {}
    return dict(curve.get(SiennaStructField.FUNCTION_DATA) or {})


def _report_unpriced_curves(state: State, table: pl.DataFrame, recorder: ScopedRecorder) -> None:
    """Each generator whose curve states something other than dollars for each MWh."""
    staged = state.source_topology.get(SiennaTable.GENERATORS)
    if staged is None or table.height == 0:
        return
    unpriced = _list_unpriced_curves(staged.collect(), set(table[TECHNOLOGY].to_list()))
    for name, sienna_type, note in unpriced:
        source = build_sienna_source(sienna_type, name, _CURVE_ATTRIBUTE)
        recorder.append(build_not_mapped([source], note))
    _warn_about_unpriced_curves(unpriced)


def _warn_about_unpriced_curves(unpriced: Sequence[tuple[str, str, str]]) -> None:
    """One warning naming a few of the generators, where the system holds any."""
    if not unpriced:
        return
    names = [name for name, _, _ in unpriced]
    log.warning(_UNPRICED_CURVE_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _list_unpriced_curves(staged: pl.DataFrame, held: set[str]) -> list[tuple[str, str, str]]:
    """The name, the Sienna type and the note of each generator whose curve states no price."""
    unpriced = [
        (str(row[SiennaGeneratorCol.NAME]), str(row[SiennaGeneratorCol.SIENNA_TYPE]), note)
        for row in staged.iter_rows(named=True)
        if str(row[SiennaGeneratorCol.NAME]) in held and (note := _find_unpriced_note(row))
    ]
    return sorted(unpriced)


def _find_unpriced_note(row: dict[str, Any]) -> str | None:
    """Why the curve of this generator states no dollars for each MWh; None where it does."""
    if _is_fuel_curve(row):
        return _FUEL_CURVE_NOTE if _find_own_cost(row) is None else _FUEL_TERM_NOTE
    if _is_per_unit_curve(row):
        return _PER_UNIT_CURVE_NOTE
    return None


def _report_bent_curves(state: State, table: pl.DataFrame, recorder: ScopedRecorder) -> None:
    """Each generator whose cost curve bends, because OSeMOSYS prices one unit of activity."""
    staged = state.source_topology.get(SiennaTable.GENERATORS)
    if staged is None or table.height == 0:
        return
    held = set(table[TECHNOLOGY].to_list())
    bent = [
        (str(row[SiennaGeneratorCol.NAME]), str(row[SiennaGeneratorCol.SIENNA_TYPE]), term)
        for row in staged.collect().iter_rows(named=True)
        if str(row[SiennaGeneratorCol.NAME]) in held and (term := _find_bent_term(row)) is not None
    ]
    for name, sienna_type, term in sorted(bent):
        source = build_sienna_source(sienna_type, name, _QUADRATIC_ATTRIBUTE, term)
        recorder.append(build_not_mapped([source], _BENT_CURVE_NOTE))
    if bent:
        names = [name for name, _, _ in sorted(bent)]
        log.warning(_BENT_CURVE_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _find_bent_term(row: dict[str, Any]) -> float | None:
    """The quadratic term of the cost curve, which OSeMOSYS prices no activity by.

    OSeMOSYS states `VariableCost` as one number for each unit of the activity of a mode, so a
    curve that bends has no home and the leg writes its proportional term alone.
    """
    term = _build_curve_data(row).get(SiennaStructField.QUADRATIC_TERM)
    return None if not term else float(term)


# --- the share of each hour -----------------------------------------------------


def _build_series(state: State, generators: pl.DataFrame) -> pl.LazyFrame:
    """Every staged generator series that names a generator of `generators`, in one frame."""
    staged = state.source_time_series
    frames = [staged[key] for key in GENERATOR_SERIES_KEYS if key in staged]
    if not frames:
        return _build_empty_series()
    named = pl.concat([frame.select(list(_SERIES_SCHEMA)) for frame in frames])
    return named.filter(
        pl.col(StagedTimeSeriesCol.COMPONENT).is_in(generators[TECHNOLOGY].implode())
    )


def _build_empty_series() -> pl.LazyFrame:
    return pl.DataFrame(schema=_SERIES_SCHEMA).lazy()


# --- the generators that no technology can come from ----------------------------


def _drop_unusable(rows: pl.DataFrame, recorder: ScopedRecorder) -> pl.DataFrame:
    """One Sienna type at a time, so each report names the type of the generator it drops."""
    kept = [
        drop_skipped(part, _list_skip_rules(str(sienna_type)), recorder)
        for (sienna_type,), part in rows.group_by(
            SiennaGeneratorCol.SIENNA_TYPE, maintain_order=True
        )
    ]
    return pl.concat(kept) if kept else rows


def _list_skip_rules(component: str) -> list[SkipRule]:
    """A model's data never stops a translation, so each unusable generator goes alone."""
    return [_build_power_units_rule(component), _build_base_power_rule(component)]


def _build_power_units_note(row: dict[str, object]) -> str:
    return (
        f"power_units is {row[SiennaStructField.POWER_UNITS]}; tz-oss-interop reads "
        f"{SiennaUnitSystem.NATURAL_UNITS.value} for a generator"
    )


def _build_power_units_rule(component: str) -> SkipRule:
    """The megawatts of a generator on another power basis are a share of a base power."""
    report = SkipReport(
        pipeline=SIENNA_TO_OSEMOSYS_PIPELINE,
        framework=Framework.SIENNA,
        component=component,
        name_col=SiennaGeneratorCol.NAME,
        reason="state a power basis this reader does not read",
        counted_noun=GENERATOR_COUNTED_NOUN,
        note=_build_power_units_note,
        attribute_col=SiennaStructField.POWER_UNITS,
    )
    keep = pl.col(SiennaStructField.POWER_UNITS) == SiennaUnitSystem.NATURAL_UNITS.value
    return SkipRule(keep, report)


def _build_base_power_rule(component: str) -> SkipRule:
    report = SkipReport(
        pipeline=SIENNA_TO_OSEMOSYS_PIPELINE,
        framework=Framework.SIENNA,
        component=component,
        name_col=SiennaGeneratorCol.NAME,
        reason=NO_BASE_POWER_REASON,
        counted_noun=GENERATOR_COUNTED_NOUN,
        note=NO_BASE_POWER_NOTE,
        attribute_col=SiennaGeneratorCol.BASE_POWER,
    )
    return SkipRule(pl.col(SiennaGeneratorCol.BASE_POWER) > 0, report)
