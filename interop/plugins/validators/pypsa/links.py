from __future__ import annotations

from typing import ClassVar

import polars as pl
from pydantic import BaseModel

from interop.core.pipeline import State, Validator
from interop.plugins.shared.pypsa_constants import (
    PyPSAComponent,
    PyPSALinkCol,
    PyPSATable,
)
from interop.plugins.shared.pypsa_sienna_translations._links import fill_link_defaults
from interop.plugins.shared.validators import (
    ColumnBoundCheck,
    check_column_bounds,
)
from interop.ports.outbound.validation import ValidationSeverity

_CHECKS: tuple[ColumnBoundCheck, ...] = (
    ColumnBoundCheck(
        PyPSALinkCol.P_NOM,
        pl.col(PyPSALinkCol.P_NOM) < 0,
        ValidationSeverity.CRITICAL,
        "p_nom must be non-negative",
    ),
    ColumnBoundCheck(
        PyPSALinkCol.P_MAX_PU,
        pl.col(PyPSALinkCol.P_MAX_PU) < 0,
        ValidationSeverity.CRITICAL,
        "p_max_pu must be non-negative",
    ),
)


class PypsaLinks(Validator):
    """Flag PyPSA links whose operating parameters fall outside physical bounds.

    Checks rated active power (p_nom) and the flow ceiling (p_max_pu). A negative rating or
    limit is unphysical and breaks the downstream solve, so each is CRITICAL. PyPSA reads
    p_max_pu as a multiple of the rating, and a source that never applies its own limit
    states a multiple above 1.
    """

    name: ClassVar[str] = "pypsa_links"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def validate(self, state: State, params: BaseModel | None) -> None:
        table = state.source_topology.get(PyPSATable.LINKS)
        if table is None:
            return
        frame = fill_link_defaults(table.collect())
        check_column_bounds(
            self,
            state,
            frame,
            component=PyPSAComponent.LINK,
            name_col=PyPSALinkCol.NAME,
            checks=_CHECKS,
        )
