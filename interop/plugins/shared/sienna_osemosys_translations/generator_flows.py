"""What one unit of the activity of a technology takes in and puts out, for each of its modes.

A Sienna generator rates in megawatts of electricity, so the forward leg divided every value
of its technology by the electricity output ratio of that technology. No Sienna field states
that ratio, so this leg writes it as 1 and every other flow as the quotient that the forward
leg left. The electricity output of the held mode is therefore always 1.

The `fuel_buses` and the `output_buses` of the record state the other flows of the held mode,
each keyed by the bus of its fuel. Each other mode states its own flows as an
`operating_modes` entry, keyed by the name of the fuel.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from typing import Any, NamedTuple

import polars as pl

from interop.core.extensions import GeneratorExtension, OperatingMode
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.constants import EXTENSIONS_PREFIX
from interop.plugins.shared.osemosys_canonical.constants import (
    FUEL,
    OPERATING_MODE,
    REGION,
    TECHNOLOGY,
    VALUE_COL,
    FlowParameter,
)
from interop.plugins.shared.sienna_osemosys_translations.buses import (
    BusMembers,
    build_record_bus,
)
from interop.plugins.shared.sienna_osemosys_translations.constants import (
    SIENNA_TO_OSEMOSYS_PIPELINE,
)
from interop.plugins.shared.sienna_osemosys_translations.events import (
    build_not_mapped,
    build_sienna_source,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_columns import (
    HELD_MODE,
    SOURCE_COMPONENT,
)
from interop.plugins.shared.sienna_osemosys_translations.generator_modes import (
    list_mode_records,
)
from interop.plugins.shared.sienna_osemosys_translations.generators import GeneratorSources
from interop.plugins.shared.warning_text import name_a_few

log = logging.getLogger(__name__)

# The canonical parameter that the row fills, and the record field that it comes from.
PARAMETER = "parameter"
SOURCE_ATTRIBUTE = "source_attribute"
# The whole electricity output ratio, which the forward leg divided every other value by.
WHOLE_OUTPUT_RATIO = 1.0
# The record fields that the flows of a technology come from.
FLOW_MAPPED_FIELDS = ("fuel_buses", "output_buses", "operating_modes")

FLOWS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    REGION: pl.Utf8,
    TECHNOLOGY: pl.Utf8,
    FUEL: pl.Utf8,
    OPERATING_MODE: pl.Utf8,
    PARAMETER: pl.Utf8,
    VALUE_COL: pl.Float64,
    SOURCE_COMPONENT: pl.Utf8,
    SOURCE_ATTRIBUTE: pl.Utf8,
}

_OTHER_REGION_NOTE = (
    "OSeMOSYS keys each activity ratio of a technology by the region of that technology, and "
    "the bus of this port balances in another region, so the port reaches no activity ratio"
)
_OTHER_REGION_WARNING = (
    "%s: %d technology(ies) state a port whose bus balances in another region, which reaches "
    "no activity ratio of the written model, so each port is left out: %s"
)

_INPUT_RATIOS_FIELD = "input_ratios"
_OUTPUT_RATIOS_FIELD = "output_ratios"
_FUEL_BUSES_FIELD = "fuel_buses"
_OUTPUT_BUSES_FIELD = "output_buses"
_MODES_FIELD = "operating_modes"


class _Flow(NamedTuple):
    """One activity ratio of one mode, before the table holds it.

    `region` is the region that the bus of the port balances in, and None where the flow names
    its fuel and no bus. OSeMOSYS keys each ratio by the region of the technology, so a port
    of another region reaches no ratio.
    """

    fuel: str
    mode: str
    parameter: str
    value: float
    attribute: str | None
    region: str | None = None


def build_generator_flows(sources: GeneratorSources, recorder: ScopedRecorder) -> pl.DataFrame:
    """One row for each fuel that each mode of each technology takes in or puts out."""
    paired = [
        (row, flow)
        for row in sources.table.iter_rows(named=True)
        for flow in _list_flows(
            row,
            sources.records.get_fields(row[TECHNOLOGY], FLOW_MAPPED_FIELDS),
            sources.buses,
        )
    ]
    own = _build_own_flows(paired)
    _report_foreign_ports(own.foreign, recorder)
    return pl.DataFrame([_build_row(row, flow) for row, flow in own.flows], schema=FLOWS_SCHEMA)


class _OwnFlows(NamedTuple):
    """The flows that the written model holds, and the ports of another region that it cannot."""

    flows: list[tuple[dict[str, Any], _Flow]]
    foreign: list[tuple[dict[str, Any], _Flow]]


def _build_own_flows(paired: list[tuple[dict[str, Any], _Flow]]) -> _OwnFlows:
    """The flows whose port balances in the region of its own technology.

    OSeMOSYS keys every activity ratio of a technology by the region of that technology, so a
    ratio of a port of another region would state that the technology takes its fuel in at
    home. The conversion group leaves such a port out, and this group agrees with it.
    """
    is_own = [flow.region is None or flow.region == row[REGION] for row, flow in paired]
    return _OwnFlows(
        flows=[pair for pair, own in zip(paired, is_own, strict=True) if own],
        foreign=[pair for pair, own in zip(paired, is_own, strict=True) if not own],
    )


def _report_foreign_ports(
    foreign: list[tuple[dict[str, Any], _Flow]], recorder: ScopedRecorder
) -> None:
    """Each port of a record whose bus balances in a region that is not the technology's."""
    for row, flow in foreign:
        source = build_sienna_source(
            str(row[SOURCE_COMPONENT]), str(row[TECHNOLOGY]), flow.attribute, flow.value
        )
        recorder.append(build_not_mapped([source], _OTHER_REGION_NOTE))
    if foreign:
        names = sorted({str(row[TECHNOLOGY]) for row, _ in foreign})
        log.warning(
            _OTHER_REGION_WARNING, SIENNA_TO_OSEMOSYS_PIPELINE, len(names), name_a_few(names)
        )


def _build_row(generator: dict[str, Any], flow: _Flow) -> dict[str, Any]:
    return {
        REGION: generator[REGION],
        TECHNOLOGY: generator[TECHNOLOGY],
        FUEL: flow.fuel,
        OPERATING_MODE: flow.mode,
        PARAMETER: flow.parameter,
        VALUE_COL: flow.value,
        SOURCE_COMPONENT: generator[SOURCE_COMPONENT],
        SOURCE_ATTRIBUTE: flow.attribute,
    }


def _list_flows(
    row: dict[str, Any], record: GeneratorExtension, placed: Mapping[str, BusMembers]
) -> Iterator[_Flow]:
    """The flows of the held mode, then the flows that each other mode states."""
    held = str(row[HELD_MODE])
    yield _Flow(str(row[FUEL]), held, FlowParameter.OUTPUT_ACTIVITY_RATIO, WHOLE_OUTPUT_RATIO, None)
    yield from _list_bus_flows(
        _BusFlows(record.fuel_buses, held, FlowParameter.INPUT_ACTIVITY_RATIO, _FUEL_BUSES_FIELD),
        placed,
    )
    yield from _list_bus_flows(
        _BusFlows(
            record.output_buses, held, FlowParameter.OUTPUT_ACTIVITY_RATIO, _OUTPUT_BUSES_FIELD
        ),
        placed,
    )
    for mode in list_mode_records(record):
        if mode.mode != held:
            yield from _list_mode_flows(mode)


class _BusFlows(NamedTuple):
    """The flows of one record field, each keyed by the bus of its fuel."""

    buses: dict[str, float] | None
    mode: str
    parameter: str
    field: str


def _list_bus_flows(flows: _BusFlows, placed: Mapping[str, BusMembers]) -> Iterator[_Flow]:
    """A record keys a flow of the held mode by the bus of its fuel, `<region>/<fuel>`.

    The fuel comes from the bus group's own reading of the bus, because the name alone states
    the wrong fuel for a bus whose record places it and whose fuel name holds the separator.
    """
    for bus, ratio in sorted((flows.buses or {}).items()):
        attribute = f"{EXTENSIONS_PREFIX}{flows.field}.{bus}"
        members = build_record_bus(bus, placed)
        yield _Flow(members.fuel, flows.mode, flows.parameter, ratio, attribute, members.region)


def _list_mode_flows(mode: OperatingMode) -> Iterator[_Flow]:
    """An `operating_modes` entry keys a flow of its own mode by the name of the fuel."""
    yield from _list_ratios(
        mode, mode.input_ratios, FlowParameter.INPUT_ACTIVITY_RATIO, _INPUT_RATIOS_FIELD
    )
    yield from _list_ratios(
        mode, mode.output_ratios, FlowParameter.OUTPUT_ACTIVITY_RATIO, _OUTPUT_RATIOS_FIELD
    )


def _list_ratios(
    mode: OperatingMode, ratios: dict[str, float] | None, parameter: str, field: str
) -> Iterator[_Flow]:
    for fuel, ratio in sorted((ratios or {}).items()):
        attribute = f"{EXTENSIONS_PREFIX}{_MODES_FIELD}.{mode.mode}.{field}.{fuel}"
        yield _Flow(fuel, mode.mode, parameter, ratio, attribute)
