"""The real catalogue entry for au_qld_minocc loads, and what extraction reads from it is what the design says."""

from __future__ import annotations

from pathlib import Path

import pytest

from minetl.core.errors import ChangedShapeError
from minetl.sources.catalogue import country_bbox, load_entry

CATALOG = Path(__file__).resolve().parents[2] / "catalog"


def test_the_minocc_entry_loads_with_a_stable_hash() -> None:
    entry = load_entry(CATALOG, "au_qld_minocc")
    assert (entry.kind, entry.options, entry.cadence) == ("arcgis", {"page_size": 2000}, "weekly")
    assert entry.url.endswith("/MapServer/12") and entry.native_id == "site_no"
    assert load_entry(CATALOG, "au_qld_minocc").entry_sha256 == entry.entry_sha256 != ""


def test_a_missing_entry_is_an_error() -> None:
    with pytest.raises(ChangedShapeError):
        load_entry(CATALOG, "au_qld_nothing")


def test_the_country_box_is_read() -> None:
    assert country_bbox(CATALOG, "AU") == (96.0, -55.0, 168.0, -8.0)
    assert country_bbox(CATALOG, "ZZ") is None


def test_the_coal_and_miningresources_entries_split_one_service_without_overlap() -> None:
    coal, rest = load_entry(CATALOG, "au_qld_coal"), load_entry(CATALOG, "au_qld_miningresources")
    assert (coal.kind, rest.kind) == ("arcgis", "arcgis") and coal.url == rest.url
    held = [set(e.options["layers"]) for e in (coal, rest)]
    assert held[0] == {"2", "101", "102", "103", "104", "105"} and not held[0] & held[1]
    assert "12" not in held[0] | held[1], "layer 12 is au_qld_minocc"
    assert coal.identity is not None and coal.identity.key == "site_no"
