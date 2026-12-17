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
    LIMIT_MULTIPLE_FIELD,
    RATING_SERIES_FIELD,
    ControllableLineExtension,
    ExtensionKind,
    LineExtension,
    TransformerExtension,
    companion_filename,
)
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import (
    EXTENSIONS_PREFIX,
    UNIT_DOLLARS_PER_MWH,
    UNIT_KM,
    UNIT_KV,
    UNIT_MVA,
    UNIT_MW,
)
from interop.plugins.shared.plexos_constants import PlexosClass, PlexosProperty
from interop.plugins.shared.plexos_line_spans import (
    DifferenceSpan,
    StaticPair,
    ValueSpan,
    build_difference_spans,
    build_line_spans,
)
from interop.plugins.shared.plexos_line_window import (
    NO_OUTAGE,
    SINGLE_CIRCUIT,
    LineService,
    build_circuits,
    find_enforcement,
    find_limit_multiple,
)
from interop.plugins.shared.plexos_pypsa_translations._transmission import (
    IMPEDANCE_PROPERTIES,
    EndpointlessLine,
    StagedLine,
    is_bounded_either_way,
    read_transmission,
    record_dated_impedance,
    report_no_reactance,
    report_zero_impedance,
    warn_about_dated_impedance,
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
from interop.plugins.shared.plexos_sienna_translations._shared import SiennaComponentReporter
from interop.plugins.shared.plexos_user_mappings import (
    PlexosImpedanceUnit,
    PlexosNetworkConvention,
    build_impedance_unit,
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
    "Units less Units Out at the snapshot where the most circuits stay in service, which "
    "is the circuits the line keeps for some part of the window"
)
_UNBOUNDED_RATING_NOTE = (
    "the dated rating states no number at some snapshot of the window, so no peak and no "
    "share of a peak holds it, and the rating keeps the static value of the line"
)
_SAMPLED_RATING_NOTE = (
    "a companion parquet names a snapshot and a component and no replication. So a dated "
    "rating of more than one replication holds the peak of the window."
)
_DATED_LIMIT_NOTE = (
    "SiennaSchemas holds no series against a rating. So the Enforce Limits value in force "
    "when the window opens applies to the whole window."
)
_LOST_RATING_SERIES_NOTE = (
    "the rating is dated, and only a Sienna Line carries a rating series, so the rating "
    "holds the peak of the window for the whole window"
)
_BANDED_RATING_NOTE = (
    "the rating is dated and states several bands, the tightest of which governs, and a "
    "staged series names no band, so the line keeps the tightest band for the whole window"
)
_BELOW_ZERO_RATING_NOTE = (
    "the dated rating falls below zero, and PyPSA reads a negative multiple of the rating "
    "as a bound that contradicts itself, so the line carries no flow at that snapshot"
)
_UNREAD_DATED_LIMIT_NOTE = (
    "the branch of this line reads its other flow limit, so the values that the model dates "
    "against this one reach no field"
)
_UNREAD_DATED_LIMIT = SkipGroup(
    "Line(s)",
    "date the flow limit that their branch does not read",
    "so each one keeps the limit that it is read by",
)
_STATIC_BELOW_ZERO_RATING_NOTE = (
    "the model states this flow limit below zero for the whole window, which is no limit a "
    "line can hold, so the limit clamps at zero and the line carries no flow"
)
_STATIC_BELOW_ZERO_RATING = SkipGroup(
    "Line(s)",
    "state a flow limit below zero for the whole window",
    "so each one carries no flow",
)
_PARTIAL_OUTAGE_NOTE = (
    "Units Out takes the line out for part of the window alone, and a Sienna branch holds "
    "no availability series, so the line stays available for the whole window"
)
_CIRCUIT_LIMIT_NOTE = (
    "Enforce Limits is Never, and a Sienna TransformerCircuit states a rating that no "
    "sidecar field turns off, so the transformer keeps its rating as its limit"
)
_ZERO_RATING = SkipGroup(
    "Line(s)",
    "state a rating of 0.0 and an Enforce Limits of Never",
    "so each one carries no flow, because PyPSA states a limit as a multiple of the rating",
)
_UNBOUNDED_RATING = SkipGroup(
    "Line(s)",
    "state a dated rating of no number at some snapshot",
    "so each one keeps the static rating that it states",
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
_LOST_REVERSE_BOUND_NOTE = (
    "the model dates this reverse limit, and SiennaSchemas holds no series against a flow "
    "limit, so the deepest reverse flow of the window applies to the whole window"
)
_LOST_REVERSE_BOUND = SkipGroup(
    "Line(s)",
    "state a Min Flow that changes inside the window",
    "so each one keeps the deepest reverse flow of the window",
)
_BANDED_REVERSE_BOUND_NOTE = (
    "the reverse limit is dated and states several bands, the tightest of which governs, and "
    "a staged series names no band, so the line keeps the tightest band for the whole window"
)
_BANDED_REVERSE_BOUND = SkipGroup(
    "Line(s)",
    "state a dated Min Flow of several bands, which a staged series cannot tell apart",
    "so each one keeps the tightest band",
)
_LOST_RATING_SERIES = SkipGroup(
    "Line(s)",
    "state a dated rating and reach no Sienna Line",
    "so each one keeps the peak of the window for all of it",
)
_BANDED_RATING = SkipGroup(
    "Line(s)",
    "carry a dated rating of several bands, which a staged series cannot tell apart",
    "so each keeps the tightest band for the whole window",
)
_BELOW_ZERO_RATING = SkipGroup(
    "Line(s)",
    "state a dated rating below zero, which is no rating a line can hold",
    "so each one carries no flow at that snapshot",
)
_DERATED_LINE_NOTE = (
    "the model takes some circuits of this line out of service, and a Sienna branch states "
    "one rating that no availability series derates, so the line keeps its full rating"
)
_DERATED_LINE = SkipGroup(
    "Line(s)",
    "lose some circuits and keep one in service",
    "so each one keeps the rating of all its circuits",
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
_NO_BASE_IMPEDANCE_NOTE = (
    "the model states its impedance in ohms, and the voltage of the from-Node states no "
    "base impedance, so nothing converts the value and the per unit impedance takes 0.0"
)
_UNREPRESENTABLE_IMPEDANCE_NOTE = (
    "the conversion of {property} onto the system base states no number a float holds, so "
    "the per unit impedance takes 0.0"
)
_UNREPRESENTABLE_IMPEDANCE = SkipGroup(
    counted="Line(s)",
    reason="state an impedance that the conversion onto the system base cannot represent",
    outcome="so the impedance of each one takes 0.0",
)
_UNSOLVABLE_REACTANCE_NOTE = (
    "the conversion of Reactance onto the system base reaches no value a power flow can "
    "solve, so the branch moves power on its rating alone"
)
_UNSOLVABLE_REACTANCE = SkipGroup(
    counted="Line(s)",
    reason="state a Reactance that reaches no per unit value a power flow can solve",
    outcome="so each one moves power on its rating alone",
)
_NO_BASE_IMPEDANCE = SkipGroup(
    counted="Line(s)",
    reason="state an ohm impedance and run from a Node whose voltage states no base impedance",
    outcome="so the impedance of each one takes 0.0",
)
_RATING_DERIVATION = "Max Rating, else Max Flow, over the system base"
_PEAK_RATING_DERIVATION = (
    "the highest dated Max Rating, else Max Flow, of the horizon, over the system base"
)
_RATING_NOTE = "Line carries neither Max Rating nor Max Flow; rating defaults to 0.0"
_LIMITS_DERIVATION = (
    "Max Flow, else Max Rating, bounds the forward flow, at its dated peak where the window "
    "dates it, and a negative Min Flow bounds the reverse flow; the rating is the larger of "
    "the two"
)
_LIFTED_LIMITS_DERIVATION = (
    "Max Flow, else Max Rating, bounds the forward flow, and a negative Min Flow bounds the "
    "reverse flow; an Enforce Limits of Never then lifts both as a multiple of the rating"
)
_LIMITS_NOTE = "Line carries neither Max Flow nor Max Rating, so it moves no power"

_MARGINAL_COST_COLUMN = MappedColumns(("extensions.marginal_cost",), UNIT_DOLLARS_PER_MWH)
_RATINGS_COLUMN = MappedColumns(
    (SiennaLinkCol.RATING, SiennaLinkCol.OPERATIONAL_FLOW_LIMIT), UNIT_MW
)
_WHEELING_DERIVATION = "the line Wheeling Charge"
_WHEELING_NOTE = "a Sienna branch prices no flow, so the wheeling charge is dropped"
_FREE_TO_MOVE_NOTE = "Line carries no Wheeling Charge, so its flow is free to move"

_NOT_EXTENDABLE = False
_SIDECAR_CARRIER_COLUMN = MappedColumns(("extensions.carrier",))
_SIDECAR_LENGTH_COLUMN = MappedColumns(("extensions.length",), UNIT_KM)
_SIDECAR_CIRCUITS_COLUMN = MappedColumns(("extensions.num_parallel",))
_SIDECAR_LINE_EXTENDABLE_COLUMN = MappedColumns(("extensions.s_nom_extendable",))
_SIDECAR_LIMIT_MULTIPLE_COLUMN = MappedColumns((f"{EXTENSIONS_PREFIX}{LIMIT_MULTIPLE_FIELD}",))
_SIDECAR_RATING_SERIES_COLUMN = MappedColumns((f"{EXTENSIONS_PREFIX}{RATING_SERIES_FIELD}",))
_SIDECAR_LINK_EXTENDABLE_COLUMN = MappedColumns(("extensions.p_nom_extendable",))
_SIDECAR_FORWARD_BOUND_COLUMN = MappedColumns((f"{EXTENSIONS_PREFIX}p_max_pu",))
_SIDECAR_REVERSE_BOUND_COLUMN = MappedColumns((f"{EXTENSIONS_PREFIX}p_min_pu",))
_SIDECAR_STAND_IN_COLUMN = MappedColumns((f"{EXTENSIONS_PREFIX}has_stand_in_limit",))
_SIDECAR_CARRIER_NOTE = "PLEXOS does not mark a line AC or DC; the sidecar carries AC"
_SIDECAR_LENGTH_DERIVATION = "the line Length"
_SIDECAR_LENGTH_NOTE = "Line carries no Length; the sidecar length defaults to 0.0"
_SIDECAR_CIRCUITS_DERIVATION = "the line Circuits"
_SIDECAR_CIRCUITS_NOTE = "Line carries no Circuits; the sidecar holds one circuit"
_SIDECAR_EXTENDABLE_NOTE = "v1 is dispatch-only; the sidecar holds no build decision"
_LIMIT_MULTIPLE_DERIVATION = (
    "an Enforce Limits of Never, which lifts the rating off the line as a multiple of it"
)
_LIFTED_BOUNDS_DERIVATION = (
    "an Enforce Limits of Never, which lifts the limit off the branch both ways, as a "
    "multiple of the rating that the sidecar states"
)
_STAND_IN_LIMIT_DERIVATION = (
    "an Enforce Limits of Never, which makes the limit of the branch a stand-in that never "
    "binds and not the capacity of the branch"
)
_LIFTED_REVERSE_DERIVATION = (
    "an Enforce Limits of Never, which lifts the limit off the reverse flow of the branch, "
    "as the same multiple of the rating against that flow"
)
_BOUNDS_NOTE = "PLEXOS enforces the limit of this line, so its forward flow stays at the rating"
_REVERSE_BOUND_NOTE = (
    "PLEXOS enforces the limit of this line, so the ratings state its reverse flow"
)
_STAND_IN_NOTE = "PLEXOS enforces the limit of this line, so the rating bounds the flow"
_FORWARD_MINIMUM_DERIVATION = (
    "Min Flow over the flow limit of the line, which is the share of its capacity that the "
    "line must carry forward, because SiennaSchemas holds no forward minimum"
)
_RATING_SERIES_DERIVATION = (
    "{property}, which the window dates, so a companion parquet states the share of the "
    "peak that each snapshot holds"
)

_TAP_NOTE = "PLEXOS states no tap position; the transformer holds its nominal ratio"
_CIRCUIT_NOTE = "the TransformerCircuit that holds the electrical data of this transformer"
_BASE_VOLTAGES_DERIVATION = "the stated Voltage of each endpoint Node"

_ENDPOINTLESS_NOTE = "the export lost a Node From or a Node To, so this Line connects nothing"
_BUSLESS_NOTE = "an endpoint Node was not translated to a bus"


@dataclass(frozen=True)
class _LineMapping:
    """One Sienna Line: each destination value, where it came from, and what it fills.

    The last six fields fill the sidecar record of the line, because SiennaSchemas holds
    no field for any of them.
    """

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
    carrier: Decision = declares(_SIDECAR_CARRIER_COLUMN)
    length: Decision = declares(_SIDECAR_LENGTH_COLUMN)
    num_parallel: Decision = declares(_SIDECAR_CIRCUITS_COLUMN)
    s_nom_extendable: Decision = declares(_SIDECAR_LINE_EXTENDABLE_COLUMN)
    s_max_pu: Decision = declares(_SIDECAR_LIMIT_MULTIPLE_COLUMN)
    rating_series: Decision = declares(_SIDECAR_RATING_SERIES_COLUMN)


@dataclass(frozen=True)
class _LinkMapping:
    """One Sienna TwoTerminalGenericHVDCLine: each destination value and where it came from.

    ``marginal_cost``, ``carrier`` and ``p_nom_extendable`` fill the sidecar record of the
    branch, because SiennaSchemas holds no field for any of them.
    """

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
    carrier: Decision = declares(_SIDECAR_CARRIER_COLUMN)
    p_nom_extendable: Decision = declares(_SIDECAR_LINK_EXTENDABLE_COLUMN)
    p_max_pu: Decision = declares(_SIDECAR_FORWARD_BOUND_COLUMN)
    p_min_pu: Decision = declares(_SIDECAR_REVERSE_BOUND_COLUMN)
    has_stand_in_limit: Decision = declares(_SIDECAR_STAND_IN_COLUMN)


@dataclass(frozen=True)
class _TransformerMapping:
    """One Sienna TwoWindingTransformer: the circuit it names, and what the sidecar holds.

    The last four fields fill the sidecar record of the transformer, because SiennaSchemas
    holds no field for any of them.
    """

    name: str
    circuit: Decision = maps_to(SiennaTwoWindingTransformerCol.CIRCUIT)
    carrier: Decision = declares(_SIDECAR_CARRIER_COLUMN)
    length: Decision = declares(_SIDECAR_LENGTH_COLUMN)
    num_parallel: Decision = declares(_SIDECAR_CIRCUITS_COLUMN)
    s_nom_extendable: Decision = declares(_SIDECAR_LINE_EXTENDABLE_COLUMN)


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
    warned_lines: list[_WarnedLine]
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
    inputs = _build_branch_inputs(state, network, source.lines)
    _report_endpointless(reporters, source.endpointless)
    translated = _build_translated_transmission()
    _report_busless(source.lines, inputs, reporters)
    mapped = _list_bus_connected_lines(source.lines, inputs)
    _add_branches(translated, mapped, inputs, reporters, state)
    _report_unstaged(reporters, inputs, mapped)
    report_zero_impedance(reporters.link, mapped, network)
    report_no_reactance(reporters.link, mapped, network)
    _report_dated_impedance(reporters, inputs, mapped, network)
    _warn_about_warned_lines(translated.warned_lines)
    return replace(
        translated,
        line_series=inputs.series.build_share_table(translated.series_property_by_line),
    )


def _build_branch_inputs(
    state: State, network: PlexosNetworkConvention, lines: Sequence[StagedLine]
) -> _BranchInputs:
    """Everything every branch translation reads besides the line itself."""
    return _BranchInputs(
        voltage_by_bus=_build_voltage_by_bus(state),
        stated_voltage_by_node=_build_stated_voltage_by_node(state),
        network=network,
        series=build_line_series(state),
        units_spans=build_line_spans(state, PlexosProperty.UNITS),
        units_out_spans=build_line_spans(state, PlexosProperty.UNITS_OUT),
        min_flow_spans=build_line_spans(state, PlexosProperty.MIN_FLOW),
        limit_spans=build_line_spans(state, PlexosProperty.ENFORCE_LIMITS),
        in_service_spans=_build_in_service_spans(state, lines),
    )


def _build_in_service_spans(state: State, lines: Sequence[StagedLine]) -> dict[str, DifferenceSpan]:
    """How many circuits each line holds in service, snapshot by snapshot, across the window."""
    return build_difference_spans(
        state,
        PlexosProperty.UNITS,
        PlexosProperty.UNITS_OUT,
        {line.name: _build_static_service(line) for line in lines},
        subtrahend_floor=NO_OUTAGE,
    )


def _build_static_service(line: StagedLine) -> StaticPair:
    """The circuits and the circuits out the line states once, for the side its model dates."""
    return StaticPair(
        build_circuits(line.properties),
        max(line.properties.get(PlexosProperty.UNITS_OUT) or NO_OUTAGE, NO_OUTAGE),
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
        warned_lines=[],
    )


def _report_endpointless(reporters: _Reporters, endpointless: Sequence[EndpointlessLine]) -> None:
    """Record each line that names no pair of endpoints, against the type it would reach."""
    for line in endpointless:
        reporter = reporters.line if line.is_electrical else reporters.link
        reporter.record_skipped(
            SourceValue(PlexosClass.LINE, line.name, None, None), _ENDPOINTLESS_NOTE
        )


def _list_bus_connected_lines(
    lines: Sequence[StagedLine], inputs: _BranchInputs
) -> list[StagedLine]:
    """Every line both of whose endpoint Nodes became a bus."""
    return [line for line in lines if _has_bus_endpoints(line, inputs.voltage_by_bus)]


def _report_busless(
    lines: Sequence[StagedLine], inputs: _BranchInputs, reporters: _Reporters
) -> None:
    """Record each line that an endpoint Node left without a bus to connect to."""
    for line in lines:
        if _has_bus_endpoints(line, inputs.voltage_by_bus):
            continue
        reporter = reporters.line if line.is_electrical else reporters.link
        reporter.record_skipped(SourceValue(PlexosClass.LINE, line.name, None, None), _BUSLESS_NOTE)


def _add_branches(
    translated: TranslatedTransmission,
    lines: Sequence[StagedLine],
    inputs: _BranchInputs,
    reporters: _Reporters,
    state: State,
) -> None:
    """Add the branch that each line becomes."""
    first_id = build_first_free_id(state)
    for line in lines:
        _add_branch(translated, line, inputs, reporters, first_id)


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
    units: ValueSpan | None
    units_out: ValueSpan | None
    min_flow: ValueSpan | None
    limit: ValueSpan | None
    in_service: DifferenceSpan | None

    series: LineSeries

    def find_peak(self, plexos_property: str) -> float | None:
        """The peak this property reaches inside the window; None where the window dates none."""
        return self.series.find_peak(self.name, plexos_property)

    def find_usable_peak(self, line: StagedLine, plexos_property: str) -> float | None:
        """The dated peak this property reaches, where the peak says what the line holds.

        A staged series names no band, so the peak of a banded property mixes the bands and
        the tightest band, which PLEXOS applies, is not the peak. Such a line keeps the
        value the bands already collapsed to.
        """
        if plexos_property in line.banded:
            return None
        return self.find_peak(plexos_property)

    def is_below_zero(self, plexos_property: str) -> bool:
        """Whether this property of the line falls below zero at some snapshot."""
        return self.series.is_below_zero(self.name, plexos_property)

    @property
    def is_sampled(self) -> bool:
        """Whether the rating of the line states more than one replication."""
        return self.series.is_sampled(self.name, self.rating_property)

    @property
    def is_unbounded(self) -> bool:
        """Whether the dated rating of the line states no number at some snapshot."""
        return self.is_property_unbounded(self.rating_property)

    def is_property_unbounded(self, plexos_property: str) -> bool:
        """Whether this dated property of the line states no number at some snapshot."""
        return self.series.is_unbounded(self.name, plexos_property)

    @property
    def service(self) -> LineService:
        """How many circuits the line keeps in service across the window."""
        return LineService(self.units, self.units_out, self.in_service)

    @property
    def is_availability_steady(self) -> bool:
        """Whether the circuits in service hold one count for the whole window."""
        return self.service.is_steady

    @property
    def is_limit_dated(self) -> bool:
        """Whether Enforce Limits changes inside the window, which no Sienna field holds."""
        return self.limit is not None and not self.limit.is_steady

    def choose_series_property(self, line: StagedLine) -> str | None:
        """The rating property whose series the line carries, or None where it carries none.

        A line whose limit PLEXOS never enforces carries no series, because a series would put
        the limit back. A banded rating carries none either, because the staged series names no
        band and the tightest band governs.
        """
        if self.rating_peak is None or self.rating_peak <= NO_FLOW:
            return None
        if find_limit_multiple(line.properties, self.limit) is not None or self.is_sampled:
            return None
        if self.rating_property in line.banded:
            return None
        return self.rating_property


class _WarnedLine(NamedTuple):
    """One branch and the group of the warning that speaks for it."""

    group: SkipGroup
    name: str


class _BranchInputs(NamedTuple):
    """What every branch translation reads besides the line itself."""

    voltage_by_bus: dict[str, float]
    stated_voltage_by_node: dict[str, float]
    network: PlexosNetworkConvention
    series: LineSeries
    units_spans: dict[str, ValueSpan]
    units_out_spans: dict[str, ValueSpan]
    min_flow_spans: dict[str, ValueSpan]
    limit_spans: dict[str, ValueSpan]
    in_service_spans: dict[str, DifferenceSpan]

    def build_window(self, line: StagedLine) -> _WindowValues:
        """What the snapshot window says about one line, which no static property holds."""
        rating_property = _choose_rating_property(line, self.series)
        return _WindowValues(
            name=line.name,
            series=self.series,
            rating_property=rating_property,
            rating_peak=self.series.find_peak(line.name, rating_property),
            units=self.units_spans.get(line.name),
            units_out=self.units_out_spans.get(line.name),
            min_flow=self.min_flow_spans.get(line.name),
            limit=self.limit_spans.get(line.name),
            in_service=self.in_service_spans.get(line.name),
        )


def _add_branch(
    translated: TranslatedTransmission,
    line: StagedLine,
    inputs: _BranchInputs,
    reporters: _Reporters,
    first_id: int,
) -> None:
    """Add the Sienna branch that one PLEXOS Line becomes.

    A reactance that reaches no per unit value leaves no solvable electrical branch, so such
    a line moves power on its rating alone, as a line that states no reactance does.
    """
    if not line.is_electrical or not _has_solvable_reactance(line, inputs):
        if line.is_electrical:
            _report_unsolvable_reactance(translated, line, inputs, reporters.link)
        _add_link(translated, line, inputs, reporters.link, first_id)
    elif _is_voltage_step(line, inputs.stated_voltage_by_node):
        _add_transformer(translated, line, inputs, reporters, first_id)
    else:
        _add_line(translated, line, inputs, reporters.line, first_id)


def _report_unsolvable_reactance(
    translated: TranslatedTransmission,
    line: StagedLine,
    inputs: _BranchInputs,
    reporter: SiennaComponentReporter,
) -> None:
    """Name the Reactance that sent one electrical line down the transport path."""
    stated = line.properties.get(PlexosProperty.REACTANCE)
    if stated is not None:
        reporter.record_dropped(
            SourceValue(
                PlexosClass.LINE,
                line.name,
                PlexosProperty.REACTANCE,
                stated,
                build_impedance_unit(inputs.network),
            ),
            _UNSOLVABLE_REACTANCE_NOTE,
        )
    translated.warned_lines.append(_WarnedLine(_UNSOLVABLE_REACTANCE, line.name))


def _has_solvable_reactance(line: StagedLine, inputs: _BranchInputs) -> bool:
    """Whether the Reactance of the line reaches a per unit value a power flow can solve.

    A stated reactance that the conversion drives to zero solves no power flow either, so
    such a line takes the transport path as one that no base impedance converts does.
    """
    if PlexosProperty.REACTANCE in line.unstaged:
        return True
    stated = line.properties.get(PlexosProperty.REACTANCE, 0.0)
    voltage = inputs.voltage_by_bus[line.endpoints.node_from]
    converted = _find_per_unit_impedance(stated, voltage, inputs.network)
    if converted is None:
        return False
    return bool(converted) or not stated


def _report_dated_impedance(
    reporters: _Reporters,
    inputs: _BranchInputs,
    lines: list[StagedLine],
    network: PlexosNetworkConvention,
) -> None:
    """Record each impedance the model dates, against the Sienna type the line reached."""
    groups: dict[SiennaComponentReporter, list[StagedLine]] = defaultdict(list)
    for line in lines:
        groups[_choose_reporter(line, inputs, reporters)].append(line)
    dated = [
        line
        for reporter, grouped in groups.items()
        for line in record_dated_impedance(reporter, grouped, network, IMPEDANCE_PROPERTIES)
    ]
    warn_about_dated_impedance(dated)


def _report_unstaged(reporters: _Reporters, inputs: _BranchInputs, lines: list[StagedLine]) -> None:
    """Record each line value whose data file did not stage, against the type it reached."""
    groups: dict[SiennaComponentReporter, dict[str, list[str]]] = defaultdict(dict)
    for line in lines:
        if line.unstaged:
            reporter = _choose_reporter(line, inputs, reporters)
            groups[reporter][line.name] = list(line.unstaged)
    for reporter in reporters:
        report_unstaged_placeholders(reporter, PlexosClass.LINE, groups.get(reporter, {}))


def _choose_reporter(
    line: StagedLine, inputs: _BranchInputs, reporters: _Reporters
) -> SiennaComponentReporter:
    """The reporter of the Sienna type that one PLEXOS Line becomes.

    The rule is the rule of ``_add_branch``, so a report names the branch that the leg
    wrote: a line whose reactance reaches no per unit value took the transport path.
    """
    if not line.is_electrical or not _has_solvable_reactance(line, inputs):
        return reporters.link
    if _is_voltage_step(line, inputs.stated_voltage_by_node):
        return reporters.circuit
    return reporters.line


def _build_stated_voltage_by_node(state: State) -> dict[str, float]:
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


def _build_voltage_by_bus(state: State) -> dict[str, float]:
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


def _has_bus_endpoints(line: StagedLine, voltages: dict[str, float]) -> bool:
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
    _add_line_extension(translated, line, window, mapping)
    _report_line_losses(translated, reporter, line, window, mapping)
    _warn_about_no_base_impedance(translated, line, voltage, inputs.network)


def _warn_about_no_base_impedance(
    translated: TranslatedTransmission,
    line: StagedLine,
    voltage: float,
    impedance: PlexosNetworkConvention,
) -> None:
    """Name one line whose ohm impedance the voltage of its from-Node cannot convert."""
    if _has_unrepresentable_impedance(line, voltage, impedance):
        translated.warned_lines.append(_WarnedLine(_UNREPRESENTABLE_IMPEDANCE, line.name))
    if impedance.impedance_unit is PlexosImpedanceUnit.PER_UNIT or _has_base_impedance(voltage):
        return
    if not any(name in line.properties for name in IMPEDANCE_PROPERTIES):
        return
    translated.warned_lines.append(_WarnedLine(_NO_BASE_IMPEDANCE, line.name))


def _has_unrepresentable_impedance(
    line: StagedLine, voltage: float, impedance: PlexosNetworkConvention
) -> bool:
    """Whether one impedance the line states converts to no number a float holds."""
    return any(
        _find_per_unit_impedance(line.properties[name], voltage, impedance) is None
        for name in IMPEDANCE_PROPERTIES
        if name in line.properties and name not in line.unstaged
        if impedance.impedance_unit is PlexosImpedanceUnit.PER_UNIT or _has_base_impedance(voltage)
    )


def _report_line_losses(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
    mapping: _LineMapping,
) -> None:
    """Report each value of one line that a Sienna Line cannot carry."""
    _report_rating_below_zero(translated, reporter, line, window)
    _report_static_rating_below_zero(translated, reporter, line, window, window.rating_property)
    _report_unread_dated_limit(translated, reporter, line, window, window.rating_property)
    _report_zero_rating_limit(translated, reporter, line, mapping.rating.value, window)
    _report_partial_outage(translated, reporter, line, window)
    _report_derated_line(translated, reporter, line, window)
    _report_dated_limit(translated, reporter, line, window)
    _report_unbounded_rating(translated, reporter, line, window, window.rating_property)
    _report_sampled_rating(translated, reporter, line, window)
    _report_banded_rating(translated, reporter, line, window)


def _add_line_extension(
    translated: TranslatedTransmission,
    line: StagedLine,
    window: _WindowValues,
    mapping: _LineMapping,
) -> None:
    """Add the sidecar record of one line, and name the rating series that the line carries."""
    series_property = window.choose_series_property(line)
    if series_property is not None:
        translated.series_property_by_line[line.name] = series_property
    translated.line_extensions.append(_build_line_extension(mapping))


def _build_line_extension(mapping: _LineMapping) -> LineExtension:
    """The sidecar record of one line, which holds each field no Sienna field holds."""
    return LineExtension(
        name=mapping.name,
        carrier=mapping.carrier.value,
        length=mapping.length.value,
        num_parallel=mapping.num_parallel.value,
        s_nom_extendable=mapping.s_nom_extendable.value,
        s_max_pu=mapping.s_max_pu.value,
        rating_series=mapping.rating_series.value,
    )


def _report_zero_rating_limit(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    rating: float,
    window: _WindowValues,
) -> None:
    """Say so where a limit that PLEXOS never enforces stays at zero in PyPSA."""
    if rating != NO_FLOW or find_limit_multiple(line.properties, window.limit) is None:
        return
    _report_unenforced_limit(
        translated, reporter, line, _ZERO_RATING, _ZERO_RATING_LIMIT_NOTE, window
    )


def _report_unenforced_limit(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    group: SkipGroup,
    note: str,
    window: _WindowValues,
) -> None:
    """Record the limit the destination keeps although PLEXOS never enforces it, and warn."""
    translated.warned_lines.append(_WarnedLine(group, line.name))
    reporter.record_dropped(
        SourceValue(
            PlexosClass.LINE,
            line.name,
            PlexosProperty.ENFORCE_LIMITS,
            find_enforcement(line.properties, window.limit),
        ),
        note,
    )


def _report_branch_limit(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    note: str,
    window: _WindowValues,
) -> None:
    """Say so where a branch that is no Sienna Line keeps a limit PLEXOS never enforces."""
    if find_limit_multiple(line.properties, window.limit) is None:
        return
    _report_unenforced_limit(translated, reporter, line, _BRANCH_LIMIT, note, window)


def _warn_about_warned_lines(warned: list[_WarnedLine]) -> None:
    """One warning for each reason a line value did not reach the branch it became."""
    warn_about_groups((one.group, one.name) for one in warned)


def _add_transformer(
    translated: TranslatedTransmission,
    line: StagedLine,
    inputs: _BranchInputs,
    reporters: _Reporters,
    first_id: int,
) -> None:
    """Add the circuit that holds the electrical data, and the transformer that names it."""
    circuit_id = _add_circuit(translated, line, inputs, reporters.circuit, first_id)
    mapping = _add_two_winding_transformer(
        translated, line, circuit_id, reporters.transformer, first_id
    )
    _record_dropped(reporters.circuit, line, _DROPPED_LINE_PROPERTIES)
    _report_circuit_losses(translated, reporters.circuit, line, inputs.build_window(line))
    translated.transformer_extensions.append(_build_transformer_extension(mapping))


def _build_transformer_extension(mapping: _TransformerMapping) -> TransformerExtension:
    """The sidecar record of one transformer, which holds each field no Sienna field holds."""
    return TransformerExtension(
        name=mapping.name,
        carrier=mapping.carrier.value,
        length=mapping.length.value,
        num_parallel=mapping.num_parallel.value,
        s_nom_extendable=mapping.s_nom_extendable.value,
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
    _warn_about_no_base_impedance(
        translated, line, inputs.stated_voltage_by_node[line.endpoints.node_from], inputs.network
    )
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
) -> _TransformerMapping:
    """Add the TwoWindingTransformer that names the circuit of one line."""
    mapping = _derive_transformer(line, circuit_id)
    reporter.record_mapping(line.name, mapping)
    row = destination_row(mapping, SiennaTwoWindingTransformerCol.NAME, line.name)
    row[SiennaTwoWindingTransformerCol.ID] = first_id + translated.id_count
    reporter.record_id(
        line.name, SiennaTwoWindingTransformerCol.ID, row[SiennaTwoWindingTransformerCol.ID]
    )
    translated.transformers.append(row)
    return mapping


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
    translated.link_extensions.append(_build_link_extension(line, mapping))


def _build_link_extension(line: StagedLine, mapping: _LinkMapping) -> ControllableLineExtension:
    """The sidecar record of one branch that moves power on a set point.

    The record states a wheeling charge only where the Line states one, so a line that
    prices no flow leaves the PyPSA default of zero in place.
    """
    return ControllableLineExtension(
        name=mapping.name,
        carrier=mapping.carrier.value,
        p_nom_extendable=mapping.p_nom_extendable.value,
        marginal_cost=line.properties.get(PlexosProperty.WHEELING_CHARGE),
        p_max_pu=mapping.p_max_pu.value,
        p_min_pu=mapping.p_min_pu.value,
        has_stand_in_limit=mapping.has_stand_in_limit.value,
    )


# A Sienna Line prices its flow nowhere, so both wheeling charges are recorded as dropped.
_DROPPED_LINE_PROPERTIES: tuple[str, ...] = (
    PlexosProperty.WHEELING_CHARGE,
    PlexosProperty.WHEELING_CHARGE_BACK,
)

# A branch with a set point prices its forward flow in the sidecar, so only the reverse
# charge drops.
_DROPPED_LINK_PROPERTIES: tuple[str, ...] = (PlexosProperty.WHEELING_CHARGE_BACK,)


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
        available=_derive_availability(line, window),
        endpoints=_derive_endpoints(line),
        active_power_flow=Decision.default(NO_FLOW, _FLOW_NOTE),
        reactive_power_flow=Decision.default(NO_FLOW, _FLOW_NOTE),
        r=_derive_impedance(line, PlexosProperty.RESISTANCE, voltage, impedance),
        x=_derive_impedance(line, PlexosProperty.REACTANCE, voltage, impedance),
        b=Decision.default({"from": NO_SUSCEPTANCE, "to": NO_SUSCEPTANCE}, _SUSCEPTANCE_NOTE),
        g=Decision.default({"from": NO_SUSCEPTANCE, "to": NO_SUSCEPTANCE}, _SUSCEPTANCE_NOTE),
        rating=_derive_rating(line, window),
        power_units=Decision.default(SiennaUnitSystem.COMPONENT_BASE, LINE_UNITS_NOTE),
        base_power=Decision.default(SYSTEM_BASE_MVA, _BASE_POWER_NOTE),
        rating_b=Decision.default(
            PerColumn({SiennaLineCol.RATING_B: None, SiennaLineCol.RATING_C: None}), _RATING_B_NOTE
        ),
        angle_limits=Decision.default(
            {"min": -DEFAULT_ANGLE_RADIANS, "max": DEFAULT_ANGLE_RADIANS}, _ANGLE_NOTE
        ),
        carrier=Decision.default(PyPSACarrier.AC, _SIDECAR_CARRIER_NOTE),
        length=_derive_length(line),
        num_parallel=_derive_num_parallel(line),
        s_nom_extendable=Decision.default(_NOT_EXTENDABLE, _SIDECAR_EXTENDABLE_NOTE),
        s_max_pu=_derive_limit_multiple(line, window),
        rating_series=_derive_rating_series(line, window),
    )


def _derive_transformer(line: StagedLine, circuit_id: int) -> _TransformerMapping:
    return _TransformerMapping(
        name=line.name,
        circuit=Decision.default(circuit_id, _CIRCUIT_NOTE),
        carrier=Decision.default(PyPSACarrier.AC, _SIDECAR_CARRIER_NOTE),
        length=_derive_length(line),
        num_parallel=_derive_num_parallel(line),
        s_nom_extendable=Decision.default(_NOT_EXTENDABLE, _SIDECAR_EXTENDABLE_NOTE),
    )


def _derive_length(line: StagedLine) -> Decision:
    """How long the line is, which the sidecar carries and no Sienna branch field holds."""
    length = line.properties.get(PlexosProperty.LENGTH)
    if length is None:
        return Decision.default(ZERO_LENGTH, _SIDECAR_LENGTH_NOTE)
    source = SourceValue(PlexosClass.LINE, line.name, PlexosProperty.LENGTH, length, UNIT_KM)
    return Decision.derived(length, [source], _SIDECAR_LENGTH_DERIVATION)


def _derive_num_parallel(line: StagedLine) -> Decision:
    """How many circuits the line runs, which the sidecar carries and Sienna does not."""
    circuits = line.properties.get(PlexosProperty.CIRCUITS)
    if circuits is None:
        return Decision.default(SINGLE_CIRCUIT, _SIDECAR_CIRCUITS_NOTE)
    source = SourceValue(PlexosClass.LINE, line.name, PlexosProperty.CIRCUITS, circuits)
    return Decision.derived(circuits, [source], _SIDECAR_CIRCUITS_DERIVATION)


def _derive_limit_multiple(line: StagedLine, window: _WindowValues) -> Decision:
    """The multiple that lifts the limit off a line whose rating PLEXOS never enforces."""
    multiple = find_limit_multiple(line.properties, window.limit)
    if multiple is None:
        return Decision.unreported(None)
    source = SourceValue(
        PlexosClass.LINE,
        line.name,
        PlexosProperty.ENFORCE_LIMITS,
        find_enforcement(line.properties, window.limit),
    )
    return Decision.derived(multiple, [source], _LIMIT_MULTIPLE_DERIVATION)


def _derive_rating_series(line: StagedLine, window: _WindowValues) -> Decision:
    """The parquet the share of a dated rating rides in, where the line carries one."""
    series_property = window.choose_series_property(line)
    if series_property is None:
        return Decision.unreported(None)
    source = _build_line_value(line, series_property, window.rating_peak)
    return Decision.derived(
        companion_filename(ExtensionKind.LINE),
        [source],
        _RATING_SERIES_DERIVATION.format(property=series_property),
    )


def _derive_circuit(
    line: StagedLine,
    primary: float,
    secondary: float,
    impedance: PlexosNetworkConvention,
    window: _WindowValues,
) -> _CircuitMapping:
    return _CircuitMapping(
        name=line.name,
        available=_derive_availability(line, window),
        endpoints=_derive_endpoints(line),
        r=_derive_impedance(line, PlexosProperty.RESISTANCE, primary, impedance),
        x=_derive_impedance(line, PlexosProperty.REACTANCE, primary, impedance),
        tap=Decision.default(NOMINAL_TAP, _TAP_NOTE),
        rating=_derive_rating(line, window),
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
        available=_derive_availability(line, window),
        endpoints=_derive_endpoints(line),
        active_power_flow=Decision.default(NO_FLOW, _FLOW_NOTE),
        ratings=_derive_ratings(line, window),
        marginal_cost=_derive_marginal_cost(line),
        power_units=Decision.default(SiennaUnitSystem.NATURAL_UNITS, LINK_UNITS_NOTE),
        base_power=Decision.default(SYSTEM_BASE_MVA, _BASE_POWER_NOTE),
        reactive_power_limits=Decision.default(
            {"min": NO_REACTIVE_LIMIT, "max": NO_REACTIVE_LIMIT}, _REACTIVE_LIMITS_NOTE
        ),
        loss=Decision.default(loss_curve_value(0.0), _LOSS_NOTE),
        carrier=Decision.default(PyPSACarrier.AC, _SIDECAR_CARRIER_NOTE),
        p_nom_extendable=Decision.default(_NOT_EXTENDABLE, _SIDECAR_EXTENDABLE_NOTE),
        p_max_pu=_derive_forward_bound(line, window),
        p_min_pu=_derive_reverse_bound(line, window),
        has_stand_in_limit=_derive_stand_in_limit(line, window),
    )


def _derive_availability(line: StagedLine, window: _WindowValues) -> Decision:
    """Whether the line is in service for the whole window, which Units less Units Out states.

    A line that leaves service for part of the window stays available, because a Sienna
    branch holds no availability series.
    """
    if not window.service.is_stated(line.properties):
        return Decision.default(True, _AVAILABLE_NOTE)
    note = (
        _AVAILABILITY_DERIVATION
        if window.is_availability_steady
        else (_PARTIAL_AVAILABILITY_DERIVATION)
    )
    in_service = window.service.build_in_service(line.properties)
    return Decision.derived(
        in_service.span.highest > NO_OUTAGE,
        _build_availability_sources(line, window.service, in_service),
        note,
    )


def _build_availability_sources(
    line: StagedLine, service: LineService, in_service: DifferenceSpan
) -> list[SourceValue]:
    """The two counts the availability was read from, as one snapshot of the window states them.

    A count the model states nowhere names no value, because the translator default stands in
    for it and the model said nothing.
    """
    sides = in_service.highest_sides
    circuits = sides.minuend if service.has_stated_circuits(line.properties) else None
    outage = sides.subtrahend if service.has_stated_outage(line.properties) else None
    return [
        SourceValue(PlexosClass.LINE, line.name, PlexosProperty.UNITS, circuits),
        SourceValue(PlexosClass.LINE, line.name, PlexosProperty.UNITS_OUT, outage),
    ]


def _choose_clamped_property(line: StagedLine, window: _WindowValues) -> str | None:
    """The rating property whose snapshots below zero reach the branch, else None.

    A line that carries the share series clamps each such snapshot to zero, and a line whose
    whole dated rating sits at or below zero carries no rating at all. A line that keeps its
    rating because the limit is lifted, or because a staged series names no band, clamps no
    snapshot, so no snapshot of it loses its flow.
    """
    carried = window.choose_series_property(line)
    if carried is not None:
        return carried
    peak = window.rating_peak
    return window.rating_property if peak is not None and peak <= NO_FLOW else None


def _report_rating_below_zero(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where the rating that the window dates falls below zero at some snapshot.

    A rating that is below zero at every snapshot clamps to a peak of zero, so the line
    carries no share series at all and every value of the series is lost.
    """
    dated_property = _choose_clamped_property(line, window)
    if dated_property is None or not window.is_below_zero(dated_property):
        return
    _record_against_line(
        translated,
        reporter,
        _build_line_value(line, dated_property, None),
        _BELOW_ZERO_RATING,
        _BELOW_ZERO_RATING_NOTE,
    )


def _report_static_rating_below_zero(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
    plexos_property: str,
) -> None:
    """Say so where the flow limit that bounds the line falls below zero for the whole window.

    The limit that no branch reads bounds nothing, so a line of a `Max Rating` above zero
    carries flow whatever its `Max Flow` says. A dated peak replaces the static value, so a
    window that dates the limit above zero leaves the static value out of the mapping and
    out of this reading.
    """
    stated = line.properties.get(plexos_property)
    if stated is None or stated >= NO_FLOW:
        return
    if window.find_usable_peak(line, plexos_property) is not None:
        return
    _record_against_line(
        translated,
        reporter,
        _build_line_value(line, plexos_property, stated),
        _STATIC_BELOW_ZERO_RATING,
        _STATIC_BELOW_ZERO_RATING_NOTE,
    )


def _report_unread_dated_limit(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
    plexos_property: str,
) -> None:
    """Say so where the model dates the flow limit that the branch of the line does not read."""
    for unread in (PlexosProperty.MAX_RATING, PlexosProperty.MAX_FLOW):
        peak = window.find_peak(unread)
        if unread == plexos_property or peak is None:
            continue
        _record_against_line(
            translated,
            reporter,
            _build_line_value(line, unread, peak),
            _UNREAD_DATED_LIMIT,
            _UNREAD_DATED_LIMIT_NOTE,
        )


def _report_unbounded_rating(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
    plexos_property: str,
) -> None:
    """Say so where the dated limit the branch reads states no number a peak or a share holds."""
    if not window.is_property_unbounded(plexos_property):
        return
    _record_against_line(
        translated,
        reporter,
        _build_line_value(line, plexos_property, line.properties.get(plexos_property)),
        _UNBOUNDED_RATING,
        _UNBOUNDED_RATING_NOTE,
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
        _build_line_value(line, window.rating_property, window.rating_peak),
        _SAMPLED_RATING,
        _SAMPLED_RATING_NOTE,
    )


def _report_banded_rating(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where a dated rating states several bands, so its series cannot say which governs."""
    if window.rating_peak is None or window.rating_property not in line.banded:
        return
    _record_against_line(
        translated,
        reporter,
        _build_line_value(line, window.rating_property, window.rating_peak),
        _BANDED_RATING,
        _BANDED_RATING_NOTE,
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
        SourceValue(PlexosClass.LINE, line.name, PlexosProperty.ENFORCE_LIMITS, None),
        _DATED_LIMIT,
        _DATED_LIMIT_NOTE,
    )


def _report_lost_rating_series(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where a branch that is no Sienna Line loses the time shape of its rating."""
    if window.rating_peak is None or window.rating_property in line.banded:
        return
    _record_against_line(
        translated,
        reporter,
        _build_line_value(line, window.rating_property, window.rating_peak),
        _LOST_RATING_SERIES,
        _LOST_RATING_SERIES_NOTE,
    )


def _record_against_line(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    source: SourceValue,
    group: SkipGroup,
    note: str,
) -> None:
    """Record one value of the line that this hop cannot carry, and warn for its group."""
    translated.warned_lines.append(_WarnedLine(group, source.name))
    reporter.record_dropped(source, note)


def _build_line_value(line: StagedLine, plexos_property: str, value: float | None) -> SourceValue:
    """One flow property of a line, as the audit trail names it."""
    return SourceValue(
        PlexosClass.LINE, line.name, plexos_property, value, _choose_flow_unit(plexos_property)
    )


def _choose_flow_unit(plexos_property: str) -> str:
    """PLEXOS states Max Rating in MVA and Max Flow in MW."""
    return UNIT_MVA if plexos_property == PlexosProperty.MAX_RATING else UNIT_MW


def _report_circuit_losses(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Report each value of a line that steps voltage that the TransformerCircuit drops."""
    _report_static_rating_below_zero(translated, reporter, line, window, window.rating_property)
    _report_unread_dated_limit(translated, reporter, line, window, window.rating_property)
    _report_branch_limit(translated, reporter, line, _CIRCUIT_LIMIT_NOTE, window)
    _report_partial_outage(translated, reporter, line, window)
    _report_derated_line(translated, reporter, line, window)
    _report_dated_limit(translated, reporter, line, window)
    _report_lost_rating_series(translated, reporter, line, window)
    _report_unbounded_rating(translated, reporter, line, window, window.rating_property)
    _report_banded_rating(translated, reporter, line, window)


def _report_link_losses(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Report each value of a transport line that the HVDC line drops."""
    bound_property = _choose_bound_property(line, window)
    _report_static_rating_below_zero(translated, reporter, line, window, bound_property)
    _report_unread_dated_limit(translated, reporter, line, window, bound_property)
    _report_partial_outage(translated, reporter, line, window)
    _report_derated_line(translated, reporter, line, window)
    _report_dated_limit(translated, reporter, line, window)
    _report_zero_bound_limit(translated, reporter, line, window)
    _report_lost_flow_bound(translated, reporter, line, window)
    _report_lost_reverse_bound(translated, reporter, line, window)
    _report_unbounded_rating(translated, reporter, line, window, bound_property)
    _report_banded_bound(translated, reporter, line, window)


def _report_zero_bound_limit(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where a flow limit of zero that PLEXOS never enforces stays at zero in PyPSA."""
    bound = _choose_flow_bound(line, window)
    if bound is None or find_limit_multiple(line.properties, window.limit) is None:
        return
    limits = _build_flow_limits(line, bound, window)
    if max(limits.forward_max, limits.reverse_max) != NO_FLOW:
        return
    _report_unenforced_limit(
        translated, reporter, line, _ZERO_RATING, _ZERO_RATING_LIMIT_NOTE, window
    )


def _report_lost_flow_bound(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where the flow limit of a transport line is dated and only its peak lands."""
    bound = _choose_flow_bound(line, window)
    if bound is None or not bound.is_dated:
        return
    _record_against_line(
        translated,
        reporter,
        _build_line_value(line, bound.plexos_property, bound.megawatts),
        _LOST_RATING_SERIES,
        _LOST_RATING_SERIES_NOTE,
    )


def _report_banded_bound(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where a dated flow limit of a transport line states several bands."""
    bound = _choose_flow_bound(line, window)
    if bound is None or bound.plexos_property not in line.banded:
        return
    if window.find_peak(bound.plexos_property) is None:
        return
    _record_against_line(
        translated,
        reporter,
        _build_line_value(line, bound.plexos_property, bound.megawatts),
        _BANDED_RATING,
        _BANDED_RATING_NOTE,
    )


def _report_lost_reverse_bound(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where the reverse limit of a transport line is dated and one number lands."""
    if window.min_flow is None or window.min_flow.is_steady:
        return
    is_banded = PlexosProperty.MIN_FLOW in line.banded
    group = _BANDED_REVERSE_BOUND if is_banded else _LOST_REVERSE_BOUND
    note = _BANDED_REVERSE_BOUND_NOTE if is_banded else _LOST_REVERSE_BOUND_NOTE
    _record_against_line(
        translated,
        reporter,
        _build_line_value(line, PlexosProperty.MIN_FLOW, _find_min_flow(line, window)),
        group,
        note,
    )


def _report_derated_line(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where the circuits out of the line reach no Sienna rating."""
    if not window.service.is_derated(line.properties):
        return
    translated.warned_lines.append(_WarnedLine(_DERATED_LINE, line.name))
    outage = window.service.build_outage_span(line.properties)
    source = SourceValue(PlexosClass.LINE, line.name, PlexosProperty.UNITS_OUT, outage.highest)
    reporter.record_dropped(source, _DERATED_LINE_NOTE)


def _report_partial_outage(
    translated: TranslatedTransmission,
    reporter: SiennaComponentReporter,
    line: StagedLine,
    window: _WindowValues,
) -> None:
    """Say so where a service change inside the window reaches no Sienna field."""
    if window.is_availability_steady or not window.service.is_out_for_part_of_window(
        line.properties
    ):
        return
    translated.warned_lines.append(_WarnedLine(_PARTIAL_OUTAGE, line.name))
    reporter.record_dropped(_build_outage_source(line, window), _PARTIAL_OUTAGE_NOTE)


def _build_outage_source(line: StagedLine, window: _WindowValues) -> SourceValue:
    """The property whose count empties the line, at the snapshot where no circuit stays in.

    The two counts meet on the snapshot, so the pair that the span holds for its lowest
    snapshot states the counts of that one snapshot. A snapshot that states no circuit out
    empties the line through Units alone.
    """
    sides = window.service.build_in_service(line.properties).lowest_sides
    if sides.subtrahend > NO_OUTAGE:
        return SourceValue(PlexosClass.LINE, line.name, PlexosProperty.UNITS_OUT, sides.subtrahend)
    return SourceValue(PlexosClass.LINE, line.name, PlexosProperty.UNITS, sides.minuend)


def _derive_endpoints(line: StagedLine) -> Decision:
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


def _derive_impedance(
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
        PlexosClass.LINE, line.name, plexos_property, stated, build_impedance_unit(impedance)
    )
    converted = _find_per_unit_impedance(stated, voltage, impedance)
    if converted is None:
        return Decision.default(
            0.0, _build_lost_impedance_note(plexos_property, voltage, impedance)
        )
    return Decision.derived(
        converted,
        [source],
        _choose_impedance_derivation(impedance).format(property=plexos_property),
    )


def _build_lost_impedance_note(
    plexos_property: str, voltage: float, impedance: PlexosNetworkConvention
) -> str:
    """Why one impedance of a line reached no per unit value."""
    if impedance.impedance_unit is PlexosImpedanceUnit.OHM and not _has_base_impedance(voltage):
        return _NO_BASE_IMPEDANCE_NOTE
    return _UNREPRESENTABLE_IMPEDANCE_NOTE.format(property=plexos_property)


def _find_per_unit_impedance(
    stated: float, voltage: float, impedance: PlexosNetworkConvention
) -> float | None:
    """One PLEXOS impedance, in per unit on the Sienna system base, else None.

    A per unit value moves from the base the model states to the Sienna system base. An
    ohm value divides by the base impedance of the from-Node voltage. A voltage that squares
    past the largest float, or down to zero, states no base impedance, and the answer is None.
    A conversion that overflows the largest float states no number either, so it answers None
    rather than writing an infinity onto the Sienna row.
    """
    if impedance.impedance_unit is PlexosImpedanceUnit.PER_UNIT:
        return _build_rescaled(stated, impedance.impedance_base_mva)
    if not _has_base_impedance(voltage):
        return None
    return _build_rescaled(stated, voltage * voltage)


def _build_rescaled(stated: float, base: float) -> float | None:
    """``stated`` times the Sienna system base over ``base``, else None.

    The product of the value and the system base passes the largest float where the answer
    itself stands, so the division comes first where that product states no number.
    """
    product = stated * SYSTEM_BASE_MVA
    if math.isfinite(product):
        return _build_finite(product / base)
    return _build_finite(stated / base * SYSTEM_BASE_MVA)


def _build_finite(converted: float) -> float | None:
    """The converted value, or None where it states no number a float holds."""
    return converted if math.isfinite(converted) else None


def _has_base_impedance(voltage: float) -> bool:
    """Whether the voltage of a Node states a base impedance that converts an ohm value."""
    squared = voltage * voltage
    return bool(squared) and math.isfinite(squared)


def _choose_impedance_derivation(impedance: PlexosNetworkConvention) -> str:
    if impedance.impedance_unit is PlexosImpedanceUnit.PER_UNIT:
        return _PER_UNIT_DERIVATION
    return _OHM_DERIVATION


def _derive_rating(line: StagedLine, window: _WindowValues) -> Decision:
    """The rating of the line, which is the peak of the horizon where the model dates one."""
    plexos_property = window.rating_property
    unit = _choose_flow_unit(plexos_property)
    peak = window.find_usable_peak(line, plexos_property)
    if peak is not None:
        source = SourceValue(PlexosClass.LINE, line.name, plexos_property, peak, unit)
        return Decision.derived(peak / SYSTEM_BASE_MVA, [source], _PEAK_RATING_DERIVATION)
    stated = line.properties.get(plexos_property)
    if stated is None:
        return Decision.default(0.0, _build_unrated_note(line, _RATING_NOTE))
    source = SourceValue(PlexosClass.LINE, line.name, plexos_property, stated, unit)
    return Decision.derived(max(stated, NO_FLOW) / SYSTEM_BASE_MVA, [source], _RATING_DERIVATION)


def _choose_rating_property(line: StagedLine, series: LineSeries) -> str:
    """Max Rating is the limit of a line, and Max Flow the limit of one stating no rating."""
    if _has_stated_value(line, series, PlexosProperty.MAX_RATING):
        return PlexosProperty.MAX_RATING
    return PlexosProperty.MAX_FLOW


def _has_stated_value(line: StagedLine, series: LineSeries, plexos_property: str) -> bool:
    """Whether the line states the property, as one value or as a series of the window."""
    return (
        plexos_property in line.properties
        or series.find_peak(line.name, plexos_property) is not None
    )


def _derive_marginal_cost(line: StagedLine) -> Decision:
    """What one MWh costs to move over the line, which Sienna prices nowhere."""
    charge = line.properties.get(PlexosProperty.WHEELING_CHARGE)
    if charge is None:
        return Decision.default(0.0, _FREE_TO_MOVE_NOTE)
    source = SourceValue(
        PlexosClass.LINE, line.name, PlexosProperty.WHEELING_CHARGE, charge, UNIT_DOLLARS_PER_MWH
    )
    return Decision.derived(charge, [source], _WHEELING_DERIVATION)


class _FlowBound(NamedTuple):
    """The forward bound of a transport line, and the PLEXOS value it was read from."""

    megawatts: float
    plexos_property: str
    peak: float | None

    @property
    def is_dated(self) -> bool:
        """Whether the window holds a series of this bound, which no Sienna field carries."""
        return self.peak is not None


def _derive_ratings(line: StagedLine, window: _WindowValues) -> Decision:
    """The rating and the operational flow limit of a transport line, in megawatts.

    A line whose limit PLEXOS never enforces states the limit at the rating times the
    multiple the sidecar carries, so the reader of the sidecar reads the rating back as the
    capacity of the branch and the limit binds nowhere.
    """
    bound = _choose_flow_bound(line, window)
    if bound is None:
        return _derive_unrated_ratings(line)
    multiple = find_limit_multiple(line.properties, window.limit) or 1.0
    derivation = _LIMITS_DERIVATION if multiple == 1.0 else _LIFTED_LIMITS_DERIVATION
    return Decision.derived(
        _build_ratings(_build_flow_limits(line, bound, window)),
        _build_bound_sources(line, bound, window),
        derivation,
    )


class _FlowLimits(NamedTuple):
    """What a transport branch carries in each direction, in megawatts."""

    forward_max: float
    reverse_max: float
    forward_min: float


def _build_flow_limits(line: StagedLine, bound: _FlowBound, window: _WindowValues) -> _FlowLimits:
    """What the transport branch carries forward, backward and at least, in megawatts."""
    multiple = find_limit_multiple(line.properties, window.limit) or 1.0
    forward = bound.megawatts * multiple
    return _FlowLimits(
        forward_max=forward,
        reverse_max=_build_lifted_reverse_bound(line, bound, window, multiple),
        forward_min=_build_forward_minimum(line, window, forward),
    )


def _build_forward_minimum(line: StagedLine, window: _WindowValues, forward_max: float) -> float:
    """What the line must carry forward, where the model states a minimum its limit allows.

    A Min Flow above the forward limit contradicts that limit, and a Sienna branch of such a
    pair solves nowhere, so the branch keeps no minimum and the sidecar carries the number to
    the PyPSA leg alone.
    """
    min_flow = _find_min_flow(line, window)
    if min_flow is None or min_flow <= 0.0 or min_flow > forward_max:
        return 0.0
    return min_flow


def _build_lifted_reverse_bound(
    line: StagedLine, bound: _FlowBound, window: _WindowValues, multiple: float
) -> float:
    """What the line carries against its forward direction, with an unenforced limit lifted.

    A limit the model never enforces binds in neither direction, so a one way line of such a
    limit states the lifted capacity against its reverse flow as well. The sidecar states the
    same reverse bound to the PyPSA leg, so both readers of the system agree.
    """
    reverse = _build_reverse_bound(line, bound, window) * multiple
    if multiple == 1.0 or reverse != 0.0:
        return reverse
    return bound.megawatts * multiple


def _derive_forward_bound(line: StagedLine, window: _WindowValues) -> Decision:
    """The multiple of the rating that the forward flow of the branch reaches.

    The reader of the sidecar reads the capacity of the branch as the flow limit over this
    multiple, and it reads the reverse bound as a share of that capacity, so one field
    lifts the limit both ways.
    """
    multiple = find_limit_multiple(line.properties, window.limit)
    if multiple is None:
        return Decision.default(None, _BOUNDS_NOTE)
    return Decision.derived(
        multiple, [_build_enforcement_source(line, window)], _LIFTED_BOUNDS_DERIVATION
    )


def _derive_reverse_bound(line: StagedLine, window: _WindowValues) -> Decision:
    """The multiple of the rating that the reverse flow of the branch reaches.

    A limit that the model lifts off the forward flow lifts off the reverse flow by the same
    multiple, and the reader prefers this field to the ratings, so the sidecar states it.
    """
    multiple = find_limit_multiple(line.properties, window.limit)
    if multiple is not None:
        return Decision.derived(
            -multiple, [_build_enforcement_source(line, window)], _LIFTED_REVERSE_DERIVATION
        )
    return _derive_forward_minimum(line, window)


def _derive_forward_minimum(line: StagedLine, window: _WindowValues) -> Decision:
    """The share of its capacity that the line must carry forward, where the model states one.

    A Sienna branch holds no forward minimum, so a positive Min Flow travels in the sidecar
    as the lower bound of the flow, which the PyPSA leg reads back in megawatts.
    """
    bound = _choose_flow_bound(line, window)
    min_flow = _find_min_flow(line, window)
    if bound is None or min_flow is None or min_flow <= 0.0 or bound.megawatts <= 0.0:
        return Decision.default(None, _REVERSE_BOUND_NOTE)
    source = SourceValue(PlexosClass.LINE, line.name, PlexosProperty.MIN_FLOW, min_flow, UNIT_MW)
    return Decision.derived(min_flow / bound.megawatts, [source], _FORWARD_MINIMUM_DERIVATION)


def _derive_stand_in_limit(line: StagedLine, window: _WindowValues) -> Decision:
    """Whether the limit of the branch is a stand-in that never binds."""
    if find_limit_multiple(line.properties, window.limit) is None:
        return Decision.default(None, _STAND_IN_NOTE)
    return Decision.derived(
        True, [_build_enforcement_source(line, window)], _STAND_IN_LIMIT_DERIVATION
    )


def _build_enforcement_source(line: StagedLine, window: _WindowValues) -> SourceValue:
    """The Enforce Limits the window reads, as the source of a decision that reads it."""
    return SourceValue(
        PlexosClass.LINE,
        line.name,
        PlexosProperty.ENFORCE_LIMITS,
        find_enforcement(line.properties, window.limit),
    )


def _choose_bound_property(line: StagedLine, window: _WindowValues) -> str:
    """The property that bounds the flow of a transport branch, which Max Flow states first."""
    bound = _choose_flow_bound(line, window)
    return PlexosProperty.MAX_FLOW if bound is None else bound.plexos_property


def _choose_flow_bound(line: StagedLine, window: _WindowValues) -> _FlowBound | None:
    """The flow limit of the line, or None where it states neither of the two.

    Max Flow is the flow limit PLEXOS states for a line that moves power between its limits,
    so it answers first. A line that states none takes the thermal Max Rating instead. A
    stated zero is a stated limit, and never read as a limit the model left out.
    """
    for plexos_property in (PlexosProperty.MAX_FLOW, PlexosProperty.MAX_RATING):
        bound = _find_flow_bound(line, window, plexos_property)
        if bound is not None:
            return bound
    return None


def _find_flow_bound(
    line: StagedLine, window: _WindowValues, plexos_property: str
) -> _FlowBound | None:
    """One flow limit of the line, at its dated peak where the window dates it."""
    peak = window.find_usable_peak(line, plexos_property)
    if peak is not None:
        return _FlowBound(peak, plexos_property, peak)
    stated = line.properties.get(plexos_property)
    if stated is None:
        return None
    return _FlowBound(max(stated, NO_FLOW), plexos_property, None)


def _build_reverse_bound(line: StagedLine, bound: _FlowBound, window: _WindowValues) -> float:
    """What the line carries against its forward direction.

    A negative Min Flow states the reverse bound, at the deepest it reaches inside the window.
    A line that states none takes the bound either way where the bound holds either way.
    A forward bound of zero is a limit the model states, so the line moves no power at all.
    """
    if bound.megawatts == 0.0:
        return 0.0
    min_flow = _find_min_flow(line, window)
    if min_flow is not None and min_flow < 0.0:
        return -min_flow
    if min_flow is None and is_bounded_either_way(line, bound.plexos_property):
        return bound.megawatts
    return 0.0


def _find_min_flow(line: StagedLine, window: _WindowValues) -> float | None:
    """The deepest reverse flow the line reaches, which Min Flow states and the model can date.

    A staged series names no band, so a banded Min Flow keeps the band that the static
    collapse chose, as a banded rating does.
    """
    if window.min_flow is not None and PlexosProperty.MIN_FLOW not in line.banded:
        return window.min_flow.lowest
    return line.properties.get(PlexosProperty.MIN_FLOW)


def _build_bound_sources(
    line: StagedLine, bound: _FlowBound, window: _WindowValues
) -> list[SourceValue]:
    """The flow limit the line states, beside the Min Flow that bounds its reverse."""
    sources = [
        SourceValue(
            PlexosClass.LINE,
            line.name,
            bound.plexos_property,
            bound.megawatts,
            _choose_flow_unit(bound.plexos_property),
        )
    ]
    min_flow = _find_min_flow(line, window)
    if min_flow is not None:
        sources.append(
            SourceValue(PlexosClass.LINE, line.name, PlexosProperty.MIN_FLOW, min_flow, UNIT_MW)
        )
    return sources


def _derive_unrated_ratings(line: StagedLine) -> Decision:
    """A line that states no flow limit at all moves no power."""
    min_flow = line.properties.get(PlexosProperty.MIN_FLOW, 0.0)
    note = _build_unrated_min_flow_note(min_flow) if min_flow else _LIMITS_NOTE
    return Decision.default(
        _build_ratings(_FlowLimits(0.0, 0.0, 0.0)), _build_unrated_note(line, note)
    )


def _build_unrated_note(line: StagedLine, stated_nothing_note: str) -> str:
    """Why a line has no rating: a rating in a data file that did not stage, or none at all."""
    for plexos_property in (PlexosProperty.MAX_RATING, PlexosProperty.MAX_FLOW):
        if plexos_property in line.unstaged:
            return UNSTAGED_PLACEHOLDER_NOTE.format(property=plexos_property)
    return stated_nothing_note


def _build_ratings(limits: _FlowLimits) -> PerColumn:
    return PerColumn(
        {
            SiennaLinkCol.RATING: max(limits.forward_max, limits.reverse_max),
            SiennaLinkCol.OPERATIONAL_FLOW_LIMIT: {
                OperationalFlowLimitField.FROM_TO_MIN: limits.forward_min,
                OperationalFlowLimitField.FROM_TO_MAX: limits.forward_max,
                OperationalFlowLimitField.TO_FROM_MIN: 0.0,
                OperationalFlowLimitField.TO_FROM_MAX: limits.reverse_max,
            },
        }
    )


def _build_unrated_min_flow_note(min_flow: float) -> str:
    return (
        f"Line carries a Min Flow of {min_flow} MW but no Max Flow to scale it "
        "against, so it moves power one way only"
    )
