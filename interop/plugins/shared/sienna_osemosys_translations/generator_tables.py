"""The canonical parameter tables of the generators: the fleet, its flows and its hours.

`ResidualCapacity` is the base power of the generator, in megawatts, because the units of the
written model make one megawatt of capacity run the 8760 megawatt hours of a whole year.

`CapacityFactor` is the share of that fleet that the generator can use in one timeslice. The
share of 1 is the default of the parameter, so a generator that can use its whole fleet in
every hour gets no row.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import polars as pl

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import (
    UNIT_MW,
    UNIT_PER_UNIT,
    Framework,
    StagedTimeSeriesCol,
)
from interop.plugins.shared.osemosys_canonical.constants import (
    FUEL,
    OPERATING_MODE,
    REGION,
    TECHNOLOGY,
    TIMESLICE,
    VALUE_COL,
    YEAR,
    FlowParameter,
)
from interop.plugins.shared.osemosys_sienna_constants import (
    InvestmentParameter,
    SupplyParameter,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    NAME_SEPARATOR,
    NO_INVESTMENT,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.destination import (
    ParameterRows,
    append_parameter_rows,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_defaulted,
    build_derived,
    build_not_mapped,
    build_osemosys_parameter,
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_columns import (
    BASE_POWER_ATTRIBUTE,
    BASE_POWER_MW,
    CAPACITY_ATTRIBUTE,
    CAPACITY_MW,
    IS_BUILT,
    SOURCE_COMPONENT,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_flows import (
    PARAMETER,
    SOURCE_ATTRIBUTE,
    build_generator_flows,
)
from interop.plugins.shared.sienna_osemosys_translations.generators import GeneratorSources
from interop.plugins.shared.sienna_osemosys_translations.series import build_short_series
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
    UNHELD_NUMBER_WARNING,
    build_unheld_number_note,
    express_is_number_held,
)
from interop.plugins.shared.translation_runner import SkipReport, filter_component
from interop.plugins.shared.warning_text import name_a_few
from interop.ports.outbound.reporting import TranslationEvent

log = logging.getLogger(__name__)

# The share of its fleet that a generator can use in one timeslice.
SHARE = "share"
# The share that is the default of CapacityFactor, which needs no row of its own.
WHOLE_SHARE = 1.0
# The share of a timeslice that the series of a technology does not state.
_NO_SHARE = 0.0

# What one row of an activity ratio is keyed by, so the ports of one key sum.
_FLOW_KEYS = (REGION, TECHNOLOGY, FUEL, OPERATING_MODE)
# The suffix that the join gives the summed value of a key, beside the value of one port.
_SUM_SUFFIX = "_sum"
_SUMMED_VALUE = f"{VALUE_COL}{_SUM_SUFFIX}"
_FLOW_PARAMETERS = (
    FlowParameter.INPUT_ACTIVITY_RATIO,
    FlowParameter.OUTPUT_ACTIVITY_RATIO,
)
_GENERATOR_COMPONENT = "Generator"
_GENERATOR_COUNTED_NOUN = "generators"
_UNHELD_POWER_REASON = "state a base power that is no number of megawatts of the written model"
_UNHELD_POWER_NOTE = (
    "the base power of this generator is no number of megawatts that the written model holds, "
    "so no data file of it states the power"
)
_LARGE_SHARE_NOTE = (
    "the share of the fleet that one timeslice of this technology states comes to a number "
    "that the written model holds no row for, so it holds no share of this technology and its "
    "fleet alone bounds what it can make"
)
_LARGE_SHARE_WARNING = (
    "%s: %d technology(ies) state a share of the fleet that the written model cannot hold, so "
    "it holds no share of each: %s"
)
_NO_INVESTMENT_DERIVATION = (
    "0, because the base power of the generator is its fleet and the written model prices no "
    "new capacity of a generator, so a generator that a model could build would run at no cost"
)
_CAPACITY_DERIVATION = (
    "the base power of the generator, because one MW of capacity runs the 8760 MWh of a whole "
    "year in the units of the written model"
)
_WHOLE_RATIO_NOTE = (
    "no field of the Sienna system states how much of this fuel one unit of the activity of "
    "the technology puts out, so the leg writes that ratio as 1"
)
_FLOW_DERIVATION = "the ratio of the record, which already divides by the electricity ratio"
_SHARE_DERIVATION = (
    "the megawatts that the generator can put out in the hour of the timeslice / its base power"
)
_SHORT_SERIES_NOTE = (
    "the series of this generator states an hour for {covered} of the {whole} timeslices of "
    "the calendar, and a timeslice that it does not state would let the technology run at its "
    "whole fleet, so the written model holds a capacity factor of 0 in each of them"
)
_SHORT_SERIES_WARNING = (
    "%s: %d generator(s) state a series that covers fewer than the %d timeslices of the "
    "calendar, so the written model holds a capacity factor of 0 in each timeslice that the "
    "series leaves out: %s"
)
_UNRECOVERED_RATIO_NOTE = (
    "no Sienna field states the output_activity_ratio of the fuel that one unit of the "
    "activity of this technology puts out, so the leg writes that ratio as 1 and this value "
    "as the system states it"
)
_UNRECOVERED_RATIO_WARNING = (
    "%s: no Sienna field states the output_activity_ratio that one unit of the activity of a "
    "technology puts out, so the leg writes it as 1 for %d technology(ies): %s"
)


def set_generator_tables(
    state: State,
    sources: GeneratorSources,
    hours: pl.DataFrame,
    years: Sequence[int],
    recorder: ScopedRecorder,
) -> None:
    """Write the fleet, the flows and the hourly share of each technology, over every year."""
    held = sources.table
    if held.height == 0:
        return
    flows = build_generator_flows(sources, recorder)
    _set_residual_capacity(state, held, years, recorder)
    _set_no_investment(state, held, years, recorder)
    _set_activity_ratios(state, flows, years, recorder)
    _set_capacity_factor(state, sources, hours, years, recorder)
    _report_unrecovered_ratio(flows, held, recorder)


# --- the fleet ------------------------------------------------------------------


def _read_base_power_attribute(row: dict[str, Any]) -> str:
    """What the source calls the field that states the base power of one row.

    A row of a Sienna component states `base_power`, and a row of a `generator` record states
    `p_nom`, so the column of the table holds the name of the field.
    """
    return str(row[BASE_POWER_ATTRIBUTE])


# What a report says about each generator whose base power the written model holds no row of.
_POWER_REPORT = SkipReport(
    pipeline=SIENNA_TO_OSEMOSYS_PIPELINE,
    framework=Framework.SIENNA,
    component=_GENERATOR_COMPONENT,
    name_col=TECHNOLOGY,
    reason=_UNHELD_POWER_REASON,
    counted_noun=_GENERATOR_COUNTED_NOUN,
    note=_UNHELD_POWER_NOTE,
    attribute_col=BASE_POWER_MW,
    attribute_name=_read_base_power_attribute,
    attribute_unit=UNIT_MW,
)


def drop_unheld_capacity(generators: pl.DataFrame, recorder: ScopedRecorder) -> pl.DataFrame:
    """Each generator whose base power a data file of the written model states.

    A base power that is not finite reaches the data file as `inf`, which GNU MathProg refuses
    as no numeric data.
    """
    held, _ = filter_component(generators, _express_is_held_capacity(), _POWER_REPORT, recorder)
    return held


def _express_is_held_capacity() -> pl.Expr:
    """Whether a data file of the written model states the base power of the row."""
    return express_is_number_held(BASE_POWER_MW)


def _set_no_investment(
    state: State, generators: pl.DataFrame, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    """No generator of a fleet builds, because the model prices no new capacity of one.

    The leg writes a dispatch model, and `CapitalCost` takes its default of 0 where no record
    states a cost, so a model that could build a generator would build it at no cost. A record
    that states `p_nom_extendable` true is one that the source model builds itself, either the
    producer that the forward leg relayed or a technology that the source model builds at no
    cost, so that one builds and takes no limit.
    """
    held = generators.filter(~pl.col(IS_BUILT))
    rows = _list_no_investment_rows(held, years)
    append_parameter_rows(state, InvestmentParameter.MAX_CAPACITY_INVESTMENT, rows)
    _record_no_investment(held, recorder)


def _list_no_investment_rows(held: pl.DataFrame, years: Sequence[int]) -> ParameterRows:
    """A limit of 0 on what each generator of the fleet builds, in each year of the model."""
    return [
        {REGION: row[REGION], TECHNOLOGY: row[TECHNOLOGY], YEAR: year, VALUE_COL: NO_INVESTMENT}
        for row in held.iter_rows(named=True)
        for year in years
    ]


def _record_no_investment(held: pl.DataFrame, recorder: ScopedRecorder) -> None:
    """One event for each generator of the fleet that the written model builds nothing of."""
    for row in held.iter_rows(named=True):
        source = _build_source(row, row[BASE_POWER_ATTRIBUTE], row[BASE_POWER_MW], UNIT_MW)
        destination = build_osemosys_parameter(
            InvestmentParameter.MAX_CAPACITY_INVESTMENT, _build_name(row), NO_INVESTMENT, UNIT_MW
        )
        recorder.append(build_derived([source], [destination], _NO_INVESTMENT_DERIVATION))


def _set_residual_capacity(
    state: State, generators: pl.DataFrame, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    rows = _list_capacity_rows(generators, years)
    append_parameter_rows(state, SupplyParameter.RESIDUAL_CAPACITY, rows)
    _record_capacities(generators, recorder)


def _list_capacity_rows(generators: pl.DataFrame, years: Sequence[int]) -> ParameterRows:
    return [
        {
            REGION: row[REGION],
            TECHNOLOGY: row[TECHNOLOGY],
            YEAR: year,
            VALUE_COL: row[BASE_POWER_MW],
        }
        for row in generators.iter_rows(named=True)
        for year in years
    ]


def _record_capacities(generators: pl.DataFrame, recorder: ScopedRecorder) -> None:
    for row in generators.iter_rows(named=True):
        source = _build_source(row, row[BASE_POWER_ATTRIBUTE], row[BASE_POWER_MW], UNIT_MW)
        destination = build_osemosys_parameter(
            SupplyParameter.RESIDUAL_CAPACITY, _build_name(row), row[BASE_POWER_MW], UNIT_MW
        )
        recorder.append(build_derived([source], [destination], _CAPACITY_DERIVATION))


# --- the flows ------------------------------------------------------------------


def _set_activity_ratios(
    state: State, flows: pl.DataFrame, years: Sequence[int], recorder: ScopedRecorder
) -> None:
    for parameter in _FLOW_PARAMETERS:
        stated = flows.filter(pl.col(PARAMETER) == parameter)
        keyed = _build_keyed_flows(stated)
        written = keyed.filter(_express_is_held_flow().fill_null(value=False))
        append_parameter_rows(state, parameter, _list_flow_rows(written, years))
        _record_flows(_report_unheld_flows(stated, keyed, recorder), parameter, recorder)


def _express_is_held_flow() -> pl.Expr:
    """Whether a data file of the written model states the summed ratio of one key."""
    return express_is_number_held(VALUE_COL)


def _report_unheld_flows(
    stated: pl.DataFrame, keyed: pl.DataFrame, recorder: ScopedRecorder
) -> pl.DataFrame:
    """The ports of each key that the written model holds, with a report for every other port.

    Two ports of one key sum, so two ratios that each fit a double can come to one that does
    not. The whole key then reaches no row, and each port of it takes a `NOT_MAPPED` that names
    the sum, because no port of the key reaches the written model.
    """
    unheld = keyed.filter(~_express_is_held_flow().fill_null(value=False))
    if unheld.height == 0:
        return stated
    dropped = stated.join(unheld, on=_FLOW_KEYS, how="inner", suffix=_SUM_SUFFIX)
    for row in dropped.iter_rows(named=True):
        recorder.append(_build_unheld_flow_event(row))
    names = [_build_flow_name(row) for row in unheld.iter_rows(named=True)]
    log.warning(UNHELD_NUMBER_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))
    return stated.join(unheld.select(_FLOW_KEYS), on=_FLOW_KEYS, how="anti")


def _build_unheld_flow_event(row: dict[str, Any]) -> TranslationEvent:
    """The event of one port of a key that the written model holds no row of.

    A port that no Sienna field states is one whose ratio the leg fixed itself, so the event
    names the row of the written model that the key reached no row of.
    """
    note = build_unheld_number_note(str(row[PARAMETER]), row[_SUMMED_VALUE])
    destination = build_osemosys_parameter(
        str(row[PARAMETER]), _build_flow_name(row), row[_SUMMED_VALUE], UNIT_PER_UNIT
    )
    if row[SOURCE_ATTRIBUTE] is None:
        return build_not_mapped([], note, destinations=[destination])
    source = _build_source(row, row[SOURCE_ATTRIBUTE], row[VALUE_COL], UNIT_PER_UNIT)
    return build_not_mapped([source], note, destinations=[destination])


def _build_keyed_flows(stated: pl.DataFrame) -> pl.DataFrame:
    """One row for each key of the parameter, whose value is the sum of the ports of that key.

    An activity ratio states how much of one fuel one unit of the activity of a mode moves, and
    two ports of one technology can name one fuel of one region: a port on `R1` and a port on
    `R1/electricity` both reach the electricity of `R1`. An OSeMOSYS file holds one row for one
    key, so the values of the two ports sum. Each port keeps the event of its own value.
    """
    if stated.height == 0:
        return stated
    return stated.group_by(_FLOW_KEYS, maintain_order=True).agg(pl.col(VALUE_COL).sum())


def _list_flow_rows(stated: pl.DataFrame, years: Sequence[int]) -> ParameterRows:
    return [
        {
            REGION: row[REGION],
            TECHNOLOGY: row[TECHNOLOGY],
            FUEL: row[FUEL],
            OPERATING_MODE: row[OPERATING_MODE],
            YEAR: year,
            VALUE_COL: row[VALUE_COL],
        }
        for row in stated.iter_rows(named=True)
        for year in years
    ]


def _record_flows(stated: pl.DataFrame, parameter: str, recorder: ScopedRecorder) -> None:
    """One event for each flow, which a record states or which the electricity ratio fixes."""
    for row in stated.iter_rows(named=True):
        destination = build_osemosys_parameter(
            parameter, _build_flow_name(row), row[VALUE_COL], UNIT_PER_UNIT
        )
        if row[SOURCE_ATTRIBUTE] is None:
            recorder.append(build_defaulted([destination], _WHOLE_RATIO_NOTE))
            continue
        source = _build_source(row, row[SOURCE_ATTRIBUTE], row[VALUE_COL], UNIT_PER_UNIT)
        recorder.append(build_derived([source], [destination], _FLOW_DERIVATION))


# --- the hours ------------------------------------------------------------------


def _set_capacity_factor(
    state: State,
    sources: GeneratorSources,
    hours: pl.DataFrame,
    years: Sequence[int],
    recorder: ScopedRecorder,
) -> None:
    if hours.height == 0:
        return
    short = _report_short_series(sources, hours, recorder)
    built = _build_shares(sources, hours, short)
    shares = _drop_large_shares(built, sources.table, recorder)
    append_parameter_rows(state, SupplyParameter.CAPACITY_FACTOR, _list_share_rows(shares, years))
    _record_shares(shares, sources.table, recorder)


def _drop_large_shares(
    shares: pl.DataFrame, generators: pl.DataFrame, recorder: ScopedRecorder
) -> pl.DataFrame:
    """The shares of each technology that the model file can multiply by 8760.

    `CAa4_Constraint_Capacity` multiplies the share of a timeslice by the 8760 of
    `CapacityToActivityUnit`, so a share that the written model holds no row for stops GNU
    MathProg. A timeslice with no row takes the default share of the whole fleet, so the leg
    drops every share of that one technology rather than the one share.
    """
    large = ~express_is_number_held(SHARE)
    named = shares.filter(large.any().over(REGION, TECHNOLOGY)).select(REGION, TECHNOLOGY).unique()
    if named.height == 0:
        return shares
    _report_large_shares(named, generators, recorder)
    return shares.join(named, on=[REGION, TECHNOLOGY], how="anti")


def _report_large_shares(
    named: pl.DataFrame, generators: pl.DataFrame, recorder: ScopedRecorder
) -> None:
    """One `NOT_MAPPED` event for each technology whose share the model file overflows."""
    unheld = generators.join(named, on=[REGION, TECHNOLOGY], how="semi")
    for row in unheld.iter_rows(named=True):
        source = _build_source(row, row[BASE_POWER_ATTRIBUTE], row[BASE_POWER_MW], UNIT_MW)
        recorder.append(build_not_mapped([source], _LARGE_SHARE_NOTE))
    names = unheld[TECHNOLOGY].to_list()
    log.warning(_LARGE_SHARE_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names))


def _report_short_series(
    sources: GeneratorSources, hours: pl.DataFrame, recorder: ScopedRecorder
) -> list[str]:
    """Name each series that states an hour for fewer timeslices than the calendar holds.

    A timeslice that such a series does not state takes the default `CapacityFactor` of 1, so
    the written model would let the technology run at its whole fleet in it. The leg writes a
    share of 0 in each such timeslice and says what that costs.
    """
    short = build_short_series(sources.series, hours, StagedTimeSeriesCol.COMPONENT, TIMESLICE)
    if not short:
        return []
    whole = hours.select(pl.col(TIMESLICE).n_unique()).item()
    behind = {row[TECHNOLOGY]: row for row in sources.table.iter_rows(named=True)}
    for event in _list_short_events(short, behind, whole):
        recorder.append(event)
    _warn_about_short_series([name for name in sorted(short) if name in behind], whole)
    return sorted(short)


def _list_short_events(
    short: Mapping[str, int], behind: Mapping[str, dict[str, Any]], whole: int
) -> list[TranslationEvent]:
    """One event for each technology whose series the generator table holds a row of."""
    return [
        _build_short_event(behind[name], covered, whole)
        for name, covered in sorted(short.items())
        if name in behind
    ]


def _build_short_event(row: dict[str, Any], covered: int, whole: int) -> TranslationEvent:
    """The `NOT_MAPPED` event of one technology whose series states too few hours."""
    source = _build_source(row, row[CAPACITY_ATTRIBUTE], row[CAPACITY_MW], UNIT_MW)
    return build_not_mapped([source], _SHORT_SERIES_NOTE.format(covered=covered, whole=whole))


def _warn_about_short_series(reported: Sequence[str], whole: int) -> None:
    """One warning naming the technologies that the report names, and no other series."""
    if not reported:
        return
    log.warning(
        _SHORT_SERIES_WARNING,
        SIENNA_TO_OSEMOSYS_PIPELINE,
        len(reported),
        whole,
        name_a_few(reported),
    )


def _build_shares(
    sources: GeneratorSources, hours: pl.DataFrame, short: Sequence[str]
) -> pl.DataFrame:
    """One row for each technology and each timeslice, with the share of the fleet it can use.

    A share is megawatts over the fleet of the technology, so a technology that a model must
    build first has no share and `AvailabilityFactor` alone bounds what it can make.

    A share of the whole fleet is what the default of the parameter holds, so a technology
    whose every share is the whole fleet writes no row at all: a flat fleet of 10,000
    technologies over 8,760 hours would otherwise hold 87,600,000 rows that no row of the
    written model comes from. A technology that writes a row writes one for each timeslice, so
    no timeslice of it takes the default of 1 by accident.
    """
    fleets = _list_fleets(sources)
    shaped = pl.concat([_build_shaped(fleets, hours), _build_flat(fleets, hours)])
    held = shaped.select(REGION, TECHNOLOGY, TIMESLICE, SHARE)
    return (
        _fill_short_series(held, fleets, hours, short)
        .filter((pl.col(SHARE) != WHOLE_SHARE).any().over(REGION, TECHNOLOGY))
        .collect()
    )


def _fill_short_series(
    shares: pl.LazyFrame,
    fleets: GeneratorSources,
    hours: pl.DataFrame,
    short: Sequence[str],
) -> pl.LazyFrame:
    """A share of 0 in each timeslice that the series of a short technology does not state.

    A series that shares no hour with the calendar reaches no share at all, so the technology
    takes a share of 0 in every timeslice and runs nowhere in the written model.
    """
    if not short:
        return shares
    held = shares.filter(~pl.col(TECHNOLOGY).is_in(short))
    filled = _build_filled_shares(shares, fleets, hours, short)
    return pl.concat([held, filled])


def _build_filled_shares(
    shares: pl.LazyFrame,
    fleets: GeneratorSources,
    hours: pl.DataFrame,
    short: Sequence[str],
) -> pl.LazyFrame:
    """One row for each timeslice of each short technology, at the share that it states or 0."""
    return (
        fleets.table.lazy()
        .filter(pl.col(TECHNOLOGY).is_in(short))
        .select(REGION, TECHNOLOGY)
        .unique()
        .join(hours.lazy().select(TIMESLICE).unique(), how="cross")
        .join(shares, on=[REGION, TECHNOLOGY, TIMESLICE], how="left")
        .with_columns(pl.col(SHARE).fill_null(_NO_SHARE))
    )


def _list_fleets(sources: GeneratorSources) -> GeneratorSources:
    """The technologies whose fleet is above 0, which is what a share divides by."""
    return replace(sources, table=sources.table.filter(pl.col(BASE_POWER_MW) > 0))


def _build_shaped(sources: GeneratorSources, hours: pl.DataFrame) -> pl.LazyFrame:
    """The share of each hour of a generator that states a series, by the timeslice of that
    hour."""
    scales = sources.table.lazy().select(TECHNOLOGY, REGION, CAPACITY_MW, BASE_POWER_MW)
    share = pl.col(StagedTimeSeriesCol.VALUE) * pl.col(CAPACITY_MW) / pl.col(BASE_POWER_MW)
    return (
        sources.series.join(hours.lazy(), on=StagedTimeSeriesCol.SNAPSHOT, how="inner")
        .join(scales, left_on=StagedTimeSeriesCol.COMPONENT, right_on=TECHNOLOGY, how="inner")
        .select(
            pl.col(REGION),
            pl.col(StagedTimeSeriesCol.COMPONENT).alias(TECHNOLOGY),
            pl.col(TIMESLICE),
            share.alias(SHARE),
        )
    )


def _build_flat(sources: GeneratorSources, hours: pl.DataFrame) -> pl.LazyFrame:
    """The one share that a generator with no series can use in every timeslice of the year."""
    shaped = _list_shaped_generators(sources.series)
    flat = sources.table.lazy().filter(~pl.col(TECHNOLOGY).is_in(shaped))
    share = pl.col(CAPACITY_MW) / pl.col(BASE_POWER_MW)
    return flat.join(hours.lazy().select(TIMESLICE), how="cross").select(
        pl.col(REGION), pl.col(TECHNOLOGY), pl.col(TIMESLICE), share.alias(SHARE)
    )


def _list_shaped_generators(series: pl.LazyFrame) -> list[str]:
    """Each generator that states a series, read as an aggregate of the series column."""
    named = series.select(pl.col(StagedTimeSeriesCol.COMPONENT).unique()).collect()
    return named[StagedTimeSeriesCol.COMPONENT].to_list()


def _list_share_rows(shares: pl.DataFrame, years: Sequence[int]) -> ParameterRows:
    return [
        {
            REGION: row[REGION],
            TECHNOLOGY: row[TECHNOLOGY],
            TIMESLICE: row[TIMESLICE],
            YEAR: year,
            VALUE_COL: row[SHARE],
        }
        for row in shares.iter_rows(named=True)
        for year in years
    ]


def _record_shares(
    shares: pl.DataFrame, generators: pl.DataFrame, recorder: ScopedRecorder
) -> None:
    """One event for each technology, because a model of 8760 hours holds 8760 of its shares."""
    written = shares.select(REGION, TECHNOLOGY).unique()
    for row in generators.join(written, on=[REGION, TECHNOLOGY], how="semi").iter_rows(named=True):
        source = _build_source(row, row[CAPACITY_ATTRIBUTE], row[CAPACITY_MW], UNIT_MW)
        destination = build_osemosys_parameter(
            SupplyParameter.CAPACITY_FACTOR, _build_name(row), None, UNIT_PER_UNIT
        )
        recorder.append(build_derived([source], [destination], _SHARE_DERIVATION))


# --- what the electricity output ratio took with it -----------------------------


def _report_unrecovered_ratio(
    flows: pl.DataFrame, generators: pl.DataFrame, recorder: ScopedRecorder
) -> None:
    """One event for each technology whose electricity output ratio no record states.

    A technology whose record states that ratio needs no report, because the leg writes the
    ratio that the record states and scales nothing.
    """
    unheld = generators.filter(pl.col(TECHNOLOGY).is_in(_list_unstated_ratios(flows)))
    for row in unheld.iter_rows(named=True):
        source = _build_source(row, row[BASE_POWER_ATTRIBUTE], row[BASE_POWER_MW], UNIT_MW)
        recorder.append(build_not_mapped([source], _UNRECOVERED_RATIO_NOTE))
    if unheld.height == 0:
        return
    names = unheld[TECHNOLOGY].to_list()
    log.warning(
        _UNRECOVERED_RATIO_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names)
    )


def _list_unstated_ratios(flows: pl.DataFrame) -> list[str]:
    """Each technology that puts a fuel out at a ratio no field of the system states."""
    defaulted = flows.filter(
        (pl.col(PARAMETER) == FlowParameter.OUTPUT_ACTIVITY_RATIO)
        & pl.col(SOURCE_ATTRIBUTE).is_null()
    )
    return defaulted[TECHNOLOGY].unique().to_list()


# --- the tables and the names they take -----------------------------------------


def _build_source(row: dict[str, Any], attribute: str, value: Any, unit: str) -> Any:
    return build_sienna_source(
        row[SOURCE_COMPONENT], row[TECHNOLOGY], attribute, value=value, unit=unit
    )


def _build_name(row: dict[str, Any]) -> str:
    """A technology is keyed by its region, so an event names it `<region>/<technology>`."""
    return f"{row[REGION]}{NAME_SEPARATOR}{row[TECHNOLOGY]}"


def _build_flow_name(row: dict[str, Any]) -> str:
    """A flow is keyed by its fuel and its mode too, so an event names all four."""
    parts = (row[REGION], row[TECHNOLOGY], row[FUEL], row[OPERATING_MODE])
    return NAME_SEPARATOR.join(parts)
