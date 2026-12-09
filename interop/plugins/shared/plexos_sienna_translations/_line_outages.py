"""The span of Units Out each line reaches inside the snapshot window.

PLEXOS dates Units Out, so one line leaves service partway through the horizon and comes
back later. A Sienna branch states one availability and holds no availability series, so a
line that is out for the whole window is unavailable, and a line that is out for part of it
stays available and the gap is recorded.

Only the lowest and the highest value of the window decide that, so the staged series is
read down to two numbers for each line and nothing larger crosses into memory.
"""

from __future__ import annotations

from typing import NamedTuple

import polars as pl

from interop.core.pipeline import State
from interop.plugins.shared.constants import StagedTimeSeriesCol
from interop.plugins.shared.plexos_constants import PlexosClass, PlexosProperty

_LOWEST = "lowest"
_HIGHEST = "highest"


class UnitsOutSpan(NamedTuple):
    """The lowest and the highest Units Out one line reaches inside the window."""

    lowest: float
    highest: float


def build_units_out_spans(state: State) -> dict[str, UnitsOutSpan]:
    """The span of Units Out of each line whose Units Out changes inside the window."""
    staged = state.source_time_series.get((PlexosClass.LINE, PlexosProperty.UNITS_OUT))
    if staged is None:
        return {}
    spans = (
        staged.group_by(StagedTimeSeriesCol.COMPONENT)
        .agg(
            pl.col(StagedTimeSeriesCol.VALUE).min().alias(_LOWEST),
            pl.col(StagedTimeSeriesCol.VALUE).max().alias(_HIGHEST),
        )
        .collect()
    )
    return {
        name: UnitsOutSpan(float(lowest), float(highest))
        for name, lowest, highest in zip(
            spans[StagedTimeSeriesCol.COMPONENT].to_list(),
            spans[_LOWEST].to_list(),
            spans[_HIGHEST].to_list(),
            strict=True,
        )
        if lowest is not None and highest is not None
    }
