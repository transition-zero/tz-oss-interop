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
_OPENING = "opening"


class ValueSpan(NamedTuple):
    """The value one line opens the window on, and the lowest and highest it reaches inside it."""

    lowest: float
    highest: float
    opening: float

    @property
    def is_steady(self) -> bool:
        """Whether the line holds one value for the whole window."""
        return self.lowest == self.highest


def build_line_spans(state: State, plexos_property: str) -> dict[str, ValueSpan]:
    """The span of one property of each line that the model dates inside the window."""
    staged = state.source_time_series.get((PlexosClass.LINE, plexos_property))
    if staged is None:
        return {}
    value = pl.col(StagedTimeSeriesCol.VALUE)
    spans = (
        staged.sort(StagedTimeSeriesCol.SNAPSHOT)
        .group_by(StagedTimeSeriesCol.COMPONENT)
        .agg(
            value.min().alias(_LOWEST),
            value.max().alias(_HIGHEST),
            value.drop_nulls().first().alias(_OPENING),
        )
        .collect()
    )
    return {
        name: ValueSpan(float(lowest), float(highest), float(opening))
        for name, lowest, highest, opening in zip(
            spans[StagedTimeSeriesCol.COMPONENT].to_list(),
            spans[_LOWEST].to_list(),
            spans[_HIGHEST].to_list(),
            spans[_OPENING].to_list(),
            strict=True,
        )
        if lowest is not None and highest is not None and opening is not None
    }
