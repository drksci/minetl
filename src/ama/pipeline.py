"""CocoIndex app: raw/<source>/bucket-NN.ndjson -> data/bronze + data/silver Parquet.

    python -m ama.pipeline            # incremental update, prints per-component stats

One memoised component per bucket file. A component re-runs only when its raw bucket's
content, its source's schema/mapping (passed as arguments, so part of the memo key) or
PIPELINE_VERSION changes. CocoIndex owns the output files: when a bucket disappears,
its Parquet files are deleted.

The CocoIndex state (.cocoindex_db/, LMDB) is a disposable cache. Outputs are
deterministic, so a cold run rewrites identical bytes and git sees no change.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import shutil
import sys
from typing import Iterator

import cocoindex as coco
from cocoindex.connectors import localfs
from cocoindex.resources.file import FileLike, PatternFilePathMatcher

from . import attributes, config, transform

# Bump to force every bucket to recompute (e.g. after changing transform.py helpers,
# which CocoIndex does not fingerprint because they are not @coco.fn).
PIPELINE_VERSION = 9  # 9: value-model companion columns (docs/SPEC-UOD.md)

RAW_DIR = coco.ContextKey[pathlib.Path]("raw_dir")
DATA_DIR = coco.ContextKey[pathlib.Path]("data_dir")


@coco.lifespan
def _lifespan(builder: coco.EnvironmentBuilder) -> Iterator[None]:
    builder.settings.db_path = config.ROOT / ".cocoindex_db"
    builder.provide(RAW_DIR, config.RAW)
    builder.provide(DATA_DIR, config.DATA)
    yield


@coco.fn(memo=True, version=PIPELINE_VERSION)
async def process_bucket(file: FileLike, source_cfg: str, target: localfs.DirTarget) -> None:
    """source_cfg is JSON: {"source_id", "schema": {field: type}, "mapping": {...}, "source": {...}}."""
    cfg = json.loads(source_cfg)
    source_id = cfg["source_id"]
    records = transform.parse_bucket(await file.read_text())
    name = file.file_path.path.with_suffix(".parquet").name  # bucket-NN.parquet
    bronze = transform.bronze_table(source_id, records, cfg["schema"])
    if cfg["source"].get("entity") == "feature":  # SPEC section 9: own schema, own layer directory
        silver, layer = (
            transform.silver_features_table(source_id, records, cfg["mapping"], cfg["source"]),
            "silver_features",
        )
    else:
        silver, layer = transform.silver_table(source_id, records, cfg["mapping"], cfg["source"]), "silver"
    target.declare_file(
        filename=pathlib.PurePath("bronze", source_id, name),
        content=transform.to_parquet(bronze),
        create_parent_dirs=True,
    )
    target.declare_file(
        filename=pathlib.PurePath(layer, source_id, name),
        content=transform.to_parquet(silver),
        create_parent_dirs=True,
    )


@coco.fn
async def app_main() -> None:
    target = await localfs.mount_dir_target(DATA_DIR)
    for source_id, src in sorted(config.all_sources().items()):
        manifest = config.manifest(source_id)
        if manifest is None or not (config.RAW / source_id).is_dir():
            continue  # never fetched in this checkout: leave its committed outputs alone
        source_cfg = json.dumps(
            {
                "source_id": source_id,
                "schema": manifest["schema"],
                "mapping": config.mapping(source_id),
                "registry": attributes.fingerprint(),  # an edit to the attribute registry or the rules re-runs the buckets
                "source": {
                    **{k: src.get(k) for k in ("country", "admin1", "licence")},
                    **({"entity": src["entity"]} if "entity" in src else {}),
                    "bbox": config.countries()[src["country"]]["bbox"],
                },
            },
            sort_keys=True,
        )
        files = localfs.walk_dir(
            RAW_DIR,
            recursive=True,
            path_matcher=PatternFilePathMatcher(included_patterns=[f"{source_id}/bucket-*.ndjson"]),
        )
        await coco.mount_each(coco.component_subpath(source_id), process_bucket, files.items(), source_cfg, target)


app = coco.App(coco.AppConfig(name="ama"), app_main)


def _guard_state() -> int:
    """Keep CocoIndex's ownership of output files from deleting committed data.

    Cold state (no .cocoindex_db): CocoIndex cannot know about files left by an earlier
    run, so wipe the outputs of every source we are about to rebuild (no orphans).
    Warm state: a source that was built before but has no raw/ now would be seen as
    "no longer declared" and its Parquet deleted, so refuse to run.
    """
    db = config.ROOT / ".cocoindex_db"
    for source_id in sorted(config.all_sources()):
        has_raw = (config.RAW / source_id).is_dir()
        built = config.silver_dir(source_id).is_dir()
        if db.exists() and built and not has_raw:
            print(
                f"pipeline: {source_id} has outputs and CocoIndex state but no raw/. "
                f"Run `python -m ama.fetch {source_id}` or delete .cocoindex_db/.",
                file=sys.stderr,
            )
            return 2
        if not db.exists() and has_raw:
            shutil.rmtree(config.DATA / "bronze" / source_id, ignore_errors=True)
            shutil.rmtree(config.silver_dir(source_id), ignore_errors=True)
    return 0


def run() -> int:
    if rc := _guard_state():
        return rc

    async def _run() -> coco.UpdateStats | None:
        handle = app.update()
        await handle.result()
        return handle.stats()

    stats = asyncio.run(_run())
    if stats is None:
        print("pipeline: no stats")
        return 1
    for comp, s in sorted(stats.by_component.items()):
        print(
            f"pipeline: {comp} added={s.num_adds} reprocessed={s.num_reprocesses} "
            f"unchanged={s.num_unchanged} deleted={s.num_deletes} errors={s.num_errors}"
        )
    return 1 if stats.total.num_errors else 0


if __name__ == "__main__":
    sys.exit(run())
