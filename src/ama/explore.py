"""The explorer's facet file, written from gold (Track B; gold itself is Track A's).

    python -m ama.explore          # after `python -m ama.gold`; writes data/gold/explore/

Reads `data/gold/index.json`, the gold sites Parquet it lists and `regions.json` (display names
for countries and first-level regions), and writes:

- `explore/all.json`: one compact columnar JSON of every catalogued-country site, read by the
  browser and counted in a Web Worker over typed arrays, so facets never wait for the query
  engine (docs/SPEC-UX.md section 9). Same rows and order as `points/all.json`.
- `explore/labels.json`: what the map's site labels show at site zoom (ROADMAP R2.4): for each site that
  records workings, depth, length or size, its workings by kind (count and deepest recorded depth) and its
  rank of significance, so the most significant label wins where two would collide. Loaded by the map only
  when the reader first zooms to sites, so the first view does not wait for it.
- `explore/index.json`: what this step wrote, so the site finds it without touching gold's index.

Columns that gold may gain later (Track A: `site_kind`, `commodity_groups`, `size_class`, ...)
are optional here: a facet is built when its column exists. Deterministic: no clock, every list
in a fixed order, and a file is rewritten only when its bytes change.
"""

from __future__ import annotations

import bisect
import json
import pathlib
import sys

import duckdb
import pyarrow as pa

from . import attributes, config, scales, schema

VERSION = 1


def commodity_values(codes: list[str], terms: dict[str, dict]) -> tuple[list[dict], dict[str, int]]:
    """Facet values for the Commodity facet, and the raw code -> value index map.

    A raw code that is an ontology term is that term. A raw code that spells a term's name
    (``GOLD`` for Gold, ``COPPER`` for Copper) is folded into the term, since the ontology's own
    name says so; nothing fuzzier is attempted (harmonising codes is the pipeline's job).
    Every other raw code stays a value of its own in the ``unmapped`` category. Values are
    ordered by category (the ontology's order of first appearance), then name, then code.
    """
    by_name = {str(t.get("name", "")).upper(): k for k, t in terms.items()}
    raw_to_term = {c: (c if c in terms else by_name.get(c)) for c in sorted(set(codes))}
    cats = list(dict.fromkeys(t["category"] for t in terms.values()))
    keys = sorted(
        {t or c for c, t in raw_to_term.items()},
        key=lambda k: (
            cats.index(terms[k]["category"]) if k in terms else len(cats),
            terms.get(k, {}).get("name", k),
            k,
        ),
    )
    values = [
        {
            "code": k,
            "name": terms[k]["name"] if k in terms else None,
            "category": terms[k]["category"] if k in terms else "unmapped",
            "raw": sorted(c for c, t in raw_to_term.items() if (t or c) == k),
        }
        for k in keys
    ]
    pos = {k: i for i, k in enumerate(keys)}
    return values, {c: pos[t or c] for c, t in raw_to_term.items()}


def depth_bands() -> dict:
    """The Depth facet's bands from the registry (`depth_m`'s facet: edges and labels), keyed by a stable code for the URL:
    under the first edge `lt10`, between edges `10-30`, from the last edge `ge30`. The last value is Unknown."""
    a = next(a for a in attributes.attributes("site", "gold") if a["id"] == "depth_m")
    f = a["facet"]
    e = f["edges"]
    keys = [f"lt{e[0]:g}"] + [f"{lo:g}-{hi:g}" for lo, hi in zip(e, e[1:])] + [f"ge{e[-1]:g}"]
    return {
        "edges": e,
        "values": keys + [None],
        "labels": f["labels"] + ["Unknown"],
        "how": attributes.registry()["provenance_labels"],
        "bound": a["note_labels"],
    }


def body(sites: pa.Table, names: dict[str, str], status_terms: dict, terms: dict) -> dict:
    """The facet file's content for a gold sites table (any row order)."""
    cols = {
        c: sites[c].to_pylist()
        for c in (
            "ama_id",
            "name",
            "lon",
            "lat",
            "status",
            "country",
            "admin1",
            "is_legacy",
            "discovery_year",
            "has_production",
            "working_type",
            "commodity_codes",
            "depth_m",
        )
    }
    rows = sorted((r + (i,) for i, r in enumerate(zip(*cols.values())) if r[5] is not None), key=lambda r: r[0])
    admins = sorted({r[6] for r in rows if r[6] is not None}) + ([None] if any(r[6] is None for r in rows) else [])
    countries = sorted({r[5] for r in rows})
    wtypes = list(schema.WORKING_TYPE) + [None]
    prod = [True, False, None]
    cvalues, cpos = commodity_values([c for r in rows for c in (r[11] or [])], terms)
    depth = depth_bands()
    flat, per_row = [], []
    for r in rows:
        idx = sorted({cpos[c] for c in (r[11] or [])})
        per_row.append(len(idx))
        flat.extend(idx)
    return {
        "version": VERSION,
        "n": len(rows),
        "id": [r[0][4:] for r in rows],  # ama_id without the "AMA-" prefix
        "name": [r[1] or "" for r in rows],
        "lon": [round(r[2], 5) for r in rows],
        "lat": [round(r[3], 5) for r in rows],
        "legacy": [1 if r[7] else 0 for r in rows],
        "year": [r[8] or 0 for r in rows],
        "status": {
            "values": list(schema.STATUS),
            "labels": [status_terms.get(s, {}).get("label", s) for s in schema.STATUS],
            "descriptions": [status_terms.get(s, {}).get("description", "") for s in schema.STATUS],
            # the one word for the legacy statuses as a group, from the same vocabulary file
            "group": config.ontology("site_status").get("group") or {},
            "legacy": [s in schema.LEGACY_STATUS for s in schema.STATUS],
            "i": [schema.STATUS.index(r[4]) for r in rows],
        },
        "country": {
            "values": countries,
            "names": [names.get(c, c) for c in countries],
            "i": [countries.index(r[5]) for r in rows],
        },
        "admin1": {
            "values": admins,
            "names": [names.get(a, a) if a else None for a in admins],
            "country": [a.split("-")[0] if a else None for a in admins],
            "i": [admins.index(r[6]) for r in rows],
        },
        "production": {"values": prod, "i": [prod.index(r[9]) for r in rows]},
        "working_type": {"values": wtypes, "i": [wtypes.index(r[10]) for r in rows]},
        "commodity": {"values": cvalues, "n": per_row, "v": flat},
        "depth": {
            **depth,
            "i": [
                len(depth["edges"]) + 1 if r[12] is None else bisect.bisect_right(depth["edges"], r[12]) for r in rows
            ],
        },
        "facets": registry_facets(sites, [r[-1] for r in rows]),
    }


HAND_FACETS = {
    "status",
    "working_type",
    "commodity_codes",
    "commodity_symbols",
    "depth_m",
    "country",
    "admin1",
    "has_production",
    "is_legacy",
    "discovery_year",
}


def _label(vocab: dict, code) -> str:
    t = vocab.get(code) if vocab else None
    if t is None and vocab and str(code).isdigit():
        t = vocab.get(int(code))
    if t:
        return str(t.get("label") or t.get("name") or code)
    return str(code).replace("_", " ").capitalize()


def registry_facets(sites: pa.Table, keep: list[int]) -> dict:
    """Facets of every other gold attribute the registry gives a `facet` (the model's columns and has_resource), in
    registry order, for the rows `keep` (body's row order). checklist: `values`, `labels` and per row `i` (one term,
    null last) or `n`/`v` (a list of terms, like commodity); range: per row `v` (null when unknown); flag: `values`
    [true, false, null] and `i`. `label` is the registry's word. Built only when the column exists."""
    out = {}
    for a in attributes.attributes("site", "gold"):
        f = a.get("facet")
        if not f or a["id"] in HAND_FACETS or a["id"] not in sites.column_names:
            continue
        col = sites[a["id"]].to_pylist()
        unk = a.get("unknown_value")
        vals = [
            None if unk is not None and col[i] == unk else col[i] for i in keep
        ]  # the stated unknown is the Unknown value
        e = {"label": a["label"], "control": f["control"]}
        if f["control"] == "flag":
            e["values"] = [True, False, None]
            e["i"] = [e["values"].index(v) for v in vals]
        elif f["control"] in ("range", "bands"):
            e["v"] = vals
        else:
            vocab = config.ontology(a["vocabulary"])["terms"] if a.get("vocabulary") else {}
            many = a["type"] in ("terms", "texts")
            counts: dict = {}
            for v in vals:
                for x in (v or []) if many else ([v] if v is not None else []):
                    counts[x] = counts.get(x, 0) + 1
            order = sorted(
                counts,
                key=(lambda k: (-counts[k], str(k))) if f.get("order") == "by_count" else (lambda k: _label(vocab, k)),
            )
            pos = {k: i for i, k in enumerate(order)}
            e["values"], e["labels"] = order, [_label(vocab, k) for k in order]
            if many:
                e["n"], e["v"] = (
                    [len(v or []) for v in vals],
                    [pos[x] for v in vals for x in sorted(v or [], key=pos.get)],
                )
            else:
                e["i"] = [len(order) if v is None else pos[v] for v in vals]
                e["values"], e["labels"] = order + [None], e["labels"] + ["Unknown"]
        out[a["id"]] = e
    return out


# The kinds of working a site label draws, in the order they are drawn, each with the gold working types it
# counts (workings_summary). Shafts, adits and declines are the workings scale's own opening kinds
# (catalog/models/scales.yaml), so a label and the tier that ranks it count the same openings; the surface kinds
# are the common ones on gold fields. A battery has no working type: the map takes it from the site's name, as the
# explorer's Type facet does (site/kinds.js).
LABEL_KINDS = [
    ("shaft", None),
    ("decline", None),
    ("adit", None),
    ("opencut", ["OPEN_CUT", "PIT"]),
    ("trench", ["TRENCH", "COSTEAN"]),
    ("alluvial", ["ALLUVIAL"]),
    ("tailings", ["TAILINGS"]),
    ("dump", ["DUMP"]),
]
LABEL_DEPTH_KINDS = ("shaft", "decline")  # the site's recorded depth is shown with the first of these it has


def _label_types() -> list[tuple[str, list[str]]]:
    opening = scales.load()["workings"]["opening_types"]
    scale_kind = {"shaft": "shafts", "adit": "adits", "decline": "declines"}
    return [(k, t if t is not None else opening[scale_kind[k]]) for k, t in LABEL_KINDS]


def _num(v: float | None) -> float | int | None:
    if v is None:
        return None
    return int(v) if float(v).is_integer() else round(float(v), 1)


def labels(sites: pa.Table, summary: dict[str, list[dict]]) -> dict:
    """The map's site labels (ROADMAP R2.4), in all.json's row order.

    Rows: sites (with a country) that record a working, a depth, a length or a size class. Per row:
    `i` the row in all.json; `r` the rank of significance over those rows, 0 the most significant, which the map
    uses to decide which label stays where two collide; `w` the workings as "kind:count:depth" joined with ",",
    kind an index into `kinds`, count 0 when only presence is stated, depth empty when none is recorded.

    The rank is the imagery selection's order of "large" (catalog/imagery/selections/qld-tsv-cooktown.yaml: deepest,
    then longest, then size class, then openings), with the workings scale's tier first, so a deep shaft outranks a
    deep deposit with nothing recorded to see; then surface workings, name and id."""
    cols = {c: sites[c].to_pylist() for c in ("ama_id", "name", "country", "depth_m", "length_m", "size_class")}
    rows = sorted((r for r in zip(*cols.values()) if r[2] is not None), key=lambda r: r[0])
    kinds = _label_types()
    keep = []
    for i, (ama_id, name, _, depth, length, size) in enumerate(rows):
        sm = [
            r for r in summary.get(ama_id, []) if r["stated_presence"] != "ABSENT" or (r["positioned_count"] or 0) > 0
        ]
        if not sm and depth is None and length is None and size is None:
            continue
        by_type = {r["working_type"]: r for r in sm}
        w, depth_given = [], False
        for k, (kind, types) in enumerate(kinds):
            got = [by_type[t] for t in types if t in by_type]
            if not got:
                continue
            n = sum(max(r["stated_count"] or 0, r["positioned_count"] or 0) for r in got)
            d = max((r["max_depth_m"] for r in got if r["max_depth_m"] is not None), default=None)
            if kind in LABEL_DEPTH_KINDS and not depth_given:
                d = max(d, depth) if d is not None and depth is not None else (d if d is not None else depth)
                depth_given = True
            w.append(f"{k}:{n}:{'' if d is None else _num(d)}")
        env = scales.workings_inputs(summary.get(ama_id, []), depth)
        tier = scales.tier("workings", env)
        deep = max((x for x in (env["workings.max_depth_m"], depth) if x is not None), default=None)
        sz = int(size) if size is not None and str(size).isdigit() else None
        key = (
            tier or 9,
            deep is None,
            -(deep or 0),
            length is None,
            -(length or 0),
            sz is None,
            -(sz or 0),
            -env["workings.underground_openings"],
            -env["workings.surface_workings"],
            (name or "~").lower(),
            ama_id,
        )
        keep.append((key, i, ",".join(w)))
    order = sorted(range(len(keep)), key=lambda j: keep[j][0])
    rank = [0] * len(keep)
    for r, j in enumerate(order):
        rank[j] = r
    return {
        "version": VERSION,
        "n": len(keep),
        "kinds": [k for k, _ in kinds],
        "i": [k[1] for k in keep],
        "r": rank,
        "w": [k[2] for k in keep],
    }


def workings_summary(gold: pathlib.Path) -> dict[str, list[dict]]:
    """The gold workings_summary view, grouped by site."""
    views = gold / "views" / "workings_summary"
    out: dict[str, list[dict]] = {}
    if not views.exists():
        return out
    cur = duckdb.connect().execute(
        f"select * from read_parquet('{views.as_posix()}/**/*.parquet') order by ama_id, working_type"
    )
    names = [d[0] for d in cur.description]
    for rec in cur.fetchall():
        d = dict(zip(names, rec))
        out.setdefault(d["ama_id"], []).append(d)
    return out


def region_names(gold: pathlib.Path, index: dict) -> dict[str, str]:
    """Display names for country and region codes: gold's regions file, else the catalogue."""
    names: dict[str, str] = {}
    if index.get("regions") and (gold / index["regions"]).exists():
        reg = json.loads((gold / index["regions"]).read_text())
        names.update({c["code"]: c["name"] for c in reg.get("countries", []) if c.get("name")})
        names.update({r["code"]: r["name"] for r in reg.get("regions", []) if r.get("name")})
        return names
    for code, c in sorted(config.countries().items()):
        names[code] = c.get("name", code)
        names.update(c.get("admin1") or {})
    return names


def _write(path: pathlib.Path, text: str) -> None:
    """Write only when the bytes differ, so an unchanged rebuild touches nothing."""
    data = text.encode()
    if not (path.exists() and path.read_bytes() == data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def write(gold: pathlib.Path | None = None) -> dict:
    gold = gold or (config.DATA / "gold")
    index = json.loads((gold / "index.json").read_text())
    files = [str(gold / e["path"]) for e in index["sites"]]
    sites = duckdb.connect().sql(f"SELECT * FROM read_parquet({files!r})").to_arrow_table()
    b = body(
        sites, region_names(gold, index), config.ontology("site_status")["terms"], config.ontology("commodity")["terms"]
    )
    _write(gold / "explore" / "all.json", json.dumps(b, separators=(",", ":"), sort_keys=True) + "\n")
    # the status vocabulary (one display word per code, from catalog/ontology/site_status.yaml),
    # small and loaded first, so every page shows labels without waiting for the facet file
    lb = labels(sites, workings_summary(gold))
    _write(gold / "explore" / "labels.json", json.dumps(lb, separators=(",", ":"), sort_keys=True) + "\n")
    words = {k: b["status"][k] for k in ("values", "labels", "descriptions", "legacy", "group")}
    out = {
        "version": VERSION,
        "all": {"path": "explore/all.json", "n": b["n"]},
        "labels": {"path": "explore/labels.json", "n": lb["n"]},
        "status": words,
    }
    _write(gold / "explore" / "index.json", json.dumps(out, indent=2, sort_keys=True) + "\n")
    return out


def main(argv: list[str] | None = None) -> int:
    out = write()
    print(f"explore: {out['all']['n']} sites -> data/gold/{out['all']['path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
