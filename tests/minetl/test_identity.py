"""Cross-layer identity: a site held by two layers is one site; keys another source holds are listed, never merged."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from minetl.core.arrow import parquet_bytes
from minetl.core.errors import ChangedShapeError
from minetl.jobs.identity import run_identity
from minetl.registry.identity import shared_keys, site_identity
from minetl.sources.catalogue import load_entry


def table(rows: list[tuple[int, str]], key: str = "site_no") -> pa.Table:
    return pa.Table.from_pydict({"objectid": [r[0] for r in rows], key: [r[1] for r in rows]})


LAYERS = {"101": table([(10, "37923"), (11, "4")]), "2": table([(1, "5"), (3, "37923")])}


def test_a_site_in_two_layers_is_one_site_kept_from_the_first_layer_then_object_id() -> None:
    sites = {r["key"]: r for r in site_identity(LAYERS).to_pylist()}
    assert len(sites) == 3 and sum(r["records"] for r in sites.values()) == 4
    both = sites["37923"]
    assert (both["kept_layer"], both["kept_objectid"], both["layers"]) == ("2", 3, ["2", "101"])


def test_keys_normalise_so_a_padded_number_is_the_same_site() -> None:
    sites = site_identity({"a": table([(1, "036271")]), "b": table([(2, "36271")])})
    assert sites.num_rows == 1 and sites["records"].to_pylist() == [2]


def test_a_shared_key_is_listed_with_where_it_is_held_and_nothing_is_merged() -> None:
    other = {"Location": table([(7, "000004"), (8, "99")], key="SITE_NO")}
    links = shared_keys("a", LAYERS, {"b": other}, peer_columns={"b": "SITE_NO"}).to_pylist()
    assert [(r["key"], r["layer"], r["other_source_id"], r["other_layer"]) for r in links] == [
        ("4", "101", "b", "Location")
    ]
    assert shared_keys("a", LAYERS, {"b": {"x": table([(1, "1000")])}}).num_rows == 0


def _world(tmp: Path, identity: str) -> tuple[Path, Path]:
    catalog, out = tmp / "catalog", tmp / "out"
    (catalog / "sources").mkdir(parents=True)
    (catalog / "sources" / "au.yaml").write_text(
        "au_x_multi:\n  kind: arcgis\n  url: https://example.test/MapServer\n  country: AU\n  native_id: site_no\n"
        f"{identity}"
        "au_x_peer:\n  kind: arcgis\n  url: https://example.test/MapServer/1\n  country: AU\n  native_id: site_no\n"
    )
    for source, layers in (("au_x_multi", LAYERS), ("au_x_peer", {"data": table([(1, "5"), (2, "6")])})):
        folder = out / "source" / source
        folder.mkdir(parents=True)
        for name, t in layers.items():
            (folder / f"{name}.parquet").write_bytes(parquet_bytes(t, {"minetl.source_id": source}))
    return catalog, out


def test_the_job_reads_its_rules_from_the_entry_and_writes_the_same_bytes_twice(tmp_path: Path) -> None:
    rules = "  identity:\n    key: site_no\n    compare_with: [{source: au_x_peer}, {source: au_x_absent}]\n"
    catalog, out = _world(tmp_path, rules)
    report = run_identity(out, catalog, "au_x_multi")
    assert (report["records"], report["sites"], report["sites_in_more_than_one_layer"]) == (4, 3, 1)
    assert report["shared_keys_by_source"] == {"au_x_peer": 1} and report["compared_with"] == ["au_x_peer"]
    sites = out / "identity" / "au_x_multi" / "sites.parquet"
    first = sites.read_bytes()
    run_identity(out, catalog, "au_x_multi")
    assert sites.read_bytes() == first
    assert pq.read_table(sites).num_rows == 3  # pyright: ignore[reportUnknownMemberType]


def test_a_source_without_identity_rules_is_refused_not_defaulted(tmp_path: Path) -> None:
    catalog, out = _world(tmp_path, "")
    assert load_entry(catalog, "au_x_multi").identity is None
    with pytest.raises(ChangedShapeError):
        run_identity(out, catalog, "au_x_multi")
