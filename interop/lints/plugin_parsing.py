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
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

DEFAULT_PLUGIN_ROOT = Path("plugins")

# Only a source reads a file of a model, so only a source has a parser to get wrong.
SOURCE_CATEGORY = "sources"

_JSON_READER = "read_json_object from interop.plugins.shared.json_input"
_XML_READER = "read_xml_records from interop.plugins.shared.xml_records"
_CSV_READER = (
    "read_csv_tolerantly from interop.plugins.shared.csv_input, or write_repaired_csv and "
    "scan_csv_tolerantly from it where the file is too large to hold in memory"
)
_BINARY_READER = "read_binary_container from interop.plugins.shared.binary_input"

# The call as the library states it, and the reader that holds the rule instead. The check
# resolves what a module imports, so an alias such as ``pl`` or a plain ``loads`` is the
# same call as the full name here.
FORBIDDEN_CALLS: dict[str, str] = {
    "json.load": _JSON_READER,
    "json.loads": _JSON_READER,
    "json.JSONDecoder": _JSON_READER,
    "json.decoder.JSONDecoder": _JSON_READER,
    "polars.read_csv": _CSV_READER,
    "polars.read_csv_batched": _CSV_READER,
    "polars.scan_csv": _CSV_READER,
    "polars.read_excel": _BINARY_READER,
    "polars.read_json": _JSON_READER,
    "polars.read_ndjson": _JSON_READER,
    "polars.scan_ndjson": _JSON_READER,
    "pandas.read_csv": _CSV_READER,
    "pandas.read_table": _CSV_READER,
    "pandas.read_excel": _BINARY_READER,
    "pandas.read_json": _JSON_READER,
    "pandas.read_xml": _XML_READER,
}

# A method of an object, whose receiver the check cannot name.
FORBIDDEN_METHODS: dict[str, str] = {
    "model_validate_json": _JSON_READER,
    "validate_json": _JSON_READER,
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

# The nodes that open a scope of their own, so a name inside one hides the name outside it.
_SCOPED_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


class _Assignment(NamedTuple):
    """One assignment of a scope: what it binds, and the names it binds it to."""

    value: ast.expr
    targets: list[str]


# A name that stands for a forbidden method of an object, such as ``model_validate_json``.
_METHOD_ORIGIN = "method:"


@dataclass
class _Scope:
    """What the names of one lexical scope stand for, and which names it binds at all.

    A name that the scope binds to something other than an import stands for nothing, so a
    local ``reader`` hides the ``reader`` that another function imports.
    """

    parent: _Scope | None = None
    origins: dict[str, set[str]] = field(default_factory=dict)
    bound: set[str] = field(default_factory=set)
    assignments: list[_Assignment] = field(default_factory=list)

    def add_binding(self, name: str, origin: str | None = None) -> None:
        """Bind one name, with the module path behind it where an import gives it one."""
        self.bound.add(name)
        if origin is not None:
            self.origins.setdefault(name, set()).add(origin)

    def find_origins(self, name: str) -> set[str] | None:
        """What the nearest scope that binds the name gives it, or None where none binds it.

        An empty set says that a scope binds the name to something that is not an import.
        """
        scope: _Scope | None = self
        while scope is not None:
            if name in scope.bound:
                return scope.origins.get(name, set())
            scope = scope.parent
        return None


class _ScopeTree(NamedTuple):
    """Every scope of one module, the module's own first, and the scope of each call."""

    scopes: list[_Scope]
    by_node: dict[_Checked, _Scope]


def _list_file_reasons(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    scopes = _build_scopes(tree)
    return [
        f"{path}:{node.lineno}: {reason}"
        for node, scope in scopes.by_node.items()
        for reason in _list_reasons(node, scope)
    ]


def _build_scopes(tree: ast.Module) -> _ScopeTree:
    """One scope for the module, and one for each function, lambda and class inside it."""
    module = _Scope()
    scopes = _ScopeTree(scopes=[module], by_node={})
    _add_node(tree, module, scopes)
    for scope in scopes.scopes:
        _add_assigned_names(scope)
    return scopes


def _add_node(node: ast.AST, scope: _Scope, scopes: _ScopeTree) -> None:
    """Record the scope of each checked node, and the names that each node binds."""
    if isinstance(node, _Checked):
        scopes.by_node[node] = scope
    for name, origin in _list_bindings(node):
        scope.add_binding(name, origin)
    for name in _list_bound_names(node):
        scope.add_binding(name)
    if isinstance(node, ast.Assign | ast.AnnAssign) and node.value is not None:
        for assignment in _list_assignments(node):
            scope.assignments.append(assignment)
            for target in assignment.targets:
                scope.add_binding(target)
    inner = _build_inner_scope(node, scope, scopes)
    for child in ast.iter_child_nodes(node):
        _add_node(child, inner, scopes)


def _build_inner_scope(node: ast.AST, scope: _Scope, scopes: _ScopeTree) -> _Scope:
    """The scope that the children of one node sit in, which a definition makes a new one."""
    if not isinstance(node, _SCOPED_NODES):
        return scope
    inner = _Scope(parent=scope)
    scopes.scopes.append(inner)
    return inner


def _list_bindings(node: ast.AST) -> list[tuple[str, str]]:
    """Each name one import binds, and the module path that the name stands for.

    ``import polars.io`` binds ``polars``, so the binding takes the first component of the
    path and the whole path stands behind it. A relative import names a module of the
    project and not a library, so it binds no origin of a library at all.
    """
    if isinstance(node, ast.Import):
        return [_build_import_binding(alias) for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module and not node.level:
        return [(alias.asname or alias.name, f"{node.module}.{alias.name}") for alias in node.names]
    return []


def _build_import_binding(alias: ast.alias) -> tuple[str, str]:
    """The name one ``import`` statement binds, and the module path behind that name."""
    if alias.asname:
        return (alias.asname, alias.name)
    return (alias.name.split(".")[0], alias.name)


def _list_bound_names(node: ast.AST) -> list[str]:
    """Each name one node binds to something that no import gives a module path.

    A parameter, a loop variable and a ``with`` target all hide an import of the same name,
    so each of them binds the name with no origin behind it.
    """
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return [node.name]
    if isinstance(node, ast.ExceptHandler):
        return [node.name] if node.name else []
    if isinstance(node, ast.For | ast.AsyncFor | ast.comprehension):
        return _list_target_names(node.target)
    if isinstance(node, ast.withitem):
        return [] if node.optional_vars is None else _list_target_names(node.optional_vars)
    if isinstance(node, ast.NamedExpr):
        return _list_target_names(node.target)
    return []


def _list_target_names(target: ast.expr) -> list[str]:
    """Each plain name that one assignment target holds, through a tuple or a list."""
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, ast.Tuple | ast.List):
        return [name for element in target.elts for name in _list_target_names(element)]
    return []


def _add_assigned_names(scope: _Scope) -> None:
    """Follow an assignment that names an import, such as ``parse = json.loads``.

    One round follows one step of a chain, so the pass runs once for each assignment the
    scope states. A scope states no chain longer than that, and the bound ends a scope
    that assigns a name to itself, such as ``path = path.parent``.
    """
    for _ in scope.assignments:
        if not _add_one_round_of_names(scope):
            return


def _add_one_round_of_names(scope: _Scope) -> bool:
    """Add the origins of each assigned name, and say whether that added anything."""
    added = False
    for assignment in scope.assignments:
        found = _list_assigned_origins(assignment.value, scope)
        for target in assignment.targets:
            known = scope.origins.setdefault(target, set())
            added = added or not found <= known
            known.update(found)
    return added


def _list_assignments(node: ast.Assign | ast.AnnAssign) -> list[_Assignment]:
    """Each value of one assignment, with the names that this value binds."""
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    return [
        assignment
        for target in targets
        for assignment in _build_assignments(target, node.value)
        if node.value is not None
    ]


def _build_assignments(target: ast.expr, value: ast.expr | None) -> list[_Assignment]:
    """One assignment for each name of the target, against the value beside that name.

    An unpacking gives each name a value of its own, so ``parse, dump = loads, dumps`` binds
    ``parse`` to ``loads`` alone. A right side of another length states no pair, and the
    whole value then stands behind each name.
    """
    if value is None:
        return []
    if (
        isinstance(target, ast.Tuple | ast.List)
        and isinstance(value, ast.Tuple | ast.List)
        and len(target.elts) == len(value.elts)
    ):
        return [
            assignment
            for element, held in zip(target.elts, value.elts, strict=True)
            for assignment in _build_assignments(element, held)
        ]
    return [_Assignment(value, _list_target_names(target))]


def _list_assigned_origins(value: ast.expr, scope: _Scope) -> set[str]:
    """What the right side of an assignment stands for, where it names a parser.

    A name that no import binds stands for nothing here, because a local name such as the
    ``path`` of ``path = path.parent`` names no module that the check reads. A method such
    as ``Input.model_validate_json`` stands for the method itself, whose receiver the check
    cannot name.
    """
    if not isinstance(value, ast.Name | ast.Attribute):
        return set()
    if isinstance(value, ast.Attribute) and value.attr in FORBIDDEN_METHODS:
        return {f"{_METHOD_ORIGIN}{value.attr}"}
    head, _, rest = ast.unparse(value).partition(".")
    found = scope.find_origins(head)
    if not found:
        return set()
    return {f"{origin}.{rest}" if rest else origin for origin in found}


def _list_reasons(node: _Checked, scope: _Scope) -> list[str]:
    if isinstance(node, ast.Call):
        return _list_call_reasons(node, scope)
    return _list_import_reasons(node)


def _list_call_reasons(node: ast.Call, scope: _Scope) -> list[str]:
    for called in _list_origins(ast.unparse(node.func), scope):
        if called.startswith(_METHOD_ORIGIN):
            return [_build_method_reason(called.removeprefix(_METHOD_ORIGIN))]
        reader = _find_forbidden_call(called)
        if reader is not None:
            return [f"a source must not call {called}; read the file with {reader}"]
        module = _find_forbidden_module(called)
        if module is not None:
            return [
                f"a source must not call {called}; read the file with {FORBIDDEN_MODULES[module]}"
            ]
    if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_METHODS:
        return [_build_method_reason(node.func.attr)]
    return []


def _build_method_reason(method: str) -> str:
    """The message for a call of a validation method, however the module names it."""
    return (
        f"a source must not call {method} over the bytes of an input; "
        f"read the document with {FORBIDDEN_METHODS[method]}, then validate the object it gives"
    )


def _list_origins(called: str, scope: _Scope) -> list[str]:
    """The call as the library states it, once for each origin that its first name holds.

    A name that no scope binds stands for itself, because a module that calls ``json.loads``
    with no import of ``json`` still names that call.
    """
    head, _, rest = called.partition(".")
    found = scope.find_origins(head)
    if found is None:
        return [called]
    return sorted(f"{origin}.{rest}" if rest else origin for origin in found)


def _find_forbidden_call(called: str) -> str | None:
    """The reader that stands for the call, or None where the call parses no input.

    A library re-exports the same function from a module inside it, so
    ``polars.io.read_csv`` is the call that ``polars.read_csv`` names. A call whose first
    and last name match those of a forbidden call is that same call.
    """
    found = FORBIDDEN_CALLS.get(called)
    if found is not None:
        return found
    parts = called.split(".")
    for key, reader in FORBIDDEN_CALLS.items():
        names = key.split(".")
        if len(parts) > len(names) and parts[0] == names[0] and parts[-1] == names[-1]:
            return reader
    return None


def _find_forbidden_module(called: str) -> str | None:
    """The module of a call that reaches into a parser module, such as ``xml.etree``.

    An ``import xml`` names no module the check forbids, and the call that follows it names
    the parser one name at a time.
    """
    parts = called.split(".")
    found = [
        module
        for count in range(1, len(parts))
        if (module := ".".join(parts[:count])) in FORBIDDEN_MODULES
    ]
    return max(found, key=len) if found else None


def _list_import_reasons(node: ast.Import | ast.ImportFrom) -> list[str]:
    """One message for an import that names a parser module, however deeply it names it.

    ``from xml.etree import ElementTree`` names two modules the check forbids, and one
    import is one fault, so the most exact of them is the one it reports.
    """
    forbidden = [module for module in _list_imported_modules(node) if module in FORBIDDEN_MODULES]
    if not forbidden:
        return _list_star_reasons(node)
    module = max(forbidden, key=len)
    return [f"a source must not import {module}; read the file with {FORBIDDEN_MODULES[module]}"]


def _list_star_reasons(node: ast.Import | ast.ImportFrom) -> list[str]:
    """One message for a star import of a module that holds a parser call.

    Such an import binds names that no import statement lists, so a ``loads`` after it
    stands for nothing the check can name.
    """
    if not isinstance(node, ast.ImportFrom) or not node.module:
        return []
    if all(alias.name != "*" for alias in node.names):
        return []
    reader = _find_call_reader(node.module)
    if reader is None:
        return []
    return [f"a source must not import * from {node.module}; read the file with {reader}"]


def _find_call_reader(module: str) -> str | None:
    """The reader that stands for the parser calls of one module, or None where it has none.

    A library re-exports its readers from a module inside it, so ``polars.io`` binds the
    same ``read_csv`` that ``polars`` states. A star import names none of what it binds, so
    a module of such a library counts here whatever it re-exports.
    """
    names = module.split(".")
    for called, reader in FORBIDDEN_CALLS.items():
        parts = called.split(".")
        if names[: len(parts) - 1] == parts[:-1]:
            return reader
    return None


def _list_imported_modules(node: ast.Import | ast.ImportFrom) -> list[str]:
    """Each library module one import names. A relative import names a module of the project."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if node.level:
        return []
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
