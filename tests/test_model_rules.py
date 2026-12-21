"""Extraction rules and derivations (SPEC-MODEL 7.4, rules.yaml): unit cases, then the measured figures reproduced over
the staged Queensland tables when they are present locally (skipped otherwise: staged data is never committed)."""

from __future__ import annotations

import collections
import datetime as dt
import glob
import pathlib

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ama import config
from ama.model import registry
from ama.model.rules import documents as d, names, production as p, resources as r, text as t, workings as w

STAGE = config.ROOT / "stage"


def staged(product: str, name: str) -> pa.Table:
    """A staged table of a product by its last id segment; skips the test when it is not staged here."""
    files = sorted(glob.glob(str(STAGE / product / f"*mdb_{name}-*" / "part-*.parquet"))) or sorted(
        glob.glob(str(STAGE / product / name / "part-*.parquet"))
    )
    if not files:
        pytest.skip(f"{product}/{name} is not staged on this machine")
    return pa.concat_tables([pq.read_table(f) for f in files])


DB = "au_qld_minocc_db"


def test_rule_versions_match_the_registry():
    reg = registry.load()
    pairs = {
        "production_items_v1": p.PRODUCTION_ITEMS_V1,
        "ore_amount_v1": p.ORE_AMOUNT_V1,
        "production_date_v1": p.PRODUCTION_DATE_V1,
        "resource_ore_v1": r.RESOURCE_ORE_V1,
        "resource_items_v1": r.RESOURCE_ITEMS_V1,
        "reporting_code_from_year_v1": r.REPORTING_CODE_FROM_YEAR_V1,
        "working_flag_v1": w.WORKING_FLAG_V1,
        "host_rock_split_v1": w.HOST_ROCK_SPLIT_V1,
        "commodity_list_v1": w.COMMODITY_LIST_V1,
        "size_band_v1": w.SIZE_BAND_V1,
        "size_band_v2": w.SIZE_BAND_V2,
        "doc_ref_v1": d.DOC_REF_V1,
        "tenure_ref_v1": d.TENURE_REF_V1,
        "biblio_type_v1": d.BIBLIO_TYPE_V1,
        "depth_phrase_v1": t.DEPTH_PHRASE_V1,
        "location_note_v1": t.LOCATION_NOTE_V1,
        "old_tenure_v1": t.OLD_TENURE_V1,
        "mining_field_v1": t.MINING_FIELD_V1,
        "url_v1": t.URL_V1,
        "text_join_v1": t.TEXT_JOIN_V1,
        "name_key_v1": names.NAME_KEY_V1,
        "name_fold_v1": names.NAME_FOLD_V1,
        "party_kind_v1": names.PARTY_KIND_V1,
    }
    for rid, v in pairs.items():
        assert reg.rule(rid)["version"] == v, rid


def test_production_items_grammar():
    forms = {"BULLION", "FINE", "CONCENTRATE"}
    items, ok = p.production_items("12,345 KG GOLD BULLION   200 T COPPER CONCENTRATE 5 G/T", forms)
    assert ok and [
        (i["amount"], i["unit"], i["commodity"], i["product_form"], i["grade"], i["grade_unit"]) for i in items
    ] == [(12345.0, "kg", "GOLD", "BULLION", None, None), (200.0, "t", "COPPER", "CONCENTRATE", 5.0, "g/t")]
    items, ok = p.production_items("GOLD FINE 99 G/T   SILVER FINE 9 G/T", forms)  # a grade ends the item
    assert ok and len(items) == 2 and items[0]["amount"] is None
    assert p.production_items("12 34", forms) == ([], False) and p.production_items("  ", forms) == ([], True)
    assert p.production_items("5 A$ GOLD", forms)[0][0]["unit"] == "[AUD]"


def test_ore_amount_and_period():
    assert (
        p.ore_amount("1,200 T") == {"value": 1200.0, "unit": "t"}
        and p.ore_amount(" T") is None
        and p.ore_amount("5 M*3/D") is None
    )
    assert p.ore_amount("81 M*3") == {"value": 81.0, "unit": "m3"}
    D = dt.date
    assert p.production_period(D(2000, 7, 1), D(2001, 6, 30))["period_type"] == "FINANCIAL_YEAR"
    assert p.production_period(D(2000, 1, 1), D(2000, 12, 31))["period_type"] == "CALENDAR_YEAR"
    assert p.production_period(D(2000, 3, 1), D(2001, 2, 1))["period_type"] == "INTERVAL"
    assert (
        p.production_period(None, D(1899, 12, 31))["period_type"] == "UNDATED"
    )  # placeholders before 1900 are not dates


def test_resource_rules():
    x = r.resource_ore("INDICATED MINERAL RESOURCE 1,200,000 T")
    assert x["term"] == "INDICATED_RESOURCE" and x["amount"] == 1200000.0 and x["unit"] == "t"
    assert r.resource_ore("MEASURED - INDICATED MINERAL RESOURCE 5 T/VM")["amount"] is None
    assert r.resource_ore("rubbish") is None
    assert [r.reporting_code_from_year(y) for y in (1988, 1989, None)] == ["PRE_CODE", "NOT_STATED", "UNKNOWN"]


def test_workings_and_lists():
    assert (
        w.working_flag("Y")["presence"] == "PRESENT"
        and w.working_flag("0") == {"presence": "ABSENT", "count": 0}
        and w.working_flag("12")["count"] == 12
        and w.working_flag("?") is None
    )
    assert (
        w.host_rock_split("A; B; C") == {"unit": "A", "age": "B", "lithology": "C"}
        and w.host_rock_split("; ; ")["unit"] is None
        and w.host_rock_split("a;b") is None
    )
    assert [x["code"] for x in w.commodity_list("Au(vs);Ag(s)")] == ["AU", "AG"] and [
        x["size"] for x in w.commodity_list("AU(vs) AG", sep=None)
    ] == ["vs", None]
    assert (
        w.size_band("<0.5 TONNES")["qualifier"] == "lt"
        and w.size_band("1 000-5 000 TONNES")["vmin"] == 1000.0
        and w.size_band("junk") is None
    )


def test_keys_and_types():
    assert (
        d.doc_ref("BR 0123")["id"] == "ama://doc/au-qld/minocc-br/br123"
        and d.doc_ref("") is None
        and d.doc_ref("XX 1") == "unhandled"
    )
    assert d.tenure_ref("EPM 123")["tenure_type"] == "EXPLORATION_PERMIT" and d.tenure_ref("???") == "unhandled"
    assert (
        d.biblio_type("PhD THESIS, University of X") == "THESIS"
        and d.biblio_type("") == "UNKNOWN"
        and d.biblio_type("zzz") == "OTHER"
    )


def test_text_rules():
    assert (
        t.depth_phrase("A SHAFT 30 M DEEP")["depth_m"] == 30.0
        and t.depth_phrase("DEPTH OF 100 FT")["depth_m"] == pytest.approx(30.48)
        and t.depth_phrase("9000 M DEEP") is None
    )
    assert (
        t.location_note("gps / 20 m") == {"method": "GPS", "accuracy_m": 20.0, "field_checked": None}
        and t.location_note("NOT BEEN FIELD CHECKED")["field_checked"] is False
    )
    assert [x["id"] for x in t.old_tenure("ML 1, 2 & GML 3")] == [
        "ama://tenement/au-qld/minocc-old/ml-1",
        "ama://tenement/au-qld/minocc-old/ml-2",
        "ama://tenement/au-qld/minocc-old/gml-3",
    ]
    assert (
        t.mining_field(" Cooktown. ") == "COOKTOWN"
        and t.url("www.Foo.com/a.") == "https://www.foo.com/a"
        and t.url("not a url") is None
    )
    assert t.text_join(["a  b", "c"]) == "a b c"


# ---- measured figures over the staged tables (rules.yaml `measured`)


def test_production_figures():
    P = staged(DB, "Production")
    forms = p.product_forms()
    col = P.column("PRODUCTION").to_pylist()
    blank = parsed = unparsed = items = noamt = noform = 0
    for x in col:
        if x is None or not x.strip():
            blank += 1
            continue
        it, ok = p.production_items(x, forms)
        if not ok:
            unparsed += 1
            continue
        parsed += 1
        items += len(it)
        noamt += sum(i["amount"] is None for i in it)
        noform += sum(i["product_form"] is None for i in it)
    assert (P.num_rows, blank, parsed, unparsed, items, noamt, noform) == (7408, 484, 6922, 2, 8396, 79, 6)
    oa = [p.ore_amount(x) for x in P.column("Ore Amount").to_pylist()]
    assert sum(x is not None for x in oa) == 4756
    st, en = P.column("Start Year").to_pylist(), P.column("End Year").to_pylist()
    pl = lambda v: sum(1 for x in v if x is not None and x.date() < dt.date(1900, 1, 1))  # noqa: E731
    assert (
        P.column("Start Year__raw").drop_null().length() + pl(st) == 1006
        and P.column("End Year__raw").drop_null().length() + pl(en) == 571
    )


def test_resource_and_workings_figures():
    R = staged(DB, "Resources")
    cats = collections.Counter(x["term"] for x in map(r.resource_ore, R.column("Resource Ore").to_pylist()) if x)
    assert sum(cats.values()) == 1467 and cats["INFERRED_RESOURCE"] == 822 and cats["PROVED_PROBABLE_RESERVE"] == 3
    W = staged(DB, "Workings")
    y = num = zero = bad = 0
    for c in W.schema.names:
        if c in (
            "OPEN_CUT",
            "UNDERGROUND_WORKINGS",
            "SHAFTS",
            "ADIT",
            "STOPES",
            "INCLINED",
            "DECLINE",
            "PITS",
            "TRENCHES",
            "INSITU",
            "SURFACE_WORKINGS",
            "DREDGING",
            "GULLY_RAKING",
        ):
            for v in W.column(c).to_pylist():
                if v is None:
                    continue
                f = w.working_flag(v)
                bad += f is None
                if f is not None:
                    y += str(v).strip().upper() == "Y"
                    num += str(v).strip().upper() != "Y"
                    zero += f["count"] == 0
    assert (y, num, zero, bad) == (16091, 21376, 717, 0)
    H = staged(DB, "Host_Rock")
    parts = [
        w.host_rock_split(v)
        for c in ("Host Rock 1", "Host Rock 2", "Host Rock 3")
        for v in H.column(c).to_pylist()
        if v is not None
    ]
    assert (
        None not in parts
        and sum(bool(x["unit"]) for x in parts) == 18903
        and sum(bool(x["lithology"]) for x in parts) == 17586
    )


def test_reference_and_tenure_figures():
    E = staged(DB, "Explorer")
    tr = collections.Counter(
        "blank" if v is None or not v.strip() else ("unhandled" if d.tenure_ref(v) == "unhandled" else "ok")
        for v in E.column("TENURE").to_pylist()
    )
    assert tr == {"ok": 17339, "blank": 4019, "unhandled": 13}
    refs = collections.Counter()
    for nm, col in (("Gen_Model", "REFERENCE"), ("Det_Model", "REFERENCE"), ("Resources", "REFERENCE")):
        for v in staged(DB, nm).column(col).to_pylist():
            x = d.doc_ref(v)
            refs["blank" if x is None else ("other" if x == "unhandled" else x["system"])] += 1
    assert refs["minocc-br"] == 1527 and refs["erms"] == 1666 and refs["other"] == 0
    B = staged(DB, "Biblio")
    docs = {}
    for ref, src in zip(B.column("REFERENCE").to_pylist(), B.column("SOURCE").to_pylist()):
        x = d.doc_ref(ref)
        if isinstance(x, dict) and x["system"] == "minocc-br":
            docs.setdefault(x["id"], src)
    types = collections.Counter(d.biblio_type(s) for s in docs.values())
    assert (
        len(docs) == 7013
        and types["COMPANY_REPORT"] == 1812
        and types["JOURNAL_ARTICLE"] == 1739
        and types["UNKNOWN"] == 132
    )


def test_text_figures():
    Tx = staged(DB, "Text")
    rows = list(zip(Tx.column("Type of Text").to_pylist(), Tx.column("TEXT").to_pylist()))
    assert Tx.num_rows == 51978
    old = [x for k, x in rows if k == "OLD MINING TENURE INFORMATION"]
    assert (len(old), sum(bool(t.old_tenure(x)) for x in old), sum(len(t.old_tenure(x)) for x in old)) == (
        7308,
        7048,
        14057,
    )
    la = [t.location_note(x) for k, x in rows if k == "LOCATION ACCURACY (MINOCC)"]
    assert sum(x["method"] is not None for x in la) == 3789 and sum(x["field_checked"] is False for x in la) == 461
    assert len({t.mining_field(x) for k, x in rows if k == "HISTORIC MINING FIELD"}) == 163
    assert sum(t.url(x) is not None for k, x in rows if k == "WEB PAGE ADDRESS") == 1082
    groups = collections.defaultdict(list)
    for o, s, k, x in sorted(
        zip(
            Tx.column("_ord").to_pylist(),
            Tx.column("SITE_NO").to_pylist(),
            Tx.column("Type of Text").to_pylist(),
            Tx.column("TEXT").to_pylist(),
        )
    ):
        groups[(s, k)].append(x)
    assert len(groups) == 35794 and sum(len(v) > 1 for v in groups.values()) == 7777


def test_commodity_and_size_figures():
    L = staged("au_qld_miningresources", "12")
    parts = [x for v in L.column("all_commodities").to_pylist() for x in w.commodity_list(v)]
    assert len(parts) == 31770 and collections.Counter(x["size"] for x in parts)["vs"] == 29591
    bands = [w.size_band(v) for v in L.column("main_occur_size_def").to_pylist() if v]
    assert len(bands) == 20976 and None not in bands


# ---------------------------------------------------------------------------------------------- checks and corrections


def _st(subject, attribute, q=None, product="p", t_from=None, t_to=None, kind="site", vt="quantity"):
    from ama.model import statements as S

    value = S.quantity(q, "m", None, "m") if vt == "quantity" else S.time(t_from, t_to, "year")
    return S.make(
        record_id=f"ama://record/au-qld/{product}/t/1",
        subject_id=subject,
        subject_kind=kind,
        attribute=attribute,
        value=value,
        evidence=f"{product}/t/1/c",
    )


def test_depth_consistency_fails_albion_and_spares_a_shaft():
    from ama.model import checks

    rows = [
        _st("albion", "depth_m", 2015.0),
        _st("albion", "length_m", 115.0),
        _st("albion", "width_m", 15.0),
        _st("shaft", "depth_m", 700.0),
        _st("shaft", "length_m", 2.0),
        _st("deep", "depth_m", 1600.0),
        _st("deep", "depth_m", 1550.0, product="other"),
    ]  # corroborated by another publisher
    rep = checks.depth_consistency_v1(
        rows, {"rank": "deprecated", "reason": "check:depth_consistency_v1", "confidence_factor": 0.2}
    )
    assert (
        rep["failing_subjects"] == ["albion"]
        and rows[0]["rank"] == "deprecated"
        and rows[0]["checks_failed"] == ["depth_consistency_v1"]
    )
    assert abs(rows[0]["confidence"] - 0.2) < 1e-6 and rows[3]["rank"] == rows[5]["rank"] == "normal"
    rows2 = [_st("x", "depth_m", 1600.0, product="a"), _st("x", "depth_m", 1600.0, product="b")]
    assert (
        checks.depth_consistency_v1(rows2, {"rank": "deprecated"}, {"b": "a"})["fails"] == 2
    )  # one publisher: no corroboration


def test_period_order_and_corrections():
    from ama.model import checks

    D = dt.date
    rows = [
        _st("a1", "period", kind="activity", vt="time", t_from=D(1910, 1, 1), t_to=D(1905, 1, 1)),
        _st("a2", "period", kind="activity", vt="time", t_from=D(2010, 1, 1), t_to=D(2019, 1, 1)),
        _st("a3", "period", kind="activity", vt="time", t_from=D(1900, 1, 1), t_to=D(1901, 1, 1)),
    ]
    ents = {"a1": {"t_from": D(1910, 1, 1), "t_to": D(1905, 1, 1)}}
    assert (
        checks.period_order_v1(rows, {"rank": "deprecated"}, 2017, ents)["fails"] == 2
        and rows[2]["rank"] == "normal"
        and ents["a1"]["t_from"] is None
    )
    st = [_st("s", "depth_m", 2015.0)]
    added = checks.apply_corrections(
        st,
        [
            {
                "id": "c1",
                "subject": "s",
                "attribute": "depth_m",
                "value": {"q_value": 15.0, "q_si": 15.0},
                "reason": "r",
                "author": "a",
                "date": "2026-12-13",
            }
        ],
    )
    assert (
        st[0]["rank"] == "deprecated"
        and st[0]["reason"] == "correction:c1"
        and added[0]["rank"] == "preferred"
        and added[0]["q_value"] == 15.0
    )
    assert checks.load_corrections() == []  # catalog/pins/corrections.yaml: none needed for Queensland
