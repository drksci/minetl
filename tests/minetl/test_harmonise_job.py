"""The harmonise job end to end on tiny inputs, with real CocoIndex state in a temporary directory."""

# pyright: basic
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from harmonise_fixtures import CATALOG, database_mapping, database_table, location_row, service_row, service_table

from minetl.core.status import Outcome
from minetl.jobs.harmonise import retrieval_time, run_harmonise, table_names
from minetl.sources.catalogue import load_entry

SERVICE, DATABASE = "au_qld_minocc", "au_qld_minocc_db"
TABLES = ("Location", "Workings", "Text", "Biblio", "Company reports")
FETCHED = "2026-12-21T09:00:00+00:00"


def catalog(tmp: Path) -> Path:
    """The real ontology and crosswalks, the real service mapping, and the database mapping cut down to five tables."""
    root = tmp / "catalog"
    shutil.copytree(CATALOG / "ontology", root / "ontology")
    shutil.copytree(CATALOG / "crosswalks", root / "crosswalks")
    (root / "mappings").mkdir()
    shutil.copy(CATALOG / "mappings" / "au_qld_minocc.yaml", root / "mappings")
    (root / "mappings" / "au_qld_minocc_db.yaml").write_text(yaml.safe_dump(database_mapping(TABLES)))
    (root / "sources").mkdir()
    (root / "sources" / "au.yaml").write_text(
        f"{SERVICE}:\n  kind: arcgis\n  url: http://x\n  country: AU\n  native_id: site_no\n  priority: 20\n"
        f"{DATABASE}:\n  kind: file\n  url: http://y\n  country: AU\n  native_id: SITE_NO\n  priority: 22\n"
    )
    return root


class World:
    def __init__(self, tmp: Path) -> None:
        self.cat = catalog(tmp)
        self.out = tmp / "out"
        self.mapping = database_mapping(TABLES)
        self.write_service([service_row(1), service_row(2)])
        self.write_database([location_row(1), location_row(3)])

    def write_service(self, rows: list[dict[str, Any]]) -> None:
        path = self.out / "source" / SERVICE / "data.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(service_table(rows), path)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        self.record(
            f"extract-{sha[:8]}", {"statuses": [{"source_id": SERVICE, "content_sha256": sha, "attempted_at": FETCHED}]}
        )

    def write_database(self, location: list[dict[str, Any]], **others: list[dict[str, Any]]) -> None:
        folder = self.out / "source" / DATABASE
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        tables = []
        for name in TABLES:
            rows = location if name == "Location" else others.get(name.replace(" ", "_"), [])
            table = database_table(self.mapping, name, rows)
            table = table.replace_schema_metadata({"access_table": name})
            file = f"{name.lower().replace(' ', '_')}.parquet"
            pq.write_table(table, folder / file)
            tables.append({"file": file, "sha256": hashlib.sha256((folder / file).read_bytes()).hexdigest()})
        self.record(
            f"access-{tables[0]['sha256'][:8]}",
            {"source_id": DATABASE, "outcome": "ok", "started_at": FETCHED, "tables": tables},
        )

    def record(self, name: str, body: dict[str, Any]) -> None:
        (self.out / "runs").mkdir(exist_ok=True)
        (self.out / "runs" / f"{name}.json").write_text(json.dumps(body))

    def run(self, **kw: Any):
        return run_harmonise(
            out_dir=self.out,
            catalog_dir=self.cat,
            source_ids=[SERVICE, DATABASE],
            now=lambda: datetime(2026, 12, 22, tzinfo=UTC),
            **kw,
        )

    def file(self, rel: str) -> Path:
        return self.out / rel

    def sha(self, rel: str) -> str:
        return hashlib.sha256(self.file(rel).read_bytes()).hexdigest()

    def shas(self) -> dict[str, str]:
        names = [
            f"harmonised/{SERVICE}/statements.parquet",
            f"harmonised/{DATABASE}/statements.parquet",
            "registry/sites.parquet",
            "registry/conflicts.parquet",
            "ids/aliases.parquet",
        ]
        return {n: self.sha(n) for n in names}


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def test_first_run_writes_the_five_outputs_and_one_record_per_site(world: World) -> None:
    result = world.run()
    assert result.outcome is Outcome.OK, (result.error, [f.message for f in result.findings if f.level.value == "fail"])
    sites = pq.read_table(world.file("registry/sites.parquet"))
    assert sorted(map(str, sites["site_key"].to_pylist())) == ["1", "2", "3"]
    assert result.report["registry"]["records_by_source"] == {SERVICE: 2, DATABASE: 2}
    members = pq.read_table(world.file("registry/site_members.parquet"))
    assert sorted(members["basis"].to_pylist()) == ["anchor", "anchor", "anchor", "key"]
    assert pq.read_table(world.file("registry/conflicts.parquet")).num_rows == 0
    assert world.file("ids/aliases.parquet").is_file()
    cov = json.loads(world.file(f"harmonised/{DATABASE}/coverage.json").read_text())
    assert sorted(t["table"] for t in cov["tables"]) == sorted(TABLES)
    statements = pq.read_table(world.file(f"harmonised/{SERVICE}/statements.parquet"))
    assert set(statements["retrieved_at"].to_pylist()) == {datetime.fromisoformat(FETCHED)}  # from the run record


def test_second_run_with_nothing_changed_gives_the_same_bytes(world: World) -> None:
    world.run()
    before = world.shas()
    again = world.run()
    assert again.outcome is Outcome.OK
    assert world.shas() == before


def test_cold_rebuild_gives_the_same_bytes(world: World, tmp_path: Path) -> None:
    world.run()
    shutil.rmtree(world.out / "state")
    shutil.rmtree(world.out / "_cache")
    before = world.shas()
    assert world.run().outcome is Outcome.OK
    assert world.shas() == before


def test_a_changed_service_changes_only_what_depends_on_it(world: World) -> None:
    world.run()
    before = world.shas()
    world.write_service([service_row(1, occur_name="RENAMED"), service_row(2)])
    assert world.run().outcome is Outcome.OK
    after = world.shas()
    assert after[f"harmonised/{DATABASE}/statements.parquet"] == before[f"harmonised/{DATABASE}/statements.parquet"]
    assert after[f"harmonised/{SERVICE}/statements.parquet"] != before[f"harmonised/{SERVICE}/statements.parquet"]
    assert pq.read_table(world.file("registry/conflicts.parquet"))["attribute"].to_pylist() == ["name"]


def test_a_failing_check_keeps_the_last_good_files_and_quarantines_the_candidate(world: World) -> None:
    world.run()
    before = world.shas()
    world.write_service(
        [service_row(1)]
    )  # site 2 leaves the service and is not in the database: an unaliased retirement
    result = world.run()
    assert result.outcome is Outcome.FAILED
    assert any(f.check.id == "harmonise/retirement-aliased" and f.level.value == "fail" for f in result.findings)
    assert world.shas() == before
    quarantine = list((world.out / "quarantine" / "harmonise").iterdir())
    assert len(quarantine) == 1 and (quarantine[0] / "report.json").is_file()


def test_retrieval_time_is_the_earliest_run_that_held_these_bytes(world: World) -> None:
    sha = hashlib.sha256((world.out / "source" / SERVICE / "data.parquet").read_bytes()).hexdigest()
    world.record(
        "extract-later",
        {"statuses": [{"source_id": SERVICE, "content_sha256": sha, "attempted_at": "2026-12-28T09:00:00+00:00"}]},
    )
    paths = [world.out / "source" / SERVICE / "data.parquet"]
    assert retrieval_time(world.out, SERVICE, paths) == datetime.fromisoformat(FETCHED)


def test_retrieval_time_of_bytes_no_run_record_names_is_an_error(world: World) -> None:
    pq.write_table(pa.Table.from_pydict({"site_no": [9]}), world.out / "source" / SERVICE / "data.parquet")
    with pytest.raises(Exception, match="no run record"):
        retrieval_time(world.out, SERVICE, [world.out / "source" / SERVICE / "data.parquet"])


def test_source_files_are_found_by_their_access_name_or_their_own(world: World) -> None:
    files = sorted((world.out / "source" / DATABASE).glob("*.parquet"))
    mapping = yaml.safe_load((world.cat / "mappings" / "au_qld_minocc_db.yaml").read_text())
    assert sorted(table_names(load_entry(world.cat, DATABASE), mapping, files)) == sorted(TABLES)
    service = yaml.safe_load((world.cat / "mappings" / "au_qld_minocc.yaml").read_text())
    data = [world.out / "source" / SERVICE / "data.parquet"]
    assert list(table_names(load_entry(world.cat, SERVICE), service, data)) == ["data"]
