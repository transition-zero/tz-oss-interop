"""Sienna line -> one OSeMOSYS technology with one mode in each direction.

A Sienna line moves electricity from one bus to another. OSeMOSYS moves a fuel with a
technology that takes the fuel of the first bus in and puts the fuel of the second bus out, at
one operating mode, so each line becomes one technology with one mode for each direction that
it can carry power.

OSeMOSYS gives one capacity to the whole technology and shares it among its modes. So the
capacity is the megawatts that the larger direction carries, and the input ratio of each mode
is the share of that capacity that its own direction carries. The forward leg wrote the loss of
the line as 1 less the output ratio over the input ratio, so the output ratio of each mode is
its input ratio times 1 less the loss.

OSeMOSYS keys a technology and each of its activity ratios by one region. A line whose two
buses balance in two regions therefore reaches no technology.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, NamedTuple

import polars as pl

from interop.core.extensions import ControllableLineExtension, ExtensionLookup
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import (
    UNIT_DOLLARS_PER_MWH,
    UNIT_MW,
    UNIT_PER_UNIT,
    Framework,
)
from interop.plugins.shared.osemosys_canonical.constants import (
    FUEL,
    OPERATING_MODE,
    REGION,
    TECHNOLOGY,
    FlowParameter,
)
from interop.plugins.shared.osemosys_sienna_constants import (
    InvestmentParameter,
    SupplyParameter,
)
from interop.plugins.shared.sienna_constants import (
    SiennaACBusCol,
    SiennaLineCol,
    SiennaLinkCol,
    SiennaStructField,
    SiennaTable,
    SiennaUnitSystem,
)
from interop.plugins.shared.sienna_hvdc_flow import HvdcFlowBounds, build_hvdc_flow_bounds
from interop.plugins.shared.sienna_osemosys_translations.buses import (
    BUS_ID,
    build_bus_ids,
    find_bus_members,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    NO_INVESTMENT,
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import build_sienna_source
from interop.plugins.shared.sienna_osemosys_translations.generator_modes import (
    build_held_mode,
    build_unclaimed_mode,
    list_mode_records,
)
from interop.plugins.shared.sienna_osemosys_translations.line_columns import (
    AVAILABILITY,
    CONSTANT_LOSS_ATTRIBUTE,
    CONSTANT_LOSS_MW,
    DESTINATION_FUEL,
    DESTINATION_REGION,
    EFFICIENCY,
    FORWARD_LIMIT_ATTRIBUTE,
    FORWARD_MODE,
    FORWARD_MW,
    IS_STAND_IN,
    LINE_COUNTED_NOUN,
    LINE_MAPPED_FIELDS,
    LINES_SCHEMA,
    LOSS_ATTRIBUTE,
    MARGINAL_COST_MWH,
    MODE_COUNT,
    POWER_BASIS,
    RATING_ATTRIBUTE,
    RECORD_AVAILABILITY_ATTRIBUTE,
    RECORD_COST_ATTRIBUTE,
    RECORD_MODES_ATTRIBUTE,
    RECORD_STAND_IN_ATTRIBUTE,
    REVERSE_LIMIT_ATTRIBUTE,
    REVERSE_MODE,
    REVERSE_MW,
    SOURCE_COMPONENT,
    SOURCE_FUEL,
    SOURCE_REGION,
    WANTS_COMPONENT_BASE,
)
from interop.plugins.shared.sienna_osemosys_translations.written_values import (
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
from interop.ports.outbound.reporting import SourceField

# The staged table of each Sienna branch type, and whether its rating is a share.
_STAGED_TABLES = ((SiennaTable.LINES, True), (SiennaTable.LINKS, False))
# The whole share of a capacity, which is the default of AvailabilityFactor.
_WHOLE_SHARE = 1.0
# The loss of a line that states no loss curve.
_NO_LOSS = 0.0

_CAPACITY_DERIVATION = (
    "the megawatts that the larger direction of the line carries / the share of its capacity "
    "that the line may use, because OSeMOSYS gives one capacity to the whole technology"
)
_AVAILABILITY_DERIVATION = (
    "the share of its capacity that the line may use, which Sienna holds inside its flow limit"
)
_INPUT_DERIVATION = (
    "the megawatts that this direction carries / the megawatts that the larger direction "
    "carries, because the two directions share one capacity"
)
_OUTPUT_DERIVATION = (
    "the input ratio of this direction x 1 less the loss of the line, because the forward leg "
    "wrote the loss as 1 less the output ratio over the input ratio"
)
_COST_DERIVATION = (
    "the cost of one MWh that the line sends x the input activity ratio of the forward mode, "
    "because OSeMOSYS charges the cost against one unit of the activity of that mode and one "
    "unit sends that ratio of a MWh"
)

_STAND_IN_NOTE = (
    "the record states that the rating of the line never binds, so the written model states "
    "no capacity and OSeMOSYS builds what the flow needs at no cost"
)
_MODES_NOTE = (
    "the Sienna system holds each mode of the line that puts out electricity and takes none "
    "in as a generator of its own, so writing the operating_modes of the record on the line "
    "would count that mode twice"
)
_CONSTANT_LOSS_NOTE = (
    "OSeMOSYS states the loss of a technology as the quotient of two activity ratios, which "
    "is a share of the flow and not a fixed number of megawatts"
)
_TWO_REGIONS_NOTE = (
    "OSeMOSYS keys a technology by one region and each activity ratio of that technology by "
    "the same region, so a line whose two buses balance in two regions has no one region to "
    "run in"
)
_NO_FLOW_NOTE = (
    "a technology of no capacity moves nothing, so the written model holds no technology for "
    "a line that carries no power either way"
)
_NO_INVESTMENT_DERIVATION = (
    "0, because the rating of the line is what it can carry and the written model prices no "
    "new capacity of a line, so a line that a model could build would carry more at no cost"
)
_NO_AVAILABILITY_NOTE = (
    "the capacity of the technology is the megawatts that the line carries / the share of the "
    "time that it is available, which a share of 0 states no capacity for"
)
_POWER_UNITS_NOTE = (
    "power_units is {units}; tz-oss-interop reads {wanted} for a {component}, whose rating is "
    "a share of its base power"
)


class BusEnd(NamedTuple):
    """One end of a line: the OSeMOSYS region and fuel that its bus balances."""

    region: str
    fuel: str


class SkippedAttribute(NamedTuple):
    """The column a report turns on, the field the source calls it and the unit it states."""

    column: str
    name: str
    unit: str | None = None


class Direction(NamedTuple):
    """One direction of a line: what it carries, the fuels it joins and the field behind it."""

    carried_mw: float
    mode: str
    taken_fuel: str
    sent_fuel: str
    limit_attribute: str


@dataclass(frozen=True)
class LineSources:
    """The values that the lines of the system state, and the lines that stated them."""

    values: WrittenValues
    table: pl.DataFrame


def build_line_sources(
    state: State, records: ExtensionLookup[ControllableLineExtension], recorder: ScopedRecorder
) -> LineSources:
    """Each line of the system, as the values of the written model that it states."""
    table = _list_lines(state, records, recorder)
    values = [value for row in table.iter_rows(named=True) for value in _list_values(row)]
    return LineSources(WrittenValues(tuple(values), ()), table)


# --- the lines that reach the model ---------------------------------------------


def _list_lines(
    state: State, records: ExtensionLookup[ControllableLineExtension], recorder: ScopedRecorder
) -> pl.DataFrame:
    """Each Sienna line that the leg can read, keyed by the region of its two buses."""
    members = find_bus_members(state)
    if members is None:
        return pl.DataFrame(schema=LINES_SCHEMA)
    ends = _build_ends_by_id(state, members)
    rows = [
        _build_row(row, ends, records)
        for table, wants_share in _STAGED_TABLES
        for row in _read_staged(state, table, wants_share=wants_share)
    ]
    return _drop_by_component(pl.DataFrame(rows, schema=LINES_SCHEMA), recorder)


def _read_staged(state: State, table: str, *, wants_share: bool) -> list[dict[str, Any]]:
    """The rows of one staged branch table, each told whether its rating is a share."""
    staged = state.source_topology.get(table)
    if staged is None:
        return []
    return [
        {**row, WANTS_COMPONENT_BASE: wants_share} for row in staged.collect().iter_rows(named=True)
    ]


def _build_ends_by_id(state: State, members: pl.DataFrame) -> dict[int, BusEnd]:
    """The region and the fuel of each Sienna bus, by the id a line names it under.

    Every id that a line names reaches a bus, because the system reader drops a row that
    refers to no row that it keeps.
    """
    joined = build_bus_ids(state).join(members, on=SiennaACBusCol.NAME, how="inner")
    return {row[BUS_ID]: BusEnd(row[REGION], row[FUEL]) for row in joined.iter_rows(named=True)}


def _build_row(
    row: dict[str, Any],
    ends: dict[int, BusEnd],
    records: ExtensionLookup[ControllableLineExtension],
) -> dict[str, Any]:
    name = str(row[SiennaLineCol.NAME])
    record = records.get_fields(name, LINE_MAPPED_FIELDS)
    modes = list_mode_records(record)
    forward_mode = build_held_mode(modes)
    source = ends[row[SiennaLineCol.BUS0]]
    destination = ends[row[SiennaLineCol.BUS1]]
    bounds = _build_flow_bounds(row)
    return {
        TECHNOLOGY: name,
        REGION: source.region,
        SOURCE_REGION: source.region,
        SOURCE_FUEL: source.fuel,
        DESTINATION_REGION: destination.region,
        DESTINATION_FUEL: destination.fuel,
        FORWARD_MW: bounds.maximum,
        REVERSE_MW: -bounds.minimum,
        EFFICIENCY: _WHOLE_SHARE - _build_loss_term(row, SiennaStructField.PROPORTIONAL_TERM),
        CONSTANT_LOSS_MW: _build_loss_term(row, SiennaStructField.CONSTANT_TERM),
        AVAILABILITY: record.p_max_pu,
        MARGINAL_COST_MWH: record.marginal_cost,
        IS_STAND_IN: bool(record.has_stand_in_limit),
        MODE_COUNT: len(modes),
        FORWARD_MODE: forward_mode,
        REVERSE_MODE: build_unclaimed_mode({forward_mode, *(mode.mode for mode in modes)}),
        SOURCE_COMPONENT: str(row[SiennaLineCol.SIENNA_TYPE]),
        WANTS_COMPONENT_BASE: row[WANTS_COMPONENT_BASE],
        POWER_BASIS: row[SiennaLineCol.POWER_UNITS],
    }


def _build_flow_bounds(row: dict[str, Any]) -> HvdcFlowBounds:
    """The megawatts that the line carries each way, as its own Sienna type states them."""
    if row[WANTS_COMPONENT_BASE]:
        rating_mw = float(row[SiennaLineCol.RATING]) * float(row[SiennaLineCol.BASE_POWER])
        return HvdcFlowBounds(minimum=-rating_mw, maximum=rating_mw)
    return build_hvdc_flow_bounds(row)


def _build_loss_term(row: dict[str, Any], term: str) -> float:
    """One term of the loss curve of the line, which a Sienna Line states none of."""
    curve = (row.get(SiennaLinkCol.LOSS) or {}).get(SiennaStructField.VALUE_CURVE) or {}
    data = curve.get(SiennaStructField.FUNCTION_DATA) or {}
    stated = data.get(term)
    return _NO_LOSS if stated is None else float(stated)


def _drop_by_component(table: pl.DataFrame, recorder: ScopedRecorder) -> pl.DataFrame:
    """One Sienna type at a time, so each report names the type of the line that it reads."""
    kept = [
        _drop_one_component(part, str(component), recorder)
        for (component,), part in table.group_by(SOURCE_COMPONENT, maintain_order=True)
    ]
    return pl.concat(kept) if kept else table


def _drop_one_component(
    part: pl.DataFrame, component: str, recorder: ScopedRecorder
) -> pl.DataFrame:
    kept = drop_skipped(part, _list_skip_rules(component), recorder)
    for condition, report in _list_not_mapped_rules(component):
        report_not_mapped(kept, condition, report, recorder)
    return kept


# --- the values of one line -----------------------------------------------------


def _list_values(row: dict[str, Any]) -> Iterator[WrittenValue]:
    """The capacity of the technology, its availability, its flows and what its activity
    costs."""
    if not row[IS_STAND_IN]:
        yield _build_capacity_value(row)
        yield _build_no_investment_value(row)
    if row[AVAILABILITY] is not None:
        yield _build_availability_value(row)
    for direction in _list_directions(row):
        yield from _list_flow_values(row, direction)
    if row[MARGINAL_COST_MWH] is not None:
        yield _build_cost_value(row)


def _build_capacity_value(row: dict[str, Any]) -> WrittenValue:
    peak_mw = _choose_peak_mw(row)
    stated = StatedField(_choose_peak_attribute(row), peak_mw, UNIT_MW)
    return WrittenValue(
        SupplyParameter.RESIDUAL_CAPACITY,
        {REGION: row[REGION], TECHNOLOGY: row[TECHNOLOGY]},
        peak_mw / _build_availability(row),
        UNIT_MW,
        _build_source(row, stated),
        _CAPACITY_DERIVATION,
    )


def _build_no_investment_value(row: dict[str, Any]) -> WrittenValue:
    """The line builds nothing, because the default of the parameter is no limit.

    The rating of the line is what it can carry, and the written model prices no new capacity
    of a line, so a line that a model could build would carry more power at no cost.
    """
    peak_mw = _choose_peak_mw(row)
    stated = StatedField(_choose_peak_attribute(row), peak_mw, UNIT_MW)
    return WrittenValue(
        InvestmentParameter.MAX_CAPACITY_INVESTMENT,
        {REGION: row[REGION], TECHNOLOGY: row[TECHNOLOGY]},
        NO_INVESTMENT,
        UNIT_MW,
        _build_source(row, stated),
        _NO_INVESTMENT_DERIVATION,
    )


def _build_availability_value(row: dict[str, Any]) -> WrittenValue:
    stated = StatedField(RECORD_AVAILABILITY_ATTRIBUTE, row[AVAILABILITY], UNIT_PER_UNIT)
    return WrittenValue(
        SupplyParameter.AVAILABILITY_FACTOR,
        {REGION: row[REGION], TECHNOLOGY: row[TECHNOLOGY]},
        float(row[AVAILABILITY]),
        UNIT_PER_UNIT,
        _build_source(row, stated),
        _AVAILABILITY_DERIVATION,
    )


def _build_cost_value(row: dict[str, Any]) -> WrittenValue:
    """The cost of one unit of the activity of the forward mode, which sends its input ratio.

    The two directions of a line share one capacity, so the direction that carries less than
    the peak takes less than a whole MWh for each unit of its activity.
    """
    stated = StatedField(RECORD_COST_ATTRIBUTE, row[MARGINAL_COST_MWH], UNIT_DOLLARS_PER_MWH)
    keys = {REGION: row[REGION], TECHNOLOGY: row[TECHNOLOGY], OPERATING_MODE: row[FORWARD_MODE]}
    share = float(row[FORWARD_MW]) / _choose_peak_mw(row)
    return WrittenValue(
        SupplyParameter.VARIABLE_OPERATION_COST,
        keys,
        float(row[MARGINAL_COST_MWH]) * share,
        UNIT_DOLLARS_PER_MWH,
        _build_source(row, stated),
        _COST_DERIVATION,
    )


# --- the two flows of each direction --------------------------------------------


def _list_directions(row: dict[str, Any]) -> Iterator[Direction]:
    """The direction forward, and the direction back where the line carries power back."""
    yield Direction(
        float(row[FORWARD_MW]),
        row[FORWARD_MODE],
        row[SOURCE_FUEL],
        row[DESTINATION_FUEL],
        _choose_limit_attribute(row, FORWARD_LIMIT_ATTRIBUTE),
    )
    if row[REVERSE_MW] > 0:
        yield Direction(
            float(row[REVERSE_MW]),
            row[REVERSE_MODE],
            row[DESTINATION_FUEL],
            row[SOURCE_FUEL],
            _choose_limit_attribute(row, REVERSE_LIMIT_ATTRIBUTE),
        )


def _list_flow_values(row: dict[str, Any], direction: Direction) -> Iterator[WrittenValue]:
    """What one unit of the activity of one direction takes in and puts out."""
    share = direction.carried_mw / _choose_peak_mw(row)
    taken = StatedField(direction.limit_attribute, direction.carried_mw, UNIT_MW)
    yield _build_flow_value(
        row,
        FlowParameter.INPUT_ACTIVITY_RATIO,
        direction.taken_fuel,
        direction.mode,
        share,
        taken,
        _INPUT_DERIVATION,
    )
    yield _build_flow_value(
        row,
        FlowParameter.OUTPUT_ACTIVITY_RATIO,
        direction.sent_fuel,
        direction.mode,
        share * float(row[EFFICIENCY]),
        _build_output_field(row, direction),
        _OUTPUT_DERIVATION,
    )


def _build_flow_value(
    row: dict[str, Any],
    parameter: str,
    fuel: str,
    mode: str,
    ratio: float,
    stated: StatedField,
    derivation: str,
) -> WrittenValue:
    keys = {REGION: row[REGION], TECHNOLOGY: row[TECHNOLOGY], FUEL: fuel, OPERATING_MODE: mode}
    return WrittenValue(
        parameter, keys, ratio, UNIT_PER_UNIT, _build_source(row, stated), derivation
    )


# --- what the two Sienna types state differently --------------------------------


def _choose_peak_mw(row: dict[str, Any]) -> float:
    """The megawatts that the larger direction of the line carries."""
    return max(float(row[FORWARD_MW]), float(row[REVERSE_MW]))


def _build_availability(row: dict[str, Any]) -> float:
    return _WHOLE_SHARE if row[AVAILABILITY] is None else float(row[AVAILABILITY])


def _choose_peak_attribute(row: dict[str, Any]) -> str:
    """The field that states the megawatts of the larger direction of the line."""
    if row[FORWARD_MW] >= row[REVERSE_MW]:
        return _choose_limit_attribute(row, FORWARD_LIMIT_ATTRIBUTE)
    return _choose_limit_attribute(row, REVERSE_LIMIT_ATTRIBUTE)


def _choose_limit_attribute(row: dict[str, Any], attribute: str) -> str:
    """The flow limit field of one direction, or the rating that a Line states instead."""
    return RATING_ATTRIBUTE if row[WANTS_COMPONENT_BASE] else attribute


def _build_output_field(row: dict[str, Any], direction: Direction) -> StatedField:
    """The loss term of the line; a Line states no loss curve, so it reads its rating."""
    if row[WANTS_COMPONENT_BASE]:
        return StatedField(direction.limit_attribute, direction.carried_mw, UNIT_MW)
    return StatedField(LOSS_ATTRIBUTE, _WHOLE_SHARE - float(row[EFFICIENCY]), UNIT_PER_UNIT)


def _build_source(row: dict[str, Any], stated: StatedField) -> SourceField:
    """The Sienna field of this line that an event names."""
    return build_sienna_source(
        row[SOURCE_COMPONENT],
        row[TECHNOLOGY],
        stated.attribute,
        value=stated.value,
        unit=stated.unit,
    )


# --- the lines that no OSeMOSYS technology can come from ------------------------


def _list_skip_rules(component: str) -> list[SkipRule]:
    """A model's data never stops a translation, so each unreadable line goes alone."""
    return [
        _build_power_units_rule(component),
        _build_region_rule(component),
        _build_flow_rule(component),
        _build_availability_rule(component),
    ]


def _build_power_units_rule(component: str) -> SkipRule:
    """The rating of a Line is a share of its base power, and of no other power basis.

    An HVDC line states either basis, and `build_hvdc_flow_bounds` reads both, so this rule
    takes every HVDC line whatever its `power_units` names.
    """
    report = _build_report(
        component,
        "state a power basis this reader does not read",
        _build_power_units_note,
        SkippedAttribute(POWER_BASIS, SiennaStructField.POWER_UNITS),
    )
    is_wanted = pl.col(POWER_BASIS) == SiennaUnitSystem.COMPONENT_BASE.value
    return SkipRule(~pl.col(WANTS_COMPONENT_BASE) | is_wanted, report)


def _build_power_units_note(row: dict[str, Any]) -> str:
    return _POWER_UNITS_NOTE.format(
        units=row[POWER_BASIS],
        wanted=SiennaUnitSystem.COMPONENT_BASE.value,
        component=row[SOURCE_COMPONENT],
    )


def _build_region_rule(component: str) -> SkipRule:
    report = _build_report(
        component,
        "join two regions",
        _TWO_REGIONS_NOTE,
        SkippedAttribute(DESTINATION_REGION, SiennaLineCol.BUS1),
    )
    return SkipRule(pl.col(SOURCE_REGION) == pl.col(DESTINATION_REGION), report)


def _build_flow_rule(component: str) -> SkipRule:
    report = _build_report(
        component,
        "carry no power either way",
        _NO_FLOW_NOTE,
        SkippedAttribute(FORWARD_MW, RATING_ATTRIBUTE, UNIT_MW),
    )
    return SkipRule((pl.col(FORWARD_MW) > 0) | (pl.col(REVERSE_MW) > 0), report)


def _build_availability_rule(component: str) -> SkipRule:
    """A share of 0 divides the capacity of the technology by nothing, so the line goes out."""
    report = _build_report(
        component,
        "are available none of the time",
        _NO_AVAILABILITY_NOTE,
        SkippedAttribute(AVAILABILITY, RECORD_AVAILABILITY_ATTRIBUTE, UNIT_PER_UNIT),
    )
    return SkipRule(pl.col(AVAILABILITY).is_null() | (pl.col(AVAILABILITY) > 0), report)


# --- what the written model has no home for -------------------------------------


def _list_not_mapped_rules(component: str) -> list[tuple[pl.Expr, SkipReport]]:
    """Each value of a line that no OSeMOSYS parameter holds, and the rows that keep it."""
    return [
        (
            ~pl.col(IS_STAND_IN),
            _build_report(
                component,
                "state a rating that never binds",
                _STAND_IN_NOTE,
                SkippedAttribute(FORWARD_MW, RECORD_STAND_IN_ATTRIBUTE, UNIT_MW),
            ),
        ),
        (
            pl.col(MODE_COUNT) == 0,
            _build_report(
                component,
                "state an operating mode of their own",
                _MODES_NOTE,
                SkippedAttribute(MODE_COUNT, RECORD_MODES_ATTRIBUTE),
            ),
        ),
        (
            pl.col(CONSTANT_LOSS_MW) == 0,
            _build_report(
                component,
                "lose a fixed number of megawatts",
                _CONSTANT_LOSS_NOTE,
                SkippedAttribute(CONSTANT_LOSS_MW, CONSTANT_LOSS_ATTRIBUTE, UNIT_MW),
            ),
        ),
    ]


def _build_report(
    component: str,
    reason: str,
    note: str | Callable[[dict[str, Any]], str],
    attribute: SkippedAttribute,
) -> SkipReport:
    return SkipReport(
        pipeline=SIENNA_TO_OSEMOSYS_PIPELINE,
        framework=Framework.SIENNA,
        component=component,
        name_col=TECHNOLOGY,
        reason=reason,
        counted_noun=LINE_COUNTED_NOUN,
        note=note,
        attribute_col=attribute.column,
        attribute_name=attribute.name,
        attribute_unit=attribute.unit,
    )
