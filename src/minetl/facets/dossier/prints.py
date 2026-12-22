"""The prints facets' executors (docs/minetl/PRINTS.md).

* `library:print_vectors`: each eligible sheet's original vectorised once. The table accumulates, keyed by the
  original's SHA-256, page and vectoriser version, so nothing is traced twice.
* `rule:print_jobs`: one row a sheet and model call of the recipe: the simplified vector and the style cards asked.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

import pyarrow as pa

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier import print_render, print_simplify, print_vectorise
from minetl.facets.dossier.print_recipe import load_recipe
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

ORIGINAL = "originals/sha256/{sha256}"
VECTOR_COLUMNS = ("source_sha256", "page", "vectoriser_version", "vector_sha256", "vector_svg", "width", "height",
                  "note")  # fmt: skip
JOB_COLUMNS = ("site_id", "sheet_id", "call", "orientation", "canvas", "source_sha256", "pages", "vector_sha256",
               "plan_svg", "title", "plan", "date", "credit", "styles", "style_version")  # fmt: skip


def _eligible(table: pa.Table) -> list[dict[str, Any]]:
    return [r for r in table.to_pylist() if r.get("eligible")]


def _vector_uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p.get("sheets") or "sites")]


@executor("library", "print_vectors", uses=_vector_uses)
def print_vectors(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    if ctx.objects is None:
        raise FacetFailedError("print_vectors reads originals: the runner gives it no object store")
    potrace = str(p.get("potrace") or "potrace")
    version = print_vectorise.VECTORISER_VERSION
    done: set[tuple[str, int]] = set()
    if ctx.prior is not None:
        rows = ctx.prior.to_pylist()
        done = {(r["source_sha256"], r["page"]) for r in rows if r["vectoriser_version"] == version}
    out: dict[str, list[Any]] = {c: [] for c in VECTOR_COLUMNS}
    for sheet in _eligible(inputs[str(p.get("sheets") or "sites")]):
        sha, page = str(sheet["source_sha256"]), int(sheet.get("page") or 1)
        if (sha, page) in done:
            continue
        done.add((sha, page))
        print_vectorise.find_potrace(potrace)  # a missing tracer fails the facet, not one sheet
        data = ctx.objects.get(str(p.get("path") or ORIGINAL).format(sha256=sha))
        if data is None:
            continue
        row: dict[str, Any] = {"source_sha256": sha, "page": page, "vectoriser_version": version}
        try:
            got = print_vectorise.vectorise(data, page, potrace=potrace)
        except FacetFailedError as exc:  # this sheet has nothing to trace: recorded with why, not tried again
            row |= {"vector_sha256": None, "vector_svg": None, "width": None, "height": None, "note": str(exc)}
        else:
            body = got.svg.encode()
            row |= {"vector_sha256": hashlib.sha256(body).hexdigest(), "vector_svg": body, "width": got.width,
                    "height": got.height, "note": None}  # fmt: skip
        for c in VECTOR_COLUMNS:
            out[c].append(row[c])
    return pa.Table.from_pydict(out)


def _job_uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p[k]) for k in ("sheets", "vectors", "recipe", "styles")]


@executor("rule", "print_jobs", uses=_job_uses)
def print_jobs(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    recipe = load_recipe(inputs[str(p["recipe"])], inputs[str(p["styles"])])
    vectors = {
        (r["source_sha256"], r["page"]): r
        for r in inputs[str(p["vectors"])].to_pylist()
        if r["vector_svg"] is not None and r["vectoriser_version"] == print_vectorise.VECTORISER_VERSION
    }
    out: dict[str, list[Any]] = {c: [] for c in JOB_COLUMNS}
    for sheet in _eligible(inputs[str(p["sheets"])]):
        page = int(sheet.get("page") or 1)
        vector = vectors.get((sheet["source_sha256"], page))
        if vector is None:
            continue
        side, canvas = print_render.orientation(vector["width"], vector["height"])
        plan_svg = print_simplify.simplify(vector["vector_svg"].decode())
        for call, styles in sorted(recipe.calls().items()):
            row = {**{c: sheet.get(c) for c in ("site_id", "sheet_id", "source_sha256", "title", "plan", "date",
                                                "credit")},
                   "call": call, "orientation": side, "canvas": list(canvas), "pages": [page],
                   "vector_sha256": vector["vector_sha256"], "plan_svg": plan_svg,
                   "styles": json.dumps(styles, sort_keys=True, ensure_ascii=False),
                   "style_version": recipe.style_version}  # fmt: skip
            for c in JOB_COLUMNS:
                out[c].append(row[c])
    return pa.Table.from_pydict(out)
