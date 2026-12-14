"""Site payloads and their shards (docs/SPEC-APP.md section 3a, D87): the data the Worker renders a site page from.

One presentation-generic JSON object per site of every region (none for a source with `redistribute: false`). The
renderer knows no attribute: sections, their order, labels and wording come from the attribute registry, the
vocabularies and the related views, through ``sitepages.Atlas.card`` and ``Atlas.detail``. Shards are
``<assets>/data/sites/<bucket>.json`` (``{ama_id: payload}``), with ``bucket(id) = int(id[4:7] in base32) mod n``.

Deterministic: no clock, no randomness; sorted keys and a fixed order everywhere.
"""
from __future__ import annotations

import json
import pathlib
from collections import defaultdict

from . import sitepages

PAYLOAD_VERSION = 1
B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"  # RFC 4648
SHARD_TARGET = 250_000  # bytes: no shard above about this
TABLE_ROWS = 50  # rows of a table in a payload; `more` counts the rest
BATCH = 6_000  # sites whose detail and view rows are loaded at once
NOTICE_THIN = "Only a name and a position are recorded for this site."
NOTICE_DOUBTFUL = "A recorded value failed a consistency check; it is shown as doubtful, never as a fact."
WORKINGS_NOTE = "Counts by type; individual openings are not listed."


def bucket(ama_id: str, n: int) -> int:
    """The shard of an id: the three characters after ``AMA-`` read as a big-endian base32 number, mod ``n``."""
    v = 0
    for ch in ama_id[4:7]:
        v = v * 32 + B32.index(ch)
    return v % n


def dumps(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _cite(name: str, date: str) -> str:
    return f"{name}, {date}" if name and date else name or ""


def _facts(rows: list[list[str]]) -> dict:
    out = []
    for r in rows:
        if len(r) > 6:  # a doubtful value: the value, flagged, with its wording
            row = {"label": r[0], "value": r[6], "note": r[1], "doubtful": True}
        else:
            row = {"label": r[0], "value": r[1]}
            note = ", ".join(x for x in (r[2] if r[2] and r[2] != "not recorded" else "", f"{r[3]} confidence" if r[3] else "") if x)
            if note:
                row["note"] = note
        if r[4]:
            row["source"] = r[4]
        if r[5]:
            row["date"] = r[5]
        out.append(row)
    return {"t": "facts", "rows": out}


def _table(columns: list[str], rows: list[list[str]], caption: str | None = None) -> dict:
    t: dict = {"t": "table", "columns": columns, "rows": rows[:TABLE_ROWS]}
    if caption:
        t["caption"] = caption
    if len(rows) > TABLE_ROWS:
        t["more"] = len(rows) - TABLE_ROWS
    return t


def _detail_blocks(g: dict) -> list[dict]:
    blocks: list[dict] = [{"t": "note", "text": n} for n in g["n"]]
    if g["f"]:
        blocks.append(_facts(g["f"]))
    for tb in g["t"]:
        blocks.append(_table(tb["c"] + ["Source"], [r[:-2] + [_cite(r[-2], r[-1])] for r in tb["r"]], tb["h"]))
    for x in g["x"]:  # one text block per text: "<kind>: <text>", attributed; a doubtful note follows it
        cite = _cite(x[2], x[3])
        prev = blocks[-1] if blocks else None
        para = f"{x[0]}: {x[1]}"
        if prev and prev["t"] == "text" and prev.get("attribution", "") == cite and not x[4] and prev["paras"][-1].startswith(f"{x[0]}: "):
            prev["paras"].append(para)
        else:
            blocks.append({"t": "text", "paras": [para], **({"attribution": cite} if cite else {})})
        if x[4]:
            blocks.append({"t": "note", "text": x[4]})
    return blocks


def payload(atlas: sitepages.Atlas, s: dict) -> dict:
    """One site's payload (SPEC-APP 3a): display strings only, in the order the page shows them."""
    c = atlas.card(s)
    v = atlas.vocab
    path = lambda slug: f"/{atlas.base}-{slug}"  # noqa: E731
    sections = [{"id": "summary", "title": "Summary", "blocks": [{"t": "text", "paras": [" ".join(c["p"])]}]},
                {"id": "facts", "title": "Facts", "blocks": [_facts(c["f"])]}]
    if c["w"]:
        sections.append({"id": "workings", "title": "Recorded workings", "blocks": [
            {"t": "note", "text": WORKINGS_NOTE}, _table(["Working", "Count", "Depth"], [[w[0], f"{w[1]:,}", w[2]] for w in c["w"]])]})
    if c["k"]:
        items = []
        for name, cslug, rc in c["k"]:
            items.append({"text": name, "href": path(cslug)} if cslug else {"text": name})
            if rc:
                items.append({"text": f"{name} in {c['r']}", "href": path(rc)})
        sections.append({"id": "commodities", "title": "Commodities", "blocks": [{"t": "list", "items": items}]})
    if c["x"]:
        sections.append({"id": "description", "title": "Description", "blocks": [{"t": "text", "paras": [c["x"]]}]})
    for g in c["g"]:
        sections.append({"id": g["id"], "title": g["h"], "blocks": _detail_blocks(g)})
    # sources: the site's catalogue sources, then each product a view row came from (the attribution is a licence condition)
    srcs = [{"name": atlas.sources[i]["title"], "licence": atlas.sources[i]["licence"], "attribution": atlas.sources[i]["attribution"],
             "url": atlas.sources[i]["url"], "retrieved": str(atlas.sources[i]["fetched_at"])[:10]} for i in c["s"]]
    named = {x["name"] for x in srcs}
    cited = {r[4] for g in c["g"] for r in g["f"]} | {r[-2] for g in c["g"] for t in g["t"] for r in t["r"]} | {x[2] for g in c["g"] for x in g["x"]} | {r[4] for r in c["f"]}
    cited = {n for x in cited if x for n in x.split("; ")}
    for p in sorted(atlas.products.values(), key=lambda p: p["title"]):
        if p["title"] in cited and p["title"] not in named:
            srcs.append({"name": p["title"], "licence": p["licence"], "attribution": p["attribution"], "url": p["url"], "retrieved": p["retrieved"]})
            named.add(p["title"])
    notices = ([NOTICE_THIN] if c["thin"] else []) + ([NOTICE_DOUBTFUL] if any(len(r) > 6 for r in c["f"]) else [])
    title = c["t"]
    out = {
        "v": PAYLOAD_VERSION, "id": s["ama_id"], "slug": s["slug"][: -len(s["id10"])].rstrip("-"), "title": title,
        "breadcrumbs": [{"label": "Atlas", "href": f"/{atlas.base}"}] + [{"label": n, "href": path(sl)} for n, sl in c["c"]] + [{"label": c["n"]}],
        "place": {"lat": c["la"], "lon": c["lo"], **({"region": c["r"]} if c["r"] else {})},
        "status": {"label": v.status_label.get(s["status"], s["status"]), "tone": s["status"].lower()},
        "notices": notices, "sections": sections, "sources": srcs,
        "nearby": [{"title": o["name"] or "Unnamed site", "href": path(o["slug"]), "distance_km": round(d, 1)} for d, o in atlas._nearby(s)],
        "explorer_href": c["e"], "edition": atlas.edition,
    }
    if ": " in title:
        sub = title.split(": ", 1)[1]
        out["subtitle"] = sub[:1].upper() + sub[1:]
    return out


def payloads(atlas: sitepages.Atlas, ids: list[str] | None = None):
    """``(ama_id, payload)`` for the given ids (default: every site), in id order; detail and views load in batches."""
    by_ama = {s["ama_id"]: s for s in atlas.sites}
    ids = sorted(ids if ids is not None else by_ama)
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        atlas._detail = sitepages.load_detail(atlas.gold, chunk, atlas._detail_attrs)
        atlas._views = sitepages.load_views(atlas.gold, chunk)
        for a in chunk:
            atlas._detail.setdefault(a, {})
            yield a, payload(atlas, by_ama[a])
    atlas._detail, atlas._views = {}, {}


def choose_n(sizes: dict[str, int], target: int = SHARD_TARGET) -> int:
    """The smallest bucket count whose largest shard (the sum of its payloads' bytes) is at most ``target``."""
    total = sum(sizes.values())
    n = max(1, -(-total // target))
    while True:
        acc: dict[int, int] = defaultdict(int)
        for a, b in sizes.items():
            acc[bucket(a, n)] += b + len(a) + 4
        if max(acc.values()) <= target:
            return n
        n += max(1, n // 50)


def shards(texts: dict[str, str], n: int) -> dict[int, str]:
    """Shard text by bucket: ``{"<id>":<payload>,...}`` in id order (sorted keys), from each payload's own JSON text."""
    by: dict[int, list[str]] = defaultdict(list)
    for a in sorted(texts):
        by[bucket(a, n)].append(a)
    return {b: "{" + ",".join(f"{json.dumps(a)}:{texts[a]}" for a in ids) + "}\n" for b, ids in sorted(by.items())}


def write_fixtures(atlas: sitepages.Atlas, ids: list[str], out: pathlib.Path) -> list[pathlib.Path]:
    """Pretty-printed, sorted payloads for the renderer's tests (apps/web/test/fixtures/site/<ama_id>.json)."""
    paths = []
    for a, p in payloads(atlas, ids):
        path = out / f"{a}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(p, sort_keys=True, indent=2, ensure_ascii=False) + "\n")
        paths.append(path)
    return paths
