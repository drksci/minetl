"""Related views (SPEC-MODEL 9.3): activities, measures, documents, parties and workings_summary, compiled from the
canonical layer and keyed by gold `ama_id`, partitioned like gold sites (<country>/<admin1>), sorted by (ama_id, id).

    uv run python -m ama.model.views        # writes ama://views/<view>/<country>/<admin1>.parquet

Withholding: a party whose `party_kind` is PERSON or UNKNOWN has its name null (party_kind_v1, decision M13); texts
marked `publish:false` never enter a view (none of these views carries narrative text); company report files are
references only. Commodity rows are one per (activity or measure, emit key): nothing is summed here.
"""

from __future__ import annotations

import collections
import io
import sys

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from .. import config, store as store_mod
from . import statements as S

WITHHELD_PARTY_KINDS = {"PERSON", "UNKNOWN"}

_s, _f, _d, _i = pa.string(), pa.float64(), pa.date32(), pa.int32()
SCHEMAS = {
    "activities": pa.schema(
        [
            ("ama_id", _s),
            ("activity_id", _s),
            ("activity_type", _s),
            ("period_type", _s),
            ("t_from", _d),
            ("t_to", _d),
            ("t_precision", _s),
            ("ore_type", _s),
            ("ore_amount_t", _f),
            ("ore_amount_m3", _f),
            ("commodity", _s),
            ("product_form", _s),
            ("amount", _f),
            ("unit", _s),
            ("amount_si", _f),
            ("recovered_grade", _f),
            ("grade_unit", _s),
            ("summary_of", _s),
            ("rank", _s),
            ("provenance", _s),
            ("confidence", pa.float32()),
            ("source_id", _s),
            ("record_id", _s),
        ]
    ),
    "measures": pa.schema(
        [
            ("ama_id", _s),
            ("measure_id", _s),
            ("category", _s),
            ("reporting_code", _s),
            ("as_at_year", _i),
            ("deposit_part", _s),
            ("ore_tonnage_t", _f),
            ("commodity", _s),
            ("amount", _f),
            ("unit", _s),
            ("amount_si", _f),
            ("grade", _f),
            ("grade_unit", _s),
            ("document_id", _s),
            ("provenance", _s),
            ("confidence", pa.float32()),
            ("source_id", _s),
            ("record_id", _s),
        ]
    ),
    "documents": pa.schema(
        [
            ("ama_id", _s),
            ("document_id", _s),
            ("system", _s),
            ("native_ref", _s),
            ("document_type", _s),
            ("title", _s),
            ("year", _i),
            ("authors", _s),
            ("citation_source", _s),
            ("url", _s),
            ("role", _s),
            ("licence", _s),
            ("source_id", _s),
            ("record_id", _s),
        ]
    ),
    "parties": pa.schema(
        [
            ("ama_id", _s),
            ("party_id", _s),
            ("name", _s),
            ("party_kind", _s),
            ("role", _s),
            ("valid_from", _d),
            ("valid_to", _d),
            ("via", _s),
            ("tenure_id", _s),
            ("source_id", _s),
            ("record_id", _s),
        ]
    ),
    "workings_summary": pa.schema(
        [
            ("ama_id", _s),
            ("working_type", _s),
            ("realm", _s),
            ("stated_presence", _s),
            ("stated_count", _i),
            ("positioned_count", _i),
            ("positioned_count_nearest", _i),
            ("min_depth_m", _f),
            ("max_depth_m", _f),
            ("remediated_count", _i),
            ("source_ids", pa.list_(_s)),
        ]
    ),
    "texts": pa.schema(
        [
            ("ama_id", _s),
            ("text_kind", _s),
            ("text", _s),
            ("source_id", _s),
            ("record_id", _s),
            ("provenance", _s),
            ("confidence", pa.float32()),
        ]
    ),
    "orientations": pa.schema(
        [
            ("ama_id", _s),
            ("structure", _s),
            ("measure", _s),
            ("degrees", _f),
            ("source_id", _s),
            ("provenance", _s),
            ("confidence", pa.float32()),
        ]
    ),
    "tenures": pa.schema(
        [
            ("ama_id", _s),
            ("tenure_id", _s),
            ("tenure_type", _s),
            ("number", _s),
            ("historic", pa.bool_()),
            ("valid_from", _d),
            ("valid_to", _d),
            ("source_id", _s),
        ]
    ),
    "doubtful": pa.schema(
        [
            ("ama_id", _s),
            ("attribute", _s),
            ("value", _f),
            ("unit", _s),
            ("check_id", _s),
            ("source_id", _s),
            ("record_id", _s),
        ]
    ),
}
WITHHELD_TEXT_NOTE = (
    "publish:false"  # PERSONAL NOTES and ABORIGINAL SIGNIFICANT SITE texts (SPEC-MODEL M14): never in a view
)
KEYS = {
    "activities": ["ama_id", "activity_id", "commodity"],
    "measures": ["ama_id", "measure_id", "commodity"],
    "documents": ["ama_id", "document_id", "role"],
    "parties": ["ama_id", "party_id", "via", "tenure_id", "role"],
    "workings_summary": ["ama_id", "working_type"],
    "texts": ["ama_id", "text_kind", "record_id", "text"],
    "orientations": ["ama_id", "structure", "measure", "degrees", "source_id"],
    "tenures": ["ama_id", "tenure_id"],
    "doubtful": ["ama_id", "attribute", "record_id", "value"],
}


def _read(st, path: str) -> pa.Table | None:
    uri = f"ama://canonical/{path}"
    return pq.read_table(io.BytesIO(st.read(uri))) if st.exists(uri) else None


def _all(st, prefix: str) -> pa.Table | None:
    ts = [
        pq.read_table(io.BytesIO(st.read(o.uri)))
        for o in sorted(st.list(f"ama://canonical/{prefix}"), key=lambda o: o.uri)
        if o.uri.endswith(".parquet")
    ]
    ts = [t for t in ts if t.num_rows]
    return pa.concat_tables(ts, promote_options="default") if ts else None


def _gold(gold_dir=None):
    gold_dir = gold_dir or config.DATA / "gold"
    sites = duckdb.sql(f"SELECT ama_id, country, admin1 FROM read_parquet('{gold_dir}/sites/*/*.parquet')").fetchall()
    members = dict(
        duckdb.sql(f"SELECT site_uid, ama_id FROM read_parquet('{gold_dir}/site_members.parquet')").fetchall()
    )
    feats = duckdb.sql(
        f"SELECT ama_id, feature_uid, feature_type, link_rule, depth_m, remediation_status, source_id FROM read_parquet('{gold_dir}/features/*/*.parquet') "
        "WHERE ama_id IS NOT NULL"
    ).fetchall()
    return {a: (c, r) for a, c, r in sites}, members, feats


def _stm_by_subject(t: pa.Table | None, kinds: set[str]) -> dict[str, list[dict]]:
    out = collections.defaultdict(list)
    if t is None:
        return out
    import pyarrow.compute as pc

    t = t.filter(pc.is_in(t.column("subject_kind").cast(pa.string()), pa.array(sorted(kinds))))
    for r in t.to_pylist():
        out[r["subject_id"]].append(r)
    return out


def compile_views(st=None, gold_dir=None) -> dict[str, pa.Table]:
    st = st or store_mod.open_store()
    site_place, member_of, feats = _gold(gold_dir)
    rel = _all(st, "relations/")
    rels = rel.to_pylist() if rel is not None else []
    stm = _all(st, "statements/")
    by = _stm_by_subject(stm, {"activity", "measure", "document"})
    site_stm = _stm_by_subject(stm, {"site"})
    acts = {r["activity_id"]: r for t in [_all(st, "activities/")] if t is not None for r in t.to_pylist()}
    meas = {r["measure_id"]: r for t in [_all(st, "measures/")] if t is not None for r in t.to_pylist()}
    docs = {
        r["document_id"]: r for t in [_read(st, "documents/au-qld.parquet")] if t is not None for r in t.to_pylist()
    }
    parties = {r["party_id"]: r for t in [_read(st, "parties/au-qld.parquet")] if t is not None for r in t.to_pylist()}
    sources = config.all_sources()

    def ama(site_uid):
        return member_of.get(site_uid)

    def src_of(record_id):  # ama://record/<jurisdiction>/<product>/<table>/<row>: the product
        parts = record_id.split("/") if record_id and record_id.startswith("ama://record/") else []
        return parts[4] if len(parts) > 4 else None

    def ev_src(evidence):  # a statement's or relation's evidence is "<product>/<table>/..."
        return (evidence or "").split("/", 1)[0] or None

    out = {k: [] for k in SCHEMAS}
    from_site: dict[str, list[dict]] = collections.defaultdict(list)
    out_of: dict[str, list[dict]] = collections.defaultdict(list)
    for r in rels:
        out_of[r["from_id"]].append(r)
    for r in rels:
        if r["relation"] in ("site_activity", "site_measure", "site_document", "site_tenure"):
            from_site[r["to_id"]].append(r)
    # activities
    for aid, a in sorted(acts.items()):
        rows = by.get(aid, [])
        ore = {s["q_unit"]: s["q_value"] for s in rows if s["attribute"] == "ore_amount" and s["rank"] != "deprecated"}
        items = collections.defaultdict(dict)
        for s in rows:
            if s["attribute"] in ("commodity_amount", "product_form", "recovered_grade"):
                items[(s["emit_key"] or "", s["of_term"])][s["attribute"]] = s
        per = [r for r in rows if r["attribute"] == "period"]
        for link in from_site.get(aid, []):
            g = ama(link["from_id"])
            if g is None:
                continue
            base = {
                "ama_id": g,
                "activity_id": aid,
                "activity_type": a["activity_type"],
                "period_type": a["period_type"],
                "t_from": a["t_from"],
                "t_to": a["t_to"],
                "t_precision": a["t_precision"],
                "ore_type": a["ore_type"],
                "ore_amount_t": ore.get("t"),
                "ore_amount_m3": ore.get("m3"),
                "summary_of": a["summary_of"],
                "rank": per[0]["rank"] if per else "normal",
                "provenance": "source",
                "confidence": per[0]["confidence"] if per else 1.0,
                "source_id": src_of(a["record_id"]),
                "record_id": a["record_id"],
            }
            if not items:
                out["activities"].append(base)
            for (ek, of), it in sorted(items.items(), key=lambda kv: (kv[0][0].zfill(4), kv[0][1] or "")):
                ca, pf, gr = it.get("commodity_amount"), it.get("product_form"), it.get("recovered_grade")
                out["activities"].append(
                    {
                        **base,
                        "commodity": of,
                        "product_form": pf["term_code"] if pf else None,
                        "amount": ca["q_value"] if ca else None,
                        "unit": ca["q_unit"] if ca else None,
                        "amount_si": ca["q_si"] if ca else None,
                        "recovered_grade": gr["q_value"] if gr else None,
                        "grade_unit": gr["q_unit"] if gr else None,
                        "provenance": (ca or pf or gr)["provenance"],
                        "confidence": (ca or pf or gr)["confidence"],
                    }
                )
    # measures
    for mid, m in sorted(meas.items()):
        rows = by.get(mid, [])
        ton = next((s for s in rows if s["attribute"] == "ore_tonnage"), None)
        doc = next((r["to_id"] for r in out_of.get(mid, []) if r["relation"] == "measure_document"), None)
        items = collections.defaultdict(dict)
        for s in rows:
            if s["attribute"] in ("commodity_amount", "grade"):
                items[(s["emit_key"] or "", s["of_term"])][s["attribute"]] = s
        for link in from_site.get(mid, []):
            g = ama(link["from_id"])
            if g is None:
                continue
            base = {
                "ama_id": g,
                "measure_id": mid,
                "category": m.get("category"),
                "reporting_code": m.get("reporting_code"),
                "as_at_year": m.get("as_at_year"),
                "deposit_part": next((s["x_text"] for s in rows if s["attribute"] == "deposit_part"), None),
                "ore_tonnage_t": ton["q_si"] if ton and ton["q_unit"] in ("t", "Mt") else None,
                "document_id": doc,
                "provenance": "source",
                "confidence": 1.0,
                "source_id": src_of(m["record_id"]),
                "record_id": m["record_id"],
            }
            if not items:
                out["measures"].append(base)
            for (ek, of), it in sorted(items.items(), key=lambda kv: (kv[0][0].zfill(4), kv[0][1] or "")):
                ca, gr = it.get("commodity_amount"), it.get("grade")
                out["measures"].append(
                    {
                        **base,
                        "commodity": of,
                        "amount": ca["q_value"] if ca else None,
                        "unit": ca["q_unit"] if ca else None,
                        "amount_si": ca["q_si"] if ca else None,
                        "grade": gr["q_value"] if gr else None,
                        "grade_unit": gr["q_unit"] if gr else None,
                    }
                )
    # documents: one row per (site, document, role)
    seen = set()
    for r in rels:
        if r["relation"] != "site_document":
            continue
        g, d = ama(r["from_id"]), docs.get(r["to_id"])
        if g is None or d is None or (g, d["document_id"], r["role"]) in seen:
            continue
        seen.add((g, d["document_id"], r["role"]))
        ds = {s["attribute"]: s for s in by.get(d["document_id"], [])}
        out["documents"].append(
            {
                "ama_id": g,
                "document_id": d["document_id"],
                "system": d["system"],
                "native_ref": d["native_ref"],
                "document_type": d["document_type"] or (ds.get("document_type") or {}).get("term_code"),
                "title": d["title"] or (ds.get("title") or {}).get("x_text"),
                "year": d["year"],
                "authors": (ds.get("authors") or {}).get("x_text"),
                "citation_source": (ds.get("citation_source") or {}).get("x_text"),
                "url": d.get("url"),
                "role": r["role"],
                "licence": (sources.get(r["evidence"].split("/")[0]) or {}).get("licence"),
                "source_id": ev_src(r["evidence"]),
                "record_id": r["record_id"],
            }
        )
    # parties: via tenure (site -> tenure -> party) and via activity (site -> activity -> party)
    seen = set()
    for r in rels:
        if r["relation"] not in ("site_tenure", "site_activity"):
            continue
        g = ama(r["from_id"])
        if g is None:
            continue
        for pr in out_of.get(r["to_id"], []):
            if pr["relation"] not in ("tenure_party", "activity_party"):
                continue
            p = parties.get(pr["to_id"])
            if p is None:
                continue
            via = "tenure" if pr["relation"] == "tenure_party" else "activity"
            k = (g, p["party_id"], via, r["to_id"] if via == "tenure" else None, pr["role"])
            if k in seen:
                continue
            seen.add(k)
            a = acts.get(r["to_id"]) if via == "activity" else None
            out["parties"].append(
                {
                    "ama_id": g,
                    "party_id": p["party_id"],
                    "name": None if p["party_kind"] in WITHHELD_PARTY_KINDS else p["name"],
                    "party_kind": p["party_kind"],
                    "role": pr["role"],
                    "valid_from": a["t_from"] if a else None,
                    "valid_to": a["t_to"] if a else None,
                    "via": via,
                    "tenure_id": r["to_id"] if via == "tenure" else None,
                    "source_id": ev_src(pr["evidence"]),
                    "record_id": pr["record_id"],
                }
            )
    # workings summary: stated presence and counts (site statements) beside positioned workings (gold features)
    vocab = config.ontology().get("working_type", {}).get("terms", {})
    ws: dict[tuple, dict] = {}

    def cell(g, wt):
        return ws.setdefault(
            (g, wt),
            {
                "ama_id": g,
                "working_type": wt,
                "realm": (vocab.get(wt) or {}).get("realm"),
                "stated_presence": "UNKNOWN",
                "stated_count": None,
                "positioned_count": 0,
                "positioned_count_nearest": 0,
                "min_depth_m": None,
                "max_depth_m": None,
                "remediated_count": 0,
                "source_ids": [],
            },
        )

    def cite(c, source_id):  # the products a row's values came from, sorted and distinct
        if source_id and source_id not in c["source_ids"]:
            c["source_ids"] = sorted(c["source_ids"] + [source_id])

    for sid, rows in site_stm.items():
        g = ama(sid)
        if g is None:
            continue
        for s in rows:
            if (
                s["attribute"] not in ("working_presence", "working_count")
                or s["rank"] == "deprecated"
                or not s["of_term"]
            ):
                continue
            c = cell(g, s["of_term"].split(":", 1)[1])
            cite(c, ev_src(s["evidence"]))
            if s["attribute"] == "working_presence":
                if s["term_code"] == "PRESENT" or c["stated_presence"] == "UNKNOWN":
                    c["stated_presence"] = s["term_code"]  # presence unions (the 22 repeated Workings rows)
            elif s["q_value"] is not None:
                c["stated_count"] = max(c["stated_count"] or 0, int(s["q_value"]))  # counts take the maximum
    for g, fid, ftype, rule, depth, rem, fsrc in feats:
        c = cell(g, ftype or "OTHER")
        cite(c, fsrc)
        if rule == "ref":
            c["positioned_count"] += 1
        else:
            c["positioned_count_nearest"] += 1
        if depth is not None:
            c["min_depth_m"] = depth if c["min_depth_m"] is None else min(c["min_depth_m"], depth)
            c["max_depth_m"] = depth if c["max_depth_m"] is None else max(c["max_depth_m"], depth)
        c["remediated_count"] += rem == "REMEDIATED"
    out["workings_summary"] = list(ws.values())
    # texts (narrative, withholding applied), orientations, doubtful values (statements a check failed)
    for sid, rows in site_stm.items():
        g = ama(sid)
        if g is None:
            continue
        for s_ in rows:
            src = (s_["evidence"] or "").split("/", 1)[0] or None
            if (
                s_["attribute"] == "narrative"
                and s_["rank"] != "deprecated"
                and s_["note"] != WITHHELD_TEXT_NOTE
                and s_["x_text"]
            ):
                out["texts"].append(
                    {
                        "ama_id": g,
                        "text_kind": s_["x_kind"],
                        "text": s_["x_text"],
                        "source_id": src,
                        "record_id": s_["record_id"],
                        "provenance": s_["provenance"],
                        "confidence": s_["confidence"],
                    }
                )
            elif s_["attribute"] == "orientation" and s_["rank"] != "deprecated" and s_["q_value"] is not None:
                out["orientations"].append(
                    {
                        "ama_id": g,
                        "structure": (s_["of_term"] or "").split(":", 1)[-1] or None,
                        "measure": s_["emit_key"],
                        "degrees": s_["q_value"],
                        "source_id": src,
                        "provenance": s_["provenance"],
                        "confidence": s_["confidence"],
                    }
                )
            for c in s_["checks_failed"] or []:
                out["doubtful"].append(
                    {
                        "ama_id": g,
                        "attribute": s_["attribute"],
                        "value": s_["q_value"],
                        "unit": s_["q_unit"],
                        "check_id": c,
                        "source_id": src,
                        "record_id": s_["record_id"],
                    }
                )
    tens = {r["tenure_id"]: r for t in [_all(st, "tenures/")] if t is not None for r in t.to_pylist()}
    seen = set()
    for r in rels:
        if (
            r["relation"] != "site_tenure"
            or (g := ama(r["from_id"])) is None
            or (t := tens.get(r["to_id"])) is None
            or (g, t["tenure_id"]) in seen
        ):
            continue
        seen.add((g, t["tenure_id"]))
        out["tenures"].append(
            {
                "ama_id": g,
                "tenure_id": t["tenure_id"],
                "tenure_type": t["tenure_type"],
                "number": t["number"],
                "historic": t["historic"],
                "valid_from": r["valid_from"],
                "valid_to": r["valid_to"],
                "source_id": (r["evidence"] or "").split("/", 1)[0] or None,
            }
        )
    res = {}
    for k, rows in out.items():
        res[k] = S.table(rows, SCHEMAS[k], KEYS[k])
    res["_place"] = site_place
    return res


def write_views(views: dict[str, pa.Table], st=None) -> dict[str, int]:
    """ama://views/<view>/<country>/<admin1>.parquet (a site with no region in `_`/`_`, as gold)."""
    st = st or store_mod.open_store()
    place = views["_place"]
    out = {}
    for name, t in views.items():
        if name.startswith("_"):
            continue
        parts = collections.defaultdict(list)
        for i, a in enumerate(t.column("ama_id").to_pylist()):
            c, r = place.get(a, (None, None))
            parts[(c or "_", r or "_")].append(i)
        for (c, r), idx in sorted(parts.items()):
            part = t.take(pa.array(idx, pa.int64()))
            body = S.to_parquet_bytes(part)
            st.write(f"ama://views/{name}/{c}/{r}.parquet", body)
            d = (
                config.DATA / "gold" / "views" / name / c
            )  # committed beside gold: pages and the explorer read them (SPEC-MODEL 9.3)
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{r}.parquet").write_bytes(body)
            out[f"{name}/{c}/{r}"] = part.num_rows
    return out


def main(argv: list[str] | None = None) -> int:
    v = compile_views()
    w = write_views(v)
    for name in SCHEMAS:
        print(f"views: {name} rows={v[name].num_rows} sites={len(set(v[name].column('ama_id').to_pylist()))}")
    print(f"views: files={len(w)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


def coverage_table(gold_dir=None) -> list[tuple[str, str, str]]:
    """SPEC-MODEL 12 recomputed from the built canonical layer and views: (measure, today, after) over the gold sites
    with a Queensland MINOCC member. Reads the local `canonical/` and `views/` folders."""
    gold_dir = gold_dir or config.DATA / "gold"
    can, vw = config.ROOT / "canonical", config.ROOT / "views"
    con = duckdb.connect()
    con.execute(f"CREATE VIEW sites AS SELECT * FROM read_parquet('{gold_dir}/sites/*/*.parquet')")
    con.execute(f"CREATE VIEW mem AS SELECT * FROM read_parquet('{gold_dir}/site_members.parquet')")
    con.execute("CREATE TABLE q AS SELECT DISTINCT ama_id FROM mem WHERE source_id = 'au_qld_minocc'")
    con.execute(
        f"CREATE VIEW stm AS SELECT s.*, m.ama_id FROM read_parquet('{can}/statements/*/*.parquet', union_by_name=true) s "
        "JOIN mem m ON m.site_uid = s.subject_id WHERE s.subject_kind = 'site' AND s.rank <> 'deprecated'"
    )
    con.execute(f"CREATE VIEW rel AS SELECT * FROM read_parquet('{can}/relations/*.parquet')")
    for v in SCHEMAS:
        con.execute(f"CREATE VIEW v_{v} AS SELECT * FROM read_parquet('{vw}/{v}/*/*.parquet')")
    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    n = lambda where: one(f"SELECT count(DISTINCT ama_id) FROM stm WHERE ama_id IN (SELECT ama_id FROM q) AND {where}")  # noqa: E731
    rows = []
    today_depth = one("SELECT count(*) FROM sites WHERE ama_id IN (SELECT ama_id FROM q) AND depth_m IS NOT NULL")
    rows.append(("Sites with a depth", f"{today_depth:,}", f"{n("attribute = 'depth_m'"):,}"))
    rows.append(
        (
            "Sites with any working type stated",
            "0",
            f"{n("attribute = 'working_presence' AND term_code = 'PRESENT'"):,}",
        )
    )
    per = []
    for wt in (
        "SHAFT",
        "ADIT",
        "OPEN_CUT",
        "UNDERGROUND_UNSPECIFIED",
        "PIT",
        "TRENCH",
        "STOPE",
        "DECLINE",
        "INCLINE",
        "DREDGE",
        "SURFACE_UNSPECIFIED",
    ):
        per.append(
            f"{wt.lower()} {n(f"attribute = 'working_presence' AND term_code = 'PRESENT' AND of_term = 'working_type:{wt}'"):,}"
        )
    rows.append(("by working type (stated present)", "0", "; ".join(per)))
    lt = one(
        f"SELECT count(DISTINCT ama_id) FROM read_parquet('{gold_dir}/features/*/*.parquet') WHERE ama_id IN (SELECT ama_id FROM q)"
    )
    ref_new = one(
        "SELECT count(DISTINCT m.ama_id) FROM rel r JOIN mem m ON m.site_uid = r.from_id WHERE r.relation = 'site_working' AND r.link_rule = 'ref' "
        "AND r.to_id NOT LIKE 'au_qld_mineopenings:%' AND m.ama_id IN (SELECT ama_id FROM q)"
    )
    ref_all = one(
        "SELECT count(DISTINCT m.ama_id) FROM rel r JOIN mem m ON m.site_uid = r.from_id WHERE r.relation = 'site_working' AND r.link_rule = 'ref' "
        "AND m.ama_id IN (SELECT ama_id FROM q)"
    )
    rows.append(
        (
            "Sites with linked positioned workings",
            f"{lt:,}",
            f"{lt:,} today; by reference {ref_all:,} in total, {ref_new:,} through the new layers (before nearest links)",
        )
    )
    va = lambda where: one(
        f"SELECT count(DISTINCT ama_id) FROM v_activities WHERE ama_id IN (SELECT ama_id FROM q) AND {where}"
    )  # noqa: E731
    hp = one("SELECT count(*) FROM sites WHERE ama_id IN (SELECT ama_id FROM q) AND has_production")
    rows.append(
        (
            "Sites with production records",
            f"{hp:,} (has_production true)",
            f"{va("activity_type = 'PRODUCTION' AND period_type <> 'SUMMARY_TOTAL'"):,}; "
            f"{va("activity_type = 'PRODUCTION' AND (coalesce(amount, 0) > 0 OR coalesce(ore_amount_t, 0) > 0 OR coalesce(ore_amount_m3, 0) > 0)"):,} with an amount",
        )
    )
    rows.append(("Sites with mining periods", "0", f"{va("activity_type = 'MINING_PERIOD'"):,}"))
    rows.append(
        (
            "Sites with resource or reserve estimates",
            "0",
            f"{one('SELECT count(DISTINCT ama_id) FROM v_measures WHERE ama_id IN (SELECT ama_id FROM q)'):,} "
            f"({one('SELECT count(DISTINCT measure_id) FROM v_measures WHERE ama_id IN (SELECT ama_id FROM q)'):,} estimates)",
        )
    )
    vd = lambda where: one(
        f"SELECT count(DISTINCT ama_id) FROM v_documents WHERE ama_id IN (SELECT ama_id FROM q) AND {where}"
    )  # noqa: E731
    rows.append(
        (
            "Sites with references",
            "0",
            f"{vd('TRUE'):,} (BR citations {vd("system = 'minocc-br'"):,}; company reports {vd("system = 'qdex'"):,})",
        )
    )
    rows.append(
        (
            "Report links (company report numbers)",
            "0",
            f"{one("SELECT count(DISTINCT document_id) FROM v_documents WHERE system = 'qdex' AND ama_id IN (SELECT ama_id FROM q)"):,} distinct CRs over {vd("system = 'qdex'"):,} sites",
        )
    )
    rows.append(("Sites with host rock", "0", f"{n("attribute IN ('host_unit', 'host_age', 'host_lithology')"):,}"))
    rows.append(
        (
            "Sites with a deposit model (general / detailed)",
            "0",
            f"{n("attribute = 'deposit_model'"):,} / {n("attribute = 'deposit_model_detail'"):,}",
        )
    )
    rows.append(("Sites with a mineralisation age", "0", f"{n("attribute = 'mineralisation_age'"):,}"))
    vp = lambda via: one(
        f"SELECT count(DISTINCT ama_id) FROM v_parties WHERE ama_id IN (SELECT ama_id FROM q) AND via = '{via}'"
    )  # noqa: E731
    rows.append(("Sites with explorer companies / tenure holders", "0", f"{vp('activity'):,} / {vp('tenure'):,}"))
    rows.append(
        (
            "Sites with narrative text",
            "0 (description only)",
            f"{n("value_type = 'text' AND attribute = 'narrative' AND coalesce(note, '') <> 'publish:false'"):,}",
        )
    )
    coal = one(
        f"SELECT count(*) FROM read_parquet('{can}/sites/au_qld_miningresources.parquet') WHERE namespace = 'au_qld_coal'"
    )
    own = one(
        f"SELECT count(*) FROM read_parquet('{can}/sites/au_qld_minocc_db.parquet') WHERE namespace = 'au_qld_minocc_db'"
    )
    rows.append(("New sites", "", f"{coal:,} coal site records (attach-only); {own:,} from the 2017 release only"))
    nw = dict(
        con.execute(
            f"SELECT namespace, count(*) FROM read_parquet('{can}/workings/au_qld_abandonedmines.parquet') GROUP BY 1"
        ).fetchall()
    )
    new = sum(v for k, v in nw.items() if k != "au_qld_mineopenings")
    rows.append(
        (
            "New workings",
            "",
            f"{new:,} (" + ", ".join(f"{k} {v:,}" for k, v in sorted(nw.items()) if k != "au_qld_mineopenings") + ")",
        )
    )
    return rows
