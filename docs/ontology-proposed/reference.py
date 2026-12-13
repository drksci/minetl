"""Reference algorithm for SPEC-ONTOLOGY (A1.4), PROPOSED. Not imported by anything.

Reads the proposed vocabularies and mapping blocks under docs/ontology-proposed/ (or, with
--catalog, the same blocks once copied into catalog/) and the committed silver, bronze and gold,
applies sections 3 to 7 of docs/SPEC-ONTOLOGY.md, and prints the acceptance tables as Markdown.
The builder ports the functions marked PORT into src/ama/harmonise.py; the tables this prints
on the committed data are the acceptance numbers of SPEC-ONTOLOGY section 10.

    uv run python docs/ontology-proposed/reference.py            # proposed files
    uv run python docs/ontology-proposed/reference.py --catalog  # after build step B1/B2
"""
from __future__ import annotations

import collections
import glob
import pathlib
import re
import sys

import duckdb
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG = "--catalog" in sys.argv
VOC_DIR = ROOT / ("catalog/ontology" if CATALOG else "docs/ontology-proposed/ontology")


def vocab(name: str) -> dict:
    return yaml.safe_load((VOC_DIR / f"{name}.yaml").read_text())


def harmonise_block(sid: str) -> tuple[dict, dict]:
    """(harmonise block, fields_add) for a source."""
    if CATALOG:
        m = yaml.safe_load((ROOT / "catalog/mappings" / f"{sid}.yaml").read_text())
        return m["harmonise"], {k: v for k, v in m["fields"].items() if k == "size_class_raw"}
    m = yaml.safe_load((ROOT / "docs/ontology-proposed/mappings" / f"{sid}.yaml").read_text())
    return m["harmonise"], m["fields_add"]


# ---------------------------------------------------------------- PORT: pure functions
def clean_token(t: str) -> str:
    """Section 4.3. Upper-case, trim, collapse spaces, drop one unbalanced or wrapping bracket."""
    t = re.sub(r"\s+", " ", t.strip().strip('"').upper()).strip()
    if t.startswith("(") and t.endswith(")"):
        t = t[1:-1]
    elif t.startswith("(") and ")" not in t:
        t = t[1:]
    elif t.endswith(")") and "(" not in t:
        t = t[:-1]
    return re.sub(r"\s+", " ", t).strip()


def commodity_names(com: dict) -> dict:
    """Upper-cased term names, aliases and compound aliases -> term or list of terms."""
    out: dict = {}
    for term, spec in com["terms"].items():
        for n in [spec["name"].upper(), *spec.get("aliases", [])]:
            if out.get(n, term) != term:
                raise ValueError(f"name {n!r} names two terms")
            out[n] = term
    for n, terms in com.get("compound_aliases", {}).items():
        if n in out:
            raise ValueError(f"compound alias {n!r} is also a name")
        out[n] = terms
    return out


def tokens(row: dict, spec: dict) -> list[str]:
    raw = row[spec["from"]]
    if spec["from"] == "commodities_raw":
        parts = (raw or "").split(spec["sep"])
    else:
        parts = raw or []
    return sorted({clean_token(p) for p in parts} - {""})


def commodity_terms(toks: list[str], spec: dict, names: dict) -> tuple[list[str], list[str]]:
    """(sorted terms, unmapped tokens). Map first; then names and aliases if `names: true`."""
    out: set[str] = set()
    unmapped = []
    m = spec.get("map") or {}
    for t in toks:
        if t in m:
            v = m[t]
        elif spec.get("names") and t in names:
            v = names[t]
        else:
            unmapped.append(t)
            continue
        if v is not None:
            out |= set(v) if isinstance(v, list) else {v}
    return sorted(out), unmapped


def site_kind(row: dict, rules: list[dict]) -> str | None:
    """First rule whose every `when` column holds one of the listed values (None = null). None: no rule."""
    for r in rules:
        if all(row.get(c) in vals for c, vals in r["when"].items()):
            return r["then"]
    return None


def quarry_rule(kind: str, groups: list[str]) -> str:
    """Section 3.3: a mine whose only commodity group is CONSTRUCTION is a quarry."""
    return "QUARRY" if kind == "MINE" and groups and set(groups) <= {"CONSTRUCTION"} else kind


def working_types(row: dict, spec: dict | None) -> tuple[list[str], list[str]]:
    """(sorted working_type terms, unmapped raw values). `sep` splits a multi-valued field."""
    if spec is None or row[spec["from"]] is None:
        return [], []
    raw = row[spec["from"]]
    parts = [p.strip() for p in raw.split(spec["sep"]) if p.strip()] if spec.get("sep") else [raw]
    out: set[str] = set()
    unmapped = []
    for p in parts:
        if p not in spec["map"]:
            unmapped.append(p)
            continue
        v = spec["map"][p]
        if v is not None:
            out |= set(v) if isinstance(v, list) else {v}
    return sorted(out), unmapped


def size_class(raw: str | None, spec: dict | None) -> tuple[int | None, str | None, bool]:
    """(size_class, size_basis, mapped). An unmapped raw value gives (None, None, False)."""
    if spec is None or raw is None:
        return None, None, True
    if raw not in spec["map"]:
        return None, None, False
    v = spec["map"][raw]
    return v, (spec["basis"] if v is not None else None), True


def era(year: int | None, eras: dict) -> str | None:
    if year is None:
        return None
    for term, s in eras["terms"].items():
        if "from_year" in s or "to_year" in s:
            a, b = s.get("from_year"), s.get("to_year")
            if (a is None or year >= a) and (b is None or year < b):
                return term
    return None


# ---------------------------------------------------------------- evaluation on committed data
def main() -> None:
    con = duckdb.connect()
    sources = yaml.safe_load((ROOT / "catalog/sources/au.yaml").read_text())
    com, kinds_v, eras = vocab("commodity"), vocab("site_kind"), vocab("mining_era")
    wtv = vocab("working_type")
    realm = {t: s["realm"] for t, s in wtv["terms"].items()}
    names = commodity_names(com)
    group = {t: s["group"] for t, s in com["terms"].items()}
    silver: dict[str, dict] = {}
    per_source = {}
    for sid in sorted(sources):
        h, fields_add = harmonise_block(sid)
        size_from = fields_add.get("size_class_raw", {}).get("from")
        size_sql = (f", (SELECT min(nullif(trim(CAST(b.\"{size_from}\" AS VARCHAR)), '')) FROM read_parquet('{ROOT}/data/bronze/{sid}/*.parquet') b "
                    "WHERE b._native_id = s.native_id) AS size_class_raw") if size_from else ", NULL AS size_class_raw"
        cols = ["site_uid", "site_class_raw", "working_type_raw", "status_raw", "commodity_codes", "commodities_raw", "discovery_year", "size_class_raw"]
        rows = [dict(zip(cols, r)) for r in con.execute(
            f"SELECT {', '.join(cols[:-1])} {size_sql} FROM read_parquet('{ROOT}/data/silver/{sid}/*.parquet') s").fetchall()]
        stats = collections.Counter()
        for r in rows:
            syms, unmapped = commodity_terms(tokens(r, h["commodity"]), h["commodity"], names)
            groups = sorted({group[s] for s in syms})
            k = site_kind(r, h["site_kind"]["rules"])
            stats["no_rule"] += k is None
            stats["unmapped_tokens"] += len(unmapped)
            k = quarry_rule(k or "UNKNOWN", groups)
            wts, wun = working_types(r, h.get("working_type"))
            stats["unmapped_working"] += len(wun)
            sc, basis, ok = size_class(r["size_class_raw"], h.get("size_class"))
            stats["unmapped_size"] += not ok
            r.update(site_kind=k, commodity_symbols=syms, commodity_groups=groups, size_class=sc, size_basis=basis,
                     working_types=wts, working_realms=sorted({realm[w] for w in wts}),
                     era=era(r["discovery_year"], eras), source_id=sid)
            silver[r["site_uid"]] = r
        per_source[sid] = (rows, stats)

    K = list(kinds_v["terms"])
    print("## Silver: site_kind per source\n")
    print("| Source | Rows | " + " | ".join(K) + " |")
    print("|---|---:|" + "---:|" * len(K))
    for sid, (rows, st) in per_source.items():
        c = collections.Counter(r["site_kind"] for r in rows)
        print(f"| `{sid}` | {len(rows):,} | " + " | ".join(f"{c[k]:,}" if c[k] else "" for k in K) + " |")
    print("\nNo rule matched:", sum(st["no_rule"] for _, st in per_source.values()),
          "| unmapped commodity tokens:", sum(st["unmapped_tokens"] for _, st in per_source.values()),
          "| unmapped size values:", sum(st["unmapped_size"] for _, st in per_source.values()),
          "| unmapped working types:", sum(st["unmapped_working"] for _, st in per_source.values()))

    print("\n## Silver: coverage per source\n")
    print("| Source | Rows | kind known | with commodity symbols | with working types | with size class | with era |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for sid, (rows, _) in per_source.items():
        n = len(rows)
        kk = sum(r["site_kind"] != "UNKNOWN" for r in rows)
        cs = sum(bool(r["commodity_symbols"]) for r in rows)
        sz = sum(r["size_class"] is not None for r in rows)
        er = sum(r["era"] is not None for r in rows)
        wt = sum(bool(r["working_types"]) for r in rows)
        print(f"| `{sid}` | {n:,} | {kk:,} | {cs:,} | {wt:,} | {sz:,} | {er:,} |")

    RE = list(vocab("working_realm")["terms"])
    print("\n## Silver: working realms per source (rows holding the realm)\n")
    print("| Source | rows with a working type | " + " | ".join(RE) + " |")
    print("|---|---:|" + "---:|" * len(RE))
    for sid, (rows, _) in per_source.items():
        c = collections.Counter(x for r in rows for x in r["working_realms"])
        print(f"| `{sid}` | {sum(bool(r['working_types']) for r in rows):,} | " + " | ".join(f"{c[x]:,}" if c[x] else "" for x in RE) + " |")

    # gold: survivorship (section 7)
    pri = {sid: s["priority"] for sid, s in sources.items()}
    members = collections.defaultdict(list)
    for ama_id, uid, sid in con.execute(f"SELECT ama_id, site_uid, source_id FROM read_parquet('{ROOT}/data/gold/site_members.parquet')").fetchall():
        members[ama_id].append((pri[sid], uid))
    gyear = dict(con.execute(f"SELECT ama_id, discovery_year FROM read_parquet('{ROOT}/data/gold/sites/*/*.parquet')").fetchall())
    G = collections.defaultdict(collections.Counter)
    for ama_id, ms in members.items():
        rows = [silver[u] for _, u in sorted(ms)]
        k = next((r["site_kind"] for r in rows if r["site_kind"] != "UNKNOWN"), "UNKNOWN")
        syms = sorted({s for r in rows for s in r["commodity_symbols"]})
        groups = sorted({group[s] for s in syms})
        sz = next(((r["size_class"], r["size_basis"]) for r in rows if r["size_class"] is not None), (None, None))
        G["site_kind"][k] += 1
        for g in groups:
            G["commodity_group"][g] += 1
        G["commodity_group"]["(none)"] += not groups
        for s in syms:
            G["commodity"][s] += 1
        G["size_class"][sz[0]] += 1
        G["size_basis"][sz[1]] += 1
        G["mining_era"][era(gyear[ama_id], eras)] += 1
        wts = sorted({w for r in rows for w in r["working_types"]})
        for w in wts:
            G["working_type"][w] += 1
        for x in sorted({realm[w] for w in wts}):
            G["working_realm"][x] += 1
        G["working_realm"]["(none)"] += not wts
    print(f"\n## Gold: sites per term ({len(members):,} sites)\n")
    order = {"site_kind": K, "commodity_group": [*vocab("commodity_group")["terms"], "(none)"],
             "size_class": [5, 4, 3, 2, 1, None], "size_basis": ["significance", "deposit", "mine", None],
             "mining_era": [*eras["terms"], None], "working_realm": [*vocab("working_realm")["terms"], "(none)"]}
    for v, terms in order.items():
        print(f"- `{v}`: " + ", ".join(f"{'null' if t is None else t} {G[v][t]:,}" for t in terms if G[v][t]))
    print("- `working_type`: " + ", ".join(f"{t} {n:,}" for t, n in G["working_type"].most_common()))
    print("- `commodity` (top 30): " + ", ".join(f"{t} {n:,}" for t, n in G["commodity"].most_common(30)))


if __name__ == "__main__":
    main()
