"""The executors of the assays stream. Both write the columns of `_schemas/assays.yaml`.

* `rule:melt_assays`: a sample table with one column per element, to one row per sample and element, for the samples a
  `gis:near` facet paired with each site. Which columns are elements, in what unit, is the facet's: `columns` is an
  ordered list of `{pattern, unit?}`, the first matching pattern claiming a column; a pattern names the group `element`
  and, when the column name carries it, `unit`. `units` translates the publisher's unit words; `elements` translates its
  element spellings; `skip` names matched columns that are not analytes (sums). An element the `analyte` vocabulary
  lacks fails the facet, so a new column is never guessed or lost.
* `rule:item_assays`: a text column listing grades ("1 % CST 22 G/T AG") of a record of a site, joined by the site's
  key in `registry/site_members`. A code the vocabulary lacks (a rock or product name) is no assay and is left out.

Source ids, column names and units come from the facet's params; licence and attribution from the bound catalogue file.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc  # pyright: ignore[reportMissingTypeStubs]
import yaml

from minetl.core.errors import FacetFailedError
from minetl.core.keys import int_text
from minetl.facets.executors import executor
from minetl.facets.geochem.values import Value, normalise, published_text
from minetl.facets.ports import RunContext

SAMPLE_KINDS = ("rock", "soil", "stream_sediment", "drill", "mine", "concentrate", "unknown")
_FLOATS = ("lat", "lon", "distance_m", "depth_from_m", "depth_to_m", "value", "detection_limit")
_COLUMNS = (
    "site_id", "assay_id", "basis", "source_id", "dataset", "record_id", "sample_ref", "sample_kind", "lat", "lon",
    "distance_m", "depth_from_m", "depth_to_m", "element", "value_published", "unit_published", "value", "unit",
    "conversion", "below_detection", "detection_limit", "method", "lab", "sampled_on", "analysed_on", "citation",
    "licence",
)  # fmt: skip


def _table(rows: list[dict[str, Any]]) -> pa.Table:
    arrays = {
        c: pa.array(
            [r.get(c) for r in rows],
            type=pa.float64() if c in _FLOATS else pa.bool_() if c == "below_detection" else pa.string(),
        )
        for c in _COLUMNS
    }
    return pa.Table.from_pydict(arrays)


def _analytes(files: pa.Table) -> dict[str, dict[str, Any]]:
    terms: dict[str, dict[str, Any]] = {}
    for text in cast("list[str]", files["text"].to_pylist()):
        terms |= cast("dict[str, Any]", yaml.safe_load(text))["terms"]
    return terms


def _source(files: pa.Table, source_id: str) -> dict[str, Any]:
    for text in cast("list[str]", files["text"].to_pylist()):
        entry = cast("dict[str, Any]", yaml.safe_load(text)).get(source_id)
        if entry:
            return cast("dict[str, Any]", entry)
    raise FacetFailedError(f"no catalogue entry for {source_id}")


def _float(raw: object) -> float | None:
    try:
        return None if raw is None or raw == "" else float(cast("str", raw))
    except ValueError:
        return None


def _row(value: Value, **rest: Any) -> dict[str, Any]:
    return {
        "value_published": value.value_published,
        "value": value.value,
        "unit": value.unit,
        "conversion": value.conversion,
        "below_detection": value.below_detection,
        "detection_limit": value.detection_limit,
        **rest,
    }


def element_columns(
    names: list[str], params: Mapping[str, Any], analytes: Mapping[str, Any]
) -> list[tuple[str, str, str, str]]:
    """(column, published stem, analyte term, published unit) of every column of `names` that is an element's."""
    patterns = [(re.compile(str(c["pattern"])), c.get("unit")) for c in cast("list[dict[str, Any]]", params["columns"])]
    spelled = cast("dict[str, str]", params.get("elements") or {})
    skip = set(cast("list[str]", params.get("skip") or []))
    out: list[tuple[str, str, str, str]] = []
    for name in names:
        for pattern, fixed in patterns:
            found = pattern.match(name)
            if not found:
                continue
            stem = found["element"]
            if stem not in skip:
                term = spelled.get(stem, stem.upper())
                if term not in analytes:
                    raise FacetFailedError(f"column {name!r}: {term!r} is not a term of the analyte vocabulary")
                out.append((name, stem, term, str(fixed if fixed is not None else found["unit"])))
            break
    return out


def _sample_kind(sample: Mapping[str, Any], rules: list[dict[str, Any]]) -> str:
    """The first rule whose column holds a word the rule maps."""
    for rule in rules:
        kind = cast("dict[str, str]", rule["values"]).get(str(sample.get(str(rule["column"])) or "").strip().lower())
        if kind:
            if kind not in SAMPLE_KINDS:
                raise FacetFailedError(f"sample kind {kind!r} is not one of {SAMPLE_KINDS}")
            return kind
    return "unknown"


@executor("rule", "melt_assays", uses=lambda p: [str(p[k]) for k in ("pairs", "samples", "analytes", "entries")])
def melt_assays(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    pairs, samples = inputs[str(p["pairs"])], inputs[str(p["samples"])]
    analytes = _analytes(inputs[str(p["analytes"])])
    source_id = str(p["source_id"])
    entry = _source(inputs[str(p["entries"])], source_id)
    columns = element_columns(samples.column_names, p, analytes)
    id_col = str(p["sample_id"])
    wanted = pc.unique(pairs["sample_id"])  # pyright: ignore[reportUnknownMemberType]
    near = samples.filter(pc.is_in(samples[id_col], value_set=wanted))  # pyright: ignore[reportUnknownMemberType]
    by_id = {str(s[id_col]): s for s in near.to_pylist()}
    units = cast("dict[str, str]", p["units"])
    method = cast("str | None", p.get("method_column"))
    kinds = cast("list[dict[str, Any]]", p.get("sample_kind") or [])
    negative = bool(p.get("negative_is_below_detection", False))
    absent = set(cast("list[str]", p.get("not_analysed") or []))

    def column(sample: Mapping[str, Any], param: str) -> Any:
        name = p.get(param)
        return sample.get(str(name)) if name else None

    melted: dict[str, list[dict[str, Any]]] = {}
    for sid, sample in by_id.items():
        base: dict[str, Any] = {
            "basis": f"source:{source_id}",
            "source_id": source_id,
            "dataset": source_id,
            "record_id": sid,
            "sample_ref": None
            if column(sample, "sample_ref") is None
            else published_text(column(sample, "sample_ref")),
            "sample_kind": _sample_kind(sample, kinds),
            "lat": _float(column(sample, "lat")),
            "lon": _float(column(sample, "lon")),
            "depth_from_m": _float(column(sample, "depth_from")),
            "depth_to_m": _float(column(sample, "depth_to")),
            "analysed_on": str(column(sample, "analysed_on") or "")[:10] or None,
            "citation": entry.get("attribution"),
            "licence": entry.get("licence"),
        }
        rows: list[dict[str, Any]] = []
        for name, stem, term, unit in columns:
            raw = sample.get(name)
            if raw is None or published_text(raw) == "" or published_text(raw) in absent:
                continue
            signed = bool(analytes[term].get("signed"))
            value = normalise(
                raw, units[unit], str(analytes[term]["class"]), negative_is_below_detection=negative and not signed
            )
            rows.append(
                _row(
                    value,
                    **base,
                    assay_id=f"{source_id}:{sid}:{term}",
                    element=term,
                    unit_published=unit,
                    method=sample.get(method.format(element=stem)) if method else None,
                )
            )
        melted[sid] = rows
    out: list[dict[str, Any]] = []
    for site, sid, km in zip(
        pairs["site_id"].to_pylist(), pairs["sample_id"].to_pylist(), pairs["distance_km"].to_pylist(), strict=True
    ):
        distance = round(cast("float", km) * 1000, 1)
        out += [{**r, "site_id": site, "distance_m": distance} for r in melted.get(str(sid), [])]
    return _table(out)


@executor(
    "rule",
    "item_assays",
    uses=lambda p: [str(p[k]) for k in ("sites", "members", "records", "analytes", "entries")],
)
def item_assays(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    source_id = str(p["source_id"])
    analytes = _analytes(inputs[str(p["analytes"])])
    entry = _source(inputs[str(p["entries"])], source_id)
    units = cast("dict[str, str]", p["units"])
    words = "|".join(re.escape(u) for u in sorted(units, key=len, reverse=True))
    item = re.compile(rf"(?P<value><?\s*\d*\.?\d+)\s*(?P<unit>{words})\s*(?P<code>[A-Z][A-Z0-9]*)")
    known = set(cast("list[str]", inputs[str(p["sites"])]["site_id"].to_pylist()))
    namespaces = set(cast("list[str]", p["namespaces"]))
    members = inputs[str(p["members"])]
    sites: dict[str, str] = {}
    for site, namespace, key in zip(
        members["site_id"].to_pylist(), members["namespace"].to_pylist(), members["key"].to_pylist(), strict=True
    ):
        if namespace in namespaces and site in known and (k := int_text(key)):
            sites[k] = str(site)
    records = inputs[str(p["records"])]
    part = str(p.get("record_name", "record"))
    ordinal: dict[str, int] = {}
    out: list[dict[str, Any]] = []
    for record in records.to_pylist():
        key = int_text(record[str(p["key_column"])])
        if not key:
            continue
        ordinal[key] = n = ordinal.get(key, 0) + 1
        site = sites.get(key)
        if site is None:
            continue
        record_id = f"{part}:{key}:{n}"
        reference = str(record.get(str(p.get("reference_column"))) or "").strip()
        seen: dict[str, int] = {}
        for found in item.finditer(str(record.get(str(p["text_column"])) or "").upper()):
            code = found["code"]
            if code not in analytes:
                continue
            seen[code] = seen.get(code, 0) + 1
            value = normalise(found["value"].replace(" ", ""), units[found["unit"]], str(analytes[code]["class"]))
            out.append(
                _row(
                    value,
                    site_id=site,
                    assay_id=f"{source_id}:{record_id}:{code}" + (f":{seen[code]}" if seen[code] > 1 else ""),
                    basis=f"source:{source_id}",
                    source_id=source_id,
                    dataset=source_id,
                    record_id=record_id,
                    sample_kind=str(p.get("sample_kind", "mine")),
                    element=code,
                    unit_published=found["unit"],
                    method=p.get("method"),
                    citation="; ".join(x for x in (reference, str(entry.get("attribution") or "")) if x),
                    licence=entry.get("licence"),
                )
            )
    return _table(out)
