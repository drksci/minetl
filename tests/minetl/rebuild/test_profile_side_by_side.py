"""`site_profile` against the published table of the frozen edition (slow; needs the baseline folder).

As `test_side_by_side.py`: `MINETL_BASELINE` names the frozen stores, from which `run` builds `statement`, `site`,
`site_member` and, through the registry, `site_profile`. `MINETL_BASELINE_PROFILE` is the edition's own
`derive/site-profile` file, checked here against
the sha256 the edition's manifest gives it.

The rebuilt `site` and `site_member` are not the edition's registry files: they equal the frozen registry rebuilt from
statements named by record, so some records sit on another site. So there are two comparisons:

1. The rule, fed the edition's own `registry/sites` and `registry/site_members` with the statements and resources
   `run` built, gives the published table on every published column.
2. `run`'s own `site_profile`, fed the rebuilt sites, has the published sites and rows and differs in `alt_names`
   only, and only on a site whose members or name differ between the two registries.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc  # pyright: ignore[reportMissingTypeStubs]
import pyarrow.parquet as pq
import pytest

from minetl.contracts import facet_path, facet_prefix, table_path
from minetl.harness.baseline import differences, import_tables, seed_previous
from minetl.landing.raw import StoreRaw
from minetl.producers.profile import (
    RESOURCES,
    RESOURCES_SOURCE,
    SITE_PROFILE,
    profile_spec,
    rule_reads,
    site_profile_rows,
)
from minetl.runner.catalogue import Catalogue
from minetl.runner.run import run
from minetl.store.files import FsFiles

pytestmark = pytest.mark.slow
BASELINE = os.environ.get("MINETL_BASELINE")
PUBLISHED = os.environ.get("MINETL_BASELINE_PROFILE")
CATALOG = Path(__file__).resolve().parents[3] / "catalog"


def _read(paths: list[Path], columns: list[str]) -> pa.Table:
    assert paths, "nothing was built to read"
    return pa.concat_tables([pq.read_table(p, columns=columns).replace_schema_metadata(None) for p in sorted(paths)])


def _facet(store: Path, facet: str, columns: list[str]) -> pa.Table:
    return _read(list((store / facet_prefix(facet)).glob("*/*.parquet")), columns)


def _rule_on(store: Path, sites: pa.Table, members: pa.Table) -> pa.Table:
    """The rule on a registry of our choosing, with the statements and the resources table `run` built."""
    attributes, columns, key_column = rule_reads(CATALOG)
    wanted = pa.array(attributes, pa.string())
    statements: list[pa.Table] = []
    used: list[str] = []
    for partition in sorted(p for p in (store / facet_prefix("statement")).iterdir() if p.is_dir()):
        part = _read(list(partition.glob("*.parquet")), columns)
        statements.append(part.filter(pc.is_in(part["attribute"], value_set=wanted)))
        used.append(partition.name)
    resources = (store / table_path(RESOURCES_SOURCE, RESOURCES, 0)).parent
    catalogue = Catalogue(CATALOG)
    return site_profile_rows(
        # the edition's sites state no licence, and `licence` is not among the published columns compared
        sites.append_column("licence", pa.nulls(sites.num_rows, pa.string())),
        members,
        statements,
        _read(list(resources.glob("*.parquet")), [key_column]),
        catalog=CATALOG,
        licences={s: catalogue.source(s).licence for s in (*used, RESOURCES_SOURCE)},
    )["site_profile"]


def _registry(sites: pa.Table, members: pa.Table) -> tuple[dict[str, str | None], dict[str, set[tuple[str, str]]]]:
    """Each site's name, and its members as (namespace, key)."""
    names = dict(zip(sites["site_id"].to_pylist(), sites["name"].to_pylist(), strict=True))
    held: dict[str, set[tuple[str, str]]] = {}
    for site_id, namespace, key in zip(*(members[c].to_pylist() for c in ("site_id", "namespace", "key")), strict=True):
        held.setdefault(site_id, set()).add((namespace, key))
    return names, held


@pytest.mark.skipif(not (BASELINE and PUBLISHED), reason="MINETL_BASELINE or MINETL_BASELINE_PROFILE is not set")
def test_site_profile_gives_the_rows_of_the_frozen_edition(tmp_path: Path) -> None:
    root = Path(BASELINE or "")
    old, previous = root / "edition-13", root / "edition-12"
    published = Path(PUBLISHED or "")
    manifest = json.loads((old / "edition.json").read_text())
    listed = next(f for f in manifest["files"] if f["path"] == "facets/derive/site-profile/part-00000.parquet")
    assert hashlib.sha256(published.read_bytes()).hexdigest() == listed["sha256"]

    record = json.loads(max(old.glob("ingest-*.json")).read_text())
    sources = [s for s in record["sources"] if (old / "harmonised" / s).is_dir()]
    out = Path(os.environ.get("MINETL_BASELINE_OUT") or tmp_path)
    store = FsFiles(f"file://{out / 'store'}")

    async def build() -> None:
        for source in sources:
            assert await import_tables(store, old, source)
        await seed_previous(store, previous / "sites.parquet", previous / "aliases.parquet")
        done = await run(store, StoreRaw(store), out / "work", CATALOG, sources, log=print)
        assert done.error is None, done.error

    asyncio.run(build())

    output = SITE_PROFILE.output("site_profile")
    was = pq.read_table(published).select(list(profile_spec(CATALOG).outputs.columns))
    member_columns = ["site_id", "namespace", "key"]
    old_sites = pq.read_table(old / "registry" / "sites.parquet", columns=["site_id", "name"])
    old_members = pq.read_table(old / "registry" / "site_members.parquet", columns=member_columns)

    ruled = _rule_on(out / "store", old_sites, old_members)
    found = differences(ruled, was, output, key=["site_id"])
    print(f"edition's registry: rows new={ruled.num_rows} old={was.num_rows} differences={found}")
    assert found == []
    print("edition's registry: differing cells=0")

    new = pq.read_table(out / "store" / facet_path("site_profile", "all", 0))
    found = differences(new, was, output, key=["site_id"])
    print(f"rebuilt registry: rows new={new.num_rows} old={was.num_rows} differences={found}")
    # site ids, row count, repeated ids and every other column are all named by `differences`
    assert set(found) <= {"column alt_names differs"}
    now_rows, was_rows = new.sort_by("site_id"), was.sort_by("site_id")
    cells = zip(
        was_rows["site_id"].to_pylist(),
        now_rows["alt_names"].to_pylist(),
        was_rows["alt_names"].to_pylist(),
        strict=True,
    )
    differing = [site_id for site_id, now, before in cells if now != before]
    print(f"rebuilt registry: differing cells={len(differing)}")

    rebuilt_sites = _facet(out / "store", "site", ["id", "name"]).rename_columns(["site_id", "name"])
    names, members = _registry(rebuilt_sites, _facet(out / "store", "site_member", member_columns))
    old_names, old_held = _registry(old_sites, old_members)
    unexplained = [s for s in differing if members.get(s) == old_held.get(s) and names.get(s) == old_names.get(s)]
    assert len(unexplained) == 0, f"{len(unexplained)} sites differ in alt_names with the same members and name"
