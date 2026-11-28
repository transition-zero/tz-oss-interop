"""Sienna `conversion` record of two regions -> the OSeMOSYS trade parameter tables.

OSeMOSYS moves a fuel from one region to another with a trade route, and no Sienna component
holds a route. So the group reads each `conversion` record whose two buses balance in two
regions and writes the trade parameters that the record states.
"""

from __future__ import annotations

from collections.abc import Sequence

from interop.core.extensions import ConversionExtension, ExtensionReader
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.sienna_osemosys_translations import (
    build_trade_route_sources,
    set_value_tables,
)


def map_trade(
    state: State,
    recorder: ScopedRecorder,
    extensions: ExtensionReader,
    years: Sequence[int],
) -> None:
    """Write the years that each trade route is open in, and the values that it states."""
    sources = build_trade_route_sources(state, extensions.read(ConversionExtension), recorder)
    set_value_tables(state, sources, years, recorder)
