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

from . import attributes, config, explore, ids, pagehtml, pagestore, schema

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
        self._site_slugs()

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

    # ---- site cards --------------------------------------------------------------------------
    def card(self, s: dict) -> dict:
        v = self.vocab
        reg = self.regions.get(s["admin1"])
        name = s["name"] or None
        status = v.status_label.get(s["status"], s["status"])
        comms = [v.commodity[c]["name"] for c in s["cods"]]
        wt = v.working.get(s["working_type"])
        facts: list[list[str]] = [[v.label("status"), status]]
        if wt:
            facts.append([v.label("working_type"), wt])
        if comms:
            facts.append([v.label("commodity_codes"), ", ".join(comms)])
        acc = s["coord_accuracy_m"]
        facts.append([v.label("position"), f"{s['lat']:.5f}, {s['lon']:.5f}" + (f" (recorded to about {_num(acc)} m)" if acc else "")])
        for col in ("depth_m", "length_m", "width_m"):
            m = _measure(s[col], s[f"{col}__note"], s[f"{col}__provenance"], v)
            if m:
                facts.append([v.label(col), m])
        if s["discovery_year"]:
            facts.append([v.label("discovery_year"), str(s["discovery_year"])])
        if s["has_production"] is not None:
            facts.append([v.label("has_production"), "Yes" if s["has_production"] else "No"])
        if s["alt_names"]:
            facts.append([v.label("alt_names"), "; ".join(s["alt_names"])])
        if reg:
            facts.append([v.label("admin1"), reg["name"]])
        subject = name or "Unnamed site"
        place = f" in {reg['name']}" if reg else ""
        parts = [status] + comms[:2] + ([reg["name"]] if reg else [])
        crumbs: list[tuple[str, str]] = []
        if reg:
            crumbs.append((reg["name"], reg["slug"]))
            if s["prim"] in self.commodities and (reg["code"], s["prim"]) in self.region_commodity:
                cm = self.commodities[s["prim"]]
                crumbs.append((cm["name"], f"{cm['slug']}-in-{reg['slug']}"))
        elif s["prim"] in self.commodities:
            crumbs.append((self.commodities[s["prim"]]["name"], self.commodities[s["prim"]]["slug"]))
        return {
            "u": s["slug"], "n": subject, "t": f"{subject}: {', '.join(parts)}",
            "d": (f"{subject}{place}: {status.lower()} {', '.join(c.lower() for c in comms[:2])} site, "
                  f"recorded at {s['lat']:.4f}, {s['lon']:.4f}. From open government data; not for navigation or safety decisions.").replace("  ", " "),
            "la": round(s["lat"], 6), "lo": round(s["lon"], 6), "r": reg["name"] if reg else None,
            "f": facts, "x": s["description"] or None, "c": [[n, sl] for n, sl in crumbs],
            "s": sorted(s["sources"] or []), "e": self.explore_link(sel=s["ama_id"]),
        }

    def source_blocks(self) -> dict[str, dict]:
        """The attribution block of each source (a licence condition): the one place a source is named."""
        keep = ("title", "publisher", "licence", "licence_url", "attribution", "url")
        return {sid: {k: src[k] for k in keep} for sid, src in sorted(self.sources.items())}

    # ---- index pages -------------------------------------------------------------------------
    def row(self, s: dict) -> list:
        v = self.vocab
        return [s["slug"], s["name"] or "", v.status_label.get(s["status"], s["status"]), ", ".join(v.commodity[c]["name"] for c in s["cods"][:3])]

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
        """Every page of a list, in order: ``(key, page)``. The first page (``i/<slug>``, a static asset) carries the
        counts and links; later pages (``l/<slug>-page-<n>``, in the bucket) carry rows only. 200 sites a page, name order."""
        sites = sorted(lst["sites"], key=lambda s: (not s["name"], (s["name"] or "").casefold(), s["id10"]))
        n = len(sites)
        total = max(1, -(-n // PAGE_SIZE))
        for p in range(1, total + 1):
            chunk = sites[(p - 1) * PAGE_SIZE: p * PAGE_SIZE]
            ps = slug if p == 1 else f"{slug}-page-{p}"
            h1 = lst["title_of"] + (f", page {p}" if p > 1 else "")
            crumbs = self.crumbs(*lst["crumbs"][:-1], (lst["crumbs"][-1][0], slug if p > 1 else None))
            if p > 1:
                crumbs.append({"name": f"Page {p}", "path": None})
            page = {
                "kind": lst["kind"], "slug": ps, "page": p, "pages": total, "total": n, "first": (p - 1) * PAGE_SIZE + 1, "last": (p - 1) * PAGE_SIZE + len(chunk),
                "h1": h1, "title": f"{h1}: {n:,} sites",
                "description": f"{n:,} recorded mine sites. {h1}, from open government data. Not for navigation or safety decisions.",
                "crumbs": crumbs, "explore": lst["explore"],
                "prev": (slug if p == 2 else f"{slug}-page-{p - 1}") if p > 1 else None,
                "next": f"{slug}-page-{p + 1}" if p < total else None,
                "rows": [self.row(s) for s in chunk],
            }
            if p == 1:
                page.update(self.counts(sites))
                page["children"], page["children_title"] = lst["children"], lst["children_title"]
            yield (f"i/{ps}" if p == 1 else f"l/{ps}"), page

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
        """Every generated page as ``(key, payload)``, in a fixed order. Keys: ``i/<slug>`` an index first page (a static
        asset), ``l/<slug>`` a later list page and ``s/<id>`` a site (both in the bucket)."""
        lists = self.lists()
        for slug in sorted(lists):
            yield from self.list_pages(slug, lists[slug])
        for s in self.sites:
            yield f"s/{s['id10']}", self.card(s)

    def sitemaps(self) -> dict[str, str]:
        """Canonical URLs only: one file for the landing page, the explorer and every index page, and site files by
        region (at most SITEMAP_MAX each), and the sitemap index naming them."""
        base, host = self.base, self.host
        lists = self.lists()
        index_paths = [f"/{base}", f"/{base}-explore"]
        for slug in sorted(lists):
            total = max(1, -(-len(lists[slug]["sites"]) // PAGE_SIZE))
            index_paths += [f"/{base}-{slug}"] + [f"/{base}-{slug}-page-{p}" for p in range(2, total + 1)]

        def urlset(paths: list[str]) -> str:
            assert len(paths) <= SITEMAP_MAX
            return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                    + "".join(f"<url><loc>{escape(f'https://{host}{p}')}</loc></url>\n" for p in paths) + "</urlset>\n")
        files = {f"{base}-sitemap-pages.xml": urlset(index_paths)}
        by_region: dict[str, list[str]] = defaultdict(list)
        for s in self.sites:
            by_region[self.regions[s["admin1"]]["slug"] if s["admin1"] in self.regions else "unplaced"].append(f"/{base}-{s['slug']}")
        for region in sorted(by_region):
            paths = sorted(by_region[region])
            for i in range(0, len(paths), SITEMAP_MAX):
                files[f"{base}-sitemap-sites-{region}{'' if i == 0 else f'-{i // SITEMAP_MAX + 1}'}.xml"] = urlset(paths[i:i + SITEMAP_MAX])
        files[f"{base}-sitemap.xml"] = ('<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                       + "".join(f"<sitemap><loc>{escape(f'https://{host}/{n}')}</loc></sitemap>\n" for n in sorted(files)) + "</sitemapindex>\n")
        return files


MANIFEST_VERSION = 2
TEMPLATE_VERSION = "r5b-1"  # bump when a template's wording or the page data's shape changes: every page's hash then changes
CSS_NAME = "pages.css"


def page_hash(payload: object, salt: str) -> str:
    """A page's content hash: its data, the template version, the schema version and the stylesheet (``salt``)."""
    return hashlib.sha256((salt + "\x1f" + json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)).encode()).hexdigest()[:12]


def manifest_text(salt_parts: dict, pages: dict[str, str]) -> str:
    """One page a line, so a change is a readable diff."""
    head = json.dumps(salt_parts, sort_keys=True)[:-1]
    return head + ', "pages": {\n' + ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(pages.items())) + "\n}}\n"


def diff(new: dict[str, str], old: dict[str, str]) -> dict[str, list[str]]:
    return {"added": sorted(set(new) - set(old)), "removed": sorted(set(old) - set(new)),
            "changed": sorted(k for k in new if k in old and old[k] != new[k])}


def write(public: pathlib.Path, gold: pathlib.Path, base: str, assets: str, host: str, manifest: pathlib.Path,
          css: pathlib.Path, dry_run: bool = False, bucket=None, only_manifest: bool = False) -> dict:
    """Generate the pages.

    - Index first pages are written as static files ``<base>-<slug>.html`` into ``public`` (only those whose hash changed
      or whose file is missing; a retired one is removed), with ``<assets>/pages.css`` and the sitemaps.
    - Site pages and later list pages are not files: with ``bucket`` given, those whose hash differs from the bucket's own
      manifest are rendered and stored, retired ones deleted, and the bucket's manifest written last.
    - ``manifest`` (committed) records every page's hash. ``dry_run`` reports against it and writes nothing;
      ``only_manifest`` writes just the manifest.
    """
    atlas = Atlas(gold, base, host)
    stylesheet = css.read_text()
    blocks = atlas.source_blocks()
    salt = f"{TEMPLATE_VERSION}\x1f{schema.SCHEMA_VERSION}\x1f{hashlib.sha256(stylesheet.encode()).hexdigest()[:12]}\x1f" \
           + hashlib.sha256(json.dumps(blocks, sort_keys=True).encode()).hexdigest()[:12]
    hashes = {key: page_hash(payload, salt) for key, payload in atlas.all_pages()}
    old = json.loads(manifest.read_text())["pages"] if manifest.exists() else {}
    report = diff(hashes, old)
    counts = {k: len(v) for k, v in report.items()} | {"unchanged": len(hashes) - len(report["added"]) - len(report["changed"])}
    result = {"sites": len(atlas.sites), "withheld": atlas.withheld, "regions": len(atlas.regions), "commodities": len(atlas.commodities),
              "pages": len(hashes), "landing": atlas.landing(), "report": report, "index_pages": sum(1 for k in hashes if k[0] == "i"), **counts}
    if dry_run:
        return result
    head = {"version": MANIFEST_VERSION, "template": TEMPLATE_VERSION, "schema_version": schema.SCHEMA_VERSION}
    _write(manifest, manifest_text(head, hashes))
    if only_manifest:
        return result
    ctx = pagehtml.Ctx(base, assets, host, blocks)
    # static: index first pages, the stylesheet, the sitemaps
    _write(public / assets / CSS_NAME, stylesheet)
    want = {f"{base}-{k[2:]}.html" for k in hashes if k[0] == "i"}
    for key, payload in atlas.all_pages():
        if key[0] == "i":
            _write(public / f"{base}-{key[2:]}.html", pagehtml.render_index(ctx, payload))
    for p in sorted(public.glob(f"{base}-*.html")):
        if p.name not in want and p.name != f"{base}-explore.html":
            p.unlink()
    sitemaps = atlas.sitemaps()
    for name, text in sitemaps.items():
        _write(public / name, text)
    for p in public.glob(f"{base}-sitemap*.xml"):
        if p.name not in sitemaps:
            p.unlink()
    if bucket is not None:
        result["bucket"] = sync_bucket(atlas, ctx, hashes, bucket)
    return result


def sync_bucket(atlas: Atlas, ctx, hashes: dict[str, str], bucket) -> dict:
    """Store the pages whose hash differs from the bucket's manifest; delete the retired; write the manifest last."""
    wanted = {k: h for k, h in hashes.items() if k[0] != "i"}
    stored = {k: h for k, h in pagestore.read_manifest(bucket).items() if k[0] != "i"}
    report = diff(wanted, stored)
    todo = set(report["added"]) | set(report["changed"])

    def pages():
        for key, payload in atlas.all_pages():
            if key in todo:
                yield key, (pagehtml.render_site(ctx, payload) if key[0] == "s" else pagehtml.render_index(ctx, payload)).encode()
    stored_n = pagestore.put_all(bucket, pages())
    for key in report["removed"]:
        bucket.delete(key)
    pagestore.write_manifest(bucket, wanted)
    return {"stored": stored_n, "removed": len(report["removed"]), "unchanged": len(wanted) - len(todo)}
