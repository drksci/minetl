"""Generate the data the minetl site bundles until Hugging Face editions exist.

Reads the catalogue (catalog/sources, catalog/mappings, catalog/crosswalks, catalog/ontology, catalog/model,
catalog/models, catalog/countries.yaml), the proposed mappings under docs/ontology-proposed, and minetl's own
extraction output, `.minetl/source/<id>/data.parquet` (`uv run minetl extract <id>`), for raw row counts and
samples. minetl writes no harmonised table yet, so harmonised counts and values are absent until it does.
Writes apps/minetl/src/data/:

  snapshot.json            the status manifest, same shape as manifest/status.json on the Hub (src/lib/manifest.ts)
  catalog.json             sources, tables, datasets and headline counts for the index
  ontology.json            entities, attributes, relations, vocabularies (without terms), checks and rules
  vocabularies/<id>.json   one vocabulary with its terms
  tables/<key>.json        one table's schema
  sources/<id>.json        one source: overview, mapping, crosswalk provenance, rules, sample records

Run from the repository root: `uv run python apps/minetl/scripts/build_snapshot.py`; then
`node apps/minetl/scripts/postprocess.ts` names countries and adds the highlighted YAML. Prints aggregates only.
"""
from __future__ import annotations

import csv
import json
import re
import shutil
from collections import Counter
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "apps" / "minetl" / "src" / "data"
CAT = ROOT / "catalog"
# minetl's local run root (src/minetl/cli.py `extract --out`): the source layer, one Parquet file per source.
RAW = ROOT / ".minetl" / "source"

# Source ids with a pipeline slice under way (docs/minetl/BACKLOG.md; D163: both Queensland MINOCC distributions).
IN_PROGRESS = {"au_qld_minocc", "au_qld_minocc_db"}
SAMPLE_ROWS = 5
MAP_POINTS = 3000  # site positions sampled for a source page's map
ID_RE = re.compile(r"^([a-z]{2})_([a-z0-9]+)_([a-z0-9_]+)$")


def urn_path(source_id: str) -> str:
    """au_qld_minocc_db -> au/qld/minocc-db (IDENTIFIERS.md section 2). Mirrors src/lib/ids.ts."""
    m = ID_RE.match(source_id)
    if not m:
        raise ValueError(f"source id {source_id!r} is not <country>_<region>_<dataset>")
    country, region, dataset = m.groups()
    return f"{country}/{region}/{dataset.replace('_', '-')}"


def table_key(table_id: str) -> str:
    """A table URN id as a file name: sources/au/qld/minocc/harmonised -> sources~au~qld~minocc~harmonised."""
    return table_id.replace("/", "~")


def load(path: Path):
    return yaml.safe_load(path.read_text())


def write(rel: str, value) -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, indent=1, ensure_ascii=False, default=str) + "\n")


def plain(v):
    """A YAML or Parquet value as JSON: dates and other objects become strings."""
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return str(v)


# ---------------------------------------------------------------------------------------------- jurisdictions
COUNTRIES = load(CAT / "countries.yaml")


def country_name(code: str, entry: dict) -> str:
    """catalog/countries.yaml first, then the source entry's own `country_name`, then the bare code (counted, printed)."""
    name = (COUNTRIES.get(code) or {}).get("name") or entry.get("country_name")
    if not name:
        UNNAMED.add(code)
    return name or code


def admin1_name(country: str, code: str | None, entry: dict) -> str | None:
    if not code:
        return None
    name = ((COUNTRIES.get(country) or {}).get("admin1") or {}).get(code) or entry.get("admin1_name")
    if not name:
        UNNAMED.add(code)
    return name or code


UNNAMED: set[str] = set()
SKIPPED: list[str] = []


def catalogue_sources() -> dict[str, dict]:
    """Every source the catalogue lists, generically: catalog/sources/*.yaml (one file per country) are `primary`;
    enrichment sources, wherever the catalogue keeps them (catalog/enrich/sources/*.yaml or catalog/sources/enrich/*.yaml),
    are `enrichment`. A file may say `role:` per entry; that wins."""
    out: dict[str, dict] = {}
    groups = [("primary", sorted((CAT / "sources").glob("*.yaml"))),
              ("enrichment", sorted((CAT / "enrich" / "sources").glob("*.yaml")) + sorted((CAT / "sources" / "enrich").glob("*.yaml")))]
    for role, files in groups:
        for p in files:
            for sid, e in (load(p) or {}).items():
                if not isinstance(e, dict):
                    continue
                out[sid] = {"role": role} | e
    return out


# ---------------------------------------------------------------------------------------------- ontology
VOCAB_FILES = sorted(p for p in (CAT / "ontology").glob("*.yaml") if p.stem not in {"attributes", "derivations"})
PHYS = load(CAT / "ontology" / "attributes.yaml")          # physical columns of silver (harmonised) and gold (registry)
MODEL = load(CAT / "model" / "attributes.yaml")            # the ontology's attributes, per entity
KINDS = load(CAT / "model" / "kinds.yaml")
RULES = load(CAT / "model" / "rules.yaml")
DERIV = load(CAT / "ontology" / "derivations.yaml")
SCALES = load(CAT / "models" / "scales.yaml")
PROVENANCE = PHYS.get("provenance_labels") or {}

ENTITY_LABEL = {"working": "Feature", "tenure": "Tenement"}


def vocab_urn_id(vid: str) -> str:
    return vid.replace("_", "-")


def vocabularies() -> list[dict]:
    out = []
    for p in VOCAB_FILES:
        v = load(p)
        terms = []
        for code, t in (v.get("terms") or {}).items():
            t = t or {}
            label = t.get("label") or t.get("name") or str(code)
            group = t.get("group") or t.get("category")
            extra = {k: plain(x) for k, x in t.items() if k not in {"label", "name", "description", "group", "category"}}
            terms.append({"code": str(code), "label": str(label), "description": t.get("description"), "group": plain(group), "extra": extra})
        out.append({
            "id": v.get("name") or p.stem,
            "urn_id": vocab_urn_id(v.get("name") or p.stem),
            "label": v.get("label") or p.stem,
            "description": v.get("description"),
            "version": plain(v.get("version")),
            "group": plain(v.get("group")) if isinstance(v.get("group"), dict) else None,
            "terms": terms,
        })
    return out


def checks_by_attribute() -> dict[str, list[str]]:
    """Checks name the attribute they apply to in free text (`applies_to: depth_m (site)`); attributes also list theirs."""
    by: dict[str, list[str]] = {}
    for c in RULES.get("checks") or []:
        head = str(c.get("applies_to", "")).split(" ")[0].rstrip(",")
        by.setdefault(head, []).append(c["id"])
    return by


def allowed_provenance(a: dict) -> list[str]:
    """D77 value model: a statement is `source` when a publisher states it, `derived` when a rule reads it from the
    publisher's text, `inferred` when estimated (D145). Core and key columns are identity, not statements."""
    if a.get("role") == "key" or a.get("storage") in {"core", "record"}:
        return ["source"] if a.get("role") != "key" else []
    if a.get("storage") == "view":
        return ["derived"]
    codes = ["source", "derived"]
    if a.get("storage") == "statement":
        codes.append("inferred")
    return codes


def ontology(vocabs: list[dict]) -> dict:
    vocab_ids = {v["id"] for v in vocabs}
    by_check = checks_by_attribute()
    rules_by_output: dict[str, list[str]] = {}
    for r in (RULES.get("rules") or []) + (DERIV.get("rules") or []):
        outs = r.get("output") or []
        for o in outs if isinstance(outs, list) else [outs]:
            rules_by_output.setdefault(str(o).split(" ")[0], []).append(r["id"])
    entities = []
    for eid, e in KINDS["entity_kinds"].items():
        if eid == "term":
            continue
        attrs = []
        for a in MODEL["attributes"]:
            if a["entity"] != eid:
                continue
            vocab = a.get("vocabulary")
            checks = sorted(set((a.get("checks") or []) + by_check.get(a["id"], [])))
            derivs = sorted(set(([a["derivation"]] if a.get("derivation") else []) + rules_by_output.get(a["id"], [])))
            attrs.append({
                "id": a["id"],
                "type": a.get("value_type") or ("key" if a.get("role") == "key" else a.get("storage")),
                "storage": a.get("storage"),
                "role": a.get("role"),
                "required": a.get("role") == "key",
                "cardinality": a.get("cardinality") or ("one" if a.get("storage") == "core" else None),
                "vocabulary": vocab if vocab in vocab_ids else None,
                "vocabulary_note": vocab if vocab and vocab not in vocab_ids else None,
                "per_term": a.get("per_term"),
                "unit": plain(a.get("unit")),
                "facet_edges": plain((a.get("facet") or {}).get("edges")),
                "checks": checks,
                "rules": derivs,
                "provenance": allowed_provenance(a),
                "standard": a.get("standard"),
                "relation": a.get("relation"),
                "note": a.get("note"),
            })
        entities.append({
            "id": eid,
            "label": ENTITY_LABEL.get(eid, eid.capitalize()),
            "id_kind": e.get("id_kind"),
            "identity": e.get("identity"),
            "standard": e.get("standard") or [],
            "attributes": attrs,
        })
    relations = []
    for rid, r in KINDS["relation_kinds"].items():
        roles = r.get("roles")
        relations.append({
            "id": rid, "from": r["from"], "to": r["to"],
            "roles": roles if isinstance(roles, list) else [],
            "roles_vocabulary": roles if isinstance(roles, str) else None,
            "period": bool(r.get("period")),
        })
    checks = [{"id": c["id"], "applies_to": c.get("applies_to"), "rule": c.get("rule"), "on_fail": plain(c.get("on_fail"))} for c in RULES.get("checks") or []]
    # A rule may be registered in derivations.yaml and referenced again in model/rules.yaml: one entry, fields merged.
    merged: dict[str, dict] = {}
    for r in (DERIV.get("rules") or []) + (RULES.get("rules") or []):
        cur = merged.setdefault(r["id"], {"id": r["id"], "kind": None, "output": None, "inputs": [], "reliability": None, "rule": None})
        cur["kind"] = cur["kind"] or r.get("kind")
        cur["output"] = cur["output"] or plain(r.get("output"))
        cur["inputs"] = cur["inputs"] or plain(r.get("inputs") or [])
        cur["reliability"] = cur["reliability"] if cur["reliability"] is not None else r.get("reliability")
        cur["rule"] = cur["rule"] or r.get("rule") or r.get("note")
    rules = [r | {"kind": r["kind"] or "derivation"} for r in merged.values()]
    return {
        "entities": entities,
        "relations": relations,
        "vocabularies": [{k: v[k] for k in ("id", "urn_id", "label", "description", "version")}
                         | {"terms": len(v["terms"]), "codes": [{"code": t["code"], "label": t["label"]} for t in v["terms"][:8]]} for v in vocabs],
        "checks": checks,
        "rules": rules,
        "provenance": PROVENANCE,
        "scales": [{"id": k, "label": s.get("label"), "question": s.get("question"), "model": s.get("model")} for k, s in (SCALES.get("scales") or {}).items()],
    }


# ---------------------------------------------------------------------------------------------- tables
MODEL_IDS = {(a["entity"], a["id"]) for a in MODEL["attributes"]}
# Plain names of the site attributes, for a reader: the label the model gives, else the id in words.
SITE_LABEL = {a["id"]: a.get("label") or a["id"].replace("_", " ") for a in MODEL["attributes"] if a.get("entity", "site") == "site"}
POSITION_PART = {"lon": ("number", "longitude"), "lat": ("number", "latitude"), "coord_accuracy_m": ("number", "accuracy, m")}


def phys_columns(layer: str, entity: str = "site") -> list[dict]:
    """The columns of a harmonised (silver) or registry (gold) table of one entity, from catalog/ontology/attributes.yaml."""
    out = []
    for a in PHYS["attributes"]:
        if layer not in (a.get("tables") or []) or a.get("entity", "site") != entity:
            continue
        cols = a.get("columns") or [a["id"]]
        for c in cols:
            typ, part = (POSITION_PART.get(c) or (a.get("type"), None)) if len(cols) > 1 else (a.get("type"), None)
            out.append({
                "name": c, "attribute": a["id"] if (a.get("entity", "site"), a["id"]) in MODEL_IDS else None, "entity": a.get("entity"), "label": f"{a.get('label')} ({part})" if part else a.get("label"),
                "type": typ, "role": a.get("role", "attribute"),
                "vocabulary": a.get("vocabulary"), "unit": plain(a.get("unit")),
                "unknown_value": a.get("unknown_value"),
                "companions": a.get("role", "attribute") == "attribute" and c == cols[0],
                "survivorship": a.get("survivorship") if layer == "gold" else None,
                "facet_edges": plain((a.get("facet") or {}).get("edges")),
            })
    return out


def parquet_schema(glob: str) -> tuple[list[tuple[str, str]], int]:
    con = duckdb.connect()
    rel = con.sql(f"select * from read_parquet('{glob}', union_by_name=true)")
    cols = list(zip(rel.columns, [str(t) for t in rel.types]))
    rows = con.execute(f"select count(*) from read_parquet('{glob}', union_by_name=true)").fetchall()[0][0]
    return cols, rows


# ---------------------------------------------------------------------------------------------- sources
def mapping_files(sid: str) -> list[Path]:
    return sorted(p for p in (CAT / "mappings").glob(f"{sid}*.yaml") if p.stem == sid or p.stem.startswith(sid + "."))


def mapping_rows(m: dict) -> list[dict]:
    rows = []
    for target, f in (m.get("fields") or {}).items():
        f = f or {}
        src = f.get("from")
        op = f.get("op") or "copy"
        detail = []
        if f.get("map"):
            detail.append(f"map {f['map']}")
        if f.get("rule"):
            detail.append(f"rule {f['rule']}" + (f" ({f['select']})" if f.get("select") else ""))
        if f.get("sep"):
            detail.append(f"split on {f['sep']!r}")
        if f.get("null_values"):
            detail.append("null " + ", ".join(map(str, f["null_values"])))
        rng = None
        if f.get("min_valid") is not None or f.get("max_valid") is not None:
            rng = [f.get("min_valid"), f.get("max_valid")]
        rows.append({
            "target": target, "label": SITE_LABEL.get(target, target.replace("_", " ")), "from": plain(src), "op": op, "detail": "; ".join(detail) or None,
            "confidence": f.get("confidence"), "pinned": bool(f.get("pinned")), "range": rng,
            "map_size": len((m.get("maps") or {}).get(f.get("map"), {}) or {}) if f.get("map") else None,
        })
    for target, value in (m.get("constants") or {}).items():
        rows.append({"target": target, "label": SITE_LABEL.get(target, target.replace("_", " ")), "from": None, "op": "constant", "detail": str(value), "confidence": 1.0, "pinned": False, "range": None, "map_size": None})
    return rows


def crosswalks(sid: str) -> list[dict]:
    out = []
    for p in sorted((CAT / "crosswalks").glob(f"{sid}.*.sssom.tsv")):
        meta: dict[str, str] = {}
        lines = p.read_text().splitlines()
        body = [ln for ln in lines if not ln.startswith("#")]
        for ln in lines:
            if ln.startswith("# ") and ":" in ln and not ln.startswith("#   "):
                k, _, v = ln[2:].partition(":")
                meta[k.strip()] = v.strip().strip('"')
        rows = list(csv.DictReader(body, delimiter="\t"))
        out.append({
            "file": f"catalog/crosswalks/{p.name}",
            "field": p.name[len(sid) + 1:].removesuffix(".sssom.tsv"),
            "object": meta.get("object_source"),
            "rows": len(rows),
            "justification": dict(Counter(r.get("mapping_justification", "") for r in rows)),
            "authors": dict(Counter(r.get("author_id", "") for r in rows)),
            "no_term": sum(1 for r in rows if "NoTermFound" in (r.get("object_id") or "")),
        })
    return out


def samples(sid: str, mapping: list[dict], key: str | None) -> dict | None:
    """Up to five records of minetl's extraction: the publisher's value of each single-column mapped field, with the
    attribute it maps to. The harmonised value is null until minetl writes a harmonised table."""
    raw = RAW / sid / "data.parquet"
    if not raw.is_file():
        return None
    con = duckdb.connect()
    cols = set(con.sql(f"select * from read_parquet('{raw}')").columns)
    # Skip the verbatim *_raw copies: they repeat the publisher's value.
    pairs = [(r["from"], r["target"]) for r in mapping if isinstance(r["from"], str) and r["from"] in cols and not r["target"].endswith("_raw")][:10]
    if not pairs:
        return None
    key = key if key in cols else None
    sel = ", ".join(f'"{f}"' for f, _ in pairs)
    filled = " + ".join(f'(case when "{f}" is null then 0 else 1 end)' for f, _ in pairs)
    order = f"{filled} desc" + (f', hash(cast("{key}" as varchar))' if key else "")
    ident = f'cast("{key}" as varchar)' if key else "null"
    q = f"select {ident}, {sel} from read_parquet('{raw}') order by {order} limit {SAMPLE_ROWS}"
    records = [{"native_id": None if row[0] is None else str(row[0]), "values": [{"raw": plain(v), "harmonised": None} for v in row[1:]]}
               for row in con.execute(q).fetchall()]
    return {"fields": [{"from": f, "target": t, "label": SITE_LABEL.get(t, t.replace("_", " "))} for f, t in pairs], "records": records}


# ---------------------------------------------------------------------------------------------- harmonised
def statements(sid: str):
    """minetl's statements for a source: the job's output when it ran (`uv run minetl harmonise`), else, for the
    service distribution, minetl's own harmonise_service over the extracted file (the registry needs both distributions,
    so the job cannot run without the database). None when neither exists."""
    done = ROOT / ".minetl" / "harmonised" / sid / "statements.parquet"
    if done.is_file():
        import pyarrow.parquet as pq
        return pq.read_table(done), json.loads((done.parent / "coverage.json").read_text()), "job"
    raw = RAW / sid / "data.parquet"
    if sid != "au_qld_minocc" or not raw.is_file():
        return None
    from minetl.jobs.harmonise import _coverage_json, retrieval_time
    from minetl.sources.catalogue import load_entry
    from minetl.sources.crosswalk import Vocabularies
    from minetl.sources.harmonise import harmonise_service
    from minetl.core.arrow import read_parquet
    entry = load_entry(CAT, sid)
    result = harmonise_service(read_parquet(raw), load(CAT / "mappings" / f"{sid}.yaml"), source_id=sid, native_id=entry.native_id,
                               retrieved_at=retrieval_time(ROOT / ".minetl", sid, [raw]), vocabs=Vocabularies(CAT))
    return result.statements, json.loads(_coverage_json(result)), "service"


def show_value(r: dict) -> str | None:
    """A statement's value in plain text."""
    t = r["value_type"]
    if t == "text":
        return r["v_text"]
    if t == "number":
        if r["v_num"] is None and r["v_num_min"] is not None:
            v = f"{plain(r['v_num_min'])} to {plain(r['v_num_max'])}"
        else:
            v = str(plain(r["v_num"]))
        return " ".join(x for x in (r["v_qualifier"], v, r["v_unit"]) if x)
    if t == "term":
        return r["v_term_code"]
    if t == "position":
        acc = f" (±{plain(r['v_accuracy_m'])} m)" if r["v_accuracy_m"] is not None else ""
        return f"{r['v_lat']:.5f}, {r['v_lon']:.5f}{acc}"
    if t == "period":
        return " to ".join(x for x in (r["v_start"], r["v_end"]) if x) or None
    if t == "ref":
        return f"{r['v_ref_kind']} {r['v_ref_key']}"
    return None


def harmonised_view(sid: str, raw_rows: int | None) -> dict | None:
    """What a source page shows of minetl's harmonised output: real records traced field by field, coverage per
    attribute, worked examples per rule, and the publisher's values that found no term."""
    got = statements(sid)
    if got is None:
        return None
    table, coverage, how = got
    con = duckdb.connect()
    con.register("st", table)
    raw = RAW / sid / "data.parquet"
    sites = con.execute("select count(distinct site_key) from st").fetchone()[0]
    # Five records with the most statements, the same five every build.
    keys = [k for (k,) in con.execute("select site_key from st group by site_key order by count(*) desc, hash(site_key) limit 5").fetchall()]
    cols = [d[0] for d in con.execute("select * from st limit 0").description]
    raw_cols = set(con.sql(f"select * from read_parquet('{raw}')").columns) if raw.is_file() else set()
    records = []
    for k in keys:
        rows = [dict(zip(cols, r)) for r in con.execute("select * from st where site_key = ? order by source_row, source_column, attribute", [k]).fetchall()]
        row_no = rows[0]["source_row"] if rows else None
        raw_vals = {}
        if raw.is_file() and row_no is not None:
            one = con.execute(f"select * from (select row_number() over () - 1 as _r, * from read_parquet('{raw}')) where _r = ?", [row_no]).fetchone()
            names = ["_r"] + [c for c in con.sql(f"select * from read_parquet('{raw}')").columns]
            raw_vals = {n: plain(v) for n, v in zip(names, one or [])}
        steps = []
        for r in rows:
            src_cols = [c.strip() for c in (r["source_column"] or "").split(",") if c.strip()]
            steps.append({
                "from": src_cols, "raw": [raw_vals.get(c) for c in src_cols],
                "attribute": r["attribute"], "label": SITE_LABEL.get(r["attribute"], r["attribute"].replace("_", " ")),
                "value": show_value(r), "type": r["value_type"], "vocabulary": r["v_term_vocab"], "match": r["v_term_match"],
                "origin": r["origin"], "confidence": plain(r["confidence"]), "rule": r["rule"], "basis": r["basis"],
            })
        used = {c for st in steps for c in st["from"]}
        records.append({"key": k, "name": next((st["value"] for st in steps if st["attribute"] == "name"), None), "steps": steps,
                        "unused": sorted(c for c in raw_cols if c not in used and not c.startswith("_") and raw_vals.get(c) is not None)})
    attr_cov = [{"attribute": a, "label": SITE_LABEL.get(a, a.replace("_", " ")), "sites": n, "derived": d}
                for a, n, d in con.execute("select attribute, count(distinct site_key), count(distinct site_key) filter (where origin = 'derived') from st group by attribute order by 2 desc").fetchall()]
    import pyarrow.parquet as pq
    raw_tbl = pq.read_table(raw) if raw.is_file() else None
    rules = []
    for rule, n, conf in con.execute("select rule, count(*), avg(confidence) from st where rule is not null group by rule order by 2 desc").fetchall():
        ex = con.execute("select * from st where rule = ? order by hash(statement_id) limit 3", [rule]).fetchall()
        examples = []
        for e in ex:
            r = dict(zip(cols, e))
            col = (r["source_column"] or "").split(",")[0].strip()
            raw_in = plain(raw_tbl.column(col)[r["source_row"]].as_py()) if raw_tbl is not None and col in raw_tbl.column_names and r["source_row"] is not None else None
            examples.append({"from": r["source_column"], "raw": raw_in, "basis": r["basis"], "attribute": r["attribute"], "value": show_value(r), "confidence": plain(r["confidence"])})
        rules.append({"id": rule, "statements": n, "confidence": round(conf or 0, 3), "examples": examples})
    unmapped = [{"field": f, "values": v["values"], "rows": v["rows"], "most_common": v["most_common"]} for f, v in (coverage.get("unmapped") or {}).items()]
    return {"from": how, "sites": sites, "rows": raw_rows, "statements": table.num_rows, "records": records,
            "coverage": attr_cov, "rules": rules, "unmapped": unmapped}


def positions(sid: str) -> list[list[float]] | None:
    """A repeatable sample of the source's site positions (longitude, latitude), for its map; None without a position."""
    raw = RAW / sid / "data.parquet"
    if not raw.is_file():
        return None
    con = duckdb.connect()
    cols = set(con.sql(f"select * from read_parquet('{raw}')").columns)
    xy = next(((x, y) for x, y in (("geometry_x", "geometry_y"), ("longitude", "latitude"), ("lon", "lat")) if x in cols and y in cols), None)
    if not xy:
        return None
    q = (f'select round("{xy[0]}", 3), round("{xy[1]}", 3) from read_parquet(\'{raw}\') '
         f'where "{xy[0]}" between -180 and 180 and "{xy[1]}" between -90 and 90 using sample reservoir({MAP_POINTS} rows) repeatable (1)')
    return [[x, y] for x, y in con.execute(q).fetchall()]


def main() -> None:
    if OUT.exists():
        for sub in ("vocabularies", "tables", "sources"):
            shutil.rmtree(OUT / sub, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)

    vocabs = vocabularies()
    onto = ontology(vocabs)
    vocab_by_id = {v["id"]: v for v in vocabs}
    used_by: dict[str, list[str]] = {}
    for e in onto["entities"]:
        for a in e["attributes"]:
            if a["vocabulary"]:
                used_by.setdefault(a["vocabulary"], []).append(f"{e['id']}.{a['id']}")
    for v in vocabs:
        write(f"vocabularies/{v['urn_id']}.json", v | {"used_by": used_by.get(v["id"], [])})
    write("ontology.json", onto)

    def enum_of(vocab: str | None) -> list[dict] | None:
        v = vocab_by_id.get(vocab or "")
        return [{"code": t["code"], "label": t["label"]} for t in v["terms"]] if v else None

    sources_yaml = catalogue_sources()

    tables, src_rows, manifest_sources = [], [], []
    checks_by_attr = checks_by_attribute()

    def table_entry(tid: str, dataset: str, layer: str, kind: str, status: str, source: str | None, columns: list[dict], rows: int | None, title: str, about: str) -> None:
        entry = {"id": tid, "urn": f"urn:minetl:table:{tid}", "dataset": dataset, "layer": layer, "kind": kind, "status": status,
                 "source": source, "title": title, "columns": len(columns), "local_rows": rows}
        tables.append(entry)
        write(f"tables/{table_key(tid)}.json", entry | {"about": about, "column_list": columns})

    # Registry (front door), planned until slice 1 publishes.
    reg_cols = []
    for c in phys_columns("gold", "site"):
        reg_cols.append(c | {"enum": enum_of(c["vocabulary"]), "checks": checks_by_attr.get(c["attribute"], []), "range": None,
                             "provenance": ["source", "derived", "inferred"] if c["companions"] else []})
    table_entry("registry/sites", "registry", "registry", "materialised", "planned", None, reg_cols, None, "Sites",
                "One row per resolved mine site across every source: identity, aliases and the surviving value of each attribute.")

    for sid, e in sources_yaml.items():
        try:
            path = urn_path(sid)
        except ValueError:
            SKIPPED.append(sid)
            continue
        country, admin1 = str(e.get("country") or sid[:2]).upper(), e.get("admin1")
        status = e.get("status") if e.get("status") in {"planned", "in_progress", "live", "failed"} else ("in_progress" if sid in IN_PROGRESS else "planned")
        mfiles = mapping_files(sid)
        mdocs = [load(p) for p in mfiles]
        mrows = [r for m in mdocs for r in mapping_rows(m)]
        proposed = ROOT / "docs" / "ontology-proposed" / "mappings" / f"{sid}.yaml"
        proposed_attr = ROOT / "docs" / "attributes-proposed" / "mappings" / f"{sid}.yaml"
        mapped_targets = {r["target"] for r in mrows}
        applying = [r for r in onto["rules"] if any(str(i) in mapped_targets for i in (r["inputs"] if isinstance(r["inputs"], list) else [r["inputs"]]))
                    or any(str(f.get("rule")) == r["id"] for m in mdocs for f in (m.get("fields") or {}).values() if isinstance(f, dict))]
        raw_file = RAW / sid / "data.parquet"
        raw_cols, raw_rows = parquet_schema(str(raw_file)) if raw_file.is_file() else ([], None)
        har_rows = None
        sample = samples(sid, mrows, e.get("native_id"))

        overview = {
            "id": sid, "path": path, "urn": f"urn:minetl:source:{path}", "name": e.get("title") or sid, "publisher": e.get("publisher") or "",
            "country": country, "country_name": country_name(country, e), "admin1": admin1, "admin1_name": admin1_name(country, admin1, e),
            "role": e.get("role", "primary"), "protocol": e.get("kind"), "url": e.get("url"), "cadence": e.get("cadence"), "crs": e.get("crs"), "native_id": e.get("native_id"),
            "licence": e.get("licence") or "unknown", "licence_url": e.get("licence_url"), "attribution": e.get("attribution"),
            "redistribute": e.get("redistribute"), "licence_evidence": e.get("licence_evidence"), "licence_statement": e.get("licence_statement"),
            "status": status, "priority": e.get("priority"),
        }
        src_rows.append(overview | {"mapped_fields": len(mrows), "has_sample": sample is not None})
        manifest_sources.append({
            "id": sid, "urn": overview["urn"], "name": overview["name"], "country": country, "country_name": overview["country_name"],
            "admin1": admin1, "admin1_name": overview["admin1_name"], "publisher": overview["publisher"], "kind": overview["protocol"] or "unknown",
            "licence": overview["licence"], "status": status, "edition": None, "rows": None, "updated": None,
        })

        raw_columns = []
        by_from = {}
        for r in mrows:
            for f in (r["from"] if isinstance(r["from"], list) else [r["from"]]):
                if isinstance(f, str):
                    by_from.setdefault(f, []).append(r["target"])
        for name, typ in raw_cols:
            raw_columns.append({"name": name, "type": typ.lower(), "role": "meta" if name.startswith("_") else "raw", "maps_to": by_from.get(name, [])})
        table_entry(f"sources/{path}/source", "sources", "source", "raw", status, sid, raw_columns, raw_rows, f"{overview['name']}: as served",
                    "The publisher's records exactly as served: every column kept, typed as the service gives it, plus the fetch's own bookkeeping columns (leading _).")
        ranges = {r["target"]: r["range"] for r in mrows if r["range"]}
        har_columns = []
        for c in phys_columns("silver", "site"):
            if c["role"] == "attribute" and c["attribute"] not in mapped_targets and c["name"] not in mapped_targets and not c.get("vocabulary") and c["attribute"] not in {"country", "admin1", "position"}:
                mapped = False
            else:
                mapped = True
            har_columns.append(c | {"enum": enum_of(c["vocabulary"]), "checks": checks_by_attr.get(c["attribute"], []),
                                    "range": ranges.get(c["name"]) or ranges.get(c["attribute"]),
                                    "provenance": ["source", "derived", "inferred"] if c["companions"] else [], "mapped": mapped})
        table_entry(f"sources/{path}/harmonised", "sources", "harmonised", "materialised", status, sid, har_columns, har_rows, f"{overview['name']}: harmonised",
                    "The same records expressed through the ontology: one row per site record, each value with its provenance, confidence and basis.")
        write(f"sources/{sid}.json", {
            "overview": overview,
            "mapping": {"files": [f"catalog/mappings/{p.name}" for p in mfiles], "version": [m.get("mapping_version") for m in mdocs], "rows": mrows,
                        "maps": {k: len(v or {}) for m in mdocs for k, v in (m.get("maps") or {}).items()}},
            "yaml": [{"file": f"catalog/mappings/{p.name}", "text": p.read_text()} for p in mfiles],
            "proposed": [{"file": str(q.relative_to(ROOT)), "text": q.read_text()} for q in (proposed, proposed_attr) if q.exists()],
            "crosswalks": crosswalks(sid),
            "rules": list({r["id"]: r for r in applying}.values()),
            "cel": [],  # no mapping uses CEL today; only catalog/models/scales.yaml does, and it is AMA's
            "tables": [f"sources/{path}/source", f"sources/{path}/harmonised"],
            "rows": {"raw": raw_rows, "harmonised": har_rows},
            "sample": sample,
            "positions": positions(sid),
            "harmonised": harmonised_view(sid, raw_rows),
        })

    datasets = [
        {"repo": "drksci/minetl-sources", "urn": "urn:minetl:dataset:sources", "kind": "raw", "status": "planned", "edition": None, "updated": None},
        {"repo": "drksci/minetl", "urn": "urn:minetl:dataset:registry", "kind": "materialised", "status": "planned", "edition": None, "updated": None},
    ]
    write("snapshot.json", {"product": "minetl", "generated_at": None, "sources": manifest_sources, "datasets": datasets})
    jur = Counter((s["country"], s["admin1"]) for s in src_rows)
    write("catalog.json", {
        "sources": src_rows,
        "tables": tables,
        "datasets": [d | {"title": "Sources" if d["kind"] == "raw" else "Registry",
                          "holds": "each source as served (source/) and in the ontology (harmonised/)" if d["kind"] == "raw" else "one record per site, ids and aliases, status, edition manifests"} for d in datasets],
        "counts": {
            "sources": len(src_rows), "countries": len({s["country"] for s in src_rows}), "jurisdictions": len(jur),
            "publishers": len({s["publisher"] for s in src_rows}), "in_progress": sum(s["status"] == "in_progress" for s in src_rows),
            "entities": len(onto["entities"]), "attributes": sum(len(e["attributes"]) for e in onto["entities"]),
            "relations": len(onto["relations"]), "vocabularies": len(vocabs), "terms": sum(len(v["terms"]) for v in vocabs),
            "checks": len(onto["checks"]), "rules": len(onto["rules"]), "tables": len(tables),
        },
    })
    print(f"sources {len(src_rows)} ({sum(s['has_sample'] for s in src_rows)} with samples), tables {len(tables)}, "
          f"vocabularies {len(vocabs)} ({sum(len(v['terms']) for v in vocabs)} terms), entities {len(onto['entities'])}, "
          f"attributes {sum(len(e['attributes']) for e in onto['entities'])}, relations {len(onto['relations'])}; "
          f"{len(SKIPPED)} ids skipped (not <country>_<region>_<dataset>)")


if __name__ == "__main__":
    main()
