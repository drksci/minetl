"""What the live pipeline reads of the catalogue is as it was when the rebuild began (D172): `live_entries.json` holds
each entry's hash, which decides whether the pipeline asks its publisher again, and the hash of the requests the rebuild
sends for it. A changed hash here is a source fetched again. The file goes at the cutover."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from minetl.landing.connector import _request_hash  # pyright: ignore[reportPrivateUsage]
from minetl.runner import report_files
from minetl.runner.catalogue import Catalogue, document

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
LIVE: dict[str, dict[str, Any]] = json.loads(Path(__file__).with_name("live_entries.json").read_text())


def test_no_entry_of_the_live_pipeline_has_changed() -> None:
    assert report_files.CkanFilesConnector  # the runner registers a kind of its own
    catalogue = Catalogue(CATALOG)
    now = {source: catalogue.source(source).entry for source in LIVE}
    assert {s: e.entry_sha256 for s, e in now.items()} == {s: held["entry"] for s, held in LIVE.items()}
    assert {s: _request_hash(e.spec, None) for s, e in now.items()} == {s: held["request"] for s, held in LIVE.items()}


def test_the_file_names_every_entry_the_live_pipeline_reads() -> None:
    published = set[str](document(CATALOG / "minetl" / "publish.yaml")["sources"])
    assert published <= set(LIVE)
    captured = {
        source
        for path in (CATALOG / "sources").glob("*.yaml")
        for source, entry in cast("dict[str, dict[str, Any]]", document(path) or {}).items()
        if entry["kind"] in ("arcgis_image", "cog_grid")
    }
    assert captured <= set(LIVE)
