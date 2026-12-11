"""Statically check that a source parses its input through the tolerant readers.

A fault in the bytes of a model must never end a translation. The readers in
``interop/plugins/shared/`` hold that rule: each one repairs the faults that belong to the
bytes, skips the smallest unit that it cannot read and records every fault as a validation
finding. A library call such as ``ET.parse`` or ``pl.read_csv`` holds none of it, and fails
the whole file with a message that names neither the file nor the place.

So a module under a plugin ``sources`` directory must not call a parser of a library
itself. This check reads each module and names every call that does, whatever name the
module's imports give the library.

The readers themselves live in ``interop/plugins/shared/``, which this check does not
read: a shared module that a source hands bytes to takes them repaired.

A project scaffolded by ``interop init`` keeps its plugins under
``./plugins/<category>/``, which is the default the console script scans.
"""

from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

DEFAULT_PLUGIN_ROOT = Path("plugins")

# Only a source reads a file of a model, so only a source has a parser to get wrong.
SOURCE_CATEGORY = "sources"

_JSON_READER = "read_json_object from interop.plugins.shared.json_input"
_XML_READER = "read_xml_records from interop.plugins.shared.xml_records"
_CSV_READER = "scan_csv_tolerantly or read_csv_tolerantly from interop.plugins.shared.csv_input"

# The call as the library states it, and the reader that holds the rule instead. The check
# resolves what a module imports, so an alias such as ``pl`` or a plain ``loads`` is the
# same call as the full name here.
FORBIDDEN_CALLS: dict[str, str] = {
    "json.load": _JSON_READER,
    "json.loads": _JSON_READER,
    "polars.read_csv": _CSV_READER,
    "polars.scan_csv": _CSV_READER,
    "polars.read_excel": _CSV_READER,
    "polars.read_json": _JSON_READER,
    "polars.read_ndjson": _JSON_READER,
    "pandas.read_csv": _CSV_READER,
    "pandas.read_excel": _CSV_READER,
    "pandas.read_json": _JSON_READER,
}

# A method of an object, whose receiver the check cannot name.
FORBIDDEN_METHODS: dict[str, str] = {
    "model_validate_json": _JSON_READER,
}

# A module that parses XML its own way, whatever name the import gives it.
FORBIDDEN_MODULES: dict[str, str] = {
    "xml.etree": _XML_READER,
    "xml.etree.ElementTree": _XML_READER,
    "xml.dom": _XML_READER,
    "xml.sax": _XML_READER,
    "xml.parsers": _XML_READER,
    "xml.parsers.expat": _XML_READER,
    "lxml": _XML_READER,
    "lxml.etree": _XML_READER,
}


def check_plugin_parsing(plugin_roots: Iterable[Path]) -> list[str]:
    """One message for each call in a source that parses an input without the tolerant reader.

    Each entry in ``plugin_roots`` is a directory holding the category subdirectories; a
    root with no ``sources`` directory is skipped.
    """
    return [
        error
        for root in plugin_roots
        if (root / SOURCE_CATEGORY).is_dir()
        for path in sorted((root / SOURCE_CATEGORY).rglob("*.py"))
        for error in _list_file_reasons(path)
    ]


# The nodes that can parse an input: a call of a library, and an import of a parser module.
_Checked = ast.Call | ast.Import | ast.ImportFrom


def _list_file_reasons(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    origins = _build_import_origins(tree)
    return [
        f"{path}:{node.lineno}: {reason}"
        for node in ast.walk(tree)
        if isinstance(node, _Checked)
        for reason in _list_reasons(node, origins)
    ]


def _build_import_origins(tree: ast.Module) -> dict[str, str]:
    """What each name a module imports stands for, so an alias names the same call.

    ``import polars as pl`` makes ``pl`` stand for ``polars`` and ``from json import loads``
    makes ``loads`` stand for ``json.loads``.
    """
    origins: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                origins[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                origins[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return origins


def _list_reasons(node: _Checked, origins: dict[str, str]) -> list[str]:
    if isinstance(node, ast.Call):
        return _list_call_reasons(node, origins)
    return _list_import_reasons(node)


def _list_call_reasons(node: ast.Call, origins: dict[str, str]) -> list[str]:
    called = _build_origin(ast.unparse(node.func), origins)
    if called in FORBIDDEN_CALLS:
        return [f"a source must not call {called}; read the file with {FORBIDDEN_CALLS[called]}"]
    if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_METHODS:
        reader = FORBIDDEN_METHODS[node.func.attr]
        return [
            f"a source must not call {node.func.attr} over the bytes of an input; "
            f"read the document with {reader}, then validate the object it gives"
        ]
    return []


def _build_origin(called: str, origins: dict[str, str]) -> str:
    """The call as the library states it, with the name the module imported resolved."""
    head, _, rest = called.partition(".")
    origin = origins.get(head, head)
    return f"{origin}.{rest}" if rest else origin


def _list_import_reasons(node: ast.Import | ast.ImportFrom) -> list[str]:
    """One message for an import that names a parser module, however deeply it names it.

    ``from xml.etree import ElementTree`` names two modules the check forbids, and one
    import is one fault, so the most exact of them is the one it reports.
    """
    forbidden = [module for module in _list_imported_modules(node) if module in FORBIDDEN_MODULES]
    if not forbidden:
        return []
    module = max(forbidden, key=len)
    return [f"a source must not import {module}; read the file with {FORBIDDEN_MODULES[module]}"]


def _list_imported_modules(node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    base = node.module or ""
    return [base, *(f"{base}.{alias.name}" for alias in node.names)]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "plugin_roots",
        nargs="*",
        type=Path,
        default=[DEFAULT_PLUGIN_ROOT],
        metavar="ROOT",
        help="directory holding the plugin category subdirectories (default: plugins)",
    )
    args = parser.parse_args(argv)
    errors = check_plugin_parsing(args.plugin_roots)
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
