"""The dossier workflow: the one way site dossiers are made (`minetl dossier ...`, docs/minetl/DOSSIER-RUNBOOK.md).

Any number of sites go through one request, `dossier.build`, over the one template (`catalog/minetl/dossier.yaml`);
what differs between sites is data (`catalog/dossier/sites/<site id>.yaml`). This module drives that request:

* `run`: resolve the sites against the template's list, submit (idempotent), run the request's stages until it is
  held for model work or done, and on success push its results and figures and check they resolve. One runner a root
  (a lock), re-entrant (run again to resume). With `chunk`, the sites are split in rank order into one request
  per `chunk` sites, driven one after another, so the first can be answered while the later ones fetch.
* `items`: the run's pending work items, one folder each, grouped by kind and site, for whoever answers them.
* `answer`: every `answer.json` validated against its question's schema (`services/claude.py::conform`, the same
  function the AI port applies), the valid ones appended to `ai/responses.jsonl`, then the run resumed (unless a
  run is in progress: answers go in all the same, and the next `run` takes them up).
* `report`: stage, held items by kind and site, and the QA gates (`dossier/qa`).

Answering is not here: the `session` adapter's answers come from Claude Code sessions reading the item folders; the
`batch` adapter answers the same items through the API once a key exists.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Protocol, cast

import jsonschema
import pyarrow.parquet as pq
import yaml

from minetl.core.errors import MinetlError
from minetl.core.files import write_atomic
from minetl.core.ids import Kind, Urn, from_urn, to_urn
from minetl.core.status import Destination
from minetl.facets.dossier.qa import worst
from minetl.facets.runner import Scope, output_file
from minetl.facets.spec import load_facets
from minetl.publish.blobs import Blob
from minetl.publish.layout import result_table_file
from minetl.requests.engine import RequestEngine
from minetl.requests.model import Request, RequestSpec, State
from minetl.services.claude import SESSION_MODEL, conform, response_line
from minetl.sources.study import load_study_area

KIND = "dossier.build"
RUN_DIR = "dossier"  # under the root: the runner's lock and its state
QA_FACET = "dossier/qa"
PRINTS_TABLE = "urn:minetl:table:derived/dossier/dossier-prints"  # publish.yaml `results`
ITEM_FILES = ("system.txt", "input.json", "schema.json", "pictures.txt", "meta.json")


class RunnerBusy(MinetlError):
    """Another runner holds this root."""


class Pusher(Protocol):
    """Sends a succeeded request's results and public figures out. Returns `figures` (how many were named),
    `unresolved` (figures that do not answer 200) and `manifests_missing` (tables pushed with no manifest of this
    request naming them); either list non-empty holds the run."""

    def push(self, request: Urn, sites: Sequence[str]) -> dict[str, Any]: ...


@dataclass
class Report:
    """What `run`, `answer` and `status` print."""

    request: str | None = None
    state: str = "none"
    stage: str = ""
    held: str | None = None
    sites: list[str] = field(default_factory=lambda: [])
    pending: dict[str, dict[str, int]] = field(default_factory=lambda: {})  # kind -> site -> items
    qa: list[dict[str, Any]] = field(default_factory=lambda: [])
    pushed: dict[str, Any] | None = None
    notes: list[str] = field(default_factory=lambda: [])
    parts: list[Report] = field(default_factory=lambda: [])  # a chunked run: one report a request

    @property
    def ok(self) -> bool:
        if self.parts:
            return all(p.ok for p in self.parts)
        bad = bool(self.pushed and (self.pushed.get("unresolved") or self.pushed.get("manifests_missing")))
        return self.state != State.FAILED.value and not bad

    def lines(self) -> list[str]:
        if self.parts:
            n = len(self.parts)
            return [x for i, p in enumerate(self.parts, 1) for x in (f"chunk {i} of {n}", *p.lines())] + self.notes
        out = [f"request {self.request or '-'} {self.state}" + (f" ({self.held})" if self.held else "")
               + (f" at {self.stage}" if self.stage else ""), f"sites {len(self.sites)}"]  # fmt: skip
        if self.pending:
            total = sum(n for by in self.pending.values() for n in by.values())
            out.append(f"held items {total}:")
            for kind, by in sorted(self.pending.items()):
                sites = ", ".join(f"{s} {n}" for s, n in sorted(by.items()))
                out.append(f"  {kind} {sum(by.values())}: {sites}")
        by_site: dict[str, list[dict[str, Any]]] = {}
        for r in self.qa:
            by_site.setdefault(str(r["site_id"]), []).append(r)
        if by_site:
            out.append("qa:")
        for site, rows in sorted(by_site.items()):
            level = worst([str(r["level"]) for r in rows])
            out.append(f"  {site} {level}")
            for r in rows:
                if r["level"] != "pass":
                    out.append(f"    {r['level']} {r['gate']} {r['subject']}: {r['detail']}")
                    out.append(f"      needs: {r['needs']}")
                elif r["gate"] in ("note", "plan_held"):
                    out.append(f"    {r['gate']} {r['subject']}: {r['detail']}")
        if self.pushed is not None:
            bad = cast("list[str]", self.pushed.get("unresolved") or [])
            blobs = "pass (all answer 200)" if not bad else f"hold: {len(bad)} do not answer 200, first {bad[0]}"
            n, sites = self.pushed.get("figures", 0), self.pushed.get("sites", 0)
            out.append(f"push: {n} figures to {sites} sites; blobs {blobs}")
            missing = cast("list[str]", self.pushed.get("manifests_missing") or [])
            manifests = "pass (one for every table pushed)"
            if missing:
                manifests = f"hold: no manifest of this request for {', '.join(missing)}; run again to push"
            out.append(f"manifests {manifests}")
        out += self.notes
        return out


def combined(parts: Sequence[Report]) -> Report:
    """One report of a run's requests: itself for one request; for several, their lines in turn and the worst state."""
    if len(parts) == 1:
        return parts[0]
    states = {p.state for p in parts}
    worst_first = (State.FAILED, State.HELD, State.RUNNING, State.QUEUED, State.CANCELLED, State.SUCCEEDED)
    pending: dict[str, dict[str, int]] = {}
    for p in parts:
        for kind, by in p.pending.items():
            pending.setdefault(kind, {}).update(by)  # the requests' sites are disjoint
    return Report(state=next(s.value for s in worst_first if s.value in states), pending=pending,
                  sites=[s for p in parts for s in p.sites], qa=[r for p in parts for r in p.qa],
                  parts=list(parts))  # fmt: skip


@contextmanager
def runner_lock(root: Path) -> Generator[None]:
    """One runner a root: requests share one record each, so two runners would race on it."""
    folder = root / RUN_DIR
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "run.lock").open("a+") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fh.seek(0)
            raise RunnerBusy(f"another dossier runner holds {folder / 'run.lock'} ({fh.read().strip()}); "
                              "wait for it, or check it is gone") from None  # fmt: skip
        fh.seek(0)
        fh.truncate()
        fh.write(f"pid {os.getpid()} since {time.strftime('%Y-%m-%dT%H:%M:%S')}")
        fh.flush()
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


@contextmanager
def answers_lock(root: Path) -> Generator[None]:
    """One writer of the responses file at a time. Apart from the runner's lock, so answers go in while a run
    fetches."""
    folder = root / RUN_DIR
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "answers.lock").open("a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def site_urn(site_id: str) -> Urn:
    return to_urn(Kind.SITE, site_id)


def prompt_versions(catalog: Path) -> dict[str, str]:
    """`<prompt id>-<version>` of every dossier prompt, by prompt id."""
    out: dict[str, str] = {}
    for path in sorted((catalog / "minetl" / "prompts" / "dossier").glob("*.yaml")):
        body = cast("dict[str, Any]", yaml.safe_load(path.read_text()))
        out[str(body["id"])] = f"{body['id']}-{body['version']}"
    return out


def kind_of(prompt_version: str) -> str:
    return prompt_version.rsplit("-", 1)[0]


class Workflow:
    """The dossier workflow over one root. `engine` runs requests; `ai` is the session adapter whose files hold the
    work items; `pusher` sends results out (None: nothing is pushed)."""

    def __init__(
        self,
        root: Path,
        catalog: Path,
        engine: RequestEngine,
        ai: Any,
        pusher: Pusher | None = None,
        log: Callable[[str], None] = lambda _: None,
    ) -> None:
        self.root, self.catalog, self.engine, self.ai, self.pusher, self.log = root, catalog, engine, ai, pusher, log
        self.template = cast("dict[str, Any]", yaml.safe_load((catalog / "minetl" / "dossier.yaml").read_text()))

    # -- state ----------------------------------------------------------------------------------------------------

    @property
    def _state_path(self) -> Path:
        return self.root / RUN_DIR / "run.json"

    def state(self) -> dict[str, Any]:
        """`requests` (the run's, in order), `sites`, `pending` (by request: the item ids its last run left
        unanswered) and `pushed` (by request)."""
        if not self._state_path.exists():
            return {}
        return cast("dict[str, Any]", json.loads(self._state_path.read_text()))

    def _save(self, state: Mapping[str, Any]) -> None:
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self._state_path, json.dumps(state, indent=1, sort_keys=True) + "\n")  # read while we run

    # -- sites ----------------------------------------------------------------------------------------------------

    def listed(self) -> list[str]:
        return [str(s) for s in cast("list[Any]", self.template.get("sites") or [])]

    def select(self, ids: Sequence[str] = (), *, area: str | None = None, top: int | None = None) -> list[str]:
        """The sites asked for, each in the template's list: ids (or site URNs), every listed site in a study area,
        or the first `top` of the list (it is in rank order)."""
        if sum(bool(x) for x in (ids, area, top)) != 1:
            raise MinetlError("name the sites one way: ids, --area or --top")
        listed = self.listed()
        if top:
            return listed[:top]
        if area:
            return self._in_area(area, listed)
        chosen = [from_urn(Urn.parse(i)).machine_id if i.startswith("urn:") else i.upper() for i in ids]
        outside = [s for s in chosen if listed and s not in listed]
        if outside:
            raise MinetlError(f"not in the template's `sites` (catalog/minetl/dossier.yaml): {', '.join(outside)}")
        return list(dict.fromkeys(chosen))

    def _in_area(self, name: str, listed: Sequence[str]) -> list[str]:
        area = load_study_area(self.catalog, name)
        path = self.root / "registry" / "sites.parquet"
        if not path.exists():
            raise MinetlError(f"--area needs the registry at {path}")
        boxes = area.boxes()
        found: list[str] = []
        for r in pq.read_table(path, columns=["site_id", "site_key", "lon", "lat"]).to_pylist():  # pyright: ignore[reportUnknownMemberType]
            if str(r["site_id"]) not in listed:
                continue
            lon, lat = cast("float | None", r.get("lon")), cast("float | None", r.get("lat"))
            inside = (
                lon is not None and lat is not None and any(b[0] <= lon <= b[2] and b[1] <= lat <= b[3] for b in boxes)
            )
            if str(r.get("site_key")) in area.points or inside:
                found.append(str(r["site_id"]))
        if not found:
            raise MinetlError(f"no site of the template's list is in study area {name!r}")
        return [s for s in listed if s in found]

    def overrides_digest(self, sites: Sequence[str]) -> str:
        """What the reviewer has said about these sites, and the template's gates: part of what is asked, so a changed
        override is a new request (every unchanged step of it a cache hit)."""
        h = hashlib.sha256(json.dumps(self.template.get("qa") or {}, sort_keys=True).encode())
        for s in sorted(sites):
            path = self.catalog / "dossier" / "sites" / f"{s}.yaml"
            if path.exists():
                h.update(s.encode() + path.read_bytes())
        return h.hexdigest()[:16]

    def spec(self, sites: Sequence[str]) -> RequestSpec:
        return RequestSpec(kind=KIND, targets=tuple(site_urn(s) for s in sites),
                           params={"overrides": self.overrides_digest(sites)})  # fmt: skip

    # -- run ------------------------------------------------------------------------------------------------------

    def run(self, sites: Sequence[str] = (), *, request: str | None = None, chunk: int | None = None) -> Report:
        """Submit or resume, run each request until held or done, pushing each that succeeds once. `chunk` splits
        `sites`, in their order, into requests of that many. Takes the root's lock."""
        if chunk is not None and (chunk < 1 or not sites):
            raise MinetlError("--chunk takes a number of sites of at least 1, and the sites to split")
        with runner_lock(self.root):
            return self._run(sites, request, chunk)

    def _run(self, sites: Sequence[str], request: str | None, chunk: int | None = None) -> Report:
        state = self.state()
        if sites:
            size = chunk or len(sites)
            urns = [self.engine.submit(self.spec(sites[i : i + size])).request.urn for i in range(0, len(sites), size)]
        elif request:
            urns = [Urn.parse(request)]
        elif state.get("requests"):
            urns = [Urn.parse(str(u)) for u in cast("list[Any]", state["requests"])]
        else:
            raise MinetlError("no dossier request yet: name the sites (ids, --area or --top) or --request")
        requests = [self._need(u) for u in urns]
        before = cast("dict[str, list[str]]", state.get("pending") or {})
        state = {
            "requests": [str(u) for u in urns],
            "sites": [from_urn(t).machine_id for r in requests for t in r.spec.targets],
            "pending": {str(u): before[str(u)] for u in urns if str(u) in before},
            "pushed": state.get("pushed") or {},
        }
        self._save(state)
        reports: list[Report] = []
        for i, urn in enumerate(urns, 1):
            reports.append(self._drive(urn, state))
            if len(urns) > 1:
                held = sum(n for by in reports[-1].pending.values() for n in by.values())
                self.log(f"chunk {i} of {len(urns)}: {reports[-1].state}, {held} items held")
        return combined(reports)

    def _need(self, urn: Urn) -> Request:
        req = self.engine.get(urn)
        if req is None or req.spec.kind != KIND:
            raise MinetlError(f"{urn} is not a {KIND} request on this root")
        return req

    def _drive(self, urn: Urn, state: dict[str, Any]) -> Report:
        """One request: run until held or done, record what it left pending, push it if it succeeded."""
        req = self._need(urn)
        if req.state is State.RUNNING:  # we hold the lock, so the runner that left it running is gone
            self.engine.store.put(req.to(State.QUEUED, self.engine.now(), held_reason=None))
        elif req.state is State.HELD:
            self.engine.release(urn)
        elif req.state is State.FAILED:
            self.engine.submit(req.spec)  # queues it again
        self.ai.pending.clear()
        req = self.engine.run_one(urn)
        state["pending"][str(urn)] = list(self.ai.pending) if req.state is State.HELD else []
        self._save(state)
        report = self._report(req, state)
        if req.state is State.SUCCEEDED and self.pusher is not None:
            done = cast("dict[str, Any]", state["pushed"])
            pushed = cast("dict[str, Any] | None", done.get(str(urn)))
            if pushed is None or pushed.get("unresolved") or pushed.get("manifests_missing"):
                pushed = self._push(req, report)
                state["pushed"] = {**done, str(urn): pushed}
                self._save(state)
            report.pushed = pushed
        return report

    def _push(self, req: Request, report: Report) -> dict[str, Any]:
        assert self.pusher is not None
        held = {str(r["site_id"]) for r in report.qa if r["level"] == "hold"}
        sites = [s for s in report.sites if s not in held]
        return {**self.pusher.push(req.urn, sites), "sites": len(sites), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}

    # -- report ---------------------------------------------------------------------------------------------------

    def requests(self, state: Mapping[str, Any]) -> list[Request]:
        """The run's requests that this root has, in order."""
        found = (self.engine.get(Urn.parse(str(u))) for u in cast("list[Any]", state.get("requests") or []))
        return [r for r in found if r is not None]

    def report(self) -> Report:
        state = self.state()
        parts = [self._report(r, state) for r in self.requests(state)]
        return combined(parts) if parts else Report(notes=["no dossier request on this root yet"])

    def _report(self, req: Request, state: Mapping[str, Any]) -> Report:
        sites = [from_urn(t).machine_id for t in req.spec.targets]
        pending: dict[str, dict[str, int]] = {}
        if req.state is State.HELD:
            for item in self.pending_items(req):
                by = pending.setdefault(item.kind, {})
                by[item.site_id] = by.get(item.site_id, 0) + 1
        stage = req.progress.message.removeprefix("stage ") if req.state is not State.SUCCEEDED else ""
        return Report(request=str(req.urn), state=req.state.value, stage=stage,
                      held=req.held_reason or (req.error_code if req.state is State.FAILED else None), sites=sites,
                      pending=pending, qa=self.qa_rows(sites),
                      pushed=cast("dict[str, Any]", state.get("pushed") or {}).get(str(req.urn)),
                      notes=[f"error: {req.error}"] if req.state is State.FAILED and req.error else [])  # fmt: skip

    def qa_rows(self, sites: Sequence[str]) -> list[dict[str, Any]]:
        specs = load_facets(self.catalog / "minetl" / "facets")
        path = self.root / output_file(specs[QA_FACET], Scope(frozenset(sites)))
        if not path.exists():
            return []
        rows = pq.read_table(path).to_pylist()  # pyright: ignore[reportUnknownMemberType]
        return [r for r in rows if str(r["site_id"]) in set(sites)]

    # -- work items -----------------------------------------------------------------------------------------------

    def _answered(self) -> set[str]:
        ids: set[str] = set()
        for name in ("answers.jsonl", "responses.jsonl"):
            path = self.root / "ai" / name
            if path.exists():
                for text in path.read_text().splitlines():
                    if text.strip():
                        ids.add(str(json.loads(text).get("custom_id")))
        return ids

    def _lines(self) -> dict[str, dict[str, Any]]:
        path = cast("Path", self.ai.requests_path)
        if not path.exists():
            return {}
        out: dict[str, dict[str, Any]] = {}
        for text in path.read_text().splitlines():
            if text.strip():
                line = cast("dict[str, Any]", json.loads(text))
                out[str(line["custom_id"])] = line
        return out

    def pending_items(self, req: Request) -> list[Item]:
        """A request's unanswered work items: the ids its last run left pending, of its sites and of the
        catalogue's current prompt versions (the requests file also holds stale items of other runs)."""
        by_request = cast("dict[str, list[str]]", self.state().get("pending") or {})
        wanted = [str(c) for c in by_request.get(str(req.urn)) or []]
        subjects = {str(t) for t in req.spec.targets}
        versions = set(prompt_versions(self.catalog).values())
        answered = self._answered()
        lines = self._lines()
        items: list[Item] = []
        for cid in wanted:
            line = lines.get(cid)
            if line is None or cid in answered:
                continue
            meta = cast("dict[str, Any]", line.get("meta") or {})
            if str(meta.get("subject")) not in subjects or str(meta.get("prompt_version")) not in versions:
                continue
            site = from_urn(Urn.parse(str(meta["subject"]))).machine_id
            items.append(Item(cid, kind_of(str(meta["prompt_version"])), site, line))
        return sorted(items, key=lambda i: (i.kind, i.site_id, i.custom_id))

    def export(self, out: Path, *, kinds: Sequence[str] = (), max_items: int | None = None,
               copy_pictures: bool = False) -> list[Item]:  # fmt: skip
        """Write the pending items of the run's requests to `<out>/<kind>/<site>/<custom id>/` (system.txt,
        input.json, schema.json, pictures.txt, meta.json), kind by kind and site by site, at most `max_items`; an
        index at `<out>/items.tsv`. An answer already in a folder is left as it is."""
        requests = self.requests(self.state())
        if not requests:
            raise MinetlError("no dossier request on this root: `minetl dossier run` first")
        held = [r for r in requests if r.state is State.HELD]
        if not held:
            return []
        known = set(prompt_versions(self.catalog))
        want = {k if k in known else f"document_{k}" for k in kinds}
        unknown = want - known
        if unknown:
            raise MinetlError(f"unknown kinds {sorted(unknown)}; kinds are {sorted(known)}")
        pending = sorted(
            (i for r in held for i in self.pending_items(r)), key=lambda i: (i.kind, i.site_id, i.custom_id)
        )
        items = [i for i in pending if not want or i.kind in want][: max_items or None]
        index: list[str] = []
        for item in items:
            folder = out / item.kind / item.site_id / item.custom_id
            n = write_item(folder, item.line, copy_pictures=copy_pictures)
            index.append(f"{item.kind}\t{item.site_id}\t{item.custom_id}\t{n}\t{folder.relative_to(out)}")
        out.mkdir(parents=True, exist_ok=True)
        (out / "items.tsv").write_text("kind\tsite\tcustom_id\tpictures\tfolder\n" + "".join(f"{x}\n" for x in index))
        return items

    def answer(self, folder: Path, *, model: str = SESSION_MODEL, resume: bool = True) -> tuple[Answers, Report | None]:
        """Validate every `answer.json` under `folder` and append the valid ones to the responses file; then resume.
        While a run is in progress the answers go in and it is not resumed: the report says to run again."""
        with answers_lock(self.root):
            got = self._collect(folder, model)
        if not (resume and got.added):
            return got, None
        try:
            with runner_lock(self.root):
                return got, self._run((), None)
        except RunnerBusy as busy:
            got.note = f"not resumed, {busy}; `minetl dossier run` when it ends takes these answers up"
            return got, None

    def _collect(self, folder: Path, model: str) -> Answers:
        lines = self._lines()
        answered = self._answered()
        got = Answers()
        fresh: list[str] = []
        for path in sorted(folder.rglob("answer.json")):
            cid = path.parent.name
            if cid in answered:
                got.already += 1
                continue
            line = lines.get(cid)
            schema = cast("dict[str, Any] | None", (line or {}).get("meta", {}).get("output_schema"))
            if line is None or schema is None:
                got.invalid.append((str(path), "no pending work item with this id on this root"))
                continue
            try:
                output = conform(json.loads(path.read_text()), schema)
            except json.JSONDecodeError as exc:
                got.invalid.append((str(path), f"not JSON: {exc}"))
                continue
            except jsonschema.ValidationError as exc:
                where = "/".join(str(x) for x in exc.absolute_path) or "(top)"
                got.invalid.append((str(path), f"{where}: {exc.message[:300]}"))
                continue
            used = path.parent / "model.txt"
            name = model
            if used.exists():
                text = used.read_text().strip()
                name = str(json.loads(text)) if text.startswith('"') else text or model
            fresh.append(json.dumps(response_line(cid, output, name), ensure_ascii=False))
        if fresh:
            target = cast("Path", self.ai.responses_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            old = target.read_text() if target.exists() else ""
            write_atomic(target, old + "".join(f"{x}\n" for x in fresh))  # a run may be reading it
        got.added = len(fresh)
        return got


@dataclass(frozen=True)
class Item:
    custom_id: str
    kind: str
    site_id: str
    line: dict[str, Any]


@dataclass
class Answers:
    added: int = 0
    already: int = 0
    invalid: list[tuple[str, str]] = field(default_factory=lambda: [])
    note: str = ""

    def lines(self) -> list[str]:
        out = [f"answers: {self.added} added, {self.already} already in, {len(self.invalid)} invalid"]
        out += [f"  invalid {p}: {why}" for p, why in self.invalid]
        return out + ([self.note] if self.note else [])


def write_item(folder: Path, line: Mapping[str, Any], *, copy_pictures: bool = False) -> int:
    """One work item as files a reader can answer from; returns how many pictures it lists."""
    folder.mkdir(parents=True, exist_ok=True)
    params = cast("Mapping[str, Any]", line["params"])
    meta = cast("Mapping[str, Any]", line.get("meta") or {})
    (folder / "system.txt").write_text(str(params["system"]))
    content = cast("list[Mapping[str, Any]]", params["messages"])[0]["content"]
    text = (
        content
        if isinstance(content, str)
        else "".join(str(c.get("text", "")) for c in content if c.get("type") == "text")
    )  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    try:
        body = json.dumps(json.loads(str(text)), indent=1, ensure_ascii=False)
    except json.JSONDecodeError:
        body = str(text)
    (folder / "input.json").write_text(body)
    (folder / "schema.json").write_text(json.dumps(meta.get("output_schema") or {}, indent=1))
    pictures: list[str] = []
    for a in cast("list[Mapping[str, Any]]", meta.get("attachments") or []):
        if a.get("path"):
            src = Path(str(a["path"]))
            if copy_pictures and src.exists():
                (folder / "pictures").mkdir(exist_ok=True)
                shutil.copyfile(src, folder / "pictures" / src.name)
                src = folder / "pictures" / src.name
            pictures.append(f"{src}\t{a.get('label', '')}")
        elif a.get("view"):
            pictures.append(f"VIEW {json.dumps(a['view'], sort_keys=True)}\t{a.get('label', '')}")
    (folder / "pictures.txt").write_text("".join(f"{p}\n" for p in pictures))
    (folder / "meta.json").write_text(
        json.dumps(
            {"custom_id": line["custom_id"], **{k: v for k, v in meta.items() if k != "output_schema"}}, indent=1
        )
    )
    return len(pictures)


# -- pushing a succeeded request -------------------------------------------------------------------------------------


class HubPusher:
    """The request's results (the template's `push:` tables) and its sites' public figures to the blob store named in
    `publish.yaml`, then a check that every figure answers 200 through the data service. Idempotent."""

    def __init__(self, root: Path, catalog: Path, template: Mapping[str, Any], verify_base: str,
                 log: Callable[[str], None] = lambda _: None) -> None:  # fmt: skip
        self.root, self.catalog, self.template, self.verify_base, self.log = root, catalog, template, verify_base, log

    def push(self, request: Urn, sites: Sequence[str]) -> dict[str, Any]:
        from minetl.publish.blobs import HfBlobs
        from minetl.publish.config import load_config
        from minetl.publish.results import push_result

        config = load_config(self.catalog / "minetl" / "publish.yaml")
        if config.blobs is None:
            raise MinetlError("catalog/minetl/publish.yaml names no `blobs` store")
        hub = HfBlobs(os.environ.get("HF_TOKEN"))
        tables: list[str] = []
        for entry in cast("list[Mapping[str, str]]", self.template.get("push") or []):
            if not (self.root / result_table_file(Urn.parse(entry["table"]))).exists():
                self.log(f"{entry['table']}: nothing written by this request")
                continue
            got = push_result(hub, config.blobs, root=self.root, table=entry["table"], request=str(request),
                              facet=entry["facet"])  # fmt: skip
            tables.append(entry["table"])
            self.log(f"{entry['table']}: sites={got.sites} added={got.added}")
        figures, unresolved = push_figures(self.root, self.catalog, sites, self.verify_base, log=self.log)
        missing = missing_manifests(hub, config.blobs, request, tables)
        return {"figures": figures, "unresolved": unresolved, "manifests_missing": missing}


def missing_manifests(hub: Any, repo: str, request: Urn, tables: Sequence[str]) -> list[str]:
    """The tables this request pushed that no published manifest names for it (a manifest overwritten by another
    table's push, or a push that did not land): each must have a manifest whose `request` is this request and whose
    `table` is that table, or the next edition drops those sites."""
    found: set[str] = set()
    for path in sorted(p for p in hub.list_under(repo, "results/manifests/") if p.endswith(".json")):
        m = cast("dict[str, Any]", json.loads(hub.read(repo, path)))
        if str(m.get("request")) == str(request):
            found.add(str(m.get("table")))
    return [t for t in tables if t not in found]


def push_figures(
    root: Path,
    catalog: Path,
    sites: Sequence[str] | None,
    verify_base: str,
    *,
    log: Callable[[str], None] = lambda _: None,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, list[str]]:
    """Push the public dossier figures, plan sheets and posters (of `sites`, or all) to the blob store, adding only
    what it lacks; return how many it named and those that do not answer 200 through the data service (none when all
    do)."""
    from minetl.publish.blobs import HfBlobs, push, verify
    from minetl.publish.config import load_config
    from minetl.requests.handlers.dossier_build import FIGURE_INDEX

    config = load_config(catalog / "minetl" / "publish.yaml")
    if config.blobs is None:
        raise MinetlError("catalog/minetl/publish.yaml names no `blobs` store")
    index = root / "blobs" / "derived" / FIGURE_INDEX
    rows = [
        r
        for r in (pq.read_table(index).to_pylist() if index.exists() else [])  # pyright: ignore[reportUnknownMemberType]
        if r.get("destination") == "public" and (sites is None or r.get("site_id") in sites)
    ]

    def stored(store: object, sha: object, ext: str | None = None) -> Blob:
        bucket, _, path = str(store).partition(":")
        file = root / "blobs" / bucket / path
        return Blob(str(sha), ext or path.rsplit(".", 1)[-1], file.read_bytes)

    blobs: list[Blob] = []
    for r in rows:
        blobs.append(stored(r["store"], r["sha256"]))
        for name in ("thumb", "display"):  # the thumbnail and display WebPs beside a figure
            if r.get(f"{name}_sha256") and r.get(f"{name}_store"):
                blobs.append(stored(r[f"{name}_store"], r[f"{name}_sha256"], "webp"))
    blobs += print_blobs(root, sites)
    result = push(HfBlobs(os.environ.get("HF_TOKEN")), config.blobs, blobs, f"blobs: {len(blobs)} dossier files")
    log(f"{config.blobs}: wanted={result.wanted} added={result.added}")

    def head(url: str) -> int:
        import urllib.error
        import urllib.request

        try:
            req = urllib.request.Request(url, method="HEAD", headers={"user-agent": "minetl"})
            with urllib.request.urlopen(req, timeout=30) as res:
                return int(res.status)
        except urllib.error.HTTPError as e:
            return int(e.code)

    bad: list[str] = []
    for attempt in range(6):  # the service learns a new head commit within a minute
        bad = verify(head, verify_base, blobs)
        if not bad:
            break
        if attempt < 5:
            sleep(15)
    log(f"verified {len(blobs) - len(bad)} of {len(blobs)} through {verify_base}")
    return len(blobs), bad


def print_blobs(root: Path, sites: Sequence[str] | None) -> list[Blob]:
    """The files the posters' rows name (vector, and each variant's SVG, print and preview), of `sites` or all, from
    the artifact store they were put in (docs/minetl/PRINTS.md "Storage"). Only public artifacts are pushed."""
    from minetl.jobs.wiring import local_buckets
    from minetl.publish.artifacts import ArtifactStore

    table = root / result_table_file(Urn.parse(PRINTS_TABLE))
    if not table.exists():
        return []
    artifacts = ArtifactStore(local_buckets(root))
    wanted = {
        str(r[column])
        for r in pq.read_table(table).to_pylist()  # pyright: ignore[reportUnknownMemberType]
        if sites is None or r["site_id"] in sites
        for column in ("vector_sha256", "svg_sha256", "print_sha256", "preview_sha256")
    }
    blobs: list[Blob] = []
    for sha in sorted(wanted):
        pointer = artifacts.pointer(sha)
        if pointer is None or pointer.destination is not Destination.PUBLIC:
            raise MinetlError(f"a poster names {sha}, which is not a public artifact under {root}")
        blobs.append(Blob(sha, pointer.ext, partial((root / "blobs" / pointer.bucket / pointer.path).read_bytes)))
    return blobs


def open_workflow(root: Path, catalog: Path, *, push: bool = True, verify_base: str = "",
                  log: Callable[[str], None] = lambda _: None) -> Workflow:  # fmt: skip
    """The workflow wired once on a local root, answered by the `session` adapter."""
    from minetl.jobs.wiring import default_browser, wire
    from minetl.services.claude import SessionAdapter

    ai = SessionAdapter(root)
    wired = wire(root=root, catalog=catalog, browser=default_browser(Path.cwd()), ai=ai)
    template = cast("dict[str, Any]", yaml.safe_load((catalog / "minetl" / "dossier.yaml").read_text()))
    pusher = HubPusher(root, catalog, template, verify_base, log) if push else None
    return Workflow(root, catalog, wired.engine, ai, pusher, log)


__all__ = ["Answers", "HubPusher", "Item", "Report", "Workflow", "open_workflow", "push_figures", "runner_lock"]
