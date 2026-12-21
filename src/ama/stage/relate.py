"""Relationships between staged tables, passes one and two of SPEC-INGEST section 5.

1. Declared: relationships the product states (ArcGIS relationship classes, Access foreign keys), measured
   like the rest.
2. Measured: candidate keys per table; for a product's columns against the candidate keys of every staged
   product (and, for a column that repeats on both sides, against a same-named column of another table),
   the share of values that match and the cardinality, directly and under normalisations.

Every number is a count: no values are listed. The inferred pass (through join tables, composite keys,
code tables) is a later layer.

Tractability: only integer and text columns with at least MIN_DISTINCT distinct values are compared; a
pair is screened on a sample of the child's values before the full comparison; at most MAX_KEYS_PER_TABLE
candidate keys are used per table; at most MAX_PAIRS pairs are compared per product (the output says if
the cap was reached).
"""

from __future__ import annotations

import collections
import re

import pyarrow.compute as pc
import pyarrow.parquet as pq

from . import Context, canonical, pretty, sha256_hex, write_if_changed

RELATE_VERSION = 1
MIN_DISTINCT = 10
MIN_MATCHED = 10
ACCEPT_RATE = 0.8
STRONG_RATE = 0.98
STRONG_MATCHED = 100
STRONG_MATCHED_TEXT = 20
SPAN_MIN = 0.5
SAMPLE = 200
SAMPLE_RATE = 0.3
MAX_KEYS_PER_TABLE = 5
MAX_PAIRS = 20000
CACHE = 64
KEYABLE = ("int64", "string")
NORMS = ("exact", "casefold_trim", "strip_zeros", "uri_last", "digits")


def normalise(norm: str, s: str) -> str | None:
    if norm == "exact":
        return s
    t = s.strip()
    if norm == "casefold_trim":
        return t.casefold()
    if norm == "strip_zeros":
        return (t.lstrip("0") or "0") if t.isdigit() else t.casefold()
    if norm == "uri_last":
        last = re.split(r"[/#:]", t.rstrip("/#:"))[-1].strip()
        if last.isdigit():
            last = last.lstrip("0") or "0"
        return last.casefold() or None
    if norm == "digits":
        d = "".join(ch for ch in t if ch.isdigit())
        return (d.lstrip("0") or "0") if d else None
    raise ValueError(norm)


def _token(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.casefold())


# surrogate row ids: every table has one, and they match each other by accident
GENERIC = {"objectid", "fid", "oid", "id", "gid", "ogcfid", "ogrfid", "rowid", "rownum", "index", "ufi", "uid"}


def name_similar(a: str, b: str) -> bool:
    x, y = _token(a), _token(b)
    if not x or not y or x in GENERIC or y in GENERIC:
        return False
    return x == y or (len(x) >= 3 and x in y) or (len(y) >= 3 and y in x)


class Columns:
    """Lazy, cached access to the columns of staged tables."""

    def __init__(self, ctx: Context, manifests: dict[str, dict]):
        self.ctx = ctx
        self.manifests = manifests
        self._values: collections.OrderedDict = collections.OrderedDict()

    def table(self, product: str, tid: str) -> dict:
        return self.manifests[product]["tables"][tid]

    def values(self, product: str, tid: str, col: str) -> list[str]:
        """Non-null values of a column as text, in row order."""
        key = (product, tid, col)
        if key in self._values:
            self._values.move_to_end(key)
            return self._values[key]
        t = self.table(product, tid)
        out: list[str] = []
        for f in t["files"]:
            fs, path = self.ctx.store.resolve(f"ama://stage/{product}/{t['dir']}/{f['name']}")
            arr = pq.read_table(path, columns=[col], filesystem=fs).column(col)
            arr = pc.cast(arr.drop_null(), "string") if str(arr.type) != "string" else arr.drop_null()
            out.extend(arr.to_pylist())
        self._values[key] = out
        if len(self._values) > CACHE:
            self._values.popitem(last=False)
        return out

    def normalised(self, product: str, tid: str, col: str, norm: str) -> collections.Counter:
        key = (product, tid, col, norm)
        if key in self._values:
            self._values.move_to_end(key)
            return self._values[key]
        c: collections.Counter = collections.Counter()
        for v in self.values(product, tid, col):
            n = normalise(norm, v)
            if n is not None:
                c[n] += 1
        self._values[key] = c
        if len(self._values) > CACHE:
            self._values.popitem(last=False)
        return c


def column_facts(t: dict) -> dict[str, dict]:
    return {c["name"]: c for c in t["columns"] if not c["name"].endswith("__raw")}


def candidate_keys(t: dict) -> list[str]:
    """Columns that are unique and filled on every row (integer or text), best names first."""
    keys = [
        c["name"]
        for c in t["columns"]
        if c["type"] in KEYABLE
        and not c["name"].endswith("__raw")
        and t["rows"] >= 2
        and c["fill"] == t["rows"]
        and c["distinct"] == t["rows"]
    ]
    keys.sort(
        key=lambda n: (
            0 if re.search(r"(^|_)(id|code|no|num|number|key|ref)$|^id", n, re.I) else 1,
            t["columns"].index(next(c for c in t["columns"] if c["name"] == n)),
        )
    )
    return keys[:MAX_KEYS_PER_TABLE]


def measure(
    cols: Columns, child: tuple[str, str, str], parent: tuple[str, str, str], norms=NORMS, screen: bool = True
) -> dict | None:
    """Match of a child column against a parent column under the best normalisation, or None when screened out."""
    cp, ct, cc = child
    pp, pt, pc_ = parent
    cinfo = column_facts(cols.table(cp, ct))[cc]
    pinfo = column_facts(cols.table(pp, pt))[pc_]
    best = None
    for norm in norms:
        cset = cols.normalised(cp, ct, cc, norm)
        if not cset:
            continue
        pset = cols.normalised(pp, pt, pc_, norm)
        if screen and best is None:
            sample = sorted(cset)[:SAMPLE]
            if sum(1 for v in sample if v in pset) < SAMPLE_RATE * len(sample):
                continue
        matched = sum(1 for v in cset if v in pset)
        if best is None or matched > best[1]:
            best = (norm, matched, cset, pset)
        if matched >= STRONG_RATE * len(cset):
            break
    if best is None:
        return None
    norm, matched, cset, pset = best
    child_rows = sum(cset.values())
    child_rows_matched = sum(n for v, n in cset.items() if v in pset)
    c_unique = cinfo["distinct"] == cinfo["fill"]
    p_unique = pinfo["distinct"] == pinfo["fill"]
    card = "1:1" if c_unique and p_unique else "1:n" if p_unique else "n:1" if c_unique else "n:m"
    return {
        "child": {"product": cp, "table": ct, "column": cc},
        "parent": {"product": pp, "table": pt, "column": pc_},
        "normalisation": norm,
        "cardinality": card,
        "child_distinct": len(cset),
        "matched_distinct": matched,
        "match_rate": round(matched / len(cset), 4),
        "child_rows": child_rows,
        "child_rows_matched": child_rows_matched,
        "row_match_rate": round(child_rows_matched / child_rows, 4) if child_rows else 0.0,
        "unmatched_child_distinct": len(cset) - matched,
        "unmatched_child_rows": child_rows - child_rows_matched,
        "parent_distinct": len(pset),
        "unmatched_parent_distinct": len(pset) - matched,
        "name_similar": name_similar(cc, pc_),
        "child_type": cinfo["type"],
        "span_ratio": _span_ratio(cinfo, pinfo),
        "cross_product": cp != pp,
    }


def _span_ratio(c: dict, p: dict) -> float | None:
    """For two integer columns: how much of the parent's range the child's range covers."""
    if c["type"] != "int64" or p["type"] != "int64" or None in (c.get("min"), c.get("max"), p.get("min"), p.get("max")):
        return None
    return round((c["max"] - c["min"]) / (p["max"] - p["min"]), 4) if p["max"] > p["min"] else 1.0


def accept(m: dict) -> bool:
    if m["matched_distinct"] < MIN_MATCHED or m["match_rate"] < ACCEPT_RATE:
        return False
    if m["cross_product"] and not m["name_similar"]:
        return False  # two publishers' keys meet only where the names agree (the inferred pass finds the rest)
    if m["span_ratio"] is not None and m["span_ratio"] < SPAN_MIN and not m["name_similar"]:
        return False  # years and bearings sit inside any dense integer key range
    # without a similar column name the match must be near total, and over enough values to rule out chance
    # (small integer codes match any dense integer key by accident, so integers need more)
    need = STRONG_MATCHED if m["child_type"] == "int64" else STRONG_MATCHED_TEXT
    if m["normalisation"] == "digits":  # the digits of a string match too easily: the names must agree
        return m["name_similar"]
    return m["name_similar"] or (m["match_rate"] >= STRONG_RATE and m["matched_distinct"] >= need)


def _ref(text: str, product: str, tables: dict) -> tuple[str, str, str] | None:
    """`<table>.<column>` (a table id may itself contain dots: the longest known table id wins)."""
    for tid in sorted(tables, key=len, reverse=True):
        if text.startswith(tid + "."):
            return product, tid, text[len(tid) + 1 :]
    return None


def declared(cols: Columns, product: str, stage_manifest: dict, rels: list[dict]) -> list[dict]:
    out = []
    tables = stage_manifest["tables"]
    for r in rels:
        o, d = _ref(r["origin"], product, tables), _ref(r["destination"], product, tables)
        entry = {
            "name": r.get("name"),
            "origin": r["origin"],
            "destination": r["destination"],
            "declared_by": r.get("declared_by", "manifest"),
            "cardinality_declared": r.get("cardinality"),
        }
        facts = [column_facts(tables[x[1]]).get(x[2]) for x in (o, d) if x]
        if not o or not d or "+" in r["origin"] + r["destination"] or not all(facts):
            entry["measured"] = None
            entry["note"] = "not measured (composite key, or a table or column that was not staged)"
        else:
            entry["measured"] = measure(cols, d, o, screen=False)
        out.append(entry)
    return out


def relate_product(ctx: Context, product: str, manifests: dict[str, dict], rels: list[dict]) -> dict:
    cols = Columns(ctx, manifests)
    mine = manifests[product]["tables"]
    parents: list[tuple[str, str, str]] = []
    keys: dict[str, dict[str, list[str]]] = {}
    for p in sorted(manifests):
        keys[p] = {tid: candidate_keys(t) for tid, t in sorted(manifests[p]["tables"].items())}
        parents += [(p, tid, k) for tid, ks in keys[p].items() for k in ks]
    found: list[dict] = []
    tested = skipped = 0
    capped = False
    for tid, t in sorted(mine.items()):
        for cname, c in column_facts(t).items():
            if c["type"] not in KEYABLE or c["distinct"] < MIN_DISTINCT or c["fill"] < MIN_DISTINCT:
                continue
            for pp, pt, pcn in parents:
                if (pp, pt) == (product, tid) and pcn == cname:
                    continue
                pinfo = column_facts(manifests[pp]["tables"][pt])[pcn]
                if c["distinct"] * ACCEPT_RATE > pinfo["distinct"] or (pp, pt) == (product, tid):
                    skipped += 1
                    continue
                if tested >= MAX_PAIRS:
                    capped = True
                    break
                tested += 1
                m = measure(cols, (product, tid, cname), (pp, pt, pcn))
                if m and accept(m):
                    found.append(m)
    # repeated columns on both sides (links between tables): same normalised name, both distinct >= MIN_DISTINCT
    tables = sorted(mine)
    for i, a in enumerate(tables):
        for b in tables[i + 1 :]:
            for ca, fa in column_facts(mine[a]).items():
                for cb, fb in column_facts(mine[b]).items():
                    if (
                        fa["type"] in KEYABLE
                        and fb["type"] in KEYABLE
                        and _token(ca) == _token(cb)
                        and min(fa["distinct"], fb["distinct"]) >= MIN_DISTINCT
                        and not (
                            fa["distinct"] == fa["fill"]
                            and fb["distinct"] == fb["fill"]
                            and (product, b, cb) in parents
                        )
                    ):
                        if tested >= MAX_PAIRS:
                            capped = True
                            continue
                        tested += 1
                        small, large = ((a, ca), (b, cb)) if fa["distinct"] <= fb["distinct"] else ((b, cb), (a, ca))
                        m = measure(cols, (product, *small), (product, *large))
                        if (
                            m
                            and accept(m)
                            and not any(f["child"] == m["child"] and f["parent"] == m["parent"] for f in found)
                        ):
                            found.append(m)
    found.sort(
        key=lambda m: (
            m["child"]["table"],
            m["child"]["column"],
            -m["match_rate"],
            m["parent"]["product"],
            m["parent"]["table"],
            m["parent"]["column"],
        )
    )
    # a column whose best parent is not unique keeps every parent it matched; the list is the evidence
    return {
        "product": product,
        "relate_version": RELATE_VERSION,
        "candidate_keys": {tid: ks for tid, ks in keys[product].items() if ks},
        "declared": declared(cols, product, manifests[product], rels),
        "measured": found,
        "pairs": {"tested": tested, "screened_out_by_size": skipped, "cap_reached": capped},
        "thresholds": {
            "accept_rate": ACCEPT_RATE,
            "min_matched": MIN_MATCHED,
            "min_distinct": MIN_DISTINCT,
            "strong_rate": STRONG_RATE,
        },
    }


def fingerprint(manifests: dict[str, dict]) -> str:
    return sha256_hex(canonical({"v": RELATE_VERSION, "m": {p: m["tables"] for p, m in sorted(manifests.items())}}))


def staged_here(ctx: Context, product: str, m: dict) -> bool:
    """Every file of every table of the product's stage manifest exists in the stage store in use."""
    return all(
        ctx.store.exists(f"ama://stage/{product}/{t['dir']}/{f['name']}")
        for t in m["tables"].values()
        for f in t["files"]
    )


def relate_all(
    ctx: Context, products: list[str], manifests: dict[str, dict], declared_rels: dict[str, list[dict]]
) -> dict[str, bool]:
    """Write `data/manifests/relations/<product>.json` for each product whose inputs changed. Returns product -> rewritten."""
    here = {q: m for q, m in manifests.items() if q in products or staged_here(ctx, q, m)}
    absent = sorted(set(manifests) - set(here))  # committed stage manifests whose Parquet is not on this machine
    manifests = here
    fp = fingerprint(manifests)
    out: dict[str, bool] = {}
    for p in products:
        path = ctx.out_dir("relations") / f"{p}.json"
        if path.exists():
            import json

            if json.loads(path.read_text()).get("inputs") == fp:
                out[p] = False
                continue
        rel = relate_product(ctx, p, manifests, declared_rels.get(p, []))
        rel["not_staged_here"] = absent  # recorded, not an error: relationships to these were not measured on this run
        rel["inputs"] = fp
        out[p] = write_if_changed(path, pretty(rel))
    return out
