"""Sienna `constraint` record -> the OSeMOSYS policy parameter tables.

An operations system has no emission limit, no renewable target and no reserve margin, so each
one travels as a `constraint` record of the sidecar. The group reads each record and writes the
limit, the membership of each region group and the tag of each member that it states.
"""

from __future__ import annotations

from collections.abc import Sequence

from interop.core.extensions import ConstraintExtension, ExtensionReader
from interop.core.pipeline import State
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.sienna_osemosys_translations import (
    build_policy_sources,
    set_value_tables,
)


def map_policies(
    state: State,
    recorder: ScopedRecorder,
    extensions: ExtensionReader,
    years: Sequence[int],
) -> None:
    """Write the limits, the memberships and the tags of each policy of the sidecar."""
    sources = build_policy_sources(state, extensions.read(ConstraintExtension), recorder)
    set_value_tables(state, sources, years, recorder)
