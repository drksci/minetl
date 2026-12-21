"""The weekly sync as a Hugging Face scheduled Job (DECISIONS D92; docs/SPEC-HF.md section 4).

    python -m ama.job run                  # inside the Job container (see boot_command)
    python -m ama.job schedule [--run-now] # create or replace the scheduled Job; needs HF_TOKEN
    python -m ama.job command              # print the container command, for review

The Job starts in a clean container with only `HF_TOKEN` (a Job secret). It needs no GitHub token:
the code comes from a bundle in the private work bucket (`code/latest.json`, written by
`python -m ama.publish push-code`). `run` then, in order:

1. restores the latest edition's data from the Hub into data/ (bronze, silver, gold, manifests: what
   change detection and keep-last-good need);
2. restores the raw/ + .cocoindex_db/ cache from the work bucket, only if it was saved for that same
   edition (SPEC section 5: the two are restored together or not at all);
3. fetch -> pipeline -> gold -> explore -> licences -> checks;
4. publishes an edition: to `main` when clean, to a `drift-<id>` branch when checks wrote
   drift-report.md; nothing on error;
5. saves the cache when it matches what is now on `main`, and writes the run's status to the work
   bucket (status/last-run.json and status/runs/<time>.json) and to the log.

A source that fails to fetch does not stop the run: its raw/ and data stay as they were (last good)
and the rest is published. The fetcher reports failures by exit code 3 and a line
"<id>: FETCH FAILED"; a per-source summary JSON (AMA_FETCH_SUMMARY, default fetch-summary.json) is
read when the fetcher writes one. Any other failing step is an error and publishes nothing.
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import io
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from typing import Any, Callable

from . import config, publish

BUILD_STEPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("pipeline", ("-m", "ama.pipeline")),
    ("gold", ("-m", "ama.gold")),
    ("explore", ("-m", "ama.explore")),
    ("licences", ("-m", "ama.licences")),
    ("checks", ("-m", "ama.checks")),
)
FETCH = ("fetch", ("-m", "ama.fetch"))
FAILED_LINE = re.compile(r"^(?P<sid>[a-z0-9_]+): FETCH FAILED", re.M)
CACHE_TAR, CACHE_META = "cache/state.tar.gz", "cache/state.json"


class Stop(RuntimeError):
    """A step failed: publish nothing."""


# --------------------------------------------------------------------------------------------------
# Steps
# --------------------------------------------------------------------------------------------------

def subprocess_runner(root: pathlib.Path) -> Callable[[str, tuple[str, ...]], tuple[int, str]]:
    def run(name: str, args: tuple[str, ...]) -> tuple[int, str]:
        print(f"::step {name}", flush=True)
        p = subprocess.run([sys.executable, *args], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(p.stdout, end="", flush=True)
        return p.returncode, p.stdout
    return run


def fetch_outcome(rc: int, output: str, summary: pathlib.Path, sources: list[str]) -> dict[str, str]:
    """Status per source: ok | unchanged | failed-kept-last-good. Raises Stop if the fetcher itself broke.

    Accepts the fetcher's summary JSON when present ({"sources": {id: {"status": ...}}}, {id: status}
    or [{"source_id", "status"}]), otherwise exit code 3 plus the "<id>: FETCH FAILED" lines.
    """
    if summary.exists():
        raw = json.loads(summary.read_text())
        if isinstance(raw, dict) and "sources" in raw:
            raw = raw["sources"]
        if isinstance(raw, list):
            raw = {r["source_id"]: r for r in raw}
        out = {}
        for sid, v in raw.items():
            status = v.get("status") if isinstance(v, dict) else v
            out[sid] = "failed-kept-last-good" if "fail" in str(status) else str(status)
        return out
    if rc not in (0, 3):
        raise Stop(f"fetch exited {rc}: the fetcher itself failed")
    failed = set(FAILED_LINE.findall(output))
    if rc == 3 and not failed:
        raise Stop("fetch exited 3 but named no failed source")
    return {sid: ("failed-kept-last-good" if sid in failed else "ok") for sid in sources}


def cold_if_raw_missing(root: pathlib.Path, log: Callable = print) -> bool:
    """SPEC section 5's guard refuses a warm run when a built source has no raw/ (a failed fetch with no
    cache). Go cold instead, so one failed source never blocks the rest: a cold run rebuilds the fetched
    sources and leaves the others' last-good Parquet alone. Returns True if the state was dropped."""
    db = root / ".cocoindex_db"
    if not db.exists():
        return False
    missing = [sid for sid in sorted(config.all_sources())
               if (root / "data" / ("silver_features" if config.entity(config.all_sources()[sid]) == "feature" else "silver") / sid).is_dir()
               and not (root / "raw" / sid).is_dir()]
    if missing:
        log(f"job: no raw/ for {missing}; dropping .cocoindex_db so the pipeline runs cold")
        shutil.rmtree(db)
        return True
    return False


# --------------------------------------------------------------------------------------------------
# The raw/ + .cocoindex_db/ cache in the work bucket
# --------------------------------------------------------------------------------------------------

@dataclasses.dataclass
class BucketCache:
    api: Any
    bucket: str
    root: pathlib.Path
    log: Callable = print

    def restore(self, edition: str | None) -> bool:
        if not edition:
            return False
        with tempfile.TemporaryDirectory() as d:
            meta = pathlib.Path(d) / "state.json"
            self.api.download_bucket_files(self.bucket, [(CACHE_META, str(meta))])
            if not meta.exists() or json.loads(meta.read_text()).get("edition") != edition:
                self.log(f"job: no cache saved for edition {edition}; the pipeline runs cold")
                return False
            tar = pathlib.Path(d) / "state.tar.gz"
            self.api.download_bucket_files(self.bucket, [(CACHE_TAR, str(tar))], raise_on_missing_files=True)
            for name in ("raw", ".cocoindex_db"):
                shutil.rmtree(self.root / name, ignore_errors=True)
            with tarfile.open(tar) as t:
                t.extractall(self.root, filter="data")
        self.log(f"job: restored raw/ and .cocoindex_db/ for edition {edition}")
        return True

    def save(self, edition: str) -> None:
        with tempfile.TemporaryDirectory() as d:
            tar = pathlib.Path(d) / "state.tar.gz"
            with tarfile.open(tar, "w:gz") as t:
                for name in ("raw", ".cocoindex_db"):
                    if (self.root / name).exists():
                        t.add(self.root / name, arcname=name)
            meta = json.dumps({"edition": edition}).encode()
            self.api.batch_bucket_files(self.bucket, add=[(str(tar), CACHE_TAR), (meta, CACHE_META)])
            self.log(f"job: saved cache for edition {edition} ({tar.stat().st_size} bytes)")


# --------------------------------------------------------------------------------------------------
# The run
# --------------------------------------------------------------------------------------------------

def _no_edition(e: Exception) -> bool:
    return type(e).__name__ in ("EntryNotFoundError", "RemoteEntryNotFoundError", "RepositoryNotFoundError", "RevisionNotFoundError")


def code_commit(root: pathlib.Path) -> str | None:
    p = root / ".code.json"
    if p.exists():
        return json.loads(p.read_text()).get("commit")
    return os.environ.get("AMA_CODE_COMMIT")


def run(api: Any, cfg: dict, *, root: pathlib.Path | None = None, runner: Callable | None = None, cache: Any = None,
        pull_fn: Callable = publish.pull, stage_fn: Callable = publish.stage, publisher: Any = None,
        now: dt.datetime | None = None, log: Callable = print) -> dict:
    """One sync. Returns the status record (also written to the work bucket by `main`)."""
    root = pathlib.Path(root or config.ROOT)
    now = now or dt.datetime.now(dt.timezone.utc)
    runner = runner or subprocess_runner(root)
    cache = cache if cache is not None else BucketCache(api, cfg["work_bucket"], root, log)
    publisher = publisher or publish.Publisher(api, cfg, log=log)
    status: dict[str, Any] = {"started_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "code_commit": code_commit(root),
                              "steps": [], "sources": {}, "outcome": "error"}
    try:
        try:
            restored = pull_fn(api, cfg, root / "data", roles=("registry", "sources", "restricted"), log=log)
            status["restored_edition"] = restored["edition"]
        except Exception as e:  # noqa: BLE001
            if not _no_edition(e):
                raise Stop(f"could not restore the latest edition: {type(e).__name__}: {e}") from e
            log("job: no edition on the Hub yet; building on the data in the code bundle")
            status["restored_edition"] = None
        warm = cache.restore(status["restored_edition"])

        summary = pathlib.Path(os.environ.get("AMA_FETCH_SUMMARY", root / "fetch-summary.json"))
        summary.unlink(missing_ok=True)
        rc, out = runner(*FETCH)
        status["steps"].append({"step": "fetch", "rc": rc})
        status["sources"] = fetch_outcome(rc, out, summary, sorted(config.all_sources()))
        failed = sorted(s for s, v in status["sources"].items() if v.startswith("failed"))
        if failed:
            log(f"job: fetch failed for {failed}; their last-good data is kept and the rest is published")
        if cold_if_raw_missing(root, log):
            warm = False
        status["cache"] = "warm" if warm else "cold"

        (root / "drift-report.md").unlink(missing_ok=True)
        for name, args in BUILD_STEPS:
            rc, _ = runner(name, args)
            status["steps"].append({"step": name, "rc": rc})
            if rc != 0:
                raise Stop(f"{name} exited {rc}")

        drift_report = root / "drift-report.md"
        drift = drift_report.exists()
        if drift:
            status["drift_report"] = drift_report.read_text()
        staged = stage_fn(root / "data", cfg)
        report = publisher.publish(staged, branch="drift" if drift else "main", now=now,
                                   run={"sources": status["sources"], "steps": status["steps"]}, code_commit=status["code_commit"])
        status["publish"] = report
        if drift:
            status["outcome"] = "drift"
        else:
            status["outcome"] = "published" if report.get("published") else "unchanged"
            # the cache is saved only when it matches what main now holds (see BucketCache)
            if report.get("published"):
                cache.save(report["edition"])
            elif not warm and status["restored_edition"]:
                cache.save(status["restored_edition"])
    except Exception as e:  # noqa: BLE001 - every failure becomes a status record; nothing is published
        status["outcome"] = "error"
        status["error"] = f"{type(e).__name__}: {e}"
    status["finished_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return status


def report_status(api: Any, cfg: dict, status: dict, log: Callable = print) -> None:
    """The run's status in the work bucket and the log; a GitHub issue only if a token was given."""
    body = (json.dumps(status, indent=1, sort_keys=True) + "\n").encode()
    stamp = status["started_at"].replace(":", "")
    try:
        api.batch_bucket_files(cfg["work_bucket"], add=[(body, "status/last-run.json"), (body, f"status/runs/{stamp}.json")])
    except Exception as e:  # noqa: BLE001 - the log below still carries it
        log(f"job: could not write the status file: {type(e).__name__}")
    failed = sorted(s for s, v in status.get("sources", {}).items() if v.startswith("failed"))
    log(f"job: outcome={status['outcome']} edition={(status.get('publish') or {}).get('edition')} failed_sources={failed}"
        + (f" error={status['error']}" if status.get("error") else ""))
    token, repo = os.environ.get("GH_TOKEN"), os.environ.get("AMA_GITHUB_REPO")
    if token and repo and (status["outcome"] in ("error", "drift") or failed):
        title = {"error": "Sync failed", "drift": "Source drift detected"}.get(status["outcome"], "Sources failed to fetch")
        text = f"Hugging Face Job run of {status['started_at']}: outcome {status['outcome']}, failed sources {failed}.\n\n" \
               + (status.get("error") or "") + "\n\n" + (status.get("drift_report") or "")
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}/issues", method="POST",
                                     data=json.dumps({"title": f"{title} {status['started_at'][:10]}", "body": text}).encode(),
                                     headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
        try:
            urllib.request.urlopen(req, timeout=30).close()
        except Exception as e:  # noqa: BLE001
            log(f"job: could not open the GitHub issue: {type(e).__name__}")


# --------------------------------------------------------------------------------------------------
# The container command and the schedule
# --------------------------------------------------------------------------------------------------

BOOT_PY = """\
import hashlib, json, os
from huggingface_hub import download_bucket_files
b = os.environ["AMA_WORK_BUCKET"]
download_bucket_files(b, [("code/latest.json", "/tmp/latest.json")], raise_on_missing_files=True)
p = json.load(open("/tmp/latest.json"))
download_bucket_files(b, [(p["path"], "/tmp/code.tar.gz")], raise_on_missing_files=True)
assert hashlib.sha256(open("/tmp/code.tar.gz", "rb").read()).hexdigest() == p["sha256"], "code bundle does not match its pointer"
print("code bundle", p["commit"])
"""


def boot_command() -> list[str]:
    """The container command: fetch the code bundle with HF_TOKEN, unpack, install, run."""
    script = "\n".join([
        "set -euo pipefail",
        "pip install --quiet --disable-pip-version-check uv",
        f"uv run --no-project --quiet --with 'huggingface-hub>=2.7' python -c {shlex.quote(BOOT_PY)}",
        "mkdir -p /ama && tar -xzf /tmp/code.tar.gz -C /ama && cp /tmp/latest.json /ama/.code.json",
        "cd /ama && uv sync --frozen --group hub --quiet",
        "exec uv run --frozen --group hub python -m ama.job run",
    ])
    return ["bash", "-c", script]


def schedule(api: Any, cfg: dict, token: str, *, run_now: bool = False, log: Callable = print) -> dict:
    """Create the scheduled Job, replacing any earlier one of the same name. The token goes in as a Job secret."""
    job = cfg["job"]
    for old in api.list_scheduled_jobs(labels={"app": job["name"]}):
        api.delete_scheduled_job(scheduled_job_id=old.id)
        log(f"job: removed the earlier scheduled Job {old.id}")
    sj = api.create_scheduled_job(
        image=job["image"], command=boot_command(), schedule=job["schedule"], flavor=job["flavor"], timeout=job["timeout"],
        concurrency=False, env={"AMA_WORK_BUCKET": cfg["work_bucket"], "PYTHONUNBUFFERED": "1"},
        secrets={"HF_TOKEN": token}, name=job["name"], labels={"app": job["name"]},
    )
    out = {"scheduled_job": sj.id, "schedule": job["schedule"], "flavor": job["flavor"], "timeout": job["timeout"]}
    log(f"job: scheduled {sj.id} ({job['schedule']} UTC, {job['flavor']}, timeout {job['timeout']})")
    if run_now:
        info = api.trigger_scheduled_job(scheduled_job_id=sj.id)
        out["triggered"] = info.id
        log(f"job: triggered one run now: {info.id}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ama.job")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("command")
    sc = sub.add_parser("schedule")
    sc.add_argument("--run-now", action="store_true")
    a = ap.parse_args(argv)
    cfg = publish.load_config()
    if a.cmd == "command":
        print(json.dumps(boot_command(), indent=1))
        return 0
    token = os.environ.get("HF_TOKEN")
    if not token:
        print("HF_TOKEN is not set", file=sys.stderr)
        return 2
    from huggingface_hub import HfApi
    api = HfApi()
    if a.cmd == "schedule":
        print(json.dumps(schedule(api, cfg, token, run_now=a.run_now), indent=1))
        return 0
    status = run(api, cfg)
    report_status(api, cfg, status)
    return 1 if status["outcome"] == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
