"""Choose the sites to image (SPEC-IMAGERY section 3, scale-out by interest): offline, from committed gold.

    uv run python -m ama.imagery.select [--selection qld-tsv-cooktown] [--window lat_min,lat_max,lon_min,lon_max]
                                        [--limit N] [--print]

Reads `catalog/imagery/selections/<id>.yaml` (window, statuses, workings tiers, ranking, limit), the gold sites
of its country and region, the gold `workings_summary` view and `sources.json`; writes a deterministic list to
`data/imagery/selections/<id>.csv` and the funnel to `<id>.json`. Sites whose sources are not all
redistributable are left out (SPEC-IMAGERY rule 5: a site withheld from public listings has no public chips).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import pathlib

import duckdb
import yaml

from .. import config, scales

SELECTIONS = config.CATALOG / "imagery" / "selections"
GOLD = config.DATA / "gold"
OUT = config.DATA / "imagery" / "selections"
COLUMNS = [
    "rank",
    "ama_id",
    "name",
    "lat",
    "lon",
    "depth_m",
    "depth_note",
    "length_m",
    "size_class",
    "openings",
    "shafts",
    "adits",
    "declines",
    "workings_tier",
    "status",
    "why",
]


def load_selection(sel_id: str) -> dict:
    return yaml.safe_load((SELECTIONS / f"{sel_id}.yaml").read_text())


def parse_window(text: str) -> dict:
    parts = [float(x) for x in text.replace(" ", "").split(",")]
    if len(parts) != 4:
        raise ValueError("window is lat_min,lat_max,lon_min,lon_max")
    w = dict(zip(("lat_min", "lat_max", "lon_min", "lon_max"), parts))
    if not (w["lat_min"] < w["lat_max"] and w["lon_min"] < w["lon_max"]):
        raise ValueError(f"empty window {w}")
    return w


def _fmt(v: float | None) -> str:
    return "" if v is None else (f"{v:g}")


def _why(s: dict, tier: int) -> str:
    bits = [f"workings tier {tier} ({scales.tier_name('workings', tier)})"]
    kinds = [f"{s[k]} {k[:-1] if s[k] == 1 else k}" for k in ("shafts", "adits", "declines") if s[k]]
    bits.append(f"{s['openings']} recorded opening{'s' if s['openings'] != 1 else ''} ({', '.join(kinds)})")
    if s["depth_m"] is not None:
        note = {"at_least": "at least ", "at_most": "at most ", "approx": "about ", "range": "up to "}.get(
            s["depth_note"] or "", ""
        )
        bits.append(f"recorded depth {note}{_fmt(s['depth_m'])} m")
    if s["length_m"] is not None:
        bits.append(f"recorded length {_fmt(s['length_m'])} m")
    if s["size_class"]:
        bits.append(f"size class {s['size_class']}")
    bits.append(s["status"].lower())
    return "; ".join(bits)


def _sort_key(rank: list[dict]):
    def key(s: dict):
        out = []
        for r in rank:
            v = s[r["key"]]
            if r["key"] == "size_class":
                v = int(v) if v not in (None, "") and str(v).isdigit() else None
            missing = v is None
            if r["order"] == "desc" and not missing and isinstance(v, (int, float)):
                v = -v
            out.append((missing, v if not missing else 0))
        return tuple(out)

    return key


def select(
    sel: dict,
    window: dict | None = None,
    limit: int | None = None,
    gold: pathlib.Path = GOLD,
    include: list[str] | None = None,
) -> tuple[list[dict], dict]:
    """The ranked, capped list and the funnel of counts. Pure function of committed files and the config. ``include``
    names qualifying sites to add after the capped list, in the selection's own order (a site that does not qualify is
    not added; the funnel counts both)."""
    w = window or sel["window"]
    limit = sel["limit"] if limit is None else limit
    con = duckdb.connect()
    path = gold / "sites" / sel["country"] / f"{sel['admin1']}.parquet"
    rows = con.execute(
        "select ama_id, name, status, lat, lon, depth_m, depth_m__note, length_m, size_class, sources from read_parquet(?) "
        "where lat between ? and ? and lon between ? and ? order by ama_id",
        [str(path), w["lat_min"], w["lat_max"], w["lon_min"], w["lon_max"]],
    ).fetchall()
    funnel = {"in_window": len(rows)}
    statuses = set(sel["status_in"])
    rows = [r for r in rows if r[2] in statuses]
    funnel["status_kept"] = len(rows)
    src = json.loads((gold / "sources.json").read_text())
    rows = [r for r in rows if all(src.get(x, {}).get("redistribute") for x in (r[9] or []))]
    funnel["redistributable"] = len(rows)
    ids = [r[0] for r in rows]
    summary: dict[str, list[dict]] = {}
    if ids:
        views = gold / "views" / "workings_summary"
        cur = con.execute(
            f"select * from read_parquet('{views.as_posix()}/**/*.parquet') where ama_id in (select unnest(?))", [ids]
        )
        cols = [d[0] for d in cur.description]
        for rec in cur.fetchall():
            d = dict(zip(cols, rec))
            summary.setdefault(d["ama_id"], []).append(d)
    tiers_kept = set(sel["tiers"])
    by_tier: dict[str, int] = {}
    keep = []
    for ama_id, name, status, lat, lon, depth, depth_note, length, size_class, _ in rows:
        env = scales.workings_inputs(summary.get(ama_id, []), depth)
        t = scales.tier(sel["scale"], env)
        by_tier[str(t) if t else "unranked"] = by_tier.get(str(t) if t else "unranked", 0) + 1
        if (
            t not in tiers_kept
            or env["workings.underground_openings"] < sel.get("min_openings", 1)
            or env["workings.all_remediated"]
        ):
            continue
        keep.append(
            {
                "ama_id": ama_id,
                "name": name,
                "lat": lat,
                "lon": lon,
                "depth_m": depth,
                "depth_note": depth_note,
                "length_m": length,
                "size_class": size_class,
                "openings": env["workings.underground_openings"],
                "shafts": env["workings.shafts"],
                "adits": env["workings.adits"],
                "declines": env["workings.declines"],
                "workings_tier": t,
                "status": status,
            }
        )
    funnel["workings_tiers"] = dict(sorted(by_tier.items()))
    funnel["qualifying"] = len(keep)
    keep.sort(key=_sort_key(sel["rank"]))
    chosen = keep[:limit]
    if include:
        want, have = set(include), {s["ama_id"] for s in chosen}
        extra = [s for s in keep if s["ama_id"] in want and s["ama_id"] not in have]
        funnel["included"] = len(extra)
        funnel["include_not_qualifying"] = len(want - have - {s["ama_id"] for s in extra})
        chosen = chosen + extra
    for i, s in enumerate(chosen, 1):
        s["rank"] = i
        s["why"] = _why(s, s["workings_tier"])
    funnel["selected"] = len(chosen)
    funnel["qualifying_by_tier"] = {str(t): sum(1 for s in keep if s["workings_tier"] == t) for t in sorted(tiers_kept)}
    return chosen, funnel


def to_csv(chosen: list[dict]) -> str:
    buf = io.StringIO()
    wr = csv.DictWriter(buf, COLUMNS, lineterminator="\n")
    wr.writeheader()
    for s in chosen:
        wr.writerow({k: (_fmt(s[k]) if isinstance(s[k], float) else ("" if s[k] is None else s[k])) for k in COLUMNS})
    return buf.getvalue()


def write(
    sel: dict,
    chosen: list[dict],
    funnel: dict,
    window: dict,
    limit: int,
    out: pathlib.Path = OUT,
    include: list[str] | None = None,
) -> pathlib.Path:
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{sel['id']}.csv"
    path.write_text(to_csv(chosen))
    meta = {
        "selection": sel["id"],
        "label": sel["label"],
        "window": window,
        "limit": limit,
        "status_in": sel["status_in"],
        "scale": sel["scale"],
        "tiers": sel["tiers"],
        "rank": [f"{r['key']} {r['order']}" for r in sel["rank"]],
        "funnel": funnel,
        "scale_version": scales.load()[sel["scale"]]["version"],
    } | ({"include": sorted(set(include))} if include else {})
    (out / f"{sel['id']}.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n")
    return path


def read(sel_id: str, out: pathlib.Path = OUT) -> list[dict]:
    with (out / f"{sel_id}.csv").open() as f:
        return list(csv.DictReader(f))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ama.imagery.select", description=__doc__.split("\n\n")[0])
    ap.add_argument("--selection", default="qld-tsv-cooktown")
    ap.add_argument("--window", default="", help="lat_min,lat_max,lon_min,lon_max (blank: the config's)")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--include", default="", help="comma-separated ama_ids of qualifying sites to add after the limit")
    ap.add_argument("--print", action="store_true", help="print the list as well as the counts")
    a = ap.parse_args(argv)
    include = [x.strip() for x in a.include.split(",") if x.strip()]
    sel = load_selection(a.selection)
    window = parse_window(a.window) if a.window.strip() else sel["window"]
    limit = sel["limit"] if a.limit is None else a.limit
    chosen, funnel = select(sel, window, limit, include=include)
    path = write(sel, chosen, funnel, window, limit, include=include)
    f = funnel
    print(f"imagery selection {sel['id']}: window {window}")
    print(
        f"  {f['in_window']} sites in the window; {f['status_kept']} with status in {sel['status_in']}; {f['redistributable']} redistributable"
    )
    print(f"  workings tiers among those: {f['workings_tiers']}")
    print(
        f"  {f['qualifying']} qualify (tiers {sel['tiers']}, >= {sel.get('min_openings', 1)} opening, not all remediated): "
        f"by tier {f['qualifying_by_tier']}"
    )
    if include:
        print(
            f"  {f['included']} of {len(set(include))} named sites added after the limit; {f['include_not_qualifying']} do not qualify"
        )
    print(f"  {f['selected']} selected (limit {limit}) -> {path.relative_to(config.ROOT)}")
    if a.print:
        for s in chosen:
            print(f"  {s['rank']:>3} {s['ama_id']} {s['name']}: {s['why']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
