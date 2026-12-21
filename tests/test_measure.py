"""Attribute functions of A1.8a (ama.measure), their use in silver (QLD work_extent, VIC depth) and gold survivorship of depth."""

import pyarrow as pa
import pytest

from ama import attributes, config, measure, schema, transform, values

PROV, CONF, BASIS, MEMBER, NOTE = attributes.PROV, attributes.CONF, attributes.BASIS, attributes.MEMBER, attributes.NOTE


@pytest.mark.parametrize(
    "text, axis, expected",
    [
        ("12 LONG, 3 WIDE AND >5 DEEP", "depth", {"value_min": 5.0, "value_num": 5.0, "qualifier": "at_least"}),
        ("12 LONG, 3 WIDE AND >5 DEEP", "length", {"value_num": 12.0, "qualifier": None}),
        ("OVER 30 DEEP", "depth", {"value_min": 30.0, "value_num": 30.0, "qualifier": "at_least"}),
        ("<10 DEEP", "depth", {"value_max": 10.0, "value_num": 10.0, "qualifier": "at_most"}),
        ("UP TO 8 M DEEP", "depth", {"value_max": 8.0, "value_num": 8.0, "qualifier": "at_most"}),
        ("~3 DEEP", "depth", {"value_num": 3.0, "qualifier": "approx"}),
        ("ABOUT 3 DEEP", "depth", {"value_num": 3.0, "qualifier": "approx"}),
        ("2-4 M DEEP", "depth", {"value_min": 2.0, "value_max": 4.0, "value_num": 4.0, "qualifier": "range"}),
        ("20 FT DEEP", "depth", {"value_num": pytest.approx(6.096), "qualifier": None}),
        ("5 L X 2 W X 1.5 D", "depth", {"value_num": 1.5, "qualifier": None}),
        ("1 KM LONG", "length", {"value_num": 1000.0, "qualifier": None}),
        ("9M LONG X 2M WIDE X 4M DEEP.", "width", {"value_num": 2.0, "qualifier": None}),
    ],
)
def test_dimensions_v1(text, axis, expected):
    assert measure.parse_dimensions(text)[axis] == expected


@pytest.mark.parametrize("text", ["BACKFILL", "", None, "SHAFT", "1985"])
def test_dimensions_v1_reads_nothing_without_an_axis_word(text):
    assert measure.parse_dimensions(text) == {}


def test_units_and_slips():
    assert (
        measure.to_metres(2) == 2.0
        and measure.to_metres(2, "ft") == pytest.approx(0.6096)
        and measure.to_metres(1.5, "km") == 1500.0
    )
    with pytest.raises(KeyError):
        measure.to_metres(1, "furlong")  # an unknown unit is an error, never a guess
    assert measure.dimension("8 KM DEEP", "depth", max_valid=2500) is None  # a text slip is dropped
    assert measure.dimension("30 DEEP", "depth", max_valid=2500) == (30.0, None)
    assert measure.dimension("30 DEEP", "width") is None


QLD = config.mapping("au_qld_minocc")
VIC = config.mapping("au_vic_minsite")


def silver(sid, mapping, props):
    recs = [{"id": str(i), "geometry": [145.0, -20.0], "properties": p} for i, p in enumerate(props)]
    return transform.silver_table(sid, recs, mapping, config.all_sources()[sid])


def test_qld_work_extent_is_derived_with_its_qualifier():
    t = silver(
        "au_qld_minocc",
        QLD,
        [
            {"work_extent": "12 LONG, 3 WIDE AND >5 DEEP"},
            {"work_extent": "20 DEEP"},
            {"work_extent": "8 KM DEEP"},
            {"work_extent": None},
        ],
    ).to_pylist()
    a, b, c, d = t
    assert (a["depth_m"], a["length_m"], a["width_m"]) == (5.0, 12.0, 3.0)
    assert (a["depth_m" + PROV], a["depth_m" + CONF], a["depth_m" + NOTE]) == (
        "derived",
        pytest.approx(0.72),
        "at_least",
    )  # 0.8 reliability x 0.9 for a bound
    assert (b["depth_m"], b["depth_m" + PROV], b["depth_m" + CONF], b["depth_m" + NOTE]) == (
        20.0,
        "derived",
        pytest.approx(0.8),
        None,
    )
    assert b["length_m"] is None and b["length_m" + PROV] == "unknown" and b["length_m" + CONF] == 0.0
    assert c["depth_m"] is None and c["depth_m" + PROV] == "unknown"  # above max_valid
    assert d["depth_m" + PROV] == "unknown"
    basis = values.basis_key(attributes.rule_basis("dimensions_v1"))
    assert a["depth_m" + BASIS] == b["depth_m" + BASIS] == basis != c["depth_m" + BASIS]
    # companions are a function of the file: the kept note gives the same columns again
    again = attributes.add_companions(
        silver("au_qld_minocc", QLD, [{"work_extent": "20 DEEP"}]), "site", "au_qld_minocc", QLD
    )
    assert attributes.add_companions(again, "site", "au_qld_minocc", QLD).equals(again)


def test_vic_depth_is_source_and_minus_999_and_zero_are_unknown():
    t = silver(
        "au_vic_minsite",
        VIC,
        [
            {"depth": 30.5, "minedleng": 213.4},
            {"depth": -999.0, "minedleng": 0.0},
            {"depth": 0.0, "minedleng": None},
            {"depth": 12.0},
        ],
    ).to_pylist()
    assert (
        t[0]["depth_m"],
        t[0]["length_m"],
        t[0]["depth_m" + PROV],
        t[0]["depth_m" + CONF],
        t[0]["depth_m" + NOTE],
    ) == (30.5, 213.4, "source", pytest.approx(0.8), None)
    assert [r["depth_m" + PROV] for r in t[1:]] == ["unknown", "unknown", "source"] and t[1]["length_m"] is None
    assert t[0]["width_m" + PROV] == "unknown"


def test_every_other_source_states_no_depth():
    for sid, src in config.sources().items():
        # the three Queensland sources are one publisher's occurrence records (the live layer, its coal rows, the 2017 database)
        if sid not in ("au_qld_minocc", "au_qld_coal", "au_qld_minocc_db", "au_vic_minsite"):
            assert not {"depth_m", "length_m", "width_m"} & set(config.mapping(sid)["fields"]), sid


def test_gold_depth_is_the_greatest_with_its_own_provenance_and_bound():
    unk = values.basis_key(values.UNKNOWN_BASIS)

    def member(uid, source, priority, depth, prov, conf, note):
        row = {"anchor": "xx_a:1", "site_uid": uid, "source_id": source, "priority": priority, "admin1_reported": None}
        for a in attributes.attributes("site", "gold"):
            if a.get("survivorship") != "derived_at_gold":
                row.update({a["id"] + PROV: "unknown", a["id"] + CONF: 0.0, a["id"] + BASIS: unk})
                row.update({c: None for c in attributes.value_columns(a)})
        row.update(
            {
                "depth_m": depth,
                "depth_m" + PROV: prov,
                "depth_m" + CONF: conf,
                "depth_m" + BASIS: 7,
                "depth_m" + NOTE: note,
                "lon": 1.0,
                "lat": 2.0,
                "status": "UNKNOWN",
            }
        )
        return row

    pre = pa.schema(
        list(schema.GOLD_SITES_BASE) + schema.model_fields()
    )  # what gold hands to the companion step (SCHEMA_VERSION 9)
    base = {
        **dict.fromkeys(pre.names),
        "alt_names": [],
        "commodity_codes": [],
        "anchor_site_uid": "xx_a:1",
        "ama_id": "AMA-X",
        "status": "UNKNOWN",
        "is_legacy": False,
        "lon": 1.0,
        "lat": 2.0,
    }
    for a in attributes.attributes(
        "site", "gold"
    ):  # a site whose members know nothing: an empty list for a union, the stated unknown word
        if a["id"] in pre.names and a["id"] not in ("alt_names", "commodity_codes", "status"):
            if a.get("survivorship") == "union":
                base[a["id"]] = []
            elif a.get("unknown_value"):
                base[a["id"]] = a["unknown_value"]
    ms = [
        member("xx_a:1", "xx_a", 10, 12.0, "derived", 0.8, None),
        member("xx_b:1", "xx_b", 20, 40.0, "derived", 0.72, "at_least"),
        member("xx_c:1", "xx_c", 30, None, "unknown", 0.0, None),
    ]
    x = attributes.site_companions(pa.Table.from_pylist([{**base, "depth_m": 40.0}], schema=pre), ms, {}).to_pylist()[0]
    assert (x["depth_m" + PROV], x["depth_m" + CONF], x["depth_m" + MEMBER], x["depth_m" + NOTE]) == (
        "derived",
        pytest.approx(0.72),
        "xx_b:1",
        "at_least",
    )
    y = attributes.site_companions(
        pa.Table.from_pylist([{**base, "depth_m": None}], schema=pre),
        [member("xx_a:1", "xx_a", 10, None, "unknown", 0.0, None)],
        {},
    ).to_pylist()[0]
    assert (y["depth_m" + PROV], y["depth_m" + CONF], y["depth_m" + MEMBER], y["depth_m" + NOTE]) == (
        "unknown",
        0.0,
        None,
        None,
    )


def test_a_national_source_that_copies_the_states_counts_once_when_a_state_is_there():
    df = {"nat": ["qld", "nsw"], "other_nat": ["nat"]}
    assert values.independent([("qld", 1.0), ("nat", 1.0)], df) == [1.0]
    assert values.independent([("nsw", 0.9), ("nat", 1.0)], df) == [1.0]  # the group keeps its highest
    assert values.independent([("nat", 1.0), ("other_nat", 0.8)], df) == [1.0]  # a chain collapses
    assert values.independent([("nat", 1.0), ("vic", 0.9)], df) == [
        1.0,
        0.9,
    ]  # no parent present: the national record stands alone
    assert values.independent([("other_nat", 0.8), ("qld", 0.9)], df) == [
        0.9
    ]  # a copy of a copy collapses through the parent that is not there
