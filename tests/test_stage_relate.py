"""Relationship discovery: measured under normalisations, declared and counted both ways."""

from __future__ import annotations

import json

from ama.stage import app, relate
from stage_fixtures import make_ctx, put_service, rec, table_entry, write_manifest


def build(tmp_path, tables: dict[str, list[dict]], product="p", extra=None):
    ctx = make_ctx(tmp_path)
    entries = {}
    for tid, records in tables.items():
        h = put_service(ctx, product, tid, records)
        entries[tid] = table_entry([h], len(records))
    write_manifest(ctx, product, entries, **(extra or {}))
    app.run(ctx, db_path=tmp_path / "db")
    return ctx, json.loads((ctx.out_dir("relations") / f"{product}.json").read_text())


def sites(n=60):
    return [rec(str(i), {"SITE_CODE": f"S{i:05d}", "NAME": f"mine {i}"}) for i in range(1, n + 1)]


def test_normalisation_functions():
    n = relate.normalise
    assert n("casefold_trim", "  AbC ") == "abc"
    assert n("strip_zeros", "000123") == "123" and n("strip_zeros", "AB1") == "ab1"
    assert n("uri_last", "https://example.org/site/S00012/") == "s00012" and n("uri_last", "http://x/y/00012") == "12"
    assert n("digits", "QLD-0045/9") == "459" and n("digits", "none") is None


def test_direct_match_with_counts_on_both_sides(tmp_path):
    works = [rec(str(i), {"SITE_CODE": f"S{(i % 45) + 1:05d}", "KIND": "shaft"}) for i in range(1, 201)]
    works += [rec("900", {"SITE_CODE": "S99999", "KIND": "adit"})]  # a child key with no parent
    _, rel = build(tmp_path, {"sites": sites(), "workings": works})
    (m,) = [
        m
        for m in rel["measured"]
        if m["child"]["table"] == "workings"
        and m["parent"]["table"] == "sites"
        and m["parent"]["column"] == "SITE_CODE"
    ]
    assert m["normalisation"] == "exact" and m["cardinality"] == "1:n" and m["name_similar"]
    assert m["child_distinct"] == 46 and m["matched_distinct"] == 45 and m["unmatched_child_distinct"] == 1
    assert m["unmatched_child_rows"] == 1 and m["unmatched_parent_distinct"] == 15  # 60 sites, 45 referenced
    assert m["match_rate"] == round(45 / 46, 4)
    assert "SITE_CODE" in rel["candidate_keys"]["sites"]


def test_relationship_found_only_under_a_normalisation(tmp_path):
    # the child stores "http://data.example.org/site/00012"; the parent key is the integer-looking code "12"
    parents = [rec(str(i), {"CODE": str(i), "NAME": f"m{i}"}) for i in range(1, 61)]
    children = [
        rec(str(i), {"SITE_URI": f"http://data.example.org/site/{(i % 50) + 1:05d}", "X": i}) for i in range(1, 121)
    ]
    _, rel = build(tmp_path, {"sites": parents, "rep": children})
    hits = [m for m in rel["measured"] if m["child"]["column"] == "SITE_URI" and m["parent"]["column"] == "CODE"]
    assert len(hits) == 1 and hits[0]["normalisation"] == "uri_last" and hits[0]["match_rate"] == 1.0
    assert hits[0]["unmatched_parent_distinct"] == 10


def test_case_and_padding_normalisations(tmp_path):
    parents = [rec(str(i), {"ID": f"ab{i:04d}"}) for i in range(1, 61)]
    children = [rec(str(i), {"ID_REF": f" AB{(i % 40) + 1:04d} "}) for i in range(1, 100)]
    _, rel = build(tmp_path, {"p1": parents, "c1": children})
    (m,) = [m for m in rel["measured"] if m["child"]["table"] == "c1"]
    assert m["normalisation"] == "casefold_trim" and m["matched_distinct"] == 40


def test_unrelated_columns_and_small_codes_are_not_joined(tmp_path):
    a = [rec(str(i), {"CODE": i, "NAME": f"a{i}"}) for i in range(1, 300)]
    b = [rec(str(i), {"GRADE": (i % 7) + 1, "LABEL": f"b{i}"}) for i in range(1, 100)]  # 7 distinct small values
    _, rel = build(tmp_path, {"a": a, "b": b})
    assert rel["measured"] == []


def test_many_to_many_link_between_repeating_columns(tmp_path):
    x = [rec(str(i), {"SITE_REF": f"R{i % 30:03d}", "A": i}) for i in range(1, 91)]
    y = [rec(str(i), {"SITE_REF": f"R{i % 30:03d}", "B": i}) for i in range(1, 121)]
    _, rel = build(tmp_path, {"x": x, "y": y})
    (m,) = [m for m in rel["measured"] if m["child"]["column"] == "SITE_REF"]
    assert m["cardinality"] == "n:m" and m["match_rate"] == 1.0


def test_declared_relationships_are_measured_and_kept(tmp_path):
    works = [rec(str(i), {"SITE_CODE": f"S{(i % 45) + 1:05d}"}) for i in range(1, 101)]
    rels = [
        {
            "name": "site_workings",
            "origin": "sites.SITE_CODE",
            "destination": "workings.SITE_CODE",
            "cardinality": "1:n",
        },
        {"name": "composite", "origin": "sites.A+B", "destination": "workings.A+B"},
    ]
    _, rel = build(tmp_path, {"sites": sites(), "workings": works}, extra={"relationships": rels})
    d = {r["name"]: r for r in rel["declared"]}
    assert (
        d["site_workings"]["measured"]["matched_distinct"] == 45
        and d["site_workings"]["measured"]["cardinality"] == "1:n"
    )
    assert d["composite"]["measured"] is None and "composite" in d["composite"]["note"]


def test_second_product_is_related_against_the_keys_of_the_first(tmp_path):
    ctx = make_ctx(tmp_path)
    h = put_service(ctx, "a", "sites", sites())
    write_manifest(ctx, "a", {"sites": table_entry([h], 60)})
    h2 = put_service(ctx, "b", "docs", [rec(str(i), {"SITE_CODE": f"S{(i % 50) + 1:05d}"}) for i in range(1, 100)])
    write_manifest(ctx, "b", {"docs": table_entry([h2], 99)})
    app.run(ctx, db_path=tmp_path / "db")
    rel = json.loads((ctx.out_dir("relations") / "b.json").read_text())
    (m,) = rel["measured"]
    assert m["parent"] == {"product": "a", "table": "sites", "column": "SITE_CODE"} and m["child"]["product"] == "b"


def test_a_committed_stage_manifest_whose_files_are_not_here_is_recorded_not_fatal(tmp_path):
    ctx = make_ctx(tmp_path)
    h = put_service(ctx, "p", "sites", sites())
    write_manifest(ctx, "p", {"sites": table_entry([h], 60)})
    absent = {
        "product": "other",
        "tables": {"t": {"dir": "t", "files": [{"name": "part-0000.parquet"}], "rows": 5, "columns": []}},
    }
    (ctx.out_dir("stage") / "other.json").parent.mkdir(parents=True, exist_ok=True)
    (ctx.out_dir("stage") / "other.json").write_text(json.dumps(absent))
    app.run(ctx, products=["p"], db_path=tmp_path / "db")
    rel = json.loads((ctx.out_dir("relations") / "p.json").read_text())
    assert rel["not_staged_here"] == ["other"] and "SITE_CODE" in rel["candidate_keys"]["sites"]
