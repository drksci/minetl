"""Entity resolution (SPEC section 7) on a synthetic silver fixture.

Each scenario sits at its own longitude, tens of kilometres from the others, so the only
candidate pairs are the ones the scenario intends."""

import math

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from ama import config, gold, schema, transform

SOURCES = {
    "xx_a_state": {"country": "XX", "admin1": "XX-A", "priority": 10, "licence": "L-A"},
    "xx_b_state": {"country": "XX", "admin1": "XX-B", "priority": 20, "licence": "L-B"},
    "xx_nat_low": {"country": "XX", "admin1": None, "priority": 5, "licence": "L-Z"},
    "xx_nat_fed": {"country": "XX", "admin1": None, "priority": 90, "licence": "L-N"},
    "xx_a_sib": {"country": "XX", "admin1": "XX-A", "priority": 150, "licence": "L-S", "attach_only": True},
}
LAT = -30.0
M_PER_DEG_LON = math.pi / 180 * gold.EARTH_RADIUS_M * math.cos(math.radians(LAT))


def east(lon: float, metres: float) -> float:
    return lon + metres / M_PER_DEG_LON


# (source, native id, name, lon, lat, status, commodity codes)
ROWS = [
    # 1. xref: the federal row's bronze field `state_ref` names A1; the names share nothing.
    ("xx_nat_fed", "N1", "Alpha Mine", 140.0, LAT, "CLOSED", None),
    ("xx_a_state", "A1", "Totally Different", east(140.0, 50), LAT, "CLOSED", None),
    # 2. name and distance: a misspelt name (not identical, so not name_exact), about 190 m apart.
    ("xx_b_state", "B1", "Bravo Creek", 141.0, LAT, "ABANDONED", None),
    ("xx_nat_fed", "N2", "BRAVO CREK MINE", east(141.0, 190), LAT, "CLOSED", None),
    # 3. two same-source neighbours with one name; a federal row 10 m from A2, 20 m from A3.
    #    name_exact does not apply: the regional side is not unique.
    ("xx_a_state", "A2", "Charlie", 142.0, LAT, "CLOSED", None),
    ("xx_a_state", "A3", "Charlie", east(142.0, 30), LAT, "CLOSED", None),
    ("xx_nat_fed", "N3", "Charlie", east(142.0, 10), LAT, "CLOSED", None),
    # 4. pinned merge across sources and regions 10 km apart with different names, plus a
    #    same-source pin.
    ("xx_a_state", "A4", "Delta", 143.0, LAT, "CLOSED", None),
    ("xx_b_state", "B4", "Echo", east(143.0, 10_000), LAT, "CLOSED", None),
    ("xx_a_state", "A5", "Delta Extended", east(143.0, 20_000), LAT, "CLOSED", None),
    # 5. pinned split: would merge by name.
    ("xx_b_state", "B6", "Foxtrot", 144.0, LAT, "CLOSED", None),
    ("xx_nat_fed", "N6", "Foxtrot", east(144.0, 100), LAT, "CLOSED", None),
    # 6. anchor with UNKNOWN status: the federal member supplies the status.
    ("xx_a_state", "A7", "Golf", 145.0, LAT, "UNKNOWN", None),
    ("xx_nat_fed", "N7", "Golf Mine", east(145.0, 100), LAT, "CLOSED", None),
    # 7. a national source with the lowest priority anchors; the site keeps admin1 null.
    ("xx_nat_low", "Z1", "Hotel", 146.0, LAT, "OPERATING", None),
    ("xx_b_state", "B9", "Hotel", east(146.0, 80), LAT, "OPERATING", None),
    # 8. weaker name (0.889) within 100 m: needs a shared code only when both rows have codes.
    ("xx_nat_fed", "N10", "Kilo", 147.0, LAT, "CLOSED", ["AU"]),
    ("xx_a_state", "A10", "Kilometre", east(147.0, 60), LAT, "CLOSED", ["AU", "CU"]),
    ("xx_nat_fed", "N11", "Kilo", 148.0, LAT, "CLOSED", ["CU"]),
    ("xx_a_state", "A11", "Kilometre", east(148.0, 60), LAT, "CLOSED", ["AU"]),
    ("xx_nat_fed", "N15", "Kilo", 148.5, LAT, "CLOSED", None),
    ("xx_a_state", "A15", "Kilometre", east(148.5, 60), LAT, "CLOSED", ["AU"]),
    # 9. same short name 600 m apart: outside the radius and too short for name_exact.
    ("xx_a_state", "A12", "Lima", 149.0, LAT, "CLOSED", None),
    ("xx_nat_fed", "N12", "Lima", east(149.0, 600), LAT, "CLOSED", None),
    # 10. near the pole cells are narrow: about 386 m apart but two cells of longitude apart.
    ("xx_a_state", "A13", "Mike", 10.0001, 80.0, "CLOSED", None),
    ("xx_nat_fed", "N13", "Mike", 10.0201, 80.0, "CLOSED", None),
    # 11. a federal row alone.
    ("xx_nat_fed", "N14", "November", 150.0, LAT, "CLOSED", None),
    # 12. two regional rows of different regions, same name, 50 m apart: never merged automatically.
    ("xx_a_state", "A16", "Quebec Hill", 151.0, LAT, "CLOSED", None),
    ("xx_b_state", "B16", "Quebec Hill", east(151.0, 50), LAT, "CLOSED", None),
    # 13. name_exact: identical normalised names 2 km apart, one national row.
    ("xx_nat_fed", "N17", "Juliet Reef", 152.0, LAT, "CLOSED", None),
    ("xx_b_state", "B17", "JULIET REEF MINE", east(152.0, 2000), LAT, "CLOSED", None),
    # 14. name_exact ambiguous: two rows of one regional source with the name within 5 km.
    ("xx_nat_fed", "N18", "Oscar Creek", 153.0, LAT, "CLOSED", None),
    ("xx_a_state", "A18", "Oscar Creek", east(153.0, 1000), LAT, "CLOSED", None),
    ("xx_a_state", "A18B", "Oscar Creek", east(153.0, 3000), LAT, "CLOSED", None),
    # 15. name_exact needs at least 6 characters.
    ("xx_nat_fed", "N19", "Papa", 154.0, LAT, "CLOSED", None),
    ("xx_a_state", "A19", "Papa", east(154.0, 1000), LAT, "CLOSED", None),
    # 16. qualifier guard: direction words, digits and roman numerals must agree.
    ("xx_nat_fed", "N20", "Marvel Loch", 155.0, LAT, "CLOSED", None),
    ("xx_b_state", "B20", "Marvel Loch North", east(155.0, 100), LAT, "CLOSED", None),
    ("xx_nat_fed", "N21", "Berry", 156.0, LAT, "CLOSED", None),
    ("xx_a_state", "A21", "Berry No. 1", east(156.0, 50), LAT, "CLOSED", None),
    ("xx_nat_fed", "N22", "Victory II", 157.0, LAT, "CLOSED", None),
    ("xx_a_state", "A22", "Victory", east(157.0, 50), LAT, "CLOSED", None),
    ("xx_nat_fed", "N23", "Golden Hope North", 158.0, LAT, "CLOSED", None),
    ("xx_a_state", "A23", "GOLDEN HOPE NORTH MINE", east(158.0, 50), LAT, "CLOSED", None),
    # 24: an attach-only row between two sites that do not match each other (700 m apart): it
    #     joins the better one and does not bring the other with it (no bridge, no singleton pulled in).
    ("xx_a_state", "A24", "Silver Hopes", 160.0, LAT, "CLOSED", None),
    ("xx_nat_fed", "N24", "Silver Hopo", east(160.0, 700), LAT, "CLOSED", None),
    ("xx_a_sib", "S24", "Silver Hope", east(160.0, 340), LAT, "UNKNOWN", None),
    # 25: an attach-only row 50 m from a row of another region, same name: refused, stands alone.
    ("xx_b_state", "B25", "Bright Star", 161.0, LAT, "CLOSED", None),
    ("xx_a_sib", "S25", "Bright Star", east(161.0, 50), LAT, "UNKNOWN", None),
    # 26: attach-only rows of one source near one site: only one joins (same source), the other stands alone.
    ("xx_a_state", "A26", "Copper Hill", 162.0, LAT, "CLOSED", None),
    ("xx_a_sib", "S26", "Copper Hill", east(162.0, 20), LAT, "UNKNOWN", None),
    ("xx_a_sib", "S26B", "Copper Hill", east(162.0, 40), LAT, "UNKNOWN", None),
]
PINS = {
    "merge": [("xx_a_state:A4", "xx_b_state:B4"), ("xx_a_state:A4", "xx_a_state:A5")],
    "split": [("xx_b_state:B6", "xx_nat_fed:N6")],
}


def silver_table() -> pa.Table:
    cols = {n: [] for n in schema.SILVER.names}
    for sid, nid, name, lon, lat, status, codes in ROWS:
        row = dict.fromkeys(schema.SILVER.names)
        src = SOURCES[sid]
        row.update(
            site_uid=f"{sid}:{nid}",
            source_id=sid,
            native_id=nid,
            name=name,
            alt_names=[],
            status=status,
            status_raw=status.lower(),
            commodity_codes=codes or [],
            primary_commodity_code=(codes or [None])[0],
            lon=lon,
            lat=lat,
            coord_crs_src="EPSG:4326",
            coord_accuracy_m=10.0 if sid == "xx_nat_fed" else None,
            discovery_year=1900 if sid == "xx_nat_fed" else 1890,
            has_production=sid == "xx_nat_fed",
            country=src["country"],
            admin1=src["admin1"],
            licence=src["licence"],
            source_rows=1,
            row_hash="0" * 16,
        )
        for k in cols:
            cols[k].append(row[k])
    return pa.table(cols, schema=schema.SILVER).sort_by("site_uid")


@pytest.fixture()
def fixture(tmp_path, monkeypatch):
    silver = tmp_path / "data" / "silver"
    bronze = tmp_path / "data" / "bronze" / "xx_nat_fed"
    silver.mkdir(parents=True)
    bronze.mkdir(parents=True)
    (silver / "all.parquet").write_bytes(transform.to_parquet(silver_table()))
    fed = [r for r in ROWS if r[0] == "xx_nat_fed"]
    pq.write_table(
        pa.table(
            {
                "_source_id": ["xx_nat_fed"] * len(fed),
                "_native_id": [r[1] for r in fed],
                "state_ref": ["A1" if r[1] == "N1" else None for r in fed],
            }
        ),
        bronze / "bucket-00.parquet",
    )
    mappings = tmp_path / "catalog" / "mappings"
    mappings.mkdir(parents=True)
    (mappings / "xx_nat_fed.yaml").write_text(
        yaml.safe_dump(
            {"source_id": "xx_nat_fed", "fields": {}, "xref": [{"from": "state_ref", "source": "xx_a_state"}]}
        )
    )
    (tmp_path / "catalog" / "countries.yaml").write_text(
        yaml.safe_dump({"XX": {"name": "Xland", "admin1": {"XX-A": "Region A", "XX-B": "Region B"}}})
    )
    for d in (
        "ontology",
        "model",
    ):  # the registry and vocabularies are the real ones; only sources and data are made up
        (tmp_path / "catalog" / d).symlink_to(config.CATALOG / d)
    monkeypatch.setattr(config, "CATALOG", tmp_path / "catalog")
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    con = gold.connect(silver_glob=str(silver / "*.parquet"), sources=SOURCES, pins=PINS)
    sites, members = gold.survive(con)
    return con, sites, members


def site_of(members: pa.Table) -> dict[str, str]:
    return dict(zip(members["site_uid"].to_pylist(), members["ama_id"].to_pylist()))


def member(members: pa.Table, uid: str) -> dict:
    return next(r for r in members.to_pylist() if r["site_uid"] == uid)


def site(sites: pa.Table, members: pa.Table, uid: str) -> dict:
    a = site_of(members)[uid]
    return next(r for r in sites.to_pylist() if r["ama_id"] == a)


def test_xref_pair_merges(fixture):
    _, sites, members = fixture
    s = site_of(members)
    assert s["xx_nat_fed:N1"] == s["xx_a_state:A1"] == gold.ama_id("xx_a_state:A1")
    assert member(members, "xx_nat_fed:N1")["match_rule"] == "xref"
    assert member(members, "xx_a_state:A1")["match_rule"] == "self"
    assert site(sites, members, "xx_nat_fed:N1")["name"] == "Totally Different"


def test_name_and_distance_pair_merges(fixture):
    _, sites, members = fixture
    s = site_of(members)
    assert s["xx_nat_fed:N2"] == s["xx_b_state:B1"]
    m = member(members, "xx_nat_fed:N2")
    assert m["match_rule"] == "name_geo" and 0.92 <= m["match_score"] < 1.0
    row = site(sites, members, "xx_b_state:B1")
    assert row["anchor_site_uid"] == "xx_b_state:B1" and row["status"] == "ABANDONED"
    assert row["sources"] == ["xx_b_state", "xx_nat_fed"] and row["licences"] == ["L-B", "L-N"]
    # Position and its accuracy both come from the anchor; other scalars from the first non-null.
    assert row["coord_accuracy_m"] is None and row["discovery_year"] == 1890 and row["has_production"]


def test_same_source_neighbours_never_merge(fixture):
    con, _, members = fixture
    s = site_of(members)
    assert s["xx_a_state:A2"] != s["xx_a_state:A3"]
    # The federal row joins the nearer one; the other edge is refused, not dropped silently.
    assert s["xx_nat_fed:N3"] == s["xx_a_state:A2"]
    refused = con.execute("SELECT a, b, reason FROM refused ORDER BY a, b").fetchall()
    assert ("xx_a_state:A3", "xx_nat_fed:N3", "same_source") in refused


def test_pinned_merge(fixture):
    _, sites, members = fixture
    s = site_of(members)
    assert s["xx_a_state:A4"] == s["xx_b_state:B4"] == s["xx_a_state:A5"]
    assert member(members, "xx_b_state:B4")["match_rule"] == "pin"
    assert member(members, "xx_a_state:A5")["match_rule"] == "pin"
    assert site(sites, members, "xx_a_state:A4")["member_count"] == 3


def test_pinned_split(fixture):
    con, _, members = fixture
    s = site_of(members)
    assert s["xx_b_state:B6"] != s["xx_nat_fed:N6"]
    assert con.execute("SELECT reason FROM refused WHERE a = 'xx_b_state:B6'").fetchall() == [("split",)]


def test_unknown_anchor_takes_first_known_status(fixture):
    _, sites, members = fixture
    row = site(sites, members, "xx_a_state:A7")
    assert row["anchor_site_uid"] == "xx_a_state:A7"
    assert row["status"] == "CLOSED" and row["is_legacy"] is True
    assert (row["country"], row["admin1"]) == ("XX", "XX-A")


def test_national_anchor_keeps_admin1_null(fixture):
    _, sites, members = fixture
    row = site(sites, members, "xx_b_state:B9")
    assert row["anchor_site_uid"] == "xx_nat_low:Z1"
    assert (row["country"], row["admin1"]) == ("XX", None)
    alone = site(sites, members, "xx_nat_fed:N14")
    assert (alone["country"], alone["admin1"]) == ("XX", None)


def test_reported_region_places_a_national_anchor_without_changing_matching(fixture):
    con, sites, members = fixture
    con.execute("UPDATE silver SET admin1_reported = 'XX-B' WHERE site_uid IN ('xx_nat_low:Z1', 'xx_nat_fed:N14')")
    sites2, members2 = gold.survive(con)
    assert members2.equals(members)  # the resolver never reads admin1_reported
    assert (site(sites2, members2, "xx_b_state:B9")["admin1"], site(sites2, members2, "xx_nat_fed:N14")["admin1"]) == (
        "XX-B",
        "XX-B",
    )
    # A regional anchor keeps its own region whatever a member reports.
    con.execute("UPDATE silver SET admin1_reported = 'XX-B' WHERE site_uid = 'xx_a_state:A7'")
    assert site(gold.survive(con)[0], members, "xx_a_state:A7")["admin1"] == "XX-A"


def test_regional_row_joins_a_regional_anchor_of_the_same_region_only():
    # (site_uid, source, priority, admin1)
    nodes = [("a:1", "a", 10, "XX-A"), ("c:1", "c", 30, "XX-A"), ("b:1", "b", 20, "XX-B"), ("n:1", "n", 90, None)]
    edges = [
        ("a:1", "c:1", "name_geo", 0.99, 5.0),
        ("c:1", "b:1", "name_geo", 0.98, 5.0),
        ("a:1", "n:1", "name_geo", 0.97, 5.0),
    ]
    root, accepted, refused = gold.cluster(nodes, edges, [])
    assert root["a:1"] == root["c:1"] == root["n:1"] and root["b:1"] != root["a:1"]
    assert [(r[0], r[1], r[-1]) for r in refused] == [("c:1", "b:1", "cross_region")]


def test_attach_only_row_joins_one_site_and_never_bridges(fixture):
    con, sites, members = fixture
    s = site_of(members)
    assert s["xx_a_sib:S24"] == s["xx_a_state:A24"]
    assert s["xx_nat_fed:N24"] != s["xx_a_state:A24"]  # the singleton is not pulled in
    assert member(members, "xx_nat_fed:N24")["match_rule"] == "self" and s["xx_nat_fed:N24"] == gold.ama_id(
        "xx_nat_fed:N24"
    )
    assert site(sites, members, "xx_a_state:A24")["member_count"] == 2
    # Both of its edges were real; the one it did not take is not an accepted edge.
    assert con.execute("SELECT count(*) FROM edges WHERE 'xx_a_sib:S24' IN (a, b)").fetchone()[0] == 2
    assert con.execute("SELECT count(*) FROM accepted WHERE 'xx_a_sib:S24' IN (a, b)").fetchone()[0] == 1
    assert member(members, "xx_a_sib:S24")["match_rule"] == "name_geo"


def test_attach_only_row_keeps_the_guards(fixture):
    con, _, members = fixture
    s = site_of(members)
    assert s["xx_a_sib:S25"] != s["xx_b_state:B25"]
    assert ("xx_a_sib:S25", "xx_b_state:B25", "cross_region") in con.execute(
        "SELECT a, b, reason FROM refused"
    ).fetchall()
    assert len({s["xx_a_sib:S26"], s["xx_a_sib:S26B"]}) == 2 and s["xx_a_sib:S26"] == s["xx_a_state:A26"]
    assert ("xx_a_sib:S26B", "xx_a_state:A26", "same_source") in con.execute(
        "SELECT a, b, reason FROM refused"
    ).fetchall()


def test_weaker_name_needs_shared_commodity_only_when_both_have_codes(fixture):
    con, _, members = fixture
    s = site_of(members)
    sim = con.execute("SELECT sim FROM cand WHERE a = 'xx_a_state:A10'").fetchall()[0][0]
    assert 0.85 <= sim < 0.92
    assert s["xx_a_state:A10"] == s["xx_nat_fed:N10"]  # both coded, shared AU
    assert s["xx_a_state:A11"] != s["xx_nat_fed:N11"]  # both coded, nothing shared
    assert s["xx_a_state:A15"] == s["xx_nat_fed:N15"]  # the national row has no codes
    assert member(members, "xx_nat_fed:N15")["match_rule"] == "name_geo"


def test_different_regions_never_merge_automatically(fixture):
    con, _, members = fixture
    s = site_of(members)
    assert s["xx_a_state:A16"] != s["xx_b_state:B16"]
    assert con.execute("SELECT rule, reason FROM refused WHERE a = 'xx_a_state:A16'").fetchall() == [
        ("name_geo", "cross_region")
    ]
    # A pin still joins two regions (scenario 4: A4 in XX-A, B4 in XX-B).
    assert s["xx_a_state:A4"] == s["xx_b_state:B4"]


def test_name_exact(fixture):
    con, _, members = fixture
    s = site_of(members)
    assert s["xx_nat_fed:N17"] == s["xx_b_state:B17"] == gold.ama_id("xx_b_state:B17")
    m = member(members, "xx_nat_fed:N17")
    assert (m["match_rule"], m["match_score"]) == ("name_exact", 1.0)
    # Ambiguous on the regional side: no edge to either row.
    assert len({s["xx_nat_fed:N18"], s["xx_a_state:A18"], s["xx_a_state:A18B"]}) == 3
    assert con.execute("SELECT count(*) FROM exact WHERE nat_uid = 'xx_nat_fed:N18' AND unique_side").fetchall() == [
        (0,)
    ]
    # Too short.
    assert s["xx_nat_fed:N19"] != s["xx_a_state:A19"]
    # Two regional rows are never a name_exact pair.
    assert con.execute("SELECT count(*) FROM edges WHERE rule = 'name_exact' AND a = 'xx_a_state:A16'").fetchall() == [
        (0,)
    ]


def test_qualifier_guard(fixture):
    con, _, members = fixture
    s = site_of(members)
    for nat, reg in (("N20", "xx_b_state:B20"), ("N21", "xx_a_state:A21"), ("N22", "xx_a_state:A22")):
        assert s[f"xx_nat_fed:{nat}"] != s[reg], nat
        assert con.execute(f"SELECT count(*) FROM edges WHERE 'xx_nat_fed:{nat}' IN (a, b)").fetchall() == [(0,)]
    raw = con.execute("SELECT raw_sim, sim FROM cand WHERE b = 'xx_nat_fed:N20'").fetchall()
    assert raw[0][0] >= 0.92 and raw[0][1] is None  # Marvel Loch / Marvel Loch North
    assert s["xx_nat_fed:N23"] == s["xx_a_state:A23"]  # same qualifiers


def test_radius_and_polar_blocking(fixture):
    _, _, members = fixture
    s = site_of(members)
    assert s["xx_a_state:A12"] != s["xx_nat_fed:N12"]
    assert s["xx_a_state:A13"] == s["xx_nat_fed:N13"]


def test_output_contract(fixture, tmp_path):
    con, sites, members = fixture
    assert sites.schema.equals(schema.GOLD_SITES) and members.schema.equals(schema.GOLD_MEMBERS)
    assert members.num_rows == len(ROWS)
    merged = ["N1", "N2", "N3", "B4", "A5", "N7", "B9", "N10", "N15", "N13", "N17", "N23", "S24", "S26"]
    assert sites.num_rows == len(ROWS) - len(merged)
    ids = sites["ama_id"].to_pylist()
    assert ids == sorted(set(ids))
    con.register("gm", members)
    dup, anchors = con.execute(
        """SELECT (SELECT count(*) FROM (SELECT ama_id, source_id FROM gm WHERE match_rule <> 'pin' GROUP BY ALL HAVING count(*) > 1)),
                  (SELECT count(*) FROM (SELECT ama_id FROM gm GROUP BY 1 HAVING count(*) FILTER (is_anchor) <> 1))"""
    ).fetchone()
    assert (dup, anchors) == (0, 0)
    index = gold.write(sites, members, tmp_path / "gold")
    assert [e["path"] for e in index["sites"]] == [
        "sites/XX/XX-A.parquet",
        "sites/XX/XX-B.parquet",
        "sites/XX/_.parquet",
    ]
    assert sum(e["rows"] for e in index["sites"]) == sites.num_rows


def test_deterministic(fixture, tmp_path):
    _, sites, members = fixture
    con2 = gold.connect(silver_glob=str(config.DATA / "silver" / "*.parquet"), sources=SOURCES, pins=PINS)
    sites2, members2 = gold.survive(con2)
    assert transform.to_parquet(sites) == transform.to_parquet(sites2)
    assert transform.to_parquet(members) == transform.to_parquet(members2)


def test_pins_file_validation(tmp_path):
    p = tmp_path / "merges.yaml"
    p.write_text("merge:\n  - [b:1, a:1]\nsplit: []\n")
    assert gold.load_pins(p) == {"merge": [("a:1", "b:1")], "split": []}
    p.write_text("merge:\n  - [a:1, b:1]\nsplit:\n  - [b:1, a:1]\n")
    with pytest.raises(ValueError):
        gold.load_pins(p)
    assert gold.load_pins(tmp_path / "missing.yaml") == {"merge": [], "split": []}


def test_committed_pins_file_is_valid():
    gold.load_pins()


def test_committed_gold_respects_the_region_guard():
    """On the committed data a regional row (a source with a catalogue admin1) is absorbed into
    a site only when the anchor is from a different source, with the same admin1 (or a national
    anchor, which has none), and strictly higher priority; and no site holds two regions. A pin
    is the only way round any of this."""
    gm = str(config.DATA / "gold" / "site_members.parquet")
    silver = str(config.DATA / "silver" / "*" / "*.parquet")
    pr = {sid: (int(s["priority"]), s.get("admin1")) for sid, s in config.sources().items()}
    rows = duckdb.execute(
        f"""WITH m AS (SELECT g.ama_id, g.source_id, g.is_anchor, g.match_rule, s.admin1
                       FROM '{gm}' g JOIN read_parquet('{silver}') s USING (site_uid))
            SELECT m.source_id, a.source_id, m.admin1, a.admin1, count(*)
            FROM m JOIN m a ON a.ama_id = m.ama_id AND a.is_anchor
            WHERE NOT m.is_anchor AND m.match_rule <> 'pin' AND m.admin1 IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM m p WHERE p.ama_id = m.ama_id AND p.match_rule = 'pin')
            GROUP BY ALL"""
    ).fetchall()
    for src, anchor_src, adm, anchor_adm, n in rows:
        assert src != anchor_src, (src, n)
        assert anchor_adm is None or anchor_adm == adm, (src, anchor_src, adm, anchor_adm, n)
        assert pr[anchor_src][0] < pr[src][0], (src, anchor_src, n)
    mixed = duckdb.execute(
        f"""WITH m AS (SELECT g.*, s.admin1 FROM '{gm}' g JOIN read_parquet('{silver}') s USING (site_uid))
            SELECT count(*) FROM (SELECT ama_id FROM m WHERE admin1 IS NOT NULL GROUP BY 1
                                  HAVING count(DISTINCT admin1) > 1 AND bool_and(match_rule <> 'pin'))"""
    ).fetchone()[0]
    assert mixed == 0


def test_attach_only_sources_change_nothing_else(tmp_path):
    """Condition for an attach-only source: with its rows removed, gold resolves to exactly the
    committed members of every other source (ama_id, site_uid, is_anchor, match_rule), so adding
    the layer retired no id and moved no member."""
    sources = config.sources()
    attach = sorted(sid for sid, s in sources.items() if s.get("attach_only"))
    assert attach == [
        "au_qld_coal",
        "au_qld_minocc_db",
        "au_vic_mineralp",
    ]  # the Victorian sibling layer (D73); the QLD coal and 2017-only sites (SPEC-MODEL M4)
    for sid in sources:
        if sid not in attach:
            (tmp_path / sid).symlink_to(config.DATA / "silver" / sid, target_is_directory=True)
    rest = {sid: s for sid, s in sources.items() if sid not in attach}
    con = gold.connect(silver_glob=str(tmp_path / "*" / "*.parquet"), sources=rest, pins=gold.load_pins())
    _, members = gold.survive(con)
    expected = duckdb.execute(
        f"SELECT ama_id, site_uid, is_anchor, match_rule FROM '{config.DATA / 'gold' / 'site_members.parquet'}' "
        f"WHERE source_id NOT IN ({', '.join(repr(a) for a in attach)}) ORDER BY 1, 2"
    ).fetchall()
    got = sorted((r["ama_id"], r["site_uid"], r["is_anchor"], r["match_rule"]) for r in members.to_pylist())
    assert got == sorted(expected)
    # And each attach-only row is in at most one site with at most one accepted attachment.
    rows = duckdb.execute(
        f"SELECT count(*), count(DISTINCT site_uid) FROM '{config.DATA / 'gold' / 'site_members.parquet'}' WHERE source_id IN ({', '.join(repr(a) for a in attach)})"
    ).fetchone()
    assert rows[0] == rows[1]
