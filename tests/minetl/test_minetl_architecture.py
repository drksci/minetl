"""The import graph: minetl imports nothing from `ama`, and packages only import downwards (D162, D155)."""

import ast
import re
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
