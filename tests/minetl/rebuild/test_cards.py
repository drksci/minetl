"""What `run` publishes about itself: the `catalog_*` tables, the cards rendered from them, the layout of both
datasets and what is left in the work folder."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
from collections.abc import Callable, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import duckdb
import jsonschema
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from fakes import FakeArcgis

from minetl.contracts import (
    COMMON_COLUMNS,
    facet_card_path,
    facet_path,
    schema_path,
    source_card_path,
)
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.metadata import META_CONTENT
from minetl.contracts.records import RunRow
from minetl.core.arrow import parquet_bytes
from minetl.engine.stamp import stamp
from minetl.producers.site import SITE
from minetl.producers.statement import STATEMENT
from minetl.producers.text import DOCUMENT_SCHEMA, READ_TEXT
from minetl.runner import card_page, derived
from minetl.runner.catalog_tables import CatalogueError, definitions
from minetl.runner.derived import history
from minetl.runner.publish_facets import RefusedError, publish_facets
from minetl.runner.runlog import history as recorded
from minetl.runner.runlog import record
from minetl.store.publisher import FilePublisher
from rebuild.test_cycle import AT, GOOD, World
from rebuild.test_run import (
    CATALOG,
    SOURCE,
    _declare,  # pyright: ignore[reportPrivateUsage]
    _declared,  # pyright: ignore[reportPrivateUsage]
    _described,  # pyright: ignore[reportPrivateUsage]
    _repo,  # pyright: ignore[reportPrivateUsage]
    _run,  # pyright: ignore[reportPrivateUsage]
)

TABLES = ("source", "resource", "facet", "property", "mapping", "connector", "stat")
FACETS = ("site", "statement", "site_member", "site_conflict", "site_alias")


def _fetched(repo: FilePublisher, folder: Path) -> Path:
    for path in repo.tree():
        repo.fetch(path, folder)
    return folder


def _rows(folder: Path, facet: str, partition: str = "all") -> int:
    return pq.read_metadata(folder / facet_path(facet, partition, 0)).num_rows


def _share(table: Any, column: str) -> str:
    return f"{1 - table[column].null_count / table.num_rows:.0%}"


def _query(card: str, repo: FilePublisher, folder: Path) -> list[tuple[Any, ...]]:
    """The card's own DuckDB query, run on the published files."""
    sql = card.split("```sql\n")[1].split("```")[0]
    return cast("Any", duckdb).sql(sql.replace(f"hf://datasets/{repo.repo_id}", str(folder))).fetchall()


def test_the_cards_say_what_was_measured_from_the_facets(tmp_path: Path) -> None:
    _run(tmp_path)
    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", CATALOG, repo)
    out = _fetched(repo, tmp_path / "out")
    source = (out / source_card_path(SOURCE)).read_text()
    site = (out / facet_card_path("site")).read_text()
    statements = pq.read_table(out / facet_path("statement", SOURCE, 0))
    sites = pq.read_table(out / facet_path("site", "all", 0))

    records = set(zip(statements["site_namespace"].to_pylist(), statements["site_key"].to_pylist(), strict=True))
    named = {
        (space, key)
        for space, key, attribute in zip(
            statements["site_namespace"].to_pylist(),
            statements["site_key"].to_pylist(),
            statements["attribute"].to_pylist(),
            strict=True,
        )
        if attribute == "name"
    }
    assert "CC-BY-4.0" in source and f"| Records | {len(records):,} |" in source
    assert f"| Statements | {statements.num_rows:,} |" in source
    assert f"| name | {len(named):,} | {len(named) / len(records):.0%} |" in source
    assert f"| Sites it is in | {sites.num_rows:,} |" in source

    assert f"| Rows | {sites.num_rows:,} |" in site and "CC-BY-4.0" in site
    for column in ("name", "status", "depth_m"):
        line = next(line for line in site.splitlines() if line.startswith(f"| `{column}` |"))
        assert line.endswith(f"| {_share(sites, column)} |"), line
    assert len(_query(site, repo, out)) == min(10, sites.num_rows)
    assert sum(n for _, n in _query(source, repo, out)) == statements.num_rows

    readme = (out / "README.md").read_text()
    configs = {c["config_name"] for c in yaml.safe_load(readme.split("---\n")[1])["configs"]}
    assert configs == {*FACETS, *(f"catalog_{t}" for t in TABLES), "errata"}
    assert f"| {sites.num_rows:,} | `id` |" in readme


def test_the_catalogue_is_published_as_tables_and_authored_and_measured_share_no_column(tmp_path: Path) -> None:
    _run(tmp_path)
    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", CATALOG, repo)
    out = _fetched(repo, tmp_path / "out")
    tables = {t: pq.read_table(out / facet_path(f"catalog_{t}", "all", 0)) for t in TABLES}
    listed = {f["path"] for f in json.loads(repo.read("manifest.json"))["files"]}
    for name, table in tables.items():
        assert facet_path(f"catalog_{name}", "all", 0) in listed and set(COMMON_COLUMNS) <= set(table.schema.names)
    own = {t: set(table.schema.names) - set(COMMON_COLUMNS) for t, table in tables.items()}
    measured = {"total_count", "filled_count"}
    assert measured <= own["stat"] and not any(own[t] & measured for t in TABLES if t != "stat")

    [source] = [s for s in tables["source"].to_pylist() if s["id"] == SOURCE]
    assert (source["id"], source["source"], source["licence"]) == (SOURCE, SOURCE, "CC-BY-4.0")
    assert "note" not in source
    assert {f["id"] for f in tables["facet"].to_pylist()} == set(FACETS)
    mapped = {(m["column_name"], m["attribute"]) for m in tables["mapping"].to_pylist()}
    assert ("occur_name", "name") in mapped and ("work_extent", "depth_m") in mapped


def test_a_changed_count_reaches_the_cards_with_no_catalogue_edit(tmp_path: Path) -> None:
    _run(tmp_path)
    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", CATALOG, repo)
    before = repo.read(facet_card_path("statement")).decode()
    fewer = FakeArcgis()
    fewer.features = fewer.features[:-1]
    shutil.rmtree(tmp_path / "store")
    _run(tmp_path, fewer)
    publish_facets(tmp_path / "store", CATALOG, repo, accept_gone=True)
    after = repo.read(facet_card_path("statement")).decode()
    rows = _rows(_fetched(repo, tmp_path / "out"), "statement", SOURCE)
    assert after != before and f"| Rows | {rows:,} |" in after


def test_a_card_says_a_licence_is_not_stated(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    entries = yaml.safe_load((catalog / "sources" / "au.yaml").read_text())
    del entries[SOURCE]["licence"]
    (catalog / "sources" / "au.yaml").write_text(yaml.safe_dump(entries))
    _run(tmp_path, catalog=catalog)
    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", catalog, repo)
    assert "| Licence | not stated |" in repo.read(source_card_path(SOURCE)).decode()
    out = _fetched(repo, tmp_path / "out")
    rows = pq.read_table(out / facet_path("catalog_source", "all", 0)).to_pylist()
    [source] = [s for s in rows if s["id"] == SOURCE]
    assert source["licence"] == NOT_STATED_LICENCE


HASH, ID = "[0-9a-f]{64}", "[a-z2-7]{26}"
SOURCE_NAME, NAME, PART = "[a-z]{2}(_[a-z0-9]+){2,}", "[a-z][a-z0-9_]*", r"part-\d{5}\.parquet"
LARGE_BODY = rf"raw/{SOURCE_NAME}/[0-9a-f]{{2}}/{HASH}\.[a-z0-9]+"
LAYOUT = {  # NAMING.md section 2
    "drksci/minetl-source": (
        rf"raw/{SOURCE_NAME}/{ID}-\d{{5}}\.parquet",
        LARGE_BODY,
        rf"tables/{SOURCE_NAME}/{NAME}/{PART}",
        rf"snapshots/{SOURCE_NAME}/{ID}\.json",
        rf"cards/sources/{SOURCE_NAME}\.md",
        r"README\.md",
    ),
    "drksci/minetl-facets": (
        rf"facets/{NAME}/(all|{SOURCE_NAME})/{PART}",
        rf"cards/sources/{SOURCE_NAME}\.md",
        rf"cards/facets/{NAME}\.md",
        rf"schemas/{NAME}\.json",
        r"manifest\.json",
        r"docs\.json",
        r"README\.md",
    ),
}


def test_both_datasets_hold_the_layout_and_the_manifest_fits_its_schema(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    for repo in (world.source_repo, world.facets_repo):
        forms = LAYOUT[repo.repo_id]
        paths = list(repo.tree())
        assert not [p for p in paths if not any(re.fullmatch(form, p) for form in forms)]
        for form in forms:  # a body is packed or in a file of its own: this run has only packs
            assert form == LARGE_BODY or any(re.fullmatch(form, p) for p in paths), form
    facets = world.facets_repo
    record = json.loads(facets.read("manifest.json"))
    jsonschema.validate(record, json.loads(facets.read(schema_path("manifest"))))
    assert {f["path"] for f in record["files"]} == {p for p in facets.tree() if p.startswith("facets/")}
    assert source_card_path(GOOD) in facets.tree()


def test_a_run_leaves_no_unit_body_in_the_work_folder(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    left = {p.relative_to(world.work).as_posix() for p in world.work.rglob("*") if p.is_file()}
    engine = re.compile(
        r"(base|derived(/[a-z0-9_]+)?|decode/[a-z0-9_]+/tables)/(state/mdb|files/staging)/.+"
        r"|fetch/[a-z0-9_]+/(state/mdb/.+|files/[0-9a-f]{64}\.json)"
    )
    assert not sorted(p for p in left if not engine.fullmatch(p) and p not in {"runs.jsonl", "fill.lock"})


Edit = Callable[[dict[str, Any]], object]


def _edited(tmp: Path, name: str, edit: Edit) -> Path:
    """A copy of the catalogue with one YAML file changed."""
    catalog = tmp / "catalog"
    shutil.copytree(CATALOG, catalog)
    data = yaml.safe_load((catalog / name).read_text())
    edit(data)
    (catalog / name).write_text(yaml.safe_dump(data, sort_keys=False))
    return catalog


FACETS_FILE = "minetl/rebuild/facets.yaml"


def test_the_repository_catalogue_loads() -> None:
    found = definitions(CATALOG)
    specs = (STATEMENT, SITE, *(entry.spec for entry in derived.REGISTRY))
    assert found is not None and set(found[0]) == {o.name for spec in specs for o in spec.outputs}


def _no_summary(d: dict[str, Any]) -> None:
    del d["facets"]["site"]["summary"]


def _camel_case(d: dict[str, Any]) -> None:
    d["properties"]["siteName"] = {"summary": "x"}


def _no_unit(d: dict[str, Any]) -> None:
    del d["properties"]["distance_m"]["unit"]


def _unquoted_value(d: dict[str, Any]) -> None:
    d["properties"]["basis"]["values"] = ["key", False]


def _unquoted_country(d: dict[str, Any]) -> None:
    d[SOURCE]["country"] = False  # what YAML reads an unquoted NO as


def _undefined_column(d: dict[str, Any]) -> None:
    del d["properties"]["basis"]


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (_no_summary, "facet site has no summary"),
        (_camel_case, "siteName.*snake case"),
        (_no_unit, "property distance_m has no unit"),
        (_unquoted_value, "quote them"),
    ],
)
def test_a_catalogue_that_breaks_a_rule_does_not_load(tmp_path: Path, edit: Edit, message: str) -> None:
    with pytest.raises(CatalogueError, match=message):
        definitions(_edited(tmp_path, FACETS_FILE, edit))


@pytest.mark.parametrize(
    ("name", "edit", "message"),
    [
        ("sources/au.yaml", _unquoted_country, "country is False.*quote it"),
        (FACETS_FILE, _undefined_column, "property basis of facet .* has no definition"),
    ],
)
def test_nothing_is_published_from_a_catalogue_that_does_not_load(
    tmp_path: Path, name: str, edit: Edit, message: str
) -> None:
    _run(tmp_path)
    repo = _repo(tmp_path)
    with pytest.raises(RefusedError, match=message):
        publish_facets(tmp_path / "store", _edited(tmp_path, name, edit), repo)
    assert repo.head() is None


def test_a_catalogue_with_no_facets_file_publishes_nothing_and_names_the_file(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    (catalog / FACETS_FILE).unlink()
    _run(tmp_path, catalog=catalog)
    repo = _repo(tmp_path)
    with pytest.raises(RefusedError, match=re.escape(FACETS_FILE)):
        publish_facets(tmp_path / "store", catalog, repo)
    assert repo.head() is None


# -- the `run` facet

RUN_FILE = facet_path("run", "all", 0)


def _published(world: World) -> list[dict[str, Any]]:
    return pq.read_table(world.facets_repo.fetch(RUN_FILE, world.tmp / "got")).to_pylist()


def test_run_rows_alone_make_no_commit_and_go_out_with_the_next_change(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    head, first = world.facets_repo.head(), _published(world)
    assert first and {r["source"] for r in first} <= {r.source for r in recorded(world.root)}
    later = AT + timedelta(days=31)
    assert world.run(at=later) == 0  # asked again, nothing new: the history grew
    assert len(recorded(world.root)) > len(first) and world.facets_repo.head() == head
    shutil.rmtree(world.work)  # the engine's state is lost: the published rows are kept, not made again
    assert world.run(at=later) == 0
    assert world.facets_repo.head() == head and _published(world) == first

    layer = world.publishers.layer
    layer.features[0]["attributes"]["occur_name"] = "Renamed"
    layer.layer = {**layer.layer, "editingInfo": {"lastEditDate": 1_760_000_000_000}}
    assert world.run(at=later + timedelta(days=31)) == 0
    assert world.facets_repo.head() != head
    assert max(r["ended_at"] for r in _published(world)) >= later
    schema = pq.read_schema(world.facets_repo.fetch(RUN_FILE, world.tmp / "schema"))
    assert "run" not in schema.names and schema.field("run_id").type == pa.string()
    assert {schema.field(n).type for n in ("started_at", "ended_at")} == {pa.timestamp("us", tz="UTC")}
    card = world.facets_repo.read(facet_card_path("run")).decode()
    assert "Rows of the source `site` are the facets stage" in card


@pytest.mark.parametrize(
    ("filled", "total", "said"),
    [(0, 0, "0%"), (0, 999, "0%"), (1, 999, "<1%"), (500, 1000, "50%"), (998, 999, ">99%"), (999, 999, "100%")],
)
def test_a_share_is_all_or_none_only_when_it_is_so(filled: int, total: int, said: str) -> None:
    assert card_page.share(filled, total) == said


def test_every_card_of_both_datasets_has_the_one_layout(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    order = ["At a glance", "Columns", "Reading it", "Citation"]
    for repo in (world.source_repo, world.facets_repo):
        cards = [p for p in repo.tree() if p.startswith("cards/")]
        assert cards
        for path in cards:
            text = repo.read(path).decode()
            front = yaml.safe_load(text.split("---\n")[1])
            assert {"pretty_name", "license", "license_name", "tags"} <= set(front), path
            headings = [line[3:] for line in text.splitlines() if line.startswith("## ")]
            assert [h for h in headings if h in order] == [h for h in order if h in headings], path
            assert headings[0] == "At a glance" and headings[-1] == "Citation", path
            assert "safe, open or enterable" in text and "| Layer | " in text, path
    for facet in {p.split("/")[1] for p in world.facets_repo.tree() if p.startswith("facets/")}:
        assert "## Columns" in world.facets_repo.read(facet_card_path(facet)).decode(), facet
    raw = world.source_repo.read(source_card_path(GOOD)).decode()
    assert "drksci/minetl-facets" in raw
    there = {p for p in world.source_repo.tree() if p.startswith("cards/")}
    assert there, "sent before the facets of the same run, whose cards link to them"
    for path in (p for p in world.facets_repo.tree() if p.startswith("cards/sources/")):
        is_linked = f"minetl-source/blob/main/{path}" in world.facets_repo.read(path).decode()
        assert is_linked == (path in there), f"{path}: a link to a card leads to one, and one that is there is linked"


def _row(source: str, days_ago: int, status: str = "ok", **more: Any) -> RunRow:
    at = (AT - timedelta(days=days_ago)).isoformat()
    return RunRow(source, "urn:minetl:run:run/test", more.pop("kind", "run"), at, at, status, **more)


def _card_of(tmp: Path, rows: Sequence[RunRow]) -> tuple[str, FilePublisher]:
    for row in rows:
        record(tmp / "store", row)
    _run(tmp)
    repo = _repo(tmp)
    publish_facets(tmp / "store", CATALOG, repo)
    return repo.read(source_card_path(SOURCE)).decode(), repo


FAILED = {"status": "failed", "error_class": "transient"}


def test_a_source_card_shows_the_fetch_history_as_of_its_newest_row(tmp_path: Path) -> None:
    card, _ = _card_of(
        tmp_path,
        [_row(SOURCE, 40), _row(SOURCE, 2, **FAILED), _row(SOURCE, 1, **FAILED)],
    )
    words = history.WORDS["transient"]
    assert "## Fetch history, as of 2026-12-22" in card
    assert "| Last checked | 2026-12-22 |" in card
    assert "| Last successful update | 2026-11-13 |" in card
    assert "| State | failed |" in card
    assert f"| Latest error | {words} (2026-12-22) |" in card
    assert "| Succeeded in the 30 days to 2026-12-22 | 0 of 2 |" in card


def test_the_card_lines_follow_the_rows(tmp_path: Path) -> None:
    checked = {"kind": "check", "status": "held"}
    card, _ = _card_of(tmp_path, [_row(SOURCE, 3, "unchanged"), _row(SOURCE, 2), _row(SOURCE, 1, **checked)])
    assert "| State | held |" in card  # what a later step found stands over the fetch
    assert f"| Latest error | {history.HELD} (2026-12-22) |" in card
    assert "| Succeeded in the 30 days to 2026-12-22 | 2 of 2 |" in card


def test_the_published_history_carries_nothing_private(tmp_path: Path) -> None:
    secrets = ["/Users/someone/store", "host-01.local", "token=hunter2", "Traceback", "?apikey="]
    leaky = " ".join(secrets)
    url = {"value": f"https://example.org/x{leaky}", "state": leaky, "request": leaky}
    rows = [
        _row(SOURCE, 2, message=leaky, watermark=url, failed_units=(leaky,), **FAILED),
        _row(SOURCE, 1, status="failed", error_class=leaky, message=leaky),
    ]
    _, repo = _card_of(tmp_path, rows)
    out = _fetched(repo, tmp_path / "out")
    said = [p.read_text() for p in out.rglob("*") if p.suffix in (".md", ".json")]
    said += [repr(pq.read_table(p).to_pylist()) for p in out.rglob("*.parquet")]
    assert not [s for s in secrets if any(s in text for text in said)]
    published = pq.read_table(out / RUN_FILE).to_pylist()
    assert [r["message"] for r in published] == [history.WORDS["transient"], None]
    assert {r["licence"] for r in published} == {NOT_STATED_LICENCE}


def test_the_run_history_is_the_last_declared_producer() -> None:
    """A facet declared after it would not be in this run's hash, and its change would go out without the rows."""
    assert derived.REGISTRY[-1].spec is history.RUN


class _Asked:
    def __init__(self) -> None:
        self.facets: list[str] = []

    async def history(self) -> list[RunRow]:
        return [_row(SOURCE, 1)]

    async def facet(self, name: str) -> dict[str, list[str]]:
        self.facets.append(name)
        return {}


def test_the_history_step_is_keyed_by_every_other_declared_facet(monkeypatch: pytest.MonkeyPatch) -> None:
    _declare(monkeypatch, _declared("added"), derived.REGISTRY[-1])
    asked: Any = _Asked()
    asyncio.run(history.run_steps(asked))
    others = {o.name for spec in (STATEMENT, SITE, _declared("added").spec) for o in spec.outputs}
    assert set(asked.facets) == others


# -- citations and derived facets


def test_each_dataset_and_source_card_gives_its_citation(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    for repo, path, what in (
        (world.facets_repo, "README.md", "dataset:drksci/minetl-facets"),
        (world.source_repo, "README.md", "dataset:drksci/minetl-source"),
        (world.facets_repo, source_card_path(GOOD), f"source:{GOOD}"),
        (world.source_repo, source_card_path(GOOD), f"source:{GOOD}"),
    ):
        card = repo.read(path).decode()
        assert f"`urn:minetl:{what}@<commit>`" in card
        assert f"https://huggingface.co/datasets/{repo.repo_id}/commits/main" in card


def test_publishing_ten_times_the_parts_holds_one_part_of_text(tmp_path: Path) -> None:
    rows = [
        {"document_id": f"d{n}", "title": None if n % 4 == 0 else "Report", "text": f"{n} " + "ore " * 5000}
        for n in range(200)
    ]
    table, content = stamp(
        pa.Table.from_pylist(rows, schema=DOCUMENT_SCHEMA),
        READ_TEXT.outputs[0],
        producer=READ_TEXT.id,
        producer_version=READ_TEXT.version,
        input_hash="0" * 64,
        source=SOURCE,
        licence="CC-BY-4.0",
    )
    data = parquet_bytes(table, {META_CONTENT: content})

    def publish(parts: int) -> int:
        """The most Arrow memory publishing held, with `document` in so many parts."""
        tmp = tmp_path / str(parts)
        _run(tmp)
        for n in range(parts):
            path = tmp / "store" / facet_path("document", SOURCE, n)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        repo, usual = _repo(tmp), pa.default_memory_pool()
        pool = pa.proxy_memory_pool(usual)
        pa.set_memory_pool(pool)
        try:
            publish_facets(tmp / "store", CATALOG, repo)
        finally:
            pa.set_memory_pool(usual)
        stats = pq.read_table(_fetched(repo, tmp / "out") / facet_path("catalog_stat", "all", 0)).to_pylist()
        filled = {s["property"]: s["filled_count"] for s in stats if s["subject"] == "document"}
        assert (filled["text"], filled["title"], filled["report_number"]) == (200 * parts, 150 * parts, 0)
        return int(cast("int", pool.max_memory()))

    one, ten = publish(1), publish(10)
    assert one > 200 * 20_000, "the text was counted"
    assert ten < 1.2 * one, f"{one:,} bytes for one part, {ten:,} for ten"


def test_derived_facets_say_how_they_are_partitioned_and_what_they_draw_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _described(tmp_path, "tally", "split")
    _declare(monkeypatch, _declared("tally"), _declared("split", partitions=(SOURCE,)))
    _run(tmp_path, catalog=catalog)
    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", catalog, repo)
    out = _fetched(repo, tmp_path / "out")
    found = {f["id"]: f for f in pq.read_table(out / facet_path("catalog_facet", "all", 0)).to_pylist()}
    assert (found["split"]["partitioned_by"], found["tally"]["partitioned_by"]) == ("source", "all")
    split = (out / facet_card_path("split")).read_text()
    [line] = [line for line in split.splitlines() if line.startswith(f"| [`{SOURCE}`](../sources/{SOURCE}.md) |")]
    assert "CC-BY-4.0" in line and line.endswith("| 1 |")
    tally = (out / facet_card_path("tally")).read_text()
    assert "## Sources" in tally and "| Licence | Rows |" in tally
    for facet in ("site_conflict", "site_alias"):  # one with no rows draws on nothing
        has_rows = pq.read_table(out / facet_path(facet, "all", 0)).num_rows > 0
        assert ("## Sources" in (out / facet_card_path(facet)).read_text()) == has_rows, facet
