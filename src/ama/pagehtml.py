"""HTML for the generated pages: index pages (region, commodity, region by commodity) and site pages.

Pure functions from a page's data (``sitepages``) to one HTML document; no I/O, no clock. The same frame, colour and
type as the landing page: ``<assets>/explore/tokens.css`` (the drksci tokens) and ``<assets>/pages.css`` (a copy of the
app's stylesheet, written by ``ama.pages``). Complete without JavaScript. A document begins ``<!doctype html><!--u:<slug>-->``
so the Worker that serves it from the bucket can compare the requested slug with the canonical one without parsing HTML.
"""
from __future__ import annotations

import html
import json

# Every host but the production one is a preview: ask search engines to leave it out (SPEC-PERMALINKS section 4).
NOINDEX_SCRIPT = ("if(location.hostname!==%s){var m=document.createElement('meta');m.name='robots';m.content='noindex';"
                  "document.head.appendChild(m)}")
SAFETY = "Old mine workings are dangerous and recorded positions can be wrong. Not for navigation or safety decisions."


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _ld(obj: dict) -> str:
    return '<script type="application/ld+json">' + json.dumps(obj, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c") + "</script>"


class Ctx:
    """What a template needs besides the page: the base name, assets folder, canonical host and the attribution blocks."""

    def __init__(self, base: str, assets: str, host: str, sources: dict[str, dict]) -> None:
        self.base, self.assets, self.host, self.sources = base, assets, host, sources

    def path(self, slug: str | None = None) -> str:
        return f"/{self.base}-{slug}" if slug else f"/{self.base}"

    def url(self, slug: str | None = None) -> str:
        return f"https://{self.host}{self.path(slug)}"


def _crumb_ld(ctx: Ctx, crumbs: list[dict], here: str) -> dict:
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": c["name"], "item": f"https://{ctx.host}{c['path']}" if c["path"] else here} for i, c in enumerate(crumbs)]}


def _crumbs_html(crumbs: list[dict]) -> str:
    items = "".join(f'<li><a href="{esc(c["path"])}">{esc(c["name"])}</a></li>' if c["path"] else f'<li aria-current="page">{esc(c["name"])}</li>' for c in crumbs)
    return f'<nav class="crumbs" aria-label="Breadcrumb"><ol>{items}</ol></nav>'


def _document(ctx: Ctx, slug: str, title: str, description: str, here: str, ld: dict, body: str, links: str = "") -> str:
    explore = ctx.path("explore")
    host_js = json.dumps(ctx.host)
    return (
        f'<!doctype html><!--u:{slug}--><html lang="en" data-theme="light"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        f"<title>{esc(title)}</title><meta name=\"description\" content=\"{esc(description)}\">"
        f'<link rel="canonical" href="{esc(here)}">{links}<link rel="icon" href="data:,">'
        f'<link rel="stylesheet" href="/{ctx.assets}/explore/tokens.css"><link rel="stylesheet" href="/{ctx.assets}/pages.css">'
        f"<script>{NOINDEX_SCRIPT % host_js}</script>{_ld(ld)}</head><body>"
        f'<div class="notice" role="note"><b>Safety</b><span>{esc(SAFETY)}</span></div>'
        f'<header class="top"><a class="brand" href="{esc(ctx.path())}" aria-label="Abandoned Mines Atlas, home">'
        '<span class="brand-mark" aria-hidden="true">AMA</span><span class="brand-name">Abandoned Mines Atlas</span></a>'
        f'<nav aria-label="Main"><a href="{explore}">Explorer</a><a href="{explore}#/sources">Sources</a>'
        f'<a href="{explore}#/data">Data</a><a href="{explore}#/about">About</a></nav></header>'
        f"<main>{body}</main>"
        "<footer><p>Mine sites and mineral occurrences harmonised from open government datasets, each CC BY 4.0; attribution for every source "
        f'is on the <a href="{explore}#/sources">licences and sources</a> page. Not for navigation or safety decisions: old workings are '
        'dangerous and positions can be wrong. <a href="https://drksci.com">drksci.com</a></p></footer></body></html>\n'
    )


def _table(rows: list[tuple[str, str]]) -> str:
    return '<table class="regions"><tbody>' + "".join(f'<tr><th scope="row">{k}</th><td>{esc(n)}</td></tr>' for k, n in rows) + "</tbody></table>"


def render_index(ctx: Ctx, p: dict) -> str:
    here = ctx.url(p["slug"])
    n = lambda v: f"{v:,}"  # noqa: E731
    parts = [_crumbs_html(p["crumbs"]), f"<h1>{esc(p['h1'])}</h1>",
             f'<p class="lede">{n(p["total"])} recorded sites{f"; {n(p["first"])} to {n(p["last"])} on this page" if p["pages"] > 1 else ""}.</p>',
             f'<a class="cta" href="{esc(p["explore"])}">Open in the explorer</a>']
    if "status" in p:
        rows = [(esc(s["label"]), n(s["n"])) for s in p["status"]]
        rows.append((esc(f"{p['disused']['label']} (closed, abandoned and rehabilitated together)"), n(p["disused"]["n"])))
        parts.append('<section aria-labelledby="by-status"><h2 id="by-status">By status</h2>' + _table(rows) + "</section>")
        parts.append('<section aria-labelledby="by-depth"><h2 id="by-depth">By depth</h2>'
                     + _table([(esc(d["label"]), n(d["n"])) for d in p["depth"]]) + "</section>")
    if p.get("children"):
        parts.append(f'<section aria-labelledby="children"><h2 id="children">{esc(p["children_title"])}</h2>'
                     + _table([(f'<a href="{esc(ctx.path(c["slug"]))}">{esc(c["label"])}</a>', n(c["n"])) for c in p["children"]]) + "</section>")
    items = "".join(f'<li><a href="{esc(ctx.path(r[0]))}">{esc(r[1] or "Unnamed site")}</a>'
                    f'<span class="meta">{esc(r[2])}{esc(", " + r[3]) if r[3] else ""}</span></li>' for r in p["rows"])
    pager = ""
    if p["pages"] > 1:
        prev = f'<a rel="prev" href="{esc(ctx.path(p["prev"]))}">Previous page</a>' if p["prev"] else "<span></span>"
        nxt = f'<a rel="next" href="{esc(ctx.path(p["next"]))}">Next page</a>' if p["next"] else "<span></span>"
        pager = f'<nav class="pager" aria-label="Pages">{prev}<span>Page {n(p["page"])} of {n(p["pages"])}</span>{nxt}</nav>'
    parts.append(f'<section aria-labelledby="sites"><h2 id="sites">Sites</h2><ol class="sites" start="{p["first"]}">{items}</ol>{pager}</section>')
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "ItemList", "name": p["h1"], "numberOfItems": p["total"], "url": here,
         "itemListElement": [{"@type": "ListItem", "position": p["first"] + i, "url": ctx.url(r[0]), "name": r[1] or "Unnamed site"} for i, r in enumerate(p["rows"])]},
        _crumb_ld(ctx, p["crumbs"], here)]}
    links = "".join(f'<link rel="{rel}" href="{esc(ctx.url(p[rel]))}">' for rel in ("prev", "next") if p.get(rel))
    return _document(ctx, p["slug"], p["title"], p["description"], here, ld, "".join(parts), links)


def render_site(ctx: Ctx, c: dict) -> str:
    here = ctx.url(c["u"])
    crumbs = [{"name": "Atlas", "path": ctx.path()}] + [{"name": n, "path": ctx.path(s)} for n, s in c["c"]] + [{"name": c["n"], "path": None}]
    facts = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k, v in c["f"])
    attrib = "".join(
        f'<li><a href="{esc(s["url"])}">{esc(s["title"])}</a>, {esc(s["publisher"])}. {esc(s["attribution"])}. '
        f'Licence: <a href="{esc(s["licence_url"])}">{esc(s["licence"])}</a>.</li>' for s in (ctx.sources[i] for i in c["s"]))
    desc = f'<section aria-labelledby="desc"><h2 id="desc">Description</h2><p class="lede">{esc(c["x"])}</p></section>' if c["x"] else ""
    body = (_crumbs_html(crumbs) + f"<h1>{esc(c['n'])}</h1>" + f'<a class="cta" href="{esc(c["e"])}">Open in the explorer</a>'
            + f'<dl class="facts">{facts}</dl>{desc}'
            + f'<section aria-labelledby="attribution-h" id="sources"><h2 id="attribution-h">Sources and attribution</h2><ul class="attrib">{attrib}</ul>'
            '<p class="note">Harmonised by the Abandoned Mines Atlas. Positions are as the sources record them and can be wrong; old workings are dangerous.</p></section>')
    place = {"@type": "Place", "name": c["n"], "url": here, "description": c["d"],
             "geo": {"@type": "GeoCoordinates", "latitude": c["la"], "longitude": c["lo"]}}
    if c["r"]:
        place["containedInPlace"] = {"@type": "AdministrativeArea", "name": c["r"]}
    ld = {"@context": "https://schema.org", "@graph": [place, _crumb_ld(ctx, crumbs, here)]}
    return _document(ctx, c["u"], c["t"], c["d"], here, ld, body)
