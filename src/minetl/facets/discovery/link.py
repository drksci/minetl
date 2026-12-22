"""Link records to sites: generic executors, configured entirely from the facet file (D160).

`rule:link_by_name`: a record about a site names it. A site name is reduced to its stem (the identifying words, see
`catalog/minetl/lexicon/name_stopwords.yaml`); a record matches when every stem word is in its name text. Then:

* the record has a position: it must lie within `position.max_km` of the site (`name_position`, level site);
  a same-named mine elsewhere is dropped;
* otherwise the stem is rare in the registry (one site carries it): `title_phrase`, level site;
* otherwise the record's area text must mention the site's area (locality, local government area, mining district):
  `name_area`, level site, lower confidence; with no area evidence the link is dropped, not guessed.

`rule:link_by_key`: the publisher's own cross-reference (a column of the record holds the site's number): `key`, level
site, confidence 1.

`rule:link_by_permit_name`: a record filed under a tenement (its `permit_column`) that a tenement link puts over the
site, and whose title, file names or fetched page text (optional) name the site as a whole phrase (`permit_name`).
Level site when no other site of those tenements shares the name, else group.

Inputs of the name and key linkers: `sites` (site_id, name, lon, lat, site_key), `all_sites` (the same table
unscoped: rarity is counted over the whole registry, so a scoped run judges a name as the full run does), the records
table, and optionally `areas` (site_id plus area name columns from a `gis` facet). Output: the rows of
`_schemas/links.yaml`.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from typing import Any, cast

import numpy as np
import pyarrow as pa

from minetl.core.links import LinkLevel, LinkMethod, clamp
from minetl.facets.executors import executor
from minetl.facets.geo import haversine_km
from minetl.facets.linkrows import LinkRows, fill_template, int_text, sites_by_key, wkt_point
from minetl.facets.ports import RunContext
from minetl.facets.text import area_name, has_phrase, load_stopwords, normalise, stem


def _rows(table: pa.Table) -> list[dict[str, Any]]:
    return table.to_pylist()


def _text(row: Mapping[str, Any], columns: list[str]) -> str:
    parts: list[str] = []
    for c in columns:
        v = row.get(c)
        if isinstance(v, list):
            parts += [str(x) for x in cast("list[object]", v)]
        elif v is not None:
            parts.append(str(v))
    return normalise(" ".join(parts))


def _uses_name(p: Mapping[str, Any]) -> list[str]:
    return ["sites", "all_sites", str(p["records"])] + (["areas"] if p.get("areas", True) else [])


@executor("rule", "link_by_name", uses=_uses_name)
def link_by_name(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    records = inputs[str(p["records"])]
    stop = load_stopwords(ctx.catalog_dir, str(p.get("stopwords", "name_stopwords.yaml")))
    min_chars = int(p.get("min_stem_chars", 4))
    name_cols = cast("list[str]", p["name_columns"])
    area_cols = cast("list[str]", p.get("area_columns") or [])
    pos = cast("dict[str, Any] | None", p.get("position"))
    max_km = float(pos["max_km"]) if pos else 0.0
    conf = cast(
        "dict[str, float]",
        {"title_phrase": 0.85, "name_area": 0.6, "name_position": 0.9, **(p.get("confidence") or {})},
    )
    kind, source = str(p["record_kind"]), str(p["source_id"])

    stems_all = {r["site_id"]: stem(r["name"], stop, min_chars=min_chars) for r in _rows(inputs["all_sites"])}
    frequency = Counter(s for s in stems_all.values() if s)
    area_rows = {r["site_id"]: r for r in _rows(inputs["areas"])} if "areas" in inputs else {}
    area_site_cols = cast("list[str]", p.get("site_area_columns") or ["locality", "lga", "mining_district"])

    sites = {r["site_id"]: r for r in _rows(inputs["sites"])}
    index: dict[str, list[str]] = defaultdict(list)
    site_stem: dict[str, tuple[str, ...]] = {}
    for sid in sites:
        t = stems_all.get(sid) or stem(sites[sid]["name"], stop, min_chars=min_chars)
        if t:
            site_stem[sid] = t
            index[max(t, key=len)].append(sid)
    site_areas = {
        sid: [a for a in (area_name(area_rows.get(sid, {}).get(c)) for c in area_site_cols) if len(a) >= 4]
        for sid in site_stem
    }

    out = LinkRows()
    for row in _rows(records):
        text = _text(row, name_cols)
        if not text:
            continue
        tokens = set(text.split())
        area_text = _text(row, area_cols) if area_cols else ""
        rlon = rlat = None
        if pos:
            if pos.get("wkt"):  # `Point(145.2 -17.4)`, as Wikidata serves a coordinate
                rlon, rlat = wkt_point(row.get(str(pos["wkt"]))) or (None, None)
            else:
                rlon, rlat = _float(row.get(str(pos["lon"]))), _float(row.get(str(pos["lat"])))
        seen: set[str] = set()
        for token in tokens:
            for sid in index.get(token, ()):
                t = site_stem[sid]
                if sid in seen or not set(t) <= tokens or (not has_phrase(text, " ".join(t)) and len(t) > 1):
                    continue
                seen.add(sid)
                site = sites[sid]
                method, level, c, distance = _decide(
                    t, frequency, site, site_areas[sid], area_text, rlon, rlat, max_km, conf, bool(pos)
                )
                if method is None:
                    continue
                out.add(
                    site_id=sid,
                    source_id=source,
                    record_kind=kind,
                    record_id=str(row[str(p["record_id"])]),
                    title=fill_template(cast("str | None", p.get("title")), row),
                    url=fill_template(cast("str | None", p.get("url")), row),
                    link_method=method.value,
                    link_level=clamp(method, level).value,
                    confidence=c,
                    evidence=f"stem={' '.join(t)}"
                    + (f"; area={_hit(site_areas[sid], area_text)}" if area_text else ""),
                    distance_km=distance,
                )
    return out.table()


def _float(v: object) -> float | None:
    try:
        f = float(str(v))
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _hit(areas: list[str], area_text: str) -> str:
    return next((a for a in areas if has_phrase(area_text, a)), "")


def _decide(
    t: tuple[str, ...], frequency: Counter[tuple[str, ...]], site: Mapping[str, Any], areas: list[str],
    area_text: str, rlon: float | None, rlat: float | None, max_km: float, conf: Mapping[str, float], has_pos: bool,
) -> tuple[LinkMethod | None, LinkLevel, float, float | None]:  # fmt: skip
    slon, slat = _float(site.get("lon")), _float(site.get("lat"))
    if has_pos and rlon is not None and rlat is not None and slon is not None and slat is not None:
        d = float(haversine_km(slon, slat, np.array([rlon]), np.array([rlat]))[0])
        if d <= max_km:
            return LinkMethod.NAME_POSITION, LinkLevel.SITE, conf["name_position"], round(d, 3)
        return None, LinkLevel.SITE, 0.0, None
    if frequency[t] == 1:
        return LinkMethod.TITLE_PHRASE, LinkLevel.SITE, conf["title_phrase"], None
    if area_text and any(has_phrase(area_text, a) for a in areas):
        return LinkMethod.NAME_AREA, LinkLevel.SITE, conf["name_area"], None
    return None, LinkLevel.SITE, 0.0, None


def _uses_key(p: Mapping[str, Any]) -> list[str]:
    return ["sites", str(p["records"])]


@executor("rule", "link_by_key", uses=_uses_key)
def link_by_key(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    by_key = sites_by_key(inputs["sites"], str(p["namespace"]))
    out = LinkRows()
    kind, source = str(p["record_kind"]), str(p["source_id"])
    for row in _rows(inputs[str(p["records"])]):
        k = int_text(row.get(str(p["key_column"])))
        for sid in by_key.get(k or "", ()):
            out.add(
                site_id=sid, source_id=source, record_kind=kind, record_id=str(row[str(p["record_id"])]),
                title=fill_template(cast("str | None", p.get("title")), row),
                url=fill_template(cast("str | None", p.get("url")), row),
                link_method=LinkMethod.KEY.value, link_level=LinkLevel.SITE.value, confidence=1.0,
                evidence=f"{p['key_column']}={k}", distance_km=None,
            )  # fmt: skip
    return out.table()


_PERMIT_BINDINGS = ("tenements", "records", "files", "names", "fetched", "pages")


def _uses_permit(p: Mapping[str, Any]) -> list[str]:
    return ["sites", "all_sites", *(str(p[k]) for k in _PERMIT_BINDINGS if k in p)]


def _permit(value: object) -> str:
    """`EPM 107`, `epm-107` and a tenement's `EPM107` are one permit."""
    return normalise(value).replace(" ", "").upper()


def _phrases(
    sites: list[dict[str, Any]], aliases: list[dict[str, Any]], stop: frozenset[str], min_chars: int
) -> dict[str, list[str]]:
    """Per site, the identifying words of its name and of the other names sources give it; generic names give none."""
    names = [(str(r["site_id"]), r.get("name")) for r in sites]
    names += [
        (str(r["site_id"]), v)
        for r in aliases
        if r.get("attribute") == "name"
        for v in cast("list[object]", r.get("values") or [])
    ]
    out: dict[str, list[str]] = {}
    for sid, name in names:
        phrase = " ".join(stem(name, stop, min_chars=min_chars))
        if phrase and phrase not in out.setdefault(sid, []):
            out[sid].append(phrase)
    return out


def _page_texts(inputs: Mapping[str, pa.Table], p: Mapping[str, Any]) -> dict[str, list[tuple[str, str]]]:
    """Per document urn, the text of its fetched pages; empty while either optional table is absent."""
    fetched = inputs.get(str(p.get("fetched")))
    pages = inputs.get(str(p.get("pages")))
    if fetched is None or pages is None or "sha256" not in fetched.column_names or "text" not in pages.column_names:
        return {}
    documents: dict[str, set[str]] = defaultdict(set)
    for r in _rows(fetched):
        documents[str(r["sha256"])].add(str(r["document_urn"]))
    out: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for r in sorted(_rows(pages), key=lambda r: (str(r["sha256"]), int(r["page"]))):
        for urn in documents.get(str(r["sha256"]), ()):
            out[urn].append((f"text of page {r['page']}", str(r["text"] or "")))
    return out


@executor("rule", "link_by_permit_name", uses=_uses_permit)
def link_by_permit_name(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    stop = load_stopwords(ctx.catalog_dir, str(p.get("stopwords", "name_stopwords.yaml")))
    aliases = _rows(inputs[str(p["names"])]) if "names" in p else []
    phrases = _phrases(_rows(inputs["all_sites"]), aliases, stop, int(p.get("min_stem_chars", 4)))
    sharers: dict[str, set[str]] = defaultdict(set)
    for sid, own in phrases.items():
        for phrase in own:
            sharers[phrase].add(sid)

    in_scope = {str(r["site_id"]) for r in _rows(inputs["sites"])}
    covered: dict[str, set[str]] = defaultdict(set)  # permit -> the sites it covers
    for link in _rows(inputs[str(p["tenements"])]):
        if str(link["site_id"]) in in_scope:
            covered[_permit(link["record_id"])].add(str(link["site_id"]))

    held: list[tuple[dict[str, Any], list[str]]] = []  # records filed under a permit that covers a site
    for row in _rows(inputs[str(p["records"])]):
        filed = cast("list[object]", row.get(str(p["permit_column"])) or [])
        permits = [str(v) for v in filed if _permit(v) in covered]
        if permits:
            held.append((row, permits))
    wanted = {str(row["urn"]) for row, _ in held}
    files: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in _rows(inputs[str(p["files"])]):
        if str(f["document_urn"]) in wanted:
            files[str(f["document_urn"])].append(f)
    pages = _page_texts(inputs, p)

    out = LinkRows()
    confidence = float(p.get("confidence", 0.75))
    for row, permits in held:
        urn = str(row["urn"])
        texts = [("title", str(row.get("title") or ""))]
        texts += [("file name", str(f["name"])) for f in sorted(files[urn], key=lambda f: str(f["file_id"]))]
        texts += pages.get(urn, [])
        normed = [(where, raw, normalise(raw)) for where, raw in texts]
        on_permits = {sid for v in permits for sid in covered[_permit(v)]}
        for sid in sorted(on_permits):
            hit = next(
                (
                    (phrase, where, raw)
                    for phrase in phrases.get(sid, [])
                    for where, raw, text in normed
                    if has_phrase(text, phrase)
                ),
                None,
            )
            if hit is None:
                continue
            phrase, where, raw = hit
            # unique in the tenement's sites; a sharer outside the run's scope has unknown tenure, so it counts
            shared = any(o in on_permits or o not in in_scope for o in sharers[phrase] - {sid})
            level = LinkLevel.GROUP if shared else LinkLevel.SITE
            permit = next(v for v in permits if sid in covered[_permit(v)])
            quoted = "" if where.startswith("text of page") else f' "{raw[:80]}"'
            out.add(
                site_id=sid, source_id=str(p["source_id"]), record_kind=str(p["record_kind"]),
                record_id=str(row[str(p["record_id"])]),
                title=fill_template(cast("str | None", p.get("title")), row),
                url=fill_template(cast("str | None", p.get("url")), row),
                link_method=LinkMethod.PERMIT_NAME.value,
                link_level=clamp(LinkMethod.PERMIT_NAME, level).value,
                confidence=confidence,
                evidence=f"permit={permit}; name={phrase}; in {where}{quoted}",
                distance_km=None,
            )  # fmt: skip
    return out.table()
