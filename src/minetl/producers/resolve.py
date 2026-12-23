"""`resolve_mentions`: reports tied to sites by what their publisher states about them (step S5, first slice).

A join over rows already decoded: the report table (`title`, `permits`, the stated extent), and `site`,
`site_member` and `statement`. It reads no document and changes no source row: `site_document` is a table of its own
that points back to both (D176).

Three methods, scored by the catalogue (`catalog/minetl/rebuild/site_document.yaml`):

- `tenement`: the report is filed under a tenement the site's records name.
- `name`: the report's title names the site. With the tenement it is `tenement_name`. A title naming a site that lies
  outside the report's stated extent is another place of the same name, unless the tenement agrees.
- `extent`: the site lies inside the stated extent, or within `near_m` of a stated point or line.

The score of a method falls with how many sites it could as well have meant. One row per report and site holds the
best score, and the evidence of every method that found the pair.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple, cast

import numpy as np
import pyarrow as pa
import shapely
import yaml
from pydantic import BaseModel, ConfigDict

from minetl.contracts import Origin
from minetl.producers.spec import Output, ProducerSpec

RESOLVE = ProducerSpec(
    id="resolve_mentions",
    version=1,
    outputs=(Output("site_document", id=("document_id", "site_id"), origin=Origin.DERIVED),),
    cost="cpu",
)

# Stated extents are read as longitude and latitude only in these; they differ by metres to a few hundred metres,
# inside what a report's extent can mean.
_GEOGRAPHIC = {"EPSG:4326", "EPSG:7844", "EPSG:4283", "EPSG:4203"}
_WORD = re.compile(r"[A-Za-z0-9]+")
_SAME_WORD = {"mt": "mount"}
_PERMIT = re.compile(r"\s*([A-Za-z]+)[\s-]*0*(\d+)\s*")
_METRES_PER_DEGREE = 111_320.0

EVIDENCE = pa.struct(
    [
        ("method", pa.string()),
        ("field", pa.string()),  # the publisher's column of the report
        ("span_start", pa.int32()),  # into that column, for a title; null for a list or a geometry
        ("span_end", pa.int32()),
        ("as_written", pa.string()),
        ("statement_id", pa.string()),  # the site's statement of its tenement
    ]
)
SCHEMA = pa.schema(
    [
        ("document_id", pa.string()),
        ("site_id", pa.string()),
        ("method", pa.string()),
        ("confidence", pa.float64()),
        ("evidence", pa.list_(EVIDENCE)),
        ("licence", pa.string()),
    ]
)


class Params(BaseModel):
    """The catalogue's values. Scores are judgements, not probabilities."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tenement_name_score: float
    name_in_extent_score: float
    name_score: float
    tenement_score: float
    extent_score: float
    unstated_datum: float
    near_m: float
    extent_max_sites: int
    tenement_max_sites: int
    name_max_sites: int
    name_min_chars: int
    tenure_attributes: list[str]
    stopwords: list[str]
    area_words: list[str]
    mine_words: list[str]
    company_words: list[str]


def load_params(catalog: Path) -> Params:
    spec = cast("dict[str, Any]", yaml.safe_load((catalog / "minetl/rebuild/site_document.yaml").read_text()))
    values = dict(cast("dict[str, Any]", spec["params"]))
    words = cast("dict[str, Any]", yaml.safe_load((catalog / spec["stopwords_file"]).read_text()))["words"]
    also = cast("list[str]", spec["also_stopwords"])
    values["stopwords"] = sorted({str(w) for group in [*words.values(), also] for w in group})
    return Params.model_validate(values)


class Word(NamedTuple):
    text: str
    start: int
    end: int


def words(text: str | None) -> list[Word]:
    """Lower-case words with where each was found; "Mt" and "Mount" are one word."""
    out: list[Word] = []
    for m in _WORD.finditer(text or ""):
        w = m.group().lower()
        out.append(Word(_SAME_WORD.get(w, w), m.start(), m.end()))
    return out


def tenement_key(written: str) -> str | None:
    """`EPM 107`, `EPM107` and `epm-107` are one tenement."""
    m = _PERMIT.fullmatch(written)
    return f"{m.group(1).lower()}-{m.group(2)}" if m else None


class _Found(NamedTuple):
    method: str
    score: float
    evidence: dict[str, Any]


def _evidence(method: str, field: str, as_written: str | None = None, **more: Any) -> dict[str, Any]:
    empty = {"span_start": None, "span_end": None, "statement_id": None}
    return {**empty, **more, "method": method, "field": field, "as_written": as_written}


class _Sites:
    """The sites as the three lookups need them."""

    def __init__(self, sites: pa.Table, members: pa.Table, statements: pa.Table, params: Params) -> None:
        ids = cast("list[str]", sites["site_id"].to_pylist())
        licences = sites["licence"].to_pylist() if "licence" in sites.column_names else [None] * len(ids)
        self.licence: dict[str, str | None] = dict(zip(ids, licences, strict=True))

        stop = set(params.stopwords)
        self.names: dict[tuple[str, ...], list[str]] = defaultdict(list)
        for site_id, name in zip(ids, sites["name"].to_pylist(), strict=True):
            key = tuple(w.text for w in words(name))
            if len(" ".join(key)) >= params.name_min_chars and any(w not in stop and not w.isdigit() for w in key):
                self.names[key].append(site_id)
        self.name_lengths = sorted({len(k) for k in self.names}, reverse=True)

        subjects = zip(*(members[c].to_pylist() for c in ("namespace", "key", "site_id")), strict=True)
        by_member = {(n, k): s for n, k, s in subjects}
        self.tenements: dict[str, dict[str, str]] = defaultdict(dict)  # tenement -> site -> statement
        columns = ("site_namespace", "site_key", "attribute", "v_ref_kind", "v_ref_key", "statement_id")
        for namespace, key, attribute, kind, ref, statement in zip(
            *(statements[c].to_pylist() for c in columns), strict=True
        ):
            if kind != "tenure" or attribute not in params.tenure_attributes or ref is None:
                continue
            site_id, tenement = by_member.get((namespace, key)), tenement_key(ref)
            if site_id is not None and tenement is not None:
                held = self.tenements[tenement].get(site_id)
                self.tenements[tenement][site_id] = min(statement, held) if held else statement

        placed = [(s, x, y) for s, x, y in zip(ids, *(sites[c].to_pylist() for c in ("lon", "lat")), strict=True)]
        placed = [(s, x, y) for s, x, y in placed if x is not None and y is not None]
        self.placed = [s for s, _, _ in placed]
        self.xy = np.array([(x, y) for _, x, y in placed], dtype=float).reshape(-1, 2)
        self.tree = shapely.STRtree(cast("Any", shapely.points(self.xy)))
        self.has_position = set(self.placed)

    def covered(self, shape: Any, near_m: float) -> set[str]:
        """The sites inside an area, or within `near_m` of a point or a line."""
        found: set[int] = set()
        for part in cast("Any", shapely.get_parts(shape)):
            if part.is_empty:
                continue
            if part.geom_type == "Polygon":
                found.update(cast("list[int]", self.tree.query(part, predicate="intersects").tolist()))
                continue
            x0, y0, x1, y1 = part.bounds
            shrink = max(math.cos(math.radians((y0 + y1) / 2)), 0.1)
            dy = near_m / _METRES_PER_DEGREE
            box = cast("Any", shapely.box(x0 - dy / shrink, y0 - dy, x1 + dy / shrink, y1 + dy))
            near = cast("np.ndarray[Any, Any]", self.tree.query(box))
            if not near.size:
                continue
            scale = np.array([_METRES_PER_DEGREE * shrink, _METRES_PER_DEGREE])
            metres = shapely.transform(part, partial(np.multiply, scale))
            apart = shapely.distance(shapely.points(self.xy[near] * scale), metres)
            found.update(cast("list[int]", near[apart <= near_m].tolist()))
        return {self.placed[i] for i in found}


def _extent(wkb: bytes | None, crs: str | None, params: Params) -> tuple[Any, float] | None:
    """The stated shape and what an unnamed datum does to a score; None when there is nothing usable."""
    if wkb is None or (crs is not None and crs not in _GEOGRAPHIC):
        return None
    shape = cast("Any", shapely.from_wkb(wkb, on_invalid="ignore"))
    if shape is None or shape.is_empty:
        return None
    x0, y0, x1, y1 = shape.bounds
    if not (-180 <= x0 <= x1 <= 180 and -90 <= y0 <= y1 <= 90):
        return None
    if not shape.is_valid:
        shape = cast("Any", shapely.make_valid(shape))
    return shape, 1.0 if crs else params.unstated_datum


def _is_area(found: list[Word], i: int, end: int, area_words: set[str], company_words: set[str]) -> bool:
    """The name at `found[i:end]` is part of another name: a map sheet's, a region's, a company's or a mount's."""
    if i and found[i - 1].text == "mount" and found[i].text != "mount":
        return True
    after = [w.text for w in found[end : end + 4]]
    if company_words.intersection(after[:2]):
        return True
    return bool(after) and (after[0] in area_words or (after[:1] == ["1"] and after[1:2] in (["100"], ["250"])))


class _Named(NamedTuple):
    start: int
    end: int
    as_mine: bool  # a mine word follows the name, or ends it


def _named(title: str | None, sites: _Sites, params: Params) -> dict[tuple[str, ...], _Named]:
    """Site names the title holds as whole words, with their span. A name inside a longer one found there is not
    counted: "Mount Morgan Extended" does not also name "Morgan Extended"."""
    found = words(title)
    taken = [False] * len(found)
    area_words, company_words = set(params.area_words), set(params.company_words)
    mine_words = set(params.mine_words)
    out: dict[tuple[str, ...], _Named] = {}
    for n in sites.name_lengths:
        for i in range(len(found) - n + 1):
            key = tuple(w.text for w in found[i : i + n])
            if key in sites.names and not all(taken[i : i + n]):
                if not _is_area(found, i, i + n, area_words, company_words):
                    as_mine = any(w.text in mine_words for w in [*found[i + n - 1 : i + n + 1]])
                    held = out.get(key)
                    if held is None or (as_mine and not held.as_mine):
                        out[key] = _Named(found[i].start, found[i + n - 1].end, as_mine)
                taken[i : i + n] = [True] * n
    return out


def _links(row: Mapping[str, Any], sites: _Sites, params: Params) -> dict[str, list[_Found]]:
    """Every (site, method) this report gives."""
    found: dict[str, list[_Found]] = defaultdict(list)

    on_tenement: dict[str, tuple[str, str]] = {}  # site -> the permit as written, the site's statement
    for written in cast("list[str]", row.get("permits") or []):
        key = tenement_key(written)
        if key is None:
            continue
        holds = sites.tenements.get(key, {})
        for site_id, statement in holds.items():
            on_tenement.setdefault(site_id, (written, statement))
            if len(holds) <= params.tenement_max_sites:
                evidence = _evidence("tenement", "permits", written, statement_id=statement)
                found[site_id].append(_Found("tenement", params.tenement_score / math.sqrt(len(holds)), evidence))

    stated = _extent(row.get("geometry_wkb"), row.get("crs"), params)
    covered: set[str] = sites.covered(stated[0], params.near_m) if stated else set()
    if stated and 0 < len(covered) <= params.extent_max_sites:
        score = params.extent_score / math.sqrt(len(covered)) * stated[1]
        for site_id in covered:
            field = cast("str", row.get("geometry_field") or "geometry_wkb")
            found[site_id].append(_Found("extent", score, _evidence("extent", field)))

    title = cast("str | None", row.get("title"))
    for key, (start, end, as_mine) in _named(title, sites, params).items():
        named = sites.names[key]
        as_written = cast("str", title)[start:end]
        held = [s for s in named if s in on_tenement]
        if held:
            for site_id in held:
                written, statement = on_tenement[site_id]
                evidence = [
                    _evidence("name", "title", as_written, span_start=start, span_end=end),
                    _evidence("tenement", "permits", written, statement_id=statement),
                ]
                score = params.tenement_name_score / len(held)
                found[site_id].extend(_Found("tenement_name", score, e) for e in evidence)
            continue
        if stated is not None:
            # inside the extent, or a site with no position, which nothing contradicts
            meant = [s for s in named if s in covered or s not in sites.has_position]
            inside = [s for s in meant if s in covered]
            meant = inside or meant
        else:
            # nothing corroborates it: only a title that speaks of the mine itself
            meant = named if as_mine else []
        if len(meant) > params.name_max_sites:
            continue
        for site_id in meant:
            score = params.name_score
            if stated is not None and site_id in covered:
                score = params.name_in_extent_score * stated[1]
            evidence = _evidence("name", "title", as_written, span_start=start, span_end=end)
            found[site_id].append(_Found("name", score / len(meant), evidence))
    return found


def _both(*licences: str | None) -> str | None:
    """Every licence that applies to a row drawn from two records."""
    found = sorted({part for x in licences if x for part in x.split(" AND ")})
    return " AND ".join(found) if found else None


def site_document_rows(
    documents: pa.Table,
    sites: pa.Table,
    members: pa.Table,
    statements: pa.Table,
    *,
    params: Params,
    licence: str | None,
) -> dict[str, pa.Table]:
    """`documents` is a report source's `documents` table (keyed by `urn`), `licence` that source's; the rest are the
    `statement` and `site` producers' rows."""
    index = _Sites(sites, members, statements, params)
    wanted = ("urn", "title", "permits", "geometry_wkb", "geometry_field", "crs")
    rows: dict[str, list[Any]] = {name: [] for name in SCHEMA.names}
    for batch in documents.select([c for c in wanted if c in documents.column_names]).to_batches(4096):
        for row in batch.to_pylist():
            for site_id, found in sorted(_links(row, index, params).items()):
                best = max(found, key=lambda f: (f.score, f.method))
                evidence: list[dict[str, Any]] = []
                for f in sorted(found, key=lambda f: -f.score):
                    if f.evidence not in evidence:
                        evidence.append(f.evidence)
                rows["document_id"].append(row["urn"])
                rows["site_id"].append(site_id)
                rows["method"].append(best.method)
                rows["confidence"].append(round(best.score, 4))
                rows["evidence"].append(evidence)
                rows["licence"].append(_both(licence, index.licence.get(site_id)))
    return {"site_document": pa.Table.from_pydict(rows, schema=SCHEMA)}
