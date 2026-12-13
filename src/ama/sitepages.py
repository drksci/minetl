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
import pathlib
import re
from collections import defaultdict
from xml.sax.saxutils import escape

import duckdb

from . import attributes, config, explore, schema

PAGE_SIZE = 200
MIN_LIST = 10          # a list of fewer sites than this has no page of its own
SITEMAP_MAX = 50_000   # URLs per sitemap file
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
        self.working = {k: (wt.get(k) or realm.get(k) or {}).get("label") for k in schema.WORKING_TYPE}
        reg = attributes.registry()
        self.attr = {a["id"]: a for a in attributes.attributes("site", "gold")}
        self.how = reg["provenance_labels"]
        self.depth = explore.depth_bands()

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


def load(gold: pathlib.Path) -> list[dict]:
    """Every gold site, in id order, with the columns pages use."""
    index = json.loads((gold / "index.json").read_text())
    files = [str(gold / e["path"]) for e in index["sites"]]
    cols = ("ama_id, name, alt_names, status, working_type, commodity_codes, primary_commodity_code, lon, lat, coord_accuracy_m, "
            "discovery_year, has_production, depth_m, length_m, width_m, description, admin1, sources, "
            "depth_m__note, length_m__note, width_m__note, depth_m__provenance, length_m__provenance, width_m__provenance")
    rel = duckdb.connect().sql(f"SELECT {cols} FROM read_parquet({files!r}) WHERE country IS NOT NULL ORDER BY ama_id")
    names = [d[0] for d in rel.description]
    return [dict(zip(names, row)) for row in rel.fetchall()]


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
        self._index_slugs()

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

    # ---- links -------------------------------------------------------------------------------
    def explore_link(self, **q: str) -> str:
        return f"/{self.base}-explore?" + "&".join(f"{k}={v}" for k, v in q.items())

    def crumbs(self, *parts: tuple[str, str | None]) -> list[dict]:
        out = [{"name": "Atlas", "path": f"/{self.base}"}]
        out += [{"name": n, "path": f"/{self.base}-{s}" if s else None} for n, s in parts]
        return out

    # ---- index pages -------------------------------------------------------------------------
    def row(self, s: dict) -> list:
        v = self.vocab
        return [self.explore_link(sel=s["ama_id"]), s["name"] or "", v.status_label.get(s["status"], s["status"]), ", ".join(v.commodity[c]["name"] for c in s["cods"][:3])]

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

    def page(self, slug: str, lst: dict) -> dict:
        """The first page of a list: counts, links and its first PAGE_SIZE sites in name order. The rest of the
        sites are in the explorer until R5b adds site pages and later pages (docs/SPEC-APP.md section 3a)."""
        sites = sorted(lst["sites"], key=lambda s: (not s["name"], (s["name"] or "").casefold(), s["id10"]))
        n = len(sites)
        page = {
            "kind": lst["kind"], "slug": slug, "total": n, "shown": min(n, PAGE_SIZE),
            "h1": lst["title_of"], "title": f"{lst['title_of']}: {n:,} sites",
            "description": f"{n:,} recorded mine sites. {lst['title_of']}, from open government data. Not for navigation or safety decisions.",
            "crumbs": self.crumbs(*lst["crumbs"][:-1], (lst["crumbs"][-1][0], None)), "explore": lst["explore"],
            "rows": [self.row(s) for s in sites[:PAGE_SIZE]],
            "children": lst["children"], "children_title": lst["children_title"],
        }
        page.update(self.counts(sites))
        return page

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

    def sitemaps(self, slugs: list[str]) -> dict[str, str]:
        """The index sitemap: the landing page, the explorer and every index page (canonical URLs only), and the
        sitemap index naming it. Site sitemaps arrive with the site pages (R5b)."""
        base, host = self.base, self.host
        paths = [f"/{base}", f"/{base}-explore"] + [f"/{base}-{s}" for s in slugs]
        assert len(paths) <= SITEMAP_MAX
        body = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                + "".join(f"<url><loc>{escape(f'https://{host}{p}')}</loc></url>\n" for p in paths) + "</urlset>\n")
        name = f"{base}-sitemap-pages.xml"
        index = ('<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                 f"<sitemap><loc>{escape(f'https://{host}/{name}')}</loc></sitemap>\n</sitemapindex>\n")
        return {name: body, f"{base}-sitemap.xml": index}


MANIFEST_VERSION = 1
TEMPLATE_VERSION = "r5a-1"  # bump when the page data's shape or wording changes: every page's hash then changes


def page_hash(text: str) -> str:
    """A page's content hash: its data, the template version and the schema version of the edition."""
    return hashlib.sha256(f"{TEMPLATE_VERSION}\x1f{schema.SCHEMA_VERSION}\x1f{text}".encode()).hexdigest()[:16]


def write(public: pathlib.Path, gold: pathlib.Path, base: str, assets: str, host: str, manifest: pathlib.Path,
          dry_run: bool = False) -> dict:
    """Write the index first pages' data, the slug table and the sitemaps, and record each page's hash in
    ``manifest``. A page is written only when its hash changed; pages no longer in the hierarchy are removed.
    ``dry_run`` reports and writes nothing."""
    atlas = Atlas(gold, base, host)
    out = public / assets
    lists = atlas.lists()
    pages = {slug: _dump(atlas.page(slug, lists[slug])) for slug in sorted(lists)}
    hashes = {slug: page_hash(text) for slug, text in pages.items()}
    old = json.loads(manifest.read_text())["pages"] if manifest.exists() else {}
    report = {"added": sorted(set(hashes) - set(old)), "removed": sorted(set(old) - set(hashes)),
              "changed": sorted(s for s in hashes if s in old and old[s] != hashes[s])}
    report["unchanged"] = len(hashes) - len(report["added"]) - len(report["changed"])
    result = {"sites": len(atlas.sites), "withheld": atlas.withheld, "regions": len(atlas.regions), "commodities": len(atlas.commodities),
              "pages": len(pages), "landing": atlas.landing(), **{k: (len(v) if isinstance(v, list) else v) for k, v in report.items()},
              "report": report}
    if dry_run:
        return result
    for slug in report["added"] + report["changed"]:
        _write(out / "pages" / f"{slug}.json", pages[slug])
    for slug in report["removed"]:
        (out / "pages" / f"{slug}.json").unlink(missing_ok=True)
    for slug in hashes:  # a fresh checkout has the manifest but not the git-ignored page files
        if not (out / "pages" / f"{slug}.json").exists():
            _write(out / "pages" / f"{slug}.json", pages[slug])
    _write(out / "data" / "pages" / "slugs.json", _dump({"all": sorted(pages), "static": sorted(pages)}))
    sitemaps = atlas.sitemaps(sorted(pages))
    for name, text in sitemaps.items():
        _write(public / name, text)
    for p in public.glob(f"{base}-sitemap*.xml"):
        if p.name not in sitemaps:
            p.unlink()
    _write(manifest, json.dumps({"version": MANIFEST_VERSION, "template": TEMPLATE_VERSION, "schema_version": schema.SCHEMA_VERSION,
                                 "pages": hashes}, indent=1, sort_keys=True) + "\n")
    return result
