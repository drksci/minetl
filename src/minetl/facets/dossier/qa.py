# ruff: noqa: E501  (a gate row and its wording read best one a line)
"""`rule:dossier_qa`: the gates a site's dossier passes before it is published, computed from its tables.

The checks an operator made by hand, as rules over what the dossier wrote. Each gate gives `pass`, `warn` or `hold`
by thresholds in the template (`qa:` in `catalog/minetl/dossier.yaml`), which a site's file may override gate by gate
(`qa:` in `catalog/dossier/sites/<site id>.yaml`). A row at `warn` or `hold` says in `needs` exactly what would clear
it. `dossier.build` publishes no site with a gate at `hold` (stages `scene` and `publish`); the run report prints every
row that is not `pass`.

Gates (one row a subject):

* `placement_rms_m` (a placed plan): the least-squares fit's RMS in metres (`dossier/plan_placement`).
* `plan_ties` (a plan): how many ties it rests on; 0 or 1 is a warning by default.
* `plan_held` (a held plan): always `pass`, with the reviewer's reason, so the report says what was held.
* `unplaced_share` (the site): digitised elements not placed, held plans aside.
* `drawn_once` (an element or a pair): no two elements share an id; no two of one kind, name and level lie within
  `within_m` of each other in 3D, or within `stacked_within_m` across but at different heights (a copy stacked in
  another frame).
* `sections` (a section type): every section the template requires is present and none is empty.
* `safety` (a passage): published text never says or implies a working is accessible, open to entry, safe or
  explorable, and gives no directions. Fixed notices (`notice`) are the dossier's own wording and are not read; the
  private access assessment is never in the dossier, so it is never read here either.
* `note` (a reviewer's note): `pass`, shown in the report.

The `blobs` gate (every pushed figure answers 200) is checked after the push by `minetl dossier run`, not here.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, cast

import pyarrow as pa
import yaml

from minetl.facets.dossier.overrides import by_site
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

COLUMNS = ("site_id", "gate", "subject", "value", "level", "detail", "needs")
LEVELS = ("pass", "warn", "hold")
NEGATION = re.compile(r"\b(not|never|no|nor|cannot|can't|isn't|aren't|wasn't|weren't|without)\b[^.;:]{0,24}$", re.I)
SECTION_CONTENT_SKIP = frozenset({"type", "title", "basis", "review_state", "reasoning", "rules", "notice", "origin"})


def _uses(p: Mapping[str, Any]) -> list[str]:
    return ["sites", *(str(p[k]) for k in ("placement", "workings", "dossier", "overrides", "template"))]


def grade(value: float, cfg: Mapping[str, Any]) -> str:
    """`hold` or `warn` when `value` is over `hold`/`warn` or under `hold_below`/`warn_below`; else `pass`."""
    if ("hold" in cfg and value > float(cfg["hold"])) or ("hold_below" in cfg and value < float(cfg["hold_below"])):
        return "hold"
    if ("warn" in cfg and value > float(cfg["warn"])) or ("warn_below" in cfg and value < float(cfg["warn_below"])):
        return "warn"
    return "pass"


def worst(levels: Sequence[str]) -> str:
    return max(levels, key=LEVELS.index) if levels else "pass"


def thresholds(template: Mapping[str, Any], site: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The template's `qa:` with a site's own gate keys over it."""
    base = cast("Mapping[str, Mapping[str, Any]]", template.get("qa") or {})
    return {g: {**dict(base.get(g) or {}), **dict(site.get(g) or {})} for g in {*base, *site}}


def _row(site_id: str, gate: str, subject: str, value: float | None, level: str, detail: str, needs: str = "") -> dict[str, Any]:  # fmt: skip
    return {"site_id": site_id, "gate": gate, "subject": subject, "value": value, "level": level, "detail": detail,
            "needs": needs if level != "pass" else ""}  # fmt: skip


# -- plans ------------------------------------------------------------------------------------------------------------


def plan_gates(site_id: str, rows: Sequence[Mapping[str, Any]], qa: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:  # fmt: skip
    """Per plan: its fit and its ties; per site: the unplaced share. From `dossier/plan_placement` rows."""
    out: list[dict[str, Any]] = []
    plans: dict[str, list[Mapping[str, Any]]] = {}
    for r in rows:
        plans.setdefault(str(r["plan_id"]), []).append(r)
    counted = unplaced = 0
    for pid, els in sorted(plans.items()):
        if any(e.get("method") == "held" for e in els):
            reason = str(els[0].get("reason") or "").removeprefix("held: ")
            out.append(_row(site_id, "plan_held", pid, float(len(els)), "pass", f"held by a reviewer: {reason}"))
            continue
        counted += len(els)
        unplaced += sum(1 for e in els if not e.get("placed"))
        placed = any(e.get("placed") for e in els)
        ties = max(int(e.get("n_ties") or 0) for e in els)
        cfg = qa.get("plan_ties") or {}
        level = grade(float(ties), cfg)
        why = (
            f"placed by {els[0].get('method')}" if placed else f"not placed: {els[0].get('reason') or 'no usable tie'}"
        )
        out.append(_row(site_id, "plan_ties", pid, float(ties), level, f"{ties} tie(s), {why}",
                        f"plan {pid}: a second ground tie (a `ties:` hint or a `ground_marks:` entry in "
                        f"catalog/dossier/sites/{site_id}.yaml), or hold the plan there"))  # fmt: skip
        rms = next((float(e["rms_m"]) for e in els if e.get("rms_m") is not None), None)
        if placed and rms is not None:
            level = grade(rms, qa.get("placement_rms_m") or {})
            out.append(_row(site_id, "placement_rms_m", pid, rms, level, f"fit RMS {rms:.1f} m over {ties} ties",
                            f"plan {pid}: its fit is {rms:.1f} m out; check the ties it names, or hold the plan in "
                            f"catalog/dossier/sites/{site_id}.yaml"))  # fmt: skip
    if counted:
        share = unplaced / counted
        level = grade(share, qa.get("unplaced_share") or {})
        out.append(_row(site_id, "unplaced_share", "site", round(share, 3), level,
                        f"{unplaced} of {counted} digitised elements not placed",
                        "ties for the unplaced plans (see plan_ties), or hold the plans that cannot be tied"))  # fmt: skip
    return out


# -- workings drawn once ----------------------------------------------------------------------------------------------


def _position(e: Mapping[str, Any]) -> tuple[float, float, float] | None:
    if e.get("x") is not None and e.get("y") is not None:
        return float(e["x"]), float(e["y"]), float(e.get("z") or 0.0)
    path = cast("list[list[float]]", e.get("path") or [])
    if path and len(path[0]) >= 2:
        return float(path[0][0]), float(path[0][1]), float(path[0][2]) if len(path[0]) > 2 else 0.0
    return None


def drawn_once(site_id: str, elements: Sequence[Mapping[str, Any]], cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    """No element drawn twice: unique ids, and no two of one kind, name and level near each other (`within_m` in 3D,
    or `stacked_within_m` across at different heights)."""
    level = str(cfg.get("level") or "hold")
    near, across = float(cfg.get("within_m") or 1.0), float(cfg.get("stacked_within_m") or 0.0)
    out: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for e in elements:
        seen[str(e.get("id"))] = seen.get(str(e.get("id")), 0) + 1
    for eid, n in sorted(seen.items()):
        if n > 1:
            out.append(_row(site_id, "drawn_once", eid, float(n), level, f"element id {eid} appears {n} times",
                            f"element {eid}: one element per id; answer the synthesis again or reject the copy"))  # fmt: skip
    placed = [(e, p) for e in elements if (p := _position(e)) is not None and e.get("name")]
    for i, (a, pa_) in enumerate(placed):
        for b, pb in placed[i + 1 :]:
            if (a.get("kind"), str(a.get("name")).lower(), a.get("level")) != (b.get("kind"), str(b.get("name")).lower(), b.get("level")):  # fmt: skip
                continue
            d3, dxy, dz = math.dist(pa_, pb), math.dist(pa_[:2], pb[:2]), abs(pa_[2] - pb[2])
            if d3 <= near or (across and dxy <= across and dz > near):
                what = (
                    "on top of each other" if d3 <= near else f"{dxy:.1f} m apart across and {dz:.1f} m apart in height"
                )
                pair = f"{a.get('id')}|{b.get('id')}"
                out.append(_row(site_id, "drawn_once", pair, round(d3, 2), level,
                                f"{a.get('kind')} {a.get('name')!r} drawn twice: {a.get('id')} and {b.get('id')}, {what}",
                                f"elements {a.get('id')} and {b.get('id')}: one working drawn twice; keep one"))  # fmt: skip
    if not out:
        out.append(
            _row(site_id, "drawn_once", "site", float(len(elements)), "pass", f"{len(elements)} elements, each once")
        )
    return out


# -- sections and wording ---------------------------------------------------------------------------------------------


def _empty(value: Any) -> bool:
    if value is None or value == "" or value == [] or value == {}:
        return True
    if isinstance(value, dict):
        return all(_empty(v) for v in cast("dict[str, Any]", value).values())
    return False


def section_gates(site_id: str, doc: Mapping[str, Any] | None, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    level = str(cfg.get("level") or "warn")
    if doc is None:
        return [_row(site_id, "sections", "dossier", 0.0, "hold", "no dossier document was assembled",
                     "the dossier's earlier stages (the request report says which is held)")]  # fmt: skip
    sections = cast("list[dict[str, Any]]", doc.get("sections") or [])
    present = {str(s.get("type")) for s in sections}
    out: list[dict[str, Any]] = []
    for kind in cast("list[str]", cfg.get("required") or []):
        if kind not in present:
            out.append(_row(site_id, "sections", kind, 0.0, level, f"no {kind} section",
                            f"section {kind}: its stage's readings (or a reviewer's note why the site has none)"))  # fmt: skip
    for s in sections:
        body = {k: v for k, v in s.items() if k not in SECTION_CONTENT_SKIP}
        if _empty(body):
            out.append(_row(site_id, "sections", str(s.get("type")), 0.0, level, f"the {s.get('type')} section is empty",
                            f"section {s.get('type')}: content, or leave it out"))  # fmt: skip
    if not out:
        out.append(
            _row(site_id, "sections", "site", float(len(sections)), "pass", f"{len(sections)} sections, none empty")
        )
    return out


def _texts(value: Any, path: str) -> Iterator[tuple[str, str]]:
    """Every string in a section with its path, fixed notices left out."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for k, v in cast("dict[str, Any]", value).items():
            if k != "notice":
                yield from _texts(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(cast("list[Any]", value)):
            yield from _texts(v, f"{path}[{i}]")


def safety_gates(site_id: str, doc: Mapping[str, Any] | None, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Published wording that says or implies a working may be entered, or gives directions. A match preceded by a
    negation (`not safe to enter`) is the opposite claim and passes."""
    patterns = [(str(p["id"]), re.compile(str(p["regex"]), re.I), str(p.get("level") or cfg.get("level") or "hold"))
                for p in cast("list[Mapping[str, Any]]", cfg.get("patterns") or [])]  # fmt: skip
    out: list[dict[str, Any]] = []
    for s in cast("list[dict[str, Any]]", (doc or {}).get("sections") or []):
        for path, text in _texts(s, str(s.get("type"))):
            for pid, rx, level in patterns:
                for m in rx.finditer(text):
                    if NEGATION.search(text[max(0, m.start() - 40) : m.start()]):
                        continue
                    snippet = text[max(0, m.start() - 50) : m.end() + 50].replace("\n", " ")
                    out.append(_row(site_id, "safety", f"{path}#{pid}@{m.start()}", None, level,
                                    f"{pid}: …{snippet}…",
                                    f"{path}: reword or reject this reading; published text never says a working may be "
                                    "entered and gives no directions"))  # fmt: skip
    if not out:
        out.append(_row(site_id, "safety", "site", 0.0, "pass", "no wording of access, entry, safety or directions"))
    return out


# -- the executor -----------------------------------------------------------------------------------------------------


@executor("rule", "dossier_qa", uses=_uses)
def dossier_qa(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    texts = inputs[str(p["template"])]["text"].to_pylist()
    template = cast("dict[str, Any]", yaml.safe_load(str(texts[0]))) if len(texts) == 1 else {}
    placement: dict[str, list[dict[str, Any]]] = {}
    for r in inputs[str(p["placement"])].to_pylist():
        placement.setdefault(str(r["site_id"]), []).append(r)
    workings = {str(r["site_id"]): cast("dict[str, Any]", json.loads(str(r["payload"])))
                for r in inputs[str(p["workings"])].to_pylist()}  # fmt: skip
    docs = {str(r["site_id"]): cast("dict[str, Any]", json.loads(str(r["document"])))
            for r in inputs[str(p["dossier"])].to_pylist()}  # fmt: skip
    overrides = by_site(inputs[str(p["overrides"])])
    rows: list[dict[str, Any]] = []
    for site in inputs["sites"].to_pylist():
        sid = str(site["site_id"])
        o = overrides.get(sid)
        qa = thresholds(template, o.qa if o else {})
        rows += plan_gates(sid, placement.get(sid, []), qa)
        rows += drawn_once(sid, cast("list[dict[str, Any]]", workings.get(sid, {}).get("elements") or []),
                           qa.get("drawn_once") or {})  # fmt: skip
        rows += section_gates(sid, docs.get(sid), qa.get("sections") or {})
        rows += safety_gates(sid, docs.get(sid), qa.get("safety") or {})
        for i, note in enumerate(o.notes if o else [], 1):
            rows.append(_row(sid, "note", f"note-{i}", None, "pass", note))
    types = {"value": pa.float64()}
    return pa.Table.from_pydict(
        {c: [r[c] for r in rows] for c in COLUMNS}, schema=pa.schema([(c, types.get(c, pa.string())) for c in COLUMNS])
    )


def held_sites(table: pa.Table | None) -> dict[str, list[str]]:
    """The sites a `dossier/qa` table holds, each with what it needs."""
    out: dict[str, list[str]] = {}
    for r in [] if table is None else table.to_pylist():
        if r.get("level") == "hold":
            out.setdefault(str(r["site_id"]), []).append(str(r.get("needs") or r.get("detail") or r.get("gate")))
    return out
