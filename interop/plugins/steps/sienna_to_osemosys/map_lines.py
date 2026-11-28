"""Sienna line -> the OSeMOSYS technology parameter tables.

A Sienna line carries electricity in each direction, and OSeMOSYS carries a fuel with one
operating mode of a technology. So the group writes one technology for each line and one mode
for each direction that the line can carry power.
"""

from __future__ import annotations

from collections.abc import Sequence

import polars as pl

from interop.core.extensions import ControllableLineExtension, ExtensionReader
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.sienna_osemosys_translations import (
    build_line_sources,
    set_line_tables,
)


def map_lines(
    state: State,
    recorder: ScopedRecorder,
    extensions: ExtensionReader,
    hours: pl.DataFrame,
    years: Sequence[int],
) -> None:
    """Write the capacity, the flows and the hourly share of each line of the system."""
    sources = build_line_sources(state, extensions.read(ControllableLineExtension), recorder)
    set_line_tables(state, sources, hours, years, recorder)
