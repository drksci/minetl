"""Make the staged tables a `kind: staged` source reads available on any machine (SPEC-INGEST 5; the mirror's side).

A staged source (catalogue `kind: staged`, e.g. au_qld_coal) re-reads tables of a product that `ama.sync` landed as
evidence and `ama.stage` staged into the git-ignored `stage/` layer. A fresh container has neither, so before the
source is read this module:

  1. works out which tables it needs: `src["tables"]` of `src["product"]`, plus the table of `exclude_keys_in`;
  2. takes them as ready when every part file the committed stage manifest (`data/manifests/stage/<product>.json`)
     lists is present under `stage/<product>/<dir>/`;
  3. otherwise finds the evidence objects of the units that yield those tables (the committed product manifest,
     `data/manifests/products/<product>.json`), downloads only the objects not already under `evidence/` from the
     private Hub bucket (`hub.pull_paths`; needs `huggingface_hub` and a token, HF_TOKEN), and stages just those
     units (`stage.stage_unit`, which writes `stage/` and `profile/` and never a committed manifest).

`fingerprint(src)` is a hash of everything the source's records are made from (the part-file hashes of the tables
it reads, as the committed stage manifest gives them, and the source's own catalogue keys). When it equals the
`input_sha256` of the source's last manifest, the records cannot have changed and nothing is downloaded or staged.
"""
from __future__ import annotations

import hashlib
import json

from .. import config

VERSION = 1  # bump when fetch.fetch_staged changes the records it makes from the same staged tables


class StagedUnavailable(Exception):
    """The staged tables are not here and cannot be made here (no token, no evidence, no tool)."""

    def __init__(self, message: str, reason: str):
        super().__init__(message)
        self.reason = reason


def needs(src: dict) -> dict[str, list[str]]:
    """{product: [table id, ...]} the source reads."""
    out: dict[str, set[str]] = {src["product"]: {str(t) for t in src["tables"]}}
    if x := src.get("exclude_keys_in"):
        out.setdefault(x["product"], set()).add(str(x["table"]))
    return {p: sorted(t) for p, t in sorted(out.items())}


def _stage_manifest(product: str) -> dict:
    return json.loads((config.MANIFESTS / "stage" / f"{product}.json").read_text())


def fingerprint(src: dict) -> str:
    parts: dict = {"version": VERSION, "source": {k: src.get(k) for k in ("product", "tables", "native_id", "native_id_normalise",
                                                                         "exclude_keys_in")}, "tables": {}}
    for product, tids in needs(src).items():
        man = _stage_manifest(product)
        for tid in tids:
            if tid not in man["tables"]:
                raise StagedUnavailable(f"{product}/{tid} is not in the stage manifest", "not_staged_upstream")
            parts["tables"][f"{product}/{tid}"] = [f["sha256"] for f in man["tables"][tid]["files"]]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def missing_tables(product: str, tids: list[str], man: dict | None = None) -> list[str]:
    """Tables whose part files (by name, as the stage manifest lists them) are not all under stage/."""
    man = man or _stage_manifest(product)
    out = []
    for tid in tids:
        t = man["tables"][tid]
        d = config.ROOT / "stage" / product / t["dir"]
        if not t["files"] or not all((d / f["name"]).is_file() for f in t["files"]):
            out.append(tid)
    return out


def _part_hash_mismatches(product: str, tids: list[str], man: dict) -> int:
    n = 0
    for tid in tids:
        t = man["tables"][tid]
        d = config.ROOT / "stage" / product / t["dir"]
        for f in t["files"]:
            p = d / f["name"]
            if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() != f["sha256"]:
                n += 1
    return n


def ensure(src: dict, *, pull=None, token=None, stage_unit=None, log=print) -> dict:
    """Make the tables `src` reads present under stage/. Returns a report of counts:
    {"ready": tables already staged, "pulled": objects downloaded, "staged_units": units staged, "part_hash_mismatches": n}.
    Raises `StagedUnavailable` (with a reason) when that cannot be done here."""
    from ..stage import default_context, manifest_reader
    from . import hub

    pull = pull or (lambda paths: hub.pull_paths(hub.bucket_id(), paths, root=config.ROOT / "evidence"))
    token = token or hub.token_available
    if stage_unit is None:
        from ..stage.stage import stage_unit
    report = {"ready": 0, "pulled": 0, "staged_units": 0, "part_hash_mismatches": 0}
    ctx = None
    for product, tids in needs(src).items():
        man = _stage_manifest(product)
        missing = missing_tables(product, tids, man)
        report["ready"] += len(tids) - len(missing)
        if not missing:
            continue
        ctx = ctx or default_context()
        keys = {man["tables"][t]["unit"] for t in missing}
        units = [u for u in manifest_reader.units(manifest_reader.read(ctx, product)) if u.key in keys]
        if {u.key for u in units} != keys:
            raise StagedUnavailable(f"{product}: the product manifest has no evidence for units {sorted(keys - {u.key for u in units})}",
                                    "evidence_not_in_manifest")
        prefix = "ama://evidence/"
        absent = [u.removeprefix(prefix) for unit in units for u in unit.uris() if not ctx.store.exists(u)]
        if absent:
            ok, why = token()
            if not ok:
                raise StagedUnavailable(f"{product}: {len(absent)} evidence object(s) are not here and cannot be pulled: {why}", "no_token")
            log(f"  pulling {len(absent)} evidence object(s) of {product} from the evidence bucket")
            try:
                report["pulled"] += pull(absent)
            except Exception as e:  # noqa: BLE001 - reported as the reason the source kept its last good data
                raise StagedUnavailable(f"{product}: pulling evidence failed: {type(e).__name__}: {e}", "pull_failed") from None
        for unit in units:
            try:
                stage_unit(ctx, unit)
            except Exception as e:  # noqa: BLE001 - e.g. mdbtools missing for an Access original
                raise StagedUnavailable(f"{product}: staging unit {unit.key} failed: {type(e).__name__}: {e}", "stage_failed") from None
            report["staged_units"] += 1
        still = missing_tables(product, tids, man)
        if still:
            raise StagedUnavailable(f"{product}: tables {still} are still not staged after staging their evidence", "stage_failed")
        report["part_hash_mismatches"] += _part_hash_mismatches(product, missing, man)
    return report
