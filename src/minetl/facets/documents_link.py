"""Document-to-site links, by method in the order of D160: key, title phrase, name with area, footprint.

Pure over rows and a `SiteRef` list; tunables are the `params` of
`catalog/minetl/facets/documents/link_documents.yaml`. Every link carries its method,
a `link_level` (site, group, field, region) and a confidence; only `site` and `group` links say a document is *about*
a site.
A footprint never gives a site-level link. The enrichment facets read the `document_links` table and do not re-derive
links.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import BaseModel, ConfigDict

from minetl.core.ids import Urn

_NON_ALNUM = re.compile(r"[^A-Z0-9]+")


class DocumentRef(BaseModel):
    """The columns of a source's `documents` table that linking reads."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    urn: str
    source_id: str
    native_id: str
    title: str
    notes: str | None = None
    bbox: tuple[float, float, float, float] | None = None


class LinkRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    document_urn: str
    site_id: str
    source_id: str
    method: str
    link_level: str
    confidence: float
    evidence: str
    rule_version: str


class SiteRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    site_id: str
    name: str | None
    area: str | None = None  # the place the site is in (a locality, a field)
    lon: float | None = None
    lat: float | None = None


class KeyLink(BaseModel):
    """A publisher's own reference from a site to a document (the MINOCC `Biblio` and `Company reports` tables)."""

    model_config = ConfigDict(frozen=True)

    site_id: str
    native_id: str  # the document's id, e.g. CR015690
    evidence: str = "publisher key"


def norm(text: str | None) -> str:
    return _NON_ALNUM.sub(" ", (text or "").upper()).strip()


def _phrase_in(phrase: str, haystack: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {haystack} "


def _km2(bbox: tuple[float, float, float, float]) -> float:
    lon0, lat0, lon1, lat1 = bbox
    mid = math.radians((lat0 + lat1) / 2)
    return abs(lon1 - lon0) * 111.32 * math.cos(mid) * abs(lat1 - lat0) * 110.57


class Linker:
    def __init__(self, params: dict[str, Any]) -> None:
        self.p = params
        self.version = str(params.get("version", "1"))
        self.stop = {w.upper() for w in params["stopwords"]}
        self.conf = cast("dict[str, float]", params["confidence"])

    @classmethod
    def load(cls, path: Path) -> Linker:
        spec = cast("dict[str, Any]", yaml.safe_load(path.read_text()))
        return cls(cast("dict[str, Any]", spec["executors"][0]["params"]))

    def _usable(self, name: str) -> bool:
        words = name.split()
        return len(name) >= int(self.p["min_phrase_chars"]) and any(w not in self.stop for w in words)

    def link(
        self, documents: Iterable[DocumentRef], sites: list[SiteRef], keys: Iterable[KeyLink] = ()
    ) -> list[LinkRow]:
        by_name: dict[str, list[SiteRef]] = defaultdict(list)
        for s in sites:
            if s.name and self._usable(norm(s.name)):
                by_name[norm(s.name)].append(s)
        by_id = {s.site_id: s for s in sites}
        keyed: dict[str, list[KeyLink]] = defaultdict(list)
        for k in keys:
            keyed[k.native_id.lower()].append(k)
        out: list[LinkRow] = []
        for d in documents:
            found: dict[str, LinkRow] = {}

            def add(site_id: str, method: str, level: str, confidence: float, evidence: str) -> None:
                row = LinkRow(
                    document_urn=d.urn,  # noqa: B023
                    site_id=site_id,
                    source_id=d.source_id,  # noqa: B023
                    method=method,
                    link_level=level,
                    confidence=confidence,
                    evidence=evidence,
                    rule_version=self.version,
                )
                if site_id not in found or found[site_id].confidence < confidence:  # noqa: B023
                    found[site_id] = row  # noqa: B023

            for k in keyed.get(d.native_id.lower(), ()):
                if k.site_id in by_id:
                    add(k.site_id, "key", "site", self.conf["key"], k.evidence)
            title = norm(d.title)
            for phrase, same in by_name.items():
                if not _phrase_in(phrase, title):
                    continue
                for s in same:
                    own_place = norm(s.area) == phrase
                    if own_place:
                        add(
                            s.site_id,
                            "title_phrase",
                            "field",
                            self.conf["title_phrase_field"],
                            f"title names the place {phrase!r}",
                        )
                    elif len(same) > 1:
                        add(
                            s.site_id,
                            "title_phrase",
                            "group",
                            self.conf["title_phrase_group"],
                            f"title names {phrase!r}, shared by {len(same)} sites",
                        )
                    else:
                        add(
                            s.site_id, "title_phrase", "site", self.conf["title_phrase_site"], f"title names {phrase!r}"
                        )
            text = f"{title} {norm(d.notes)}"
            for s in sites:
                area = norm(s.area)
                if area and s.site_id not in found and _phrase_in(area, text):
                    add(s.site_id, "name_area", "field", self.conf["name_area"], f"record names the place {area!r}")
            if d.bbox is not None:
                size = _km2(d.bbox)
                if size <= float(self.p["footprint_max_km2"]):
                    small = size <= float(self.p["footprint_small_km2"])
                    for s in sites:
                        if s.lon is None or s.lat is None or s.site_id in found:
                            continue
                        if d.bbox[0] <= s.lon <= d.bbox[2] and d.bbox[1] <= s.lat <= d.bbox[3]:
                            add(
                                s.site_id,
                                "footprint",
                                "region",
                                self.conf["footprint_small" if small else "footprint_large"],
                                f"footprint {size:.0f} km2 contains the site",
                            )
            out.extend(found[k] for k in sorted(found))
        return out


class LinkDocuments:
    """The `link_documents` facet (`catalog/minetl/facets/documents/link_documents.yaml`): implements
    `facets.ports.Facet`.

    Inputs by table URN: a source's `documents` rows, the `sites` rows (`site_id`, `name`, `area`, `lon`, `lat`)
    and optional
    `key_links` rows (`site_id`, `native_id`). Output rows are `LinkRow`s as dicts."""

    def __init__(self, spec_path: Path, documents: Urn, sites: Urn, key_links: Urn | None = None) -> None:
        spec = cast("dict[str, Any]", yaml.safe_load(spec_path.read_text()))
        self.version = str(spec["version"])
        self._linker = Linker(cast("dict[str, Any]", spec["executors"][0]["params"]) | {"version": self.version})
        self._documents, self._sites, self._keys = documents, sites, key_links
        self.urn = Urn.parse(f"urn:minetl:facet:{spec['group']}/{str(spec['id']).replace('_', '-')}")
        self.inputs: Sequence[Urn] = [u for u in (documents, sites, key_links) if u is not None]
        self.depends_on: Sequence[Urn] = []

    def run(self, inputs: Mapping[Urn, Sequence[Mapping[str, object]]]) -> Sequence[Mapping[str, object]]:
        docs = [
            DocumentRef.model_validate({**r, "bbox": tuple(cast("list[float]", r["bbox"])) if r.get("bbox") else None})
            for r in inputs[self._documents]
        ]
        sites = [SiteRef.model_validate(r) for r in inputs[self._sites]]
        keys = [KeyLink.model_validate(r) for r in inputs.get(self._keys, ())] if self._keys else []
        return [row.model_dump() for row in self._linker.link(docs, sites, keys)]
