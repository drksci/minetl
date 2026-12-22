"""`infer:work_item`: one generic executor for every model-read section of a dossier (triage, document reading, plan
digitising, surface reading, synthesis, history).

A facet declares *what* is asked and the executor does the rest the same way each time:

* the **prompt** is a catalogue file bound as an input (`{name: prompt, catalogue: minetl/prompts/<id>.yaml}`), so
  changing it changes `inputs_id` and asks again. The file holds `id`, `version`, `system`, `schema` (the answer's JSON
  Schema) and `max_tokens`; `prompt_version` is `<id>-<version>`.
* the **items**: one per subject site (`per: sites`, the default) or one per row of another binding (`per: <binding>`,
  `where:` to filter, `item_id:` a template over the row);
* the **context** of each item: rows of other bindings that belong to it, by `match` (context column -> item field;
  default `site_id`), reduced to the listed `columns`, at most `max_rows`. The site's own row is always given.
  `omit_empty: true` leaves a context out of the question when it has no rows for the item, so adding an optional
  context (a reviewer's tie hints and ground marks, `dossier/site_overrides`) asks again only the items it changes;
* the **members** of the item's site (`members: {overrides, registry, contexts, tag}`, `facets/dossier/members.py`):
  when a reviewer folded other sites into the site's dossier, the question gains a `members` list, one entry a member
  with its registry row (`site_columns`), distance and bearing from the site, and the rows of the named `contexts`
  matched to the member's own record, every row tagged with `member_site_id`. The system prompt gains `MEMBERS_NOTE`
  and the answer's arrays named in `tag` an optional `site_id`, so what is derived from a member says so. A site with
  no members is asked exactly as before (same question, same cache key);
* **attachments**: pictures that are part of the question. Pages of stored originals (`bytes` names the column with
  the original's SHA-256, read from the object store by `path`; `pages` the column with the page numbers, or `first`),
  rendered by `pages.py`; a PNG another facet made, held in a column (`inline`); or `views` the answerer fetches
  itself and keeps nothing of (parameters only);
* the **answer** is validated against the schema by the AI port; it becomes one row (`payload` is the answer's JSON),
  or with `explode: <field>` one row per element of that array (`item_field` names its id). `project` copies answer
  fields to typed columns so a later facet can filter (`where: {kept: true}`).

Every row carries `basis` (`model:<model id>`), `prompt_version` and `review_state` `proposed`; the runner stamps
`origin: inferred`, `adapter` and `model`. With no answers yet the facet is `pending` and `ai/requests.jsonl` holds the
work items (FACETS.md 7): the same items run unchanged through the `batch` adapter once a key exists.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any, cast

import pyarrow as pa
import shapely
import yaml

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier.members import Member, members_of
from minetl.facets.dossier.pages import MAX_PX, render_pages
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext
from minetl.facets.runner_errors import FacetPendingError
from minetl.facets.spec import STAMP_COLUMNS
from minetl.services.claude import AiRequest, Attachment

BASE_COLUMNS = (
    "site_id", "item_id", "section", "payload", "basis", "prompt_version", "review_state", "reasoning_summary",
)  # fmt: skip
REASONING = {
    "type": "array",
    "minItems": 3,
    "maxItems": 10,
    "items": {"type": "string", "maxLength": 400},
    "description": "How the answer was worked out, as an analyst's short working note, one step an item.",
}
REASONING_NOTE = (
    "\n\nAlso give `reasoning_summary`: 3 to 10 numbered steps, an analyst's working note of how you reached the "
    "answer (what you looked at, what you found, any calculation or rule you applied, conflicts and how you settled "
    "them, your confidence and what would change it), each step citing its evidence (file and page, picture label, "
    "record field). A summary of the working, not a transcript of thinking."
)
MEMBERS_NOTE = (
    "\n\n`members` lists other recorded sites a reviewer folded into this site's dossier as one group (`reason`), "
    "each with its registry record (`site`), its distance and bearing from this site's recorded position and its "
    "position in metres east (`east_m`) and north (`north_m`) of it, and its own record rows, each tagged with "
    "`member_site_id`. Treat their workings as part of this site's, in the same frame. A tie or a match may name a "
    "member's recorded position as `site_point:<member site id>` and its recorded openings as `opening:<feature id>`."
)
MEMBERS_TAG_NOTE = (
    " Give `site_id` (the member's site id) on every item of `{arrays}` that rests on a member's record; leave it out "
    "or null for this site's own."
)
SITE_ID_FIELD = {
    "type": ["string", "null"],
    "description": "the group member whose record this rests on (its site id); null or absent for the site's own",
}
_FIELD = re.compile(r"\{([^{}:]+)(?::([^{}]*))?\}")


def _uses(p: Mapping[str, Any]) -> list[str]:
    names = {str(p["prompt"]), str(p.get("per") or "sites"), "sites"}
    names |= {str(c["binding"]) for c in cast("Mapping[str, Mapping[str, Any]]", p.get("context") or {}).values()}
    group = cast("Mapping[str, Any] | None", p.get("members"))
    if group:
        names |= {str(group["overrides"]), str(group["registry"])}
    att = cast("Mapping[str, Any] | None", p.get("attachments"))
    if att and att.get("binding"):
        names.add(str(att["binding"]))
    for nested in ("pages_from", "points"):
        if att and att.get(nested):
            names.add(str(att[nested]["binding"]))
    return sorted(names)


def fill(template: str, row: Mapping[str, Any]) -> str:
    """`{column}` and `{column:format}` from a row; a missing value is empty."""

    def one(m: re.Match[str]) -> str:
        v = row.get(m.group(1))
        if v is None:
            return ""
        if m.group(2):
            try:
                return format(v, m.group(2))
            except (TypeError, ValueError):
                return str(v)
        return str(v)

    return _FIELD.sub(one, template)


def _plain(v: Any) -> Any:
    if isinstance(v, bytes):
        return None
    if isinstance(v, float) and v != v:
        return None
    if hasattr(v, "isoformat"):
        return cast("Any", v).isoformat()
    return v


def _rows(table: pa.Table) -> list[dict[str, Any]]:
    """Rows as plain values; a WKB geometry becomes WKT (to 6 decimals) so a model can read a position."""
    out: list[dict[str, Any]] = []
    for r in table.to_pylist():
        row = {k: _plain(v) for k, v in r.items() if k != "geometry_wkb"}
        if isinstance(r.get("geometry_wkb"), bytes):
            row["geometry"] = shapely.to_wkt(cast("Any", shapely.from_wkb(r["geometry_wkb"])), rounding_precision=6)
        out.append(row)
    return out


def _norm(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip().lower()


def _matches(row: Mapping[str, Any], item: Mapping[str, Any], match: Mapping[str, str]) -> bool:
    return all(_norm(row.get(c)) == _norm(item.get(f)) for c, f in match.items())


def _where(row: Mapping[str, Any], where: Mapping[str, Any]) -> bool:
    for col, want in where.items():
        got = row.get(col)
        if isinstance(want, list):
            if got not in want:
                return False
        elif got != want:
            return False
    return True


def with_reasoning(schema: Mapping[str, Any]) -> dict[str, Any]:
    """Every answer carries its working note: the prompt's schema with `reasoning_summary` required."""
    out = dict(schema)
    out["properties"] = {**cast("Mapping[str, Any]", schema.get("properties") or {}), "reasoning_summary": REASONING}
    out["required"] = [*cast("list[str]", schema.get("required") or []), "reasoning_summary"]
    return out


def with_site_ids(schema: Mapping[str, Any], arrays: Sequence[str]) -> dict[str, Any]:
    """The schema with an optional `site_id` on the items of each named top-level array (a group member's items)."""
    out = cast("dict[str, Any]", json.loads(json.dumps(schema)))
    props = cast("dict[str, Any]", out.get("properties") or {})
    for name in arrays:
        items = cast("dict[str, Any] | None", cast("dict[str, Any]", props.get(name) or {}).get("items"))
        if items is not None and isinstance(items.get("properties"), dict):
            items["properties"] = {**cast("dict[str, Any]", items["properties"]), "site_id": SITE_ID_FIELD}
    return out


def _context_rows(
    c: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], item: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """The rows of one context that belong to an item, reduced to the context's columns."""
    match = cast("Mapping[str, str]", c.get("match") or {"site_id": "site_id"})
    cols = cast("list[str] | None", c.get("columns"))
    got = [r for r in rows if _matches(r, item, match) and _where(r, c.get("where") or {})]
    got = got[: int(c.get("max_rows") or 400)]
    return [{k: v for k, v in r.items() if (cols is None or k in cols) and k not in STAMP_COLUMNS} for r in got]


def _members_given(
    group: Sequence[Member],
    names: Sequence[str],
    contexts: Mapping[str, Mapping[str, Any]],
    ctx_rows: Mapping[str, Sequence[Mapping[str, Any]]],
    site_columns: Sequence[str] | None,
) -> list[dict[str, Any]]:
    """The `members` context: each member with its registry row and the named contexts matched to its own record."""
    out: list[dict[str, Any]] = []
    for m in group:
        row = m.row or {"site_id": m.site_id}
        entry: dict[str, Any] = {
            **m.entry(),
            "site": {k: v for k, v in row.items() if site_columns is None or k in site_columns},
        }
        for name in names:
            got = _context_rows(contexts[name], ctx_rows[name], row) if m.row is not None else []
            if got:
                entry[name] = [{**r, **m.tag()} for r in got]
        out.append(entry)
    return out


def load_prompt(table: pa.Table) -> dict[str, Any]:
    texts = cast("list[str]", table["text"].to_pylist()) if table.num_rows else []
    if len(texts) != 1:
        raise FacetFailedError(f"the prompt binding must be exactly one file, got {len(texts)}")
    prompt = cast("dict[str, Any]", yaml.safe_load(texts[0]))
    for k in ("id", "version", "system", "schema"):
        if k not in prompt:
            raise FacetFailedError(f"the prompt file has no `{k}`")
    return prompt


def _attachments(
    ctx: RunContext,
    spec: Mapping[str, Any],
    item: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    page_rows: Sequence[Mapping[str, Any]],
) -> list[Attachment]:
    out: list[Attachment] = []
    match = cast("Mapping[str, str]", spec.get("match") or {"site_id": "site_id"})
    limit = int(spec.get("max") or 12)
    max_px = int(spec.get("max_px") or MAX_PX)
    label = str(spec.get("label") or "{name} page {page}")
    picked = [r for r in rows if _matches(r, item, match) and _where(r, spec.get("where") or {})]
    order_by = spec.get("order_by")
    if order_by:
        picked.sort(key=lambda r: (r.get(str(order_by)) is None, r.get(str(order_by))))
    for row in picked:
        if len(out) >= limit:
            break
        if spec.get("inline"):
            png = cast("bytes | None", row.get(str(spec["inline"])))
            if png:
                digest = hashlib.sha256(png).hexdigest()
                out.append(Attachment(sha256=digest, media_type="image/png", label=fill(label, row), data=png))
            continue
        sha = str(row.get(str(spec.get("bytes") or "sha256")) or "")
        if not sha:
            continue
        if ctx.objects is None:
            raise FacetFailedError("attachments from stored originals need the object store")
        data = ctx.objects.get(fill(str(spec.get("path") or "originals/sha256/{sha256}"), {**row, "sha256": sha}))
        if data is None:
            continue
        pages_col = str(spec.get("pages") or "pages")
        raw_pages: Any = row.get(pages_col) if spec.get("pages") is None or pages_col in row else item.get(pages_col)
        pages_from = cast("Mapping[str, Any] | None", spec.get("pages_from"))
        if pages_from is not None:  # the pages to read come from another table's row for this file (a survey)
            pm = cast("Mapping[str, str]", pages_from["match"])
            chosen = [r for r in page_rows if _matches(r, row, pm) and _where(r, pages_from.get("where") or {})]
            if not chosen:
                continue
            col = str(pages_from["column"])
            raw_pages = sorted({int(x) for r in chosen for x in cast("list[Any]", r.get(col) or [])})
            if not raw_pages:
                continue
        pages: list[int] | None
        if isinstance(raw_pages, list) and raw_pages:
            pages = [int(p) for p in cast("list[Any]", raw_pages)]
        elif spec.get("first"):
            pages = list(range(1, int(spec["first"]) + 1))
        else:
            pages = None
        for page in render_pages(data, pages, max_px=max_px):
            if len(out) >= limit:
                break
            digest = hashlib.sha256(page.png).hexdigest()
            text = fill(label, {**row, "page": page.page})
            out.append(Attachment(sha256=digest, media_type="image/png", label=text, data=page.png))
    return out


def expand_paths(rows: Sequence[Mapping[str, Any]], column: Any) -> list[dict[str, Any]]:
    """A row listing several product files (`products: [.../hillshade.tif, ...]`) as one row a file, with `path` and
    `product` (the file's stem)."""
    if not column:
        return [dict(r) for r in rows]
    out: list[dict[str, Any]] = []
    for r in rows:
        for path in cast("list[str]", r.get(str(column)) or []):
            out.append({**r, "path": path, "product": path.rsplit("/", 1)[-1].rsplit(".", 1)[0]})
    return out


def _rasters(
    ctx: RunContext,
    spec: Mapping[str, Any],
    item: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    point_rows: Sequence[Mapping[str, Any]],
    group: Sequence[Member] = (),
) -> list[Attachment]:
    """Chips of captured rasters (aerial photographs, terrain products) around the site, at each window size, with
    the recorded position and the recorded openings drawn on, and those of the site's group members."""
    from minetl.facets.dossier.chips import Point, render_chips

    if ctx.objects is None:
        raise FacetFailedError("raster attachments need the object store")
    lon, lat = item.get("lon"), item.get("lat")
    if lon is None or lat is None:
        return []
    match = cast("Mapping[str, str]", spec.get("match") or {"site_id": "site_id"})
    points = [Point(float(lon), float(lat), "recorded position", subject=True)]
    pspec = cast("Mapping[str, Any] | None", spec.get("points"))
    for who, prefix in [(item, ""), *((m.row, f"{m.name or m.site_id} ({m.site_id}): ") for m in group if m.row)]:
        if who is not item and who.get("lon") is not None and who.get("lat") is not None:
            points.append(Point(float(who["lon"]), float(who["lat"]), f"{prefix}recorded position"))
        if pspec is None:
            continue
        for r in point_rows:
            if not _matches(r, who, cast("Mapping[str, str]", pspec["match"])):
                continue
            m = re.match(r"POINT \(([-\d.]+) ([-\d.]+)\)", str(r.get("geometry") or ""))
            if m:
                label = prefix + fill(str(pspec.get("label") or ""), r)
                points.append(Point(float(m.group(1)), float(m.group(2)), label))
    out: list[Attachment] = []
    limit = int(spec.get("max") or 16)
    picked = [
        r
        for r in expand_paths(rows, spec.get("paths"))
        if _matches(r, item, match) and _where(r, spec.get("where") or {})
    ]
    order = cast("list[str]", spec.get("order") or [])

    def rank(r: Mapping[str, Any]) -> tuple[int, float, float, str]:
        # by the declared product order, then the finest source, then the newest: the best view of each product first
        res, year = r.get("native_res_m"), r.get("epoch_year")
        return (
            order.index(r["product"]) if r.get("product") in order else len(order),
            float(res) if res is not None else math.inf,
            -float(year) if year is not None else math.inf,
            str(r),
        )

    picked.sort(key=rank)
    if spec.get("best_per_product"):  # one source a product, so the cap is spent on windows, not on older surveys
        seen: set[str] = set()
        picked = [r for r in picked if not (str(r.get("product")) in seen or seen.add(str(r.get("product"))))]
    for row in picked:
        data = ctx.objects.get(fill(str(spec.get("path") or "{path}"), row))
        if data is None:
            continue
        windows = cast("list[float]", spec.get("windows_m") or [600, 250, 100])
        for chip in render_chips(data, float(lon), float(lat), windows, points):
            if len(out) >= limit:
                return out
            label = fill(str(spec.get("label") or "{product}"), {**row, "window": int(chip.window_m)})
            label += f"; {chip.metres_per_px:.2f} m a chip pixel, native {chip.native_cell_m:.2f} m"
            digest = hashlib.sha256(chip.png).hexdigest()
            out.append(Attachment(sha256=digest, media_type="image/png", label=label, data=chip.png))
    return out


def _views(spec: Sequence[Mapping[str, Any]], item: Mapping[str, Any]) -> list[Attachment]:
    """Pictures the answerer fetches at answer time and does not keep: parameters only, hashed for the custom id."""
    out: list[Attachment] = []
    for v in spec:
        lon, lat = item.get(str(v.get("lon") or "lon")), item.get(str(v.get("lat") or "lat"))
        if lon is None or lat is None:
            continue
        for zoom in cast("list[float]", v.get("zooms") or [17]):
            params = {
                "source": v["source"],
                "style": v.get("style"),
                "lon": round(float(lon), 6),
                "lat": round(float(lat), 6),
                "zoom": zoom,
                "size": v.get("size") or [1024, 1024],
                "experimental": bool(v.get("experimental", False)),
            }
            digest = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
            label = f"{v['source']} view, zoom {zoom}, centred on the recorded position"
            out.append(Attachment(sha256=digest, media_type="image/png", label=label, view=params))
    return out


@executor("infer", "work_item", uses=_uses)
def work_item(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    if ctx.ai is None:
        raise FacetFailedError("work_item needs an AI adapter")
    p = ctx.params
    prompt = load_prompt(inputs[str(p["prompt"])])
    version = f"{prompt['id']}-{prompt['version']}"
    sites = {str(r["site_id"]): r for r in _rows(inputs["sites"])}
    per = str(p.get("per") or "sites")
    items = [r for r in _rows(inputs[per]) if str(r.get("site_id")) in sites and _where(r, p.get("where") or {})]
    contexts = cast("Mapping[str, Mapping[str, Any]]", p.get("context") or {})
    ctx_rows = {name: _rows(inputs[str(c["binding"])]) for name, c in contexts.items()}
    att_spec = cast("Mapping[str, Any] | None", p.get("attachments"))
    att_rows: list[dict[str, Any]] = []
    if att_spec and att_spec.get("binding"):
        table = inputs[str(att_spec["binding"])]
        att_rows = table.to_pylist() if att_spec.get("inline") else _rows(table)  # `_rows` drops bytes
    pages_from = cast("Mapping[str, Any] | None", att_spec.get("pages_from")) if att_spec else None
    page_rows = _rows(inputs[str(pages_from["binding"])]) if pages_from else []
    pts = cast("Mapping[str, Any] | None", att_spec.get("points")) if att_spec else None
    point_rows = _rows(inputs[str(pts["binding"])]) if pts else []
    view_spec = cast("list[Mapping[str, Any]]", p.get("views") or [])
    site_columns = cast("list[str] | None", p.get("site_columns"))
    group_spec = cast("Mapping[str, Any] | None", p.get("members"))
    groups = (
        members_of(inputs[str(group_spec["overrides"])], inputs[str(group_spec["registry"])], sites)
        if group_spec
        else {}
    )
    member_contexts = [str(n) for n in cast("list[Any]", (group_spec or {}).get("contexts") or [])]
    tagged = [str(n) for n in cast("list[Any]", (group_spec or {}).get("tag") or [])]
    asked: list[tuple[dict[str, Any], AiRequest]] = []
    for row in items:
        site = sites[str(row["site_id"])]
        item = {**site, **row}
        item_id = fill(str(p.get("item_id") or "site"), item)
        given: dict[str, Any] = {
            "site": {k: v for k, v in site.items() if site_columns is None or k in site_columns},
        }
        if per != "sites":
            given["item"] = {k: v for k, v in row.items() if k not in STAMP_COLUMNS}
        for name, c in contexts.items():
            got = _context_rows(c, ctx_rows[name], item)
            if not got and c.get("omit_empty"):
                continue  # an optional context (a reviewer's hints) leaves the question as it was when it has none
            given[name] = got
        group = groups.get(str(row["site_id"]), [])
        system = str(prompt["system"]).rstrip() + REASONING_NOTE
        schema = cast("Mapping[str, Any]", prompt["schema"])
        if group:  # only a site with members gains them: any other is asked exactly as before
            given["members"] = _members_given(group, member_contexts, contexts, ctx_rows, site_columns)
            system += MEMBERS_NOTE + (MEMBERS_TAG_NOTE.format(arrays=", ".join(tagged)) if tagged else "")
            schema = with_site_ids(schema, tagged)
        text = (prompt.get("preamble") or "") + json.dumps(given, sort_keys=True, ensure_ascii=False, default=str)
        attachments: list[Attachment] = []
        if att_spec and att_spec.get("kind") == "raster":
            attachments = _rasters(ctx, att_spec, item, att_rows, point_rows, group)
        elif att_spec:
            attachments = _attachments(ctx, att_spec, item, att_rows, page_rows)
        attachments += _views(view_spec, item)
        # a member's question also carries the members note: a change to it asks the members' questions again
        digest = hashlib.sha256((text + (system if group else "")).encode()).hexdigest()
        subject = f"urn:minetl:site:{str(row['site_id']).lower().removeprefix('ama-')}"
        asked.append(
            (
                {"site_id": str(row["site_id"]), "item_id": item_id},
                AiRequest(
                    subject=subject,
                    input_hash=f"{item_id}:{digest}"[:160],
                    prompt_version=version,
                    system=system,
                    input=text,
                    output_schema=with_reasoning(schema),
                    max_tokens=int(prompt.get("max_tokens") or 4096),
                    attachments=tuple(attachments),
                ),
            )
        )
    got = ctx.ai.submit([r for _, r in asked])
    if got.pending.custom_ids:
        raise FacetPendingError(f"{len(got.pending.custom_ids)} work items wanted in {got.pending.requests_path}")
    return _answers_to_rows(p, prompt, version, [(k, got.answers[r.custom_id]) for k, r in asked])


def _answers_to_rows(
    p: Mapping[str, Any], prompt: Mapping[str, Any], version: str, answered: Sequence[tuple[dict[str, Any], Any]]
) -> pa.Table:
    project = cast("Mapping[str, str]", p.get("project") or {})
    explode = p.get("explode")
    section = str(p.get("section") or prompt["id"])
    cols: dict[str, list[Any]] = {c: [] for c in (*BASE_COLUMNS, *project, "model", "adapter")}
    for key, answer in answered:
        parts: list[tuple[str, Any]]
        if explode:
            elements = cast("list[Mapping[str, Any]]", answer.output.get(str(explode)) or [])
            field = str(p.get("item_field") or "id")
            parts = [(f"{key['item_id']}/{e.get(field)}" if key["item_id"] != "site" else str(e.get(field)), e)
                     for e in elements]  # fmt: skip
        else:
            parts = [(key["item_id"], {k: v for k, v in answer.output.items() if k != "reasoning_summary"})]
        for item_id, payload in parts:
            cols["site_id"].append(key["site_id"])
            cols["item_id"].append(item_id)
            cols["section"].append(section)
            cols["payload"].append(json.dumps(payload, sort_keys=True, ensure_ascii=False))
            cols["basis"].append(f"model:{answer.model}")
            cols["prompt_version"].append(version)
            cols["review_state"].append("proposed")
            cols["reasoning_summary"].append(list(cast("list[str]", answer.output.get("reasoning_summary") or [])))
            for col, fieldname in project.items():
                cols[col].append(cast("Mapping[str, Any]", payload).get(fieldname))
            cols["model"].append(answer.model)
            cols["adapter"].append(answer.adapter)
    return pa.Table.from_pydict(cols)
