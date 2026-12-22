# ruff: noqa: E501  (the dossier's literal sections read best one key group a line)
"""`rule:site_dossier`: one JSON document per site from the dossier's section tables (schema
`catalog/minetl/schemas/site_dossier.schema.json`, `minetl.site_dossier/1`).

No model and no wording of a consumer: it gathers what the sections hold, typed by section, each with its basis and
review state, and adds the procedural sections every site can have (access and tenure from the record). A section with
nothing in it is left out. The workings section's elements are site-scene elements in metres from the recorded
position (`origin`), with `basis` per value (`recorded` or `model:<id>`), so the scene can take them by id.
Readings marked `experimental` (a picture source whose terms allow reading only) never reach this document.
With `group: {overrides, registry}`, a site whose reviewer folded other sites into its dossier (`members`,
`dossier/site_overrides`) lists the group: the lead, then each member with its name, id, distance, bearing and the
reviewer's reason. Elements, openings and marks a model derived from a member keep its `site_id`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.facets.dossier.members import Member, members_of
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext
from minetl.facets.text import plain_name
from minetl.publish.layout import blob_path

SCHEMA = "minetl.site_dossier/1"
SECTIONS = ("triage", "digest", "plans", "surface", "workings", "history", "openings")
# a poster variant's blobs: the key in the document, the column prefix in `dossier_prints`, the file and its type
BLOBS = (("preview", "webp", "image/webp"), ("print", "png", "image/png"), ("svg", "svg", "image/svg+xml"))


def _uses(p: Mapping[str, Any]) -> list[str]:
    group = cast("Mapping[str, str]", p.get("group") or {})
    return ["sites", *cast("Mapping[str, str]", p["sections"]).values(), *cast("list[str]", p.get("record") or []),
            *(str(group[k]) for k in ("overrides", "registry") if k in group)]  # fmt: skip


def _by_site(table: pa.Table) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in table.to_pylist():
        out.setdefault(str(r["site_id"]), []).append(r)
    return out


def _payload(row: Mapping[str, Any]) -> dict[str, Any]:
    return cast("dict[str, Any]", json.loads(str(row["payload"])))


def _model_basis(value: Any, basis: str) -> Any:
    """`model` in an answer is the model that wrote it: `model:<id>`."""
    if isinstance(value, dict):
        return {k: (basis if v == "model" else v) for k, v in cast("dict[str, Any]", value).items()}
    return basis if value == "model" else value


def _sheets(index: Any) -> list[dict[str, Any]]:
    """A figure's sheet index, each title naming its working once."""
    sheets = cast("list[dict[str, Any]]", json.loads(str(index)) if index else [])
    return [{**s, "title": plain_name(s["title"])} if isinstance(s.get("title"), str) else s for s in sheets]


def _workings(rows: list[dict[str, Any]], site: Mapping[str, Any]) -> dict[str, Any] | None:
    if not rows:
        return None
    row = rows[0]
    answer = _payload(row)
    basis = str(row["basis"])
    elements: list[dict[str, Any]] = []
    for e in cast("list[dict[str, Any]]", answer.get("elements") or []):
        el = {k: v for k, v in e.items() if k != "estimate" and v is not None}
        el["basis"] = _model_basis(e.get("basis") or {"position": "model"}, basis)
        if isinstance(el.get("name"), str):
            el["name"] = plain_name(el["name"])
        if e.get("estimate"):
            evidence = cast("list[dict[str, Any]]", el.get("evidence") or [])
            el["evidence"] = [*evidence, {"note": f"estimate: {e['estimate']}"}]
        elements.append(el)
    return {
        "type": "workings",
        "title": "Workings in three dimensions",
        "basis": basis,
        "review_state": row["review_state"],
        "origin": {"lon": site.get("lon"), "lat": site.get("lat"), "basis": "recorded"},
        "summary": answer.get("summary"),
        "lode": answer.get("lode"),
        "elements": elements,
        "conflicts": answer.get("conflicts") or [],
        "unplaced": [
            {**u, "basis": _model_basis(u.get("basis") or {}, basis)}
            for u in cast("list[dict[str, Any]]", answer.get("unplaced") or [])
        ],
    }


def _reasoning(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The working note of a model-read section: the steps of its answers (deduplicated, in order), with the prompt
    version and model."""
    steps: list[str] = []
    for r in rows:
        for step in cast("list[str]", r.get("reasoning_summary") or []):
            if step not in steps:
                steps.append(step)
    if not rows:
        return None
    first = _lead(rows)
    return {"steps": steps, "basis": first["basis"], "prompt_version": first.get("prompt_version")}


def _lead(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The row that speaks for a section: its first model reading (a reviewer's decided rows come first in a table
    but do not make the section a reviewer's), else its first row."""
    return next((r for r in rows if str(r.get("basis") or "").startswith("model:")), rows[0])


def _section(kind: str, title: str, rows: list[dict[str, Any]], **body: Any) -> dict[str, Any]:
    first = _lead(rows)
    return {"type": kind, "title": title, "basis": first["basis"], "review_state": first["review_state"],
            "reasoning": _reasoning(rows), **body}  # fmt: skip


def _blob(row: Mapping[str, Any], name: str, ext: str, media_type: str) -> dict[str, Any]:
    sha = str(row[f"{name}_sha256"])
    size = {k: row[f"{name}_{k}"] for k in ("w", "h") if f"{name}_{k}" in row}
    return {"sha256": sha, "path": blob_path(sha, ext), "media_type": media_type, **size}


def _posters(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One item a sheet from its `dossier_prints` rows (one a variant): best sheet first, variants by `order`."""
    sheets: dict[str, list[dict[str, Any]]] = {}
    for r in sorted(rows, key=lambda r: (int(r["order"]), str(r["variant"]))):
        sheets.setdefault(str(r["sheet_id"]), []).append(r)
    items: list[dict[str, Any]] = []
    for sheet_id, variants in sheets.items():
        first = variants[0]
        items.append({
            "sheet_id": sheet_id,
            **{k: first[k] for k in ("title", "plan", "date", "credit", "licence", "poster_score", "poster_reason", "style_version",
                                     "print_size", "print_dpi", "orientation")},
            "variants": [{"key": v["variant"], "label": v["label"], "kind": v["variant_kind"], "order": v["order"],
                          "heat": v["heat"], "palette": json.loads(str(v["palette"])),
                          **{name: _blob(v, name, ext, media_type) for name, ext, media_type in BLOBS}}
                         for v in variants],
        })  # fmt: skip
    return sorted(items, key=lambda x: (-float(x["poster_score"]), str(x["sheet_id"])))


def _year(value: Any) -> int | None:
    text = str(value or "")
    return int(text[:4]) if text[:4].isdigit() else None


@executor("rule", "site_dossier", uses=_uses)
def site_dossier(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    names = cast("Mapping[str, str]", p["sections"])
    tables = {k: _by_site(inputs[v]) for k, v in names.items()}
    record = {name: _by_site_key(inputs[name]) for name in cast("list[str]", p.get("record") or []) if name in inputs}
    notice = str(p.get("notice") or "")
    gspec = cast("Mapping[str, str]", p.get("group") or {})
    leads = {str(r["site_id"]): r for r in inputs["sites"].to_pylist()}
    groups = members_of(inputs[gspec["overrides"]], inputs[gspec["registry"]], leads) if gspec else {}
    out: dict[str, list[Any]] = {"site_id": [], "schema": [], "sections": [], "document": []}
    for site in inputs["sites"].to_pylist():
        sid = str(site["site_id"])

        def get(k: str, sid: str = sid) -> list[dict[str, Any]]:
            return tables.get(k, {}).get(sid, [])

        candidates = {str(r["document_id"]): r for r in get("candidates")}
        fetched = get("fetched")
        figures = get("figures")
        digests = get("digest")
        facts_by_doc = {str(r["item_id"]): len(_payload(r).get("facts") or []) for r in digests}
        digest_doc = {str(r["item_id"]): cast("dict[str, Any]", _payload(r).get("document") or {}) for r in digests}
        sections: list[dict[str, Any]] = []
        method: list[str] = []
        triage = get("triage")
        if candidates or triage:
            decided = {str(r["item_id"]): _payload(r) for r in triage}
            items: list[dict[str, Any]] = []
            for doc_id in sorted(set(candidates) | set(decided)):
                c, a, d = candidates.get(doc_id, {}), decided.get(doc_id, {}), digest_doc.get(doc_id, {})
                pages = sum(int(f.get("pages") or 0) for f in fetched if f["document_urn"] == doc_id)
                items.append({
                    "document_id": doc_id, "record_id": c.get("record_id"), "title": d.get("title") or c.get("title"),
                    "year": _year(d.get("date")) or _year(c.get("date")), "authors": d.get("authors") or [],
                    "organisation": d.get("organisation"), "kind": c.get("record_kind"), "url": c.get("url"),
                    "in_catalogue": c.get("in_catalogue"), "n_files": c.get("n_files"), "pages_fetched": pages or None,
                    "link": {"method": c.get("link_method"), "level": c.get("link_level")},
                    "kept": bool(a.get("keep")), "score": a.get("score"), "reason": a.get("reason"),
                    "expects": a.get("expects") or [], "facts": facts_by_doc.get(doc_id, 0),
                })  # fmt: skip
            items.sort(key=lambda x: (not x["kept"], -float(x["score"] or 0), str(x["document_id"])))
            body = {"items": items}
            sec: dict[str, Any] = _section("documents", "Documents", triage, **body) if triage else {
                "type": "documents", "title": "Documents", "basis": "rule:document_candidates", **body}  # fmt: skip
            sec["rules"] = ["rule:document_candidates"]
            sections.append(sec)
            kept = sum(1 for i in items if i["kept"])
            method.append(f"{len(items)} documents linked to the site by the state record's own references "
                          f"(rule:document_candidates); {kept} kept for reading after triage of their titles, notes "
                          "and file lists, each with a score and reason.")  # fmt: skip
        if fetched:
            method.append(f"{len(fetched)} files fetched from the publishers ({sum(int(f.get('pages') or 0) for f in fetched)}"
                          " pages); first pages surveyed to choose what to read and which pages are plans.")  # fmt: skip
        if digests:
            items = [{"document_id": r["item_id"], **_payload(r), "basis": r["basis"]} for r in digests]
            sections.append(_section("digests", "What the documents say", digests, items=items))
            method.append(f"{len(digests)} documents read; {sum(facts_by_doc.values())} facts recorded, each with its "
                          "page and a short quotation.")  # fmt: skip
        sheets = [f for f in figures if f.get("kind") == "plan_sheets" and f.get("destination") == "public"]
        figures = [f for f in figures if f.get("kind") != "plan_sheets"]
        if sheets:
            sections.append({"type": "sheets", "title": "Plans and sections", "basis": "rule:plan_sheet",
                             "rules": ["rule:plan_sheet"], "items": [
                                 {"figure_urn": f["figure_urn"], "sha256": f["sha256"], "media_type": "image/svg+xml",
                                  "path": str(f.get("store") or "").split(":", 1)[-1] or None,
                                  "caption": f.get("caption"), "licence": f.get("licence"),
                                  "attribution": f.get("attribution"),
                                  "sheets": _sheets(f.get("sheets"))}
                                 for f in sheets]})  # fmt: skip
            method.append("Plans and sections drawn from the placed workings as unstyled, labelled print sheets: one plan "
                          "of all workings, one for each level, a long section and a cross section.")  # fmt: skip
        prints = get("prints")
        if prints:
            posters = _posters(prints)
            sections.append({"type": "posters", "title": "Posters", "basis": "rule:plan_prints",
                             "rules": ["rule:plan_prints"], "items": posters})  # fmt: skip
            method.append(f"{len(posters)} plan sheets redrawn from their original scans as wall posters, each with "
                          "its source credit and licence.")  # fmt: skip
        if figures:
            items = [{k: f.get(k) for k in ("figure_urn", "sha256", "kind", "caption", "document_urn", "file_urn", "page",
                      "plan_ids", "scale", "source_id", "licence", "attribution", "width", "height",
                      "thumb_sha256", "display_sha256")}
                     | ({"markup": json.loads(str(f["markup"]))} if f.get("markup") else {})
                     | {"path": str(f.get("store") or "").split(":", 1)[-1] or None}
                     for f in figures if f.get("destination") == "public"]  # fmt: skip
            if items:
                sections.append({"type": "figures", "title": "Figures", "basis": "rule:figures",
                                 "rules": ["rule:figures"], "items": items})  # fmt: skip
                method.append(f"{len(items)} figures cut from their pages or drawn from open imagery, each with its "
                              "source, page and licence.")  # fmt: skip
        plans = get("plans")
        if plans:
            fig_of: dict[str, Any] = {
                cast("str", pid): f["figure_urn"] for f in figures for pid in cast("list[Any]", f.get("plan_ids") or [])
            }
            items = [{"item_id": r["item_id"], **_payload(r), "basis": r["basis"],
                      "figure_urn": fig_of.get(str(_payload(r).get("id")))} for r in plans]  # fmt: skip
            sections.append(_section("plans", "Plans and sections digitised", plans, items=items))
            n = sum(len(cast("list[Any]", i.get("elements") or [])) for i in items)
            method.append(f"{len(plans)} plans and sections digitised into {n} traced workings in their own frames.")
        surface = [r for r in get("surface") if '"experimental": true' not in str(r["payload"])]
        if surface:
            a = _payload(surface[0])
            origin = {"lon": site.get("lon"), "lat": site.get("lat")}
            sections.append(_section("surface", "Ground features from open imagery and LiDAR", surface,
                                     origin=origin, **a))  # fmt: skip
            method.append(f"{len(a.get('annotations') or [])} ground features marked on open aerial photographs and "
                          "LiDAR terrain at three window sizes.")  # fmt: skip
        workings = _workings(get("workings"), site)
        if workings:
            workings["reasoning"] = _reasoning(get("workings"))
            sections.append(workings)
            method.append(f"{len(workings['elements'])} workings placed in three dimensions and "
                          f"{len(workings['unplaced'])} itemised apart where they could not be placed; "
                          f"{len(workings['conflicts'])} conflicts between sources settled with reasons.")  # fmt: skip
        history = get("history")
        if history:
            sections.append(_section("history", "History", history, **_payload(history[0])))
            method.append(
                "History written from the cited facts and the record only, every sentence carrying its sources."
            )
        openings = get("openings")
        if openings:
            body = _payload(openings[0])
            sections.append(_section("openings", "Recorded openings", openings, notice=notice, **body))
            method.append(f"{len(body.get('portals') or [])} openings itemised as the documents, the ground reading "
                          "and the record give them, each with its last recorded state and its sources.")  # fmt: skip
        access = _access(site, {k: v.get(str(site.get("site_key")), []) for k, v in record.items()})
        if access:
            sections.append({"type": "access", "title": "Tenure and access", "basis": "recorded",
                             "rules": ["recorded: registry/sites", "recorded: au_qld_minocc_db tenure"], "facts": access})  # fmt: skip
        hazards = [
            {**f, "document_id": d["item_id"], "basis": d["basis"]}
            for d in digests
            for f in cast("list[dict[str, Any]]", _payload(d).get("facts") or [])
            if f.get("kind") in ("hazard", "condition", "water")
        ]
        if hazards:
            sections.append({"type": "hazards", "title": "Hazards and condition", "basis": digests[0]["basis"],
                             "review_state": "proposed", "notice": notice, "facts": hazards})  # fmt: skip
        if not sections:
            continue
        doc = {"schema": SCHEMA, "site_id": sid, "name": site.get("name"), "sections": sections,
               "method": {"steps": method, "rules": ["rule:document_candidates", "rule:figures", "rule:site_dossier"]}}  # fmt: skip
        if groups.get(sid):
            doc["group"] = _group(site, groups[sid])
            method.append(f"{len(groups[sid])} other recorded sites read with this one as a group, as a reviewer "
                          "listed them; what rests on a member's record carries its site id.")  # fmt: skip
        out["site_id"].append(sid)
        out["schema"].append(SCHEMA)
        out["sections"].append([s["type"] for s in sections])
        out["document"].append(json.dumps(doc, sort_keys=True, ensure_ascii=False))
    return pa.Table.from_pydict(out)


def _group(site: Mapping[str, Any], members: list[Member]) -> list[dict[str, Any]]:
    """The group of a dossier: the lead, then each member with where it lies from the lead and why it is here."""
    lead = {"site_id": str(site["site_id"]), "name": site.get("name"), "role": "lead"}
    return [lead, *({"site_id": m.site_id, "name": m.name, "role": "member", "distance_m": m.distance_m,
                     "bearing_deg": m.bearing_deg, "reason": m.reason} for m in members)]  # fmt: skip


def _by_site_key(table: pa.Table) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in table.to_pylist():
        key = r.get("SITE_NO")
        if key is not None:
            k = int(key) if isinstance(key, float) else key
            out.setdefault(str(k), []).append({c: v for c, v in r.items() if not isinstance(v, bytes)})
    return out


def _access(site: Mapping[str, Any], record: Mapping[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Procedural facts any site has: status, position accuracy, locality, tenure rows of the record."""
    facts: list[dict[str, Any]] = []
    fields = (("Status", "status"), ("Locality", "locality"), ("Position accurate to (m)", "coord_accuracy_m"))
    for label, col in fields:
        if site.get(col) not in (None, ""):
            facts.append({"label": label, "value": site[col], "basis": "recorded", "source": "registry/sites"})
    for row in record.get("tenure", []):
        text = ", ".join(f"{k}: {v}" for k, v in row.items() if k != "SITE_NO" and v not in (None, ""))
        if text:
            facts.append({"label": "Tenure (record)", "value": text, "basis": "recorded", "source": "au_qld_minocc_db"})
    return facts
