from __future__ import annotations

import logging
from typing import ClassVar

from pydantic import BaseModel

from interop.core.pipeline import PipelineSteps, State, TranslationStep
from interop.core.reporting import ScopedRecorder
from interop.plugins.shared.plexos_horizon import horizon_advice
from interop.plugins.shared.plexos_pypsa_translations import choose_ensemble_samples
from interop.plugins.shared.plexos_pypsa_translations.decisions import (
    SourceReporter,
    SourceValue,
)
from interop.plugins.shared.plexos_user_mappings import PlexosNetworkMappings
from interop.plugins.shared.pypsa_time_series import drop_profiles_off_the_window
from interop.plugins.steps.plexos_to_pypsa.map_buses import PlexosToPypsaMapBuses
from interop.plugins.steps.plexos_to_pypsa.map_carriers import PlexosToPypsaMapCarriers
from interop.plugins.steps.plexos_to_pypsa.map_constraints import PlexosToPypsaMapConstraints
from interop.plugins.steps.plexos_to_pypsa.map_generators import PlexosToPypsaMapGenerators
from interop.plugins.steps.plexos_to_pypsa.map_loads import PlexosToPypsaMapLoads
from interop.plugins.steps.plexos_to_pypsa.map_reserves import PlexosToPypsaMapReserves
from interop.plugins.steps.plexos_to_pypsa.map_storage_units import PlexosToPypsaMapStorageUnits
from interop.plugins.steps.plexos_to_pypsa.map_transmission import PlexosToPypsaMapTransmission

log = logging.getLogger(__name__)

# Stands in for a file-backed property's value, which PLEXOS states as a path.
_PROFILE = "profile"

# The two whole-network concerns that run after the sub-steps, named so their decisions
# attribute to them rather than to this composite.
_CHOOSE_ENSEMBLE_SAMPLES = "choose_ensemble_samples"
_DROP_PROFILES_OFF_THE_WINDOW = "drop_profiles_off_the_window"


class PlexosToPypsaMapComponents(TranslationStep):
    """Single pipeline node that runs the per-component PLEXOS -> PyPSA sub-steps.

    Each component has a sibling module holding its own ``TranslationStep``, constructed
    here inside its own ``ScopedRecorder`` so its decisions attribute to that sub-step
    rather than to this composite.

    The two concerns that run after them read the whole network at once, so neither belongs
    to a component. Each still takes its own ``ScopedRecorder`` under its own name.

    Sub-steps run in dependency order: buses first, then everything that references a bus.
    Reserves and constraints have no native PyPSA home: a reserve is carried to the
    extensions sidecar rather than enforced, and a constraint only to the report. Storage
    units reference a bus by name, which the sink auto-creates, so they need no buses table
    to be mapped. The carriers run last, because a carriers row exists only where a bus, a
    generator or a storage unit names the carrier.
    """

    name: ClassVar[str] = "plexos_to_pypsa_map_components"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def __init__(
        self,
        recorder: ScopedRecorder,
        pipeline_steps: PipelineSteps,
        plexos_network: PlexosNetworkMappings,
    ) -> None:
        self._sub_steps: tuple[TranslationStep, ...] = (
            PlexosToPypsaMapBuses(_scoped(recorder, PlexosToPypsaMapBuses.name)),
            PlexosToPypsaMapLoads(_scoped(recorder, PlexosToPypsaMapLoads.name), pipeline_steps),
            PlexosToPypsaMapGenerators(_scoped(recorder, PlexosToPypsaMapGenerators.name)),
            PlexosToPypsaMapTransmission(
                _scoped(recorder, PlexosToPypsaMapTransmission.name), plexos_network
            ),
            PlexosToPypsaMapReserves(_scoped(recorder, PlexosToPypsaMapReserves.name)),
            PlexosToPypsaMapStorageUnits(_scoped(recorder, PlexosToPypsaMapStorageUnits.name)),
            PlexosToPypsaMapConstraints(_scoped(recorder, PlexosToPypsaMapConstraints.name)),
            PlexosToPypsaMapCarriers(_scoped(recorder, PlexosToPypsaMapCarriers.name)),
        )
        self._ensemble_recorder = _scoped(recorder, _CHOOSE_ENSEMBLE_SAMPLES)
        self._off_window_recorder = _scoped(recorder, _DROP_PROFILES_OFF_THE_WINDOW)

    def run(self, state: State, params: BaseModel | None) -> State:
        for sub_step in self._sub_steps:
            state = sub_step.run(state, params)
        choose_ensemble_samples(state, self._ensemble_recorder)
        _drop_profiles_off_the_window(state, self._off_window_recorder)
        return state


def _scoped(recorder: ScopedRecorder, step_name: str) -> ScopedRecorder:
    """A recorder that stamps every event it takes with the sub-step that raised it."""
    return ScopedRecorder(recorder, step=step_name)


# PLEXOS keeps the chronology on a Horizon object the Model relates to; the class name is
# the source's own vocabulary and is not among the classes a mapping reads.
_HORIZON_CLASS = "Horizon"

_MODELS_NAMED = 6


def _drop_profiles_off_the_window(state: State, recorder: ScopedRecorder) -> None:
    """Leave a profile that does not fit the snapshot window off the network, and say so.

    Reconciling the profiles needs the selected Model's Horizon, so the advice the shared
    drop closes its warning with lists the Models that declare one.
    """
    dropped = drop_profiles_off_the_window(state, horizon_advice(state))
    reporter = SourceReporter(recorder)
    for profile in dropped.profiles:
        reporter.record_dropped(
            SourceValue(profile.owner_type, profile.component, profile.series, _PROFILE),
            dropped.note(profile),
        )
