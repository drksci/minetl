"""Each table the app reads against the published one of the frozen edition (slow; needs the baseline folder).

As `test_profile_side_by_side.py`: `MINETL_BASELINE` names the frozen stores, from whose tables `run` builds the sites
and then the declared producers. The expected file is the edition's own, under `edition-13/derived/`, checked against
the sha256 the edition's manifest gives it. A new table is one entry of `TABLES`.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from minetl.contracts import facet_path
from minetl.facets.spec import load_facets
from minetl.harness.baseline import differences, import_tables, seed_previous
from minetl.landing.raw import StoreRaw
from minetl.runner import derived
from minetl.runner.run import run
from minetl.store.files import FsFiles

pytestmark = pytest.mark.slow
BASELINE = os.environ.get("MINETL_BASELINE")
CATALOG = Path(__file__).resolve().parents[3] / "catalog"
TABLES = ("geo/vocabulary", "geo/site_neighbours")


def _sources_read(facet_id: str) -> set[str]:
    """The sources a rule file reads, itself or through the facets it depends on."""
    specs = load_facets(CATALOG / "minetl" / "facets")
    todo, out = [facet_id], set[str]()
    while todo:
        spec = specs[todo.pop()]
        out |= {b.source for b in spec.inputs if b.source}
        todo += [b.facet for b in spec.inputs if b.facet]
    return out


@pytest.mark.skipif(not BASELINE, reason="MINETL_BASELINE is not set")
@pytest.mark.parametrize("facet_id", TABLES)
def test_a_table_has_the_rows_of_the_frozen_edition(tmp_path: Path, facet_id: str) -> None:
    root = Path(BASELINE or "")
    old, previous = root / "edition-13", root / "edition-12"
    spec = load_facets(CATALOG / "minetl" / "facets")[facet_id]
    listed = f"facets/{spec.group}/{spec.id.replace('_', '-')}/part-00000.parquet"
    published = old / "derived" / listed
    manifest = json.loads((old / "edition.json").read_text())
    expected = next(f for f in manifest["files"] if f["path"] == listed)["sha256"]
    assert hashlib.sha256(published.read_bytes()).hexdigest() == expected

    output = next(o for entry in derived.REGISTRY for o in entry.spec.outputs if o.name == spec.id)
    record = json.loads(max(old.glob("ingest-*.json")).read_text())
    sources = [s for s in record["sources"] if (old / "harmonised" / s).is_dir()]
    out = Path(os.environ.get("MINETL_BASELINE_OUT") or tmp_path)
    store = FsFiles(f"file://{out / 'store'}")

    async def build() -> None:
        for source in sources:
            assert await import_tables(store, old, source)
        for source in _sources_read(facet_id) - set(sources):
            assert await import_tables(store, old, source)
        await seed_previous(store, previous / "sites.parquet", previous / "aliases.parquet")
        done = await run(store, StoreRaw(store), out / "work", CATALOG, sources, log=print)
        assert done.error is None, done.error

    asyncio.run(build())

    new = pq.read_table(out / "store" / facet_path(spec.id, "all", 0))
    was = pq.read_table(published).select(list(spec.outputs.columns))
    print(f"rows new={new.num_rows} old={was.num_rows}")
    assert differences(new, was, output, key=list(spec.outputs.key)) == []
