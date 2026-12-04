"""Sienna generator -> the OSeMOSYS technology parameter tables.

A generator runs one operating mode and holds the flows of that mode itself, so the leg writes
the electricity output of the held mode as 1 and reads every other flow from the
`extensions.json` sidecar.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import polars as pl

from interop.core.extensions import ExtensionReader, GeneratorExtension
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.sienna_osemosys_translations import (
    GeneratorSources,
    build_generator_sources,
    drop_unwritable_capacity,
    set_generator_tables,
    set_generator_value_tables,
)


def map_generators(
    state: State,
    recorder: ScopedRecorder,
    extensions: ExtensionReader,
    hours: pl.DataFrame,
    years: Sequence[int],
) -> GeneratorSources:
    """Write the fleet, the flows and the hourly share of each generator of the system.

    The capacity drop runs before any writer, so a generator that the written model cannot
    hold reaches no parameter of it and no later step reads that generator.
    """
    read = build_generator_sources(state, extensions.read(GeneratorExtension), recorder)
    sources = replace(read, table=drop_unwritable_capacity(read.table, recorder))
    set_generator_tables(state, sources, hours, years, recorder)
    set_generator_value_tables(state, sources, years, recorder)
    return sources
