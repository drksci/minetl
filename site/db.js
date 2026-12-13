// Data access: DuckDB-WASM over the gold Parquet files. Relative URLs only.
import * as duckdb from "https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.29.0/+esm";

export const DATA = new URL("dossier-ama-assets/data/", location.href).href;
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
  // A view, not a copy: queries read only the row groups they need by HTTP range, so loading
  // the engine in the background does not compete with the explorer for CPU.
  await conn.query(`CREATE VIEW sites AS SELECT * FROM read_parquet([${files}])`);
  await conn.query(`CREATE VIEW members AS SELECT * FROM read_parquet('${DATA}gold/${index.members}')`);
  return conn;
}

export async function query(conn, sql, ...args) {
  const stmt = await conn.prepare(sql);
  try { return rows(await stmt.query(...args)); } finally { await stmt.close(); }
}

// One site's full record and its source rows, for the drawer.
export async function siteDetail(conn, id) {
  const [row] = await query(conn, `SELECT ama_id, coord_accuracy_m, description, member_count::INTEGER AS member_count, array_to_string(alt_names, '; ') AS alt,
    array_to_string(licences, ', ') AS lic, len(sources)::INTEGER AS nsources,
    depth_m, depth_m__provenance AS depth_p, depth_m__confidence AS depth_c, depth_m__note AS depth_n FROM sites WHERE ama_id = ?`, id);
  const members = await query(conn, `SELECT site_uid, source_id, is_anchor, match_rule, match_score FROM members WHERE ama_id = ? ORDER BY is_anchor DESC, site_uid`, id);
  return [row || null, members];
}
