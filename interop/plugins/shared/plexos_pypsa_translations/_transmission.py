"""PLEXOS Line -> PyPSA Line or Link translation.

A Line carrying impedance (Resistance/Reactance) becomes an electrical PyPSA Line; one
carrying neither has no impedance to solve, so its flow is a decision bounded by capacity
and it becomes a Link.

PLEXOS states an impedance in per unit by its own convention, and the user states the unit
and the base in the `network` section of the mappings file, so each value reaches PyPSA in
the ohms a line states. The snapshot window decides the rest: a line that keeps no circuit
at any snapshot arrives inactive, a flow limit the model never enforces arrives lifted off
the line, and a limit that changes inside the window arrives as the peak of the window with
the share of it that each snapshot holds in a series.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import Enum, auto
from math import isfinite
from typing import Any, NamedTuple

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import (
    UNIT_DOLLARS_PER_MWH,
    UNIT_KM,
    UNIT_MVA,
    UNIT_MW,
    UNIT_OHM,
    UNIT_PER_UNIT,
    UNIT_SIEMENS,
)
from interop.plugins.shared.plexos_constants import (
    PlexosClass,
    PlexosCollection,
    PlexosObjectCol,
    PlexosProperty,
    PlexosResolvedTable,
)
from interop.plugins.shared.plexos_line_spans import (
    DifferenceRead,
    DifferenceSpan,
    StaticPair,
    ValueSpan,
    build_difference_spans,
    build_line_spans,
    build_lowest_while_in_service,
)
from interop.plugins.shared.plexos_line_window import (
    NO_OUTAGE,
    LineService,
    build_circuits,
    find_enforcement,
    find_limit_multiple,
)
from interop.plugins.shared.plexos_pypsa_translations._shared import (
    MultiValueRule,
    build_banded_properties,
    built_bus_names,
    collapse_properties_by_object,
    read_unstaged_placeholders,
    relate_child,
)
from interop.plugins.shared.plexos_pypsa_translations.constants import FULL_AVAILABILITY
from interop.plugins.shared.plexos_pypsa_translations.decisions import (
    ComponentReporter,
    Decision,
    DroppedValueRecorder,
    MappedColumns,
    PerColumn,
    SkipGroup,
    SourceValue,
    destination_row,
    maps_to,
    report_unstaged_placeholders,
    warn_about_groups,
)
from interop.plugins.shared.plexos_user_mappings import (
    PlexosImpedanceUnit,
    PlexosNetworkConvention,
    build_impedance_unit,
    build_property_unit,
)
from interop.plugins.shared.pypsa_constants import (
    DEFAULT_COMPONENT_ACTIVE,
    LINES_DESTINATION_SCHEMA,
    LINKS_DESTINATION_SCHEMA,
    PyPSABusCol,
    PyPSACarrier,
    PyPSAComponent,
    PyPSADestinationTable,
    PyPSALineCol,
    PyPSALinkCol,
)
from interop.plugins.shared.pypsa_destination import append_destination_rows
from interop.plugins.shared.pypsa_time_series import (
    append_metadata,
    build_components_on_the_window,
    metadata_row,
    series_components,
    series_timing,
)

_NO_CONDUCTANCE = 0.0
_SINGLE_CIRCUIT = 1.0
_NO_IMPEDANCE = 0.0
_UNRATED = 0.0
_ZERO_LENGTH = 0.0
_NO_REVERSE_FLOW = 0.0
_NO_CIRCUIT = 0.0
_FULL_REVERSE_FLOW = -1.0
_FULL_FORWARD_CAPACITY = 1.0
_LOSSLESS = 1.0
_FREE_TO_MOVE = 0.0
_NOT_EXTENDABLE = False

# A banded rating exports several values; the tightest bound governs (doc: Special
# business rules). Impedance and the rest keep the first band via the default.
_LINE_MULTI_VALUE_RULES: dict[str, MultiValueRule] = {
    PlexosProperty.MAX_FLOW: MultiValueRule.LOWEST,
    PlexosProperty.MAX_RATING: MultiValueRule.LOWEST,
    PlexosProperty.MIN_FLOW: MultiValueRule.HIGHEST,
}

# The two properties that can make a PLEXOS Line electrical.
IMPEDANCE_PROPERTIES: tuple[str, ...] = (PlexosProperty.RESISTANCE, PlexosProperty.REACTANCE)

# Every impedance of a line that the model can date, which the shunt susceptance joins.
DATED_IMPEDANCE_PROPERTIES: tuple[str, ...] = (*IMPEDANCE_PROPERTIES, PlexosProperty.SUSCEPTANCE)


class ImpedanceReading(Enum):
    """What the impedance a PLEXOS Line states makes it.

    One reading answers both of the questions a Line's impedance settles, so the branch it
    becomes and the event the translation records can never disagree.
    """

    ELECTRICAL = auto()
    """The Line states a reactance that is not zero, which a power flow can solve."""

    ZERO = auto()
    """The Line names an impedance and states zero for every one it names."""

    NO_REACTANCE = auto()
    """The Line states a resistance, and a reactance of zero or none that reached the run."""

    ABSENT = auto()
    """The Line names no impedance at all, which is a PLEXOS transport line."""


ZERO_IMPEDANCE_NOTE = (
    "the Line states zero for every impedance it names, so it moves power on its rating alone "
    "and becomes a transport branch"
)

DATED_IMPEDANCE_NOTE = (
    "the model dates this impedance, and no destination field holds an impedance series, so "
    "the impedance of the window that sits furthest from zero travels"
)

DATED_IMPEDANCE_SKIP = SkipGroup(
    counted="Line(s)",
    reason="state an impedance that changes inside the window",
    outcome="so each one takes the impedance of the window that sits furthest from zero",
)

ZERO_IMPEDANCE_SKIP = SkipGroup(
    counted="Line(s)",
    reason="state zero for every impedance they name",
    outcome="so each moves power on its rating alone",
)

NO_REACTANCE_NOTE = (
    "a power flow builds the admittance of a line from one over its reactance, and this line "
    "states no reactance a power flow can solve, so it moves power on its rating alone and "
    "this value reaches no field"
)
NO_REACTANCE_SKIP = SkipGroup(
    counted="Line(s)",
    reason="state no reactance that a power flow can solve",
    outcome="so each moves power on its rating alone",
)

_DATED_LIMIT_NOTE = (
    "the model changes Enforce Limits inside the window, and a PyPSA branch states one flow "
    "limit for the whole run, so the value the window opens on applies to all of it"
)
_DATED_LIMIT = SkipGroup(
    counted="Line(s)",
    reason="change Enforce Limits inside the snapshot window",
    outcome="so each one keeps the value the window opens on",
)
_BANDED_LIMIT_NOTE = (
    "the model states this dated limit in several bands, and a staged series names no band, "
    "so the tightest band applies to the whole window"
)
_BANDED_LIMIT = SkipGroup(
    counted="Line(s)",
    reason="carry a dated flow limit of several bands, which a staged series cannot tell apart",
    outcome="so each keeps the tightest band for the whole window",
)
_BELOW_ZERO_LIMIT_NOTE = (
    "the model dates this limit below zero at some snapshot, which is no limit a line can "
    "hold, so each such snapshot clamps at zero and the line carries no flow there"
)
_BELOW_ZERO_LIMIT = SkipGroup(
    counted="Line(s)",
    reason=(
        "state a dated flow limit below zero at some snapshot, which is no limit a line can hold"
    ),
    outcome="so each such snapshot clamps at zero and the line carries no flow there",
)
_BELOW_ZERO_FORWARD_LIMIT_NOTE = (
    "the model dates this limit below zero at some snapshot, which is no limit a branch can "
    "hold, so the forward flow of this branch clamps at zero there and its reverse bound "
    "still holds the flow that the model states"
)
_BELOW_ZERO_FORWARD_LIMIT = SkipGroup(
    counted="Line(s)",
    reason=(
        "state a dated flow limit below zero at some snapshot, which is no limit a branch can hold"
    ),
    outcome="so the forward flow of each one clamps at zero there",
)
_ZERO_FLOW_VOLTAGE_LAW_NOTE = (
    "the model takes every circuit of this line out at some snapshot, and PyPSA holds one "
    "topology for the whole run, so the line stays in the network at a limit of zero there "
    "and its voltage law bounds the paths beside it at that snapshot too"
)
_ZERO_FLOW_VOLTAGE_LAW = SkipGroup(
    counted="Line(s)",
    reason="lose every circuit at some snapshot and solve a power flow",
    outcome=(
        "so each one holds a limit of zero there, and its voltage law bounds the paths "
        "beside it at that snapshot too"
    ),
)
_NO_BASE_IMPEDANCE_NOTE = (
    "the model states its impedance in per unit, and the voltage of the bus this line runs "
    "from states no base impedance, so nothing converts the value and the branch moves power "
    "on its rating alone"
)
_NO_BASE_IMPEDANCE = SkipGroup(
    counted="Line(s)",
    reason="state a per unit impedance and run from a bus whose voltage states no base impedance",
    outcome="so each moves power on its rating alone",
)
_LIFTED_LIMIT_NOTE = (
    "the model dates this flow limit, and an Enforce Limits of Never lifts the limit off "
    "every snapshot of the line, so the dated value reaches no column"
)
_LIFTED_LIMIT = SkipGroup(
    counted="Line(s)",
    reason="date a flow limit and state an Enforce Limits of Never",
    outcome="so each one carries its lifted limit at every snapshot",
)
_LIFTED_REVERSE_BOUND_NOTE = (
    "the model dates this reverse flow limit, and an Enforce Limits of Never lifts the "
    "reverse bound off every snapshot of the line, so the dated value reaches no column"
)
_LIFTED_REVERSE_BOUND = SkipGroup(
    counted="Line(s)",
    reason="date a reverse flow limit and state an Enforce Limits of Never",
    outcome="so each one carries its lifted reverse bound at every snapshot",
)
_ZERO_RATING_LIMIT_NOTE = (
    "Enforce Limits is Never and the rating is 0.0, so the PyPSA flow limit stays at 0.0, "
    "because PyPSA states a limit as a multiple of the rating"
)
_ZERO_RATING_LIMIT = SkipGroup(
    counted="Line(s)",
    reason="state a rating of 0.0 and an Enforce Limits of Never",
    outcome="so each one carries no flow, because PyPSA states a limit as a multiple of the rating",
)
_UNBOUNDED_LIMIT_NOTE = (
    "the model dates this flow limit past the largest number a computer holds, so no peak "
    "bounds the branch and the value the line states for the whole run stands instead"
)
_UNBOUNDED_LIMIT = SkipGroup(
    counted="Line(s)",
    reason="date a flow limit past the largest number a computer holds",
    outcome="so each one keeps the limit that it states for the whole run",
)
_BELOW_ZERO_STATIC_LIMIT_NOTE = (
    "the model states a flow limit below zero for the whole run, which is no limit a line "
    "can hold, so the limit clamps at zero and the line carries no flow"
)
_BELOW_ZERO_STATIC_LIMIT = SkipGroup(
    counted="Line(s)",
    reason="state a flow limit below zero for the whole run",
    outcome="so each one carries no flow",
)
_DATED_CIRCUITS_NOTE = (
    "the model dates how many circuits this line runs, and a PyPSA derate divides the "
    "circuits out by one circuit count for the whole run, so the outage reaches no column"
)
_DATED_CIRCUITS = SkipGroup(
    counted="Line(s)",
    reason="date how many circuits they run",
    outcome="so each one carries its full flow at every snapshot",
)
_STATIC_OUTAGE_NOTE = (
    "the model takes circuits of this line out for the whole run, and a PyPSA derate rides "
    "on a staged series, so the outage reaches no column"
)
_STATIC_OUTAGE = SkipGroup(
    counted="Line(s)",
    reason="run with some circuits out of service for the whole run",
    outcome="so each one carries the flow of all its circuits",
)
_BOUND_CONFLICT_NOTE = (
    "the model states a Min Flow above the flow limit that some snapshot of the window "
    "leaves, so both bounds of the line hold and no flow satisfies them at that snapshot"
)
_BOUND_CONFLICT = SkipGroup(
    counted="Line(s)",
    reason="state a Min Flow above the flow limit that a snapshot of the window leaves",
    outcome="so each one holds a lower bound above its upper bound at that snapshot",
)
_UNREAD_DATED_LIMIT_NOTE = (
    "the branch of this line reads its other flow limit, so the values that the model dates "
    "against this one reach no column"
)
_UNREAD_DATED_LIMIT = SkipGroup(
    counted="Line(s)",
    reason="date the flow limit that their branch does not read",
    outcome="so each one keeps the limit that it is read by",
)
_OUTAGE_BELOW_ZERO_NOTE = (
    "the model takes fewer than no circuits out of this line, which would give the line "
    "more flow than its rating, so the outage reaches no column"
)
_OUTAGE_BELOW_ZERO = SkipGroup(
    counted="Line(s)",
    reason="state a count of circuits out below zero",
    outcome="so each one carries the flow of all its circuits",
)
_OVER_SUBSCRIBED_OUTAGE_NOTE = (
    "the model takes more circuits out of this line than it runs, which derates the line "
    "below zero, so the outage reaches no column"
)
_OVER_SUBSCRIBED_OUTAGE = SkipGroup(
    counted="Line(s)",
    reason="lose more circuits than they run",
    outcome="so each one carries its full flow at every snapshot",
)
_LOST_REVERSE_BOUND_NOTE = (
    "the model dates the reverse limit of this line, and a PyPSA link states one reverse "
    "limit for the whole run, so the deepest reverse flow of the window applies to all of it"
)
_LOST_REVERSE_BOUND = SkipGroup(
    counted="Line(s)",
    reason="date their reverse flow limit",
    outcome="so each one keeps the deepest reverse flow of the window",
)
_BANDED_REVERSE_BOUND_NOTE = (
    "the model states this dated reverse limit in several bands, and a staged series names "
    "no band, so the tightest band applies to the whole window"
)
_BANDED_REVERSE_BOUND = SkipGroup(
    counted="Line(s)",
    reason="carry a dated reverse flow limit of several bands",
    outcome="so each one keeps the tightest band",
)

# A PyPSA Line prices its flow nowhere, so both wheeling charges are recorded as dropped.
_DROPPED_LINE_PROPERTIES: tuple[str, ...] = (
    PlexosProperty.WHEELING_CHARGE,
    PlexosProperty.WHEELING_CHARGE_BACK,
)

# A Link prices its forward flow through marginal_cost, so only the reverse charge drops.
_DROPPED_LINK_PROPERTIES: tuple[str, ...] = (PlexosProperty.WHEELING_CHARGE_BACK,)

_OHMS_FROM_PER_UNIT = "{property} x the from-bus voltage squared / the stated impedance base"
_OHMS_AS_STATED = "{property}, which the model states in ohms"
_SIEMENS_FROM_PER_UNIT = "{property} x the stated impedance base / the from-bus voltage squared"
_SIEMENS_AS_STATED = "{property}, which the model states in siemens"
_ENDPOINTS_DERIVATION = "Node From / Node To memberships -> bus0 / bus1"
_S_NOM_DERIVATION = "Max Rating, else Max Flow"
_DERATE_SHARE_DERIVATION = (
    "one less the circuits out of the line over the circuits it runs, which is the share of "
    "its limit that each snapshot leaves"
)
_REVERSE_SHARE_DERIVATION = (
    "the reverse bound of the link times the share of its forward limit that each snapshot "
    "leaves, because PyPSA reads both bounds as a multiple of one rating"
)
_REVERSE_DERATE_DERIVATION = (
    "the share of its circuits that each snapshot of the line keeps, which narrows the "
    "reverse bound of the link with its forward limit"
)
_SHARE_DERIVATION = (
    "each snapshot of this property over the peak of the window, which is the share of the "
    "rating that the snapshot holds"
)
_PEAK_S_NOM_DERIVATION = "the highest Max Rating, else Max Flow, of the window"
_S_NOM_NOTE = "Line carries neither Max Rating nor Max Flow; s_nom defaults to 0.0"
_CIRCUITS_DERIVATION = "the line Circuits"
_CIRCUITS_NOTE = "Line carries no Circuits; num_parallel defaults to a single circuit"
_LENGTH_DERIVATION = "the line Length"
_LENGTH_NOTE = "Line carries no Length; length defaults to 0.0"
_CONDUCTANCE_NOTE = "PLEXOS has no shunt conductance input; g defaults to 0.0"
_LINE_ACTIVE_NOTE = "Line states neither Units nor Units Out, so it is active"
_ACTIVE_DERIVATION = "Units less Units Out, which is the circuits left in service"
_PARTIAL_ACTIVE_DERIVATION = (
    "Units less Units Out at the snapshot of the window that keeps the most circuits in "
    "service, which is the circuits the line keeps for some part of it"
)
_LINE_CARRIER_NOTE = "electrical line carrier defaults to AC"
_LINE_EXTENDABLE_NOTE = "v1 is dispatch-only; s_nom_extendable defaults to False"
_VOLTAGE_ANGLE_NOTE = "PLEXOS has no voltage-angle limits; v_ang_min and v_ang_max are left unset"
_P_NOM_DERIVATION = "the line Max Flow"
_PEAK_P_NOM_DERIVATION = "the highest Max Flow of the window"
_RATED_P_NOM_DERIVATION = "the line Max Rating, which bounds a line stating no Max Flow"
_PEAK_RATED_P_NOM_DERIVATION = (
    "the highest Max Rating of the window, which bounds a line stating no Max Flow"
)
_P_NOM_NOTE = "Line carries neither Max Flow nor Max Rating; p_nom defaults to 0.0"
_P_MIN_PU_DERIVATION = "Min Flow over the limit that bounds the forward flow"
_RATED_P_MIN_PU_DERIVATION = "the line flow limit, which holds against the forward direction too"
_LIFTED_P_MIN_PU_DERIVATION = (
    "an Enforce Limits of Never, which lifts the limit off the reverse flow as it does off "
    "the forward flow"
)
_P_MIN_PU_NOTE = "Line carries no Min Flow, so it moves power one way only"
_ENFORCED_LIMIT_NOTE = "PLEXOS enforces the flow limit of the line, so the rating binds"
_LIMIT_MULTIPLE_DERIVATION = (
    "an Enforce Limits of Never, which lifts the rating off the line as a multiple of it"
)
_EFFICIENCY_NOTE = "transport link is lossless; efficiency defaults to 1.0"
_LINK_CARRIER_NOTE = "PLEXOS does not mark a line AC or DC; carrier defaults to AC"
_LINK_EXTENDABLE_NOTE = "v1 is dispatch-only; p_nom_extendable defaults to False"
_ENDPOINTLESS_NOTE = "Line is missing a Node From or Node To membership, so it connects nothing"
_WHEELING_NOTE = "a PyPSA Line prices no flow, so the wheeling charge is dropped"
_MARGINAL_COST_DERIVATION = "the line Wheeling Charge"
_MARGINAL_COST_NOTE = "Line carries no Wheeling Charge, so its flow is free to move"


class _LimitReading(NamedTuple):
    """How one flow limit of a line reads: its unit, and the rule behind each of its forms."""

    plexos_property: str
    unit: str
    stated: str
    peak: str
    is_forward_only: bool = False
    """Whether a share of this limit bounds the forward flow of the branch alone.

    A PyPSA Link states its reverse bound against its rating and not against the series, so
    a snapshot that clamps the series holds the forward flow of the link alone.
    """


class _Bound(NamedTuple):
    """The value one flow limit of a line takes, and the rule that read it."""

    megawatts: float
    derivation: str


class _ImpedanceBase(NamedTuple):
    """The voltage one line's impedance converts against, and the unit the model states."""

    voltage: float
    network: PlexosNetworkConvention

    @property
    def is_per_unit(self) -> bool:
        """Whether the model states its impedance in per unit rather than in ohms."""
        return self.network.impedance_unit is PlexosImpedanceUnit.PER_UNIT

    @property
    def stated_impedance_unit(self) -> str:
        return build_impedance_unit(self.network)

    @property
    def stated_admittance_unit(self) -> str:
        return UNIT_PER_UNIT if self.is_per_unit else UNIT_SIEMENS

    @property
    def ohms_per_unit(self) -> float:
        """The base impedance the voltage states, which is zero where no base converts it.

        A voltage that squares past the largest float, or down to zero, gives no base, and
        the line keeps the translator default rather than stopping the run.
        """
        squared = self.voltage * self.voltage
        if not squared or not isfinite(squared):
            return _NO_IMPEDANCE
        return squared / self.network.impedance_base_mva

    def is_convertible(self, stated: float) -> bool:
        """Whether one per unit reactance of this line reaches the destination at all.

        A stated reactance that the base impedance multiplies down to zero reaches no
        destination value either, because PyPSA solves no power flow over a zero reactance.
        The ohm conversion is the one the line writes, so it is the one this reads: a
        division by the same base is the formula of a susceptance and overflows where the
        ohm value stands.
        """
        if not self.is_per_unit:
            return True
        base = self.ohms_per_unit
        if not base:
            return False
        converted = stated * base
        if not isfinite(converted):
            return False
        return bool(converted) or not stated

    def build_ohms(self, stated: float) -> float:
        """One PLEXOS impedance, in the ohms a PyPSA line states.

        A per unit value multiplies by the base impedance. An ohm value already stands in
        the destination unit.
        """
        if not self.is_per_unit:
            return stated
        return _build_finite_impedance(stated * self.ohms_per_unit)

    def build_siemens(self, stated: float) -> float:
        """One PLEXOS susceptance, in the siemens a PyPSA line states.

        A susceptance is the reciprocal of an impedance, so it divides by the same base.
        """
        if not self.is_per_unit:
            return stated
        base = self.ohms_per_unit
        return _build_finite_impedance(stated / base) if base else _NO_IMPEDANCE


def _build_finite_impedance(converted: float) -> float:
    """One converted impedance, or no impedance where the conversion leaves the float range."""
    return converted if isfinite(converted) else _NO_IMPEDANCE


class _LineWindow(NamedTuple):
    """What the snapshot window says about one line, which no static property holds."""

    service: LineService
    limit: ValueSpan | None
    min_flow: ValueSpan | None
    rating: Mapping[str, ValueSpan]
    # The lowest each dated limit reaches where a circuit of the line stays in service.
    rating_while_in_service: Mapping[str, float]

    def find_lowest_while_in_service(self, plexos_property: str) -> float | None:
        """The lowest this limit reaches at a snapshot the line runs through, else None.

        A snapshot that leaves no circuit in service empties every bound of the line, so the
        value it dates bounds nothing and no comparison of two bounds reads it. A line whose
        model dates no count of its circuits runs through every snapshot of the window.
        """
        if self.service.is_steady:
            span = self.rating.get(plexos_property)
            return None if span is None else span.lowest
        return self.rating_while_in_service.get(plexos_property)

    def find_scalar_peak(self, line: StagedLine, plexos_property: str) -> float | None:
        """The one number a destination column holds for a dated limit, which is its peak.

        A staged series names no band, so the peak of a banded property mixes the bands and
        the tightest band, which PLEXOS applies, is not the peak. A limit below zero is no
        limit a line can hold, so the peak clamps at zero. A peak that states no number is
        no bound either, so the value the line states for the whole run stands instead.
        """
        span = self.rating.get(plexos_property)
        if span is None or plexos_property in line.banded:
            return None
        if not isfinite(span.highest):
            return None
        return max(span.highest, _UNRATED)

    def find_series_peak(self, line: StagedLine, plexos_property: str) -> float | None:
        """The peak a dated limit reaches, where every snapshot can ride on it as a share.

        A snapshot that falls below zero is no limit a line can hold, so the series clamps
        it at zero and that snapshot carries no flow. A peak that states no number carries
        no series, because no share divides by it.
        """
        span = self.rating.get(plexos_property)
        if self.find_scalar_peak(line, plexos_property) is None or span is None:
            return None
        return span.highest

    def has_stated_value(self, line: StagedLine, plexos_property: str) -> bool:
        """Whether the line states the limit, as one value or as a series of the window."""
        return plexos_property in line.properties or plexos_property in self.rating

    @property
    def is_limit_dated(self) -> bool:
        """Whether Enforce Limits changes inside the window, which one PyPSA value cannot hold."""
        return self.limit is not None and not self.limit.is_steady


@dataclass(frozen=True)
class _BranchInputs:
    """What the line translation reads besides the line itself."""

    network: PlexosNetworkConvention
    voltage_by_bus: dict[str, float]
    units_spans: dict[str, ValueSpan]
    units_out_spans: dict[str, ValueSpan]
    in_service_spans: dict[str, DifferenceSpan]
    limit_spans: dict[str, ValueSpan]
    min_flow_spans: dict[str, ValueSpan]
    rating_spans: dict[str, dict[str, ValueSpan]]
    rating_in_service: dict[str, dict[str, float]]

    def build_window(self, line: StagedLine) -> _LineWindow:
        """What the snapshot window says about one line, which no static property holds."""
        return _LineWindow(
            service=LineService(
                self.units_spans.get(line.name),
                self.units_out_spans.get(line.name),
                self.in_service_spans.get(line.name),
            ),
            limit=self.limit_spans.get(line.name),
            min_flow=self.min_flow_spans.get(line.name),
            rating=self.rating_spans.get(line.name, {}),
            rating_while_in_service=self.rating_in_service.get(line.name, {}),
        )

    def build_impedance_base(self, line: StagedLine) -> _ImpedanceBase:
        """The base one line's impedance converts against, which its from-bus voltage states."""
        return _ImpedanceBase(self.voltage_by_bus.get(line.endpoints.node_from, 0.0), self.network)


class _SeriesTarget(NamedTuple):
    """Where the dated limit of one line goes, and which limit that destination reads."""

    table: str
    attribute: str
    choose_reading: Callable[[StagedLine, _LineWindow], _LimitReading]


class Endpoints(NamedTuple):
    """The two Nodes a PLEXOS Line connects, under its Node From / Node To memberships."""

    node_from: str
    node_to: str


@dataclass(frozen=True)
class StagedLine:
    """One staged PLEXOS Line: its endpoints, its collapsed properties, and what it becomes."""

    name: str
    endpoints: Endpoints
    properties: dict[str, float]
    is_electrical: bool
    # The properties whose value is in a data file that did not stage, so absent above.
    unstaged: tuple[str, ...] = ()
    # True where the model named an impedance and stated zero for every one it named.
    is_zero_impedance: bool = False
    # True where the model states a resistance and no reactance that a power flow can solve.
    has_no_reactance: bool = False
    # True where the model states a reactance that no base impedance converts to an ohm value.
    has_unconverted_reactance: bool = False
    # The properties the model states in more than one band, which collapse to one number.
    banded: frozenset[str] = frozenset()
    # The impedance properties the model dates, whose shape no destination field holds.
    dated_impedance: frozenset[str] = frozenset()


class EndpointlessLine(NamedTuple):
    """A staged Line whose export lost an endpoint, and the component it would have become."""

    name: str
    is_electrical: bool


@dataclass(frozen=True)
class TransmissionSource:
    """Every staged PLEXOS Line, classified, with the ones that connect nothing aside.

    ``lines`` are the candidates: both endpoint memberships resolved. ``endpointless``
    names a Line whose export lost a Node From or Node To membership, so it becomes no
    PyPSA component.
    """

    lines: tuple[StagedLine, ...]
    endpointless: tuple[EndpointlessLine, ...]


@dataclass(frozen=True)
class _LineMapping:
    """One PyPSA Line: each destination value, where it came from, and what it fills."""

    name: str
    endpoints: Decision = maps_to(PyPSALineCol.BUS0, PyPSALineCol.BUS1)
    r: Decision = maps_to(PyPSALineCol.R, unit=UNIT_OHM)
    x: Decision = maps_to(PyPSALineCol.X, unit=UNIT_OHM)
    b: Decision = maps_to(PyPSALineCol.B, unit=UNIT_SIEMENS)
    g: Decision = maps_to(PyPSALineCol.G, unit=UNIT_SIEMENS)
    s_nom: Decision = maps_to(PyPSALineCol.S_NOM, unit=UNIT_MVA)
    length: Decision = maps_to(PyPSALineCol.LENGTH, unit=UNIT_KM)
    num_parallel: Decision = maps_to(PyPSALineCol.NUM_PARALLEL)
    active: Decision = maps_to(PyPSALineCol.ACTIVE)
    carrier: Decision = maps_to(PyPSALineCol.CARRIER)
    s_nom_extendable: Decision = maps_to(PyPSALineCol.S_NOM_EXTENDABLE)
    s_max_pu: Decision = maps_to(PyPSALineCol.S_MAX_PU)
    # PLEXOS states no voltage-angle limits, so the columns are written unset and the gap
    # is reported once as NOT_MAPPED rather than as a translator default.
    voltage_angle_limits: Decision = maps_to(PyPSALineCol.V_ANG_MIN, PyPSALineCol.V_ANG_MAX)


@dataclass(frozen=True)
class _LinkMapping:
    """One PyPSA Link: each destination value, where it came from, and what it fills."""

    name: str
    endpoints: Decision = maps_to(PyPSALinkCol.BUS0, PyPSALinkCol.BUS1)
    p_nom: Decision = maps_to(PyPSALinkCol.P_NOM, unit=UNIT_MW)
    p_min_pu: Decision = maps_to(PyPSALinkCol.P_MIN_PU)
    p_max_pu: Decision = maps_to(PyPSALinkCol.P_MAX_PU)
    efficiency: Decision = maps_to(PyPSALinkCol.EFFICIENCY)
    marginal_cost: Decision = maps_to(PyPSALinkCol.MARGINAL_COST, unit=UNIT_DOLLARS_PER_MWH)
    active: Decision = maps_to(PyPSALinkCol.ACTIVE)
    carrier: Decision = maps_to(PyPSALinkCol.CARRIER)
    p_nom_extendable: Decision = maps_to(PyPSALinkCol.P_NOM_EXTENDABLE)


def map_transmission(
    state: State, recorder: ScopedRecorder, network: PlexosNetworkConvention
) -> None:
    """Write the PyPSA lines and links tables from the staged PLEXOS Lines."""
    source = read_transmission(state)
    reporters = _Reporters(
        line=ComponentReporter(recorder, PyPSAComponent.LINE),
        link=ComponentReporter(recorder, PyPSAComponent.LINK),
    )
    mappable = _record_skipped(reporters, source, built_bus_names(state))
    inputs = _build_branch_inputs(state, network, mappable)
    report_unstaged_lines(reporters.line, reporters.link, mappable)
    report_zero_impedance(reporters.link, mappable, network)
    report_no_reactance(reporters.link, mappable, network)
    report_dated_impedance(reporters.line, mappable, network)
    unconverted = _list_unconverted_reactance(_list_electrical(mappable), inputs)
    _report_no_base_impedance(reporters.link, unconverted, network)
    _write_lines(state, reporters.line, _list_solvable(mappable, unconverted), inputs)
    _write_links(
        state, reporters.link, _list_transport(mappable) + _list_fallback(unconverted), inputs
    )


def _list_unconverted_reactance(lines: list[StagedLine], inputs: _BranchInputs) -> list[StagedLine]:
    """Each electrical line whose reactance no base impedance converts to an ohm value.

    PyPSA solves no power flow over an AC line of zero reactance, so such a branch moves
    power on its rating alone, as a line that states no reactance at all does.
    """
    return [
        line
        for line in lines
        if not inputs.build_impedance_base(line).is_convertible(
            line.properties.get(PlexosProperty.REACTANCE, _NO_IMPEDANCE)
        )
    ]


def _list_fallback(unconverted: list[StagedLine]) -> list[StagedLine]:
    """Each line of the fallback, marked, so the Link keeps the symmetry the Line had."""
    return [replace(line, has_unconverted_reactance=True) for line in unconverted]


def _list_solvable(lines: list[StagedLine], unconverted: list[StagedLine]) -> list[StagedLine]:
    """The electrical lines that keep the PyPSA lines table, which a power flow can solve."""
    names = {line.name for line in unconverted}
    return [line for line in _list_electrical(lines) if line.name not in names]


def _report_no_base_impedance(
    reporter: DroppedValueRecorder, unconverted: list[StagedLine], network: PlexosNetworkConvention
) -> None:
    """Record each impedance the fallback Link loses, and warn once.

    The branch becomes a Link, which holds no impedance field at all, so every impedance the
    model states travels nowhere and not the reactance alone.
    """
    for line in unconverted:
        _record_impedance(reporter, line, network, _NO_BASE_IMPEDANCE_NOTE)
    warn_about_groups([(_NO_BASE_IMPEDANCE, line.name) for line in unconverted])


def _list_electrical(lines: list[StagedLine]) -> list[StagedLine]:
    """The lines that an impedance makes electrical, which take the PyPSA lines table."""
    return [line for line in lines if line.is_electrical]


def _list_transport(lines: list[StagedLine]) -> list[StagedLine]:
    """The lines that no impedance makes electrical, which take the PyPSA links table."""
    return [line for line in lines if not line.is_electrical]


def _build_branch_inputs(
    state: State, network: PlexosNetworkConvention, lines: list[StagedLine]
) -> _BranchInputs:
    """Every span the snapshot window gives the lines, and the voltage each bus states."""
    return _BranchInputs(
        network=network,
        voltage_by_bus=_build_voltage_by_bus(state),
        units_spans=build_line_spans(state, PlexosProperty.UNITS),
        units_out_spans=build_line_spans(state, PlexosProperty.UNITS_OUT),
        in_service_spans=_build_in_service_spans(state, lines),
        limit_spans=build_line_spans(state, PlexosProperty.ENFORCE_LIMITS),
        min_flow_spans=build_line_spans(state, PlexosProperty.MIN_FLOW),
        rating_spans=_build_rating_spans(state),
        rating_in_service=_build_rating_in_service(state, lines),
    )


def _build_voltage_by_bus(state: State) -> dict[str, float]:
    """The voltage each bus the bus mapping wrote states, which an impedance converts against."""
    buses = state.destination_tables.get(PyPSADestinationTable.BUSES)
    if buses is None:
        return {}
    return dict(
        zip(
            buses[PyPSABusCol.NAME].to_list(),
            buses[PyPSABusCol.V_NOM].to_list(),
            strict=True,
        )
    )


def _build_in_service_spans(state: State, lines: list[StagedLine]) -> dict[str, DifferenceSpan]:
    """How many circuits each line keeps in service across the window, as one span."""
    return build_difference_spans(
        state,
        PlexosProperty.UNITS,
        PlexosProperty.UNITS_OUT,
        {line.name: _build_static_service(line) for line in lines},
        subtrahend_floor=NO_OUTAGE,
    )


def _build_static_service(line: StagedLine) -> StaticPair:
    """The two counts a line states without a date, which fill the gaps of a dated pair."""
    return StaticPair(
        build_circuits(line.properties),
        max(line.properties.get(PlexosProperty.UNITS_OUT) or NO_OUTAGE, NO_OUTAGE),
    )


def _build_rating_in_service(state: State, lines: list[StagedLine]) -> dict[str, dict[str, float]]:
    """The lowest each dated flow limit reaches at a snapshot that leaves a circuit in service."""
    difference = DifferenceRead(
        PlexosProperty.UNITS,
        PlexosProperty.UNITS_OUT,
        {line.name: _build_static_service(line) for line in lines},
        subtrahend_floor=NO_OUTAGE,
    )
    lowest: dict[str, dict[str, float]] = defaultdict(dict)
    for plexos_property in _RATED_PROPERTIES:
        for name, value in build_lowest_while_in_service(
            state, plexos_property, difference
        ).items():
            lowest[name][plexos_property] = value
    return lowest


def _build_rating_spans(state: State) -> dict[str, dict[str, ValueSpan]]:
    """The span each dated flow limit covers, by line and then by the property that states it."""
    spans: dict[str, dict[str, ValueSpan]] = defaultdict(dict)
    for plexos_property in _RATED_PROPERTIES:
        for name, span in build_line_spans(state, plexos_property).items():
            spans[name][plexos_property] = span
    return spans


def report_unstaged_lines(
    line_reporter: DroppedValueRecorder,
    link_reporter: DroppedValueRecorder,
    lines: list[StagedLine],
) -> None:
    """Record and warn about each line value whose data file did not stage.

    An electrical line reports through ``line_reporter``, and a transport line through
    ``link_reporter``.
    """
    electrical = [line for line in lines if line.is_electrical]
    transport = [line for line in lines if not line.is_electrical]
    report_unstaged_placeholders(
        line_reporter, PlexosClass.LINE, _build_unstaged_by_line(electrical)
    )
    report_unstaged_placeholders(
        link_reporter, PlexosClass.LINE, _build_unstaged_by_line(transport)
    )


def _build_unstaged_by_line(lines: list[StagedLine]) -> dict[str, list[str]]:
    """The placeholders each line carries, keyed by line, for the lines that carry one."""
    return {line.name: list(line.unstaged) for line in lines if line.unstaged}


def _write_lines(
    state: State,
    reporter: ComponentReporter,
    lines: list[StagedLine],
    inputs: _BranchInputs,
) -> None:
    mappings = [_derive_line(line, *_build_line_inputs(line, inputs)) for line in lines]
    for mapping, line in zip(mappings, lines, strict=True):
        reporter.record_mapping(mapping.name, mapping)
        reporter.record_dropped(_build_line_source(line.name, None, None), _VOLTAGE_ANGLE_NOTE)
        _record_dropped(reporter, line, _DROPPED_LINE_PROPERTIES)
    _report_window_losses(reporter, lines, inputs, _LINE_SERIES_TARGET)
    _report_series(reporter, lines, inputs, _LINE_SERIES_TARGET)
    plan = _build_series_plan(state, lines, inputs)
    _report_outage_series(reporter, plan, _LINE_SERIES_TARGET)
    append_destination_rows(
        state,
        PyPSADestinationTable.LINES,
        [destination_row(mapping, PyPSALineCol.NAME, mapping.name) for mapping in mappings],
        LINES_DESTINATION_SCHEMA,
    )
    _append_series(state, lines, inputs, plan, _LINE_SERIES_TARGET)


class _LineInputs(NamedTuple):
    """What one electrical line reads besides its own properties."""

    window: _LineWindow
    base: _ImpedanceBase


def _build_line_inputs(line: StagedLine, inputs: _BranchInputs) -> _LineInputs:
    """The window and the impedance base that one electrical line reads."""
    return _LineInputs(inputs.build_window(line), inputs.build_impedance_base(line))


def _write_links(
    state: State,
    reporter: ComponentReporter,
    lines: list[StagedLine],
    inputs: _BranchInputs,
) -> None:
    mappings = [_derive_link(line, inputs.build_window(line)) for line in lines]
    for mapping, line in zip(mappings, lines, strict=True):
        reporter.record_mapping(mapping.name, mapping)
        _record_dropped(reporter, line, _DROPPED_LINK_PROPERTIES)
    _report_window_losses(reporter, lines, inputs, _LINK_SERIES_TARGET)
    _report_series(reporter, lines, inputs, _LINK_SERIES_TARGET)
    plan = _build_series_plan(state, lines, inputs)
    _report_outage_series(reporter, plan, _LINK_SERIES_TARGET)
    append_destination_rows(
        state,
        PyPSADestinationTable.LINKS,
        [destination_row(mapping, PyPSALinkCol.NAME, mapping.name) for mapping in mappings],
        LINKS_DESTINATION_SCHEMA,
    )
    _append_series(state, lines, inputs, plan, _LINK_SERIES_TARGET)
    reverse_by_line = _build_reverse_by_line(mappings)
    _report_reverse_series(reporter, lines, inputs, plan, reverse_by_line)
    _append_reverse_series(state, lines, inputs, plan, reverse_by_line)


def _build_reverse_by_line(mappings: list[_LinkMapping]) -> dict[str, float]:
    """The reverse bound of each link that moves power backwards at all."""
    return {
        mapping.name: float(mapping.p_min_pu.value)
        for mapping in mappings
        if mapping.p_min_pu.value
    }


def read_transmission(state: State) -> TransmissionSource:
    """Classify every staged PLEXOS Line."""
    source = state.source_topology.get(PlexosClass.LINE)
    if source is None:
        return TransmissionSource(lines=(), endpointless=())
    properties = collapse_properties_by_object(
        state.source_topology[PlexosResolvedTable.PROPERTIES],
        PlexosClass.LINE,
        _LINE_MULTI_VALUE_RULES,
    )
    unstaged = read_unstaged_placeholders(state, PlexosClass.LINE)
    endpoints_by_line = _build_endpoints_by_line(state)
    spans = _build_impedance_spans(state)
    banded = build_banded_properties(
        state.source_topology[PlexosResolvedTable.PROPERTIES], PlexosClass.LINE
    )
    names = sorted(source.select(PlexosObjectCol.NAME).collect()[PlexosObjectCol.NAME])
    return TransmissionSource(
        lines=tuple(
            _build_staged_line(
                name,
                endpoints_by_line[name],
                properties.get(name, {}),
                tuple(unstaged.get(name, [])),
                spans.get(name, {}),
                banded.get(name, frozenset()),
            )
            for name in names
            if name in endpoints_by_line
        ),
        endpointless=tuple(
            EndpointlessLine(
                name,
                _build_impedance_reading(
                    properties.get(name, {}),
                    tuple(unstaged.get(name, [])),
                    spans.get(name, {}),
                )
                is ImpedanceReading.ELECTRICAL,
            )
            for name in names
            if name not in endpoints_by_line
        ),
    )


def _build_impedance_spans(state: State) -> dict[str, dict[str, ValueSpan]]:
    """The span each dated impedance covers inside the window, by line and then by property."""
    spans: dict[str, dict[str, ValueSpan]] = defaultdict(dict)
    for plexos_property in DATED_IMPEDANCE_PROPERTIES:
        for name, span in build_line_spans(state, plexos_property).items():
            spans[name][plexos_property] = span
    return spans


def _build_staged_line(
    name: str,
    endpoints: Endpoints,
    properties: dict[str, float],
    unstaged: tuple[str, ...],
    spans: Mapping[str, ValueSpan],
    banded: frozenset[str],
) -> StagedLine:
    readable = {key: value for key, value in properties.items() if key not in unstaged}
    impedance = _build_impedance_reading(properties, unstaged, spans)
    return StagedLine(
        name=name,
        endpoints=endpoints,
        properties=_build_properties_furthest_from_zero(readable, spans),
        dated_impedance=frozenset(spans),
        is_electrical=impedance is ImpedanceReading.ELECTRICAL,
        unstaged=unstaged,
        is_zero_impedance=impedance is ImpedanceReading.ZERO,
        has_no_reactance=impedance is ImpedanceReading.NO_REACTANCE,
        banded=banded,
    )


def _build_impedance_reading(
    properties: dict[str, float],
    unstaged: tuple[str, ...],
    spans: Mapping[str, ValueSpan],
) -> ImpedanceReading:
    """What the impedance a Line states makes it.

    ``properties`` holds the value the window opens on, so a line whose impedance rises above
    zero later reads the value of the window that sits furthest from zero instead. PyPSA
    builds the admittance of a Line from one over its reactance, so a Line that states no
    reactance is a short that no power flow can solve and it takes the transport path. A
    reactance in a data file that did not stage is unknown, and such a line stays electrical
    and keeps the translator default, as every unstaged value does.
    """
    if PlexosProperty.REACTANCE in unstaged:
        return ImpedanceReading.ELECTRICAL
    stated = {
        name: _build_impedance_furthest_from_zero(name, properties, spans)
        for name in IMPEDANCE_PROPERTIES
        if name in properties or name in spans
    }
    if not stated and PlexosProperty.RESISTANCE not in unstaged:
        return ImpedanceReading.ABSENT
    if stated and all(value == 0.0 for value in stated.values()):
        return ImpedanceReading.ZERO
    if stated.get(PlexosProperty.REACTANCE, 0.0) != 0.0:
        return ImpedanceReading.ELECTRICAL
    return ImpedanceReading.NO_REACTANCE


def _build_impedance_furthest_from_zero(
    plexos_property: str, properties: dict[str, float], spans: Mapping[str, ValueSpan]
) -> float:
    """The value one impedance of the line reaches that sits furthest from zero."""
    span = spans.get(plexos_property)
    if span is not None:
        return _choose_furthest_from_zero(span)
    return properties[plexos_property]


def _choose_furthest_from_zero(span: ValueSpan) -> float:
    """The end of the span that sits furthest from zero, which keeps the sign it states.

    A model states a negative reactance for a line that compensates its own series
    impedance, and the value nearest zero would read as no reactance at all.
    """
    return span.lowest if abs(span.lowest) > abs(span.highest) else span.highest


def _build_properties_furthest_from_zero(
    properties: dict[str, float], spans: Mapping[str, ValueSpan]
) -> dict[str, float]:
    """The properties of the line, with each dated impedance furthest from zero.

    The branch a line becomes is decided by the same number, so a line that the window makes
    electrical never writes the zero reactance that sent it there.
    """
    if not spans:
        return properties
    resolved = dict(properties)
    for plexos_property, span in spans.items():
        resolved[plexos_property] = _choose_furthest_from_zero(span)
    return resolved


def _build_endpoints_by_line(state: State) -> dict[str, Endpoints]:
    """Lines with both endpoint memberships resolved; a line missing either is absent."""
    memberships = state.source_topology[PlexosResolvedTable.MEMBERSHIPS]
    node_from = relate_child(memberships, PlexosClass.LINE, PlexosCollection.NODE_FROM)
    node_to = relate_child(memberships, PlexosClass.LINE, PlexosCollection.NODE_TO)
    return {
        name: Endpoints(node_from=node, node_to=node_to[name])
        for name, node in node_from.items()
        if name in node_to
    }


class _Reporters(NamedTuple):
    """A PLEXOS Line reports against whichever PyPSA component it became."""

    line: ComponentReporter
    link: ComponentReporter

    def skipping(self, line: StagedLine | EndpointlessLine) -> ComponentReporter:
        return self.line if line.is_electrical else self.link


def _record_skipped(
    reporters: _Reporters, source: TransmissionSource, buses: set[str]
) -> list[StagedLine]:
    """Report every Line that cannot become transmission, and return the rest."""
    for endpointless in source.endpointless:
        reporters.skipping(endpointless).record_skipped(
            _build_line_source(endpointless.name, PlexosCollection.NODE_FROM, None),
            _ENDPOINTLESS_NOTE,
        )
    mappable = []
    for line in source.lines:
        missing = next((node for node in line.endpoints if node not in buses), None)
        if missing is None:
            mappable.append(line)
        else:
            reporters.skipping(line).record_skipped(
                _build_line_source(line.name, PlexosCollection.NODES, missing),
                f"endpoint {missing!r} was not translated to a bus",
            )
    return mappable


def report_dated_impedance(
    reporter: DroppedValueRecorder, lines: list[StagedLine], network: PlexosNetworkConvention
) -> None:
    """Record each impedance the model dates, whose shape no destination field holds.

    ``network`` states the unit of each impedance property the model gives.
    """
    dated = record_dated_impedance(reporter, lines, network, DATED_IMPEDANCE_PROPERTIES)
    warn_about_dated_impedance(dated)


def record_dated_impedance(
    reporter: DroppedValueRecorder,
    lines: list[StagedLine],
    network: PlexosNetworkConvention,
    properties: tuple[str, ...],
) -> list[StagedLine]:
    """Record each dated impedance of these lines, and give back the lines that stated one.

    ``properties`` names the impedance properties this leg reads, so a leg that has no field
    for one of them reports nothing about it. A leg that groups its lines by the destination
    type they reached records each group against its own reporter, and warns about every
    group at once.
    """
    dated = [
        line
        for line in lines
        if line.is_electrical and line.dated_impedance.intersection(properties)
    ]
    for line in dated:
        _record_dated_impedance(reporter, line, network, properties)
    return dated


def warn_about_dated_impedance(lines: list[StagedLine]) -> None:
    """Write the one warning that counts every line whose impedance the model dates."""
    warn_about_groups((DATED_IMPEDANCE_SKIP, line.name) for line in lines)


def _record_dated_impedance(
    reporter: DroppedValueRecorder,
    line: StagedLine,
    network: PlexosNetworkConvention,
    properties: tuple[str, ...],
) -> None:
    for plexos_property in sorted(line.dated_impedance.intersection(properties)):
        reporter.record_dropped(
            SourceValue(
                PlexosClass.LINE,
                line.name,
                plexos_property,
                line.properties.get(plexos_property),
                build_property_unit(plexos_property, network),
            ),
            DATED_IMPEDANCE_NOTE,
        )


def report_no_reactance(
    reporter: DroppedValueRecorder, lines: list[StagedLine], network: PlexosNetworkConvention
) -> None:
    """Record each impedance of a Line that states no solvable reactance, and warn once.

    ``network`` states the unit of each impedance property the model gives.
    """
    unsolvable = [line for line in lines if line.has_no_reactance]
    for line in unsolvable:
        _record_impedance(reporter, line, network, NO_REACTANCE_NOTE)
    warn_about_groups((NO_REACTANCE_SKIP, line.name) for line in unsolvable)


def report_zero_impedance(
    reporter: DroppedValueRecorder, lines: list[StagedLine], network: PlexosNetworkConvention
) -> None:
    """Record each zero impedance that sent a Line down the transport path, and warn once.

    ``network`` states the unit of each impedance property the model gives.
    """
    zero = [line for line in lines if line.is_zero_impedance]
    for line in zero:
        _record_impedance(reporter, line, network, ZERO_IMPEDANCE_NOTE)
    warn_about_groups((ZERO_IMPEDANCE_SKIP, line.name) for line in zero)


def _record_impedance(
    reporter: DroppedValueRecorder, line: StagedLine, network: PlexosNetworkConvention, note: str
) -> None:
    """Record each impedance the line states that the transport path has no field for."""
    for plexos_property in DATED_IMPEDANCE_PROPERTIES:
        if plexos_property in line.properties:
            reporter.record_dropped(
                SourceValue(
                    PlexosClass.LINE,
                    line.name,
                    plexos_property,
                    line.properties[plexos_property],
                    build_property_unit(plexos_property, network),
                ),
                note,
            )


def _record_dropped(
    reporter: ComponentReporter, line: StagedLine, dropped_properties: tuple[str, ...]
) -> None:
    """Report each value the line carries that PyPSA has nowhere to put."""
    for plexos_property in dropped_properties:
        charge = line.properties.get(plexos_property)
        if charge is not None:
            reporter.record_dropped(
                _build_line_source(line.name, plexos_property, charge, UNIT_DOLLARS_PER_MWH),
                _WHEELING_NOTE,
            )


def _build_line_source(
    name: str, attribute: str | None, value: object, unit: str | None = None
) -> SourceValue:
    return SourceValue(PlexosClass.LINE, name, attribute, value, unit)


# --- electrical lines ---------------------------------------------------------


def _derive_line(line: StagedLine, window: _LineWindow, base: _ImpedanceBase) -> _LineMapping:
    impedance = _derive_impedance(line, base)
    return _LineMapping(
        name=line.name,
        endpoints=_derive_endpoints(line, PyPSALineCol.BUS0, PyPSALineCol.BUS1),
        r=impedance[PyPSALineCol.R],
        x=impedance[PyPSALineCol.X],
        b=impedance[PyPSALineCol.B],
        g=Decision.default(_NO_CONDUCTANCE, _CONDUCTANCE_NOTE),
        s_nom=_derive_s_nom(line, window),
        length=_derive_length(line),
        num_parallel=_derive_num_parallel(line),
        active=_derive_active(line, window),
        carrier=Decision.default(PyPSACarrier.AC, _LINE_CARRIER_NOTE),
        s_nom_extendable=Decision.default(_NOT_EXTENDABLE, _LINE_EXTENDABLE_NOTE),
        s_max_pu=_derive_limit_multiple(line, window),
        voltage_angle_limits=Decision.unreported(None),
    )


def _derive_endpoints(line: StagedLine, bus0: str, bus1: str) -> Decision:
    node_from, node_to = line.endpoints
    return Decision.derived(
        PerColumn({bus0: node_from, bus1: node_to}),
        [
            _build_line_source(line.name, PlexosCollection.NODE_FROM, node_from),
            _build_line_source(line.name, PlexosCollection.NODE_TO, node_to),
        ],
        _ENDPOINTS_DERIVATION,
    )


def _derive_impedance(line: StagedLine, base: _ImpedanceBase) -> dict[str, Decision]:
    """The r, x and b of the line, each in the unit a PyPSA line states."""
    return {
        PyPSALineCol.R: _derive_ohms(line, PlexosProperty.RESISTANCE, PyPSALineCol.R, base),
        PyPSALineCol.X: _derive_ohms(line, PlexosProperty.REACTANCE, PyPSALineCol.X, base),
        PyPSALineCol.B: _derive_siemens(line, base),
    }


def _derive_ohms(
    line: StagedLine, plexos_property: str, column: str, base: _ImpedanceBase
) -> Decision:
    """One impedance of the line, in the ohms a PyPSA line states."""
    value = line.properties.get(plexos_property)
    if value is None:
        return Decision.default(_NO_IMPEDANCE, _build_no_impedance_note(column))
    source = _build_line_source(line.name, plexos_property, value, base.stated_impedance_unit)
    derivation = _OHMS_FROM_PER_UNIT if base.is_per_unit else _OHMS_AS_STATED
    return Decision.derived(
        base.build_ohms(value), [source], derivation.format(property=plexos_property)
    )


def _derive_siemens(line: StagedLine, base: _ImpedanceBase) -> Decision:
    """The shunt susceptance of the line, in the siemens a PyPSA line states."""
    value = line.properties.get(PlexosProperty.SUSCEPTANCE)
    if value is None:
        return Decision.default(_NO_IMPEDANCE, _build_no_impedance_note(PyPSALineCol.B))
    source = _build_line_source(
        line.name, PlexosProperty.SUSCEPTANCE, value, base.stated_admittance_unit
    )
    derivation = _SIEMENS_FROM_PER_UNIT if base.is_per_unit else _SIEMENS_AS_STATED
    return Decision.derived(
        base.build_siemens(value),
        [source],
        derivation.format(property=PlexosProperty.SUSCEPTANCE),
    )


def _build_no_impedance_note(column: str) -> str:
    return f"Line carries no value for {column}; it defaults to 0.0"


def _derive_active(line: StagedLine, window: _LineWindow) -> Decision:
    """Whether the line keeps a circuit in service at any snapshot of the window.

    A line that loses every circuit for part of the window stays active, and the share of
    its rating that each snapshot leaves rides in a series of its own.
    """
    if not window.service.is_stated(line.properties):
        return Decision.default(DEFAULT_COMPONENT_ACTIVE, _LINE_ACTIVE_NOTE)
    in_service = window.service.build_in_service(line.properties)
    note = _ACTIVE_DERIVATION if window.service.is_steady else _PARTIAL_ACTIVE_DERIVATION
    return Decision.derived(
        in_service.span.highest > _NO_CIRCUIT,
        _build_service_sources(line, window.service, in_service),
        note,
    )


def _build_service_sources(
    line: StagedLine, service: LineService, in_service: DifferenceSpan
) -> list[SourceValue]:
    """The two counts the service was read from, as one snapshot of the window states them.

    A count the model states nowhere names no value, because the translator default stands in
    for it and the model said nothing.
    """
    sides = in_service.highest_sides
    circuits = sides.minuend if service.has_stated_circuits(line.properties) else None
    outage = sides.subtrahend if service.has_stated_outage(line.properties) else None
    return [
        _build_line_source(line.name, PlexosProperty.UNITS, circuits),
        _build_line_source(line.name, PlexosProperty.UNITS_OUT, outage),
    ]


def _derive_limit_multiple(line: StagedLine, window: _LineWindow) -> Decision:
    """The multiple that lifts the limit off a line whose rating PLEXOS never enforces."""
    multiple = find_limit_multiple(line.properties, window.limit)
    if multiple is None:
        return Decision.default(_FULL_FORWARD_CAPACITY, _ENFORCED_LIMIT_NOTE)
    source = _build_line_source(
        line.name, PlexosProperty.ENFORCE_LIMITS, find_enforcement(line.properties, window.limit)
    )
    return Decision.derived(multiple, [source], _LIMIT_MULTIPLE_DERIVATION)


def _derive_s_nom(line: StagedLine, window: _LineWindow) -> Decision:
    """``Max Rating``, else ``Max Flow``; a Line carrying neither is unrated."""
    rating = _derive_limit(line, window, _choose_rating_reading(line, window))
    return Decision.default(_UNRATED, _S_NOM_NOTE) if rating is None else rating


def _choose_rating_reading(line: StagedLine, window: _LineWindow) -> _LimitReading:
    """The limit that rates an electrical line, which is the first one that states a bound.

    A Max Rating answers first, and a Max Rating that reaches no number the line can use, such
    as one that every band of it states in a data file, leaves the Max Flow to rate the line.
    """
    if _find_bound(line, window, _MAX_RATING_AS_S_NOM) is not None:
        return _MAX_RATING_AS_S_NOM
    return _MAX_FLOW_AS_S_NOM


def _derive_num_parallel(line: StagedLine) -> Decision:
    circuits = line.properties.get(PlexosProperty.CIRCUITS)
    if circuits is None:
        return Decision.default(_SINGLE_CIRCUIT, _CIRCUITS_NOTE)
    source = _build_line_source(line.name, PlexosProperty.CIRCUITS, circuits)
    return Decision.derived(circuits, [source], _CIRCUITS_DERIVATION)


def _derive_length(line: StagedLine) -> Decision:
    length = line.properties.get(PlexosProperty.LENGTH)
    if length is None:
        return Decision.default(_ZERO_LENGTH, _LENGTH_NOTE)
    source = _build_line_source(line.name, PlexosProperty.LENGTH, length, UNIT_KM)
    return Decision.derived(length, [source], _LENGTH_DERIVATION)


# --- the flow limits the window dates -----------------------------------------


def _derive_limit(line: StagedLine, window: _LineWindow, reading: _LimitReading) -> Decision | None:
    """One flow limit of the line, at its peak of the window; None where it states none."""
    bound = _find_bound(line, window, reading)
    if bound is None:
        return None
    source = _build_line_source(line.name, reading.plexos_property, bound.megawatts, reading.unit)
    return Decision.derived(bound.megawatts, [source], bound.derivation)


def _find_bound(line: StagedLine, window: _LineWindow, reading: _LimitReading) -> _Bound | None:
    """The value one flow limit of the line takes, and the rule that read it."""
    peak = window.find_scalar_peak(line, reading.plexos_property)
    if peak is not None:
        return _Bound(peak, reading.peak)
    stated = line.properties.get(reading.plexos_property)
    return None if stated is None else _Bound(max(stated, _UNRATED), reading.stated)


def _choose_series_peak(
    line: StagedLine, window: _LineWindow, reading: _LimitReading
) -> float | None:
    """The peak of a dated limit whose share every snapshot can hold, else None.

    A line whose limit PLEXOS never enforces carries no series, because a series would put
    the limit back. A limit of nothing carries none either, because the share of nothing is
    still nothing.
    """
    peak = window.find_series_peak(line, reading.plexos_property)
    if peak is None or peak <= _UNRATED:
        return None
    if find_limit_multiple(line.properties, window.limit) is not None:
        return None
    return peak


# --- transport links ----------------------------------------------------------


def _derive_link(line: StagedLine, window: _LineWindow) -> _LinkMapping:
    """A line with no impedance has no flow to solve, only a capacity bound: a Link.

    ``Max Flow`` becomes ``p_nom`` and ``Min Flow / Max Flow`` the reverse-flow fraction.
    """
    p_nom = _derive_p_nom(line, window)
    return _LinkMapping(
        name=line.name,
        endpoints=_derive_endpoints(line, PyPSALinkCol.BUS0, PyPSALinkCol.BUS1),
        p_nom=p_nom,
        p_min_pu=_derive_p_min_pu(line, window, p_nom.value),
        p_max_pu=_derive_limit_multiple(line, window),
        efficiency=Decision.default(_LOSSLESS, _EFFICIENCY_NOTE),
        marginal_cost=_derive_marginal_cost(line),
        active=_derive_active(line, window),
        carrier=Decision.default(PyPSACarrier.AC, _LINK_CARRIER_NOTE),
        p_nom_extendable=Decision.default(_NOT_EXTENDABLE, _LINK_EXTENDABLE_NOTE),
    )


def _derive_marginal_cost(line: StagedLine) -> Decision:
    """What one MWh costs to move over the line, which PyPSA prices as a marginal cost."""
    charge = line.properties.get(PlexosProperty.WHEELING_CHARGE)
    if charge is None:
        return Decision.default(_FREE_TO_MOVE, _MARGINAL_COST_NOTE)
    source = _build_line_source(
        line.name, PlexosProperty.WHEELING_CHARGE, charge, UNIT_DOLLARS_PER_MWH
    )
    return Decision.derived(charge, [source], _MARGINAL_COST_DERIVATION)


def _is_rated_by_thermal_limit(line: StagedLine, window: _LineWindow) -> bool:
    """Whether the line reads no bound from a Max Flow and reads one from a Max Rating.

    A Max Flow that reaches no number the line can use, such as one that every band of it
    states in a data file, leaves the Max Rating to bound the line.
    """
    return (
        _find_bound(line, window, _MAX_FLOW_AS_P_NOM) is None
        and _find_bound(line, window, _MAX_RATING_AS_P_NOM) is not None
    )


def is_bounded_either_way(line: StagedLine, plexos_property: str) -> bool:
    """Whether a flow limit of the line holds against its forward direction too.

    A Max Rating is a thermal limit, and a line that named an impedance was an electrical line
    whose rating holds either way, so each keeps that symmetry.
    """
    return (
        line.is_zero_impedance
        or line.has_no_reactance
        or line.has_unconverted_reactance
        or plexos_property == PlexosProperty.MAX_RATING
    )


def _choose_bound_reading(line: StagedLine, window: _LineWindow) -> _LimitReading:
    """The limit that bounds the forward flow of a transport line."""
    if _is_rated_by_thermal_limit(line, window):
        return _MAX_RATING_AS_P_NOM
    return _MAX_FLOW_AS_P_NOM


def _choose_either_way_bound(line: StagedLine, window: _LineWindow) -> _LimitReading | None:
    """The limit of a line that moves power either way, or None where the line is one way."""
    reading = _choose_bound_reading(line, window)
    if window.has_stated_value(line, reading.plexos_property) and is_bounded_either_way(
        line, reading.plexos_property
    ):
        return reading
    return None


def _derive_p_nom(line: StagedLine, window: _LineWindow) -> Decision:
    """``Max Flow``, else the thermal ``Max Rating``; a Line carrying neither moves nothing."""
    bound = _derive_limit(line, window, _choose_bound_reading(line, window))
    return Decision.default(_UNRATED, _P_NOM_NOTE) if bound is None else bound


def _derive_p_min_pu(line: StagedLine, window: _LineWindow, p_nom: float) -> Decision:
    """``Min Flow`` as a fraction of ``p_nom``; without both, the link is one-way."""
    min_flow = _find_min_flow(line, window)
    if min_flow is None:
        return _derive_p_min_pu_from_rating(line, window)
    lifted = _derive_lifted_reverse_bound(line, window)
    if lifted is not None:
        return lifted
    if not p_nom:
        return Decision.default(_NO_REVERSE_FLOW, _build_unrated_min_flow_note(min_flow))
    bound_property = _choose_bound_reading(line, window).plexos_property
    return Decision.derived(
        min_flow / p_nom,
        [
            _build_line_source(line.name, PlexosProperty.MIN_FLOW, min_flow, UNIT_MW),
            _build_line_source(line.name, bound_property, p_nom, UNIT_MW),
        ],
        _P_MIN_PU_DERIVATION,
    )


def _find_min_flow(line: StagedLine, window: _LineWindow) -> float | None:
    """The deepest reverse flow the window opens, which a dated Min Flow can deepen.

    A staged series names no band, so a banded Min Flow keeps the band that the static
    collapse chose, as a banded rating does.
    """
    if window.min_flow is not None and PlexosProperty.MIN_FLOW not in line.banded:
        return window.min_flow.lowest
    return line.properties.get(PlexosProperty.MIN_FLOW)


def _derive_lifted_reverse_bound(line: StagedLine, window: _LineWindow) -> Decision | None:
    """The reverse bound of a link whose limit PLEXOS never enforces, which binds nowhere.

    PyPSA reads both bounds as a multiple of ``p_nom``, so a limit that the model lifts off
    the forward flow has to lift off the reverse flow by the same multiple.
    """
    multiple = find_limit_multiple(line.properties, window.limit)
    if multiple is None:
        return None
    source = _build_line_source(
        line.name,
        PlexosProperty.ENFORCE_LIMITS,
        find_enforcement(line.properties, window.limit),
    )
    return Decision.derived(-multiple, [source], _LIFTED_P_MIN_PU_DERIVATION)


def _derive_p_min_pu_from_rating(line: StagedLine, window: _LineWindow) -> Decision:
    """A line whose bound holds either way carries that bound against its forward direction."""
    lifted = _derive_lifted_reverse_bound(line, window)
    if lifted is not None:
        return lifted
    reading = _choose_either_way_bound(line, window)
    if reading is None:
        return Decision.default(_NO_REVERSE_FLOW, _P_MIN_PU_NOTE)
    bound = _find_bound(line, window, reading)
    if bound is None:
        return Decision.default(_NO_REVERSE_FLOW, _P_MIN_PU_NOTE)
    source = _build_line_source(line.name, reading.plexos_property, bound.megawatts, reading.unit)
    return Decision.derived(_FULL_REVERSE_FLOW, [source], _RATED_P_MIN_PU_DERIVATION)


def _build_unrated_min_flow_note(min_flow: float) -> str:
    return (
        f"Line carries a Min Flow of {min_flow} MW but no Max Flow to scale it "
        "against, so it moves power one way only"
    )


# --- the series a dated limit rides in ----------------------------------------


def _append_series(
    state: State,
    lines: list[StagedLine],
    inputs: _BranchInputs,
    plan: _SeriesPlan,
    target: _SeriesTarget,
) -> None:
    """Write the series each line's dated limit and dated outage ask the sink to read."""
    append_metadata(
        state,
        _list_rating_rows(lines, inputs, plan, target) + _list_outage_rows(plan, target),
    )


def _report_series(
    reporter: ComponentReporter,
    lines: list[StagedLine],
    inputs: _BranchInputs,
    target: _SeriesTarget,
) -> None:
    """Record the second step of each dated limit: the series each snapshot reads.

    The first step gave the column the peak of the window, so the share of that peak is an
    event of its own and ``decisions.md`` holds the whole chain. The value is the PLEXOS
    property the series rides on, because the column holds one number for each snapshot.
    """
    mapped = MappedColumns((target.attribute,))
    for line in lines:
        window = inputs.build_window(line)
        reading = target.choose_reading(line, window)
        peak = _choose_series_peak(line, window, reading)
        if peak is None:
            continue
        source = _build_line_source(line.name, reading.plexos_property, peak, reading.unit)
        decision = Decision.derived(reading.plexos_property, [source], _SHARE_DERIVATION)
        reporter.record(line.name, mapped, decision)


def _report_outage_series(
    reporter: ComponentReporter, plan: _SeriesPlan, target: _SeriesTarget
) -> None:
    """Record the derate that the circuits out of each line write into its limit column."""
    mapped = MappedColumns((target.attribute,))
    for name, derate in sorted(plan.derate_by_line.items()):
        if not plan.is_staged(derate.plexos_property, name):
            continue
        source = _build_line_source(name, PlexosProperty.UNITS, derate.circuits)
        decision = Decision.derived(derate.plexos_property, [source], _DERATE_SHARE_DERIVATION)
        reporter.record(name, mapped, decision)


def _report_reverse_series(
    reporter: ComponentReporter,
    lines: list[StagedLine],
    inputs: _BranchInputs,
    plan: _SeriesPlan,
    reverse_by_line: dict[str, float],
) -> None:
    """Record each staged property that moves the reverse bound of a link with it."""
    mapped = MappedColumns((PyPSALinkCol.P_MIN_PU,))
    peak_by_line = _build_link_peaks(lines, inputs)
    rated_names = _build_rated_reverse_names(lines, inputs)
    for name in sorted(reverse_by_line):
        steps = _list_reverse_steps(name, peak_by_line, rated_names, plan.derate_by_line)
        for plexos_property, derivation in steps:
            if not plan.is_staged(plexos_property, name):
                continue
            source = _build_line_source(name, plexos_property, reverse_by_line[name])
            decision = Decision.derived(plexos_property, [source], derivation)
            reporter.record(name, mapped, decision)


def _list_reverse_steps(
    name: str,
    peak_by_line: dict[str, _LinkPeak],
    rated_names: frozenset[str],
    derate_by_line: dict[str, _Derate],
) -> list[tuple[str, str]]:
    """Each property that narrows one link's reverse bound, with what its share means.

    A link whose rating is its reverse bound takes both steps, because the sink multiplies
    the rows of one attribute together.
    """
    steps = []
    if name in rated_names and name in peak_by_line:
        steps.append((peak_by_line[name].plexos_property, _REVERSE_SHARE_DERIVATION))
    derate = derate_by_line.get(name)
    if derate is not None:
        steps.append((derate.plexos_property, _REVERSE_DERATE_DERIVATION))
    return steps


def _list_rating_rows(
    lines: list[StagedLine], inputs: _BranchInputs, plan: _SeriesPlan, target: _SeriesTarget
) -> list[dict[str, Any]]:
    """One row for each line whose limit the window dates, by the property that states it."""
    rows: list[dict[str, Any]] = []
    for plexos_property, peak_by_line in _build_series_peaks(lines, inputs, target).items():
        rows.extend(_list_rows_of_property(plan, target, plexos_property, peak_by_line))
    return rows


def _build_series_peaks(
    lines: list[StagedLine], inputs: _BranchInputs, target: _SeriesTarget
) -> dict[str, dict[str, float]]:
    """The peak of the window each line reaches, keyed by the property the series rides on."""
    peaks: dict[str, dict[str, float]] = defaultdict(dict)
    for line in lines:
        window = inputs.build_window(line)
        reading = target.choose_reading(line, window)
        peak = _choose_series_peak(line, window, reading)
        if peak is not None:
            peaks[reading.plexos_property][line.name] = peak
    return peaks


def _list_rows_of_property(
    plan: _SeriesPlan, target: _SeriesTarget, plexos_property: str, peak_by_line: dict[str, float]
) -> list[dict[str, Any]]:
    """The rows of one dated limit, whose staged series times them and names their lines."""
    reading = plan.readings.get(plexos_property)
    if reading is None:
        return []
    timing = reading.timing
    present = reading.components
    return [
        metadata_row(
            component_table=target.table,
            component_name=name,
            attribute=target.attribute,
            source_owner_type=PlexosClass.LINE,
            source_series_name=plexos_property,
            scaling_factor=1.0 / peak,
            timing=timing,
            lowest_source_value=_UNRATED,
        )
        for name, peak in sorted(peak_by_line.items())
        if name in present
    ]


def _append_reverse_series(
    state: State,
    lines: list[StagedLine],
    inputs: _BranchInputs,
    plan: _SeriesPlan,
    reverse_by_line: dict[str, float],
) -> None:
    """Ask the sink to move the reverse bound of each two-way link with its forward bound.

    PyPSA reads both bounds as a multiple of ``p_nom``, so an outage narrows the reverse bound
    by the share of its circuits that the line keeps. A dated rating narrows it only where the
    rating is the bound, because a Min Flow the model states holds its own megawatts at every
    snapshot.
    """
    rows: list[dict[str, Any]] = []
    peak_by_line = _build_link_peaks(lines, inputs)
    readings = plan.readings
    rated_names = _build_rated_reverse_names(lines, inputs)
    for name, reverse in sorted(reverse_by_line.items()):
        peak = peak_by_line.get(name) if name in rated_names else None
        rated = _list_reverse_rating_rows(readings, name, reverse, peak)
        carried = bool(rated) and _is_on_the_window(readings, peak, name)
        rows.extend(rated)
        rows.extend(
            _list_reverse_outage_rows(
                readings, name, plan.derate_by_line.get(name), None if carried else reverse
            )
        )
    append_metadata(state, rows)


def _is_on_the_window(
    readings: dict[str, _StagedReading], rated: _LinkPeak | None, name: str
) -> bool:
    """Whether the dated bound of one link reaches the network, so it carries the bound.

    A profile that does not fit the snapshot window leaves the network, so the row of it
    carries no bound and the derate of the line must carry the bound instead.
    """
    if rated is None:
        return False
    reading = readings.get(rated.plexos_property)
    return reading is not None and name in reading.on_the_window


class _StagedReading(NamedTuple):
    """Which lines one staged property names, and the timing every row of it takes.

    One read of the staged table answers for every line, so the walk over the links reads
    no table of its own.
    """

    components: frozenset[str]
    timing: tuple[int, str, int]
    # The lines whose values of this property fit the snapshot window, so a row of it stays.
    on_the_window: frozenset[str] = frozenset()


class _SeriesPlan(NamedTuple):
    """What the staged series of one translation state, read once for the whole run.

    A reading of a staged table scans it, and the reports and the metadata rows ask the same
    questions of it, so both read this one plan.
    """

    readings: dict[str, _StagedReading]
    derate_by_line: dict[str, _Derate]

    def is_staged(self, plexos_property: str, name: str) -> bool:
        """Whether the staged table of one property names one line."""
        reading = self.readings.get(plexos_property)
        return reading is not None and name in reading.components


def _build_series_plan(state: State, lines: list[StagedLine], inputs: _BranchInputs) -> _SeriesPlan:
    """Every staged reading and every derate of one translation, built once."""
    return _SeriesPlan(_build_staged_readings(state), _build_derate_by_line(lines, inputs))


def _build_staged_readings(state: State) -> dict[str, _StagedReading]:
    """One reading of each staged property that a reverse bound rides on."""
    readings = {}
    for plexos_property in (*_RATED_PROPERTIES, PlexosProperty.UNITS_OUT, PlexosProperty.UNITS):
        key = (PlexosClass.LINE, plexos_property)
        staged = state.source_time_series.get(key)
        if staged is None:
            continue
        readings[plexos_property] = _StagedReading(
            frozenset(series_components(staged)),
            series_timing(staged),
            build_components_on_the_window(state, key),
        )
    return readings


def _build_rated_reverse_names(lines: list[StagedLine], inputs: _BranchInputs) -> frozenset[str]:
    """The links whose reverse bound is the forward rating, which a dated rating narrows."""
    return frozenset(
        line.name for line in lines if _find_min_flow(line, inputs.build_window(line)) is None
    )


class _LinkPeak(NamedTuple):
    """The property a link's dated bound rides on, and the peak each snapshot shares."""

    plexos_property: str
    peak: float


def _build_link_peaks(lines: list[StagedLine], inputs: _BranchInputs) -> dict[str, _LinkPeak]:
    """The dated bound each link carries, by line, for the links that carry one."""
    peaks: dict[str, _LinkPeak] = {}
    for plexos_property, peak_by_line in _build_series_peaks(
        lines, inputs, _LINK_SERIES_TARGET
    ).items():
        for name, peak in peak_by_line.items():
            peaks[name] = _LinkPeak(plexos_property, peak)
    return peaks


def _list_reverse_rating_rows(
    readings: dict[str, _StagedReading], name: str, reverse: float, rated: _LinkPeak | None
) -> list[dict[str, Any]]:
    """The share of its peak that one link's dated bound leaves, against its reverse flow."""
    if rated is None:
        return []
    reading = readings.get(rated.plexos_property)
    if reading is None or name not in reading.components:
        return []
    return [
        metadata_row(
            component_table=PyPSADestinationTable.LINKS,
            component_name=name,
            attribute=PyPSALinkCol.P_MIN_PU,
            source_owner_type=PlexosClass.LINE,
            source_series_name=rated.plexos_property,
            scaling_factor=reverse / rated.peak,
            timing=reading.timing,
            lowest_source_value=_UNRATED,
        )
    ]


def _list_reverse_outage_rows(
    readings: dict[str, _StagedReading],
    name: str,
    derate: _Derate | None,
    reverse: float | None,
) -> list[dict[str, Any]]:
    """The share of its circuits that one link keeps, against its reverse flow.

    ``reverse`` is the bound itself where no dated rating carries it already, because the
    sink multiplies the rows of one attribute together and one row alone holds the bound.
    """
    if derate is None:
        return []
    reading = readings.get(derate.plexos_property)
    if reading is None or name not in reading.components:
        return []
    scale = FULL_AVAILABILITY if reverse is None else reverse
    reverse_derate = _Derate(derate.plexos_property, derate.circuits, scale)
    return [
        metadata_row(
            component_table=PyPSADestinationTable.LINKS,
            component_name=name,
            attribute=PyPSALinkCol.P_MIN_PU,
            source_owner_type=PlexosClass.LINE,
            source_series_name=derate.plexos_property,
            scaling_factor=reverse_derate.build_scaling(),
            offset=reverse_derate.build_offset(),
            timing=reading.timing,
        )
    ]


class _Derate(NamedTuple):
    """How the circuits one line keeps in service narrow its limit at each snapshot.

    ``plexos_property`` is the staged series the column rides on. ``lift`` is the multiple
    that a limit PLEXOS never enforces carries, which is one where PLEXOS enforces the limit,
    and the bound itself on a reverse column.
    """

    plexos_property: str
    circuits: float
    lift: float = FULL_AVAILABILITY

    def build_scaling(self) -> float:
        """What the sink multiplies each staged value of the series by."""
        if self.plexos_property == PlexosProperty.UNITS_OUT:
            return -self.lift / self.circuits
        return self.lift / self.circuits

    def build_offset(self) -> float:
        """What the sink adds to each scaled value of the series."""
        if self.plexos_property == PlexosProperty.UNITS_OUT:
            return self.lift
        return 0.0


def _list_outage_rows(plan: _SeriesPlan, target: _SeriesTarget) -> list[dict[str, Any]]:
    """Derate each line by the circuits its model keeps in service at each snapshot."""
    rows = []
    for name, derate in sorted(plan.derate_by_line.items()):
        reading = plan.readings.get(derate.plexos_property)
        if reading is None or name not in reading.components:
            continue
        rows.append(
            metadata_row(
                component_table=target.table,
                component_name=name,
                attribute=target.attribute,
                source_owner_type=PlexosClass.LINE,
                source_series_name=derate.plexos_property,
                scaling_factor=derate.build_scaling(),
                offset=derate.build_offset(),
                timing=reading.timing,
            )
        )
    return rows


def _build_derate_by_line(lines: list[StagedLine], inputs: _BranchInputs) -> dict[str, _Derate]:
    """The derate each line carries, for the lines whose circuits narrow their limit."""
    derates = {}
    for line in lines:
        derate = _find_derate(line, inputs.build_window(line))
        if derate is not None:
            derates[line.name] = derate
    return derates


def _find_derate(line: StagedLine, window: _LineWindow) -> _Derate | None:
    """How the circuits of one line narrow its limit, or None where they narrow none.

    A line whose limit PLEXOS never enforces empties at a full outage as any other line does,
    so its derate carries the multiple that lifts the limit and the column still reaches zero
    where no circuit of the line stays in service.
    """
    if not _derive_active(line, window).value:
        return None
    circuits = window.service.build_circuit_span(line.properties)
    lift = find_limit_multiple(line.properties, window.limit) or FULL_AVAILABILITY
    if _is_derate_usable(line, window):
        return _Derate(PlexosProperty.UNITS_OUT, circuits.highest, lift)
    if _is_dated_by_its_circuits(line, window):
        return _Derate(PlexosProperty.UNITS, circuits.highest, lift)
    return None


def _is_dated_by_its_circuits(line: StagedLine, window: _LineWindow) -> bool:
    """Whether the circuits the line runs date its limit, because no circuit of it is out.

    A model that dates Units alone states how many circuits stand at each snapshot, so the
    share of its highest count is the share of the limit that the snapshot holds.
    """
    circuits = window.service.build_circuit_span(line.properties)
    outage = window.service.build_outage_span(line.properties)
    return (
        not circuits.is_steady
        and outage.highest <= NO_OUTAGE
        and circuits.highest > _NO_CIRCUIT
        and circuits.lowest >= _NO_CIRCUIT
    )


def _can_carry_a_derate(line: StagedLine, window: _LineWindow) -> bool:
    """Whether the circuits of the line reach a column at all."""
    return _find_derate(line, window) is not None


# --- what the window states and the network cannot hold -----------------------


def _is_derate_usable(line: StagedLine, window: _LineWindow) -> bool:
    """Whether the circuits out of the line reach a column as a share of the circuits it runs."""
    circuits = window.service.build_circuit_span(line.properties)
    outage = window.service.build_outage_span(line.properties)
    return circuits.is_steady and outage.lowest >= NO_OUTAGE and outage.highest <= circuits.lowest


def _report_window_losses(
    reporter: DroppedValueRecorder,
    lines: list[StagedLine],
    inputs: _BranchInputs,
    target: _SeriesTarget,
) -> None:
    """Record each value the window states that no PyPSA column holds, and warn once each."""
    warned: list[tuple[SkipGroup, str]] = []
    for line in lines:
        window = inputs.build_window(line)
        for group, note, source in _list_loss_reasons(line, window, target):
            reporter.record_dropped(source, note)
            warned.append((group, line.name))
    warn_about_groups(warned)


def _list_loss_reasons(
    line: StagedLine, window: _LineWindow, target: _SeriesTarget
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Each reason one line's window states more than the destination columns can hold."""
    reasons = []
    if window.is_limit_dated:
        reasons.append(
            (
                _DATED_LIMIT,
                _DATED_LIMIT_NOTE,
                _build_line_source(line.name, PlexosProperty.ENFORCE_LIMITS, None),
            )
        )
    reasons.extend(_list_service_reasons(line, window))
    reasons.extend(_list_voltage_law_reasons(line, window, target))
    reasons.extend(_list_bound_conflict_reasons(line, window, target))
    reasons.extend(_list_reverse_reasons(line, window, target))
    reading = target.choose_reading(line, window)
    reasons.extend(_list_unread_limit_reasons(line, window, reading))
    reasons.extend(_list_zero_rating_reasons(line, window, reading))
    lifted = _list_lifted_limit_reasons(line, window, reading)
    reasons.extend(lifted or _list_rating_reasons(line, window, reading))
    return reasons


def _list_voltage_law_reasons(
    line: StagedLine, window: _LineWindow, target: _SeriesTarget
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why a line out of service at one snapshot still binds the paths beside it there.

    PyPSA holds one topology for the whole run, so a line that loses every circuit at one
    snapshot stays in the network with a limit of zero at that snapshot. A line that solves
    a power flow keeps the voltage law there, and a flow of zero on it then bounds every
    parallel path too. Only the user can decide what to run in its place, so this names each
    line it happens to.
    """
    if target is not _LINE_SERIES_TARGET or not _can_carry_a_derate(line, window):
        return []
    circuits = window.service.build_circuit_span(line.properties)
    outage = window.service.build_outage_span(line.properties)
    if outage.highest < circuits.lowest:
        return []
    source = _build_line_source(line.name, PlexosProperty.UNITS_OUT, outage.highest)
    return [(_ZERO_FLOW_VOLTAGE_LAW, _ZERO_FLOW_VOLTAGE_LAW_NOTE, source)]


def _list_service_reasons(
    line: StagedLine, window: _LineWindow
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why the circuits the model takes out of the line reach no share of its limit."""
    if not _derive_active(line, window).value:
        return []
    if window.service.is_steady:
        return _list_static_outage_reasons(line, window)
    if _find_derate(line, window) is not None:
        return []
    circuits = window.service.build_circuit_span(line.properties)
    if not circuits.is_steady:
        source = _build_line_source(line.name, PlexosProperty.UNITS, circuits.highest)
        return [(_DATED_CIRCUITS, _DATED_CIRCUITS_NOTE, source)]
    outage = window.service.build_outage_span(line.properties)
    if outage.lowest < NO_OUTAGE:
        source = _build_line_source(line.name, PlexosProperty.UNITS_OUT, outage.lowest)
        return [(_OUTAGE_BELOW_ZERO, _OUTAGE_BELOW_ZERO_NOTE, source)]
    source = _build_line_source(line.name, PlexosProperty.UNITS_OUT, outage.highest)
    return [(_OVER_SUBSCRIBED_OUTAGE, _OVER_SUBSCRIBED_OUTAGE_NOTE, source)]


def _list_static_outage_reasons(
    line: StagedLine, window: _LineWindow
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why an outage the model states for the whole run reaches no share of the limit.

    A staged outage reaches a column however steady it is, so a line that carries one is
    derated and takes no report.
    """
    if window.service.units_out is not None or not window.service.is_derated(line.properties):
        return []
    outage = window.service.build_outage_span(line.properties)
    source = _build_line_source(line.name, PlexosProperty.UNITS_OUT, outage.highest)
    return [(_STATIC_OUTAGE, _STATIC_OUTAGE_NOTE, source)]


def _list_bound_conflict_reasons(
    line: StagedLine, window: _LineWindow, target: _SeriesTarget
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why both bounds of a link contradict each other at one snapshot of the window."""
    if target is not _LINK_SERIES_TARGET:
        return []
    min_flow = _find_min_flow(line, window)
    if min_flow is None or min_flow <= _UNRATED:
        return []
    reading = _choose_bound_reading(line, window)
    if _choose_series_peak(line, window, reading) is None:
        return []
    lowest = window.find_lowest_while_in_service(reading.plexos_property)
    if lowest is None or lowest >= min_flow:
        return []
    source = _build_line_source(line.name, PlexosProperty.MIN_FLOW, min_flow, UNIT_MW)
    return [(_BOUND_CONFLICT, _BOUND_CONFLICT_NOTE, source)]


def _list_reverse_reasons(
    line: StagedLine, window: _LineWindow, target: _SeriesTarget
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why the reverse limit the model dates keeps one number for the whole run."""
    if target is not _LINK_SERIES_TARGET or window.min_flow is None or window.min_flow.is_steady:
        return []
    landed = _find_min_flow(line, window)
    source = _build_line_source(line.name, PlexosProperty.MIN_FLOW, landed, UNIT_MW)
    if find_limit_multiple(line.properties, window.limit) is not None:
        return [(_LIFTED_REVERSE_BOUND, _LIFTED_REVERSE_BOUND_NOTE, source)]
    if PlexosProperty.MIN_FLOW in line.banded:
        return [(_BANDED_REVERSE_BOUND, _BANDED_REVERSE_BOUND_NOTE, source)]
    return [(_LOST_REVERSE_BOUND, _LOST_REVERSE_BOUND_NOTE, source)]


def _list_unread_limit_reasons(
    line: StagedLine, window: _LineWindow, reading: _LimitReading
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why a flow limit the model dates reaches no column, because the branch reads the other."""
    return [
        (
            _UNREAD_DATED_LIMIT,
            _UNREAD_DATED_LIMIT_NOTE,
            _build_line_source(line.name, plexos_property, span.highest, UNIT_MW),
        )
        for plexos_property, span in window.rating.items()
        if plexos_property != reading.plexos_property
    ]


def _list_zero_rating_reasons(
    line: StagedLine, window: _LineWindow, reading: _LimitReading
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why a line that PLEXOS leaves unlimited still carries no flow."""
    if find_limit_multiple(line.properties, window.limit) is None:
        return []
    bound = _find_bound(line, window, reading)
    if bound is not None and bound.megawatts != _UNRATED:
        return []
    source = _build_line_source(line.name, reading.plexos_property, _UNRATED, reading.unit)
    return [(_ZERO_RATING_LIMIT, _ZERO_RATING_LIMIT_NOTE, source)]


def _list_lifted_limit_reasons(
    line: StagedLine, window: _LineWindow, reading: _LimitReading
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why a flow limit the model dates reaches no column, because a lifted limit fills it.

    A line whose limit PLEXOS never enforces carries no rating series, so no snapshot of it
    reads the dated value and no snapshot clamps against it.
    """
    span = window.rating.get(reading.plexos_property)
    if span is None or find_limit_multiple(line.properties, window.limit) is None:
        return []
    source = _build_line_source(line.name, reading.plexos_property, span.highest, reading.unit)
    return [(_LIFTED_LIMIT, _LIFTED_LIMIT_NOTE, source)]


def _list_rating_reasons(
    line: StagedLine, window: _LineWindow, reading: _LimitReading
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why the dated limit the branch reads states a shape that no share of a rating holds."""
    span = window.rating.get(reading.plexos_property)
    if span is None:
        return _list_static_rating_reasons(line, reading)
    source = _build_line_source(line.name, reading.plexos_property, span.highest, reading.unit)
    if reading.plexos_property in line.banded:
        return [(_BANDED_LIMIT, _BANDED_LIMIT_NOTE, source)]
    if not isfinite(span.highest):
        return [(_UNBOUNDED_LIMIT, _UNBOUNDED_LIMIT_NOTE, source)]
    if span.lowest < _UNRATED:
        return [_build_below_zero_reason(line, window, reading, source)]
    return []


def _build_below_zero_reason(
    line: StagedLine, window: _LineWindow, reading: _LimitReading, source: SourceValue
) -> tuple[SkipGroup, str, SourceValue]:
    """What a dated limit below zero costs the branch that reads it."""
    if reading.is_forward_only and not _is_reverse_bound_by_this_limit(line, window, reading):
        return (_BELOW_ZERO_FORWARD_LIMIT, _BELOW_ZERO_FORWARD_LIMIT_NOTE, source)
    return (_BELOW_ZERO_LIMIT, _BELOW_ZERO_LIMIT_NOTE, source)


def _is_reverse_bound_by_this_limit(
    line: StagedLine, window: _LineWindow, reading: _LimitReading
) -> bool:
    """Whether the reverse bound of the branch reads the limit that ``reading`` names.

    A link that states no Min Flow carries its own limit against its forward direction, so
    a limit below zero empties both bounds of it at that snapshot.
    """
    if _find_min_flow(line, window) is not None:
        return False
    either_way = _choose_either_way_bound(line, window)
    return either_way is not None and either_way.plexos_property == reading.plexos_property


def _list_static_rating_reasons(
    line: StagedLine, reading: _LimitReading
) -> list[tuple[SkipGroup, str, SourceValue]]:
    """Why a limit the model states for the whole run holds no number the line can carry."""
    stated = line.properties.get(reading.plexos_property)
    if stated is None or stated >= _UNRATED:
        return []
    source = _build_line_source(line.name, reading.plexos_property, stated, reading.unit)
    return [(_BELOW_ZERO_STATIC_LIMIT, _BELOW_ZERO_STATIC_LIMIT_NOTE, source)]


# The two properties that can state a flow limit, and how each one reads on each branch.
_RATED_PROPERTIES: tuple[str, ...] = (PlexosProperty.MAX_RATING, PlexosProperty.MAX_FLOW)
_MAX_RATING_AS_S_NOM = _LimitReading(
    PlexosProperty.MAX_RATING, UNIT_MVA, _S_NOM_DERIVATION, _PEAK_S_NOM_DERIVATION
)
_MAX_FLOW_AS_S_NOM = _LimitReading(
    PlexosProperty.MAX_FLOW, UNIT_MVA, _S_NOM_DERIVATION, _PEAK_S_NOM_DERIVATION
)
_MAX_FLOW_AS_P_NOM = _LimitReading(
    PlexosProperty.MAX_FLOW, UNIT_MW, _P_NOM_DERIVATION, _PEAK_P_NOM_DERIVATION, True
)
_MAX_RATING_AS_P_NOM = _LimitReading(
    PlexosProperty.MAX_RATING,
    UNIT_MW,
    _RATED_P_NOM_DERIVATION,
    _PEAK_RATED_P_NOM_DERIVATION,
    True,
)

_LINE_SERIES_TARGET = _SeriesTarget(
    PyPSADestinationTable.LINES, PyPSALineCol.S_MAX_PU, _choose_rating_reading
)
_LINK_SERIES_TARGET = _SeriesTarget(
    PyPSADestinationTable.LINKS, PyPSALinkCol.P_MAX_PU, _choose_bound_reading
)
