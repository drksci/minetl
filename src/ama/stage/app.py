"""The stage-and-profile CocoIndex app, and the run that wraps it.

    python -m ama.stage [--product <id>] [--store <storage.yaml>] [--manifests <dir>] [--db <dir>]

One memoised component per evidence object (a service table's objects, or one original file). The memo
key is the unit (its object hashes, declared fields and key columns) and STAGE_VERSION, so a table whose
evidence is unchanged is never staged twice. This app has its own CocoIndex environment and database
(`.cocoindex_stage_db/`), apart from the pipeline's: the existing app in `ama/pipeline.py` is untouched
and does not see this one's state.

After the components have run, one plain step per product writes the stage manifest, then the ledger
(which must balance) and the relationships. CocoIndex owns no output files here: they are written
through the Store port, so a lost CocoIndex cache costs a re-run, never data.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import pathlib
import sys

import cocoindex as coco

from .. import config, store as store_mod
from . import STAGE_VERSION, Context, default_context, pretty, relate, write_if_changed
from . import ledger as ledger_mod
from . import manifest_reader, stage as stage_mod

DB_NAME = ".cocoindex_stage_db"
_RUNTIME: dict = {}  # the component reads its Context here; it is not part of any memo key
_ENV_COUNTER = itertools.count(1)


@coco.fn(memo=True, version=STAGE_VERSION)
async def process_unit(unit_json: str) -> None:
    """Stage and profile one evidence object. `unit_json` is the memo key (see manifest_reader.Unit)."""
    stage_mod.stage_unit(_RUNTIME["ctx"], manifest_reader.Unit.from_json(unit_json))
    _RUNTIME["staged"] = _RUNTIME.get("staged", 0) + 1


@coco.fn
async def app_main() -> None:
    for product, units in sorted(_RUNTIME["units"].items()):
        await coco.mount_each(
            coco.component_subpath(product), process_unit, {u.key: u.to_json() for u in units}.items()
        )


def run_components(units: dict[str, list[manifest_reader.Unit]], ctx: Context, db_path: pathlib.Path) -> dict:
    """Run the app once. Returns {"units": n, "staged": n (components that ran), "unchanged": n (memo hits), "errors": n}."""
    _RUNTIME.update(ctx=ctx, units=units)
    env = coco.Environment(coco.Settings.from_env(db_path=db_path), name=f"ama-stage-{next(_ENV_COUNTER)}")
    try:
        app = coco.App(coco.AppConfig(name="ama-stage", environment=env), app_main)

        async def _go():
            handle = app.update()
            await handle.result()
            return handle.stats()

        stats = asyncio.run_coroutine_threadsafe(_go(), env.event_loop).result()
    finally:
        staged = _RUNTIME.get("staged", 0)
        env.close()
        _RUNTIME.clear()
    if stats is None:
        raise RuntimeError("CocoIndex returned no statistics")
    t = stats.total
    n_units = sum(len(v) for v in units.values())
    return {"units": n_units, "staged": staged, "unchanged": n_units - staged - t.num_errors, "errors": t.num_errors}


# --------------------------------------------------------------------------------------------------
# aggregation


def _load_results(
    ctx: Context, product: str, units: list[manifest_reader.Unit]
) -> tuple[dict[str, dict], list[dict], dict[str, dict]]:
    """Table entries by table id, skipped members, and per-unit facts, from the stored unit results."""
    tables: dict[str, dict] = {}
    skipped: list[dict] = []
    unit_facts: dict[str, dict] = {}
    for u in units:
        uri = f"ama://stage/{product}/_units/{u.key}.json"
        if not ctx.store.exists(uri):
            continue
        r = json.loads(ctx.store.read(uri))
        unit_facts[u.key] = {
            "objects": r["objects"],
            "hash_verified": r["hash_verified"],
            "tables": [t["table"] for t in r["tables"]],
        }
        for t in r["tables"]:
            tables[t["table"]] = t
        skipped += [{"unit": u.key, **s} for s in r["skipped"]]
    return tables, skipped, unit_facts


def _gc(ctx: Context, product: str, units: list[manifest_reader.Unit], tables: dict[str, dict]) -> int:
    """Remove stage and profile files of tables and units that are no longer in the manifest."""
    removed = 0
    live_dirs = {t["dir"] for t in tables.values()}
    live_units = {f"{u.key}.json" for u in units}
    for key in stage_mod.list_keys(ctx, f"ama://stage/{product}"):
        head = key.split("/")[0]
        if head == "_units":
            if key.split("/", 1)[1] not in live_units:
                ctx.store.delete(f"ama://stage/{product}/{key}")
                removed += 1
        elif head not in live_dirs:
            ctx.store.delete(f"ama://stage/{product}/{key}")
            removed += 1
    for key in stage_mod.list_keys(ctx, f"ama://profile/{product}"):
        if key.removesuffix(".json") not in live_dirs:
            ctx.store.delete(f"ama://profile/{product}/{key}")
            removed += 1
    return removed


def stage_manifest(
    product: str, manifest: dict, tables: dict[str, dict], skipped: list[dict], unit_facts: dict[str, dict]
) -> dict:
    return {
        "product": product,
        "stage_version": STAGE_VERSION,
        "tables": {
            tid: {
                "dir": t["dir"],
                "kind": t["kind"],
                "unit": t["unit"],
                "rows": t["rows_staged"],
                "publisher_rows": t["discovered"],
                "row_key": t["row_key"],
                "columns": t["columns"],
                "misfits": t["misfits"],
                "renamed": t["renamed"],
                "geometry": t["geometry"],
                "files": t["files"],
                "profile_sha256": t["profile_sha256"],
                "notes": t["notes"],
            }
            for tid, t in sorted(tables.items())
        },
        "units": dict(sorted(unit_facts.items())),
        "skipped_members": sorted(skipped, key=lambda s: (s["unit"], s["member"])),
        "excluded": manifest_reader.excluded(manifest),
    }


def run(ctx: Context | None = None, products: list[str] | None = None, db_path: pathlib.Path | None = None) -> dict:
    """Stage, profile, relate and balance. Returns a report of counts (no rows)."""
    ctx = ctx or default_context()
    db_path = db_path or config.ROOT / DB_NAME
    available = manifest_reader.products(ctx)
    chosen = [p for p in (products or available) if p in available]
    missing = sorted(set(products or []) - set(available))
    if missing:
        raise SystemExit(f"stage: no product manifest for {missing} under {ctx.products_dir()}")
    manifests = {p: manifest_reader.read(ctx, p) for p in chosen}
    units = {p: manifest_reader.units(m) for p, m in manifests.items()}
    report: dict = {"products": {}, "components": run_components(units, ctx, db_path)}
    if report["components"]["errors"]:
        # components that failed left no result; the ledger below says which tables are missing
        report["failed_components"] = report["components"]["errors"]
    stage_manifests: dict[str, dict] = {}
    ledgers: dict[str, dict] = {}
    for p in chosen:
        tables, skipped, unit_facts = _load_results(ctx, p, units[p])
        removed = _gc(ctx, p, units[p], tables)
        sm = stage_manifest(p, manifests[p], tables, skipped, unit_facts)
        stage_manifests[p] = sm
        changed = write_if_changed(ctx.out_dir("stage") / f"{p}.json", pretty(sm))
        expected = {
            u.table: {"discovered": u.publisher_rows, "fetched": u.rows, "reason": u.reason}
            for u in units[p]
            if u.kind == "service"
        }
        ledgers[p] = ledger_mod.build(ctx, p, tables, expected, manifest_reader.excluded(manifests[p]))
        report["products"][p] = {
            "tables": len(tables),
            "rows_staged": sum(t["rows_staged"] for t in tables.values()),
            "skipped_members": len(skipped),
            "stale_files_removed": removed,
            "stage_manifest_changed": changed,
        }
    # relationships look across products: staged products not chosen are read from their committed stage manifests
    everyone = dict(stage_manifests)
    for q in sorted(p.stem for p in ctx.out_dir("stage").glob("*.json")):
        if q not in everyone:
            everyone[q] = json.loads((ctx.out_dir("stage") / f"{q}.json").read_text())
    declared_rels = {}
    for p in chosen:
        rels = manifest_reader.declared_relationships(manifests[p])
        declared_rels[p] = rels + _unit_relationships(ctx, p, units[p])
    rewritten = relate.relate_all(ctx, chosen, everyone, declared_rels)
    problems: list[str] = []
    for p in chosen:
        report["products"][p]["relations_rewritten"] = rewritten[p]
        report["products"][p]["ledger_totals"] = ledgers[p]["totals"]
        try:
            report["products"][p]["ledger_changed"] = ledger_mod.write(ctx, ledgers[p])
        except ledger_mod.LedgerError as e:
            problems.append(str(e))
    report["problems"] = problems
    return report


def _unit_relationships(ctx: Context, product: str, units: list[manifest_reader.Unit]) -> list[dict]:
    out = []
    for u in units:
        uri = f"ama://stage/{product}/_units/{u.key}.json"
        if ctx.store.exists(uri):
            for t in json.loads(ctx.store.read(uri))["tables"]:
                out += t.get("relationships") or []
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m ama.stage", description="Stage, profile and relate the evidence of a product."
    )
    ap.add_argument(
        "--product", action="append", help="a product id (repeatable); default: every product with a manifest"
    )
    ap.add_argument("--db", type=pathlib.Path, help="CocoIndex state directory (a disposable cache)")
    ap.add_argument("--store", type=pathlib.Path, help="a storage config to use instead of catalog/storage.yaml")
    ap.add_argument("--manifests", type=pathlib.Path, help="the manifests directory (default data/manifests)")
    args = ap.parse_args(argv)
    store = store_mod.open_store(store_mod.load_config(args.store)) if args.store else None
    report = run(default_context(store, args.manifests), products=args.product, db_path=args.db)
    c = report["components"]
    print(f"stage: units={c['units']} staged={c['staged']} unchanged={c['unchanged']} errors={c['errors']}")
    for p, r in sorted(report["products"].items()):
        t = r["ledger_totals"]
        print(
            f"stage: {p} tables={r['tables']} rows_staged={r['rows_staged']} excluded={t['excluded_tables']} "
            f"skipped_members={r['skipped_members']} stage_manifest_changed={r['stage_manifest_changed']} "
            f"relations_rewritten={r['relations_rewritten']} ledger_changed={r['ledger_changed'] if 'ledger_changed' in r else 'FAILED'}"
        )
    for line in report["problems"]:
        print(f"stage: LEDGER {line}", file=sys.stderr)
    return 1 if report["problems"] or c["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
