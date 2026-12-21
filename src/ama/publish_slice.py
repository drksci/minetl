"""Hugging Face vertical slice (SPEC-HF.md, task H0): publish a small fixture to a PRIVATE
scratch dataset in one commit, then read it back pinned to that commit.

Run: `HF_TOKEN=... uv run --with huggingface_hub python -m ama.publish_slice`
Without HF_TOKEN it only builds the fixture and prints its aggregates.
Prints aggregates and hashes, never rows and never the token.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import duckdb

from ama import config, transform

BBOX = (143.7, -16.6, 144.4, -15.9)  # Palmer River, Queensland
REPO_NAME = "ama-slice-test"

CARD = """---
license: other
pretty_name: AMA slice test (Palmer River fixture)
configs:
- config_name: sites
  data_files: sites/*.parquet
- config_name: site_members
  data_files: site_members/*.parquet
- config_name: silver
  data_files: silver/*/*.parquet
---
# AMA slice test

A private scratch dataset proving the publish path of the Abandoned Mines Atlas. It holds
the gold sites inside {bbox}, the source rows they were built from, and nothing else.
Only sources whose licence is confirmed and allows redistribution are included:
{sources}. Not for use; the real datasets are described in the project's SPEC-HF.md.
"""


def publishable(source: dict) -> bool:
    """The licence gate: confirmed evidence AND redistribution allowed."""
    return bool(source.get("redistribute")) and source.get("licence_evidence") == "confirmed"


def build(out: Path) -> dict:
    """Write the fixture under `out`; return {relative path: rows}."""
    ok = sorted(s for s, v in config.sources().items() if publishable(v))
    con = duckdb.connect()
    con.execute("CREATE TABLE ok AS SELECT unnest(?) AS source_id", [ok])
    g = str(config.DATA / "gold")
    con.execute(f"CREATE VIEW m AS SELECT * FROM read_parquet('{g}/site_members.parquet')")
    # a site is kept only if every one of its member rows comes from a publishable source
    con.execute(
        f"""CREATE TABLE s AS SELECT * FROM read_parquet('{g}/sites/*/*.parquet')
        WHERE lon BETWEEN {BBOX[0]} AND {BBOX[2]} AND lat BETWEEN {BBOX[1]} AND {BBOX[3]}
          AND ama_id NOT IN (SELECT ama_id FROM m WHERE source_id NOT IN (SELECT source_id FROM ok))"""
    )
    tables = {
        "sites/sites.parquet": "SELECT * FROM s ORDER BY ama_id",
        "site_members/site_members.parquet": "SELECT * FROM m WHERE ama_id IN (SELECT ama_id FROM s) ORDER BY ama_id, site_uid",
    }
    members = con.execute(
        "SELECT DISTINCT source_id FROM m WHERE ama_id IN (SELECT ama_id FROM s) ORDER BY 1"
    ).fetchall()
    for (sid,) in members:
        files = str(config.DATA / "silver" / sid / "*.parquet")
        tables[f"silver/{sid}/silver.parquet"] = (
            f"SELECT * FROM read_parquet('{files}') WHERE site_uid IN "
            "(SELECT site_uid FROM m WHERE ama_id IN (SELECT ama_id FROM s)) ORDER BY site_uid"
        )
    rows = {}
    for rel, sql in tables.items():
        table = con.sql(sql).to_arrow_table()
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(transform.to_parquet(table))
        rows[rel] = table.num_rows
    (out / "README.md").write_text(CARD.format(bbox=list(BBOX), sources=", ".join(s for (s,) in members)))
    return rows


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def publish(staged: Path, rows: dict, token: str) -> dict:
    from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download

    api = HfApi(token=token)
    who = api.whoami()
    access = (who.get("auth") or {}).get("accessToken") or {}
    report = {"account": who.get("name"), "account_type": who.get("type"), "token_role": access.get("role")}
    repo = f"{os.environ.get('AMA_HF_NAMESPACE') or who['name']}/{REPO_NAME}"
    api.create_repo(repo, repo_type="dataset", private=True, exist_ok=True)
    info = api.dataset_info(repo)
    report.update(repo=repo, private=info.private)
    assert info.private, "refusing to publish: the scratch dataset is not private"
    head = info.sha

    files = sorted(p.relative_to(staged).as_posix() for p in staged.rglob("*") if p.is_file())
    remote = {f.path: f for f in api.get_paths_info(repo, files, repo_type="dataset", revision=head)}

    def same(rel: str) -> bool:
        r = remote.get(rel)
        if r is None:
            return False
        data = (staged / rel).read_bytes()
        return r.lfs.sha256 == hashlib.sha256(data).hexdigest() if r.lfs else r.blob_id == git_blob_id(data)

    changed = [rel for rel in files if not same(rel)]
    report["files"], report["changed"] = len(files), len(changed)
    if changed:
        ops = [CommitOperationAdd(path_in_repo=rel, path_or_fileobj=str(staged / rel)) for rel in changed]
        commit = api.create_commit(
            repo, ops, commit_message="Slice: Palmer River fixture", repo_type="dataset", parent_commit=head
        )
        new = commit.oid
        api.create_tag(repo, tag=f"slice-{new[:12]}", revision=new, repo_type="dataset", exist_ok=True)
    else:
        new = head
    report["commit"] = new

    # A writer holding an old parent must be refused and nothing written. Probed on every run
    # with a fresh operation against the oldest commit, so it does not depend on this run
    # having changed anything.
    history = api.list_repo_commits(repo, repo_type="dataset")
    if len(history) > 1:
        probe = CommitOperationAdd(path_in_repo="stale-probe.txt", path_or_fileobj=b"must never be written\n")
        try:
            api.create_commit(
                repo, [probe], commit_message="stale", repo_type="dataset", parent_commit=history[-1].commit_id
            )
            report["stale_parent_refused"] = False
        except Exception as e:  # noqa: BLE001 - any refusal passes; class and message are reported
            report["stale_parent_refused"] = True
            report["stale_parent_error"] = f"{type(e).__name__}: {str(e).splitlines()[0][:120]}"
        after = api.dataset_info(repo)
        report["head_unchanged_after_stale"] = after.sha == new
        report["probe_absent"] = not api.file_exists(repo, "stale-probe.txt", repo_type="dataset", revision=after.sha)

    # read back, pinned to the commit: DuckDB over hf://, then the bytes
    con = duckdb.connect()
    con.execute("CREATE SECRET hf (TYPE huggingface, TOKEN ?)", [token])
    back = {rel: con.execute(f"SELECT count(*) FROM 'hf://datasets/{repo}@{new}/{rel}'").fetchone()[0] for rel in rows}
    report["rows_local"], report["rows_remote"] = rows, back
    report["rows_match"] = back == rows
    with tempfile.TemporaryDirectory() as d:
        got = {
            rel: sha256(Path(hf_hub_download(repo, rel, repo_type="dataset", revision=new, local_dir=d, token=token)))
            for rel in files
        }
    report["bytes_match"] = all(got[rel] == sha256(staged / rel) for rel in files)
    return report


def main() -> int:
    with tempfile.TemporaryDirectory() as d:
        staged = Path(d)
        rows = build(staged)
        hashes = {rel: sha256(staged / rel)[:12] for rel in rows}
        token = os.environ.get("HF_TOKEN", "")
        if not token:
            print(
                json.dumps({"built": rows, "sha256": hashes, "published": False, "why": "HF_TOKEN not set"}, indent=1)
            )
            return 0
        report = publish(staged, rows, token)
    print(json.dumps(report, indent=1))
    ok = all(
        report.get(k, True)
        for k in ("rows_match", "bytes_match", "stale_parent_refused", "head_unchanged_after_stale", "probe_absent")
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
