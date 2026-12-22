"""`rule:print_candidates`: which plan sheets of a site are worth a poster, from each figure's own measures
(docs/minetl/PRINTS.md). No model: a sheet the rule rejects is never sent to one.

One row a public plan-type figure. The measures are the page's (`dossier/document_figures`: ink and mid-tone share,
plan features, what kind of page), the workings a digitised plan traced from it, and the pixels the publisher's own
file holds for it (only its header is read; a PDF is measured as rendered at `pdf_dpi`). `prescore` weighs detail,
ink density, tone and pixels, and is cut for a sheet that is near empty (or solid), too small, a photograph or a page
of text. `poster_score` is the digitise answer's `poster.score` where it gave one, else the pre-score. `eligible`:
passes `min_prescore` (and `min_poster` where tagged) and is among the site's best `max_per_site`; `rank` puts the
sheets that pass first, each set by `poster_score`. The credit line, plan types and publisher names are params.
"""

from __future__ import annotations

import io
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any, cast

import pyarrow as pa
import yaml

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

SCHEMA = pa.schema(
    [
        ("site_id", pa.string()),
        ("sheet_id", pa.string()),
        ("file_urn", pa.string()),
        ("page", pa.int64()),
        ("crop", pa.list_(pa.float64())),
        ("kind", pa.string()),
        ("source_sha256", pa.string()),
        ("width", pa.int64()),
        ("height", pa.int64()),
        ("prescore", pa.float64()),
        ("poster_score", pa.float64()),
        ("eligible", pa.bool_()),
        ("rank", pa.int64()),
        ("reasons", pa.list_(pa.string())),
        ("title", pa.string()),
        ("plan", pa.string()),
        ("date", pa.string()),
        ("credit", pa.string()),
        ("licence", pa.string()),
        ("place", pa.string()),
        ("commodity", pa.string()),
    ]
)
TEXT_PAGES = ("TEXT_PAGE", "TABLE")


INPUTS = ("sites", "figures", "fetched", "measures", "plans", "documents", "commodities")


@executor("rule", "print_candidates", uses=INPUTS)
def print_candidates(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    kinds = cast("Mapping[str, str]", p["kinds"])
    sites = {str(r["site_id"]): r for r in inputs["sites"].to_pylist()}
    vocabularies = [yaml.safe_load(str(t)) for t in inputs["commodities"]["text"].to_pylist()]
    terms = {k: str(v["name"]) for vocabulary in vocabularies for k, v in vocabulary["terms"].items()}
    figures = [
        f
        for f in inputs["figures"].to_pylist()
        if str(f["site_id"]) in sites and f.get("kind") in kinds and f.get("destination") == "public"
    ]
    fetched = {(r["site_id"], r["file_urn"]): str(r["sha256"]) for r in inputs["fetched"].to_pylist()}
    measures = {(r["site_id"], r["file_urn"], r["page"]): r for r in inputs["measures"].to_pylist()}
    documents = {(r["site_id"], r["document_id"]): r for r in inputs["documents"].to_pylist()}
    plans: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in inputs["plans"].to_pylist():
        payload = cast("dict[str, Any]", json.loads(str(r["payload"])))
        plans[str(r["site_id"]), str(r["item_id"]).rsplit("/", 1)[0], str(payload.get("id"))] = payload
    sizes: dict[tuple[str, int], tuple[int, int] | None] = {}
    rows: list[dict[str, Any]] = []
    for f in figures:
        sid, file_urn, page = str(f["site_id"]), str(f["file_urn"]), int(f["page"])
        sha = fetched.get((sid, file_urn))
        if sha is None:
            continue  # nothing held to vectorise
        if (sha, page) not in sizes:
            data = ctx.objects.get(f"originals/sha256/{sha}") if ctx.objects else None
            sizes[sha, page] = None if data is None else source_size(data, page, float(p["pdf_dpi"]))
        size = sizes[sha, page]
        if size is None:
            continue
        crop = cast("list[float]", f.get("crop") or [])
        crop = crop if len(crop) == 4 else []
        width, height = cropped(size, crop) if crop else size
        traced = [plans[k] for i in cast("list[str]", f.get("plan_ids") or []) if (k := (sid, file_urn, i)) in plans]
        prescore, reasons = score(measures.get((sid, file_urn, page)), traced, max(width, height), p)
        tags = [cast("dict[str, Any]", plan["poster"]) for plan in traced if plan.get("poster")]
        tag = max(tags, key=lambda t: float(t["score"]), default=None)
        if tag is not None:
            reasons += [str(x) for x in cast("list[Any]", tag.get("reasons") or [])]
        caption = str(next((plan["title"] for plan in traced if plan.get("title")), f.get("caption") or "")).strip()
        source_id = str(f.get("source_id") or "")
        licence = str(f.get("licence") or "")
        named = cast("Mapping[str, str]", cast("Mapping[str, Any]", p["licences"]).get(licence) or {})
        publisher = cast("Mapping[str, str]", p["publishers"]).get(source_id) or f.get("attribution") or source_id
        drawn = re.search(str(p["date_pattern"]), caption, re.IGNORECASE)
        document = str(f.get("document_urn") or "")
        passes = prescore >= float(p["min_prescore"]) and (tag is None or float(tag["score"]) >= float(p["min_poster"]))
        rows.append({
            "site_id": sid, "sheet_id": str(f["figure_urn"]), "file_urn": file_urn, "page": page, "crop": crop,
            "kind": str(f["kind"]), "source_sha256": sha, "width": width, "height": height, "prescore": prescore,
            "poster_score": prescore if tag is None else round(float(tag["score"]), 3), "passes": passes,
            "reasons": reasons, "title": str(sites[sid].get("name") or "").title(),
            "plan": plan_name(kinds[str(f["kind"])], caption, str(p["names_its_type"])),
            "date": drawn.group(0) if drawn else None,
            "credit": str(p["credit"]).format(
                report=report_name(document, documents.get((sid, document))),
                publisher=publisher,
                licence=named.get("label") or licence),
            "licence": named.get("id") or licence,
            "place": sites[sid].get("locality") or None,
            "commodity": terms.get(code := str(sites[sid].get("primary_commodity_code") or "")) or code or None,
        })  # fmt: skip
    rows.sort(key=lambda r: (r["site_id"], not r["passes"], -r["poster_score"], r["sheet_id"]))
    ranked: dict[str, int] = {}
    for r in rows:
        r["rank"] = ranked.get(r["site_id"], 0)
        ranked[r["site_id"]] = r["rank"] + 1
        r["eligible"] = r["passes"] and r["rank"] < int(p["max_per_site"])
    return pa.Table.from_pylist(rows, schema=SCHEMA)  # `passes` is not a column


def source_size(data: bytes, page: int, pdf_dpi: float) -> tuple[int, int] | None:
    """The pixels of one page of a stored original, from its header; None when it has no such page."""
    if data.startswith(b"%PDF"):
        import pypdfium2 as pdfium  # pyright: ignore[reportMissingTypeStubs]

        doc = pdfium.PdfDocument(data)
        if not 1 <= page <= len(doc):
            return None
        w, h = cast("tuple[float, float]", doc[page - 1].get_size())
        return round(w * pdf_dpi / 72), round(h * pdf_dpi / 72)
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = 400_000_000  # map sheets are large scans, from a known publisher
    with Image.open(io.BytesIO(data)) as im:
        if not 1 <= page <= int(getattr(im, "n_frames", 1)):
            return None
        im.seek(page - 1)
        return im.width, im.height


def cropped(size: tuple[int, int], box: Sequence[float]) -> tuple[int, int]:
    """The pixels inside a crop given as fractions (left, top, right, bottom)."""
    left, top, right, bottom = (min(1.0, max(0.0, float(v))) for v in box)
    return max(0, round((right - left) * size[0])), max(0, round((bottom - top) * size[1]))


def _ramp(value: float, low: float, high: float) -> float:
    return min(1.0, max(0.0, (value - low) / (high - low)))


def score(
    measure: Mapping[str, Any] | None, traced: Sequence[Mapping[str, Any]], long_side: int, p: Mapping[str, Any]
) -> tuple[float, list[str]]:
    """The pre-score (0..1) and why."""
    if measure is None:
        return 0.0, ["page not measured"]
    ink, midtone = float(measure["ink"]), float(measure["midtone"])
    features = len(cast("list[str]", measure.get("features") or []))
    elements = sum(len(cast("list[Any]", plan.get("elements") or [])) for plan in traced)
    weights = cast("Mapping[str, float]", p["weights"])
    empty, full, dense, solid = (float(v) for v in cast("list[float]", p["ink"]))
    light, dark = (float(v) for v in cast("list[float]", p["midtone"]))
    inked = min(_ramp(ink, empty, full), 1.0 - _ramp(ink, dense, solid))
    total = (
        weights["detail"] * min(1.0, (features + elements / float(p["elements_per_feature"])) / float(p["full_detail"]))
        + weights["ink"] * inked
        + weights["tone"] * (1.0 - _ramp(midtone, light, dark))
        + weights["pixels"] * _ramp(long_side, float(p["min_px"]), float(p["full_px"]))
    )
    reasons = [f"source {long_side} px", f"{features} plan feature(s)", f"{elements} traced working(s)"]
    cut = cast("Mapping[str, float]", p["penalties"])
    if inked == 0.0:
        total *= cut["ink"]
        reasons.append("near empty or solid sheet")
    if long_side < float(p["min_px"]):
        total *= cut["small"]
        reasons.append("low resolution scan")
    if midtone >= float(p["photo_midtone"]) and not features and not elements:
        total *= cut["photo"]
        reasons.append("mostly mid-tone with nothing traced: a photograph or a dirty scan")
    text = measure.get("kind") in TEXT_PAGES and measure.get("kind_basis") == "ocr_rule"
    if text or int(measure.get("ocr_chars") or 0) >= int(p["max_ocr_chars"]):
        total *= cut["text"]
        reasons.append("a page of text or a table")
    return round(total, 3), reasons


def plan_name(label: str, caption: str, names_its_type: str) -> str:
    """The plan type and name: the drawing's own title when it says what it is, else the type before it."""
    if not caption:
        return label
    return caption if re.search(names_its_type, caption, re.IGNORECASE) else f"{label}: {caption}"


def report_name(document_urn: str, document: Mapping[str, Any] | None) -> str:
    """`CR 19584, <report title>` from the catalogue's record id (`cr019584`) and title."""
    record = str((document or {}).get("record_id") or document_urn.rsplit("/", 1)[-1])
    m = re.fullmatch(r"([A-Za-z]+) ?0*(\d+)", record)
    number = f"{m.group(1).upper()} {m.group(2)}" if m else record
    title = str((document or {}).get("title") or "").strip()
    return f"{number}, {title}" if title else number
