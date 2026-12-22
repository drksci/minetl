"""`infer:plan_prints`: which plan pages of a site become wall posters, and how each is styled (PRINTS.md).

1. Candidates are every page the survey marks as a plan, in the files the dossier fetched; a page whose stored original
   is missing is skipped and counted in the log.
2. **Select**: the pages as numbered thumbnails on contact sheets, one question a site (`models.select` of the recipe):
   which sheets are worth a poster, best first.
3. **Style**: one question a picked sheet (`models.style`), with the scan: the title block's words and each variant's
   treatment.

One row a picked sheet, its style answer as `spec`. The posters are rendered and stored by the dossier's `prints`
stage: a facet cannot write files. Answers are cached by what was asked, so a rerun asks only what changed.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

import pyarrow as pa
import yaml
from PIL import Image, ImageDraw, ImageFont

from minetl.core.errors import FacetFailedError
from minetl.core.ids import Urn, source_of_document
from minetl.facets.dossier.pages import PLAN_PX, render_pages
from minetl.facets.dossier.work_item import REASONING_NOTE, load_prompt, with_reasoning
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext
from minetl.facets.runner_errors import FacetPendingError
from minetl.services.claude import AiPort, AiRequest, Answer, Attachment

SCHEMA = pa.schema(
    [(c, pa.string()) for c in ("site_id", "sheet_id", "file_urn")]
    + [("page", pa.int64()), ("source_sha256", pa.string()), ("rank", pa.int64()), ("poster_score", pa.float64())]
    + [
        (c, pa.string())
        for c in (
            "poster_reason",
            "title",
            "plan",
            "date",
            "place",
            "commodity",
            "kind",
            "credit",
            "licence",
            "spec",
            "spec_basis",
        )
    ]
)
MAX_PICKS = 6
TILE_PX, COLUMNS, ROWS, BAND = 480, 4, 3, 36  # at most 12 thumbnails a contact sheet
SCAN_PX = 1568  # the long side of the scan given with the style question
INPUTS = (
    "sites", "survey", "fetched", "pages", "documents", "figures", "sources", "commodities", "select", "style",
    "recipe", "styles",
)  # fmt: skip
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Candidate:
    site_id: str
    file_urn: str
    document_urn: str
    name: str
    page: int
    sha256: str


def candidates(survey: pa.Table, fetched: pa.Table, sites: Sequence[str]) -> list[Candidate]:
    """The plan pages of each site, ordered by file then page."""
    files = {(r["site_id"], r["file_urn"]): r for r in fetched.to_pylist()}
    found: dict[tuple[str, str, int], Candidate] = {}
    for r in survey.to_pylist():
        sid, file_urn = str(r["site_id"]), str(r.get("file_urn"))
        f = files.get((sid, file_urn))
        if sid not in sites or r.get("purpose") != "plan" or f is None:
            continue
        pages = [int(p) for p in cast("list[Any]", r.get("pages") or [])] or list(
            range(1, int(f.get("pages") or 1) + 1)
        )
        for page in pages:
            found[sid, file_urn, page] = Candidate(
                sid, file_urn, str(f.get("document_urn") or ""), str(f.get("name") or ""), page, str(f["sha256"])
            )
    return [found[k] for k in sorted(found)]


def contact_sheets(thumbnails: Sequence[bytes]) -> list[bytes]:
    """The thumbnails tiled in order, each numbered from 1 in a band over its corner."""
    font = ImageFont.load_default(size=28)
    out: list[bytes] = []
    per = COLUMNS * ROWS
    for start in range(0, len(thumbnails), per):
        tiles = thumbnails[start : start + per]
        cols, rows = min(COLUMNS, len(tiles)), -(-len(tiles) // COLUMNS)
        sheet = Image.new("RGB", (cols * TILE_PX, rows * (TILE_PX + BAND)), "white")
        draw = ImageDraw.Draw(sheet)
        for i, data in enumerate(tiles):
            x, y = (i % COLUMNS) * TILE_PX, (i // COLUMNS) * (TILE_PX + BAND)
            with Image.open(io.BytesIO(data)) as im:
                sheet.paste(im.convert("RGB"), (x + (TILE_PX - im.width) // 2, y + BAND))
            draw.rectangle((x, y, x + TILE_PX - 1, y + BAND - 1), fill="black")
            draw.text((x + 8, y + 2), str(start + i + 1), fill="white", font=font)
            draw.rectangle((x, y, x + TILE_PX - 1, y + BAND + TILE_PX - 1), outline="black")
        buf = io.BytesIO()
        sheet.save(buf, format="PNG", optimize=True)
        out.append(buf.getvalue())
    return out


def report_name(document_urn: str, document: Mapping[str, Any] | None) -> str:
    """`CR 19584, <report title>` from the catalogue's record id (`cr019584`) and title."""
    record = str((document or {}).get("record_id") or document_urn.rsplit("/", 1)[-1])
    m = re.fullmatch(r"([A-Za-z]+) ?0*(\d+)", record)
    number = f"{m.group(1).upper()} {m.group(2)}" if m else record
    title = str((document or {}).get("title") or "").strip()
    return f"{number}, {title}" if title else number


def plan_name(label: str, caption: str, names_its_type: str) -> str:
    """The plan type and name: the drawing's own title when it says what it is, else the type before it."""
    if not caption:
        return label
    return caption if re.search(names_its_type, caption, re.IGNORECASE) else f"{label}: {caption}"


def _picture(data: bytes, page: int, max_px: int) -> bytes | None:
    pages = render_pages(data, [page], max_px=max_px)
    return pages[0].png if pages else None


def _scan(data: bytes, page: int) -> bytes | None:
    """The page as the style question's picture: a JPEG of at most `SCAN_PX` on its long side."""
    if data.startswith(b"%PDF") or page > 1:
        drawn = _picture(data, page, SCAN_PX)
        if drawn is None:
            return None
        data = drawn
    Image.MAX_IMAGE_PIXELS = 400_000_000  # map sheets are large scans, from a known publisher
    with Image.open(io.BytesIO(data)) as im:
        small = im.convert("RGB")
    small.thumbnail((SCAN_PX, SCAN_PX), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    small.save(out, format="JPEG", quality=85)
    return out.getvalue()


def _attachment(data: bytes, label: str, media_type: str = "image/png") -> Attachment:
    return Attachment(sha256=hashlib.sha256(data).hexdigest(), media_type=media_type, label=label, data=data)


def _sheet_id(data: bytes, candidate: Candidate, figure_urns: Mapping[tuple[str, str, int], str]) -> str:
    """The figure's URN where the dossier cut one from this page; else the URN of the page as an original: the file
    itself for a single scanned image, the rendered page otherwise."""
    known = figure_urns.get((candidate.site_id, candidate.file_urn, candidate.page))
    if known:
        return known
    sha = candidate.sha256
    if data.startswith(b"%PDF") or candidate.page > 1:
        sha = hashlib.sha256(_picture(data, candidate.page, PLAN_PX) or data).hexdigest()
    return f"urn:minetl:original:sha256/{sha}"


class _Asker:
    """Questions of one prompt, asked together through the AI port."""

    def __init__(self, ai: AiPort, prompt: Mapping[str, Any], model: str) -> None:
        self.ai, self.prompt, self.model = ai, prompt, model
        self.version = f"{prompt['id']}-{prompt['version']}"

    def request(self, site_id: str, item: str, given: Mapping[str, Any], pictures: Sequence[Attachment]) -> AiRequest:
        text = json.dumps(given, sort_keys=True, ensure_ascii=False, default=str)
        return AiRequest(
            subject=f"urn:minetl:site:{site_id.lower().removeprefix('ama-')}",
            input_hash=f"{item}:{hashlib.sha256(text.encode()).hexdigest()}"[:160],
            prompt_version=self.version,
            system=str(self.prompt["system"]).rstrip() + REASONING_NOTE,
            input=text,
            output_schema=with_reasoning(cast("Mapping[str, Any]", self.prompt["schema"])),
            max_tokens=int(self.prompt.get("max_tokens") or 4096),
            attachments=tuple(pictures),
            model=self.model,
        )

    def ask(self, requests: Sequence[AiRequest]) -> list[Answer]:
        got = self.ai.submit(requests)
        if got.pending.custom_ids:
            raise FacetPendingError(f"{len(got.pending.custom_ids)} work items wanted in {got.pending.requests_path}")
        return [got.answers[r.custom_id] for r in requests]


def _catalogue(table: pa.Table) -> list[dict[str, Any]]:
    return [cast("dict[str, Any]", yaml.safe_load(str(t))) for t in table["text"].to_pylist()]


@executor("infer", "plan_prints", uses=INPUTS)
def plan_prints(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    if ctx.ai is None or ctx.objects is None:
        raise FacetFailedError("plan_prints needs an AI adapter and the stored originals")
    p = ctx.params
    sites = {str(r["site_id"]): r for r in inputs["sites"].to_pylist()}
    recipe = _catalogue(inputs["recipe"])[0]
    cards = {str(c["id"]): c for c in _catalogue(inputs["styles"])}
    models = cast("Mapping[str, str]", recipe["models"])
    select = _Asker(ctx.ai, load_prompt(inputs["select"]), models["select"])
    style = _Asker(ctx.ai, load_prompt(inputs["style"]), models["style"])
    kinds = cast("Mapping[str, str]", p["kinds"])
    tags = {(r["site_id"], r["file_urn"], r["page"]): r for r in inputs["pages"].to_pylist()}

    def kind_of(c: Candidate) -> tuple[str | None, str]:
        kind = str((tags.get((c.site_id, c.file_urn, c.page)) or {}).get("kind") or "")
        return (kind.lower(), kinds[kind.lower()]) if kind.lower() in kinds else (None, str(p["plan_label"]))

    # the candidates whose originals are held
    held: dict[str, bytes] = {}
    listed: dict[str, list[Candidate]] = {}
    missing = 0
    for c in candidates(inputs["survey"], inputs["fetched"], sorted(sites)):
        data = held.get(c.sha256) or ctx.objects.get(f"originals/sha256/{c.sha256}")
        if data is None:
            missing += 1
            continue
        held[c.sha256] = data
        listed.setdefault(c.site_id, []).append(c)
    if missing:
        log.warning("plan_prints: %d plan page(s) skipped, their originals are not held", missing)

    # select: one question a site
    asked: list[tuple[str, list[Candidate], AiRequest]] = []
    for sid, found in listed.items():
        thumbs: list[bytes] = []
        shown: list[Candidate] = []
        for c in found:
            png = _picture(held[c.sha256], c.page, TILE_PX)
            if png is not None:
                thumbs.append(png)
                shown.append(c)
        if not shown:
            continue
        given = {
            "site": sites[sid].get("name"),
            "tiles": [{"tile": i, "name": c.name, "page": c.page, "kind": kind_of(c)[0]}
                      for i, c in enumerate(shown, 1)],
        }  # fmt: skip
        pictures = [_attachment(s, f"contact sheet {i}") for i, s in enumerate(contact_sheets(thumbs), 1)]
        asked.append((sid, shown, select.request(sid, "select", given, pictures)))

    # style: one question a picked sheet
    styles: list[dict[str, Any]] = []
    colour_variants: list[dict[str, Any]] = []
    for v in sorted(cast("list[dict[str, Any]]", recipe["variants"]), key=lambda v: int(v["order"])):
        if v["kind"] == "style":
            card = cards[str(v["style"])]
            accents = cast("Mapping[str, Mapping[str, Any]]", card.get("accents") or {})
            styles.append({
                "variant": v["key"], "label": v["label"], "about": card["about"], "heat": v["heat"],
                "palette": card["palette"], "accents": {k: a["says"] for k, a in accents.items()},
                "rotate": cast("list[float]", card.get("rotate") or [0, 0, 0])[:2],
            })  # fmt: skip
        else:
            colour_variants.append({"variant": v["key"], "label": v["label"], "scheme": v["colours"]})
    terms = {k: str(v["name"]) for t in _catalogue(inputs["commodities"]) for k, v in t["terms"].items()}
    sources = {
        str(k): cast("Mapping[str, Any]", v)
        for f in _catalogue(inputs["sources"])
        for k, v in f.items()
        if isinstance(v, dict)
    }
    documents = {(r["site_id"], r["document_id"]): r for r in inputs["documents"].to_pylist()}
    figure_urns = {
        (r["site_id"], r["file_urn"], r["page"]): str(r["figure_urn"])
        for r in (inputs["figures"].to_pylist() if "figure_urn" in inputs["figures"].column_names else [])
        if not r.get("crop")  # a cut-out is not the sheet
    }
    picked: list[tuple[dict[str, Any], AiRequest]] = []
    answers = select.ask([r for _, _, r in asked]) if asked else []
    for (sid, shown, _), answer in zip(asked, answers, strict=True):
        site = sites[sid]
        tiles: dict[int, str] = {}
        for pick in cast("list[Mapping[str, Any]]", answer.output.get("picks") or []):
            tile = int(pick["tile"])
            if 1 <= tile <= len(shown):
                tiles.setdefault(tile, str(pick.get("reason") or ""))
        for rank, (tile, reason) in enumerate(list(tiles.items())[:MAX_PICKS], 1):
            c = shown[tile - 1]
            data = held[c.sha256]
            kind, label = kind_of(c)
            drawn = re.search(str(p["date_pattern"]), c.name, re.IGNORECASE)
            source_id = source_of_document(Urn.parse(c.document_urn))
            source: Mapping[str, Any] = sources.get(source_id) or {}
            licence = str(source.get("licence") or "")
            named = cast("Mapping[str, str]", cast("Mapping[str, Any]", p["licences"]).get(licence) or {})
            publisher = cast("Mapping[str, str]", p["publishers"]).get(source_id) or source.get("publisher")
            code = str(site.get("primary_commodity_code") or "")
            row: dict[str, Any] = {
                "site_id": sid, "sheet_id": _sheet_id(data, c, figure_urns), "file_urn": c.file_urn, "page": c.page,
                "source_sha256": c.sha256, "rank": rank, "poster_score": round(1.0 - 0.05 * (rank - 1), 2),
                "poster_reason": reason, "title": str(site.get("name") or "").title(),
                "plan": plan_name(label, c.name, str(p["names_its_type"])),
                "date": drawn.group(0) if drawn else None, "place": site.get("locality") or None,
                "commodity": terms.get(code) or code or None, "kind": kind,
                "credit": str(p["credit"]).format(
                    report=report_name(c.document_urn, documents.get((sid, c.document_urn))),
                    publisher=publisher or source_id, licence=named.get("label") or licence),
                "licence": named.get("id") or licence,
            }  # fmt: skip
            scan = _scan(data, c.page)
            if scan is None:
                continue
            given = {
                "sheet": {k: row[k] for k in ("title", "plan", "date", "place", "commodity", "kind")},
                "styles": styles,
                "colour_variants": colour_variants,
                "style_version": recipe["style_version"],
            }
            picked.append(
                (row, style.request(sid, c.sha256, given, [_attachment(scan, "the scanned sheet", "image/jpeg")]))
            )

    rows: list[dict[str, Any]] = []
    for (row, _), answer in zip(picked, style.ask([r for _, r in picked]) if picked else [], strict=True):
        spec = {k: v for k, v in answer.output.items() if k != "reasoning_summary"}
        rows.append(row | {"spec": json.dumps(spec, sort_keys=True, ensure_ascii=False),
                           "spec_basis": f"model:{answer.model}"})  # fmt: skip
    rows.sort(key=lambda r: (r["site_id"], r["rank"]))
    return pa.Table.from_pylist(rows, schema=SCHEMA)
