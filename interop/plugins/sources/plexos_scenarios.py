"""The Scenario overlay: which ``t_data`` rows one PLEXOS Model reads, and how they rank.

A ``t_data`` row tagged (``t_tag``) to a Scenario is an override, and the Scenario's
``Read Order`` attribute is its priority. An untagged row is the base value, and loses to
any active override. A row tagged only to Scenarios that the Model does not read is not
read at all.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

from interop.plugins.shared.plexos_constants import PlexosClass
from interop.plugins.shared.warning_text import name_a_few
from interop.plugins.sources.plexos_tables import (
    CHILD_OBJECT_ID,
    CLASS_ID,
    DATA_ID,
    MEMBERSHIP_TABLE,
    NAME,
    OBJECT_ID,
    OBJECT_TABLE,
    TAG_TABLE,
    VALUE,
    RowsByTable,
    class_id_of,
    objects_of_class,
)
from interop.ports.outbound.validation import (
    EnergyModelValidationError as ValidationError,
)
from interop.ports.outbound.validation import (
    ValidationSeverity,
)

_ATTRIBUTE_TABLE = "t_attribute"
_ATTRIBUTE_DATA_TABLE = "t_attribute_data"
_ATTRIBUTE_ID = "attribute_id"
_PARENT_OBJECT_ID = "parent_object_id"
_CHILD_CLASS_ID = "child_class_id"
_READ_ORDER_ATTRIBUTE = "Read Order"

# A priority ranks the override above the base value first, and only then by Read Order,
# so an active Scenario that states no Read Order still wins.
_BASE_RANK = 0
_OVERRIDE_RANK = 1
_UNRANKED_READ_ORDER = 0.0

# What a finding about a Read Order names as its component.
_SCENARIO_COMPONENT = "Scenario"

log = logging.getLogger(__name__)
Priority = tuple[int, float]
_BASE_PRIORITY: Priority = (_BASE_RANK, _UNRANKED_READ_ORDER)


@dataclass(frozen=True)
class _ReadOrders:
    """The Read Order of each Scenario, and the stated value of each one that is no number."""

    by_object: dict[str, float]
    unread: dict[str, str]


@dataclass(frozen=True)
class ScenarioOverlay:
    """The Scenario overrides one Model reads, and how they rank against each other.

    ``unread_read_orders`` names each Scenario whose Read Order is no number a reader can
    read, against the value that it states. Such a Scenario ranks with the ones that state
    no Read Order at all, and the caller reports it.
    """

    scenario_tags: dict[str, list[str]]
    active: set[str]
    read_orders: dict[str, float]
    unread_read_orders: dict[str, str]

    def find_priority(self, data_id: str) -> Priority | None:
        """A t_data row's priority: base if untagged, else its highest active Read Order.

        A row tagged only to Scenarios the model does not read is no candidate at all
        (None). A row carrying several tags counts as active when any one of them is.
        """
        tags = self.scenario_tags.get(data_id)
        if tags is None:
            return _BASE_PRIORITY
        active_tags = [tag for tag in tags if tag in self.active]
        if not active_tags:
            return None
        return (_OVERRIDE_RANK, max(self._get_read_order(tag) for tag in active_tags))

    def _get_read_order(self, scenario: str) -> float:
        return self.read_orders.get(scenario, _UNRANKED_READ_ORDER)


def build_scenario_overlay(tables: RowsByTable, model: str | None) -> ScenarioOverlay:
    """The overlay of one Model. No Model reads no Scenario, so only the base values apply."""
    read_orders = _build_read_orders(tables)
    return ScenarioOverlay(
        scenario_tags=_build_scenario_tags(tables),
        active=_list_active_scenarios(tables, model),
        read_orders=read_orders.by_object,
        unread_read_orders=read_orders.unread,
    )


def report_unread_read_orders(overlay: ScenarioOverlay, node: str) -> list[ValidationError]:
    """One finding for each Scenario whose Read Order is no number, and one warning for all."""
    unread = overlay.unread_read_orders
    if not unread:
        return []
    log.warning(
        "plexos: %d scenario(s) state a Read Order that is no number, so each ranks unranked: %s",
        len(unread),
        name_a_few([f"{object_id} states {stated!r}" for object_id, stated in unread.items()]),
    )
    return [
        ValidationError(
            validator=node,
            severity=ValidationSeverity.WARNING,
            component=_SCENARIO_COMPONENT,
            name=object_id,
            message="the Read Order is no number, so this scenario ranks unranked",
            attribute=_READ_ORDER_ATTRIBUTE,
            value=stated,
        )
        for object_id, stated in unread.items()
    ]


def _list_active_scenarios(tables: RowsByTable, model: str | None) -> set[str]:
    """Scenario object ids that the selected model reads, via its Model->Scenario memberships."""
    if model is None:
        return set()
    model_class = class_id_of(tables, PlexosClass.MODEL)
    scenario_class = class_id_of(tables, PlexosClass.SCENARIO)
    model_ids = {
        row[OBJECT_ID]
        for row in tables.get(OBJECT_TABLE, [])
        if row[CLASS_ID] == model_class and row[NAME] == model
    }
    return {
        row[CHILD_OBJECT_ID]
        for row in tables.get(MEMBERSHIP_TABLE, [])
        if row[_PARENT_OBJECT_ID] in model_ids and row[_CHILD_CLASS_ID] == scenario_class
    }


def _build_read_orders(tables: RowsByTable) -> _ReadOrders:
    """The Read Order of each Scenario (higher reads later), and the ones that state none.

    A Read Order the export states as a blank or as text ranks with the Scenarios that
    state none, because a value nobody can read must not stop the staging run.
    """
    attribute_ids = {
        row[_ATTRIBUTE_ID]
        for row in tables.get(_ATTRIBUTE_TABLE, [])
        if row[NAME] == _READ_ORDER_ATTRIBUTE
    }
    orders = _ReadOrders({}, {})
    for row in tables.get(_ATTRIBUTE_DATA_TABLE, []):
        if row[_ATTRIBUTE_ID] not in attribute_ids:
            continue
        stated = row[VALUE]
        read_order = _parse_read_order(stated)
        if read_order is None:
            orders.unread[row[OBJECT_ID]] = str(stated)
        else:
            orders.unread.pop(row[OBJECT_ID], None)
        orders.by_object[row[OBJECT_ID]] = (
            _UNRANKED_READ_ORDER if read_order is None else read_order
        )
    return orders


def _parse_read_order(stated: object) -> float | None:
    """The Read Order a Scenario states, or None where it states no finite number."""
    try:
        read_order = float(str(stated))
    except ValueError:
        return None
    return read_order if math.isfinite(read_order) else None


def _build_scenario_tags(tables: RowsByTable) -> dict[str, list[str]]:
    """Map each tagged t_data id to the Scenarios it overrides, ignoring non-scenario tags."""
    scenario_ids = objects_of_class(tables, PlexosClass.SCENARIO)
    tags: dict[str, list[str]] = {}
    for row in tables.get(TAG_TABLE, []):
        if row[OBJECT_ID] in scenario_ids:
            tags.setdefault(row[DATA_ID], []).append(row[OBJECT_ID])
    return tags
