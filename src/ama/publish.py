"""Publish an edition to Hugging Face, and read one back (docs/SPEC-HF.md sections 2, 5 and 7).

    python -m ama.publish plan                       # what would be published and where; no network
    python -m ama.publish create-repos               # the dataset repositories and the work bucket (D91, D92)
    python -m ama.publish push-code --bundle F --commit SHA   # the code bundle the Job runs (D92)
    python -m ama.publish publish [--branch B]       # stage data/, publish one edition
    python -m ama.publish pull [--roles registry,sources] [--into DIR]   # the latest edition into data/

Every repository id comes from `catalog/publish.yaml`. The token is read from `HF_TOKEN` by
`huggingface_hub` and never printed. Output is aggregates, never rows.

How a publish works:

1. `stage()` maps the local data tree to repository paths (`LAYOUT`), applies the licence gate
   (`destination()`) per source, and generates the sources table, the manifests table and the dataset
   cards. Nothing is written yet.
2. For each repository: read the head commit once, list its files at that commit, and keep only
   staged files whose hash differs, plus deletions of files the build no longer has. If anything
   changed, make exactly **one** `create_commit` with `parent_commit=<head>`; the Hub refuses it
   (HTTP 412) if someone else moved the branch in between.
3. If any repository changed, write `editions/<id>.json` **last**, to the registry, listing every
   repository's commit and every file's hash and row count; on `main` also `editions/latest.json`.
   Then tag each repository `edition-<id>`. A run that changes nothing makes no commit at all.

Drift runs publish to a branch `drift-<id>` of each changed repository instead of `main`, with the
manifest on the registry's branch and no tags; `main` and `editions/latest.json` stay as they were.
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import fnmatch
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
from typing import Any, Callable, Iterable

import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from . import config, transform

CONFIG_PATH = config.CATALOG / "publish.yaml"
GENERATED = "generated"  # Entry.source for files made by stage(), never restored by pull()
NEUTRAL = "*"  # Entry.source for files that hold rows from every source (gold, shared tables)


class GateError(PermissionError):
    """Something that may not be published publicly was about to be."""


# --------------------------------------------------------------------------------------------------
# Configuration and the licence gate
# --------------------------------------------------------------------------------------------------

def load_config(path: pathlib.Path | None = None) -> dict:
    return yaml.safe_load((path or CONFIG_PATH).read_text())


def overrides(cfg: dict) -> dict[str, dict]:
    """The licence overrides by source id. Each needs a date, who decided and a reason (D93)."""
    out = {}
    for o in cfg.get("licence_overrides") or []:
        missing = [k for k in ("source", "decided", "by", "reason") if not o.get(k)]
        if missing:
            raise ValueError(f"licence override {o!r} lacks {missing}")
        out[o["source"]] = o
    return out


def destination(source_id: str, src: dict, overrides_: dict[str, dict]) -> str:
    """The licence gate (SPEC-HF section 7): "public" or "restricted".

    Public only if the catalogue entry has `redistribute: true` and `licence_evidence: confirmed`.
    An owner override (catalog/publish.yaml, D93) may stand in for the evidence condition of one
    named source; nothing stands in for `redistribute: true`.
    """
    if src.get("redistribute") is not True:
        return "restricted"
    if src.get("licence_evidence") == "confirmed":
        return "public"
    return "public" if source_id in overrides_ else "restricted"


# --------------------------------------------------------------------------------------------------
# Layout: local data tree <-> repository paths
# --------------------------------------------------------------------------------------------------
# Repository paths equal the local paths (gold under data/gold, sources under data/), so a pull is a
# copy. SPEC-HF section 2 asked for hive folders (`country=AU/admin1=AU-QLD/`); they are not used
# because DuckDB lets a folder key override the column of the same name inside the file: gold rows
# with no region (admin1 NULL) read back as admin1 = '_', and four bronze sources have their own
# `source` column that a `source=` folder would overwrite. Tested with DuckDB 2.0.1; see the PR.

@dataclasses.dataclass(frozen=True)
class Rule:
    role: str  # registry | sources
    local: str  # glob relative to the data root, `*` never crosses `/`
    source_from: int | None  # index of the path part that is the source id, None = NEUTRAL


LAYOUT: tuple[Rule, ...] = (
    Rule("registry", "gold/**", None),
    Rule("sources", "bronze/*/*.parquet", 1),
    Rule("sources", "silver/*/*.parquet", 1),
    Rule("sources", "silver_features/*/*.parquet", 1),
    Rule("sources", "silver_full/*/*.parquet", 1),
    Rule("sources", "silver_full/*.json", None),
    Rule("sources", "manifests/*.json", None),  # source id is the file stem, see _source_of
)


def _glob_re(pattern: str) -> re.Pattern:
    """A path glob where `*` matches within one folder and `**` across folders (as the Hub's data_files)."""
    out = ""
    i = 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r"\Z")


def glob_match(pattern: str, path: str) -> bool:
    return bool(_glob_re(pattern).match(path))


def repo_path(rule: Rule, rel: str) -> str:
    """Repository path of a local file (relative to the data root)."""
    return rel[len("gold/"):] if rule.role == "registry" else rel


def local_path(role: str, path: str) -> str:
    """Inverse of repo_path: where a repository file goes under the data root."""
    return f"gold/{path}" if role == "registry" else path


def _source_of(rule: Rule, rel: str) -> str:
    parts = rel.split("/")
    if rule.local == "manifests/*.json":
        return parts[-1][: -len(".json")]
    return parts[rule.source_from] if rule.source_from is not None else NEUTRAL


# --------------------------------------------------------------------------------------------------
# Staging
# --------------------------------------------------------------------------------------------------

@dataclasses.dataclass
class Entry:
    path: str  # path in the repository
    sha256: str
    size: int
    source: str  # a source id, NEUTRAL or GENERATED
    local: pathlib.Path | None = None
    data: bytes | None = None
    rows: int | None = None

    def body(self) -> bytes:
        return self.data if self.data is not None else self.local.read_bytes()


def _entry(path: str, source: str, *, local: pathlib.Path | None = None, data: bytes | None = None) -> Entry:
    raw = data if data is not None else local.read_bytes()
    rows = None
    if path.endswith(".parquet"):
        rows = pq.ParquetFile(io.BytesIO(raw)).metadata.num_rows
    return Entry(path, hashlib.sha256(raw).hexdigest(), len(raw), source, local=local, data=data, rows=rows)


@dataclasses.dataclass
class Staged:
    repos: dict[str, dict[str, Entry]]  # role -> path -> entry
    decisions: dict[str, str]  # source id -> public | restricted
    cfg: dict

    def digest(self) -> str:
        """Content id of the whole build: changes iff some staged byte or path changes."""
        h = hashlib.sha256()
        for role in sorted(self.repos):
            for path in sorted(self.repos[role]):
                h.update(f"{role}\t{path}\t{self.repos[role][path].sha256}\n".encode())
        return h.hexdigest()


def stage(data_root: pathlib.Path | None = None, cfg: dict | None = None, sources: dict[str, dict] | None = None) -> Staged:
    """Map the local data tree to repositories, apply the gate, add generated tables and cards."""
    data_root = pathlib.Path(data_root or config.DATA)
    cfg = cfg or load_config()
    sources = sources if sources is not None else config.all_sources()
    ov = overrides(cfg)
    unknown = sorted(set(ov) - set(sources))
    if unknown:
        raise ValueError(f"licence overrides name sources not in the catalogue: {unknown}")
    decisions = {sid: destination(sid, src, ov) for sid, src in sorted(sources.items())}
    repos: dict[str, dict[str, Entry]] = {"registry": {}, "sources": {}, "restricted": {}}

    for path in sorted(p for p in data_root.rglob("*") if p.is_file()):
        rel = path.relative_to(data_root).as_posix()
        rule = next((r for r in LAYOUT if glob_match(r.local, rel)), None)
        if rule is None:
            continue
        sid = _source_of(rule, rel)
        if rule.local == "manifests/*.json" and sid not in sources:
            continue  # data/manifests/<x>.json that is not a source manifest
        if sid != NEUTRAL and sid not in decisions:
            decisions[sid] = destination(sid, {}, ov)  # data of a source the catalogue no longer has: restricted
        role = rule.role
        if sid != NEUTRAL and decisions[sid] == "restricted":
            role = "restricted"
        repos[role][repo_path(rule, rel)] = _entry(repo_path(rule, rel), sid, local=path)

    # Gold and the shared tables mix every source's rows. They may go to a public repository only if
    # every source with data in this build passes the gate. Filtering gold per source is not built.
    with_data = sorted({e.source for r in ("sources", "restricted") for e in repos[r].values()} - {NEUTRAL, GENERATED})
    held_back = [s for s in with_data if decisions.get(s) != "public"]
    if held_back and repos["registry"]:
        raise GateError(
            f"gold holds rows from sources the licence gate keeps out of public repositories: {held_back}. "
            "Remove them from the build, or record an owner override in catalog/publish.yaml (it cannot lift redistribute: false)."
        )

    if repos["registry"]:
        sources_tbl = sources_table(sources, decisions, ov)
        repos["registry"]["sources/sources.parquet"] = _entry("sources/sources.parquet", GENERATED, data=transform.to_parquet(sources_tbl))
    man = manifests_table(data_root, sources, decisions)
    if man is not None:
        repos["sources"]["manifests/manifests.parquet"] = _entry("manifests/manifests.parquet", GENERATED, data=transform.to_parquet(man))
    staged = Staged({k: v for k, v in repos.items() if v}, decisions, cfg)
    for role, files in staged.repos.items():
        files["README.md"] = _entry("README.md", GENERATED, data=card(role, files, sources, decisions, ov, cfg).encode())
    return staged


SOURCE_FIELDS = (
    "title", "entity", "publisher", "country", "admin1", "url", "licence", "licence_url", "licence_evidence",
    "licence_checked", "licence_statement", "licence_statement_url", "attribution",
)


def sources_table(sources: dict[str, dict], decisions: dict[str, str], ov: dict[str, dict]) -> pa.Table:
    """The licence bibliography as a table (SPEC-HF section 2, config `sources`), one row per source."""
    cols: dict[str, list] = {"source_id": []}
    for f in SOURCE_FIELDS:
        cols[f] = []
    cols.update(redistribute=[], published_as=[], licence_override=[])
    for sid in sorted(sources):
        src = sources[sid]
        cols["source_id"].append(sid)
        for f in SOURCE_FIELDS:
            v = src.get(f, "site" if f == "entity" else None)
            cols[f].append(None if v is None else str(v))
        cols["redistribute"].append(bool(src.get("redistribute")))
        cols["published_as"].append(decisions[sid])
        o = ov.get(sid)
        cols["licence_override"].append(f"{o.get('decision', '')} {o['decided']} ({o['by']}): {' '.join(str(o['reason']).split())}".strip() if o else None)
    return pa.table(cols)


def manifests_table(data_root: pathlib.Path, sources: dict[str, dict], decisions: dict[str, str]) -> pa.Table | None:
    """Source manifests as a table (config `manifests`). Public sources only; the JSON files stay as they are."""
    rows = []
    for sid in sorted(sources):
        p = data_root / "manifests" / f"{sid}.json"
        if not p.exists() or decisions[sid] != "public":
            continue
        m = json.loads(p.read_text())
        rows.append({
            "source_id": sid, "fetched_at": m.get("fetched_at"), "content_sha256": m.get("content_sha256"),
            "rows": m.get("rows"), "sites": m.get("sites"), "url": m.get("url"),
            "manifest_json": json.dumps(m, sort_keys=True, ensure_ascii=False),
        })
    if not rows:
        return None
    schema = pa.schema([("source_id", pa.string()), ("fetched_at", pa.string()), ("content_sha256", pa.string()),
                        ("rows", pa.int64()), ("sites", pa.int64()), ("url", pa.string()), ("manifest_json", pa.string())])
    return pa.Table.from_pylist(rows, schema=schema)


# --------------------------------------------------------------------------------------------------
# Dataset cards
# --------------------------------------------------------------------------------------------------

def configs_for(role: str, paths: Iterable[str]) -> list[dict]:
    """One viewer config per table (SPEC-HF section 2), only for tables present in this build."""
    paths = sorted(paths)
    out: list[dict] = []

    def add(name: str, pattern: str) -> None:
        if any(glob_match(pattern, p) for p in paths):
            out.append({"config_name": name, "data_files": [{"split": "train", "path": pattern}]})

    if role == "registry":
        add("sites", "sites/*/*.parquet")
        add("site_members", "site_members.parquet")
        add("features", "features/*/*.parquet")
        add("sources", "sources/sources.parquet")
        for view in sorted({p.split("/")[1] for p in paths if p.startswith("views/") and p.endswith(".parquet")}):
            add(f"view_{view}", f"views/{view}/*/*.parquet")
    else:
        add("silver", "silver/*/*.parquet")
        add("silver_features", "silver_features/*/*.parquet")
        add("manifests", "manifests/manifests.parquet")
        for layer in ("bronze", "silver_full"):
            for sid in sorted({p.split("/")[1] for p in paths if p.startswith(f"{layer}/") and p.endswith(".parquet")}):
                add(f"{layer}_{sid}", f"{layer}/{sid}/*.parquet")
    return out


TITLES = {
    "registry": ("AMA: Abandoned Mines Atlas registry", "The golden records of mine sites and mineral occurrences built from Australian government open data, one row per real-world site, with the source rows each was built from, the workings and hazards linked to them, and the licence of every source."),
    "sources": ("AMA: source tables", "The per-source layers behind the AMA registry: bronze (every source row and column under its source name), silver (the canonical schema, one row per source record) and the manifest of each fetch."),
    "restricted": ("AMA: restricted source tables", "Source tables the licence gate keeps out of the public repositories. Private."),
}


def card(role: str, files: dict[str, Entry], sources: dict[str, dict], decisions: dict[str, str], ov: dict[str, dict], cfg: dict) -> str:
    """README.md with YAML `configs` and `license: other`, per-source licence and attribution (SPEC-HF 5).

    Deterministic: no dates of its own, so an unchanged build gives an unchanged card.
    """
    title, about = TITLES[role]
    configs = configs_for(role, files)
    present = sorted({e.source for e in files.values()} - {NEUTRAL, GENERATED})
    if role == "registry":
        present = sorted(s for s in sources if decisions[s] == "public")
    header = {
        "license": "other",
        "pretty_name": title,
        "language": ["en"],
        "tags": ["geospatial", "mining", "mineral-occurrences", "australia", "open-government-data"],
        "configs": configs,
    }
    other = cfg["repositories"]["sources" if role == "registry" else "registry"]["id"]
    lines = [
        "---",
        yaml.safe_dump(header, sort_keys=False, allow_unicode=True, width=1000).rstrip(),
        "---",
        f"# {title}",
        "",
        about,
        "",
        f"Built by the AMA pipeline; companion repository: [`{other}`](https://huggingface.co/datasets/{other}). "
        "Each edition is one commit and a tag `edition-<id>`; `editions/<id>.json` in the registry lists the commit "
        "of every repository, each file's SHA-256 and each table's row count. Pin a commit, never `main`:",
        "",
        "```sql",
        f"SELECT count(*) FROM 'hf://datasets/{cfg['repositories'][role]['id']}@<commit>/{configs[0]['data_files'][0]['path'] if configs else ''}';",
        "```",
        "",
        "## Tables",
        "",
        "| Config | Files |",
        "|---|---|",
    ]
    lines += [f"| `{c['config_name']}` | `{c['data_files'][0]['path']}` |" for c in configs]
    lines += [
        "",
        "## Licences and attribution",
        "",
        "This dataset combines sources with different licences, so it declares `license: other`. Every row "
        "carries the id of its source; the terms of that source govern it. This is a reading of published "
        "terms, not legal advice.",
        "",
        "| Source | Publisher | Licence | Evidence | Attribution |",
        "|---|---|---|---|---|",
    ]
    for sid in present:
        s = sources[sid]
        evidence = s.get("licence_evidence", "")
        if sid in ov and evidence != "confirmed":
            evidence += f" (published by owner decision {ov[sid].get('decision', '')} of {ov[sid]['decided']})"
        lic = f"[{s.get('licence')}]({s.get('licence_url')})" if s.get("licence_url") else str(s.get("licence"))
        lines.append(f"| `{sid}` | {s.get('publisher', '')} | {lic} | {evidence} | {' '.join(str(s.get('attribution', '')).split())} |")
    lines += [
        "",
        "## Safety",
        "",
        "Abandoned mines are dangerous: open shafts, unstable ground, bad air and water. A record here is not "
        "permission to enter land, and positions can be wrong by hundreds of metres.",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------------
# Publishing
# --------------------------------------------------------------------------------------------------

def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _lfs_sha(f: Any) -> str | None:
    lfs = getattr(f, "lfs", None)
    if lfs is None:
        return None
    return getattr(lfs, "sha256", None) or (lfs.get("sha256") if isinstance(lfs, dict) else None)


def same(remote: Any, entry: Entry) -> bool:
    """Whether a remote file (RepoFile) already holds the entry's bytes."""
    if remote is None:
        return False
    sha = _lfs_sha(remote)
    if sha:
        return sha == entry.sha256
    return getattr(remote, "blob_id", None) == git_blob_id(entry.body())


def managed(path: str) -> bool:
    """Files a publish may delete: everything but git's own and the edition manifests."""
    return not (path == ".gitattributes" or path.startswith("editions/"))


@dataclasses.dataclass
class RepoResult:
    role: str
    repo_id: str
    parent: str
    commit: str
    revision: str
    added: int = 0
    deleted: int = 0
    unchanged: int = 0

    @property
    def changed(self) -> bool:
        return self.commit != self.parent


def edition_id(staged: Staged, now: dt.datetime) -> str:
    return f"{now.strftime('%Y-%m-%d')}-{staged.digest()[:10]}"


class Publisher:
    """Publishes a Staged build. `api` is an `HfApi` (or a test double with the same methods)."""

    def __init__(self, api: Any, cfg: dict, *, add_op: Callable | None = None, delete_op: Callable | None = None, log: Callable = print):
        self.api, self.cfg, self.log = api, cfg, log
        if add_op is None or delete_op is None:
            from huggingface_hub import CommitOperationAdd, CommitOperationDelete
            add_op, delete_op = add_op or CommitOperationAdd, delete_op or CommitOperationDelete
        self.add_op, self.delete_op = add_op, delete_op

    def repo_id(self, role: str) -> str:
        return self.cfg["repositories"][role]["id"]

    @staticmethod
    def check_gate(role: str, repo_id: str, private: bool, staged: Staged) -> None:
        """The publisher's refusal (SPEC-HF 7), checked again at write time whatever `stage()` did: nothing
        the gate holds back goes to a repository the Hub reports as public."""
        if role == "restricted" and not private:
            raise GateError(f"{repo_id} must be private: it holds sources the licence gate keeps out of public repositories")
        if private:
            return
        files, decisions = staged.repos[role], staged.decisions
        bad = sorted({e.source for e in files.values() if e.source not in (NEUTRAL, GENERATED) and decisions.get(e.source) != "public"})
        if bad:
            raise GateError(f"refusing to publish sources {bad} to the public repository {repo_id}")
        if role == "registry":
            # gold mixes every source in the build: all of them must pass
            built = {e.source for fs in staged.repos.values() for e in fs.values()} - {NEUTRAL, GENERATED}
            mixed = sorted(s for s in built if decisions.get(s) != "public")
            if mixed:
                raise GateError(f"refusing to publish gold built with rows from {mixed} to the public repository {repo_id}")

    def publish(self, staged: Staged, *, branch: str = "main", now: dt.datetime | None = None, run: dict | None = None,
                code_commit: str | None = None) -> dict:
        """Publish one edition. Returns a report (aggregates only)."""
        now = now or dt.datetime.now(dt.timezone.utc)
        eid = edition_id(staged, now)
        drift = branch != "main"
        revision = f"drift-{eid}" if drift else "main"
        if "registry" not in staged.repos:
            raise ValueError("nothing to publish: the build has no gold layer")
        if "restricted" in staged.repos:
            self.api.create_repo(self.repo_id("restricted"), repo_type="dataset", private=True, exist_ok=True)

        # 1. read every head first, check the gate for all, before writing anything
        heads = {}
        for role in sorted(staged.repos):
            info = self.api.dataset_info(self.repo_id(role))
            self.check_gate(role, self.repo_id(role), bool(info.private), staged)
            heads[role] = info.sha
        if drift:
            refs = self.api.list_repo_refs(self.repo_id("registry"), repo_type="dataset")
            if any(b.name == revision for b in refs.branches):
                self.log(f"publish: {revision} already exists; this drift was proposed before")
                return {"edition": eid, "branch": revision, "digest": staged.digest(), "published": False, "already_proposed": True}

        # 2. one commit per repository, only with what changed
        results: dict[str, RepoResult] = {}
        for role in sorted(staged.repos):
            repo_id, head, files = self.repo_id(role), heads[role], staged.repos[role]
            remote = {f.path: f for f in self.api.list_repo_tree(repo_id, recursive=True, revision=head, repo_type="dataset") if hasattr(f, "blob_id")}
            add = [p for p in sorted(files) if not same(remote.get(p), files[p])]
            gone = [p for p in sorted(remote) if managed(p) and p not in files]
            res = RepoResult(role, repo_id, head, head, "main", len(add), len(gone), len(files) - len(add))
            if add or gone:
                if drift:
                    self.api.create_branch(repo_id, branch=revision, revision=head, repo_type="dataset", exist_ok=False)
                ops = [self.add_op(path_in_repo=p, path_or_fileobj=(str(files[p].local) if files[p].local else files[p].data)) for p in add]
                ops += [self.delete_op(path_in_repo=p) for p in gone]
                info = self.api.create_commit(
                    repo_id, ops, commit_message=f"Edition {eid}" + (" (drift, needs review)" if drift else ""),
                    repo_type="dataset", revision=revision, parent_commit=head,
                )
                res.commit, res.revision = info.oid, revision
            results[role] = res
            self.log(f"publish: {repo_id} added_or_changed={res.added} deleted={res.deleted} unchanged={res.unchanged} commit={res.commit[:12]}")

        report = {"edition": eid, "branch": revision, "digest": staged.digest(),
                  "repositories": {r.repo_id: {"changed": r.changed, "added": r.added, "deleted": r.deleted, "commit": r.commit} for r in results.values()}}

        # 3. the manifest, last. Skipped only when nothing changed and the latest manifest already names this content.
        reg = results["registry"]
        if not any(r.changed for r in results.values()) and self._latest_digest(reg.repo_id, reg.commit) == staged.digest():
            self.log("publish: nothing changed; no commit, no edition")
            report["published"] = False
            return report
        manifest = self.manifest(staged, eid, results, now=now, run=run, code_commit=code_commit, status="drift" if drift else "published")
        body = (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode()
        ops = [self.add_op(path_in_repo=f"editions/{eid}.json", path_or_fileobj=body)]
        if not drift:
            ops.append(self.add_op(path_in_repo="editions/latest.json", path_or_fileobj=body))
        if drift and not reg.changed:
            self.api.create_branch(reg.repo_id, branch=revision, revision=reg.commit, repo_type="dataset", exist_ok=False)
        info = self.api.create_commit(reg.repo_id, ops, commit_message=f"Edition {eid}: manifest", repo_type="dataset",
                                      revision=revision, parent_commit=reg.commit)
        report["manifest_commit"] = info.oid
        if not drift:
            for r in results.values():
                target = info.oid if r.role == "registry" else r.commit
                self.api.create_tag(r.repo_id, tag=f"edition-{eid}", revision=target, repo_type="dataset", exist_ok=True)
        report["published"] = True
        self.log(f"publish: edition {eid} on {revision}, manifest {info.oid[:12]}")
        return report

    def _latest_digest(self, repo_id: str, revision: str) -> str | None:
        try:
            m = read_manifest(self.api, repo_id, revision=revision)
        except Exception:  # noqa: BLE001 - no manifest yet (first edition), or unreadable: write one
            return None
        return m.get("digest")

    def manifest(self, staged: Staged, eid: str, results: dict[str, RepoResult], *, now: dt.datetime, run: dict | None,
                 code_commit: str | None, status: str) -> dict:
        return {
            "edition": eid,
            "status": status,
            "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "digest": staged.digest(),
            "code_commit": code_commit,
            "pipeline_version": pipeline_version(),
            "licence_gate": {"public": sorted(s for s, d in staged.decisions.items() if d == "public"),
                             "restricted": sorted(s for s, d in staged.decisions.items() if d != "public"),
                             "overrides": sorted(overrides(staged.cfg))},
            "repositories": {
                r.repo_id: {
                    "role": r.role, "revision": r.revision, "commit": r.commit, "parent": r.parent,
                    "files": {p: {"sha256": e.sha256, "size": e.size, **({"rows": e.rows} if e.rows is not None else {})}
                              for p, e in sorted(staged.repos[r.role].items())},
                    "tables": {c["config_name"]: sum(staged.repos[r.role][p].rows or 0 for p in staged.repos[r.role] if glob_match(c["data_files"][0]["path"], p))
                               for c in configs_for(r.role, staged.repos[r.role])},
                } for r in results.values()
            },
            "run": run or {},
        }


def read_manifest(api: Any, repo_id: str, *, edition: str = "latest", revision: str = "main") -> dict:
    with tempfile.TemporaryDirectory() as d:
        p = api.hf_hub_download(repo_id, f"editions/{edition}.json", repo_type="dataset", revision=revision, local_dir=d)
        return json.loads(pathlib.Path(p).read_text())


# --------------------------------------------------------------------------------------------------
# Pulling an edition back into data/
# --------------------------------------------------------------------------------------------------

def pull(api: Any, cfg: dict, into: pathlib.Path, *, roles: Iterable[str] = ("registry", "sources"), edition: str = "latest",
         log: Callable = print) -> dict:
    """Replace the managed parts of `into` (a data root) with an edition, verified by SHA-256.

    Everything is downloaded and checked in a temporary folder first; `into` is touched only when all
    files arrived intact. Generated files (cards, the sources and manifests tables) are not restored.
    """
    into = pathlib.Path(into)
    registry = cfg["repositories"]["registry"]["id"]
    man = read_manifest(api, registry, edition=edition)
    by_role = {v["role"]: (k, v) for k, v in man["repositories"].items()}
    roles = [r for r in roles if r in by_role]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        plan: list[tuple[pathlib.Path, str]] = []
        for role in roles:
            repo_id, entry = by_role[role]
            want = {p: f for p, f in entry["files"].items() if _restorable(role, p)}
            dest = tmp / role
            api.snapshot_download(repo_id, repo_type="dataset", revision=entry["commit"], local_dir=str(dest), allow_patterns=sorted(want))
            for p, f in want.items():
                got = dest / p
                if not got.is_file() or hashlib.sha256(got.read_bytes()).hexdigest() != f["sha256"]:
                    raise RuntimeError(f"pull: {repo_id}@{entry['commit'][:12]} {p} is missing or does not match the edition manifest")
                plan.append((got, local_path(role, p)))
        # remove local files of the managed layers that the edition does not have, then copy
        keep = {rel for _, rel in plan}
        for role in roles:
            for rule in (r for r in LAYOUT if r.role == role):
                for path in into.glob(rule.local.replace("**", "**/*")):
                    rel = path.relative_to(into).as_posix()
                    if path.is_file() and glob_match(rule.local, rel) and rel not in keep and _restorable(role, repo_path(rule, rel)):
                        if rule.local == "manifests/*.json" and path.stem not in config.all_sources():
                            continue
                        path.unlink()
        for got, rel in plan:
            (into / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(got, into / rel)
    log(f"pull: edition {man['edition']} ({', '.join(roles)}): {len(plan)} files into {into}")
    return {"edition": man["edition"], "files": len(plan), "commits": {by_role[r][0]: by_role[r][1]["commit"] for r in roles}}


def _restorable(role: str, path: str) -> bool:
    if path in ("README.md", "sources/sources.parquet", "manifests/manifests.parquet") or path.startswith("editions/"):
        return False
    return True


# --------------------------------------------------------------------------------------------------
# Repositories, the work bucket and the code bundle
# --------------------------------------------------------------------------------------------------

def create_repos(api: Any, cfg: dict, log: Callable = print) -> None:
    """Create the public dataset repositories and the private work bucket (D91, D92). Idempotent."""
    for role in ("registry", "sources"):
        r = cfg["repositories"][role]
        private = r["visibility"] != "public"
        api.create_repo(r["id"], repo_type="dataset", private=private, exist_ok=True)
        if bool(api.dataset_info(r["id"]).private) != private:
            api.update_repo_settings(r["id"], private=private, repo_type="dataset")
        log(f"repository {r['id']}: {'private' if private else 'public'}")
    api.create_bucket(cfg["work_bucket"], private=True, exist_ok=True)
    log(f"bucket {cfg['work_bucket']}: private")


def push_code(api: Any, cfg: dict, bundle: pathlib.Path, commit: str, log: Callable = print) -> str:
    """Upload a `git archive` of the code to the work bucket as code/<commit>.tar.gz and point code/latest.json at it."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("commit must be a full git SHA")
    dest = f"code/{commit}.tar.gz"
    pointer = json.dumps({"commit": commit, "path": dest, "sha256": hashlib.sha256(pathlib.Path(bundle).read_bytes()).hexdigest()}, sort_keys=True).encode()
    api.batch_bucket_files(cfg["work_bucket"], add=[(str(bundle), dest), (pointer, "code/latest.json")])
    log(f"code bundle {commit[:12]} -> {cfg['work_bucket']}/{dest}")
    return dest


def pipeline_version() -> int | None:
    """PIPELINE_VERSION, read from the source so that publishing does not import CocoIndex."""
    m = re.search(r"^PIPELINE_VERSION\s*=\s*(\d+)", (pathlib.Path(__file__).parent / "pipeline.py").read_text(), re.M)
    return int(m.group(1)) if m else None


# --------------------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------------------

def _api():
    from huggingface_hub import HfApi
    if not os.environ.get("HF_TOKEN"):
        raise SystemExit("HF_TOKEN is not set")
    return HfApi()


def describe(staged: Staged) -> dict:
    return {
        "digest": staged.digest()[:12],
        "gate": {d: sorted(s for s, v in staged.decisions.items() if v == d) for d in ("public", "restricted")},
        "repositories": {staged.cfg["repositories"][role]["id"]: {
            "files": len(files), "bytes": sum(e.size for e in files.values()),
            "tables": {c["config_name"]: sum(files[p].rows or 0 for p in files if glob_match(c["data_files"][0]["path"], p)) for c in configs_for(role, files)},
        } for role, files in staged.repos.items()},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ama.publish")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    sub.add_parser("create-repos")
    pc = sub.add_parser("push-code")
    pc.add_argument("--bundle", required=True, type=pathlib.Path)
    pc.add_argument("--commit", required=True)
    pb = sub.add_parser("publish")
    pb.add_argument("--branch", default="main", help="main, or drift to publish to a drift-<id> branch")
    pb.add_argument("--code-commit", default=os.environ.get("AMA_CODE_COMMIT"))
    pl = sub.add_parser("pull")
    pl.add_argument("--roles", default="registry,sources")
    pl.add_argument("--into", type=pathlib.Path, default=config.DATA)
    pl.add_argument("--edition", default="latest")
    a = ap.parse_args(argv)
    cfg = load_config()
    if a.cmd == "plan":
        print(json.dumps(describe(stage(cfg=cfg)), indent=1))
        return 0
    if a.cmd == "pull":
        from huggingface_hub import HfApi
        print(json.dumps(pull(HfApi(), cfg, a.into, roles=a.roles.split(","), edition=a.edition), indent=1))
        return 0
    api = _api()
    if a.cmd == "create-repos":
        create_repos(api, cfg)
    elif a.cmd == "push-code":
        push_code(api, cfg, a.bundle, a.commit)
    else:
        staged = stage(cfg=cfg)
        print(json.dumps(describe(staged), indent=1))
        report = Publisher(api, cfg).publish(staged, branch=a.branch, code_commit=a.code_commit)
        print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
