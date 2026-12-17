"""What the snapshot window says about the service and the limit of one PLEXOS Line.

PLEXOS states how many circuits a Line runs as `Units`, how many of them are out of service
as `Units Out`, and whether it applies the flow limit at all as `Enforce Limits`. It dates
all three, so a data file can state a different count for each snapshot of the window.

Both PLEXOS legs read the three the same way, so the reading lives here. Each call takes the
collapsed properties of the line rather than the staged line itself, so this module needs no
type of either leg.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

from interop.plugins.shared.plexos_constants import PlexosProperty
from interop.plugins.shared.plexos_line_spans import DifferenceSpan, StaticPair, ValueSpan

SINGLE_CIRCUIT: float = 1.0
NO_OUTAGE: float = 0.0

# PLEXOS states 0 for Never and 2 for Always on Enforce Limits.
NEVER_ENFORCED: float = 0.0

# The multiple that lifts the limit off a branch whose rating the model never enforces. No
# flow of a real network reaches a million times the rating, and the rating itself travels
# unchanged, so a report still shows what the model stated.
UNENFORCED_LIMIT_MULTIPLE: float = 1.0e6


class LineService(NamedTuple):
    """How many circuits of one line the model keeps in service across the window.

    Each field is None where the model dates nothing, and the static property of the line
    then answers instead.
    """

    units: ValueSpan | None
    units_out: ValueSpan | None
    in_service: DifferenceSpan | None

    def is_stated(self, properties: Mapping[str, float]) -> bool:
        """Whether the model says anything at all about the circuits the line has in service."""
        return (
            PlexosProperty.UNITS in properties
            or PlexosProperty.UNITS_OUT in properties
            or self.units is not None
            or self.units_out is not None
        )

    def has_stated_circuits(self, properties: Mapping[str, float]) -> bool:
        """Whether the model states how many circuits the line holds."""
        return self.units is not None or PlexosProperty.UNITS in properties

    def has_stated_outage(self, properties: Mapping[str, float]) -> bool:
        """Whether the model states how many circuits of the line are out."""
        return self.units_out is not None or PlexosProperty.UNITS_OUT in properties

    @property
    def is_steady(self) -> bool:
        """Whether the circuits in service hold one count for the whole window."""
        return (self.units is None or self.units.is_steady) and (
            self.units_out is None or self.units_out.is_steady
        )

    def build_in_service(self, properties: Mapping[str, float]) -> DifferenceSpan:
        """The circuits in service across the window, and the two counts at each edge of it.

        A count of circuits out below zero would put more circuits in service than the line
        runs, so it reads as no outage.
        """
        if self.in_service is not None:
            return self.in_service
        circuits = build_circuits(properties)
        outage = max(properties.get(PlexosProperty.UNITS_OUT) or NO_OUTAGE, NO_OUTAGE)
        in_service = circuits - outage
        sides = StaticPair(circuits, outage)
        return DifferenceSpan(ValueSpan(in_service, in_service, in_service), sides, sides)

    def build_circuit_span(self, properties: Mapping[str, float]) -> ValueSpan:
        """How many circuits the line holds across the window, which Units states and can date."""
        if self.units is not None:
            return self.units
        circuits = build_circuits(properties)
        return ValueSpan(circuits, circuits, circuits)

    def build_outage_span(self, properties: Mapping[str, float]) -> ValueSpan:
        """How many circuits of the line are out across the window, which Units Out states.

        A span the model dates keeps every count it states, including one below zero, so a
        report can name it. A static count below zero reads as no outage.
        """
        if self.units_out is not None:
            return self.units_out
        stated = properties.get(PlexosProperty.UNITS_OUT)
        return build_span(None, max(stated, NO_OUTAGE) if stated is not None else None)

    def is_derated(self, properties: Mapping[str, float]) -> bool:
        """Whether circuits of the line are out of service and one circuit stays in."""
        outage = self.build_outage_span(properties)
        in_service = self.build_in_service(properties)
        return outage.highest > NO_OUTAGE and in_service.span.lowest > NO_OUTAGE

    def is_out_for_part_of_window(self, properties: Mapping[str, float]) -> bool:
        """Whether the line loses every circuit at one snapshot of the window and not at all."""
        in_service = self.build_in_service(properties)
        return in_service.span.lowest <= NO_OUTAGE < in_service.span.highest


def build_circuits(properties: Mapping[str, float]) -> float:
    """How many circuits the line holds, which is one where the model states no Units."""
    units = properties.get(PlexosProperty.UNITS)
    return SINGLE_CIRCUIT if units is None else units


def build_span(span: ValueSpan | None, stated: float | None) -> ValueSpan:
    """The span of one property of a line, which is one value where the model dates none."""
    if span is not None:
        return span
    value = stated or 0.0
    return ValueSpan(value, value, value)


def find_enforcement(
    properties: Mapping[str, float], enforce_limits: ValueSpan | None
) -> float | None:
    """The Enforce Limits value in force when the window opens.

    A data file states the value of the property for each snapshot, and the XML then holds a
    placeholder alone, so the staged series answers for the line wherever the window holds one.
    """
    if enforce_limits is not None:
        return enforce_limits.opening
    return properties.get(PlexosProperty.ENFORCE_LIMITS)


def find_limit_multiple(
    properties: Mapping[str, float], enforce_limits: ValueSpan | None
) -> float | None:
    """The flow limit of a line, as a multiple of its rating, where PLEXOS removes it."""
    enforced = find_enforcement(properties, enforce_limits)
    if enforced is None or enforced != NEVER_ENFORCED:
        return None
    return UNENFORCED_LIMIT_MULTIPLE
