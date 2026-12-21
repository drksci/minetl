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
NOINDEX_SCRIPT = (
    "if(location.hostname!==%s){var m=document.createElement('meta');m.name='robots';m.content='noindex';"
    "document.head.appendChild(m)}"
)
SAFETY = "Old mine workings are dangerous and recorded positions can be wrong. Not for navigation or safety decisions."


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _ld(obj: dict) -> str:
    return (
        '<script type="application/ld+json">'
        + json.dumps(obj, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
        + "</script>"
    )


class Ctx:
    """What a template needs besides the page: the base name, assets folder, canonical host and the attribution blocks."""

    def __init__(self, base: str, assets: str, host: str, sources: dict[str, dict]) -> None:
        self.base, self.assets, self.host, self.sources = base, assets, host, sources

    def path(self, slug: str | None = None) -> str:
        return f"/{self.base}-{slug}" if slug else f"/{self.base}"

    def url(self, slug: str | None = None) -> str:
        return f"https://{self.host}{self.path(slug)}"


def _crumb_ld(ctx: Ctx, crumbs: list[dict], here: str) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i + 1,
                "name": c["name"],
                "item": f"https://{ctx.host}{c['path']}" if c["path"] else here,
            }
            for i, c in enumerate(crumbs)
        ],
    }


def _crumbs_html(crumbs: list[dict]) -> str:
    items = "".join(
        f'<li><a href="{esc(c["path"])}">{esc(c["name"])}</a></li>'
        if c["path"]
        else f'<li aria-current="page">{esc(c["name"])}</li>'
        for c in crumbs
    )
    return f'<nav class="crumbs" aria-label="Breadcrumb"><ol>{items}</ol></nav>'


def _social(title: str, description: str, here: str) -> str:
    """Open Graph and Twitter card tags (no image until share images exist)."""
    og = (
        ("og:type", "website"),
        ("og:site_name", "Abandoned Mines Atlas"),
        ("og:title", title),
        ("og:description", description),
        ("og:url", here),
    )
    tw = (("twitter:card", "summary"), ("twitter:title", title), ("twitter:description", description))
    return "".join(f'<meta property="{k}" content="{esc(v)}">' for k, v in og) + "".join(
        f'<meta name="{k}" content="{esc(v)}">' for k, v in tw
    )


def _document(
    ctx: Ctx,
    slug: str,
    title: str,
    description: str,
    here: str,
    ld: dict,
    body: str,
    links: str = "",
    noindex: bool = False,
) -> str:
    explore = ctx.path("explore")
    host_js = json.dumps(ctx.host)
    return (
        f'<!doctype html><!--u:{slug}--><html lang="en" data-theme="light"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        f'<title>{esc(title)}</title><meta name="description" content="{esc(description)}">'
        f'<link rel="canonical" href="{esc(here)}">{links}{_social(title, description, here)}'
        f'{'<meta name="robots" content="noindex">' if noindex else ""}<link rel="icon" href="data:,">'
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
    return (
        '<table class="regions"><tbody>'
        + "".join(f'<tr><th scope="row">{k}</th><td>{esc(n)}</td></tr>' for k, n in rows)
        + "</tbody></table>"
    )


def _href(ctx: Ctx, target: str) -> str:
    """A slug is a page of this atlas; a path is a link into the explorer (a site whose page is not published yet)."""
    return target if target.startswith("/") else ctx.path(target)


# On a narrow screen each chip row scrolls sideways: bring the current chip into view (the page works without it).
DRILL_SCRIPT = (
    "for(const a of document.querySelectorAll('.drill a[aria-current]')){const u=a.closest('ul');"
    "u.scrollLeft+=a.getBoundingClientRect().left-u.getBoundingClientRect().left-16}"
)


def _chip(ctx: Ctx, label: str, count: int, slug: str | None, current: bool) -> str:
    inner = f'{esc(label)} <span class="n">{count:,}</span>'
    if slug is None:  # too few sites for a page of their own: counted, not linked
        return f'<li><span class="off">{inner}</span></li>'
    return f'<li><a href="{esc(ctx.path(slug))}"{' aria-current="page"' if current else ""}>{inner}</a></li>'


def _drill_html(ctx: Ctx, d: dict) -> str:
    """The drill-down (owner, 2026-12-16): a row of working-type chips with counts, and under a measured facet a row of
    its bands. Every chip is a link to a static page; the current one is marked."""
    if not d.get("types"):
        return ""
    rows = [
        '<div><p class="label" id="drill-type">Working type</p><ul aria-labelledby="drill-type">'
        + _chip(ctx, "All", d["base"]["n"], d["base"]["slug"], d["facet"] is None)
        + "".join(_chip(ctx, t["label"], t["n"], t["slug"], t["code"] == d["facet"]) for t in d["types"])
        + "</ul></div>"
    ]
    m = d.get("measure")
    notes = ["A site with several kinds of working is counted under each."]
    if m:
        rows.append(
            f'<div><p class="label" id="drill-band">{esc(m["label"])}</p><ul aria-labelledby="drill-band">'
            + _chip(ctx, "All", m["all"]["n"], m["all"]["slug"], d["band"] is None)
            + "".join(_chip(ctx, b["label"], b["n"], b["slug"], i == d["band"]) for i, b in enumerate(m["bands"]))
            + "</ul></div>"
        )
        notes.insert(0, f"{m['label']} is {m['reads']}.")
    return (
        '<nav class="drill" aria-label="Drill down">'
        + "".join(rows)
        + f'<p class="note">{esc(" ".join(notes))}</p></nav>'
        f"<script>{DRILL_SCRIPT}</script>"
    )


def render_index(ctx: Ctx, p: dict) -> str:
    here = ctx.url(p["slug"])
    n = lambda v: f"{v:,}"  # noqa: E731
    deepest = ""
    if p.get("deepest"):
        deepest = (
            " Deepest recorded: "
            + ", ".join(f'<a href="{esc(_href(ctx, d[1]))}">{esc(d[0])}</a> ({esc(d[2])})' for d in p["deepest"])
            + "."
        )
    parts = [
        _crumbs_html(p["crumbs"]),
        f"<h1>{esc(p['h1'])}</h1>",
        '<p class="lede">' + esc(" ".join(p["intro"])) + deepest + "</p>",
        f'<a class="cta" href="{esc(p["explore"])}">Open in the explorer</a>',
    ]
    drill = p.get("drill") or {}
    parts.append(_drill_html(ctx, drill))
    rows = [(esc(s["label"]), n(s["n"])) for s in p["status"]]
    rows.append((esc(f"{p['disused']['label']} (closed, abandoned and rehabilitated together)"), n(p["disused"]["n"])))
    parts.append('<section aria-labelledby="by-status"><h2 id="by-status">By status</h2>' + _table(rows) + "</section>")
    if not (drill.get("measure") and drill["measure"]["label"] == "Depth"):  # a depth facet's own bands stand in for it
        parts.append(
            '<section aria-labelledby="by-depth"><h2 id="by-depth">By depth</h2>'
            + _table([(esc(d["label"]), n(d["n"])) for d in p["depth"]])
            + "</section>"
        )
    if p.get("children"):
        parts.append(
            f'<section aria-labelledby="children"><h2 id="children">{esc(p["children_title"])}</h2>'
            + _table(
                [(f'<a href="{esc(ctx.path(c["slug"]))}">{esc(c["label"])}</a>', n(c["n"])) for c in p["children"]]
            )
            + "</section>"
        )
    items = "".join(
        f'<li><a href="{esc(_href(ctx, r[0]))}">{esc(r[1] or "Unnamed site")}</a>'
        f'<span class="meta">{esc(r[2])}{esc(", " + r[3]) if r[3] else ""}{esc(", " + r[4]) if len(r) > 4 else ""}</span></li>'
        for r in p["rows"]
    )
    more = ""
    if p["total"] > p["shown"]:
        more = (
            f'<p class="note">The first {n(p["shown"])} of {n(p["total"])} sites, in name order. '
            f'<a href="{esc(p["explore"])}">All {n(p["total"])} are in the explorer</a>.</p>'
        )
    parts.append(
        f'<section aria-labelledby="sites"><h2 id="sites">Sites</h2><ol class="sites">{items}</ol>{more}</section>'
    )
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "ItemList",
                "name": p["h1"],
                "numberOfItems": p["total"],
                "url": here,
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": i + 1,
                        "url": f"https://{ctx.host}{_href(ctx, r[0])}",
                        "name": r[1] or "Unnamed site",
                    }
                    for i, r in enumerate(p["rows"])
                ],
            },
            _crumb_ld(ctx, p["crumbs"], here),
        ],
    }
    return _document(ctx, p["slug"], p["title"], p["description"], here, ld, "".join(parts))


def render_site(ctx: Ctx, c: dict, noindex: bool = False) -> str:
    here = ctx.url(c["u"])
    crumbs = (
        [{"name": "Atlas", "path": ctx.path()}]
        + [{"name": n, "path": ctx.path(s)} for n, s in c["c"]]
        + [{"name": c["n"], "path": None}]
    )
    prose = '<p class="lede">' + esc(" ".join(c["p"])) + "</p>"
    rows = "".join(
        f'<tr><th scope="row">{esc(f[0])}</th><td>{esc(f[1])}</td><td>{esc(f[2])}</td><td>{esc(f[3])}</td></tr>'
        for f in c["f"]
    )
    facts = (
        '<section aria-labelledby="facts-h"><h2 id="facts-h">Facts</h2><table class="facts"><thead><tr><th scope="col">Fact</th><th scope="col">Value</th>'
        f'<th scope="col">How it is known</th><th scope="col">Confidence</th></tr></thead><tbody>{rows}</tbody></table></section>'
    )
    work = ""
    if c["w"]:
        work = (
            '<section aria-labelledby="work-h"><h2 id="work-h">Recorded workings</h2><p class="note">Counts by type; individual openings are not listed.</p>'
            + _table([(esc(w[0]), esc(f"{w[1]}" + (f", {w[2]}" if w[2] else ""))) for w in c["w"]])
            + "</section>"
        )
    comm = ""
    if c["k"]:

        def one(k: list) -> str:
            name = f'<a href="{esc(ctx.path(k[1]))}">{esc(k[0])}</a>' if k[1] else esc(k[0])
            return name + (f' (<a href="{esc(ctx.path(k[2]))}">in {esc(c["r"])}</a>)' if k[2] else "")

        comm = (
            '<section aria-labelledby="comm-h"><h2 id="comm-h">Commodities</h2><ul class="more">'
            + "".join(f"<li>{one(k)}</li>" for k in c["k"])
            + "</ul></section>"
        )
    near = ""
    if c["nb"]:
        near = (
            '<section aria-labelledby="near-h"><h2 id="near-h">Nearby sites</h2><p class="note">The nearest recorded sites within 25 km.</p><ol class="sites">'
            + "".join(
                f'<li><a href="{esc(_href(ctx, n[1]))}">{esc(n[0])}</a><span class="meta">{esc(n[2])}, {esc(n[3])}</span></li>'
                for n in c["nb"]
            )
            + "</ol></section>"
        )
    desc = (
        f'<section aria-labelledby="desc"><h2 id="desc">Description</h2><p class="lede">{esc(c["x"])}</p></section>'
        if c["x"]
        else ""
    )
    attrib = "".join(
        f'<li><a href="{esc(s["url"])}">{esc(s["title"])}</a>, {esc(s["publisher"])}. {esc(s["attribution"])}. '
        f'Licence: <a href="{esc(s["licence_url"])}">{esc(s["licence"])}</a>.</li>'
        for s in (ctx.sources[i] for i in c["s"])
    )
    body = (
        _crumbs_html(crumbs)
        + f"<h1>{esc(c['n'])}</h1>"
        + prose
        + f'<a class="cta" href="{esc(c["e"])}">Open in the explorer</a>'
        + facts
        + work
        + comm
        + desc
        + near
        + f'<section aria-labelledby="attribution-h" id="sources"><h2 id="attribution-h">Sources and attribution</h2><ul class="attrib">{attrib}</ul>'
        '<p class="note">Harmonised by the Abandoned Mines Atlas. Positions are as the sources record them and can be wrong; old workings are dangerous.</p></section>'
    )
    place = {
        "@type": "Place",
        "name": c["n"],
        "url": here,
        "description": c["d"],
        "geo": {"@type": "GeoCoordinates", "latitude": c["la"], "longitude": c["lo"]},
        "isBasedOn": [ctx.sources[i]["url"] for i in c["s"]],
    }
    if c["r"]:
        place["containedInPlace"] = {"@type": "AdministrativeArea", "name": c["r"]}
    ld = {"@context": "https://schema.org", "@graph": [place, _crumb_ld(ctx, crumbs, here)]}
    return _document(ctx, c["u"], c["t"], c["d"], here, ld, body, noindex=noindex)
