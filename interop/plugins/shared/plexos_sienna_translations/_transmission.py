"""PLEXOS Line -> Sienna Line, transformer or TwoTerminalGenericHVDCLine.

A PLEXOS Line states impedance or it does not. One that states Resistance or Reactance is
an electrical branch whose flow follows its impedance. One that states neither moves power
to a set point, and becomes a TwoTerminalGenericHVDCLine.

An electrical line between two Nodes that state different voltages steps voltage, and
PowerSystems.jl refuses a Line whose two endpoint buses hold different base voltages. Such
a line becomes a TwoWindingTransformer and the TransformerCircuit that holds its electrical
data. Both endpoint Nodes must state a Voltage, because a Node that states none takes the
Sienna default of 1.0 kV, which would read as a step the model never meant.

Sienna states impedance per unit on a 100 MVA base, so each value converts against the
voltage of the Node the line runs from. A transformer converts against the same voltage,
which ``base_voltage_primary`` states.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, NamedTuple

import polars as pl

from interop.core.extensions import (
    ControllableLineExtension,
    ExtensionKind,
    LineExtension,
    TransformerExtension,
    companion_filename,
)
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import (
    UNIT_DOLLARS_PER_MWH,
    UNIT_KV,
    UNIT_MVA,
    UNIT_MW,
    UNIT_OHM,
    UNIT_PER_UNIT,
)
from interop.plugins.shared.plexos_constants import PlexosClass, PlexosProperty
from interop.plugins.shared.plexos_pypsa_translations._transmission import (
    IMPEDANCE_PROPERTIES,
    ZERO_IMPEDANCE_NOTE,
    ZERO_IMPEDANCE_SKIP,
    EndpointlessLine,
    StagedLine,
    read_transmission,
)
from interop.plugins.shared.plexos_pypsa_translations.constants import UNSTAGED_PLACEHOLDER_NOTE
from interop.plugins.shared.plexos_pypsa_translations.decisions import (
    Decision,
    MappedColumns,
    PerColumn,
    SkipGroup,
    SourceValue,
    declares,
    destination_row,
    maps_to,
    report_unstaged_placeholders,
    warn_about_groups,
)
from interop.plugins.shared.plexos_sienna_translations._buses import (
    NODE_NAME,
    NODE_VOLTAGE,
    build_buses_source_table,
)
from interop.plugins.shared.plexos_sienna_translations._line_series import (
    LineSeries,
    build_line_series,
)
from interop.plugins.shared.plexos_sienna_translations._line_spans import (
    ValueSpan,
    build_line_spans,
)
from interop.plugins.shared.plexos_sienna_translations._shared import SiennaComponentReporter
from interop.plugins.shared.plexos_sienna_user_mappings import (
    PlexosImpedanceUnit,
    PlexosNetworkConvention,
)
from interop.plugins.shared.pypsa_constants import PyPSACarrier
from interop.plugins.shared.sienna_constants import (
    LINE_UNITS_NOTE,
    LINK_UNITS_NOTE,
    SYSTEM_BASE_MVA,
    OperationalFlowLimitField,
    SiennaACBusCol,
    SiennaComponent,
    SiennaLineCol,
    SiennaLinkCol,
    SiennaTransformerCircuitCol,
    SiennaTwoWindingTransformerCol,
    SiennaUnitSystem,
)
from interop.plugins.shared.sienna_cost_curves import loss_curve_value
from interop.plugins.shared.translation_runner import build_first_free_id

# PLEXOS states no voltage-angle limit, and a quarter turn each way is the widest a Sienna
# consumer reads as unbounded.
DEFAULT_ANGLE_RADIANS: float = math.pi / 2
NO_FLOW: float = 0.0
NO_SUSCEPTANCE: float = 0.0
SINGLE_CIRCUIT: float = 1.0
# Enforce Limits 0 is Never, and 2 is Always.
_NEVER_ENFORCED: float = 0.0
# PyPSA states a flow limit as a multiple of the rating, so a limit that PLEXOS never
# enforces takes a multiple that no flow of a real network reaches.
_UNENFORCED_LIMIT_MULTIPLE: float = 1.0e6
ZERO_LENGTH: float = 0.0
NO_REACTIVE_LIMIT: float = 0.0
NOMINAL_TAP: float = 1.0

# A TransformerCircuit has no name, so the name leaves the row the mapping builds.
_CIRCUIT_NAME_COLUMN = "circuit_name"

_AVAILABLE_NOTE = "PLEXOS Line states no availability; every line is available"
_ZERO_RATING_LIMIT_NOTE = (
    "Enforce Limits is Never and the rating is 0.0, so the PyPSA flow limit stays at 0.0, "
    "because PyPSA states a limit as a multiple of the rating"
)
_AVAILABILITY_DERIVATION = "Units less Units Out, which is the circuits left in service"
_PARTIAL_AVAILABILITY_DERIVATION = (
    "Units less the lowest dated Units Out of the window, which is the circuits the line "
    "keeps for some part of it"
)
_SAMPLED_RATING_NOTE = (
    "the dated rating states more than one replication, and a companion parquet names a "
    "snapshot and a component and no replication, so the rating holds the peak of the window"
)
_DATED_LIMIT_NOTE = (
    "Enforce Limits changes inside the window, and SiennaSchemas holds no series against a "
    "rating, so the value in force when the window opens applies to the whole window"
)
_LOST_RATING_SERIES_NOTE = (
    "the rating is dated, and only a Sienna Line carries a rating series, so the rating "
    "holds the peak of the window for the whole window"
)
_BELOW_ZERO_RATING_NOTE = (
    "the dated rating falls below zero, and PyPSA reads a negative multiple of the rating "
    "as a bound that contradicts itself, so the line carries no flow at that snapshot"
)
_PARTIAL_OUTAGE_NOTE = (
    "Units Out takes the line out for part of the window alone, and a Sienna branch holds "
    "no availability series, so the line stays available for the whole window"
)
_CIRCUIT_LIMIT_NOTE = (
    "Enforce Limits is Never, and a Sienna TransformerCircuit states a rating that no "
    "sidecar field turns off, so the transformer keeps its rating as its limit"
)
_LINK_LIMIT_NOTE = (
    "Enforce Limits is Never, and a Sienna TwoTerminalGenericHVDCLine states a rating that "
    "no sidecar field turns off, so the link keeps its rating as its limit"
)
_ZERO_RATING = SkipGroup(
    "Line(s)",
    "state a rating of 0.0 and an Enforce Limits of Never",
    "so each one carries no flow, because PyPSA states a limit as a multiple of the rating",
)
_SAMPLED_RATING = SkipGroup(
    "Line(s)",
    "state a dated rating of more than one replication",
    "so each one keeps the peak of the window for all of it",
)
_DATED_LIMIT = SkipGroup(
    "Line(s)",
    "change Enforce Limits inside the snapshot window",
    "so each one takes the value in force when the window opens",
)
_LOST_RATING_SERIES = SkipGroup(
    "Line(s)",
    "state a dated rating and reach no Sienna Line",
    "so each one keeps the peak of the window for all of it",
)
_BELOW_ZERO_RATING = SkipGroup(
    "Line(s)",
    "state a dated rating below zero, which is no rating a line can hold",
    "so each one carries no flow at that snapshot",
)
_PARTIAL_OUTAGE = SkipGroup(
    "Line(s)",
    "leave service for part of the snapshot window",
    "so each one stays available for all of it",
)
_BRANCH_LIMIT = SkipGroup(
    "Line(s)",
    "state an Enforce Limits of Never and reach no Sienna Line",
    "so each one keeps its rating as its limit",
)
_BASE_POWER_NOTE = "PLEXOS states no network power base; the system base of 100 MVA applies"
_FLOW_NOTE = "PLEXOS states no starting flow; the flow columns default to 0.0"
_SUSCEPTANCE_NOTE = "PLEXOS states no shunt susceptance or conductance; both default to 0.0"
_ANGLE_NOTE = "PLEXOS states no voltage-angle limits; the limits default to a quarter turn"
_RATING_B_NOTE = "PLEXOS states one rating, so the emergency ratings are left unset"
_REACTIVE_LIMITS_NOTE = "PLEXOS states no reactive limits; both ends default to zero"
_LOSS_NOTE = "a PLEXOS transport line is lossless; the loss curve is flat at zero"
_ENDPOINTS_DERIVATION = "Node From / Node To memberships -> the Arc endpoints"
_OHM_DERIVATION = "{property} x the system base / the from-Node voltage squared"
_PER_UNIT_DERIVATION = "{property} x the system base / the stated impedance base"
_RATING_DERIVATION = "Max Rating, else Max Flow, over the system base"
_PEAK_RATING_DERIVATION = (
    "the highest dated Max Rating, else Max Flow, of the horizon, over the system base"
)
_RATING_NOTE = "Line carries neither Max Rating nor Max Flow; rating defaults to 0.0"
_LIMITS_DERIVATION = (
    "Max Flow bounds the forward flow and a negative Min Flow bounds the reverse flow; "
    "the rating is the larger of the two"
)
_LIMITS_NOTE = "Line carries neither Max Flow nor Max Rating, so it moves no power"
_THERMAL_LIMITS_DERIVATION = (
    "the line Max Rating, which bounds the flow of a line stating no Max Flow, either way"
)

_MARGINAL_COST_COLUMN = MappedColumns(("extensions.marginal_cost",), UNIT_DOLLARS_PER_MWH)
_RATINGS_COLUMN = MappedColumns(
    (SiennaLinkCol.RATING, SiennaLinkCol.OPERATIONAL_FLOW_LIMIT), UNIT_MW
)
_WHEELING_DERIVATION = "the line Wheeling Charge"
_WHEELING_NOTE = "a Sienna branch prices no flow, so the wheeling charge is dropped"
_FREE_TO_MOVE_NOTE = "Line carries no Wheeling Charge, so its flow is free to move"

_TAP_NOTE = "PLEXOS states no tap position; the transformer holds its nominal ratio"
_CIRCUIT_NOTE = "the TransformerCircuit that holds the electrical data of this transformer"
_BASE_VOLTAGES_DERIVATION = "the stated Voltage of each endpoint Node"

_ENDPOINTLESS_NOTE = "the export lost a Node From or a Node To, so this Line connects nothing"
_BUSLESS_NOTE = "an endpoint Node was not translated to a bus"


@dataclass(frozen=True)
class _LineMapping:
    """One Sienna Line: each destination value, where it came from, and what it fills."""

    name: str
    available: Decision = maps_to(SiennaLineCol.AVAILABLE)
    endpoints: Decision = maps_to(SiennaLineCol.BUS0, SiennaLineCol.BUS1)
    active_power_flow: Decision = maps_to(SiennaLineCol.ACTIVE_POWER_FLOW, unit=UNIT_MW)
    reactive_power_flow: Decision = maps_to(SiennaLineCol.REACTIVE_POWER_FLOW, unit=UNIT_MW)
    r: Decision = maps_to(SiennaLineCol.R)
    x: Decision = maps_to(SiennaLineCol.X)
    b: Decision = maps_to(SiennaLineCol.B)
    g: Decision = maps_to(SiennaLineCol.G)
    rating: Decision = maps_to(SiennaLineCol.RATING)
    rating_b: Decision = maps_to(SiennaLineCol.RATING_B, SiennaLineCol.RATING_C)
    angle_limits: Decision = maps_to(SiennaLineCol.ANGLE_LIMITS)
    power_units: Decision = maps_to(SiennaLineCol.POWER_UNITS)
    base_power: Decision = maps_to(SiennaLineCol.BASE_POWER, unit=UNIT_MVA)


@dataclass(frozen=True)
class _LinkMapping:
    """One Sienna TwoTerminalGenericHVDCLine: each destination value and where it came from."""

    name: str
    available: Decision = maps_to(SiennaLinkCol.AVAILABLE)
    endpoints: Decision = maps_to(SiennaLinkCol.BUS0, SiennaLinkCol.BUS1)
    active_power_flow: Decision = maps_to(SiennaLinkCol.ACTIVE_POWER_FLOW, unit=UNIT_MW)
    ratings: Decision = declares(_RATINGS_COLUMN)
    marginal_cost: Decision = declares(_MARGINAL_COST_COLUMN)
    reactive_power_limits: Decision = maps_to(
        SiennaLinkCol.REACTIVE_POWER_LIMITS_FROM, SiennaLinkCol.REACTIVE_POWER_LIMITS_TO
    )
    loss: Decision = maps_to(SiennaLinkCol.LOSS)
    power_units: Decision = maps_to(SiennaLinkCol.POWER_UNITS)
    base_power: Decision = maps_to(SiennaLinkCol.BASE_POWER, unit=UNIT_MVA)


@dataclass(frozen=True)
class _TransformerMapping:
    """One Sienna TwoWindingTransformer, which holds its name and the circuit it names."""

    name: str
    circuit: Decision = maps_to(SiennaTwoWindingTransformerCol.CIRCUIT)


@dataclass(frozen=True)
class _CircuitMapping:
    """One Sienna TransformerCircuit: each destination value, and where it came from."""

    name: str
    available: Decision = maps_to(SiennaTransformerCircuitCol.AVAILABLE)
    endpoints: Decision = maps_to(
        SiennaTransformerCircuitCol.BUS0, SiennaTransformerCircuitCol.BUS1
    )
    r: Decision = maps_to(SiennaTransformerCircuitCol.R)
    x: Decision = maps_to(SiennaTransformerCircuitCol.X)
    tap: Decision = maps_to(SiennaTransformerCircuitCol.TAP)
    rating: Decision = maps_to(SiennaTransformerCircuitCol.RATING)
    base_voltages: Decision = maps_to(
        SiennaTransformerCircuitCol.BASE_VOLTAGE_PRIMARY,
        SiennaTransformerCircuitCol.BASE_VOLTAGE_SECONDARY,
        unit=UNIT_KV,
    )
    power_units: Decision = maps_to(SiennaTransformerCircuitCol.POWER_UNITS)
    base_power: Decision = maps_to(SiennaTransformerCircuitCol.BASE_POWER, unit=UNIT_MVA)


@dataclass(frozen=True)
class TranslatedTransmission:
    """The rows each Sienna branch type takes, and the records the sidecar carries."""

    lines: list[dict[str, Any]]
    links: list[dict[str, Any]]
    transformers: list[dict[str, Any]]
    circuits: list[dict[str, Any]]
    line_extensions: list[LineExtension]
    link_extensions: list[ControllableLineExtension]
    transformer_extensions: list[TransformerExtension]
    series_property_by_line: dict[str, str]
    unenforced_limits: list[_UnenforcedLimit]
    line_series: pl.LazyFrame | None = None

    @property
    def id_count(self) -> int:
        """How many ids the rows so far hold, so the next row takes the one after them."""
        return len(self.lines) + len(self.links) + len(self.transformers) + len(self.circuits)


class _Reporters(NamedTuple):
    """One reporter per Sienna type a PLEXOS Line can become."""

    line: SiennaComponentReporter
    link: SiennaComponentReporter
    transformer: SiennaComponentReporter
    circuit: SiennaComponentReporter


def map_transmission(
    state: State, recorder: ScopedRecorder, network: PlexosNetworkConvention
) -> TranslatedTransmission:
    """Translate every staged PLEXOS Line into the Sienna branch its properties name."""
    source = read_transmission(state)
    reporters = _build_reporters(recorder)
    inputs = _build_branch_inputs(state, network)
    _report_endpointless(reporters, source.endpointless)
    translated = _build_translated_transmission()
    mapped = _add_branches(translated, source.lines, inputs, reporters, state)
    _report_unstaged(reporters, inputs.stated_voltage_by_node, mapped)
    _report_zero_impedance(reporters.link, mapped)
    _warn_about_unenforced_limits(translated.unenforced_limits)
    return replace(
        translated,
        line_series=inputs.series.build_share_table(translated.series_property_by_line),
    )


def _build_branch_inputs(state: State, network: PlexosNetworkConvention) -> _BranchInputs:
    """Everything every branch translation reads besides the line itself."""
    return _BranchInputs(
        voltage_by_bus=_voltage_by_bus(state),
        stated_voltage_by_node=_stated_voltage_by_node(state),
        network=network,
        series=build_line_series(state),
        units_out_spans=build_line_spans(state, PlexosProperty.UNITS_OUT),
        limit_spans=build_line_spans(state, PlexosProperty.ENFORCE_LIMITS),
    )


def _build_translated_transmission() -> TranslatedTransmission:
    """The empty container that the walk over the lines fills."""
    return TranslatedTransmission(
        lines=[],
        links=[],
        transformers=[],
        circuits=[],
        line_extensions=[],
        link_extensions=[],
        transformer_extensions=[],
        series_property_by_line={},
        unenforced_limits=[],
    )


def _report_endpointless(reporters: _Reporters, endpointless: Sequence[EndpointlessLine]) -> None:
    """Record each line that names no pair of endpoints, against the type it would reach."""
    for line in endpointless:
        reporter = reporters.line if line.is_electrical else reporters.link
        reporter.record_skipped(
            SourceValue(PlexosClass.LINE, line.name, None, None), _ENDPOINTLESS_NOTE
        )


def _add_branches(
    translated: TranslatedTransmission,
    lines: Sequence[StagedLine],
    inputs: _BranchInputs,
    reporters: _Reporters,
    state: State,
) -> list[StagedLine]:
    """Add the branch of each line whose endpoints are buses, and give back those lines."""
    first_id = build_first_free_id(state)
    mapped: list[StagedLine] = []
    for line in lines:
        if not _endpoints_are_buses(line, inputs.voltage_by_bus):
            reporter = reporters.line if line.is_electrical else reporters.link
            reporter.record_skipped(
                SourceValue(PlexosClass.LINE, line.name, None, None), _BUSLESS_NOTE
            )
            continue
        mapped.append(line)
        _add_branch(translated, line, inputs, reporters, first_id)
    return mapped


def _build_reporters(recorder: ScopedRecorder) -> _Reporters:
    return _Reporters(
        line=SiennaComponentReporter(recorder, SiennaComponent.LINE),
        link=SiennaComponentReporter(recorder, SiennaComponent.TWO_TERMINAL_GENERIC_HVDC_LINE),
        transformer=SiennaComponentReporter(recorder, SiennaComponent.TWO_WINDING_TRANSFORMER),
        circuit=SiennaComponentReporter(recorder, SiennaComponent.TRANSFORMER_CIRCUIT),
    )


class _WindowValues(NamedTuple):
    """What the snapshot window says about one line, which no static property holds."""

    name: str
    rating_property: str
    rating_peak: float | None
    units_out: ValueSpan | None
    limit: ValueSpan | None

    series: LineSeries

    def is_below_zero(self, plexos_property: str) -> bool:
        """Whether this property of the line falls below zero at some snapshot."""
        return self.series.is_below_zero(self.name, plexos_property)

    @property
    def is_sampled(self) -> bool:
        """Whether the rating of the line states more than one replication."""
        return self.series.is_sampled(self.name, self.rating_property)

    @property
    def is_limit_dated(self) -> bool:
        """Whether Enforce Limits changes inside the window, which no Sienna field holds."""
        return self.limit is not None and not self.limit.is_steady


class _UnenforcedLimit(NamedTuple):
    """One branch whose limit the destination keeps although PLEXOS never enforces it."""

    group: SkipGroup
    name: str


class _BranchInputs(NamedTuple):
    """What every branch translation reads besides the line itself."""

    voltage_by_bus: dict[str, float]
    stated_voltage_by_node: dict[str, float]
    network: PlexosNetworkConvention
    series: LineSeries
    units_out_spans: dict[str, ValueSpan]
    limit_spans: dict[str, ValueSpan]

    def build_window(self, line: StagedLine) -> _WindowValues:
        """What the snapshot window says about one line, which no static property holds."""
        rating_property = _choose_rating_property(line, self.series)
        return _WindowValues(
            name=line.name,
            series=self.series,
            rating_property=rating_property,
            rating_peak=self.series.find_peak(line.name, rating_property),
            units_out=self.units_out_spans.get(line.name),
            limit=self.limit_spans.get(line.name),
        )


def _add_branch(
    translated: TranslatedTransmission,
    line: StagedLine,
    inputs: _BranchInputs,
    reporters: _Reporters,
    first_id: int,
) -> None:
    """Add the Sienna branch that one PLEXOS Line becomes."""
    if not line.is_electrical:
        _add_link(translated, line, inputs, reporters.link, first_id)
    elif _is_voltage_step(line, inputs.stated_voltage_by_node):
        _add_transformer(translated, line, inputs, reporters, first_id)
    else:
        _add_line(translated, line, inputs, reporters.line, first_id)


def _report_unstaged(
    reporters: _Reporters, stated_voltages: dict[str, float], lines: list[StagedLine]
) -> None:
    """Record each line value whose data file did not stage, against the type it reached."""
    groups: dict[SiennaComponentReporter, dict[str, list[str]]] = defaultdict(dict)
    for line in lines:
        if line.unstaged:
            reporter = _choose_reporter(line, stated_voltages, reporters)
            groups[reporter][line.name] = list(line.unstaged)
    for reporter in reporters:
        report_unstaged_placeholders(reporter, PlexosClass.LINE, groups.get(reporter, {}))


def _choose_reporter(
    line: StagedLine, stated_voltages: dict[str, float], reporters: _Reporters
) -> SiennaComponentReporter:
    """The reporter of the Sienna type that one PLEXOS Line becomes."""
    if not line.is_electrical:
        return reporters.link
    return reporters.circuit if _is_voltage_step(line, stated_voltages) else reporters.line


def _stated_voltage_by_node(state: State) -> dict[str, float]:
    """The Voltage each PLEXOS Node states, leaving out a Node that states none.

    A model with no Node states no voltage, and the bus source table takes a Node table.
    """
    if state.source_topology.get(PlexosClass.NODE) is None:
        return {}
    return {
        row[NODE_NAME]: row[NODE_VOLTAGE]
        for row in build_buses_source_table(state).iter_rows(named=True)
        if row[NODE_VOLTAGE] is not None
    }


def _is_voltage_step(line: StagedLine, stated_voltages: dict[str, float]) -> bool:
    """Whether both endpoint Nodes state a Voltage and the two differ."""
    primary = stated_voltages.get(line.endpoints.node_from)
    secondary = stated_voltages.get(line.endpoints.node_to)
    return primary is not None and secondary is not None and primary != secondary


def _voltage_by_bus(state: State) -> dict[str, float]:
    table = state.destination_tables.get(SiennaComponent.AC_BUS)
    if table is None:
        return {}
    return dict(
        zip(
            table[SiennaACBusCol.NAME].to_list(),
            table[SiennaACBusCol.BASE_VOLTAGE].to_list(),
            strict=True,
        )
    )


def _endpoints_are_buses(line: StagedLine, voltages: dict[str, float]) -> bool:
    return line.endpoints.node_from in voltages and line.endpoints.node_to in voltages


def _add_line(
    translated: TranslatedTransmission,
    line: StagedLine,
    inputs: _BranchInputs,
    reporter: SiennaComponentReporter,
    first_id: int,
) -> None:
    voltage = inputs.voltage_by_bus[line.endpoints.node_from]
    window = inputs.build_window(line)
    mapping = _derive_line(line, voltage, inputs.network, window)
    reporter.record_mapping(line.name, mapping)
    row = destination_row(mapping, SiennaLineCol.NAME, line.name)
    row[SiennaLineCol.ID] = first_id + translated.id_count
    reporter.record_id(line.name, SiennaLineCol.ID, row[SiennaLineCol.ID])
    translated.lines.append(row)
    _record_dropped(reporter, line, _DROPPED_LINE_PROPERTIES)
    series_property = _add_line_extension(translated, line, window)
    _report_rating_below_zero(translated, reporter, line, window, series_property)
    _report_zero_rating_limit(translated, reporter, line, row[SiennaLineCol.RATING])
    _report_partial_outage(translated, reporter, line, window.units_out)
    _report_dated_limit(translated, reporter, line, window)
    _report_sampled_rating(translated, reporter, line, window)


def _add_line_extension(
    translated: TranslatedTransmission, line: StagedLine, window: _WindowValues
) -> str | None:
    """Add the sidecar record of one line, and give back the series that the line carries."""
    series_property = _choose_series_property(line, window)
    if series_property is not None:
        translated.series_property_by_line[line.name] = series_property
    translated.line_extensions.append(
        LineExtension(
            name=line.name,
            carrier=PyPSACarrier.AC,
            length=_property(line, PlexosProperty.LENGTH, ZERO_LENGTH),
            num_parallel=_property(line, PlexosProperty.CIRCUITS, SINGLE_CIRCUIT),
            s_nom_extendable=False,
            s_max_pu=_limit_multiple(line),
            rating_series=_rating_series(series_property),
        )
    )
    return series_property


def _limit_multiple(line: StagedLine) -> float | None:
    """The flow limit of a line, as a multiple of its rating, where PLEXOS removes it."""
    enforced = line.properties.get(PlexosProperty.ENFORCE_LIMITS)
    if enforced is None or enforced != _NEVER_ENFORCED:
        return None
    return _UNENFORCED_LIMIT_MULTIPLE


def _choose_series_property(line: StagedLine, window: _WindowValues) -> str | None:
    """The rating property whose series the line carries, or None where it carries none.

    A line whose limit PLEXOS never enforces carries no series, because a series would put
    the limit back.
    """
    if window.rating_peak is None or window.rating_peak <= NO_FLOW:
        return None
    if _limit_multiple(line) is not None or window.is_sampled:
        return None
    return window.rating_property


def _rating_series(series_property: str | None) -> str | None:
    """The parquet that holds the varying rating, where the line carries a series."""
    if series_property is None:
        return None
    return companion_filename(ExtensionKind.LINE)


def _report_zero_rating_limit(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    rating: float,
) -> None:
    """Say so where a limit that PLEXOS never enforces stays at zero in PyPSA."""
    if rating != NO_FLOW or _limit_multiple(line) is None:
        return
    _report_unenforced_limit(translated, reporter, line, _ZERO_RATING, _ZERO_RATING_LIMIT_NOTE)


def _report_unenforced_limit(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    group: SkipGroup,
    note: str,
) -> None:
    """Record the limit the destination keeps although PLEXOS never enforces it, and warn."""
    translated.unenforced_limits.append(_UnenforcedLimit(group, line.name))
    reporter.record_dropped(
        SourceValue(
            PlexosClass.LINE,
            line.name,
            PlexosProperty.ENFORCE_LIMITS,
            line.properties[PlexosProperty.ENFORCE_LIMITS],
        ),
        note,
    )


def _report_branch_limit(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    note: str,
) -> None:
    """Say so where a branch that is no Sienna Line keeps a limit PLEXOS never enforces."""
    if _limit_multiple(line) is None:
        return
    _report_unenforced_limit(translated, reporter, line, _BRANCH_LIMIT, note)


def _warn_about_unenforced_limits(unenforced: list[_UnenforcedLimit]) -> None:
    """One warning for each reason a limit PLEXOS never enforces still binds the branch."""
    warn_about_groups((one.group, one.name) for one in unenforced)


def _add_transformer(
    translated: TranslatedTransmission,
    line: StagedLine,
    inputs: _BranchInputs,
    reporters: _Reporters,
    first_id: int,
) -> None:
    """Add the circuit that holds the electrical data, and the transformer that names it."""
    circuit_id = _add_circuit(translated, line, inputs, reporters.circuit, first_id)
    _add_two_winding_transformer(translated, line, circuit_id, reporters.transformer, first_id)
    _record_dropped(reporters.circuit, line, _DROPPED_LINE_PROPERTIES)
    _report_circuit_losses(translated, reporters.circuit, line, inputs.build_window(line))
    translated.transformer_extensions.append(
        TransformerExtension(
            name=line.name,
            carrier=PyPSACarrier.AC,
            length=_property(line, PlexosProperty.LENGTH, ZERO_LENGTH),
            num_parallel=_property(line, PlexosProperty.CIRCUITS, SINGLE_CIRCUIT),
            s_nom_extendable=False,
        )
    )


def _add_circuit(
    translated: TranslatedTransmission,
    line: StagedLine,
    inputs: _BranchInputs,
    reporter: SiennaComponentReporter,
    first_id: int,
) -> int:
    """Add the TransformerCircuit of one line, and give back the id it takes."""
    mapping = _build_circuit_mapping(line, inputs)
    reporter.record_mapping(line.name, mapping)
    circuit_id = first_id + translated.id_count
    reporter.record_id(line.name, SiennaTransformerCircuitCol.ID, circuit_id)
    translated.circuits.append(_build_circuit_row(mapping, line.name, circuit_id))
    return circuit_id


def _build_circuit_mapping(line: StagedLine, inputs: _BranchInputs) -> _CircuitMapping:
    """The circuit mapping of one line, against the stated voltage of each of its endpoints."""
    return _derive_circuit(
        line,
        inputs.stated_voltage_by_node[line.endpoints.node_from],
        inputs.stated_voltage_by_node[line.endpoints.node_to],
        inputs.network,
        inputs.build_window(line),
    )


def _build_circuit_row(mapping: _CircuitMapping, name: str, circuit_id: int) -> dict[str, Any]:
    """The circuit row, which carries an id of its own and takes the name of no component."""
    row = destination_row(mapping, _CIRCUIT_NAME_COLUMN, name)
    del row[_CIRCUIT_NAME_COLUMN]
    row[SiennaTransformerCircuitCol.ID] = circuit_id
    return row


def _add_two_winding_transformer(
    translated: TranslatedTransmission,
    line: StagedLine,
    circuit_id: int,
    reporter: SiennaComponentReporter,
    first_id: int,
) -> None:
    """Add the TwoWindingTransformer that names the circuit of one line."""
    mapping = _derive_transformer(line, circuit_id)
    reporter.record_mapping(line.name, mapping)
    row = destination_row(mapping, SiennaTwoWindingTransformerCol.NAME, line.name)
    row[SiennaTwoWindingTransformerCol.ID] = first_id + translated.id_count
    reporter.record_id(
        line.name, SiennaTwoWindingTransformerCol.ID, row[SiennaTwoWindingTransformerCol.ID]
    )
    translated.transformers.append(row)


def _add_link(
    translated: TranslatedTransmission,
    line: StagedLine,
    inputs: _BranchInputs,
    reporter: SiennaComponentReporter,
    first_id: int,
) -> None:
    window = inputs.build_window(line)
    mapping = _derive_link(line, window)
    reporter.record_mapping(line.name, mapping)
    row = destination_row(mapping, SiennaLinkCol.NAME, line.name)
    row[SiennaLinkCol.ID] = first_id + translated.id_count
    reporter.record_id(line.name, SiennaLinkCol.ID, row[SiennaLinkCol.ID])
    translated.links.append(row)
    _record_dropped(reporter, line, _DROPPED_LINK_PROPERTIES)
    _report_link_losses(translated, reporter, line, window)
    translated.link_extensions.append(
        ControllableLineExtension(
            name=line.name,
            carrier=PyPSACarrier.AC,
            p_nom_extendable=False,
            marginal_cost=line.properties.get(PlexosProperty.WHEELING_CHARGE),
        )
    )


# A Sienna Line prices its flow nowhere, so both wheeling charges are recorded as dropped.
_DROPPED_LINE_PROPERTIES: tuple[str, ...] = (
    PlexosProperty.WHEELING_CHARGE,
    PlexosProperty.WHEELING_CHARGE_BACK,
)

# A branch with a set point prices its forward flow in the sidecar, so only the reverse
# charge drops.
_DROPPED_LINK_PROPERTIES: tuple[str, ...] = (PlexosProperty.WHEELING_CHARGE_BACK,)


def _report_zero_impedance(reporter: SiennaComponentReporter, lines: Sequence[StagedLine]) -> None:
    """Record each zero impedance that sent a Line down the transport path, and warn once."""
    zero = [line for line in lines if line.is_zero_impedance]
    for line in zero:
        _record_zero_impedance(reporter, line)
    warn_about_groups((ZERO_IMPEDANCE_SKIP, line.name) for line in zero)


def _record_zero_impedance(reporter: SiennaComponentReporter, line: StagedLine) -> None:
    for plexos_property in IMPEDANCE_PROPERTIES:
        if plexos_property in line.properties:
            reporter.record_dropped(
                SourceValue(
                    PlexosClass.LINE,
                    line.name,
                    plexos_property,
                    line.properties[plexos_property],
                    UNIT_OHM,
                ),
                ZERO_IMPEDANCE_NOTE,
            )


def _record_dropped(
    reporter: SiennaComponentReporter, line: StagedLine, dropped_properties: tuple[str, ...]
) -> None:
    """Report each value the line carries that this hop has nowhere to put."""
    for plexos_property in dropped_properties:
        charge = line.properties.get(plexos_property)
        if charge is not None:
            reporter.record_dropped(
                SourceValue(
                    PlexosClass.LINE, line.name, plexos_property, charge, UNIT_DOLLARS_PER_MWH
                ),
                _WHEELING_NOTE,
            )


def _derive_line(
    line: StagedLine,
    voltage: float,
    impedance: PlexosNetworkConvention,
    window: _WindowValues,
) -> _LineMapping:
    return _LineMapping(
        name=line.name,
        available=_availability(line, window.units_out),
        endpoints=_endpoints(line),
        active_power_flow=Decision.default(NO_FLOW, _FLOW_NOTE),
        reactive_power_flow=Decision.default(NO_FLOW, _FLOW_NOTE),
        r=_impedance(line, PlexosProperty.RESISTANCE, voltage, impedance),
        x=_impedance(line, PlexosProperty.REACTANCE, voltage, impedance),
        b=Decision.default({"from": NO_SUSCEPTANCE, "to": NO_SUSCEPTANCE}, _SUSCEPTANCE_NOTE),
        g=Decision.default({"from": NO_SUSCEPTANCE, "to": NO_SUSCEPTANCE}, _SUSCEPTANCE_NOTE),
        rating=_rating(line, window),
        power_units=Decision.default(SiennaUnitSystem.COMPONENT_BASE, LINE_UNITS_NOTE),
        base_power=Decision.default(SYSTEM_BASE_MVA, _BASE_POWER_NOTE),
        rating_b=Decision.default(
            PerColumn({SiennaLineCol.RATING_B: None, SiennaLineCol.RATING_C: None}), _RATING_B_NOTE
        ),
        angle_limits=Decision.default(
            {"min": -DEFAULT_ANGLE_RADIANS, "max": DEFAULT_ANGLE_RADIANS}, _ANGLE_NOTE
        ),
    )


def _derive_transformer(line: StagedLine, circuit_id: int) -> _TransformerMapping:
    return _TransformerMapping(name=line.name, circuit=Decision.default(circuit_id, _CIRCUIT_NOTE))


def _derive_circuit(
    line: StagedLine,
    primary: float,
    secondary: float,
    impedance: PlexosNetworkConvention,
    window: _WindowValues,
) -> _CircuitMapping:
    return _CircuitMapping(
        name=line.name,
        available=_availability(line, window.units_out),
        endpoints=_endpoints(line),
        r=_impedance(line, PlexosProperty.RESISTANCE, primary, impedance),
        x=_impedance(line, PlexosProperty.REACTANCE, primary, impedance),
        tap=Decision.default(NOMINAL_TAP, _TAP_NOTE),
        rating=_rating(line, window),
        base_voltages=_derive_base_voltages(line, primary, secondary),
        power_units=Decision.default(SiennaUnitSystem.COMPONENT_BASE, LINE_UNITS_NOTE),
        base_power=Decision.default(SYSTEM_BASE_MVA, _BASE_POWER_NOTE),
    )


def _derive_base_voltages(line: StagedLine, primary: float, secondary: float) -> Decision:
    sources = [
        SourceValue(
            PlexosClass.NODE, line.endpoints.node_from, PlexosProperty.VOLTAGE, primary, UNIT_KV
        ),
        SourceValue(
            PlexosClass.NODE, line.endpoints.node_to, PlexosProperty.VOLTAGE, secondary, UNIT_KV
        ),
    ]
    value = PerColumn(
        {
            SiennaTransformerCircuitCol.BASE_VOLTAGE_PRIMARY: primary,
            SiennaTransformerCircuitCol.BASE_VOLTAGE_SECONDARY: secondary,
        }
    )
    return Decision.derived(value, sources, _BASE_VOLTAGES_DERIVATION)


def _derive_link(line: StagedLine, window: _WindowValues) -> _LinkMapping:
    return _LinkMapping(
        name=line.name,
        available=_availability(line, window.units_out),
        endpoints=_endpoints(line),
        active_power_flow=Decision.default(NO_FLOW, _FLOW_NOTE),
        ratings=_ratings(line),
        marginal_cost=_marginal_cost(line),
        power_units=Decision.default(SiennaUnitSystem.NATURAL_UNITS, LINK_UNITS_NOTE),
        base_power=Decision.default(SYSTEM_BASE_MVA, _BASE_POWER_NOTE),
        reactive_power_limits=Decision.default(
            {"min": NO_REACTIVE_LIMIT, "max": NO_REACTIVE_LIMIT}, _REACTIVE_LIMITS_NOTE
        ),
        loss=Decision.default(loss_curve_value(0.0), _LOSS_NOTE),
    )


def _availability(line: StagedLine, span: ValueSpan | None) -> Decision:
    """Whether the line is in service for the whole window, which Units less Units Out states.

    A line that leaves service for part of the window stays available, because a Sienna
    branch holds no availability series.
    """
    units = line.properties.get(PlexosProperty.UNITS)
    units_out = line.properties.get(PlexosProperty.UNITS_OUT)
    if units is None and units_out is None and span is None:
        return Decision.default(True, _AVAILABLE_NOTE)
    in_service = _build_circuits(line) - _build_span(span, units_out).lowest
    note = _AVAILABILITY_DERIVATION if span is None else _PARTIAL_AVAILABILITY_DERIVATION
    return Decision.derived(in_service > 0.0, _build_availability_sources(line), note)


def _build_availability_sources(line: StagedLine) -> list[SourceValue]:
    """The two PLEXOS values that state how many circuits of the line are in service."""
    return [
        SourceValue(
            PlexosClass.LINE,
            line.name,
            PlexosProperty.UNITS,
            line.properties.get(PlexosProperty.UNITS),
        ),
        SourceValue(
            PlexosClass.LINE,
            line.name,
            PlexosProperty.UNITS_OUT,
            line.properties.get(PlexosProperty.UNITS_OUT),
        ),
    ]


def _build_circuits(line: StagedLine) -> float:
    """How many circuits the line holds, which is one where the model states no Units."""
    units = line.properties.get(PlexosProperty.UNITS)
    return SINGLE_CIRCUIT if units is None else units


def _build_span(span: ValueSpan | None, units_out: float | None) -> ValueSpan:
    """The span of Units Out of a line, which is one value where the model dates none."""
    if span is not None:
        return span
    stated = units_out or 0.0
    return ValueSpan(stated, stated)


def _is_out_for_part_of_window(line: StagedLine, span: ValueSpan) -> bool:
    """Whether the line leaves service inside the window and comes back inside it."""
    circuits = _build_circuits(line)
    return circuits - span.lowest > 0.0 and circuits - span.highest <= 0.0


def _report_rating_below_zero(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
    series_property: str | None,
) -> None:
    """Say so where the rating that the line carries falls below zero at some snapshot.

    A line that carries no share series takes no clamp, so no value of it is lost.
    """
    if series_property is None or not window.is_below_zero(series_property):
        return
    _record_against_line(
        translated, reporter, line, _BELOW_ZERO_RATING, _BELOW_ZERO_RATING_NOTE, series_property
    )


def _report_sampled_rating(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where a rating of several replications has no companion shape to travel in."""
    if not window.is_sampled:
        return
    _record_against_line(
        translated,
        reporter,
        line,
        _SAMPLED_RATING,
        _SAMPLED_RATING_NOTE,
        window.rating_property,
    )


def _report_dated_limit(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where Enforce Limits changes inside the window and only the first value lands."""
    if not window.is_limit_dated:
        return
    _record_against_line(
        translated,
        reporter,
        line,
        _DATED_LIMIT,
        _DATED_LIMIT_NOTE,
        PlexosProperty.ENFORCE_LIMITS,
    )


def _report_lost_rating_series(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where a branch that is no Sienna Line loses the time shape of its rating."""
    if window.rating_peak is None:
        return
    _record_against_line(
        translated,
        reporter,
        line,
        _LOST_RATING_SERIES,
        _LOST_RATING_SERIES_NOTE,
        window.rating_property,
    )


def _record_against_line(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    group: SkipGroup,
    note: str,
    plexos_property: str,
) -> None:
    """Record one value of the line that this hop cannot carry, and warn for its group."""
    translated.unenforced_limits.append(_UnenforcedLimit(group, line.name))
    reporter.record_dropped(
        SourceValue(PlexosClass.LINE, line.name, plexos_property, None, UNIT_MVA),
        note,
    )


def _report_circuit_losses(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Report each value of a line that steps voltage that the TransformerCircuit drops."""
    _report_branch_limit(translated, reporter, line, _CIRCUIT_LIMIT_NOTE)
    _report_partial_outage(translated, reporter, line, window.units_out)
    _report_dated_limit(translated, reporter, line, window)
    _report_lost_rating_series(translated, reporter, line, window)


def _report_link_losses(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Report each value of a transport line that the HVDC line drops."""
    _report_branch_limit(translated, reporter, line, _LINK_LIMIT_NOTE)
    _report_partial_outage(translated, reporter, line, window.units_out)
    _report_dated_limit(translated, reporter, line, window)
    _report_lost_rating_series(translated, reporter, line, window)


def _report_partial_outage(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    span: ValueSpan | None,
) -> None:
    """Say so where an outage inside the window reaches no Sienna field."""
    if span is None or not _is_out_for_part_of_window(line, span):
        return
    translated.unenforced_limits.append(_UnenforcedLimit(_PARTIAL_OUTAGE, line.name))
    reporter.record_dropped(
        SourceValue(PlexosClass.LINE, line.name, PlexosProperty.UNITS_OUT, span.highest),
        _PARTIAL_OUTAGE_NOTE,
    )


def _endpoints(line: StagedLine) -> Decision:
    sources = [
        SourceValue(PlexosClass.LINE, line.name, "Node From", line.endpoints.node_from),
        SourceValue(PlexosClass.LINE, line.name, "Node To", line.endpoints.node_to),
    ]
    value = PerColumn(
        {
            SiennaLineCol.BUS0: line.endpoints.node_from,
            SiennaLineCol.BUS1: line.endpoints.node_to,
        }
    )
    return Decision.derived(value, sources, _ENDPOINTS_DERIVATION)


def _impedance(
    line: StagedLine,
    plexos_property: str,
    voltage: float,
    impedance: PlexosNetworkConvention,
) -> Decision:
    """One impedance of a line, in per unit on the Sienna system base."""
    if plexos_property in line.unstaged:
        return Decision.default(0.0, UNSTAGED_PLACEHOLDER_NOTE.format(property=plexos_property))
    stated = line.properties.get(plexos_property, 0.0)
    source = SourceValue(
        PlexosClass.LINE, line.name, plexos_property, stated, _impedance_unit(impedance)
    )
    return Decision.derived(
        _convert_impedance_to_per_unit(stated, voltage, impedance),
        [source],
        _impedance_derivation(impedance).format(property=plexos_property),
    )


def _convert_impedance_to_per_unit(
    stated: float, voltage: float, impedance: PlexosNetworkConvention
) -> float:
    """One PLEXOS impedance, in per unit on the Sienna system base.

    A per unit value moves from the base the model states to the Sienna system base. An
    ohm value divides by the base impedance of the from-Node voltage.
    """
    if impedance.impedance_unit is PlexosImpedanceUnit.PER_UNIT:
        return stated * SYSTEM_BASE_MVA / impedance.impedance_base_mva
    return stated * SYSTEM_BASE_MVA / voltage**2 if voltage else 0.0


def _impedance_unit(impedance: PlexosNetworkConvention) -> str:
    if impedance.impedance_unit is PlexosImpedanceUnit.PER_UNIT:
        return UNIT_PER_UNIT
    return UNIT_OHM


def _impedance_derivation(impedance: PlexosNetworkConvention) -> str:
    if impedance.impedance_unit is PlexosImpedanceUnit.PER_UNIT:
        return _PER_UNIT_DERIVATION
    return _OHM_DERIVATION


def _rating(line: StagedLine, window: _WindowValues) -> Decision:
    """The rating of the line, which is the peak of the horizon where the model dates one."""
    plexos_property, peak = window.rating_property, window.rating_peak
    if peak is not None:
        source = SourceValue(PlexosClass.LINE, line.name, plexos_property, peak, UNIT_MVA)
        return Decision.derived(peak / SYSTEM_BASE_MVA, [source], _PEAK_RATING_DERIVATION)
    stated = line.properties.get(plexos_property)
    if stated is None:
        return Decision.default(0.0, _build_unrated_note(line, _RATING_NOTE))
    source = SourceValue(PlexosClass.LINE, line.name, plexos_property, stated, UNIT_MVA)
    return Decision.derived(stated / SYSTEM_BASE_MVA, [source], _RATING_DERIVATION)


def _choose_rating_property(line: StagedLine, series: LineSeries) -> str:
    """Max Rating is the limit of a line, and Max Flow the limit of one stating no rating."""
    if _states_rating(line, series, PlexosProperty.MAX_RATING):
        return PlexosProperty.MAX_RATING
    return PlexosProperty.MAX_FLOW


def _states_rating(line: StagedLine, series: LineSeries, plexos_property: str) -> bool:
    """Whether the line states the property, as one value or as a series of the window."""
    return (
        plexos_property in line.properties
        or series.find_peak(line.name, plexos_property) is not None
    )


def _marginal_cost(line: StagedLine) -> Decision:
    """What one MWh costs to move over the line, which Sienna prices nowhere."""
    charge = line.properties.get(PlexosProperty.WHEELING_CHARGE)
    if charge is None:
        return Decision.default(0.0, _FREE_TO_MOVE_NOTE)
    source = SourceValue(
        PlexosClass.LINE, line.name, PlexosProperty.WHEELING_CHARGE, charge, UNIT_DOLLARS_PER_MWH
    )
    return Decision.derived(charge, [source], _WHEELING_DERIVATION)


def _ratings(line: StagedLine) -> Decision:
    """The rating and the operational flow limit of a transport line, in megawatts."""
    max_flow = line.properties.get(PlexosProperty.MAX_FLOW) or 0.0
    min_flow = line.properties.get(PlexosProperty.MIN_FLOW, 0.0)
    if not max_flow:
        return _ratings_from_thermal_limit(line, min_flow)
    reverse_max = -min_flow if min_flow < 0.0 else 0.0
    sources = [
        SourceValue(PlexosClass.LINE, line.name, PlexosProperty.MAX_FLOW, max_flow, UNIT_MW),
        SourceValue(PlexosClass.LINE, line.name, PlexosProperty.MIN_FLOW, min_flow, UNIT_MW),
    ]
    return Decision.derived(_build_ratings(max_flow, reverse_max), sources, _LIMITS_DERIVATION)


def _ratings_from_thermal_limit(line: StagedLine, min_flow: float) -> Decision:
    """A line stating no Max Flow is bounded by its Max Rating, which holds either way."""
    max_rating = line.properties.get(PlexosProperty.MAX_RATING) or 0.0
    if not max_rating:
        note = _unrated_min_flow_note(min_flow) if min_flow else _LIMITS_NOTE
        return Decision.default(_build_ratings(0.0, 0.0), _build_unrated_note(line, note))
    reverse_max = -min_flow if min_flow < 0.0 else max_rating
    source = SourceValue(
        PlexosClass.LINE, line.name, PlexosProperty.MAX_RATING, max_rating, UNIT_MW
    )
    return Decision.derived(
        _build_ratings(max_rating, reverse_max), [source], _THERMAL_LIMITS_DERIVATION
    )


def _build_unrated_note(line: StagedLine, stated_nothing_note: str) -> str:
    """Why a line has no rating: a rating in a data file that did not stage, or none at all."""
    for plexos_property in (PlexosProperty.MAX_RATING, PlexosProperty.MAX_FLOW):
        if plexos_property in line.unstaged:
            return UNSTAGED_PLACEHOLDER_NOTE.format(property=plexos_property)
    return stated_nothing_note


def _build_ratings(forward_max: float, reverse_max: float) -> PerColumn:
    return PerColumn(
        {
            SiennaLinkCol.RATING: max(forward_max, reverse_max),
            SiennaLinkCol.OPERATIONAL_FLOW_LIMIT: {
                OperationalFlowLimitField.FROM_TO_MIN: 0.0,
                OperationalFlowLimitField.FROM_TO_MAX: forward_max,
                OperationalFlowLimitField.TO_FROM_MIN: 0.0,
                OperationalFlowLimitField.TO_FROM_MAX: reverse_max,
            },
        }
    )


def _unrated_min_flow_note(min_flow: float) -> str:
    return (
        f"Line carries a Min Flow of {min_flow} MW but no Max Flow to scale it "
        "against, so it moves power one way only"
    )


def _property(line: StagedLine, plexos_property: str, default: float) -> float:
    value = line.properties.get(plexos_property)
    return default if value is None else value
