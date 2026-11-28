"""Sienna `conversion` record of one region -> the OSeMOSYS technology parameter tables.

Sienna holds electricity only, so a technology that moves or converts another fuel, and a
technology that takes energy out of the model, have no Sienna component. The group reads each
`conversion` record whose two buses balance in one region and writes the technology that it
states.
"""

from __future__ import annotations

from collections.abc import Sequence

from interop.core.extensions import ConversionExtension, ExtensionReader
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.sienna_osemosys_translations import (
    build_conversion_sources,
    set_value_tables,
)


def map_conversions(
    state: State,
    recorder: ScopedRecorder,
    extensions: ExtensionReader,
    years: Sequence[int],
) -> None:
    """Write the flows, the fleet, the costs and the rates of each conversion of the sidecar."""
    sources = build_conversion_sources(state, extensions.read(ConversionExtension), recorder)
    set_value_tables(state, sources, years, recorder)
