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
    assert ids.site_permalink(i, "burra-west") == "/dossier-ama-burra-west-2t645rto4x"
    assert ids.site_permalink(i) == "/dossier-ama-2t645rto4x"
    for url in ("/dossier-ama-burra-west-2t645rto4x", "/dossier-ama-wrong-slug-2t645rto4x", "/dossier-ama-2t645rto4x",
                "/dossier-ama/burra-west-2t645rto4x", "/dossier-ama/site/burra-west-2t645rto4x"):   # new form, then older ones
        assert ids.from_site_permalink(url) == i
    v3 = ids.Id("site", ("2t645rto4x",), "3")
    assert ids.site_permalink(v3, "burra-west") == "/dossier-ama-burra-west-2t645rto4x-v3"
    assert ids.from_site_permalink("/dossier-ama-burra-west-2t645rto4x-v3") == v3
    with pytest.raises(ValueError):
        ids.from_site_permalink("/dossier-ama-explore")
    # Shape alone cannot route a flat namespace: "queensland" is ten base32 letters. The
    # router resolves reserved words and index slugs first, then looks a trailing id up in
    # the data (SPEC-PERMALINKS section 1a).
    assert ids.from_site_permalink("/dossier-ama-gold-in-queensland").segments == ("queensland",)


def test_minted_ids_are_deterministic_and_slugs_are_segments():
    assert ids.mint("qdex", "CR 12345") == ids.mint("qdex", "CR 12345") != ids.mint("qdex", "CR 12346")
    assert ids.slug("CR 12345") == "cr-12345" and ids.slug("EPM/12345 (A)") == "epm-12345-a"
    long = ids.slug("x" * 200)
    assert len(long) <= 64 and ids.is_valid(f"ama://doc/au-qld/qdex/{long}")


def test_version_is_separate_from_the_logical_id():
    i = ids.parse("ama://map/au/001@2")
    assert i.version == "2" and str(i.logical) == "ama://map/au/001"


def test_dossier_prefixes_are_unambiguous_and_clear_of_the_main_site():
    import fnmatch

    import yaml

    reg = yaml.safe_load((config.CATALOG / "dossiers.yaml").read_text())
    names = [d["name"] for d in reg["dossiers"]]
    assert len(names) == len(set(names))
    for a in names:
        for b in names:
            assert a == b or not a.startswith(b + "-"), f"dossier {a!r} would collide with pages of {b!r}"
    patterns = [p for n in names for p in (f"/dossier-{n}", f"/dossier-{n}-*")]
    for route in reg["main_site_routes"] + ["/dossier", "/dossiers/", "/dossier-other", "/dossier-amax"]:
        assert not any(fnmatch.fnmatchcase(route, p) for p in patterns), route
    assert any(fnmatch.fnmatchcase("/dossier-ama-explore", p) for p in patterns)
    assert any(fnmatch.fnmatchcase("/dossier-ama-assets/app.js", p) for p in patterns)


def test_site_slug_is_descriptive_capped_and_only_the_id_routes():
    slug = ids.site_slug("Queensland", "Burra West No. 2", ["Gold", "shaft", "battery", "ignored fourth"])
    assert slug == "queensland-burra-west-no-2-gold-shaft-battery"
    i = ids.site("AMA-2T645RTO4X")
    url = ids.site_permalink(i, slug)
    assert url == "/dossier-ama-queensland-burra-west-no-2-gold-shaft-battery-2t645rto4x"
    # any description, or none, resolves to the same site: renames and region fixes never break links
    for other in (url, "/dossier-ama-2t645rto4x", "/dossier-ama-victoria-old-name-tin-2t645rto4x"):
        assert ids.from_site_permalink(other) == i
    assert ids.site_slug("Queensland", "Queensland Gold Mine", ["gold"]) == "queensland-gold-mine"      # no repeated words
    long = ids.site_slug("Western Australia", "x" * 40 + " " + "y" * 40 + " " + "z" * 40, ["gold"])
    assert len(long) <= ids.MAX_SITE_SLUG and not long.endswith("-")
    assert ids.site_slug() == "" and ids.site_permalink(i, ids.site_slug()) == "/dossier-ama-2t645rto4x"
