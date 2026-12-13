"""Page data for the app's index hierarchy (docs/SPEC-APP.md section 3a, D80). R5a: first pages only.

Called by ``ama.pages``; writes, under ``apps/web/public/<assets>/``:

- ``pages/<slug>.json``: one index first page (region, commodity, region by commodity): counts by status and
  depth band, links down, and its first 200 sites in name order, each linking into the explorer until site
  pages exist (R5b).
- ``data/pages/slugs.json``: every index slug (the build prerenders these).
- the index sitemap at the root, and the manifest ``data/pages/manifest.json``: each page's content hash
  (its data, the template version and the schema version), so a run rewrites only pages whose hash changed.

Deterministic: no clock, no randomness, a fixed order everywhere. Words shown come from the vocabularies and the
attribute registry; no source id is written to any page.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import math
import pathlib
import re
from collections import defaultdict
from xml.sax.saxutils import escape

import duckdb

from . import attributes, config, explore, ids, pagehtml, schema

PAGE_SIZE = 200
MIN_LIST = 10          # a list of fewer sites than this has no page of its own
SITEMAP_MAX = 50_000   # URLs per sitemap file
STATIC_SITE_BUDGET = 17_000  # site pages published as Worker static assets; the app's files stay under 18,000 of the plan's 20,000
NEARBY_KM, NEARBY_N = 25.0, 8
CONFIDENCE_BANDS = ((0.85, "high"), (0.6, "medium"), (0.0, "low"))  # the word for a confidence; 0 is "not recorded"
RESERVED = {"explore", "assets", "about", "data", "sitemap"}
RESERVED_PREFIXES = ("data-", "model-", "vip", "sitemap")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _num(v: float) -> str:
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.1f}"


def _write(path: pathlib.Path, text: str) -> None:
    data = text.encode()
    if not (path.exists() and path.read_bytes() == data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _dump(obj) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False) + "\n"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _range(lo: float | None, hi: float | None) -> str:
    if lo is None and hi is None:
        return ""
    return f"depth {_num(lo)} m" if lo == hi or hi is None else f"depth {_num(lo)} to {_num(hi)} m" if lo is not None else f"depth to {_num(hi)} m"


def _reserved(slug: str) -> bool:
    return slug in RESERVED or slug.startswith(RESERVED_PREFIXES) or bool(re.search(r"-page-\d+$", slug))


class Vocab:
    """The words pages show, all from the ontology and the attribute registry."""

    def __init__(self) -> None:
        self.status = config.ontology("site_status")
        self.status_label = {k: v["label"] for k, v in self.status["terms"].items()}
        self.disused = self.status["group"]["label"]
        self.disused_members = [self.status_label[k] for k in schema.STATUS if k in schema.LEGACY_STATUS]
        self.commodity = config.ontology("commodity")["terms"]
        groups = config.ontology("commodity_group")["terms"]
        self.group_order = sorted(groups, key=lambda g: (groups[g]["order"], g))
        self.group_label = {g: groups[g]["label"] for g in groups}
        wt, realm = config.ontology("working_type")["terms"], config.ontology("working_realm")["terms"]
        self._working_terms = wt
        self.working = {k: (wt.get(k) or realm.get(k) or {}).get("label") for k in schema.WORKING_TYPE}
        reg = attributes.registry()
        self.attr = {a["id"]: a for a in attributes.attributes("site", "gold")}
        self.how = reg["provenance_labels"]
        self.depth = explore.depth_bands()

    def working_label(self, feature_type: str) -> str | None:
        term = self._working_terms.get(feature_type)
        return term["label"] if term else None

    def label(self, attr: str) -> str:
        return self.attr[attr]["label"]

    def depth_band(self, d: float | None) -> int:
        return len(self.depth["edges"]) + 1 if d is None else bisect.bisect_right(self.depth["edges"], d)


def _measure(v: float | None, note: str | None, how: str | None, vocab: Vocab, unit: str = "m") -> str | None:
    if v is None:
        return None
    q = vocab.attr["depth_m"]["note_labels"].get(note or "", "")
    out = f"{q + ' ' if q else ''}{_num(v)} {unit}"
    if how in vocab.how and how != "source":
        out += f" ({vocab.how[how]})"
    return out


FACT_COLS = ("name", "status", "working_type", "commodity_codes", "position", "discovery_year", "has_production", "depth_m", "length_m", "width_m", "admin1")


def load(gold: pathlib.Path) -> list[dict]:
    """Every gold site, in id order, with the columns pages use."""
    index = json.loads((gold / "index.json").read_text())
    files = [str(gold / e["path"]) for e in index["sites"]]
    comp = ", ".join(f"{c}__provenance, {c}__confidence" for c in FACT_COLS)
    cols = ("ama_id, name, alt_names, status, working_type, commodity_codes, primary_commodity_code, lon, lat, coord_accuracy_m, "
            "discovery_year, has_production, depth_m, length_m, width_m, description, admin1, sources, "
            f"depth_m__note, length_m__note, width_m__note, {comp}")
    rel = duckdb.connect().sql(f"SELECT {cols} FROM read_parquet({files!r}) WHERE country IS NOT NULL ORDER BY ama_id")
    names = [d[0] for d in rel.description]
    return [dict(zip(names, row)) for row in rel.fetchall()]


def load_workings(gold: pathlib.Path) -> dict[str, list[tuple]]:
    """Counts by type with depth ranges of the workings linked to each site: aggregates only, never a position
    (SPEC-PERMALINKS section 4). ``ama_id -> [(type, count, shallowest, deepest)]`` in type order."""
    index = json.loads((gold / "index.json").read_text())
    files = [str(gold / f["path"]) for f in index.get("features", [])]
    if not files:
        return {}
    rel = duckdb.connect().sql(
        "SELECT ama_id, feature_type, count(*), min(coalesce(depth_min_m, depth_m)), max(coalesce(depth_max_m, depth_m)) "
        f"FROM read_parquet({files!r}) WHERE ama_id IS NOT NULL AND feature_type IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2")
    out: dict[str, list[tuple]] = defaultdict(list)
    for ama_id, ftype, n, lo, hi in rel.fetchall():
        out[ama_id].append((ftype, n, lo, hi))
    return out


class Atlas:
    """Everything the pages need, computed once from gold."""

    def __init__(self, gold: pathlib.Path, base: str, host: str) -> None:
        self.base, self.host = base, host
        self.vocab = v = Vocab()
        index = json.loads((gold / "index.json").read_text())
        reg = json.loads((gold / index["regions"]).read_text())
        self.regions = {r["code"]: {"code": r["code"], "name": r["name"], "slug": _slug(r["name"])} for r in reg["regions"]}
        self.sources = json.loads((gold / "sources.json").read_text())
        raw = load(gold)
        # a site from a source that does not allow redistribution has no page (SPEC-PERMALINKS section 4)
        self.withheld = sum(1 for s in raw if any(not self.sources[x]["redistribute"] for x in s["sources"] or []))
        self.sites = [s for s in raw if all(self.sources[x]["redistribute"] for x in s["sources"] or [])]
        # commodity: a raw code is an ontology term, or a term's own name; anything else has no name and is not shown
        by_name = {str(t["name"]).upper(): k for k, t in v.commodity.items()}
        fold = lambda c: c if c in v.commodity else by_name.get(c)  # noqa: E731
        for s in self.sites:
            s["id10"] = s["ama_id"][4:].lower()
            s["cods"] = sorted({fold(c) for c in (s["commodity_codes"] or []) if fold(c)}, key=lambda c: (v.commodity[c]["name"], c))
            p = fold(s["primary_commodity_code"]) if s["primary_commodity_code"] else None
            s["prim"] = p if p in s["cods"] else (s["cods"][0] if s["cods"] else None)
            # one primary commodity for title, prose, breadcrumbs and lists (SPEC-MODEL 7.5, primary_commodity_v1):
            # the primary first, the others after it in (name, code) order
            if s["prim"]:
                s["cods"] = [s["prim"]] + [c for c in s["cods"] if c != s["prim"]]
        self._index_slugs()
        self._site_slugs()
        self.workings = load_workings(gold)
        self.kind_label = {k: v_["label"].lower() for k, v_ in config.ontology("site_kind")["terms"].items()}
        self._by_id = {s["id10"]: s for s in self.sites}
        self._grid: dict[tuple[int, int], list[dict]] = defaultdict(list)
        for s in self.sites:
            self._grid[(math.floor(s["lat"] / 0.25), math.floor(s["lon"] / 0.25))].append(s)
        self._titles()
        self._lists = self.lists()
        self.published = self.plan_published()
        self._clashing = self._clashing_descriptions()
        self.canonical_lookup = {i: self._by_id[i]["slug"][: -len(i)].rstrip("-") for i in sorted(self.published)}

    # ---- slugs -------------------------------------------------------------------------------
    def _index_slugs(self) -> None:
        v = self.vocab
        counts: dict[str, int] = defaultdict(int)
        rc: dict[tuple[str, str], int] = defaultdict(int)
        for s in self.sites:
            for c in s["cods"]:
                counts[c] += 1
                if s["admin1"] in self.regions:
                    rc[(s["admin1"], c)] += 1
        used = {r["slug"] for r in self.regions.values()}
        self.commodities: dict[str, dict] = {}
        for c in sorted(counts, key=lambda c: (v.commodity[c]["name"], c)):
            if counts[c] < MIN_LIST:
                continue
            slug = _slug(v.commodity[c]["name"])
            if slug in used or _reserved(slug):
                slug += "-commodity"
            used.add(slug)
            self.commodities[c] = {"code": c, "name": v.commodity[c]["name"], "slug": slug, "n": counts[c], "group": v.commodity[c]["group"]}
        self.region_commodity = {k: n for k, n in rc.items() if n >= MIN_LIST and k[1] in self.commodities}
        for r in self.regions.values():
            if _reserved(r["slug"]):
                raise ValueError(f"region slug {r['slug']!r} is reserved")
        if len(used) != len(self.regions) + len(self.commodities):
            raise ValueError("a region slug equals a commodity slug")

    def _site_slugs(self) -> None:
        v = self.vocab
        for s in self.sites:
            region = self.regions.get(s["admin1"], {}).get("name", "")
            feats = [v.commodity[s["prim"]]["name"] if s["prim"] else "", v.working.get(s["working_type"]) or ""]
            desc = ids.site_slug(region, s["name"] or "", [f for f in feats if f])
            s["slug"] = f"{desc}-{s['id10']}" if desc else s["id10"]

    # ---- links -------------------------------------------------------------------------------
    def explore_link(self, **q: str) -> str:
        return f"/{self.base}-explore?" + "&".join(f"{k}={v}" for k, v in q.items())

    def crumbs(self, *parts: tuple[str, str | None]) -> list[dict]:
        out = [{"name": "Atlas", "path": f"/{self.base}"}]
        out += [{"name": n, "path": f"/{self.base}-{s}" if s else None} for n, s in parts]
        return out

    # ---- site pages --------------------------------------------------------------------------
    def kind(self, s: dict) -> str:
        return self.kind_label["QUARRY" if s["working_type"] == "QUARRY" else "PROSPECT" if s["status"] == "UNDEVELOPED" else "MINE"]

    def _base_title(self, s: dict) -> str:
        v = self.vocab
        reg = self.regions.get(s["admin1"])
        status = "" if s["status"] in ("UNKNOWN", "OTHER") else v.status_label[s["status"]].lower()
        comm = v.commodity[s["prim"]]["name"].lower() if s["prim"] else ""
        what = " ".join(x for x in (status, comm, self.kind(s)) if x)
        return f"{s['name'] or 'Unnamed site'}: {what}" + (f", {reg['name']}" if reg else "")

    def _titles(self) -> None:
        """A unique title for every site: ``{Name}: {status} {commodity} {kind}, {region}``. A clash adds the next
        distinguishing fact (second commodity, working type, depth band), then the id (SPEC-APP 3a, site page content)."""
        v = self.vocab
        groups: dict[str, list[dict]] = defaultdict(list)
        for s in self.sites:
            s["title"] = self._base_title(s)
            groups[s["title"]].append(s)

        def extras(s: dict) -> list[str]:
            second = [v.commodity[c]["name"] for c in s["cods"] if c != s["prim"]][:1]
            band = v.depth["labels"][v.depth_band(s["depth_m"])] if s["depth_m"] is not None else ""
            return [x for x in (*second, (v.working.get(s["working_type"]) or "").lower(), band) if x]
        for group in (g for g in groups.values() if len(g) > 1):
            for step in range(1, 4):
                counts = defaultdict(int)
                for s in group:
                    s["title"] = f"{self._base_title(s)} ({', '.join(extras(s)[:step])})" if extras(s) else self._base_title(s)
                    counts[s["title"]] += 1
                if max(counts.values()) == 1:
                    break
            for s in group:
                if counts[s["title"]] > 1:
                    s["title"] = f"{s['title']} [{s['id10']}]"

    def _nearby(self, s: dict) -> list[dict]:
        """The eight nearest other sites within 25 km (a grid of 0.25 degree cells; ties by id)."""
        grid = self._grid
        cos = math.cos(math.radians(s["lat"]))
        reach_lat = 1 + int(NEARBY_KM / 111.2 / 0.25)
        reach_lon = 1 + int(NEARBY_KM / (111.2 * max(cos, 0.2)) / 0.25)
        ci, cj = math.floor(s["lat"] / 0.25), math.floor(s["lon"] / 0.25)
        found = []
        for i in range(ci - reach_lat, ci + reach_lat + 1):
            for j in range(cj - reach_lon, cj + reach_lon + 1):
                for o in grid.get((i, j), ()):
                    if o is s:
                        continue
                    d = math.hypot((o["lat"] - s["lat"]) * 111.2, (o["lon"] - s["lon"]) * 111.2 * cos)
                    if d <= NEARBY_KM:
                        found.append((d, o["id10"], o))
        return [(d, o) for d, _, o in sorted(found, key=lambda x: (x[0], x[1]))[:NEARBY_N]]

    def link(self, s: dict) -> str:
        """A site's page slug when it is published; otherwise its place in the explorer (never a dead link)."""
        return s["slug"] if s["id10"] in self.published else self.explore_link(sel=s["ama_id"])

    def is_thin(self, s: dict) -> bool:
        """Only a name and a position: no commodity, no status but Unknown, no depth, no workings (SPEC-APP 3a)."""
        return not s["cods"] and s["status"] == "UNKNOWN" and s["depth_m"] is None and s["ama_id"] not in self.workings

    def plan_published(self) -> set[str]:
        """The sites whose pages are Worker static assets: those the index first pages list (200 per page) and the three
        deepest of each, in the order region pages, commodity pages, region-by-commodity pages by size, until the budget
        is spent. A site not in the set links into the explorer from every list."""
        order = sorted(self._lists, key=lambda k: ({"region": 0, "commodity": 1, "region-commodity": 2}[self._lists[k]["kind"]], -len(self._lists[k]["sites"]), k))
        out: set[str] = set()
        for slug in order:
            chosen = self.first_page_sites(self._lists[slug])
            fresh = [s["id10"] for s in chosen if s["id10"] not in out]
            if len(out) + len(fresh) > STATIC_SITE_BUDGET:
                room = STATIC_SITE_BUDGET - len(out)
                out |= set(fresh[:room])
                break
            out |= set(fresh)
        return out

    @staticmethod
    def ordered(sites: list[dict]) -> list[dict]:
        return sorted(sites, key=lambda s: (not s["name"], (s["name"] or "").casefold(), s["id10"]))

    def first_page_sites(self, lst: dict) -> list[dict]:
        top = self.ordered(lst["sites"])[:PAGE_SIZE]
        return top + [s for s in self.deepest(lst["sites"]) if s not in top]

    @staticmethod
    def deepest(sites: list[dict], n: int = 3) -> list[dict]:
        return sorted((s for s in sites if s["depth_m"]), key=lambda s: (-s["depth_m"], s["id10"]))[:n]

    def _clashing_descriptions(self) -> set[str]:
        """Sites whose meta description would equal another published page's: they take the id as the last distinguishing fact."""
        seen: dict[str, str] = {}
        clash: set[str] = set()
        for i in sorted(self.published):
            d = self.card(self._by_id[i], dedupe=False)["d"]
            if d in seen:
                clash |= {i, seen[d]}
            seen[d] = i
        return clash

    def card(self, s: dict, dedupe: bool = True) -> dict:
        v = self.vocab
        reg = self.regions.get(s["admin1"])
        status = v.status_label.get(s["status"], s["status"])
        comms = [v.commodity[c]["name"] for c in s["cods"]]
        wt = v.working.get(s["working_type"])
        how = lambda col: v.how.get(s.get(f"{col}__provenance") or "", "not recorded")  # noqa: E731

        def conf(col: str) -> str:
            c = s.get(f"{col}__confidence") or 0
            return next((w for floor, w in CONFIDENCE_BANDS if c > floor or (floor == 0 and c > 0)), "")
        facts: list[list[str]] = [[v.label("status"), status, how("status"), conf("status")]]
        if wt:
            facts.append([v.label("working_type"), wt, how("working_type"), conf("working_type")])
        if comms:
            facts.append([v.label("commodity_codes"), ", ".join(comms), how("commodity_codes"), conf("commodity_codes")])
        acc = s["coord_accuracy_m"]
        facts.append([v.label("position"), f"{s['lat']:.5f}, {s['lon']:.5f}" + (f" (recorded to about {_num(acc)} m)" if acc else ""), how("position"), conf("position")])
        for col in ("depth_m", "length_m", "width_m"):
            if s[col] is not None:
                q = v.attr["depth_m"]["note_labels"].get(s[f"{col}__note"] or "", "")
                facts.append([v.label(col), f"{q + ' ' if q else ''}{_num(s[col])} m", how(col), conf(col)])
        if s["discovery_year"]:
            facts.append([v.label("discovery_year"), str(s["discovery_year"]), how("discovery_year"), conf("discovery_year")])
        if s["has_production"] is not None:
            facts.append([v.label("has_production"), "Yes" if s["has_production"] else "No", how("has_production"), conf("has_production")])
        if s["alt_names"]:
            facts.append([v.label("alt_names"), "; ".join(s["alt_names"]), "", ""])
        if reg:
            facts.append([v.label("admin1"), reg["name"], how("admin1"), conf("admin1")])
        work = [[v.working_label(f), n, _range(lo, hi)] for f, n, lo, hi in self.workings.get(s["ama_id"], []) if v.working_label(f)]
        subject = s["name"] or "Unnamed site"
        kind = self.kind(s)
        # the prose: sentence templates chosen by which fields are known; nothing is said that the data does not hold
        what = " ".join(x for x in ("" if s["status"] in ("UNKNOWN", "OTHER") else status.lower(), comms[0].lower() if comms else "", kind) if x)
        prose = [f"{subject} is recorded as {'an' if what[0] in 'aeiou' else 'a'} {what}{' in ' + reg['name'] if reg else ''}."]
        if len(comms) > 1:
            prose.append(f"The records name {_join([c.lower() for c in comms])} as its commodities.")
        depth = next((f for f in facts if f[0] == v.label("depth_m")), None)
        if depth:
            prose.append(f"Its recorded depth is {depth[1]}" + (f" ({depth[2]})." if depth[2] != "not recorded" else "."))
        if work:
            prose.append("Linked workings: " + _join([f"{n} {w.lower()}{'' if n == 1 else 's'}" + (f" ({rng})" if rng else "") for w, n, rng in work[:4]]) + ".")
        if s["discovery_year"]:
            prose.append(f"It was first recorded in {s['discovery_year']}" + (", and production is recorded." if s["has_production"] else "."))
        if len(prose) < 4 and acc:
            prose.append(f"Its position is recorded to about {_num(acc)} m.")
        prose = prose[:4]
        if len(prose) < 2:
            prose.append(f"Its recorded position is {s['lat']:.4f}, {s['lon']:.4f}.")
        detail = " ".join(x for x in (
            f"Recorded depth {depth[1]}." if depth else "",
            f"{sum(n for _, n, _ in work)} linked workings." if work else "",
            f"First recorded {s['discovery_year']}." if s["discovery_year"] else "") if x)
        crumbs: list[tuple[str, str]] = []
        links = []
        for c in s["cods"]:
            cm = self.commodities.get(c)
            rc = f"{cm['slug']}-in-{reg['slug']}" if cm and reg and (reg["code"], c) in self.region_commodity else None
            links.append([v.commodity[c]["name"], cm["slug"] if cm else None, rc])
        if reg:
            crumbs.append((reg["name"], reg["slug"]))
            if s["prim"] in self.commodities and (reg["code"], s["prim"]) in self.region_commodity:
                crumbs.append((f"{self.commodities[s['prim']]['name']} in {reg['name']}", f"{self.commodities[s['prim']]['slug']}-in-{reg['slug']}"))
        elif s["prim"] in self.commodities:
            crumbs.append((self.commodities[s["prim"]]["name"], self.commodities[s["prim"]]["slug"]))
        nearby = [[o["name"] or "Unnamed site", self.link(o), f"{d:.1f} km", v.status_label.get(o["status"], o["status"])] for d, o in self._nearby(s)]
        sources = sorted(s["sources"] or [])
        place = f" in {reg['name']}" if reg else ""
        desc = f"{subject}, {what}{place}. {detail} Position {s['lat']:.4f}, {s['lon']:.4f}.".replace("  ", " ")
        if dedupe and s["id10"] in self._clashing:
            desc += f" Record {s['id10']}."
        return {
            "u": s["slug"], "n": subject, "t": s["title"], "d": desc, "id": s["id10"],
            "la": round(s["lat"], 6), "lo": round(s["lon"], 6), "r": reg["name"] if reg else None,
            "p": prose, "f": facts, "w": work, "k": links, "nb": nearby, "x": s["description"] or None,
            "c": [[n, sl] for n, sl in crumbs], "s": sources, "e": self.explore_link(sel=s["ama_id"]),
            "thin": self.is_thin(s),
        }

    def source_blocks(self) -> dict[str, dict]:
        """The attribution block of each source (a licence condition): the one place a source is named."""
        keep = ("title", "publisher", "licence", "licence_url", "attribution", "url")
        return {sid: {k: src[k] for k in keep} for sid, src in sorted(self.sources.items())}

    # ---- index pages -------------------------------------------------------------------------
    def row(self, s: dict) -> list:
        v = self.vocab
        return [self.link(s), s["name"] or "", v.status_label.get(s["status"], s["status"]), ", ".join(v.commodity[c]["name"] for c in s["cods"][:3])]

    def counts(self, sites: list[dict]) -> dict:
        v = self.vocab
        by_status: dict[str, int] = defaultdict(int)
        by_depth = [0] * (len(v.depth["labels"]))
        for s in sites:
            by_status[s["status"]] += 1
            by_depth[v.depth_band(s["depth_m"])] += 1
        legacy = sum(n for k, n in by_status.items() if k in schema.LEGACY_STATUS)
        return {"status": [{"label": v.status_label[k], "n": by_status[k]} for k in schema.STATUS if by_status[k]],
                "disused": {"label": v.disused, "n": legacy},
                "depth": [{"label": v.depth["labels"][i], "n": n} for i, n in enumerate(by_depth) if n]}

    def lists(self) -> dict[str, dict]:
        """Every index list: slug -> its sites and the facts of the page. Landing is separate."""
        v = self.vocab
        out: dict[str, dict] = {}
        by_region: dict[str, list] = defaultdict(list)
        by_comm: dict[str, list] = defaultdict(list)
        by_rc: dict[tuple[str, str], list] = defaultdict(list)
        for s in self.sites:
            if s["admin1"] in self.regions:
                by_region[s["admin1"]].append(s)
            for c in s["cods"]:
                if c in self.commodities:
                    by_comm[c].append(s)
                    if (s["admin1"], c) in self.region_commodity:
                        by_rc[(s["admin1"], c)].append(s)
        for code in sorted(self.regions):
            r = self.regions[code]
            sites = by_region[code]
            comm_n: dict[str, int] = defaultdict(int)
            for s in sites:
                for c in s["cods"]:
                    comm_n[c] += 1
            out[r["slug"]] = {
                "kind": "region", "title_of": f"Mine sites in {r['name']}", "sites": sites, "crumbs": [(r["name"], None)],
                "explore": self.explore_link(a1=code, leg="0"),
                "children": [{"label": self.commodities[c]["name"], "n": n, "slug": f"{self.commodities[c]['slug']}-in-{r['slug']}"}
                             for c, n in sorted(comm_n.items(), key=lambda kv: (-kv[1], self.commodities.get(kv[0], {}).get("name", kv[0])))
                             if (code, c) in self.region_commodity],
                "children_title": "Commodities",
            }
        for c in sorted(self.commodities, key=lambda c: self.commodities[c]["slug"]):
            cm = self.commodities[c]
            sites = by_comm[c]
            rn: dict[str, int] = defaultdict(int)
            for s in sites:
                if s["admin1"] in self.regions:
                    rn[s["admin1"]] += 1
            out[cm["slug"]] = {
                "kind": "commodity", "title_of": f"{cm['name']} mine sites in Australia", "sites": sites, "crumbs": [(cm["name"], None)],
                "explore": self.explore_link(c=c, leg="0"),
                "children": [{"label": self.regions[r]["name"], "n": n, "slug": f"{cm['slug']}-in-{self.regions[r]['slug']}"}
                             for r, n in sorted(rn.items(), key=lambda kv: (-kv[1], kv[0])) if (r, c) in self.region_commodity],
                "children_title": "Regions",
            }
        for (r, c), sites in sorted(by_rc.items()):
            reg, cm = self.regions[r], self.commodities[c]
            out[f"{cm['slug']}-in-{reg['slug']}"] = {
                "kind": "region-commodity", "title_of": f"{cm['name']} mine sites in {reg['name']}", "sites": sites,
                "crumbs": [(reg["name"], reg["slug"]), (cm["name"], None)],
                "explore": self.explore_link(a1=r, c=c, leg="0"), "children": [], "children_title": "",
            }
        return out

    def list_pages(self, slug: str, lst: dict):
        """The first page of a list: ``(key, page)`` with key ``i/<slug>`` (a static asset). It carries the counts, an intro
        paragraph written from them, links down, and the first 200 sites in name order, each linking to its site page.
        Later pages and the rest of the sites arrive with the bucket (R5b-2); until then the page says how many more there are."""
        v = self.vocab
        sites = self.ordered(lst["sites"])
        n = len(sites)
        counts = self.counts(sites)
        top_status = max(counts["status"], key=lambda s: s["n"])
        intro = [f"{lst['title_of']}: {n:,} recorded sites, of which {counts['disused']['n']:,} ({100 * counts['disused']['n'] // n} percent) are "
                 f"{counts['disused']['label'].lower()}. The commonest status is {top_status['label'].lower()} ({top_status['n']:,})."]
        if lst["children"]:
            intro.append(f"{lst['children_title']} with the most sites: " + _join([f"{c['label']} ({c['n']:,})" for c in lst["children"][:3]]) + ".")
        deep = self.deepest(sites)
        page = {
            "kind": lst["kind"], "slug": slug, "total": n, "shown": min(n, PAGE_SIZE),
            "h1": lst["title_of"], "title": f"{lst['title_of']}: {n:,} sites",
            "description": f"{lst['title_of']}: {n:,} recorded sites, {counts['disused']['n']:,} {counts['disused']['label'].lower()}. "
                           f"From open government data; not for navigation or safety decisions.",
            "crumbs": self.crumbs(*lst["crumbs"][:-1], (lst["crumbs"][-1][0], None)), "explore": lst["explore"],
            "intro": intro, "deepest": [[s["name"] or "Unnamed site", self.link(s), f"{_num(s['depth_m'])} m"] for s in deep],
            "rows": [self.row(s) for s in sites[:PAGE_SIZE]],
            "children": lst["children"], "children_title": lst["children_title"], **counts,
        }
        yield f"i/{slug}", page

    # ---- landing summary and sitemaps --------------------------------------------------------
    def landing(self) -> dict:
        v = self.vocab
        regions = []
        for r in self.regions.values():
            n = sum(1 for s in self.sites if s["admin1"] == r["code"])
            regions.append({"code": r["code"], "name": r["name"], "sites": n, "slug": r["slug"]})
        groups = []
        for g in v.group_order:
            comms = [c for c in self.commodities.values() if c["group"] == g]
            if comms:
                groups.append({"code": g, "label": v.group_label[g],
                               "commodities": [{"name": c["name"], "sites": c["n"], "slug": c["slug"]} for c in sorted(comms, key=lambda c: (-c["n"], c["slug"]))]})
        return {"regions": sorted(regions, key=lambda r: (-r["sites"], r["code"])), "groups": groups,
                "disused": {"label": v.disused, "members": v.disused_members}}

    def all_pages(self):
        """Every generated page as ``(key, payload)``, in a fixed order: ``i/<slug>`` an index first page and ``s/<id>`` a
        published site page. Both are Worker static assets."""
        for slug in sorted(self._lists):
            yield from self.list_pages(slug, self._lists[slug])
        for i in sorted(self.published):
            yield f"s/{i}", self.card(self._by_id[i])

    def sitemaps(self) -> dict[str, str]:
        """Canonical URLs only: one file for the landing page, the explorer and the index pages, site files by region
        (published and not thin; at most SITEMAP_MAX each), and the sitemap index naming them."""
        base, host = self.base, self.host

        def urlset(paths: list[str]) -> str:
            assert len(paths) <= SITEMAP_MAX
            return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                    + "".join(f"<url><loc>{escape(f'https://{host}{p}')}</loc></url>\n" for p in paths) + "</urlset>\n")
        files = {f"{base}-sitemap-pages.xml": urlset([f"/{base}", f"/{base}-explore"] + [f"/{base}-{slug}" for slug in sorted(self._lists)])}
        by_region: dict[str, list[str]] = defaultdict(list)
        for i in self.published:
            s = self._by_id[i]
            if not self.is_thin(s):
                by_region[self.regions[s["admin1"]]["slug"] if s["admin1"] in self.regions else "unplaced"].append(f"/{base}-{s['slug']}")
        for region in sorted(by_region):
            paths = sorted(by_region[region])
            for i in range(0, len(paths), SITEMAP_MAX):
                files[f"{base}-sitemap-sites-{region}{'' if i == 0 else f'-{i // SITEMAP_MAX + 1}'}.xml"] = urlset(paths[i:i + SITEMAP_MAX])
        files[f"{base}-sitemap.xml"] = ('<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                       + "".join(f"<sitemap><loc>{escape(f'https://{host}/{n}')}</loc></sitemap>\n" for n in sorted(files)) + "</sitemapindex>\n")
        return files


MANIFEST_VERSION = 3
TEMPLATE_VERSION = "r5b1-1"  # bump when a template's wording or the page data's shape changes: every page's hash then changes
CSS_NAME = "pages.css"


def page_hash(payload: object, salt: str) -> str:
    """A page's content hash: its data, the template version, the schema version and the stylesheet (``salt``)."""
    return hashlib.sha256((salt + "\x1f" + json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)).encode()).hexdigest()[:12]


def manifest_text(head: dict, pages: dict[str, str]) -> str:
    """One page a line, so a change is a readable diff."""
    return json.dumps(head, sort_keys=True)[:-1] + ', "pages": {\n' + ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(pages.items())) + "\n}}\n"


def diff(new: dict[str, str], old: dict[str, str]) -> dict[str, list[str]]:
    return {"added": sorted(set(new) - set(old)), "removed": sorted(set(old) - set(new)),
            "changed": sorted(k for k in new if k in old and old[k] != new[k])}


def write(public: pathlib.Path, gold: pathlib.Path, base: str, assets: str, host: str, manifest: pathlib.Path,
          css: pathlib.Path, dry_run: bool = False, only_manifest: bool = False) -> dict:
    """Generate the pages as static files: ``<base>-<slug>.html`` for each index first page and each published site, the
    stylesheet, the canonical-slug lookup the Worker uses to redirect, and the sitemaps. Every page's content hash is recorded
    in ``manifest`` (committed); only a page whose hash changed, or whose file is missing, is rendered again. ``dry_run`` reports
    against the manifest and writes nothing; ``only_manifest`` writes just the manifest."""
    atlas = Atlas(gold, base, host)
    stylesheet = css.read_text()
    blocks = atlas.source_blocks()
    salt = (f"{TEMPLATE_VERSION}\x1f{schema.SCHEMA_VERSION}\x1f{hashlib.sha256(stylesheet.encode()).hexdigest()[:12]}\x1f"
            + hashlib.sha256(json.dumps(blocks, sort_keys=True).encode()).hexdigest()[:12])
    hashes = {key: page_hash(payload, salt) for key, payload in atlas.all_pages()}
    old = json.loads(manifest.read_text())["pages"] if manifest.exists() else {}
    report = diff(hashes, old)
    thin = sum(1 for i in atlas.published if atlas.is_thin(atlas._by_id[i]))
    result = {"sites": len(atlas.sites), "withheld": atlas.withheld, "regions": len(atlas.regions), "commodities": len(atlas.commodities),
              "pages": len(hashes), "landing": atlas.landing(), "report": report, "index_pages": sum(1 for k in hashes if k[0] == "i"),
              "site_pages": len(atlas.published), "thin": thin, "unpublished": len(atlas.sites) - len(atlas.published),
              **{k: len(v) for k, v in report.items()}, "unchanged": len(hashes) - len(report["added"]) - len(report["changed"])}
    if dry_run:
        return result
    head = {"version": MANIFEST_VERSION, "template": TEMPLATE_VERSION, "schema_version": schema.SCHEMA_VERSION}
    _write(manifest, manifest_text(head, hashes))
    if only_manifest:
        return result
    ctx = pagehtml.Ctx(base, assets, host, blocks)
    _write(public / assets / CSS_NAME, stylesheet)
    _write(public / assets / "data" / "pages" / "canonical.json", _dump(atlas.canonical_lookup))
    want = set()
    for key, payload in atlas.all_pages():
        name = f"{base}-{payload['slug'] if key[0] == 'i' else payload['u']}.html"
        want.add(name)
        _write(public / name, pagehtml.render_index(ctx, payload) if key[0] == "i" else pagehtml.render_site(ctx, payload, noindex=payload["thin"]))
    for p in sorted(public.glob(f"{base}-*.html")):
        if p.name not in want and p.name != f"{base}-explore.html":
            p.unlink()
    sitemaps = atlas.sitemaps()
    for name, text in sitemaps.items():
        _write(public / name, text)
    for p in public.glob(f"{base}-sitemap*.xml"):
        if p.name not in sitemaps:
            p.unlink()
    return result
