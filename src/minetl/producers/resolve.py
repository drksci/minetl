"""`resolve_mentions`: reports tied to sites by what their publisher states about them (step S5, first slice).

A join over rows already decoded: the report table (`title`, `permits`, the stated extent), the publisher's own
report-to-mine links, and `site`, `site_member` and `statement`. It reads no document and changes no source row:
`site_document` is a table of its own that points back to both (D176).

`stated` is the publisher's own link and outranks the rest: a record that names a mine site as a report's (the
statements of `reference_systems`), or the mine names of a report's `report_main` row, each matched as a whole name to
the one site of that name inside the stated extent. A stated link whose mine is not found, or could be several, is
kept with no `site_id` and says why in `unresolved`.

Three inferred methods, scored by the catalogue (`catalog/minetl/rebuild/site_document.yaml`):

- `tenement`: the report is filed under a tenement the site's records name.
- `name`: the report's title names the site. With the tenement it is `tenement_name`. A title naming a site that lies
  outside the report's stated extent is another place of the same name, unless the tenement agrees.
- `extent`: the site lies inside the stated extent, or within `near_m` of a stated point or line.

The score of a method falls with how many sites it could as well have meant. One row per report and site holds the
best score, and the evidence of every method that found the pair. An unresolved row has no score.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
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
    outputs=(Output("site_document", id=("link_id",), origin=Origin.DERIVED),),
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
        ("field", pa.string()),  # the publisher's field: of the report, or of the record that names it
        ("span_start", pa.int32()),  # into that column, for a title; null for a list or a geometry
        ("span_end", pa.int32()),
        ("as_written", pa.string()),
        ("statement_id", pa.string()),  # the statement of the site's tenement, or of the report it names
    ]
)
SCHEMA = pa.schema(
    [
        ("link_id", pa.string()),  # published as `id`: the report and the site, or the report and what was not found
        ("document_id", pa.string()),
        ("site_id", pa.string()),
        ("method", pa.string()),
        ("confidence", pa.float64()),
        ("evidence", pa.list_(EVIDENCE)),
        ("unresolved", pa.string()),  # why a stated link has no site
        ("licence", pa.string()),
    ]
)


class Params(BaseModel):
    """The catalogue's values. Scores are judgements, not probabilities."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stated_score: float
    stated_names_field: str  # the column of `report_main` that names a report's mines
    stated_names_separator: str
    reference_systems: dict[str, str]  # system of a stated document reference -> the source that holds those reports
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


def params_files(catalog: Path) -> tuple[Path, Path]:
    """The catalogue files that hold the parameters: the facet's values and the words that name no mine."""
    path = catalog / "minetl/rebuild/site_document.yaml"
    spec = cast("dict[str, Any]", yaml.safe_load(path.read_text()))
    return path, catalog / spec["stopwords_file"]


def load_params(catalog: Path) -> Params:
    path, stopwords = params_files(catalog)
    spec = cast("dict[str, Any]", yaml.safe_load(path.read_text()))
    values = dict(cast("dict[str, Any]", spec["params"]))
    words = cast("dict[str, Any]", yaml.safe_load(stopwords.read_text()))["words"]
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


class _Stated(NamedTuple):
    site_id: str | None
    written: str  # the mine as the publisher wrote it, or the record that names the report
    unresolved: str | None
    evidence: dict[str, Any]


class _Sites:
    """The sites as the three lookups need them."""

    def __init__(self, sites: pa.Table, members: pa.Table, statements: pa.Table, params: Params) -> None:
        ids = cast("list[str]", sites["site_id"].to_pylist())
        licences = sites["licence"].to_pylist() if "licence" in sites.column_names else [None] * len(ids)
        self.licence: dict[str, str | None] = dict(zip(ids, licences, strict=True))

        self.all_names: dict[tuple[str, ...], set[str]] = defaultdict(set)  # a publisher's own name needs no filter
        stop = set(params.stopwords)
        self.names: dict[tuple[str, ...], list[str]] = defaultdict(list)
        for site_id, name in zip(ids, sites["name"].to_pylist(), strict=True):
            key = tuple(w.text for w in words(name))
            if key:
                self.all_names[key].add(site_id)
            if len(" ".join(key)) >= params.name_min_chars and any(w not in stop and not w.isdigit() for w in key):
                self.names[key].append(site_id)
        self.name_lengths = sorted({len(k) for k in self.names}, reverse=True)

        subjects = zip(*(members[c].to_pylist() for c in ("namespace", "key", "site_id")), strict=True)
        by_member = {(n, k): s for n, k, s in subjects}
        self.by_member = by_member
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
    is_scale = after[:1] == ["1"] and any(w.isdigit() and len(w) >= 3 for w in after[1:2])  # "1:100 000", "1:50000"
    return bool(after) and (after[0] in area_words or is_scale)


class _Named(NamedTuple):
    start: int
    end: int
    as_mine: bool  # a mine word follows the name, or ends it


def _is_longer(title: str, found: list[Word], i: int, end: int, mine_words: set[str], stopwords: set[str]) -> bool:
    """A name of one word and a mine word ("Hill Prospect") that follows another capitalised word is the end of a
    longer name ("Andys Hill prospect")."""
    name = [w.text for w in found[i:end]]
    if not i or len(name) < 2 or sum(w not in mine_words for w in name) != 1:
        return False
    before = found[i - 1]
    return (
        title[before.end : found[i].start].isspace()
        and title[before.start].isupper()
        and before.text not in stopwords | mine_words
    )


def _named(title: str | None, sites: _Sites, params: Params) -> dict[tuple[str, ...], _Named]:
    """Site names the title holds as whole words, with their span. A name inside a longer one found there is not
    counted: "Mount Morgan Extended" does not also name "Morgan Extended"."""
    found = words(title)
    taken = [False] * len(found)
    area_words, company_words = set(params.area_words), set(params.company_words)
    mine_words, stopwords = set(params.mine_words), set(params.stopwords)
    out: dict[tuple[str, ...], _Named] = {}
    for n in sites.name_lengths:
        for i in range(len(found) - n + 1):
            key = tuple(w.text for w in found[i : i + n])
            if key in sites.names and not all(taken[i : i + n]):
                is_part = _is_area(found, i, i + n, area_words, company_words)
                if not is_part and not _is_longer(title or "", found, i, i + n, mine_words, stopwords):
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


_Reference = tuple[str, str, str, str]  # namespace, key, statement, the publisher's table


def _references(statements: pa.Table, system: str | None) -> dict[str, list[_Reference]]:
    """The records that name a report of this reference system, by the report's number."""
    out: dict[str, list[_Reference]] = defaultdict(list)
    if system is None or "source_table" not in statements.column_names:
        return out
    columns = ("site_namespace", "site_key", "attribute", "v_ref_kind", "v_ref_key", "statement_id", "source_table")
    for namespace, key, attribute, kind, ref, statement, table in zip(
        *(statements[c].to_pylist() for c in columns), strict=True
    ):
        if kind == "document" and attribute == "site_document" and ref and ref.startswith(f"{system}/"):
            report = tenement_key(ref.partition("/")[2])  # `cr21978` and `cr021978` are one report
            if report:
                out[report].append((namespace, key, statement, table))
    return out


def _stated_names(row: Mapping[str, Any], written: str, sites: _Sites, params: Params) -> list[_Stated]:
    """The mines a report's own record names, each the one site of that name inside the stated extent."""
    extent = _extent(row.get("geometry_wkb"), row.get("crs"), params)
    covered = sites.covered(extent[0], params.near_m) if extent else set[str]()
    out: list[_Stated] = []
    for name in (n.strip() for n in written.split(params.stated_names_separator)):
        key = tuple(w.text for w in words(name))
        if not key:  # nothing but punctuation, as in an empty list written `[]`
            continue
        inside = sorted(sites.all_names.get(key, set[str]()) & covered)
        why = None
        if extent is None:
            why = "no stated extent to match the name in"
        elif not inside:
            why = "no site of that name in the stated extent"
        elif len(inside) > 1:
            why = "several sites of that name in the stated extent"
        evidence = _evidence("stated", params.stated_names_field, name)
        out.append(_Stated(None if why else inside[0], name, why, evidence))
    return out


def _stated_references(found: list[_Reference], sites: _Sites) -> list[_Stated]:
    out: list[_Stated] = []
    for namespace, key, statement, table in found:
        site_id = sites.by_member.get((namespace, key))
        written = f"{namespace}:{key}"
        why = None if site_id else "no site holds the record that names this report"
        out.append(_Stated(site_id, written, why, _evidence("stated", table, written, statement_id=statement)))
    return out


def _distinct(found: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for evidence in found:
        if evidence not in out:
            out.append(evidence)
    return out


class Resolver:
    """The sites, indexed once; then `rows` for each part of each report source's `documents` table."""

    def __init__(self, sites: pa.Table, members: pa.Table, statements: pa.Table, params: Params) -> None:
        self.params = params
        self._sites = _Sites(sites, members, statements, params)
        self._statements = statements
        self._references: dict[str | None, dict[str, list[_Reference]]] = {}

    def rows(
        self,
        documents: pa.Table,
        *,
        licence: str | None,
        reference_system: str | None = None,
        named: Mapping[str, str] | None = None,
    ) -> pa.Table:
        """`named` is a report's `urn` -> the mines its own record names, as written."""
        if reference_system not in self._references:
            self._references[reference_system] = _references(self._statements, reference_system)
        references = self._references[reference_system]
        wanted = ("urn", "native_id", "title", "permits", "geometry_wkb", "geometry_field", "crs")
        rows: dict[str, list[Any]] = {name: [] for name in SCHEMA.names}

        def add(*values: Any) -> None:
            for name, value in zip(SCHEMA.names, values, strict=True):
                rows[name].append(value)

        for batch in documents.select([c for c in wanted if c in documents.column_names]).to_batches(4096):
            for row in batch.to_pylist():
                urn = row["urn"]
                found = _links(row, self._sites, self.params)
                stated: list[_Stated] = []
                if named and urn in named:
                    stated += _stated_names(row, named[urn], self._sites, self.params)
                report = tenement_key(row.get("native_id") or "")
                if report and report in references:
                    stated += _stated_references(references[report], self._sites)
                missing: dict[str, list[_Stated]] = defaultdict(list)
                for s in stated:
                    if s.site_id is None:
                        missing[s.written].append(s)
                    else:
                        found[s.site_id].append(_Found("stated", self.params.stated_score, s.evidence))
                for site_id, hits in sorted(found.items()):
                    hits.sort(key=lambda f: (f.method == "stated", f.score, f.method), reverse=True)
                    evidence = _distinct(f.evidence for f in hits)
                    both = _both(licence, self._sites.licence.get(site_id))
                    add(f"{urn}|{site_id}", urn, site_id, hits[0].method, round(hits[0].score, 4), evidence, None, both)
                for written, unfound in sorted(missing.items()):
                    evidence = _distinct(s.evidence for s in unfound)
                    why = unfound[0].unresolved
                    add(f"{urn}|?{written}", urn, None, "stated", None, evidence, why, _both(licence))
        return pa.Table.from_pydict(rows, schema=SCHEMA)


def site_document_rows(
    documents: pa.Table,
    sites: pa.Table,
    members: pa.Table,
    statements: pa.Table,
    *,
    params: Params,
    licence: str | None,
    reference_system: str | None = None,
    named: Mapping[str, str] | None = None,
) -> dict[str, pa.Table]:
    """`documents` is a report source's `documents` table (keyed by `urn`), `licence` that source's; the rest are the
    `statement` and `site` producers' rows."""
    resolver = Resolver(sites, members, statements, params)
    rows = resolver.rows(documents, licence=licence, reference_system=reference_system, named=named)
    return {"site_document": rows}
