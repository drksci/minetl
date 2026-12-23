"""`site_profile` against the published table of the frozen edition (slow; needs the baseline folder).

As `test_side_by_side.py`: `MINETL_BASELINE` names the frozen stores, from which `run` builds `statement`, `site`,
`site_member` and, through the registry, `site_profile`. `MINETL_BASELINE_PROFILE` is the edition's own
`derive/site-profile` file, checked here against
the sha256 the edition's manifest gives it.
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
from minetl.harness.baseline import differences, import_tables, seed_previous
from minetl.landing.raw import StoreRaw
from minetl.producers.profile import SITE_PROFILE, profile_spec
from minetl.runner.run import run
from minetl.store.files import FsFiles

pytestmark = pytest.mark.slow
BASELINE = os.environ.get("MINETL_BASELINE")
PUBLISHED = os.environ.get("MINETL_BASELINE_PROFILE")
CATALOG = Path(__file__).resolve().parents[3] / "catalog"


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
    new = pq.read_table(out / "store" / facet_path("site_profile", "all", 0))
    was = pq.read_table(published).select(list(profile_spec(CATALOG).outputs.columns))
    print(f"rows new={new.num_rows} old={was.num_rows}")
    assert differences(new, was, output, key=["site_id"]) == []
