"""The new path against a frozen edition of the old pipeline (slow; needs the baseline folder).

`MINETL_BASELINE` names a folder with `edition/` (the old store that built the edition: `source/`, `harmonised/`,
`registry/`, `ids/`, `runs/`) and `previous/` (`sites.parquet`, `aliases.parquet` of the edition before it).
The old edition named a statement by its row and the new path names it by its record, and the registry breaks ties by
that name. So the old statements are renamed first, and the registry's tables are compared with what the frozen
registry gives for them, not with the edition's own files.
`MINETL_BASELINE_SOURCES` limits the sources (comma separated); the registry is compared only when all are run.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from minetl.contracts import facet_path
from minetl.harness.baseline import differences, import_tables, seed_previous
from minetl.landing.raw import StoreRaw
from minetl.producers.site import SITE, register_source
from minetl.producers.statement import STATEMENT, with_record_ids
from minetl.registry.sites import build_registry
from minetl.runner.catalogue import Catalogue
from minetl.runner.run import run
from minetl.store.files import FsFiles

pytestmark = pytest.mark.slow
BASELINE = os.environ.get("MINETL_BASELINE")
CATALOG = Path(__file__).resolve().parents[3] / "catalog"


def _sources(old: Path) -> list[str]:
    record = max(old.glob("ingest-*.json"))
    return [s for s in json.loads(record.read_text())["sources"] if (old / "harmonised" / s).is_dir()]


@pytest.mark.skipif(not BASELINE, reason="MINETL_BASELINE is not set")
def test_the_new_path_gives_the_rows_of_the_frozen_edition(tmp_path: Path) -> None:
    root = Path(BASELINE or "")
    old, previous = root / "edition-13", root / "edition-12"
    every = _sources(old)
    chosen = [s for s in os.environ.get("MINETL_BASELINE_SOURCES", "").split(",") if s] or every
    out = Path(os.environ.get("MINETL_BASELINE_OUT") or tmp_path)
    store = FsFiles(f"file://{out / 'store'}")

    async def go() -> list[str]:
        for source in chosen:
            assert await import_tables(store, old, source)
        await seed_previous(store, previous / "sites.parquet", previous / "aliases.parquet")
        first = await run(store, StoreRaw(store), out / "work", CATALOG, chosen, log=print)
        assert first.error is None, first.error
        problems: list[str] = []
        renamed: list[pa.Table] = []
        for source in chosen:
            new = pq.read_table(out / "store" / facet_path("statement", 1, source, 0))
            was = with_record_ids(pq.read_table(old / "harmonised" / source / "statements.parquet"))
            renamed.append(was)
            problems += [
                f"statement {source}: {d}"
                for d in differences(new, was, STATEMENT.output("statement"), key=["statement_id"])
            ]
        if chosen == every:
            plans = [Catalogue(CATALOG).source(s) for s in chosen]
            frozen = build_registry(
                pa.concat_tables([t.replace_schema_metadata(None) for t in renamed]),
                [register_source(p.entry, p.mapping) for p in plans],
                previous_sites=pq.read_table(previous / "sites.parquet"),
                previous_aliases=pq.read_table(previous / "aliases.parquet"),
            )
            for facet, was, key in (
                ("site", frozen.sites, ["site_id"]),
                ("site_member", frozen.members, ["member_uid", "source_id"]),
                ("site_conflict", frozen.conflicts, ["site_id", "attribute"]),
                ("site_alias", frozen.aliases, ["alias_id"]),
            ):
                new = pq.read_table(out / "store" / facet_path(facet, 1, "all", 0))
                problems += [f"{facet}: {d}" for d in differences(new, was, SITE.output(facet), key=key)]
        second = await run(store, StoreRaw(store), out / "work", CATALOG, chosen, log=print)
        if second.calls or second.written:
            problems.append(f"a second run was not a no-op: calls={second.calls} written={second.written}")
        return problems

    assert asyncio.run(go()) == []
