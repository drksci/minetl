import duckdb
import pytest

from ama import config, ids

GOOD = [
    "ama://site/2t645rto4x",
    "ama://source/au-qld/minocc",
    "ama://source/au/mineview",
    "ama://record/au-qld/minocc/12345",
    "ama://resource/au/ga/magnetics-tmi",
    "ama://doc/au-qld/qdex/cr12345",
    "ama://doc/au-qld/qdex/cr12345/p17/fig2",
    "ama://artifact/sha256/" + "0" * 64,
    "ama://analysis/interest/site/2t645rto4x@0.1.0+3fa9c2d1",
    "ama://card/site/2t645rto4x@3",
    "ama://map/au/001@2",
    "ama://dataset/ama/sites@2026.12.13",
    "ama://term/commodity/au",
]
BAD = [
    "ama://Site/2t645rto4x",            # upper case kind
    "ama://site/2T645RTO4X",            # upper case segment
    "ama://site/a/b",                   # too many segments
    "ama://thing/x",                    # unknown kind
    "ama://doc/qdex/cr12345/p1",        # first segment is not a jurisdiction
    "ama://artifact/sha256/abc",        # not a full hash
    "ama://source/au-qld/minocc/",      # trailing slash
    "ama://source/au-qld/min occ",      # space
    "ama://source/au-qld/-minocc",      # leading hyphen
    "https://example.org/site/x",
    "ama://site/" + "a" * 300,
]


@pytest.mark.parametrize("text", GOOD)
def test_valid_ids_round_trip(text):
    assert str(ids.parse(text)) == text


@pytest.mark.parametrize("text", BAD)
def test_invalid_ids_are_refused(text):
    assert not ids.is_valid(text)


def test_kinds_and_storage_layers_do_not_collide():
    assert not set(ids.KINDS) & ids.STORAGE_LAYERS


def test_every_catalogued_source_maps_both_ways():
    for sid in config.sources():
        i = ids.source(sid)
        assert ids.is_valid(str(i)) and ids.source_id(i) == sid


def test_every_gold_site_maps_both_ways_and_keeps_its_permalink():
    files = str(config.DATA / "gold" / "sites" / "*" / "*.parquet")
    rows = duckdb.execute(f"SELECT ama_id FROM read_parquet('{files}')").fetchall()
    assert rows
    for (a,) in rows:
        i = ids.site(a)
        assert ids.ama_id(i) == a
    i = ids.site("AMA-2T645RTO4X")
    assert ids.site_permalink(i, "burra-west") == "/dossier-ama/burra-west-2t645rto4x"
    assert ids.from_site_permalink("/dossier-ama/burra-west-2t645rto4x") == i
    assert ids.from_site_permalink("/dossier-ama/wrong-slug-2t645rto4x") == i
    assert ids.from_site_permalink("/dossier-ama/2t645rto4x") == i
    assert ids.from_site_permalink("/dossier-ama/site/burra-west-2t645rto4x") == i      # older nested form
    v3 = ids.Id("site", ("2t645rto4x",), "3")
    assert ids.site_permalink(v3, "burra-west") == "/dossier-ama/burra-west-2t645rto4x-v3"
    assert ids.from_site_permalink("/dossier-ama/burra-west-2t645rto4x-v3") == v3
    with pytest.raises(ValueError):
        ids.from_site_permalink("/dossier-ama/explore")
    # A flat namespace cannot be told apart by shape alone: "queensland" is ten base32
    # letters. The router therefore resolves reserved words and index slugs first and only
    # then looks a trailing id up in the data (SPEC-PERMALINKS section 1a).
    assert ids.from_site_permalink("/dossier-ama/gold-in-queensland").segments == ("queensland",)


def test_minted_ids_are_deterministic_and_slugs_are_segments():
    assert ids.mint("qdex", "CR 12345") == ids.mint("qdex", "CR 12345") != ids.mint("qdex", "CR 12346")
    assert ids.slug("CR 12345") == "cr-12345" and ids.slug("EPM/12345 (A)") == "epm-12345-a"
    long = ids.slug("x" * 200)
    assert len(long) <= 64 and ids.is_valid(f"ama://doc/au-qld/qdex/{long}")


def test_version_is_separate_from_the_logical_id():
    i = ids.parse("ama://map/au/001@2")
    assert i.version == "2" and str(i.logical) == "ama://map/au/001"
