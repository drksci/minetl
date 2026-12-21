"""Site payloads (docs/SPEC-APP.md 3a, D87): every registry attribute and every related view row a site has is in its
payload, doubtful values only as doubtful, nothing withheld ever enters one, and the shards are deterministic
(src/ama/sitepayload.py over src/ama/sitepages.py)."""

import json
import re

import duckdb
import pytest

from ama import attributes, config, pages, sitepages, sitepayload

GOLD = config.DATA / "gold"
FIXTURES = config.ROOT / "apps" / "web" / "test" / "fixtures" / "site"
RAW_ID = re.compile(r"\bau_[a-z]+_[a-z]+")
BLOCKS = {
    "facts": {"t", "rows"},
    "table": {"t", "caption", "columns", "rows", "more"},
    "text": {"t", "paras", "attribution"},
    "list": {"t", "items"},
    "note": {"t", "text"},
    "figures": {"t", "items", "note"},
    "inferred": {"t", "label", "text", "confidence", "change", "terrain", "rows", "basis", "note"},
}
KEYS = {
    "v",
    "id",
    "slug",
    "title",
    "subtitle",
    "breadcrumbs",
    "place",
    "status",
    "notices",
    "sections",
    "sources",
    "nearby",
    "explorer_href",
    "edition",
    "key_facts",
    "noindex",
}
OPTIONAL = {"subtitle", "key_facts", "noindex"}


@pytest.fixture(scope="module")
def atlas():
    d = pages.dossier()
    return sitepages.Atlas(GOLD, f"dossier-{d['name']}", d["host"])


def _by_ama(atlas, ama_id):
    return next(s for s in atlas.sites if s["ama_id"] == ama_id)


@pytest.fixture(scope="module")
def sample(atlas):
    """Named Queensland sites, a coal site, a site with a member from the 2017 database release, every 150th Queensland
    site and every 4,000th other site; each with its card, its gold detail, its view rows and its payload."""
    members = duckdb.sql(f"SELECT ama_id, source_id FROM read_parquet('{GOLD}/site_members.parquet')").fetchall()
    have = {s["ama_id"] for s in atlas.sites}
    by_source: dict[str, list] = {}
    for a, sid in sorted(members):
        if a in have:
            by_source.setdefault(sid, []).append(a)
    qld = sorted(s["ama_id"] for s in atlas.sites if s["admin1"] == "AU-QLD")
    rest = sorted(s["ama_id"] for s in atlas.sites if s["admin1"] != "AU-QLD")
    named = ["AMA-H4RX4557EW", "AMA-A64E6TW247", "AMA-C3INJQMKR7"]  # Mount Morgan, Albion, Mount Isa copper
    ids = list(
        dict.fromkeys(
            named + by_source["au_qld_coal"][:1] + by_source["au_qld_minocc_db"][:1] + qld[::150] + rest[::4000]
        )
    )
    pay = dict(sitepayload.payloads(atlas, ids))
    atlas._detail = sitepages.load_detail(GOLD, ids, atlas._detail_attrs)  # loaded once for the cards below
    atlas._views = sitepages.load_views(GOLD, ids)
    out = {}
    for a in ids:
        s = _by_ama(atlas, a)
        d, views = atlas.site_extra(s)
        out[a] = (s, atlas.card(s), d, views, pay[a])
    return out


def _rows(card):
    return [r for g in card["g"] for r in g["f"]]


def _table(card, tid):
    return next((t for g in card["g"] for t in g["t"] if t["id"] == tid), None)


def _blocks(p, kind=None):
    return [b for s in p["sections"] for b in s["blocks"] if kind is None or b["t"] == kind]


# ---- the shape ---------------------------------------------------------------------------------------------------


def test_payloads_have_the_declared_shape_and_display_strings_only(sample):
    for a, (s, _, _, _, p) in sample.items():
        assert set(p) <= KEYS and KEYS - OPTIONAL <= set(p), a
        assert len(p.get("key_facts", [])) <= sitepayload.KEY_FACTS_MAX and all(
            set(k) <= {"label", "value", "doubtful"} for k in p.get("key_facts", [])
        )
        titles = [n["title"] for n in p["nearby"]]
        assert len(set(titles)) == len(titles), a
        assert p["v"] == 1 and p["id"] == a and s["slug"] == (p["slug"] + "-" if p["slug"] else "") + s["id10"]
        for b in _blocks(p):
            assert set(b) <= BLOCKS[b["t"]], (a, b["t"])
            if b["t"] == "table":
                assert len(b["rows"]) <= sitepayload.TABLE_ROWS and all(len(r) == len(b["columns"]) for r in b["rows"])
                assert all(isinstance(x, str) for r in b["rows"] for x in r)
            if b["t"] == "facts":
                assert all(
                    isinstance(r["value"], str) and set(r) <= {"label", "value", "note", "doubtful", "source", "date"}
                    for r in b["rows"]
                )
        assert all({"name", "licence", "attribution", "url", "retrieved"} == set(x) for x in p["sources"])
        assert all(n["href"].startswith("/dossier-ama-") for n in p["nearby"])


def test_the_fixtures_are_what_the_generator_writes(atlas):
    files = sorted(FIXTURES.glob("AMA-*.json"))
    assert len(files) == 6
    got = dict(sitepayload.payloads(atlas, [f.stem for f in files]))
    for f in files:
        assert json.loads(f.read_text()) == got[f.stem], f.name


# ---- completeness ------------------------------------------------------------------------------------------------


def test_the_imagery_fixture_is_what_the_generator_writes(atlas):
    """The renderer's imagery fixture: a real site with the synthetic chips and reading of tests/fixtures/imagery."""
    from ama.imagery import display

    f = FIXTURES.parent / "site-synthetic" / "AMA-AV7MT7WMSC.json"
    before = atlas.imagery
    atlas.imagery = display.load(config.ROOT / "tests" / "fixtures" / "imagery" / "display")
    try:
        got = dict(sitepayload.payloads(atlas, [f.stem]))[f.stem]
    finally:
        atlas.imagery = before
    assert json.loads(f.read_text()) == got
    assert got["sections"][-1]["id"] == "imagery"


def test_every_registry_attribute_with_a_value_is_on_the_card(atlas, sample):
    v = atlas.vocab
    missing = []
    for a_id, (s, card, d, _, _) in sample.items():
        rows = {(r[0], r[1]) for r in _rows(card)}
        for a in atlas._detail_attrs:
            val = atlas._value(a, d)
            if val is not None and (a["label"], val) not in rows:
                missing.append((a_id, a["id"]))
        facts = {r[0] for r in card["f"]}
        for col in ("depth_m", "length_m", "width_m", "discovery_year", "has_production", "alt_names"):
            if s[col] not in (None, []) and v.label(col) not in facts:
                missing.append((a_id, col))
        assert card["x"] == (s["description"] or None)
    assert not missing[:10], missing[:10]
    # every registry attribute has a place: in the facts, said through another attribute (a declared reason), or a group
    reg = {a["id"] for a in v.attr.values()}
    assert reg <= set(sitepages.SHOWN_IN_FACTS) | set(sitepages.NOT_SHOWN) | {a["id"] for a in atlas._detail_attrs}


def test_an_attribute_no_group_places_still_appears(atlas, sample, monkeypatch):
    s = sample["AMA-A64E6TW247"][0]
    groups = tuple((k, h, tuple(x for x in attrs if x != "ore_minerals")) for k, h, attrs in sitepages.DETAIL_GROUPS)
    monkeypatch.setattr(sitepages, "DETAIL_GROUPS", groups)
    other = next(g for g in atlas.card(s)["g"] if g["id"] == "other")
    assert any(r[0] == atlas.vocab.attr["ore_minerals"]["label"] for r in other["f"])


def test_every_view_row_is_on_the_card(atlas, sample):
    v = atlas.vocab
    summable = {k for k, t in v._terms("period_type").items() if t.get("summable")}
    for a_id, (_, card, _, views, _) in sample.items():
        texts = next((g["x"] for g in card["g"] if g["id"] == "history"), [])
        assert sorted((x[0], x[1]) for x in texts) == sorted(
            (v.term("text_kind", r["text_kind"]), r["text"]) for r in views["texts"]
        ), a_id

        def n(tid, card=card):
            return len((_table(card, tid) or {"r": []})["r"])

        assert n("documents") == len({r["document_id"] for r in views["documents"]}), a_id
        acts = views["activities"]
        assert n("production") == sum(1 for r in acts if r["activity_type"] == "PRODUCTION" and not r["summary_of"]), (
            a_id
        )
        assert n("publisher_total") == sum(1 for r in acts if r["activity_type"] == "PRODUCTION" and r["summary_of"]), (
            a_id
        )
        assert n("periods") == sum(1 for r in acts if r["activity_type"] != "PRODUCTION"), a_id
        for view, tid in (
            ("measures", "measures"),
            ("orientations", "orientation"),
            ("tenures", "tenures"),
            ("workings_summary", "workings_summary"),
        ):
            assert n(tid) == len(views[view]), (a_id, view)
        want = {}  # production totals: summable periods only, never the publisher's totals (production_total_v1)
        for r in acts:
            if (
                r["activity_type"] == "PRODUCTION"
                and not r["summary_of"]
                and r["period_type"] in summable
                and r["commodity"]
                and r["amount"] is not None
            ):
                k = (
                    v.term("commodity", r["commodity"].split(":", 1)[-1]),
                    v.term("product_form", r["product_form"]) if r["product_form"] else "",
                )
                want[k] = want.get(k, 0) + 1
        assert {
            (r[0], r[1]): int(r[3]) for r in (_table(card, "production_total") or {"r": []})["r"] if r[0] != "Ore"
        } == want, a_id


def test_the_payload_carries_every_row_of_the_card(sample):
    """What the card holds reaches the payload: each fact, each table row (or its count in `more`) and each text."""
    for a_id, (_, card, _, _, p) in sample.items():
        secs = {s["id"]: s for s in p["sections"]}
        assert [
            (r["label"], r["value"] if not r.get("doubtful") else r["note"]) for r in secs["facts"]["blocks"][0]["rows"]
        ] == [(r[0], r[1]) for r in card["f"]]
        for g in card["g"]:
            blocks = secs[g["id"]]["blocks"]
            assert sum(len(b["rows"]) for b in blocks if b["t"] == "facts") == len(g["f"]), (a_id, g["id"])
            tables = [b for b in blocks if b["t"] == "table"]
            assert [len(b["rows"]) + b.get("more", 0) for b in tables] == [len(t["r"]) for t in g["t"]], (a_id, g["id"])
            assert sum(len(b["paras"]) for b in blocks if b["t"] == "text") == len(g["x"]), (a_id, g["id"])
        if card["w"]:
            assert "workings" in secs and any(
                b["t"] == "note" and "individual openings are not listed" in b["text"]
                for b in secs["workings"]["blocks"]
            )


def test_mount_morgan_shows_the_whole_superset(sample):
    p = sample["AMA-H4RX4557EW"][4]
    titles = [s["title"] for s in p["sections"]]
    for h in (
        "Facts",
        "Geology",
        "Production and activity",
        "Resources and reserves",
        "Workings in the records",
        "History and description",
        "Documents and reports",
        "Tenure",
        "Record",
    ):
        assert h in titles, h
    captions = {b.get("caption") for b in _blocks(p, "table")}
    assert {"Production totals", "The publisher's totals", "Estimates", "Documents", "Titles"} <= captions


def test_values_carry_a_source_name_and_a_date_never_a_raw_id(atlas, sample):
    for a_id, (_, card, d, _, p) in sample.items():
        assert not RAW_ID.search(sitepayload.dumps(p)), a_id
        for a in atlas._detail_attrs:
            if atlas._value(a, d) is not None and d.get(f"{a['id']}__member"):
                r = next(r for r in _rows(card) if r[0] == a["label"])
                assert r[4] and r[5], (a_id, a["id"])
        for s in p["sections"]:
            if s["id"] not in (
                "summary",
                "description",
            ):  # the lede is the atlas's own; the description's source is the site's
                assert all(b.get("attribution") for b in s["blocks"] if b["t"] == "text"), (a_id, s["id"])
        named = {x["name"] for x in p["sources"]}
        cited = {n for b in _blocks(p, "facts") for r in b["rows"] for n in r.get("source", "").split("; ") if n}
        assert cited <= named, (a_id, cited - named)


def test_each_attribute_the_registry_omits_from_gold_has_its_place_filled(sample):
    """catalog/model/attributes.yaml: an attribute with `gold: {omit: ...}` names where it is shown instead; each place is real."""

    def cells(caption, col):
        found = []
        for *_, p in sample.values():
            for b in _blocks(p, "table"):
                if b.get("caption") == caption and col in b["columns"]:  # a column empty in every row is left out
                    i = b["columns"].index(col)
                    found += [r[i] for r in b["rows"] if r[i]]
        return found

    def has(view, pred):
        return [a for a, (_, _, _, views, _) in sample.items() if any(pred(r) for r in views[view])]

    checks = {
        "working_presence": lambda: (
            has("workings_summary", lambda r: r["stated_presence"]) and cells("Workings by type", "Stated")
        ),
        "working_count": lambda: (
            has("workings_summary", lambda r: r["stated_count"] is not None)
            and cells("Workings by type", "Stated count")
        ),
        "production_total": lambda: (
            has("activities", lambda r: r["activity_type"] == "PRODUCTION" and not r["summary_of"])
            and cells("Production totals", "Total")
            and cells("The publisher's totals", "Amount")
        ),
        "orientation": lambda: has("orientations", lambda r: True) and cells("Orientation", "Degrees"),
        "narrative": lambda: (
            has("texts", lambda r: True)
            and [
                b
                for *_, p in sample.values()
                for s in p["sections"]
                if s["id"] == "history"
                for b in s["blocks"]
                if b["t"] == "text"
            ]
        ),
        "historic_tenure_ref": lambda: (
            has("tenures", lambda r: r["historic"]) and [c for c in cells("Titles", "Held") if c == "historic"]
        ),
    }
    skip = {"coal_layer"}  # bookkeeping of the record; no place on a page
    omitted = {a["id"]: a["gold"]["where"] for a in attributes.model_gold() if "omit" in a["gold"]}
    assert set(omitted) == set(checks) | skip, set(omitted) ^ (set(checks) | skip)
    for a_id, check in checks.items():
        assert check(), (a_id, omitted[a_id])


def test_other_states_keep_the_facts_their_pages_showed(atlas, sample):
    """Outside Queensland only workings_summary has view rows: the facts stay, with a source and date on each."""
    old = {"u", "n", "t", "d", "id", "la", "lo", "r", "p", "f", "w", "k", "nb", "x", "c", "s", "e", "thin"}
    others = [a for a, (s, *_) in sample.items() if s["admin1"] != "AU-QLD"]
    assert others
    for a in others:
        card = sample[a][1]
        assert set(card) == old | {"g"} and all(len(f) == 6 for f in card["f"])
        assert {t["id"] for g in card["g"] for t in g["t"]} <= {"workings_summary"}, a
        assert not any(g["x"] for g in card["g"])


# ---- doubtful values and withholding -----------------------------------------------------------------------------


def test_doubtful_values_appear_only_as_doubtful(atlas):
    doubtful = duckdb.sql(
        f"SELECT DISTINCT ama_id, attribute, value, unit, check_id FROM read_parquet('{GOLD}/views/doubtful/*/*.parquet')"
    ).fetchall()
    assert {"AMA-A64E6TW247", "AMA-C3INJQMKR7"} <= {r[0] for r in doubtful}
    pay = dict(sitepayload.payloads(atlas, sorted({r[0] for r in doubtful})))
    for ama_id, attr, value, unit, check in doubtful:
        p = pay[ama_id]
        words = sitepages.DOUBTFUL.format(
            value=f"{value:,.0f} {unit}", check=re.sub(r"_v\d+$", "", check).replace("_", " ")
        )
        rows = [r for b in _blocks(p, "facts") for r in b["rows"]]
        assert {"label": atlas.vocab.label(attr), "value": f"{value:,.0f} {unit}", "note": words, "doubtful": True} in [
            {k: r[k] for k in ("label", "value", "note", "doubtful") if k in r} for r in rows
        ], ama_id
        assert _by_ama(atlas, ama_id)[attr] is None  # gold leaves the doubtful value unknown
        num = re.compile(rf"(?<![\d.,])({int(value)}|{int(value):,})(?![\d,])")
        for r in rows + p.get("key_facts", []):
            assert not num.search(r["value"]) or r.get("doubtful"), (ama_id, r)
        for b in _blocks(p, "table"):
            assert not any(num.search(c) for row in b["rows"] for c in row), ama_id
        for s in p["sections"]:
            for i, b in enumerate(s["blocks"]):
                if b["t"] == "text" and any(num.search(x) for x in b["paras"]):
                    nxt = s["blocks"][i + 1] if i + 1 < len(s["blocks"]) else {}
                    assert nxt.get("t") == "note" and "doubtful" in nxt["text"], (ama_id, s["id"])
        assert sitepayload.NOTICE_DOUBTFUL in p["notices"]
        assert not num.search(p["title"] + p.get("subtitle", "")), ama_id


def test_nothing_withheld_enters_a_payload(sample):
    parties = duckdb.sql(
        f"SELECT count(*) FILTER (WHERE party_kind IN ('PERSON', 'UNKNOWN') AND name IS NOT NULL) FROM read_parquet('{GOLD}/views/parties/*/*.parquet')"
    ).fetchall()
    assert parties == [(0,)], "a person's name is in the parties view"
    for a_id, (_, card, _, views, p) in sample.items():
        named = sorted(r["name"] for r in views["parties"] if r["name"])
        t = next((b for b in _blocks(p, "table") if b.get("caption") == "Companies"), None)
        assert sorted(r[0] for r in t["rows"]) == named[: sitepayload.TABLE_ROWS] if t else not named, a_id
        text = sitepayload.dumps(p)
        for withheld in (
            "PERSONAL NOTES",
            "Personal notes",
            "ABORIGINAL SIGNIFICANT SITE",
            "Aboriginal significant site",
        ):
            assert withheld not in text, a_id
        # every text in the payload is a text of the view (nothing from elsewhere)
        mine = {r["text"] for r in views["texts"]}
        for x in next((g["x"] for g in card["g"] if g["id"] == "history"), []):
            assert x[1] in mine


# ---- shards and links --------------------------------------------------------------------------------------------


def test_the_bucket_function_reads_three_base32_characters():
    assert sitepayload.bucket("AMA-AAAAAAAAAA", 7) == 0
    assert sitepayload.bucket("AMA-AABAAAAAAA", 10_000) == 1
    assert sitepayload.bucket("AMA-BAAAAAAAAA", 10_000) == 1024
    assert sitepayload.bucket("AMA-777AAAAAAA", 40_000) == 32_767
    assert sitepayload.bucket("AMA-777AAAAAAA", 1_000) == 32_767 % 1_000
    assert sitepayload.bucket("AMA-A64E6TW247", 1_000) == (0 * 1024 + 30 * 32 + 28) % 1_000


def test_shards_are_deterministic_and_hold_each_payload_once(sample):
    texts = {a: sitepayload.dumps(p) for a, (*_, p) in sample.items()}
    one, two = sitepayload.shards(texts, 13), sitepayload.shards(dict(reversed(list(texts.items()))), 13)
    assert one == two
    back = {}
    for b, text in one.items():
        d = json.loads(text)
        assert list(d) == sorted(d) and all(sitepayload.bucket(a, 13) == b for a in d)
        back.update(d)
    assert back == {a: json.loads(t) for a, t in texts.items()}
    sizes = {a: len(t.encode()) for a, t in texts.items()}
    target = 2 * max(sizes.values())
    n = sitepayload.choose_n(sizes, target=target)
    assert max(len(x.encode()) for x in sitepayload.shards(texts, n).values()) <= target
    with pytest.raises(ValueError):
        sitepayload.choose_n(sizes, target=max(sizes.values()) // 2)


def test_every_site_an_index_page_links_has_a_payload(atlas):
    have = {s["id10"] for s in atlas.sites}  # payloads() yields one for every site of a redistributable source
    assert atlas.published == have
    for key, page in atlas.all_pages():
        assert key[0] == "i"
        for r in page["rows"]:
            assert not r[0].startswith("/") and r[0].rsplit("-", 1)[-1] in have, (key, r[0])
        for d in page["deepest"]:
            assert d[1].rsplit("-", 1)[-1] in have
    assert not [s for s in atlas.sites if not all(atlas.sources[x]["redistribute"] for x in s["sources"] or [])]


# ---- workings, sources and companies (D87 page gaps) -------------------------------------------------------------


def _section(p, sid):
    return next((s for s in p["sections"] if s["id"] == sid), None)


def _payload_with_views(atlas, ama_id, edit):
    """One payload from the committed views after `edit(views)` changes them in place (a view row as a rebuilt view gives it)."""
    atlas._detail = sitepages.load_detail(GOLD, [ama_id], atlas._detail_attrs)
    atlas._views = sitepages.load_views(GOLD, [ama_id])
    edit({k: rows.get(ama_id, []) for k, rows in atlas._views.items()})
    try:
        return sitepayload.payload(atlas, _by_ama(atlas, ama_id))
    finally:
        atlas._detail, atlas._views = {}, {}


def test_workings_count_nearest_links_and_drop_empty_columns(atlas):
    """A Victorian shaft site: its positioned workings are all linked as the nearest site (gold's spatial pass), and the
    page counts them (it showed 0); Absolon's Shaft has none positioned, so it says so instead of a column of zeros, and
    its depth, known for the site only, is pointed to rather than left as an empty column."""
    (vic,) = [p for _, p in sitepayload.payloads(atlas, ["AMA-7M73I3HMY7"])]
    t = next(b for b in _section(vic, "workings-stated")["blocks"] if b["t"] == "table")
    shaft = next(r for r in t["rows"] if r[0] == "Shaft")
    assert shaft[t["columns"].index("Positioned")] == "22" and shaft[t["columns"].index("Depth")] == sitepages._range(
        12.0, 3353.0
    )
    assert (
        "Stated" not in t["columns"] and "Stated count" not in t["columns"]
    )  # Victoria states no workings: no empty columns
    assert any(
        "nearest site within 250 m (" in b["text"]
        for b in _section(vic, "workings-stated")["blocks"]
        if b["t"] == "note"
    )
    (absolon,) = [p for _, p in sitepayload.payloads(atlas, ["AMA-FTJOFWZTZC"])]
    blocks = _section(absolon, "workings-stated")["blocks"]
    t = next(b for b in blocks if b["t"] == "table")
    assert (
        t["columns"][:4] == ["Working", "Realm", "Stated", "Stated count"]
        and "Positioned" not in t["columns"]
        and "Depth" not in t["columns"]
    )
    assert sorted((r[0], r[3]) for r in t["rows"]) == [("Adit", "1"), ("Shaft", "2")]
    notes = [b["text"] for b in blocks if b["t"] == "note"]
    assert any(n.startswith("No opening with a recorded position") for n in notes) and any(
        "recorded depth is 18 m" in n for n in notes
    )


def test_view_rows_that_name_their_product_fill_the_source_cell(atlas):
    """Once the views carry source_id/record_id (documents, parties) and source_ids (workings_summary), every row's
    Source cell names the product and the product is in the sources block; a named company is listed by name."""

    def edit(v):
        for r in v["documents"]:
            r.update(source_id="au_qld_minocc_db", record_id="ama://record/au-qld/au_qld_minocc_db/biblio/x")
        for r in v["parties"]:
            r.update(
                name="Acme Exploration N.L.",
                source_id="au_qld_minocc_db",
                record_id="ama://record/au-qld/au_qld_minocc_db/explorer/x",
            )
        for r in v["workings_summary"]:
            r.update(source_ids=["au_qld_miningresources", "au_qld_minocc_db"])

    p = _payload_with_views(atlas, "AMA-FTJOFWZTZC", edit)
    db = atlas.products["au_qld_minocc_db"]["title"]
    for sid, caption in (
        ("documents", "Documents"),
        ("companies", "Companies"),
        ("workings-stated", "Workings by type"),
    ):
        t = next(b for b in _section(p, sid)["blocks"] if b["t"] == "table" and b.get("caption") == caption)
        assert t["columns"][-1] == "Source" and all(r[-1] for r in t["rows"]), sid
        assert all(r[-1].startswith(db) or db in r[-1] for r in t["rows"]), (sid, t["rows"][0][-1])
    companies = next(b for b in _section(p, "companies")["blocks"] if b["t"] == "table")
    assert companies["rows"][0][0] == "Acme Exploration N.L." and not any(
        b["t"] == "note" for b in _section(p, "companies")["blocks"]
    )
    named = {s["name"] for s in p["sources"]}
    assert {db, atlas.products["au_qld_miningresources"]["title"]} <= named
