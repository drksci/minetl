"""Link records to sites: two generic executors, configured entirely from the facet file (D160).

`rule:link_by_name`: a record about a site names it. A site name is reduced to its stem (the identifying words, see
`catalog/minetl/lexicon/name_stopwords.yaml`); a record matches when every stem word is in its name text. Then:

* the record has a position: it must lie within `position.max_km` of the site (`name_position`, level site);
  a same-named mine elsewhere is dropped;
* otherwise the stem is rare in the registry (one site carries it): `title_phrase`, level site;
* otherwise the record's area text must mention the site's area (locality, local government area, mining district):
  `name_area`, level site, lower confidence; with no area evidence the link is dropped, not guessed.

`rule:link_by_key`: the publisher's own cross-reference (a column of the record holds the site's number): `key`, level
site, confidence 1.

Inputs: `sites` (site_id, name, lon, lat, site_key), `all_sites` (the same table unscoped: rarity is counted over the
whole registry, so a scoped run judges a name as the full run does), the records table, and optionally `areas`
(site_id plus area name columns from a `gis` facet). Output: the rows of `_schemas/links.yaml`.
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
from minetl.facets.linkrows import LinkRows, fill_template, int_text, wkt_point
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
    by_key: dict[str, list[str]] = defaultdict(list)
    for r in _rows(inputs["sites"]):
        k = int_text(r.get("site_key"))
        if k:
            by_key[k].append(r["site_id"])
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
