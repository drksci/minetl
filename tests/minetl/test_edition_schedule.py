"""The scheduled edition run: when it starts, what it records, and the shell script around it (ARCHITECTURE 6.1)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from hub_fake import Add, Delete, FakeHub

from minetl.jobs.edition_schedule import REBUILD, affects_data, data_changed, due, record, scrub, trigger_of
from minetl.publish.stores import LocalObjectStore
from minetl.services.hf import HfRepo

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 22, 0, 0, tzinfo=UTC)
BUILT = {"built_sha": "m1", "results": "r1", "last_started": NOW.isoformat()}


def test_each_trigger_and_nothing_to_do() -> None:
    def at(minutes: int = 5, main: str | None = "m1", results: str | None = "r1") -> str | None:
        return trigger_of(BUILT, main_sha=main, results=results, now=NOW + timedelta(minutes=minutes))

    assert at() is None
    assert at(main="m2") == "a"
    assert at(results="r2") == "b"
    assert at(minutes=360) == "c"
    assert at(main=None, results=None) is None  # an unknown probe never triggers
    assert at(minutes=50, main="m4", results="r9") == "ab"  # all that arrived during a run: one following run
    assert trigger_of({}, main_sha="m1", results=None, now=NOW) == "a"


def unchanged(_built: str, _main: str) -> bool:
    return False


def test_a_merge_that_cannot_change_data_starts_nothing() -> None:
    unrelated = ["docs/minetl/DELIVERY.md", "tests/minetl/x.py", "apps/minetl/src/a.ts", "AGENTS.md", ".github/x.yml"]
    request_only = ["catalog/minetl/dossier.yaml", "catalog/minetl/facets/dossier/qa.yaml"]
    assert not affects_data([*unrelated, *request_only, "src/minetl/jobs/edition_schedule.py"])
    for path in ("src/minetl/cli.py", "catalog/sources/au.yaml", "catalog/minetl/publish.yaml", "uv.lock"):
        assert affects_data([*unrelated, path])
    later = NOW + timedelta(minutes=5)
    assert trigger_of(BUILT, main_sha="m2", results="r1", now=later, changed=unchanged) is None
    assert trigger_of(BUILT, main_sha="m2", results="r2", now=later, changed=unchanged) == "b"


def test_the_rebuilds_own_packages_start_nothing_and_no_live_code_names_them() -> None:
    assert not affects_data([f"src/minetl/{package}/x.py" for package in REBUILD])
    assert not affects_data(["catalog/mappings/xx_example_a/mapping.yaml"])  # the rebuild's: the Job reads the file
    assert affects_data(["catalog/mappings/xx_example_a.yaml"])
    for shared in ("connectors", "core", "services", "sources", "registry"):
        assert affects_data([f"src/minetl/{shared}/x.py"])
    named = re.compile(rf"minetl(\.|/| import .*\b)({'|'.join(REBUILD)})\b")
    package = ROOT / "src" / "minetl"
    live = [p for p in package.rglob("*.py") if p.relative_to(package).parts[0] not in REBUILD]
    scheduler = package / "jobs" / "edition_schedule.py"
    assert [str(p) for p in live if p != scheduler and named.search(p.read_text())] == []


def test_the_change_between_two_commits_is_read_from_git(tmp_path: Path) -> None:
    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True, text=True)
        return done.stdout.strip()

    git("init", "--quiet")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    shas: list[str] = []
    for path in ("a.md", "docs/b.md", "src/minetl/c.py"):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("x\n")
        git("add", path)
        git("commit", "--quiet", "-m", path)
        shas.append(git("rev-parse", "HEAD"))
    assert not data_changed(shas[0], shas[1], repo=tmp_path)
    assert data_changed(shas[1], shas[2], repo=tmp_path)
    assert data_changed("0" * 40, shas[2], repo=tmp_path)  # git cannot tell: build


def test_a_run_that_never_reported_is_retried_later_unless_main_moves() -> None:
    state = {**BUILT, "retry_after": (NOW + timedelta(hours=1)).isoformat(), "retry_sha": "m2"}
    soon = NOW + timedelta(minutes=5)
    assert trigger_of(state, main_sha="m2", results="r2", now=soon) is None
    assert trigger_of(state, main_sha="m3", results="r1", now=soon) == "a"
    assert trigger_of(state, main_sha="m2", results="r1", now=NOW + timedelta(hours=2)) == "a"


class Ledger:
    """One finished run, recorded against a fake Hub and a local ops store."""

    def __init__(self, tmp: Path) -> None:
        self.tmp, self.state = tmp, tmp / "state"
        self.ops = LocalObjectStore(tmp / "ops")
        self.hub = FakeHub()
        self.hub.create_repo("drksci/minetl")
        self.registry = HfRepo(self.hub, "drksci/minetl", add_op=Add, delete_op=Delete)
        self.main = self.registry.head()

    def run(self, lines: list[str], code: int = 0, *, at: datetime = NOW) -> Any:
        due(self.state, main_sha=f"m{at.timestamp()}", results="r1", now=at)
        log = self.tmp / "edition-x.log"
        log.write_text("\n".join(lines) + "\n")
        return record(
            self.state, log=log, exit_code=code, main_sha=f"m{at.timestamp()}", ops=self.ops,
            registry=self.registry, now=at + timedelta(minutes=30), secrets=("s3cretvalue",),
        )  # fmt: skip

    def json(self, key: str) -> dict[str, Any]:
        raw = self.ops.get(key)
        assert raw is not None
        return json.loads(raw)

    def public(self) -> dict[str, Any]:
        head = self.registry.head("status")
        assert head is not None
        return json.loads(self.registry.read("status/jobs.json", head) or b"{}")


def test_a_published_run_is_recorded_and_said_without_moving_main(tmp_path: Path) -> None:
    it = Ledger(tmp_path)
    it.run(["edition run x trigger=a", "ingest ok; edition 2026-12-22.1; published=True"])
    last = it.json("jobs/minetl-edition/last.json")
    assert (last["trigger"], last["outcome"], last["edition"], last["published"]) == ("ab", "ok", "2026-12-22.1", True)
    assert (last["exit_code"], last["log"], last["started"]) == (0, "edition-x.log", NOW.isoformat())
    assert not list(it.ops.list("jobs/minetl-edition/failures/"))
    said = it.public()
    assert (said["outcome"], said["edition"], said["reason"]) == ("ok", "2026-12-22.1", "published")
    assert (said["trigger"], said["seconds"]) == ("ab", 1800)
    assert set(said) == {"job", "outcome", "edition", "reason", "started", "finished", "seconds", "trigger", "runs"}
    assert it.registry.head() == it.main  # so the edition pointer, read at main's head, cannot move
    assert not (it.state / "pending.json").exists()


def test_every_run_is_listed_and_the_last_real_edition_is_kept(tmp_path: Path) -> None:
    it = Ledger(tmp_path)
    it.run(["ingest ok; edition 2026-12-22.1; published=True"])
    # nothing changed: the Job names the next id, which was never published
    it.run(["ingest ok; edition 2026-12-22.2; published=False"], at=NOW + timedelta(hours=6))
    said = it.public()
    assert (said["edition"], said["reason"]) == ("2026-12-22.1", "nothing changed")
    assert [(r["edition"], r["seconds"]) for r in said["runs"]] == [(None, 1800), ("2026-12-22.1", 1800)]
    for n in range(2, 25):
        it.run(["ingest ok; edition none; published=False"], at=NOW + timedelta(hours=6 * n))
    assert len(it.public()["runs"]) == 20


def test_a_job_that_never_started_is_a_failure_with_a_scrubbed_tail(tmp_path: Path) -> None:
    it = Ledger(tmp_path)
    noise = [f"line {n}" for n in range(60)]
    secrets = "HF_TOKEN=hf_abcdefghij1234 Authorization: Bearer abcdefgh12345 also s3cretvalue"
    run = it.run([*noise, secrets, "refusing to publish: the checkout has uncommitted changes"], code=2)
    assert (run.outcome, run.edition, run.published) == ("error", None, False)
    (failure,) = it.ops.list("jobs/minetl-edition/failures/")
    tail = it.json(failure)["log_tail"]
    assert len(tail) == 40 and tail[-1].startswith("refusing to publish")
    assert not any(s in "\n".join(tail) for s in ("hf_abcdefghij1234", "abcdefgh12345", "s3cretvalue"))
    assert it.public()["reason"].startswith("publishing was refused")
    state = json.loads((it.state / "state.json").read_text())
    assert "built_sha" not in state and state["retry_after"]


def test_a_failed_outcome_is_a_failure_and_is_not_retried_at_once(tmp_path: Path) -> None:
    it = Ledger(tmp_path)
    it.run(["ingest failed; edition none; published=False"], code=1)
    assert list(it.ops.list("jobs/minetl-edition/failures/"))
    state = json.loads((it.state / "state.json").read_text())
    assert state["built_sha"] and "retry_after" not in state


def test_scrub_cuts_long_lines() -> None:
    assert len(scrub("x" * 1000)) == 300
    assert scrub("https://u:p@github.com/x") == "https[removed]github.com/x"


def test_the_newest_commit_of_a_folder_is_the_results_marker() -> None:
    def entry(oid: str, hour: int) -> Any:
        return types.SimpleNamespace(last_commit=types.SimpleNamespace(oid=oid, date=NOW.replace(hour=hour)))

    listing = [entry("older", 1), entry("newer", 2)]

    def list_repo_tree(*_args: object, **_kwargs: object) -> Any:
        return iter(listing)

    api = types.SimpleNamespace(list_repo_tree=list_repo_tree)
    assert HfRepo(api, "drksci/minetl-documents").last_change("results") == "newer"


# -- the shell script, with `uv`, `ps` and the Job stubbed -------------------------------------------------------------


class Machine:
    def __init__(self, tmp: Path) -> None:
        self.home = tmp
        self.bin = tmp / ".local" / "bin"
        self.clone = tmp / "minetl-runs" / "minetl"
        self.state = tmp / "minetl-runs" / "edition-state"
        self.logs = tmp / "minetl-runs" / "logs"
        self.bin.mkdir(parents=True)
        (self.clone / "scripts").mkdir(parents=True)
        self.stub(self.bin / "uv", 'shift 4; echo "$@" >>"$HOME/uv.calls"; [ "$2" = due ] && cat "$HOME/due"; true')
        self.stub(self.bin / "ps", 'cat "$HOME/processes" 2>/dev/null; true')
        self.stub(self.clone / "scripts" / "minetl-edition.sh", 'echo "home=$MINETL_HOME"; exit 3')

    @staticmethod
    def stub(path: Path, body: str) -> None:
        path.write_text(f"#!/bin/bash\n{body}\n")
        path.chmod(0o755)

    def tick(self, trigger: str = "a") -> None:
        (self.home / "due").write_text(trigger)
        env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "HF_TOKEN": "t"}
        subprocess.run([str(ROOT / "scripts" / "minetl-edition-cron.sh")], env=env, check=True, capture_output=True)

    def runs(self) -> list[Path]:
        return sorted(self.logs.glob("edition-2*.log"))


def test_a_due_run_is_logged_recorded_and_unlocked(tmp_path: Path) -> None:
    m = Machine(tmp_path)
    m.tick()
    (log,) = m.runs()
    first, *rest = log.read_text().splitlines()
    assert first.endswith("trigger=a") and rest[0] == f"home={tmp_path}/minetl-runs/home-edition"
    assert f"record-run --state {m.state} --log {log} --exit-code 3" in (tmp_path / "uv.calls").read_text()
    assert not (m.state / "lock").exists()


def test_nothing_due_or_a_job_already_running_does_nothing(tmp_path: Path) -> None:
    m = Machine(tmp_path)
    m.tick(trigger="")
    assert not m.runs()
    (tmp_path / "processes").write_text("uv run minetl job ingest --home /x/home-edition --init\n")
    m.tick()
    assert not m.runs()
    (tmp_path / "processes").write_text("uv run minetl job ingest --no-publish --home /x/home\n")
    m.tick()
    assert len(m.runs()) == 1


def test_a_held_lock_stops_a_second_run_and_a_stale_one_is_cleared(tmp_path: Path) -> None:
    m = Machine(tmp_path)
    (m.state / "lock").mkdir(parents=True)
    holder = subprocess.Popen(["bash", "-c", "exec -a minetl-edition-cron sleep 30"])
    try:
        (m.state / "lock" / "pid").write_text(str(holder.pid))
        (m.bin / "ps").unlink()  # the holder is looked up with /bin/ps; no other Job is running
        m.stub(m.bin / "ps", "true")
        m.tick()
        assert not m.runs()
    finally:
        holder.kill()
        holder.wait()
    m.tick()  # the pid is dead now
    assert len(m.runs()) == 1


def test_only_the_newest_thirty_logs_are_kept(tmp_path: Path) -> None:
    m = Machine(tmp_path)
    m.logs.mkdir(parents=True)
    for n in range(35):
        (m.logs / f"edition-20260101T0000{n:02d}Z.log").write_text("old\n")
    (m.logs / "edition-launchd.log").write_text("kept\n")
    m.tick()
    assert len(m.runs()) == 30
    assert (m.logs / "edition-launchd.log").exists()
