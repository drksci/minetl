"""Unit tests for the value model's arithmetic (ama.values) and the companion writers (ama.attributes)."""

import pyarrow as pa
import pytest

from ama import attributes, schema, values
from ama.attributes import BASIS, CONF, MEMBER, NOTE, PROV


def R(*xs):  # float32 confidences compared at their two decimals
    return tuple(round(x, 2) if isinstance(x, float) else x for x in xs)


def test_rounding_and_grades():
    assert values.q(0.855) == 0.86 and values.q(1.2) == 1.0 and values.q(-1) == 0.0
    assert [values.grade(c) for c in (0.8, 0.79, 0.5, 0.49, 0.0, 1.0)] == [
        "high",
        "medium",
        "medium",
        "low",
        "low",
        "high",
    ]


def test_confidence_arithmetic():
    assert values.derived_confidence(0.7, [0.9, 0.5]) == 0.35 and values.derived_confidence(0.7) == 0.7
    assert values.derived_confidence(1.0, [0.0]) == 0.0
    assert values.inferred_confidence(0.97, [1.0]) == 0.9  # never above 0.9
    assert values.corroborate([0.9]) == 0.9 and values.corroborate([]) == 0.0
    assert values.corroborate([0.8, 0.8]) == 0.96 and values.corroborate([0.9, 0.9, 0.9]) == 0.99  # capped


def test_copies_count_once():
    items = [("a", 0.9), ("b", 0.6), ("c", 0.8)]
    assert sorted(values.independent(items)) == [0.6, 0.8, 0.9]
    assert sorted(values.independent(items, {"b": ["a"]})) == [0.8, 0.9]  # b copies a: one voice, the higher confidence
    assert values.independent([("x", 0.5)], {"x": ["y"], "y": ["x"]}) == [0.5]  # a cycle does not loop


def test_strongest_provenance():
    assert values.strongest(["inferred", "derived", "unknown"]) == "derived"
    assert values.strongest(["unknown", "not_applicable"]) == "unknown"


def test_basis_keys_are_stable_and_distinct():
    a = {"kind": "source", "source_id": "s", "attribute": "name", "mapping_version": 1, "fields": ["n"]}
    b = {**a, "mapping_version": 2}
    assert values.basis_key(a) == values.basis_key(dict(reversed(list(a.items())))) != values.basis_key(b)
    assert 0 <= values.basis_key(a) < 2**31
    assert values.analysis_id(a).startswith("mapping:s@1+") and values.analysis_id(values.UNKNOWN_BASIS).startswith(
        "unknown@1+"
    )


MAPPING = {
    "mapping_version": 3,
    "fields": {
        "name": {"from": "n", "confidence": 0.9},
        "status": {"from": "s", "op": "map", "confidence": 0.8},
        "lon": {"from": "_lon", "confidence": 1.0},
        "lat": {"from": "_lat", "confidence": 0.7},
        "coord_accuracy_m": {"from": "acc", "confidence": 0.9},
        "alt_names": {"from": "a", "op": "split", "sep": ";", "confidence": 1.0},
    },
    "constants": {"coord_crs_src": "EPSG:4326"},
}


def silver(rows):
    base = dict.fromkeys(schema.SILVER_BASE.names)
    return pa.Table.from_pylist([{**base, **r} for r in rows], schema=schema.SILVER_BASE)


def test_silver_companions_state_what_the_mapping_says():
    t = attributes.add_companions(
        silver(
            [
                {
                    "name": "A",
                    "status": "CLOSED",
                    "lon": 1.0,
                    "lat": 2.0,
                    "coord_accuracy_m": 50.0,
                    "alt_names": ["x"],
                    "commodity_codes": [],
                    "country": "AU",
                    "admin1": None,
                },
                {"name": None, "status": "UNKNOWN", "lon": 1.0, "lat": 2.0, "alt_names": [], "commodity_codes": []},
            ]
        ),
        "site",
        "xx",
        MAPPING,
    )
    assert t.schema.equals(schema.SILVER)
    r = t.to_pylist()
    assert R(r[0]["name" + PROV], r[0]["name" + CONF]) == ("source", 0.9) and R(
        r[1]["name" + PROV], r[1]["name" + CONF]
    ) == ("unknown", 0.0)
    assert R(r[0]["status" + PROV], r[0]["status" + CONF], r[1]["status" + PROV]) == (
        "source",
        0.8,
        "unknown",
    )  # UNKNOWN is the stated absence
    assert (
        r[0]["position" + CONF] == pytest.approx(0.7)
        and r[0]["position" + NOTE] == "accuracy_m=50"
        and r[1]["position" + NOTE] is None
    )
    assert r[0]["alt_names" + PROV] == "source" and r[1]["alt_names" + PROV] == "unknown"  # an empty list says nothing
    assert r[0]["country" + PROV] == "source" and r[0]["admin1" + PROV] == "unknown"
    keys = {x[a + BASIS] for x in r for a in ("name", "status")}
    assert (
        r[0]["name" + BASIS] != r[1]["name" + BASIS]
        and r[1]["name" + BASIS] == r[1]["status" + BASIS]
        and len(keys) == 3
    )


def test_a_value_the_mapping_does_not_state_is_an_error():
    with pytest.raises(ValueError, match="mapping states none"):
        attributes.add_companions(silver([{"description": "text"}]), "site", "xx", MAPPING)


def member(uid, source, priority, **kw):
    unk = values.basis_key(values.UNKNOWN_BASIS)
    row = {"anchor": "xx_a:1", "site_uid": uid, "source_id": source, "priority": priority, "admin1_reported": None}
    for a in attributes.attributes("site", "gold"):
        if a.get("survivorship") != "derived_at_gold":
            row.update({a["id"] + PROV: "unknown", a["id"] + CONF: 0.0, a["id"] + BASIS: unk})
            row.update({c: None for c in attributes.value_columns(a)})
    for k, v in kw.items():
        if k.endswith(("_c",)):
            continue
        row[k] = v
    return row


def known(row, attr, conf, basis=1):
    row.update({attr + PROV: "source", attr + CONF: conf, attr + BASIS: basis})
    return row


def gold_site(**kw):
    lists = {f.name: [] for f in schema.GOLD_SITES_VALUES if pa.types.is_list(f.type)}
    unknown = {a["id"]: a["unknown_value"] for a in attributes.attributes("site", "gold") if a.get("unknown_value")}
    t = pa.Table.from_pylist(
        [
            {
                **dict.fromkeys(schema.GOLD_SITES_VALUES.names),
                **lists,
                **unknown,
                "anchor_site_uid": "xx_a:1",
                "ama_id": "AMA-X",
                "is_legacy": False,
                **kw,
            }
        ],
        schema=schema.GOLD_SITES_VALUES,
    )
    return t


def test_gold_corroborates_agreeing_members_and_notes_disagreement():
    a = known(member("xx_a:1", "xx_a", 10, status="CLOSED", name="A", lon=1.0, lat=2.0), "status", 0.8)
    b = known(member("xx_b:1", "xx_b", 20, status="CLOSED", name="B", lon=1.0, lat=2.0), "status", 0.8)
    c = known(member("xx_c:1", "xx_c", 30, status="ABANDONED", name="C", lon=1.0, lat=2.0), "status", 0.9)
    for m, n in ((a, 0.9), (b, 0.9), (c, 0.9)):
        known(m, "name", n)
        known(m, "position", 1.0)
    site = gold_site(name="A", status="CLOSED", is_legacy=True, lon=1.0, lat=2.0)
    r = attributes.site_companions(site, [a, b, c], {})
    assert r.schema.equals(schema.GOLD_SITES)
    x = r.to_pylist()[0]
    assert R(x["status" + PROV], x["status" + CONF], x["status" + MEMBER]) == (
        "source",
        0.96,
        "xx_a:1",
    )  # two independent at 0.8: 1 - 0.2 * 0.2
    assert x["status" + NOTE] == "differs in xx_c"
    assert (
        R(x["name" + CONF]) == (0.9,) and x["name" + MEMBER] == "xx_a:1"
    )  # three different names: the survivor keeps its own confidence
    assert (
        x["is_legacy" + PROV] == "derived"
        and R(x["is_legacy" + CONF]) == (0.96,)
        and x["is_legacy" + MEMBER] == "xx_a:1"
    )
    # a copy counts once
    y = attributes.site_companions(site, [a, b, c], {"xx_b": ["xx_a"]}).to_pylist()[0]
    assert R(y["status" + CONF]) == (0.8,)


def test_gold_unknown_and_derived_unknown():
    a = member("xx_a:1", "xx_a", 10, lon=1.0, lat=2.0)
    known(a, "position", 1.0)
    x = attributes.site_companions(gold_site(lon=1.0, lat=2.0), [a], {}).to_pylist()[0]
    assert R(x["status" + PROV], x["status" + CONF], x["status" + MEMBER]) == ("unknown", 0.0, None)
    assert R(x["is_legacy" + PROV], x["is_legacy" + CONF]) == (
        "derived",
        0.0,
    )  # derived from an unknown status: no confidence
    assert x["name" + PROV] == "unknown" and x["alt_names" + PROV] == "unknown"


def test_gold_refuses_a_survivor_that_disagrees_with_its_members():
    a = known(member("xx_a:1", "xx_a", 10, name="A"), "name", 0.9)
    with pytest.raises(AssertionError, match="gold name"):
        attributes.site_companions(gold_site(name="Z"), [a], {})


def test_feature_link_confidence_falls_with_distance():
    t = pa.table(
        {
            "source_id": ["f"] * 4,
            "link_rule": ["ref", "nearest", "nearest", "none"],
            "link_distance_m": [100.0, 0.0, 250.0, None],
            "position" + CONF: pa.array([1.0, 1.0, 1.0, 1.0], pa.float32()),
        }
    )
    r = attributes.feature_link_companions(t, {"f": (0.9, 7)}).to_pylist()
    assert [R(x["site_link" + PROV], x["site_link" + CONF]) for x in r] == [
        ("source", 0.9),
        ("derived", 0.7),
        ("derived", 0.35),
        ("unknown", 0.0),
    ]
    assert r[0]["site_link" + BASIS] == 7


def test_registry_is_well_formed():
    reg = attributes.registry()["attributes"]
    assert len({(a["entity"], a["id"]) for a in reg}) == len(reg)
    for a in reg:
        assert a.get("role", "attribute") in ("attribute", "key", "raw", "meta") and a["tables"] and a["type"]
        if a.get("role", "attribute") == "attribute":
            assert a["survivorship"] in ("first_known", "union", "anchor", "min", "max", "derived_at_gold", "none")
            for r in a.get("derivations", []):
                assert r in attributes.rules()
    assert {
        o for r in attributes.rules().values() for o in ([r["output"]] if isinstance(r["output"], str) else r["output"])
    } <= {a["id"] for a in reg}  # a rule may give several attributes
