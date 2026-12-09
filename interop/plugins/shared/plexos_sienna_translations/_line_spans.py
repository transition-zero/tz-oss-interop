"""The span a dated line property covers inside the snapshot window.

PLEXOS dates a property, so one line holds a different value in each period of the horizon.
A Sienna branch states one value for `available` and one for its limit, and holds no series
against either, so only the lowest and the highest value of the window decide what the
branch takes and what the report must name.

The staged series is read down to two numbers for each line, so nothing larger crosses into
memory.
"""

from __future__ import annotations

from typing import NamedTuple

import polars as pl

from interop.core.pipeline import State
from interop.plugins.shared.constants import StagedTimeSeriesCol
from interop.plugins.shared.plexos_constants import PlexosClass

_LOWEST = "lowest"
_HIGHEST = "highest"


class ValueSpan(NamedTuple):
    """The lowest and the highest value one line reaches inside the window."""

    lowest: float
    highest: float

    @property
    def is_steady(self) -> bool:
        """Whether the line holds one value for the whole window."""
        return self.lowest == self.highest


def build_line_spans(state: State, plexos_property: str) -> dict[str, ValueSpan]:
    """The span of one property of each line that the model dates inside the window."""
    staged = state.source_time_series.get((PlexosClass.LINE, plexos_property))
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
        name: ValueSpan(float(lowest), float(highest))
        for name, lowest, highest in zip(
            spans[StagedTimeSeriesCol.COMPONENT].to_list(),
            spans[_LOWEST].to_list(),
            spans[_HIGHEST].to_list(),
            strict=True,
        )
        if lowest is not None and highest is not None
    }
