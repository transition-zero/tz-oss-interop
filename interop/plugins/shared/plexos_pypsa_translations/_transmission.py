"""PLEXOS Line -> PyPSA Line or Link translation.

A Line carrying impedance (Resistance/Reactance) becomes an electrical PyPSA Line; one
carrying neither has no impedance to solve, so its flow is a decision bounded by capacity
and it becomes a Link. Impedance is passed through as physical Ohms.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, auto
from typing import NamedTuple

from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import (
    UNIT_DOLLARS_PER_MWH,
    UNIT_KM,
    UNIT_MVA,
    UNIT_MW,
    UNIT_OHM,
    UNIT_SIEMENS,
)
from interop.plugins.shared.plexos_constants import (
    PlexosClass,
    PlexosCollection,
    PlexosObjectCol,
    PlexosProperty,
    PlexosResolvedTable,
)
from interop.plugins.shared.plexos_line_spans import ValueSpan, build_line_spans
from interop.plugins.shared.plexos_pypsa_translations._shared import (
    MultiValueRule,
    build_banded_properties,
    built_bus_names,
    collapse_properties_by_object,
    read_unstaged_placeholders,
    relate_child,
)
from interop.plugins.shared.plexos_pypsa_translations.decisions import (
    ComponentReporter,
    Decision,
    DroppedValueRecorder,
    PerColumn,
    SkipGroup,
    SourceValue,
    destination_row,
    maps_to,
    report_unstaged_placeholders,
    warn_about_groups,
)
from interop.plugins.shared.pypsa_constants import (
    DEFAULT_COMPONENT_ACTIVE,
    LINES_DESTINATION_SCHEMA,
    LINKS_DESTINATION_SCHEMA,
    PyPSACarrier,
    PyPSAComponent,
    PyPSADestinationTable,
    PyPSALineCol,
    PyPSALinkCol,
)
from interop.plugins.shared.pypsa_destination import append_destination_rows

_NO_CONDUCTANCE = 0.0
_SINGLE_CIRCUIT = 1.0
_NO_IMPEDANCE = 0.0
_UNRATED = 0.0
_ZERO_LENGTH = 0.0
_NO_REVERSE_FLOW = 0.0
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

# The impedance fields a PLEXOS Line passes straight through, in Ohms or Siemens.
_IMPEDANCE_FIELDS: tuple[tuple[str, str], ...] = (
    (PlexosProperty.RESISTANCE, PyPSALineCol.R),
    (PlexosProperty.REACTANCE, PyPSALineCol.X),
    (PlexosProperty.SUSCEPTANCE, PyPSALineCol.B),
)

_IMPEDANCE_UNITS: dict[str, str] = {
    PyPSALineCol.R: UNIT_OHM,
    PyPSALineCol.X: UNIT_OHM,
    PyPSALineCol.B: UNIT_SIEMENS,
}

# The two properties that can make a PLEXOS Line electrical.
IMPEDANCE_PROPERTIES: tuple[str, ...] = (PlexosProperty.RESISTANCE, PlexosProperty.REACTANCE)


class ImpedanceReading(Enum):
    """What the impedance a PLEXOS Line states makes it.

    One reading answers both of the questions a Line's impedance settles, so the branch it
    becomes and the event the translation records can never disagree.
    """

    ELECTRICAL = auto()
    """The Line states an impedance above zero, or one its data file did not stage."""

    ZERO = auto()
    """The Line names an impedance and states zero for every one it names."""

    ABSENT = auto()
    """The Line names no impedance at all, which is a PLEXOS transport line."""


ZERO_IMPEDANCE_NOTE = (
    "the Line states zero for every impedance it names, so it moves power on its rating alone "
    "and becomes a transport branch"
)

DATED_IMPEDANCE_NOTE = (
    "the model dates this impedance, and no destination field holds an impedance series, so "
    "the highest impedance of the window travels"
)

DATED_IMPEDANCE_SKIP = SkipGroup(
    counted="Line(s)",
    reason="state an impedance that changes inside the window",
    outcome="so each one takes the highest impedance of the window",
)

ZERO_IMPEDANCE_SKIP = SkipGroup(
    counted="Line(s)",
    reason="state zero for every impedance they name",
    outcome="so each moves power on its rating alone",
)

# A PyPSA Line prices its flow nowhere, so both wheeling charges are recorded as dropped.
_DROPPED_LINE_PROPERTIES: tuple[str, ...] = (
    PlexosProperty.WHEELING_CHARGE,
    PlexosProperty.WHEELING_CHARGE_BACK,
)

# A Link prices its forward flow through marginal_cost, so only the reverse charge drops.
_DROPPED_LINK_PROPERTIES: tuple[str, ...] = (PlexosProperty.WHEELING_CHARGE_BACK,)

_OHMS_PASSTHROUGH = "physical Ohms passthrough (assumed, not per-unit)"
_DIRECT = "direct"
_ENDPOINTS_DERIVATION = "Node From / Node To memberships -> bus0 / bus1"
_S_NOM_DERIVATION = "Max Rating, else Max Flow"
_S_NOM_NOTE = "Line carries neither Max Rating nor Max Flow; s_nom defaults to 0.0"
_CIRCUITS_DERIVATION = "the line Circuits"
_CIRCUITS_NOTE = "Line carries no Circuits; num_parallel defaults to a single circuit"
_LENGTH_DERIVATION = "the line Length"
_LENGTH_NOTE = "Line carries no Length; length defaults to 0.0"
_CONDUCTANCE_NOTE = "PLEXOS has no shunt conductance input; g defaults to 0.0"
_LINE_ACTIVE_NOTE = "PLEXOS Line has no Available input; active defaults to True"
_LINE_CARRIER_NOTE = "electrical line carrier defaults to AC"
_LINE_EXTENDABLE_NOTE = "v1 is dispatch-only; s_nom_extendable defaults to False"
_VOLTAGE_ANGLE_NOTE = "PLEXOS has no voltage-angle limits; v_ang_min and v_ang_max are left unset"
_P_NOM_DERIVATION = "the line Max Flow"
_RATED_P_NOM_DERIVATION = "the line Max Rating, which bounds a line stating no Max Flow"
_P_NOM_NOTE = "Line carries neither Max Flow nor Max Rating; p_nom defaults to 0.0"
_P_MIN_PU_DERIVATION = "Min Flow over the limit that bounds the forward flow"
_RATED_P_MIN_PU_DERIVATION = "the line flow limit, which holds against the forward direction too"
_P_MIN_PU_NOTE = "Line carries no Min Flow, so it moves power one way only"
_P_MAX_PU_NOTE = "full forward capacity available; p_max_pu defaults to 1.0"
_EFFICIENCY_NOTE = "transport link is lossless; efficiency defaults to 1.0"
_LINK_CARRIER_NOTE = "PLEXOS does not mark a line AC or DC; carrier defaults to AC"
_LINK_EXTENDABLE_NOTE = "v1 is dispatch-only; p_nom_extendable defaults to False"
_ENDPOINTLESS_NOTE = "Line is missing a Node From or Node To membership, so it connects nothing"
_WHEELING_NOTE = "a PyPSA Line prices no flow, so the wheeling charge is dropped"
_MARGINAL_COST_DERIVATION = "the line Wheeling Charge"
_MARGINAL_COST_NOTE = "Line carries no Wheeling Charge, so its flow is free to move"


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


def map_transmission(state: State, recorder: ScopedRecorder) -> None:
    """Write the PyPSA lines and links tables from the staged PLEXOS Lines."""
    source = read_transmission(state)
    reporters = _Reporters(
        line=ComponentReporter(recorder, PyPSAComponent.LINE),
        link=ComponentReporter(recorder, PyPSAComponent.LINK),
    )
    mappable = _record_skipped(reporters, source, built_bus_names(state))
    report_unstaged_lines(reporters.line, reporters.link, mappable)
    report_zero_impedance(reporters.link, mappable)
    report_dated_impedance(reporters.line, mappable)
    _write_lines(state, reporters.line, [line for line in mappable if line.is_electrical])
    _write_links(state, reporters.link, [line for line in mappable if not line.is_electrical])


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


def _write_lines(state: State, reporter: ComponentReporter, lines: list[StagedLine]) -> None:
    mappings = [_derive_line(line) for line in lines]
    for mapping, line in zip(mappings, lines, strict=True):
        reporter.record_mapping(mapping.name, mapping)
        reporter.record_dropped(_build_line_source(line.name, None, None), _VOLTAGE_ANGLE_NOTE)
        _record_dropped(reporter, line, _DROPPED_LINE_PROPERTIES)
    append_destination_rows(
        state,
        PyPSADestinationTable.LINES,
        [destination_row(mapping, PyPSALineCol.NAME, mapping.name) for mapping in mappings],
        LINES_DESTINATION_SCHEMA,
    )


def _write_links(state: State, reporter: ComponentReporter, lines: list[StagedLine]) -> None:
    mappings = [_derive_link(line) for line in lines]
    for mapping, line in zip(mappings, lines, strict=True):
        reporter.record_mapping(mapping.name, mapping)
        _record_dropped(reporter, line, _DROPPED_LINK_PROPERTIES)
    append_destination_rows(
        state,
        PyPSADestinationTable.LINKS,
        [destination_row(mapping, PyPSALinkCol.NAME, mapping.name) for mapping in mappings],
        LINKS_DESTINATION_SCHEMA,
    )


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
    for plexos_property in IMPEDANCE_PROPERTIES:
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
        properties=_build_properties_at_highest_impedance(readable, spans),
        dated_impedance=frozenset(spans),
        is_electrical=impedance is ImpedanceReading.ELECTRICAL,
        unstaged=unstaged,
        is_zero_impedance=impedance is ImpedanceReading.ZERO,
        banded=banded,
    )


def _build_impedance_reading(
    properties: dict[str, float],
    unstaged: tuple[str, ...],
    spans: Mapping[str, ValueSpan],
) -> ImpedanceReading:
    """What the impedance a Line states makes it.

    A value in a data file that did not stage is unknown, and never read as zero. ``properties``
    holds the value the window opens on, so a line whose impedance rises above zero later reads
    its highest value of the window instead. A Line of zero reactance is a short that no power
    flow can solve, so a Line stating zero for every impedance it names takes the transport path.
    """
    if set(IMPEDANCE_PROPERTIES) & set(unstaged):
        return ImpedanceReading.ELECTRICAL
    stated = [
        _build_highest_impedance(name, properties, spans)
        for name in IMPEDANCE_PROPERTIES
        if name in properties or name in spans
    ]
    if not stated:
        return ImpedanceReading.ABSENT
    if all(value == 0.0 for value in stated):
        return ImpedanceReading.ZERO
    return ImpedanceReading.ELECTRICAL


def _build_highest_impedance(
    plexos_property: str, properties: dict[str, float], spans: Mapping[str, ValueSpan]
) -> float:
    """The highest value one impedance of the line reaches inside the window."""
    span = spans.get(plexos_property)
    if span is not None:
        return span.highest
    return properties[plexos_property]


def _build_properties_at_highest_impedance(
    properties: dict[str, float], spans: Mapping[str, ValueSpan]
) -> dict[str, float]:
    """The properties of the line, with each dated impedance at its highest of the window.

    The branch a line becomes is decided by the same number, so a line that the window makes
    electrical never writes the zero reactance that sent it there.
    """
    if not spans:
        return properties
    resolved = dict(properties)
    for plexos_property, span in spans.items():
        resolved[plexos_property] = span.highest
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
    reporter: DroppedValueRecorder, lines: list[StagedLine], unit: str = UNIT_OHM
) -> None:
    """Record each impedance the model dates, whose shape no destination field holds.

    ``unit`` is the unit the model states its impedance in, which this leg reads as ohms.
    """
    dated = [line for line in lines if line.dated_impedance and line.is_electrical]
    for line in dated:
        _record_dated_impedance(reporter, line, unit)
    warn_about_groups((DATED_IMPEDANCE_SKIP, line.name) for line in dated)


def _record_dated_impedance(reporter: DroppedValueRecorder, line: StagedLine, unit: str) -> None:
    for plexos_property in sorted(line.dated_impedance):
        reporter.record_dropped(
            SourceValue(
                PlexosClass.LINE,
                line.name,
                plexos_property,
                line.properties.get(plexos_property),
                unit,
            ),
            DATED_IMPEDANCE_NOTE,
        )


def report_zero_impedance(
    reporter: DroppedValueRecorder, lines: list[StagedLine], unit: str = UNIT_OHM
) -> None:
    """Record each zero impedance that sent a Line down the transport path, and warn once.

    ``unit`` is the unit the model states its impedance in, which this leg reads as ohms.
    """
    zero = [line for line in lines if line.is_zero_impedance]
    for line in zero:
        _record_zero_impedance(reporter, line, unit)
    warn_about_groups((ZERO_IMPEDANCE_SKIP, line.name) for line in zero)


def _record_zero_impedance(reporter: DroppedValueRecorder, line: StagedLine, unit: str) -> None:
    for plexos_property in IMPEDANCE_PROPERTIES:
        if plexos_property in line.properties:
            reporter.record_dropped(
                SourceValue(
                    PlexosClass.LINE,
                    line.name,
                    plexos_property,
                    line.properties[plexos_property],
                    unit,
                ),
                ZERO_IMPEDANCE_NOTE,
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


def _derive_line(line: StagedLine) -> _LineMapping:
    impedance = _derive_impedance(line)
    return _LineMapping(
        name=line.name,
        endpoints=_derive_endpoints(line, PyPSALineCol.BUS0, PyPSALineCol.BUS1),
        r=impedance[PyPSALineCol.R],
        x=impedance[PyPSALineCol.X],
        b=impedance[PyPSALineCol.B],
        g=Decision.default(_NO_CONDUCTANCE, _CONDUCTANCE_NOTE),
        s_nom=_derive_s_nom(line),
        length=_derive_length(line),
        num_parallel=_derive_num_parallel(line),
        active=Decision.default(DEFAULT_COMPONENT_ACTIVE, _LINE_ACTIVE_NOTE),
        carrier=Decision.default(PyPSACarrier.AC, _LINE_CARRIER_NOTE),
        s_nom_extendable=Decision.default(_NOT_EXTENDABLE, _LINE_EXTENDABLE_NOTE),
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


def _derive_impedance(line: StagedLine) -> dict[str, Decision]:
    """The r/x/b passthrough, defaulting each absent field to zero with its own event."""
    return {
        column: _derive_impedance_field(line, plexos_property, column)
        for plexos_property, column in _IMPEDANCE_FIELDS
    }


def _derive_impedance_field(line: StagedLine, plexos_property: str, column: str) -> Decision:
    unit = _IMPEDANCE_UNITS[column]
    value = line.properties.get(plexos_property)
    if value is None:
        return Decision.default(
            _NO_IMPEDANCE, f"Line carries no value for {column}; it defaults to 0.0"
        )
    source = _build_line_source(line.name, plexos_property, value, unit)
    return Decision.derived(value, [source], _OHMS_PASSTHROUGH if unit == UNIT_OHM else _DIRECT)


def _derive_s_nom(line: StagedLine) -> Decision:
    """``Max Rating``, else ``Max Flow``; a Line carrying neither is unrated."""
    for plexos_property in (PlexosProperty.MAX_RATING, PlexosProperty.MAX_FLOW):
        rating = line.properties.get(plexos_property)
        if rating is not None:
            source = _build_line_source(line.name, plexos_property, rating, UNIT_MVA)
            return Decision.derived(rating, [source], _S_NOM_DERIVATION)
    return Decision.default(_UNRATED, _S_NOM_NOTE)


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


# --- transport links ----------------------------------------------------------


def _derive_link(line: StagedLine) -> _LinkMapping:
    """A line with no impedance has no flow to solve, only a capacity bound: a Link.

    ``Max Flow`` becomes ``p_nom`` and ``Min Flow / Max Flow`` the reverse-flow fraction.
    """
    p_nom = _derive_p_nom(line)
    return _LinkMapping(
        name=line.name,
        endpoints=_derive_endpoints(line, PyPSALinkCol.BUS0, PyPSALinkCol.BUS1),
        p_nom=p_nom,
        p_min_pu=_derive_p_min_pu(line, p_nom.value),
        p_max_pu=Decision.default(_FULL_FORWARD_CAPACITY, _P_MAX_PU_NOTE),
        efficiency=Decision.default(_LOSSLESS, _EFFICIENCY_NOTE),
        marginal_cost=_derive_marginal_cost(line),
        active=Decision.default(DEFAULT_COMPONENT_ACTIVE, _LINE_ACTIVE_NOTE),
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


def _is_rated_by_thermal_limit(line: StagedLine) -> bool:
    """Whether the line names no Max Flow and takes its bound from a stated Max Rating."""
    return (
        PlexosProperty.MAX_FLOW not in line.properties
        and PlexosProperty.MAX_RATING in line.properties
    )


def is_bounded_either_way(line: StagedLine, plexos_property: str) -> bool:
    """Whether a flow limit of the line holds against its forward direction too.

    A Max Rating is a thermal limit, and a line that states zero impedance was an electrical
    line whose rating holds either way, so each keeps that symmetry.
    """
    return line.is_zero_impedance or plexos_property == PlexosProperty.MAX_RATING


def _choose_bound_property(line: StagedLine) -> str:
    """The limit that bounds the forward flow of a transport line."""
    if _is_rated_by_thermal_limit(line):
        return PlexosProperty.MAX_RATING
    return PlexosProperty.MAX_FLOW


def _choose_either_way_bound(line: StagedLine) -> str | None:
    """The limit of a line that moves power either way, or None where the line is one way."""
    plexos_property = _choose_bound_property(line)
    if plexos_property in line.properties and is_bounded_either_way(line, plexos_property):
        return plexos_property
    return None


def _derive_p_nom(line: StagedLine) -> Decision:
    """``Max Flow``, else the thermal ``Max Rating``; a Line carrying neither moves nothing."""
    if _is_rated_by_thermal_limit(line):
        return _derive_p_nom_from_rating(line)
    max_flow = line.properties.get(PlexosProperty.MAX_FLOW)
    if max_flow is None:
        return Decision.default(_UNRATED, _P_NOM_NOTE)
    source = _build_line_source(line.name, PlexosProperty.MAX_FLOW, max_flow, UNIT_MW)
    return Decision.derived(max_flow, [source], _P_NOM_DERIVATION)


def _derive_p_nom_from_rating(line: StagedLine) -> Decision:
    """A Line that names no Max Flow is bounded by the thermal rating it does name."""
    max_rating = line.properties[PlexosProperty.MAX_RATING]
    source = _build_line_source(line.name, PlexosProperty.MAX_RATING, max_rating, UNIT_MW)
    return Decision.derived(max_rating, [source], _RATED_P_NOM_DERIVATION)


def _derive_p_min_pu(line: StagedLine, p_nom: float) -> Decision:
    """``Min Flow`` as a fraction of ``p_nom``; without both, the link is one-way."""
    min_flow = line.properties.get(PlexosProperty.MIN_FLOW)
    if min_flow is None:
        return _derive_p_min_pu_from_rating(line)
    if not p_nom:
        return Decision.default(_NO_REVERSE_FLOW, _build_unrated_min_flow_note(min_flow))
    bound_property = _choose_bound_property(line)
    return Decision.derived(
        min_flow / p_nom,
        [
            _build_line_source(line.name, PlexosProperty.MIN_FLOW, min_flow, UNIT_MW),
            _build_line_source(line.name, bound_property, p_nom, UNIT_MW),
        ],
        _P_MIN_PU_DERIVATION,
    )


def _derive_p_min_pu_from_rating(line: StagedLine) -> Decision:
    """A line whose bound holds either way carries that bound against its forward direction."""
    plexos_property = _choose_either_way_bound(line)
    if plexos_property is None:
        return Decision.default(_NO_REVERSE_FLOW, _P_MIN_PU_NOTE)
    bound = line.properties[plexos_property]
    source = _build_line_source(line.name, plexos_property, bound, UNIT_MW)
    return Decision.derived(_FULL_REVERSE_FLOW, [source], _RATED_P_MIN_PU_DERIVATION)


def _build_unrated_min_flow_note(min_flow: float) -> str:
    return (
        f"Line carries a Min Flow of {min_flow} MW but no Max Flow to scale it "
        "against, so it moves power one way only"
    )
