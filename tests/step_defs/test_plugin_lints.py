from pathlib import Path

from interop_testing import write_project_plugin
from pytest_bdd import given, parsers, scenarios

FEATURE = Path(__file__).resolve().parents[1] / "features" / "plugin_lints.feature"
scenarios(str(FEATURE))


_SINK_TEMPLATE = """\
from typing import ClassVar

from pydantic import BaseModel

from interop.core.pipeline import Sink, State


class CountBuses{bases}:
    name: ClassVar[str] = "{name}"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def write(self, state: State, params: BaseModel | None) -> None:
        print(state.source_topology["buses"].collect().height)
"""


_FILESYSTEM_TOUCHING_STEP = """\
from typing import ClassVar

from pydantic import BaseModel

from interop.core.pipeline import State, TranslationStep


class WriteReport(TranslationStep):
    name: ClassVar[str] = "{name}"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def run(self, state: State, params: BaseModel | None) -> State:
        with open("report.txt", "w", encoding="utf-8") as handle:
            handle.write(", ".join(state.destination_tables))
        return state
"""


_IN_MEMORY_STEP = """\
from typing import ClassVar

import polars as pl
from pydantic import BaseModel

from interop.core.pipeline import State, TranslationStep


class WriteReport(TranslationStep):
    name: ClassVar[str] = "{name}"
    params_schema: ClassVar[type[BaseModel] | None] = None

    def run(self, state: State, params: BaseModel | None) -> State:
        state.destination_tables["report"] = pl.DataFrame(
            {{"table": sorted(state.destination_tables)}}
        )
        return state
"""


_IMPORT_UNDER_A_SHORT_NAME = """\
import json as reader


class Cache:
    def load(self, key: str) -> str:
        return key


def build_text(rows: dict) -> str:
    return reader.dumps(rows)\
"""


_NAME_OF_ITS_OWN = """\
        reader = Cache()
        reader.load("rows")
        faults = self._faults.build_faults(str(params.path))\
"""


_SOURCE_TEMPLATE = """\
from pathlib import Path
from typing import ClassVar

import polars as pl
from pydantic import BaseModel

from interop.core.pipeline import StagedSource, State
from interop.plugins.shared.csv_input import read_csv_tolerantly
from interop.plugins.shared.parse_faults import ParseFaultLog
from interop.ports.outbound.filesystem import FilesystemPort, InputFile


class StageRowsParams(BaseModel):
    path: InputFile


class StageRows(StagedSource):
    name: ClassVar[str] = "{name}"
    params_schema: ClassVar[type[BaseModel] | None] = StageRowsParams

    def __init__(self, fs: FilesystemPort) -> None:
        self._fs = fs
        self._faults = ParseFaultLog(self.name)

    def load_into_state(self, params: BaseModel | None, staging_dir: Path) -> State:
        assert isinstance(params, StageRowsParams)
        faults = self._faults.build_faults(str(params.path))
        table = {read}(self._fs.read_bytes(params.path), faults)
        return State(
            staging_dir=staging_dir,
            source_topology={{"rows": table.lazy()}},
            validation_errors=self._faults.errors,
        )
"""


@given(parsers.parse('a project-local sink "{name}" that declares a name but inherits nothing'))
def given_non_inheriting_sink(name: str) -> None:
    write_project_plugin("sinks", name, _SINK_TEMPLATE.format(bases="", name=name))


@given(parsers.parse('a project-local sink "{name}" that inherits Sink'))
def given_inheriting_sink(name: str) -> None:
    write_project_plugin("sinks", name, _SINK_TEMPLATE.format(bases="(Sink)", name=name))


@given(parsers.parse('a project-local step "{name}" that opens a file directly'))
def given_filesystem_touching_step(name: str) -> None:
    write_project_plugin("steps", name, _FILESYSTEM_TOUCHING_STEP.format(name=name))


@given(parsers.parse('a project-local step "{name}" that only transforms state'))
def given_in_memory_step(name: str) -> None:
    write_project_plugin("steps", name, _IN_MEMORY_STEP.format(name=name))


@given(parsers.parse('a project-local source "{name}" that calls polars to read a CSV'))
def given_source_reading_with_polars(name: str) -> None:
    write_project_plugin("sources", name, _SOURCE_TEMPLATE.format(name=name, read="pl.read_csv"))


@given(parsers.parse('a project-local source "{name}" that calls polars under another name'))
def given_source_calling_polars_by_alias(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="pl.read_csv")
        .replace("import polars as pl", "import polars as frames")
        .replace("pl.read_csv", "frames.read_csv"),
    )


@given(parsers.parse('a project-local source "{name}" that unpacks a parser into a name'))
def given_source_unpacking_a_parser(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="parse").replace(
            "import polars as pl", "import json\n\nparse, dump = json.loads, json.dumps"
        ),
    )


@given(parsers.parse('a project-local source "{name}" that imports everything from inside polars'))
def given_source_star_importing_from_inside_polars(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="read_csv").replace(
            "import polars as pl", "from polars.io import *"
        ),
    )


@given(parsers.parse('a project-local source "{name}" that keeps a parser in a name of its own'))
def given_source_keeping_a_parser(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="parse").replace(
            "import polars as pl", "import json\n\nparse = json.loads"
        ),
    )


@given(
    parsers.parse(
        'a project-local source "{name}" that keeps a parser in a name that states a type'
    )
)
def given_source_keeping_a_typed_parser(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="parse").replace(
            "import polars as pl",
            "import json\nfrom collections.abc import Callable\n\nparse: Callable = json.loads",
        ),
    )


@given(parsers.parse('a project-local source "{name}" that keeps a validation method in a name'))
def given_source_keeping_a_validation_method(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="parse").replace(
            "import polars as pl",
            "parse = StageRowsParams.model_validate_json",
        ),
    )


@given(parsers.parse('a project-local source "{name}" whose own name hides an import'))
def given_source_hiding_an_import_in_a_name(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="read_csv_tolerantly")
        .replace("import polars as pl", _IMPORT_UNDER_A_SHORT_NAME)
        .replace(
            "        faults = self._faults.build_faults(str(params.path))",
            _NAME_OF_ITS_OWN,
        ),
    )


@given(
    parsers.parse('a project-local source "{name}" that imports everything from a parser module')
)
def given_source_importing_everything(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="loads").replace(
            "import polars as pl", "from json import *"
        ),
    )


@given(parsers.parse('a project-local source "{name}" that imports polars from inside the library'))
def given_source_importing_from_inside_polars(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="parse").replace(
            "import polars as pl", "from polars.io import read_csv as parse"
        ),
    )


@given(parsers.parse('a project-local source "{name}" that assigns a name to itself'))
def given_source_assigning_a_name_to_itself(name: str) -> None:
    write_project_plugin(
        "sources",
        name,
        _SOURCE_TEMPLATE.format(name=name, read="read_csv_tolerantly").replace(
            "import polars as pl",
            "import polars as pl\n\nfolder = Path\nfolder = folder.parent",
        ),
    )


@given(parsers.parse('a project-local source "{name}" that reads through the tolerant reader'))
def given_source_reading_tolerantly(name: str) -> None:
    write_project_plugin(
        "sources", name, _SOURCE_TEMPLATE.format(name=name, read="read_csv_tolerantly")
    )
