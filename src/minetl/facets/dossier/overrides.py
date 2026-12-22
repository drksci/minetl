"""`rule:site_overrides`: what a reviewer knows about a site, read from `catalog/dossier/sites/<site id>.yaml`.

The one interface for site-specific input to the dossier (PLATFORM 3.13): a site's file is data, validated against
`catalog/minetl/schemas/site_overrides.schema.json`, and becomes rows of one table that the dossier's stages bind as an
ordinary input. A site with no file has no rows and runs on the template's defaults; no site id appears in code.

One row an entry, `kind` one of:

* `include`, `exclude`: a document URN (`ref`) the triage must keep or leave out, with the reviewer's `reason`
  (`dossier/document_candidates`, `dossier/document_triage`);
* `hold`: a plan id, item id or document URN whose plans are not placed (`dossier/plan_placement`);
* `tie`: a tie hint for a plan (`value`: plan, point, to, note), added to the plan's own ties;
* `ground_mark`: a ground mark a reviewer supplies (`value`: id, class, x_m, y_m, note), a tie target like a mark read
  from imagery;
* `member`: another site (`ref`) folded into this site's dossier as one group; its linked documents become this
  site's candidates at link level `group` (`dossier/document_candidates`), and its record and recorded openings reach
  every stage (`facets/dossier/members.py`);
* `alias`, `note`: other names of the site, and the reviewer's notes (the QA report shows them);
* `qa`: one gate's thresholds for this site (`ref` the gate, `value` its keys), merged over the template's.

`helpers` below read the table back for the executors that apply it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, cast

import jsonschema
import pyarrow as pa
import yaml

from minetl.core.errors import FacetFailedError
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

COLUMNS = ("site_id", "kind", "ref", "value", "reason")
KINDS = ("include", "exclude", "hold", "tie", "ground_mark", "member", "alias", "note", "qa")


def _uses(p: Mapping[str, Any]) -> list[str]:
    return ["sites", str(p.get("files") or "files"), str(p.get("schema") or "schema")]


def _rows(site_id: str, body: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def add(kind: str, ref: str, value: Any, reason: str | None) -> None:
        out.append({"site_id": site_id, "kind": kind, "ref": ref,
                    "value": json.dumps(value, sort_keys=True, ensure_ascii=False), "reason": reason})  # fmt: skip

    docs = cast("Mapping[str, Any]", body.get("documents") or {})
    for kind in ("include", "exclude"):
        for d in cast("list[Mapping[str, Any]]", docs.get(kind) or []):
            add(kind, str(d["urn"]), {"urn": d["urn"]}, d.get("reason"))
    for h in cast("list[Mapping[str, Any]]", cast("Mapping[str, Any]", body.get("plans") or {}).get("hold") or []):
        add("hold", str(h["ref"]), {"ref": h["ref"]}, str(h["reason"]))
    for t in cast("list[Mapping[str, Any]]", body.get("ties") or []):
        add("tie", f"{t['plan']} -> {t['to']}", dict(t), t.get("note"))
    for m in cast("list[Mapping[str, Any]]", body.get("ground_marks") or []):
        add("ground_mark", str(m["id"]), dict(m), m.get("note"))
    for m in cast("list[Mapping[str, Any]]", body.get("members") or []):
        add("member", str(m["site_id"]), {"site_id": m["site_id"]}, str(m["reason"]))
    for a in cast("list[str]", body.get("aliases") or []):
        add("alias", a, a, None)
    for i, n in enumerate(cast("list[str]", body.get("notes") or []), 1):
        add("note", f"note-{i}", n, n)
    for gate, keys in cast("Mapping[str, Any]", body.get("qa") or {}).items():
        add("qa", str(gate), keys, None)
    return out


@executor("rule", "site_overrides", uses=_uses)
def site_overrides(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    sites = {str(s) for s in inputs["sites"]["site_id"].to_pylist()}
    schemas = inputs[str(p.get("schema") or "schema")]["text"].to_pylist()
    if len(schemas) != 1:
        raise FacetFailedError(f"the overrides schema binding must be exactly one file, got {len(schemas)}")
    schema = cast("dict[str, Any]", json.loads(str(schemas[0])))
    files = inputs[str(p.get("files") or "files")].to_pylist()
    out: dict[str, list[Any]] = {c: [] for c in COLUMNS}
    for f in sorted(files, key=lambda r: str(r["file"])):
        site_id = str(f["file"]).rsplit(".", 1)[0]
        body: object = cast("object", yaml.safe_load(str(f["text"]))) or {}
        try:
            jsonschema.validate(body, schema)
        except jsonschema.ValidationError as exc:
            where = "/".join(str(x) for x in exc.absolute_path) or "(top)"
            raise FacetFailedError(f"catalog/dossier/sites/{f['file']}: {where}: {exc.message}") from None
        if site_id not in sites:
            continue
        for row in _rows(site_id, cast("Mapping[str, Any]", body)):
            for c in COLUMNS:
                out[c].append(row[c])
    return pa.Table.from_pydict(out, schema=pa.schema([(c, pa.string()) for c in COLUMNS]))


# -- reading the table back -------------------------------------------------------------------------------------------


@dataclass
class SiteOverrides:
    """One site's overrides, as the executors that apply them read them."""

    include: dict[str, str | None] = field(default_factory=lambda: {})  # document urn -> reason
    exclude: dict[str, str | None] = field(default_factory=lambda: {})
    hold: dict[str, str] = field(default_factory=lambda: {})  # plan id, item id or document/file urn -> reason
    ties: list[dict[str, Any]] = field(default_factory=lambda: [])
    marks: list[dict[str, Any]] = field(default_factory=lambda: [])
    members: dict[str, str] = field(default_factory=lambda: {})  # member site id -> reason
    notes: list[str] = field(default_factory=lambda: [])
    qa: dict[str, dict[str, Any]] = field(default_factory=lambda: {})

    def held(self, plan_id: str, item_id: str | None) -> str | None:
        """The reviewer's reason when a plan is held: by its id, its item id, or a URN its item id starts with."""
        item = str(item_id or "")
        for ref, reason in self.hold.items():
            if ref in (plan_id, item) or (ref.startswith("urn:") and item.startswith(ref.rstrip("/") + "/")):
                return reason
        return None


def by_site(table: pa.Table | None) -> dict[str, SiteOverrides]:
    out: dict[str, SiteOverrides] = {}
    for r in [] if table is None else table.to_pylist():
        o = out.setdefault(str(r["site_id"]), SiteOverrides())
        kind, ref, reason = str(r["kind"]), str(r["ref"]), r.get("reason")
        value = json.loads(str(r["value"]))
        if kind == "include":
            o.include[ref] = reason
        elif kind == "exclude":
            o.exclude[ref] = reason
        elif kind == "hold":
            o.hold[ref] = str(reason or "held by a reviewer")
        elif kind == "tie":
            o.ties.append(cast("dict[str, Any]", value))
        elif kind == "ground_mark":
            o.marks.append(cast("dict[str, Any]", value))
        elif kind == "member":
            o.members[ref] = str(reason or "a reviewer's group")
        elif kind == "note":
            o.notes.append(str(value))
        elif kind == "qa":
            o.qa[ref] = cast("dict[str, Any]", value)
    return out


# -- the triage's decided rows ----------------------------------------------------------------------------------------

TRIAGE_COLUMNS = ("site_id", "item_id", "section", "payload", "basis", "prompt_version", "review_state",
                  "reasoning_summary", "kept", "score", "wanted_files")  # fmt: skip
REVIEWER = "reviewer"


def _triage_uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p.get("candidates") or "candidates")]


@executor("rule", "triage_overrides", uses=_triage_uses)
def triage_overrides(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    """The triage of the documents a reviewer decided (`override` on `dossier/document_candidates`): kept with its first
    `max_files` files of the `formats` that have pages (not a docx extract, a json or a zip), or left out, with the
    reviewer's reason. These rows come before the model's, so they win."""
    p = ctx.params
    limit = int(p.get("max_files") or 8)
    formats = {str(x).lower() for x in cast("list[str]", p.get("formats") or [])}  # files with pages to read only
    out: dict[str, list[Any]] = {c: [] for c in TRIAGE_COLUMNS}
    for r in inputs[str(p.get("candidates") or "candidates")].to_pylist():
        kind = r.get("override")
        if kind not in ("include", "exclude"):
            continue
        keep = kind == "include"
        listed = [str(f).split(" | ") for f in cast("list[str]", r.get("files") or [])]  # urn | name | format | size
        paged = [f[0] for f in listed if not formats or (len(f) > 2 and f[2].lower() in formats)]
        files = paged[:limit] if keep else []
        reason = f"a reviewer {kind}s it: {r.get('override_reason') or 'no reason given'}"
        payload = {"document_id": r["document_id"], "keep": keep, "score": 1.0 if keep else 0.0,
                   "reason": reason[:300], "files": files}  # fmt: skip
        row = {"site_id": r["site_id"], "item_id": r["document_id"], "section": "document_triage",
               "payload": json.dumps(payload, sort_keys=True, ensure_ascii=False), "basis": REVIEWER,
               "prompt_version": None, "review_state": "agreed", "reasoning_summary": [reason],
               "kept": keep, "score": payload["score"], "wanted_files": files}  # fmt: skip
        for c in TRIAGE_COLUMNS:
            out[c].append(row[c])
    return pa.Table.from_pydict(
        out,
        schema=pa.schema([(c, pa.list_(pa.string()) if c in ("reasoning_summary", "wanted_files") else
                           pa.bool_() if c == "kept" else pa.float64() if c == "score" else pa.string())
                          for c in TRIAGE_COLUMNS]),
    )  # fmt: skip
