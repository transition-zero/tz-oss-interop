"""Statically check that a source parses its input through the tolerant readers.

A fault in the bytes of a model must never end a translation. The readers in
``interop/plugins/shared/`` hold that rule: each one repairs the faults that belong to the
bytes, skips the smallest unit that it cannot read and records every fault as a validation
finding. A library call such as ``ET.parse`` or ``pl.read_csv`` holds none of it, and fails
the whole file with a message that names neither the file nor the place.

So a module under a plugin ``sources`` directory must not call a parser of a library
itself. This check reads each module and names every call that does.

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

# The dotted call, as the source writes it, and the reader that holds the rule instead.
FORBIDDEN_CALLS: dict[str, str] = {
    "json.load": _JSON_READER,
    "json.loads": _JSON_READER,
    "pl.read_csv": _CSV_READER,
    "pl.scan_csv": _CSV_READER,
    "pl.read_excel": _CSV_READER,
    "polars.read_csv": _CSV_READER,
    "polars.scan_csv": _CSV_READER,
    "polars.read_excel": _CSV_READER,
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
        for error in _check_file(path)
    ]


# The nodes that can parse an input: a call of a library, and an import of a parser module.
_Checked = ast.Call | ast.Import | ast.ImportFrom


def _check_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [
        f"{path}:{node.lineno}: {reason}"
        for node in ast.walk(tree)
        if isinstance(node, _Checked)
        for reason in _list_reasons(node)
    ]


def _list_reasons(node: _Checked) -> list[str]:
    if isinstance(node, ast.Call):
        return _list_call_reasons(node)
    return _list_import_reasons(node)


def _list_call_reasons(node: ast.Call) -> list[str]:
    called = ast.unparse(node.func)
    if called in FORBIDDEN_CALLS:
        return [f"a source must not call {called}; read the file with {FORBIDDEN_CALLS[called]}"]
    if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_METHODS:
        reader = FORBIDDEN_METHODS[node.func.attr]
        return [
            f"a source must not call {node.func.attr} over the bytes of an input; "
            f"read the document with {reader}, then validate the object it gives"
        ]
    return []


def _list_import_reasons(node: ast.Import | ast.ImportFrom) -> list[str]:
    return [
        f"a source must not import {module}; read the file with {FORBIDDEN_MODULES[module]}"
        for module in _list_imported_modules(node)
        if module in FORBIDDEN_MODULES
    ]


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
