from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol, TypeAlias, runtime_checkable

from pydantic import BaseModel

# A framework's name (e.g. "pypsa") and a pipeline's name (its manifest stem).
# Both are plain strings; the aliases only make the dict shapes below readable.
FrameworkName: TypeAlias = str
PipelineName: TypeAlias = str


class UserMappingsNeed(Enum):
    """Whether a run must have a user mappings file, may have one, or reads none."""

    NONE = "none"
    OPTIONAL = "optional"
    REQUIRED = "required"

    @property
    def is_offered(self) -> bool:
        """Whether an adapter asks the user for a file at all."""
        return self is not UserMappingsNeed.NONE


@dataclass(frozen=True)
class NodeStructure:
    name: str
    yaml_params: dict[str, Any] = field(default_factory=dict)
    params_schema: type[BaseModel] | None = None


@dataclass(frozen=True)
class PipelineStructure:
    source_framework: str
    destination_framework: str
    source: NodeStructure
    steps: tuple[NodeStructure, ...] = ()
    sinks: tuple[NodeStructure, ...] = ()
    needs_user_mappings: UserMappingsNeed = UserMappingsNeed.NONE
    # The first leg only, matching the one leg `validate` runs.
    validation_needs_user_mappings: UserMappingsNeed = UserMappingsNeed.NONE


@runtime_checkable
class PipelineCatalogUseCase(Protocol):
    def by_framework_pair(
        self,
    ) -> dict[tuple[FrameworkName, FrameworkName], list[PipelineName]]: ...
    def results_pipelines_by_framework(self) -> dict[FrameworkName, list[PipelineName]]: ...
    def get_structure(self, name: str) -> PipelineStructure: ...
