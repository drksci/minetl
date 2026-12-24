"""The import graph: minetl imports nothing from `ama`, and packages only import downwards (D162, D155)."""

import ast
import re
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "minetl"

# A package may import only packages of strictly lower rank (and itself). `cli` composes everything.
RANK = {
    "core": 0,
    "services": 1,  # shared infrastructure (HTTP client, staging, AI client) that adapters use
    "connectors": 2, "checks": 2, "policy": 2, "publish": 2, "cards": 2, "usage": 2,
    "sources": 3, "registry": 3, "facets": 3,
    "requests": 4,
    "jobs": 5,
    # the rebuild (D173, docs/minetl/rebuild/PLAN.md section 2); `harness` may read the frozen jobs to compare with them
    "contracts": 0, "store": 1, "landing": 3, "producers": 4, "engine": 5, "harness": 7, "runner": 6,
}  # fmt: skip


def _imports(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise AssertionError(f"{path}: use absolute imports")
            names.append(node.module or "")
    return names


def _modules() -> list[tuple[str, Path]]:
    return [(p.relative_to(SRC).parts[0], p) for p in SRC.rglob("*.py")]


def test_minetl_imports_nothing_from_ama() -> None:
    offenders = [
        f"{p.relative_to(SRC)} imports {name}"
        for _, p in _modules()
        for name in _imports(p)
        if name == "ama" or name.startswith("ama.")
    ]
    assert not offenders, offenders


def test_packages_import_only_downwards() -> None:
    offenders: list[str] = []
    for package, path in _modules():
        mine = RANK.get(package)
        if mine is None:
            continue
        for name in _imports(path):
            parts = name.split(".")
            if parts[0] != "minetl" or len(parts) < 2 or parts[1] not in RANK:
                continue
            if parts[1] != package and RANK[parts[1]] >= mine:
                offenders.append(f"{path.relative_to(SRC)} imports {name}")
    assert not offenders, offenders


# the frozen pipeline runs CocoIndex in modules of its own
FROZEN_WITH_COCOINDEX = {
    "connectors/access.py", "facets/runner.py", "sources/extract.py", "jobs/harmonise.py", "jobs/minetl_ingest.py",
}  # fmt: skip


def _importing_cocoindex(root: Path) -> set[str]:
    """The modules under `root`, outside `engine`, that import CocoIndex, also inside a function."""
    found = {p.relative_to(root): _imports(p) for p in root.rglob("*.py")}
    return {
        path.as_posix()
        for path, names in found.items()
        if path.parts[0] != "engine" and any(name.split(".")[0] == "cocoindex" for name in names)
    }


def test_only_the_engine_imports_cocoindex() -> None:
    assert _importing_cocoindex(SRC) == FROZEN_WITH_COCOINDEX


def test_a_producer_that_imports_cocoindex_is_found(tmp_path: Path) -> None:
    for name, text in {
        "producers/planted.py": "def f():\n    from cocoindex.connectors import localfs\n",
        "engine/app.py": "import cocoindex\n",
    }.items():
        (tmp_path / name).parent.mkdir()
        (tmp_path / name).write_text(text)
    assert _importing_cocoindex(tmp_path) == {"producers/planted.py"}


def test_a_declared_producer_does_not_import_what_runs_it() -> None:
    above = {f"minetl.runner.{name}" for name in ("run", "fill", "cycle", "publish", "publish_facets")}
    offenders: list[str] = []
    for path in (SRC / "runner" / "derived").rglob("*.py"):
        nodes = list(ast.walk(ast.parse(path.read_text())))
        names = set(_imports(path))
        names |= {f"{n.module}.{a.name}" for n in nodes if isinstance(n, ast.ImportFrom) for a in n.names}
        offenders += [f"{path.name} imports {name}" for name in sorted(names & above)]
    assert not offenders, offenders


def test_a_file_metadata_key_is_written_in_contracts_alone() -> None:
    rebuild = ("contracts", "store", "landing", "producers", "engine", "runner", "harness")
    offenders: list[str] = []
    for path in (p for package in rebuild for p in (SRC / package).rglob("*.py")):
        if path == SRC / "contracts" / "metadata.py":
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            value = node.value if isinstance(node, ast.Constant) else None
            text = value.decode("latin-1") if isinstance(value, bytes) else value
            if isinstance(text, str) and re.fullmatch(r"minetl\.[a-z_]+", text):
                offenders.append(f"{path.relative_to(SRC)} writes {text}")
    assert not offenders, offenders


# What the connectors share. Any other library is one kind's or one format's own, and is imported where it is used.
SHARED = {
    "certifi", "cocoindex", "numpy", "pyarrow", "pydantic", "pyproj", "shapely", "zstandard",
}  # fmt: skip


def test_no_connector_module_needs_a_library_of_its_own_to_load() -> None:
    offenders: list[str] = []
    for path in (SRC / "connectors").rglob("*.py"):
        for node in ast.parse(path.read_text()).body:
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            names += [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            packages = {name.split(".")[0] for name in names} - sys.stdlib_module_names - SHARED - {"minetl"}
            offenders += [f"{path.name} imports {name} on loading" for name in sorted(packages)]
    assert not offenders, offenders


def test_every_entry_loads_with_the_libraries_of_single_kinds_missing() -> None:
    """In a process of its own, where importing any of them fails as if it were not installed."""
    script = """
import sys
for name in ("osmium", "owslib", "pyogrio", "pystac", "rasterio"):
    sys.modules[name] = None
from pathlib import Path
from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.sources.catalogue import load_entry
entry = load_entry(Path(sys.argv[1]), "au_qld_minocc")
assert entry.kind == "arcgis" and {"file", "stac", "wms", "wmts"} <= registry.kinds()
context = ConnectorContext(http=None, staging=None)
for kind in ("stac", "wms", "wmts"):
    built = registry.build(ConnectorSpec(source_id="xx_test_kind", kind=kind, url="https://example.test/"), context)
    try:
        list(built.units(None))
    except ImportError:
        continue
    raise AssertionError(f"{kind} did not need its library")
"""
    catalog = SRC.parents[1] / "catalog"
    done = subprocess.run([sys.executable, "-c", script, str(catalog)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
