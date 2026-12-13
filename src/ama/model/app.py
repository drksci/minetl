"""The model build as a CocoIndex app (SPEC-MODEL 2.3, DELEGATION L3b step 7): one component per staged table.

    uv run python -m ama.model [--product P ...]

Each component maps one staged table (`engine.map_table`) and writes its intermediate result under
`ama://canonical/_mapped/<product>/<table>/`. Its memo key is (staged object hashes, mapping version, registry
fingerprint, subject context hash, MODEL_VERSION): an unchanged table is not mapped again. The product steps that read
several tables (overlap, checks, corrections) then run over the intermediates and the canonical layer is written
(`engine.write_canonical`). State lives in `.cocoindex_model_db/` (a disposable cache, git-ignored).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import itertools
import json
import pathlib

import cocoindex as coco
import pyarrow as pa
import pyarrow.parquet as pq

from .. import config, store as store_mod
from . import MODEL_VERSION, engine, mapping2, registry, statements as S

DB_NAME = ".cocoindex_model_db"
_RUNTIME: dict = {}
_ENV_COUNTER = itertools.count(1)


def _uri(product: str, table: str, part: str) -> str:
    return f"ama://canonical/_mapped/{product}/{engine.ids.table_segment(table)}/{part}.parquet"


def _write(st, uri: str, t: pa.Table) -> None:
    st.write(uri, S.to_parquet_bytes(t))


def _read(st, uri: str) -> pa.Table:
    return pq.read_table(io.BytesIO(st.read(uri)))


@coco.fn(memo=True, version=MODEL_VERSION)
async def map_component(key_json: str) -> None:
    """Map one staged table. `key_json` is the memo key; the table is read from the stage layer."""
    k = json.loads(key_json)
    rt = _RUNTIME
    mt = engine.map_table(k["product"], k["table_id"], engine.read_staged(k["product"], k["table_id"]), mapping2.load(k["product"]), rt["reg"], rt["ctx"])
    st = rt["store"]
    _write(st, _uri(k["product"], mt.table, "statements"), mt.statements)
    _write(st, _uri(k["product"], mt.table, "relations"), mt.relations)
    _write(st, _uri(k["product"], mt.table, "records"), mt.records)
    for kind, t in mt.entities.items():
        _write(st, _uri(k["product"], mt.table, f"entity-{kind}"), t)
    st.write(_uri(k["product"], mt.table, "meta").replace(".parquet", ".json"),
             json.dumps({"entities": sorted(mt.entities), "unhandled": mt.unhandled, "drift": mt.drift}, sort_keys=True).encode())
    rt["mapped"] = rt.get("mapped", 0) + 1


@coco.fn
async def app_main() -> None:
    for product, keys in sorted(_RUNTIME["keys"].items()):
        await coco.mount_each(coco.component_subpath(product), map_component, keys.items())


def _context_hash(ctx: dict) -> str:
    blob = json.dumps({k: sorted(v) if isinstance(v, set) else {j: sorted(m.items()) for j, m in v.items()} for k, v in sorted(ctx.items())}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def component_keys(products, reg, ctx) -> dict[str, dict[str, str]]:
    """{product: {component name: memo key json}} for every staged table with a `map` disposition."""
    fp, ch = reg.fingerprint() if hasattr(reg, "fingerprint") else registry.fingerprint(), _context_hash(ctx)
    out: dict[str, dict[str, str]] = {}
    for p in products:
        m = mapping2.load(p)
        man = engine.stage_manifest(p)
        for tid, t in sorted(man["tables"].items()):
            try:
                key, spec = m.spec_for(tid)
            except mapping2.MappingError:
                continue
            if spec.get("disposition") != "map":
                continue
            out.setdefault(p, {})[engine.ids.table_segment(key)] = json.dumps(
                {"product": p, "table_id": tid, "objects": [f["sha256"] for f in t.get("files", [])], "mapping_version": m.version,
                 "registry": fp, "context": ch, "model": MODEL_VERSION}, sort_keys=True)
    return out


def load_mapped(st, product: str, table_key: str) -> engine.MappedTable:
    meta = json.loads(st.read(_uri(product, table_key, "meta").replace(".parquet", ".json")))
    ents = {k: _read(st, _uri(product, table_key, f"entity-{k}")) for k in meta["entities"]}
    return engine.MappedTable(product, table_key, _read(st, _uri(product, table_key, "statements")), ents, _read(st, _uri(product, table_key, "relations")),
                              _read(st, _uri(product, table_key, "records")), meta["unhandled"], meta["drift"])


def run(products=engine.QUEENSLAND, db_path: pathlib.Path | None = None, store=None) -> dict:
    reg = registry.load()
    ctx = engine.queensland_context(reg)
    st = store or store_mod.open_store()
    keys = component_keys(products, reg, ctx)
    _RUNTIME.update(reg=reg, ctx=ctx, store=st, keys=keys)
    env = coco.Environment(coco.Settings.from_env(db_path=db_path or config.ROOT / DB_NAME), name=f"ama-model-{next(_ENV_COUNTER)}")
    try:
        app = coco.App(coco.AppConfig(name="ama-model", environment=env), app_main)

        async def _go():
            h = app.update()
            await h.result()
            return h.stats()
        asyncio.run_coroutine_threadsafe(_go(), env.event_loop).result()
    finally:
        mapped = _RUNTIME.get("mapped", 0)
        env.close()
        _RUNTIME.clear()
    pre = {p: {} for p in products}
    for p in products:
        m = mapping2.load(p)
        for tid in sorted(engine.stage_manifest(p)["tables"]):
            try:
                key, spec = m.spec_for(tid)
            except mapping2.MappingError:
                continue
            if spec.get("disposition") == "map":
                pre[p][key] = load_mapped(st, p, key)
    results = engine.run_products(products, reg, write=True, store=st, premapped=pre)
    n = sum(len(v) for v in keys.values())
    return {"components": n, "mapped": mapped, "unchanged": n - mapped, "results": results}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ama.model", description="Build the canonical model (SPEC-MODEL) for staged products.")
    ap.add_argument("--product", action="append", help="product id (repeatable; default the three Queensland products, in order)")
    a = ap.parse_args(argv)
    out = run(tuple(a.product) if a.product else engine.QUEENSLAND)
    print(f"model: components={out['components']} mapped={out['mapped']} unchanged={out['unchanged']}")
    for p, r in out["results"].items():
        stm = sum(mt.statements.num_rows for mt in r.tables.values())
        print(f"model: {p} tables={len(r.tables)} statements={stm} checks={json.dumps(r.checks, default=str, sort_keys=True)[:300]}")
    return 0
