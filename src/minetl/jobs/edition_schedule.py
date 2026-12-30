"""The decisions and records of the scheduled edition run (docs/minetl/ARCHITECTURE.md section 6.1).

`scripts/minetl-edition-cron.sh` holds the lock, runs the Job and keeps the logs; this module says whether there is
work (`due`) and what a finished run was (`record`). State is two small files on the machine: `pending.json` (why the
run now going was started) and `state.json` (what has been built).
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

from minetl.core.objects import ObjectStore
from minetl.core.paths import JOBS_STATUS, JOBS_STATUS_BRANCH, job_failure, job_last
from minetl.publish.ports import Repository

JOB = "minetl-edition"
EVERY = timedelta(hours=6)  # trigger c: run even when nothing is known to have changed (upstream sources move)
RETRY = timedelta(hours=1)  # after a run that never reported an outcome, unless main moves first
LOG_TAIL, LINE_LIMIT, HISTORY = 40, 300, 20

# What a merge to main must touch to change what an edition holds. Docs, tests, apps and the scheduler do not.
DATA_PATHS = ("src/minetl/", "catalog/", "pyproject.toml", "uv.lock", "scripts/minetl-edition.sh")
# Under those, what the Job does not read: request-only (dossier, AI) configuration, the scheduler itself, and the
# rebuild's own packages, which nothing the Job runs may import (test_edition_schedule.py).
REBUILD = ("contracts", "store", "landing", "producers", "engine", "harness", "runner", "unify")
NOT_DATA = (
    "src/minetl/jobs/edition_schedule.py",
    *(f"src/minetl/{package}/" for package in REBUILD),
    "catalog/enrich/",
    "catalog/unify.yaml",
    "catalog/unify/",
    "catalog/minetl/prompts/",
    "catalog/minetl/budgets.yaml",
    "catalog/minetl/prices.yaml",
    "catalog/minetl/dossier.yaml",
    "catalog/minetl/facets/dossier/",
)

# A mapping of the rebuild is a folder; the Job reads the files beside them.
_REBUILD_MAPPING = re.compile(r"catalog/mappings/[^/]+/")

_OUTCOME = re.compile(r"^ingest (\w+); edition (\S+); published=(True|False)$")
_SECRETS = (
    re.compile(r"\bhf_[A-Za-z0-9]{8,}"),
    re.compile(r"\b(?:sk|gh[pousr]|github_pat)[-_][A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(token|secret|password|api[_-]?key|authorization|signature)([\"']?\s*[:=]\s*)[^\s\"',&}]+"),
    re.compile(r"://[^/\s:@]+:[^/\s@]+@"),
)


def _read(path: Path) -> dict[str, Any]:
    try:
        return cast("dict[str, Any]", json.loads(path.read_text()))
    except (FileNotFoundError, ValueError):
        return {}  # a lost or torn state file costs one extra run, which publishes nothing if nothing changed


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    part.replace(path)


def affects_data(paths: Sequence[str]) -> bool:
    return any(
        p.startswith(DATA_PATHS)
        and not p.startswith(NOT_DATA)
        and not _REBUILD_MAPPING.match(p)
        and not p.endswith(".md")
        for p in paths
    )


def data_changed(built: str, main: str, *, repo: Path) -> bool:
    """Whether anything an edition is made from differs between two commits; True when git cannot tell."""
    out = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", built, main], cwd=repo, capture_output=True, text=True
    )
    return out.returncode != 0 or affects_data(out.stdout.splitlines())


def trigger_of(
    state: dict[str, Any],
    *,
    main_sha: str | None,
    results: str | None,
    now: datetime,
    changed: Callable[[str, str], bool] = lambda _built, _main: True,
) -> str | None:
    """Every reason to start a run, as letters: `a` main moved in a way that changes data, `b` new request results;
    else `c` when six hours have passed; None when there is nothing to do. An unknown (None) probe never triggers.
    Whatever arrived during a run is answered by the one run that follows it."""
    retry_after = state.get("retry_after")
    if retry_after and now < datetime.fromisoformat(retry_after) and main_sha in (None, state.get("retry_sha")):
        return None
    built = state.get("built_sha")
    why = "a" if main_sha and main_sha != built and (not built or changed(built, main_sha)) else ""
    if results and results != state.get("results"):
        why += "b"
    if why:
        return why
    last = state.get("last_started")
    if not last or now - datetime.fromisoformat(last) >= EVERY:
        return "c"
    return None


def due(
    state_dir: Path, *, main_sha: str | None, results: str | None, now: datetime, repo: Path | None = None
) -> str | None:
    """The trigger of a run that should start now, noted in `pending.json` for `record`; None when there is no work.
    `repo` is the checkout the run builds from (the working directory), holding `main_sha`."""
    where = repo or Path.cwd()
    trigger = trigger_of(
        _read(state_dir / "state.json"),
        main_sha=main_sha,
        results=results,
        now=now,
        changed=lambda built, main: data_changed(built, main, repo=where),
    )
    if trigger:
        _write(state_dir / "pending.json", {"trigger": trigger, "results": results, "started": now.isoformat()})
    return trigger


@dataclass(frozen=True)
class RunOfJob:
    started: str
    finished: str
    seconds: int
    trigger: str
    main_sha: str | None
    exit_code: int
    outcome: str  # the Job's (ok, degraded, held, failed), or `error` when it reported none
    edition: str | None
    published: bool
    log: str


def scrub(line: str, secrets: tuple[str, ...] = ()) -> str:
    """A log line with anything that looks like a credential removed, and cut short."""
    for value in secrets:
        if value:
            line = line.replace(value, "[removed]")
    for pattern in _SECRETS:
        keep = r"\1\2" if pattern.groups == 2 else ""
        line = pattern.sub(keep + "[removed]", line)
    return line[:LINE_LIMIT]


def reason_of(run: RunOfJob, lines: list[str]) -> str:
    """One line for the public status, from a fixed vocabulary: no log text leaves the machine through it."""
    if run.outcome == "ok":
        return "published" if run.published else "nothing changed"
    if run.outcome == "degraded":
        return "some sources or facets did not complete"
    if run.outcome == "held":
        return "the edition was held for review"
    if run.outcome == "failed":
        return "the run failed"
    if any(line.startswith("refusing to publish") for line in lines):
        return "publishing was refused: the checkout is not a clean main at origin/main"
    if any("LeaseHeldError" in line for line in lines):
        return "another run held the lease"
    return f"the job ended without an outcome (exit {run.exit_code})"


def _public_status(repo: Repository, run: RunOfJob, reason: str) -> bool:
    """Commit `status/jobs.json` for a finished run: how it ended, and the last runs with what started each and how
    long it took."""
    head = repo.head(JOBS_STATUS_BRANCH)
    if head is None:
        main = repo.head()
        if main is None:
            return False
        repo.create_branch(JOBS_STATUS_BRANCH, main)
        head = main
    raw = repo.read(JOBS_STATUS, head)
    old = cast("dict[str, Any]", json.loads(raw)) if raw else {}
    # A run that published nothing names no edition that exists: keep the last one that does.
    named = run.edition if run.published or run.outcome == "held" else None
    this = {
        "started": run.started,
        "seconds": run.seconds,
        "trigger": run.trigger,
        "outcome": run.outcome,
        "edition": named,
    }
    body = {
        "job": JOB,
        **this,
        "edition": named or old.get("edition"),
        "reason": reason,
        "finished": run.finished,
        "runs": [this, *cast("list[dict[str, Any]]", old.get("runs", []))][:HISTORY],
    }
    repo.commit(
        add={JOBS_STATUS: (json.dumps(body, indent=2, sort_keys=True) + "\n").encode()},
        delete=(),
        message=f"status: {JOB} {run.outcome}",
        parent=head,
        revision=JOBS_STATUS_BRANCH,
    )
    return True


def record(
    state_dir: Path,
    *,
    log: Path,
    exit_code: int,
    main_sha: str | None,
    ops: ObjectStore,
    registry: Repository,
    now: datetime,
    secrets: tuple[str, ...] = (),
    say: Callable[[str], None] = lambda _: None,
) -> RunOfJob:
    """Note what the run was: the local state first (so a Hub outage cannot cause a loop), then the ops bucket, then
    the public status."""
    pending = _read(state_dir / "pending.json")
    lines = log.read_text(errors="replace").splitlines() if log.is_file() else []
    found = next((m for line in reversed(lines) if (m := _OUTCOME.match(line))), None)
    started = pending.get("started") or now.isoformat()
    run = RunOfJob(
        started=started,
        finished=now.isoformat(),
        seconds=round((now - datetime.fromisoformat(started)).total_seconds()),
        trigger=pending.get("trigger") or "unknown",
        main_sha=main_sha,
        exit_code=exit_code,
        outcome=found[1] if found else "error",
        edition=found[2] if found and found[2] != "none" else None,
        published=bool(found and found[3] == "True"),
        log=log.name,
    )

    state = _read(state_dir / "state.json")
    state["last_started"] = run.started
    if found:
        state.update(built_sha=main_sha, results=pending.get("results") or state.get("results"))
        state.pop("retry_after", None)
        state.pop("retry_sha", None)
    else:  # the Job never got to say: keep the trigger, and try again later
        state.update(retry_after=(now + RETRY).isoformat(), retry_sha=main_sha)
    _write(state_dir / "state.json", state)
    (state_dir / "pending.json").unlink(missing_ok=True)

    body = asdict(run)
    ops.put(job_last(JOB), json.dumps(body, sort_keys=True).encode(), overwrite=True)
    if exit_code != 0 or run.outcome == "failed":
        tail = [scrub(line, secrets) for line in lines[-LOG_TAIL:]]
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        ops.put(job_failure(JOB, stamp), json.dumps({**body, "log_tail": tail}, sort_keys=True).encode())
    written = _public_status(registry, run, reason_of(run, lines))
    say(f"recorded: outcome={run.outcome} exit={run.exit_code} published={run.published} status_written={written}")
    return run
