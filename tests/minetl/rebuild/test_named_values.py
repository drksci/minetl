"""A value with a meaning has one name (AGENTS.md, task 7.16): the rebuild's syntax trees hold no bare string where
one is declared, and `runner` names no connector kind. What is declared is every member of a `StrEnum` of these
packages and of the connector registry, and every constant of them whose value is one word.

Read: comparisons (`==`, `!=`, `in`, `not in`), `match` cases and keyword arguments; in `runner` also the name of a
resource and the format of a file as any argument of a call or value of a dictionary. Not read: other positional
arguments and dictionary values, dictionary keys, assignments, defaults and `startswith`; the type checker sees some
of those."""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path

import pytest

from minetl.connectors.ckan import DOCUMENT_FILES, DOCUMENTS
from minetl.connectors.ports import DATA, Format
from minetl.connectors.registry import kinds
from minetl.contracts.states import Cost, PartitionedBy, SourceState
from minetl.contracts.types import ErrorClass, Origin
from minetl.runner.report_files import OCR_TEXT, REPORT_MAIN

pytestmark = pytest.mark.fast

SRC = Path(__file__).resolve().parents[3] / "src" / "minetl"
PACKAGES = ("connectors", "contracts", "store", "landing", "producers", "engine", "runner", "harness", "unify")
UNIFY = "unify/"
ENUM_BASES = {"StrEnum", "Named"}
# keyword arguments whose strings are names of things (a producer's id, columns), never one of these values
NAMING = {"id", "optional_id", "unhashed", "layer_in_query", "layers_option", "part_option"}
# read in `runner` wherever they are handed on: resources and file formats
HANDED = frozenset({DATA, DOCUMENTS, DOCUMENT_FILES, OCR_TEXT, REPORT_MAIN, *Format})

# (file, function, literal) -> why the string is right there. One that is no longer needed fails the test.
_LAYOUT = "a folder of the dataset's layout, not a stage"
_ONTOLOGY = "the ontology's entity or the facet `site`, not the run history's row of that name"
EXCEPTIONS: dict[tuple[str, str, str], str] = {
    ("runner/add.py", "", "file"): "a key of the record fields CKAN serves, not the kind",
    ("runner/derived/links.py", "_sources", "documents"): "an entry's stream, not the resource",
    ("connectors/arcgis_layer.py", "arcgis_json", "error"): "a key of the body ArcGIS serves",
    ("contracts/paths.py", "facet_partition", "facets"): _LAYOUT,
    ("runner/add.py", "draft_mapping", "site"): _ONTOLOGY,
    ("runner/catalog_tables.py", "_site_attributes", "site"): _ONTOLOGY,
    ("runner/catalog_tables.py", "_definition", "site"): _ONTOLOGY,
    ("runner/catalog_tables.py", "catalog_tables", "site"): _ONTOLOGY,
    ("runner/facet_card.py", "__init__", "site"): _ONTOLOGY,
    ("runner/catalog_tables.py", "catalog_tables", "run"): "the facet `run`, not a row kind",
    ("producers/resolve.py", "_references", "site_document"): "the ontology's attribute, not what an erratum says",
    ("runner/facet_card.py", "_history", "error"): "the name of a fetch statistic, not an error class",
    ("connectors/file_tables.py", "placemarks", "description"): "an element of KML, not what a field's metadata says",
    ("producers/resolve.py", "rows", "stated"): "how a mention was matched to a site, not how a key is known",
    ("connectors/gml.py", "gml_page", "member"): "an element of GML, not the unify table",
    ("runner/catalog_tables.py", "catalog_tables", "statement"): "the facet `statement` of today, not the unify table",
    ("runner/__main__.py", "add_command", "add"): "the command `add`, not a change's operation",
    ("runner/add.py", "_draft", "add"): "the command `add`, not a change's operation",
    ("unify/model.py", "Annotations", "from"): "what a computed property is worked out from, not a part of a range",
}  # fmt: skip


def _modules() -> Iterator[tuple[str, ast.Module]]:
    for path in [p for package in PACKAGES for p in (SRC / package).rglob("*.py")]:
        yield path.relative_to(SRC).as_posix(), ast.parse(path.read_text())


def _text(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def declared(trees: Iterable[ast.Module]) -> dict[str, set[str]]:
    """Value -> the names that declare it."""
    out: dict[str, set[str]] = {}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and ENUM_BASES & {b.id for b in node.bases if isinstance(b, ast.Name)}:
                for line in node.body:
                    if isinstance(line, ast.Assign) and (value := _text(line.value)) is not None:
                        out.setdefault(value, set()).add(f"{node.name}.{ast.unparse(line.targets[0])}")
        for line in tree.body:
            if isinstance(line, ast.Assign) and re.fullmatch(r"[a-z][a-z_]*", _text(line.value) or ""):
                name = ast.unparse(line.targets[0])
                if re.fullmatch(r"_?[A-Z][A-Z_]*", name):
                    out.setdefault(_text(line.value) or "", set()).add(name)
    return out


def _literals(node: ast.AST) -> Iterator[ast.Constant]:
    """The strings a compared or passed expression is, or chooses between."""
    if _text(node) is not None:
        assert isinstance(node, ast.Constant)
        yield node
    elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        for item in node.elts:
            yield from _literals(item)
    elif isinstance(node, ast.IfExp):
        yield from _literals(node.body)
        yield from _literals(node.orelse)
    elif isinstance(node, ast.BoolOp):
        for item in node.values:
            yield from _literals(item)


def _used(node: ast.AST) -> Iterator[ast.Constant]:
    """The strings a node compares, matches or passes by keyword."""
    if isinstance(node, ast.Compare) and isinstance(node.ops[0], (ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
        for side in (node.left, *node.comparators):
            yield from _literals(side)
    elif isinstance(node, ast.MatchValue) or (isinstance(node, ast.keyword) and node.arg not in NAMING):
        yield from _literals(node.value)


def _handed(node: ast.AST) -> Iterator[ast.Constant]:
    """The strings a node passes to a call by position, or puts in a dictionary as a value."""
    passed = node.args if isinstance(node, ast.Call) else node.values if isinstance(node, ast.Dict) else []
    for value in passed:
        yield from _literals(value)


def _walk(node: ast.AST, function: str = "") -> Iterator[tuple[str, ast.AST]]:
    """Every node with the function or class it is in."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        function = node.name
    yield function, node
    for child in ast.iter_child_nodes(node):
        yield from _walk(child, function)


def bare(path: str, tree: ast.Module, values: Mapping[str, set[str]], named: frozenset[str]) -> dict[
    tuple[str, str, str], str
]:  # fmt: skip
    """What a file says as a bare string that has a name, by (file, function, literal)."""
    out: dict[tuple[str, str, str], str] = {}
    registrations: set[int] = set()
    for function, node in _walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "connector":
            registrations.update(id(a) for a in node.args)
        handed = [s for s in _handed(node) if s.value in HANDED] if path.startswith("runner/") else []
        for found in (*_used(node), *handed):
            if found.value in values:
                key = (path, function, str(found.value))
                out[key] = f"line {found.lineno}: {found.value!r} is {', '.join(sorted(values[str(found.value)]))}"
        if path.startswith("runner/") and _text(node) in named and id(node) not in registrations:
            assert isinstance(node, ast.Constant)
            out[path, function, str(node.value)] = f"line {node.lineno}: {node.value!r} is a connector kind"
    return out


def test_no_bare_string_stands_for_a_declared_value_and_runner_names_no_kind() -> None:
    modules = list(_modules())
    values = declared(tree for path, tree in modules if not path.startswith(UNIFY))
    # `unify` names what is said of a publisher's column (`name`, `text`, `from`): elsewhere those words mean others
    of_unify = declared(tree for _, tree in modules)
    found: dict[tuple[str, str, str], str] = {}
    for path, tree in modules:
        found |= bare(path, tree, of_unify if path.startswith(UNIFY) else values, kinds())
    assert not (new := {k: v for k, v in found.items() if k not in EXCEPTIONS}), "\n".join(
        f"{path}, {why}" for (path, _, _), why in sorted(new.items())
    )
    assert not (spent := sorted(set(EXCEPTIONS) - set(found))), f"exceptions no longer needed: {spent}"


@pytest.mark.parametrize(
    "planted",
    [
        "if row.status == 'held': pass",
        "if 'held' != row.status: pass",
        "if row.status in ('nothing', 'held'): pass",
        "if stage not in {'derived'}: pass",
        "match row.status:\n    case 'held' | 'x': pass",
        "row(status='held')",
        "row(status='ok' if good else 'failed')",
        "run(stages=('tables',))",
        "if site == 'site': pass",
        "if kind == 'arcgis': pass",
        "KINDS = ('wfs', 'x')",
        "reader.tables(source, 'documents')",
        "reader.tables(source, 'ocr_text' if words else 'report_main')",
        "draft = {'format': 'csv'}",
        "frozenset({'pdf', 'xml'})",
    ],
)
def test_the_reading_finds_each_form(planted: str) -> None:
    values = declared(tree for _, tree in _modules())
    assert bare("runner/planted.py", ast.parse(planted), values, kinds())


def test_the_lists_of_the_docs_schema_are_the_enumerations() -> None:
    schema = json.loads((SRC / "contracts/schemas/docs.json").read_text())["properties"]
    source = schema["sources"]["items"]["properties"]
    facet = schema["facets"]["items"]["properties"]
    assert source["state"]["enum"] == list(SourceState)
    assert source["last_error_class"]["enum"] == [*ErrorClass, None]
    assert facet["origin"]["enum"] == list(Origin)
    assert sorted(facet["partitioned_by"]["enum"]) == sorted(PartitionedBy)
    assert schema["producers"]["items"]["properties"]["cost"]["enum"] == list(Cost)
