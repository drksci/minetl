// Data access: DuckDB-WASM over the gold Parquet files. Relative URLs only.
import * as duckdb from "https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.29.0/+esm";

export const DATA = new URL("data/", location.href).href;
export const rows = (t) => t.toArray().map((r) => r.toJSON());
export const getJson = async (name) => {
  const r = await fetch(`${DATA}gold/${name}`, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return r.json();
};

export async function openDb(index) {
  const bundle = await duckdb.selectBundle(duckdb.getJsDelivrBundles());
  const worker = new Worker(URL.createObjectURL(new Blob([`importScripts("${bundle.mainWorker}");`], { type: "text/javascript" })));
  const db = new duckdb.AsyncDuckDB(new duckdb.ConsoleLogger(duckdb.LogLevel.WARNING), worker);
  await db.instantiate(bundle.mainModule, bundle.pthreadWorker);
  const conn = await db.connect();
  const files = index.sites.map((e) => `'${DATA}gold/${e.path}'`).join(", ");   // HTTP readers cannot glob
  await conn.query(`CREATE TABLE sites AS SELECT * FROM read_parquet([${files}])`);
  await conn.query(`CREATE VIEW members AS SELECT * FROM read_parquet('${DATA}gold/${index.members}')`);
  return conn;
}

export async function query(conn, sql, ...args) {
  const stmt = await conn.prepare(sql);
  try { return rows(await stmt.query(...args)); } finally { await stmt.close(); }
}
