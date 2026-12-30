"""`docs.json`: the documentation of the facets dataset, generated in the commit it describes."""

from __future__ import annotations

import copy
import json
import re
import shutil
from pathlib import Path
from typing import Any

import jsonschema
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.contracts import docs_path, facet_card_path, facet_path, schema_path, types
from minetl.runner import docs_json
from minetl.runner.__main__ import app
from minetl.runner.catalog_tables import CatalogueError
from minetl.runner.publish_facets import RefusedError, publish_facets, verify_facets
from minetl.store.publisher import FilePublisher
from rebuild.test_cycle import World
from rebuild.test_run import CATALOG, _repo, _run  # pyright: ignore[reportPrivateUsage]

SCHEMA = json.loads((docs_json.SCHEMA_FOLDER / "docs.json").read_text())
PUBLIC = "https://huggingface.co/datasets/drksci/minetl-facets/resolve/main/docs.json"


def _docs(repo: FilePublisher) -> dict[str, Any]:
    return json.loads(repo.read(docs_path()))


def _published(tmp: Path, catalog: Path = CATALOG) -> FilePublisher:
    _run(tmp)
    repo = _repo(tmp)
    publish_facets(tmp / "store", catalog, repo)
    return repo


# the fast tier: a command, producer, enumeration or record with no words is caught before a merge


@pytest.mark.fast
def test_everything_the_code_says_of_itself_is_a_whole_sentence_for_a_stranger() -> None:
    said = [
        *docs_json.producers(),
        *docs_json.commands(app),
        *docs_json.enums(),
        *docs_json.records(),
    ]
    for one in said:
        line = one["summary"]
        assert line.endswith(".") and line[0].isupper(), line
        assert not re.search(r"\.md\b|src/|\.py\b|\bstep S\d|\bD\d+\b", line), line
    for command in docs_json.commands(app):
        for option in command["options"]:
            assert option["summary"]


@pytest.mark.fast
def test_every_command_and_enumeration_is_named() -> None:
    commands = {c["name"]: c for c in docs_json.commands(app)}
    assert set(commands) == {
        "check",
        "land",
        "run",
        "probe",
        "discover",
        "add",
        "status",
        "errata",
        "verify",
        "ask",
        "unify",
        "withdraw",
    }
    assert "--offline" in {o["name"] for o in commands["run"]["options"]}
    enums = {e["name"]: e["values"] for e in docs_json.enums()}
    assert enums["origin"] == ["source", "derived", "inferred", "curated"]
    assert len(enums) == sum(isinstance(v, type) and v.__module__ == types.__name__ for v in vars(types).values())


@pytest.mark.fast
@pytest.mark.parametrize("what", ["producer", "command", "enumeration", "record"])
def test_a_missing_line_fails_the_load_and_is_named(what: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    if what == "producer":
        from minetl.producers import extent

        monkeypatch.setattr(extent, "__doc__", None)
        load, named = docs_json.producers, "producer extent"
    elif what == "command":
        command = next(c for c in app.registered_commands if c.callback and c.callback.__name__ == "land")
        monkeypatch.setattr(command.callback, "__doc__", None)
        load, named = lambda: docs_json.commands(app), "command land"
    elif what == "enumeration":
        monkeypatch.setattr(types.Storage, "__doc__", None)
        load, named = docs_json.enums, "enumeration Storage"
    else:
        (tmp_path / "bare.json").write_text("{}")
        monkeypatch.setattr(docs_json, "SCHEMA_FOLDER", tmp_path)
        load, named = docs_json.records, "record bare"
    with pytest.raises(CatalogueError, match=named):
        load()


@pytest.mark.fast
def test_the_schema_takes_the_design_example_and_no_time_or_commit() -> None:
    example = {
        "datasets": [{"id": "drksci/minetl-facets", "url": PUBLIC, "summary": "…", "manifest": "manifest.json"}],
        "facets": [
            {
                "name": "site_document", "title": "…", "summary": "…", "caveats": "…",
                "producer": "resolve_mentions", "producer_version": 1, "origin": "derived",
                "partitioned_by": "all", "identity": ["id"], "row_count": 105207,
                "path": "facets/site_document", "card": "cards/facets/site_document.md",
                "properties": [
                    {"name": "confidence", "type": "double", "summary": "…", "unit": None, "values": None,
                     "content_type": None, "filled_count": 103854}
                ],
            }
        ],
        "producers": [{"id": "resolve_mentions", "version": 1, "cost": "cpu", "summary": "…",
                       "reads": ["statement", "site"], "writes": ["site_document"]}],
        "sources": [{"id": "au_qld_minocc", "title": "…", "publisher": "…", "summary": "…", "kind": "arcgis",
                     "url": "…", "cadence": "weekly", "licence": "CC-BY-4.0", "licence_url": "…",
                     "attribution": "…", "card": "cards/sources/au_qld_minocc.md",
                     "row_counts": {"statement": 1, "site": 1}}],
        "commands": [{"name": "run", "summary": "…", "options": [{"name": "--offline", "summary": "…"}]}],
        "enums": [{"name": "origin", "summary": "…", "values": ["source", "derived", "inferred"]}],
        "records": [{"name": "manifest", "summary": "…", "schema": "schemas/manifest.json"}],
    }  # fmt: skip
    jsonschema.validate(example, SCHEMA)
    for member in ("time", "commit"):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**example, member: "x"}, SCHEMA)
        inside = copy.deepcopy(example)
        inside["facets"][0][member] = "x"
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(inside, SCHEMA)


# on the fixtures


def test_every_facet_of_the_manifest_is_named_with_its_properties_rows_and_card(tmp_path: Path) -> None:
    repo = _published(tmp_path)
    commit, rows = verify_facets(repo)  # read back with no token, `docs.json` among it
    docs = _docs(repo)
    jsonschema.validate(docs, json.loads(repo.read(schema_path("docs"))))
    assert commit == repo.head()
    facets = {f["name"]: f for f in docs["facets"]}
    assert set(facets) == set(rows) and {"site", "catalog_stat"} <= set(facets)
    for name, facet in facets.items():
        assert facet["row_count"] == rows[name]
        assert facet["properties"] and all(p["filled_count"] <= facet["row_count"] for p in facet["properties"])
        assert facet["card"] == facet_card_path(name) and facet["card"] in repo.tree()
        if not name.startswith("catalog_"):
            assert all(p["summary"] for p in facet["properties"])
    [source] = [s for s in docs["sources"] if s["row_counts"]]  # the one with rows; every entry is listed
    assert source["licence"] == "CC-BY-4.0" and source["card"] in repo.tree()
    assert source["row_counts"]["statement"] == rows["statement"] and "fetch" not in source["row_counts"]
    written = {w for p in docs["producers"] for w in p["writes"]}
    assert set(facets) <= written
    assert {r["schema"] for r in docs["records"]} <= set(repo.tree())
    text = repo.read(docs_path()).decode()
    assert str(tmp_path) not in text and str(Path.home()) not in text


def test_a_second_publish_makes_no_commit_and_a_changed_summary_changes_all_three(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    repo = _published(tmp_path, catalog)
    head, before = repo.head(), repo.read(docs_path())
    assert publish_facets(tmp_path / "store", catalog, repo).commit is None
    assert repo.head() == head and repo.read(docs_path()) == before

    path = catalog / "minetl" / "rebuild" / "facets.yaml"
    authored = yaml.safe_load(path.read_text())
    authored["facets"]["site"]["summary"] = "New words"
    path.write_text(yaml.safe_dump(authored, sort_keys=False))
    report = publish_facets(tmp_path / "store", catalog, repo)
    assert report.commit and report.commit != head
    assert next(f for f in _docs(repo)["facets"] if f["name"] == "site")["summary"] == "New words"
    assert "New words" in repo.read(facet_card_path("site")).decode()
    table = repo.fetch(facet_path("catalog_facet", "all", 0), tmp_path / "out")
    assert "New words" in pq.read_table(table)["summary"].to_pylist()


def test_verify_says_what_is_wrong_with_the_documentation(tmp_path: Path) -> None:
    repo = _published(tmp_path)

    def commit(data: bytes | None) -> None:
        add = {}
        if data is not None:
            (tmp_path / "docs.json").write_bytes(data)
            add = {docs_path(): tmp_path / "docs.json"}
        repo.commit(add=add, delete=[] if data is not None else [docs_path()], message="m", parent=repo.head())

    whole = _docs(repo)
    short = {**whole, "facets": [f for f in whole["facets"] if f["name"] != "site"]}
    for data, says in (
        (json.dumps(short).encode(), "does not name site"),
        (json.dumps({**whole, "time": "now"}).encode(), "not what its schema says"),
        (b"{", "not what its schema says"),
        (None, "has no docs.json"),
    ):
        commit(data)
        with pytest.raises(RefusedError, match=says):
            verify_facets(repo)


def test_a_run_publishes_it_and_a_second_run_makes_no_commit(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    head, before = world.facets_repo.head(), world.facets_repo.read(docs_path())
    assert world.run() == 0
    assert world.facets_repo.head() == head and world.facets_repo.read(docs_path()) == before
    facets = {f["name"] for f in _docs(world.facets_repo)["facets"]}
    assert "run" in facets and facets == set(verify_facets(world.facets_repo)[1])
