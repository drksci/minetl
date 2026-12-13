// Site permalink, Sources, Data, About. Each returns HTML for #page.
import { DATA, query } from "./db.js";
import { esc, n, mark, link, statusVocab, groupLabel, groupDesc } from "./ui.js";

// "Operating, Intermittent, …": the status words with their meanings as tooltips
const statusList = (pred = () => true) => statusVocab().filter(pred).map((v) => `<b title="${esc(v.desc)}">${esc(v.label)}</b>`).join(", ");

export async function sitePage(conn, id, sources) {
  const [s] = await query(conn, `SELECT * EXCLUDE (alt_names, commodity_codes, sources, licences), array_to_string(alt_names, '; ') AS alt, array_to_string(commodity_codes, ', ') AS commodities, array_to_string(licences, ', ') AS lic FROM sites WHERE ama_id = ?`, id);
  if (!s) return `<h1>Site not found</h1><p class="prose">No site has the id <code>${esc(id)}</code> in the current data. <a href="#/">Back to the atlas</a>.</p>`;
  const members = await query(conn, `SELECT site_uid, source_id, is_anchor, match_rule, match_score FROM members WHERE ama_id = ? ORDER BY is_anchor DESC, site_uid`, id);
  const used = [...new Set(members.map((m) => m.source_id))];
  const memberRows = members.map((m) => {
    const src = sources[m.source_id] || {};
    return `<tr><td><code>${esc(m.site_uid)}</code>${m.is_anchor ? ' <span class="mute">anchor</span>' : ""}</td>
      <td>${link(src.url, src.title || m.source_id)}<br><span class="mute">${esc(src.publisher)}</span></td>
      <td>${esc(m.match_rule)}</td><td class="num">${m.match_score == null ? "–" : Number(m.match_score).toFixed(2)}</td>
      <td>${link(src.licence_url, src.licence)}</td><td>${esc(src.attribution)}</td></tr>`;
  }).join("");
  return `<div class="label">Site · ${esc(s.ama_id)}</div>
    <h1>${esc(s.name || "(unnamed)")}</h1>
    <p>${mark(s.status)} <span class="mono mute">${esc(s.admin1 || s.country || "")}</span></p>
    <dl class="kv">
      <dt>Commodities</dt><dd>${esc(s.commodities) || "–"}</dd>
      <dt>Working</dt><dd>${esc(s.working_type) || "–"}</dd>
      <dt>Also known as</dt><dd>${esc(s.alt) || "–"}</dd>
      <dt>Discovered</dt><dd>${esc(s.discovery_year) || "–"}</dd>
      <dt>Position</dt><dd>${Number(s.lat).toFixed(5)}, ${Number(s.lon).toFixed(5)}${s.coord_accuracy_m != null ? ` (±${esc(s.coord_accuracy_m)} m)` : " (accuracy not recorded)"}</dd>
      <dt>Description</dt><dd>${esc(s.description) || "–"}</dd>
      <dt>Licences</dt><dd>${esc(s.lic)}</dd>
    </dl>
    <p>${s.country ? `<a class="btn" href="#/?leg=0&sel=${encodeURIComponent(s.ama_id)}">Show in atlas</a>` : `<span class="mute">Outside every catalogued country, so not on the map.</span>`}</p>
    <h2>Sources</h2>
    <p class="prose mute">${n(members.length)} source row${members.length === 1 ? "" : "s"} from ${n(used.length)} source${used.length === 1 ? "" : "s"} describe this site. The attribution column is a licence condition.</p>
    <div class="window tablewrap"><table><thead><tr><th>Native id</th><th>Source</th><th>Match rule</th><th class="num">Score</th><th>Licence</th><th>Required attribution</th></tr></thead><tbody>${memberRows}</tbody></table></div>`;
}

export async function outsidePage(conn) {
  const rows = await query(conn, `SELECT ama_id, name, status, lon, lat, array_to_string(sources, ', ') AS src FROM sites WHERE country IS NULL ORDER BY name, ama_id`);
  return `<div class="label">Outside catalogued countries</div><h1>Sites outside catalogued countries</h1>
    <p class="prose">A national source lists ${n(rows.length)} sites whose positions fall outside every country in the catalogue. They are kept in the data but left off the map and out of the explorer's counts (DECISIONS D38).</p>
    <div class="window tablewrap"><table><thead><tr><th>Site</th><th>Status</th><th class="num">Latitude</th><th class="num">Longitude</th><th>Source</th></tr></thead><tbody>
    ${rows.map((r) => `<tr data-id="${esc(r.ama_id)}"><td><a href="#/site/${esc(r.ama_id)}">${esc(r.name || "(unnamed)")}</a></td><td>${mark(r.status)}</td><td class="num">${Number(r.lat).toFixed(4)}</td><td class="num">${Number(r.lon).toFixed(4)}</td><td>${esc(r.src)}</td></tr>`).join("")}</tbody></table></div>`;
}

export function sourcesPage(sources) {
  const ids = Object.keys(sources).sort((a, b) => sources[a].priority - sources[b].priority);
  const body = ids.map((id) => {
    const s = sources[id];
    const map = Object.entries(s.status_map).sort().map(([raw, st]) => `<tr><td>${esc(raw)}</td><td>${mark(st)}</td></tr>`).join("");
    return `<section class="card" id="src-${esc(id)}"><h3>${esc(s.title)}</h3>
      <dl class="kv">
        <dt>Source id</dt><dd><code>${esc(id)}</code></dd>
        <dt>Publisher</dt><dd>${link(s.url, s.publisher)}</dd>
        <dt>Licence</dt><dd>${link(s.licence_url, s.licence)} · conditions: ${esc((s.licence_conditions || []).join(", ") || "none")} · ${s.redistribute ? "redistributed here" : "not redistributed"}</dd>
        <dt>How confirmed</dt><dd><b>${esc(s.licence_evidence)}</b> on ${esc(s.licence_checked)}. ${esc(s.licence_statement)} ${s.licence_statement_url ? link(s.licence_statement_url, "Page read") : ""}</dd>
        <dt>Required attribution</dt><dd>${esc(s.attribution)}</dd>
        <dt>Last fetched</dt><dd>${esc(s.fetched_at)} <span class="mute">(${esc(s.cadence)})</span></dd>
        <dt>Rows</dt><dd>${n(s.rows)} source rows, ${n(s.sites)} sites; priority ${esc(s.priority)}</dd>
      </dl>
      <h3>Status map</h3>
      <p class="mute prose">The publisher's own status words and what each becomes here.</p>
      <div class="tablewrap"><table><thead><tr><th>Publisher status</th><th>AMA status</th></tr></thead><tbody>${map}</tbody></table></div></section>`;
  }).join("");
  return `<div class="label">Licences and sources</div><h1>Licences and sources</h1>
    <p class="prose">Every site record lists the sources it came from. Using this data requires the attribution below for each source that contributes. ${n(ids.length)} sources.</p>${body}`;
}

async function fileSize(url) {
  try { const r = await fetch(url, { method: "HEAD", cache: "no-cache" }); const l = r.ok && r.headers.get("content-length"); return l ? `${(Number(l) / 1048576).toFixed(1)} MB` : "–"; }
  catch { return "–"; }
}

export async function dataPage(index, sources) {
  const files = [...index.sites.map((e) => ({ path: e.path, rows: e.rows, note: `${n(e.legacy)} ${groupLabel().toLowerCase()}` })), { path: index.members, rows: null, note: "site to source membership" }];
  const sizes = await Promise.all(files.map((f) => fileSize(`${DATA}gold/${f.path}`)));
  const lic = {};
  for (const s of Object.values(sources)) (lic[s.licence] ||= []).push(s);
  const licHtml = Object.entries(lic).map(([l, ss]) => `<li>${link(ss[0].licence_url, l)}: ${ss.map((s) => esc(s.publisher)).filter((v, i, a) => a.indexOf(v) === i).join(", ")}. Attribution is required; see <a href="#/sources">sources</a>.</li>`).join("");
  const total = index.sites.reduce((a, e) => a + e.rows, 0);
  const url = `${DATA}gold/${index.sites[0].path}`, mem = `${DATA}gold/${index.members}`;
  const duck = `INSTALL httpfs; LOAD httpfs;\nSELECT status, count(*) AS sites\nFROM read_parquet('${url}')\nGROUP BY ALL ORDER BY sites DESC;`;
  const py = `import duckdb\ncon = duckdb.connect()\ncon.sql("INSTALL httpfs; LOAD httpfs")\nprint(con.sql("""\n  SELECT s.name, s.status, m.site_uid, m.match_rule\n  FROM read_parquet('${url}') s\n  JOIN read_parquet('${mem}') m USING (ama_id)\n  WHERE s.is_legacy LIMIT 10\n"""))`;
  return `<div class="label">Data</div><h1>Data</h1>
    <p class="prose">The harmonised gold layer, as Parquet, read directly by this page. ${n(total)} site rows in ${n(index.sites.length)} files. Schema version ${esc(index.schema_version)}.</p>
    <div class="window tablewrap"><table><thead><tr><th>File</th><th class="num">Rows</th><th class="num">Size</th><th>Note</th></tr></thead><tbody>
    ${files.map((f, i) => `<tr><td>${link(`${DATA}gold/${f.path}`, f.path)}</td><td class="num">${f.rows == null ? "–" : n(f.rows)}</td><td class="num">${sizes[i]}</td><td>${esc(f.note)}</td></tr>`).join("")}
    <tr><td>${link(`${DATA}gold/sources.json`, "sources.json")}</td><td class="num">${n(Object.keys(sources).length)}</td><td class="num">–</td><td>licences and status maps</td></tr></tbody></table></div>
    <h2>Licences that apply</h2><p class="prose">Every file above combines records from several sources, so all of these apply to each of them.</p><ul class="prose">${licHtml}</ul>
    <h2>DuckDB</h2><pre>${esc(duck)}</pre>
    <h2>Python</h2><pre>${esc(py)}</pre>
    <div class="pending">A SQL box on this page is not built yet.</div>`;
}

export function aboutPage(sources) {
  const names = Object.values(sources).map((s) => s.publisher).filter((v, i, a) => a.indexOf(v) === i).join(", ");
  return `<div class="label">About</div><h1>About this atlas</h1><div class="prose">
    <h2>What "${esc(groupLabel().toLowerCase())}" means</h2>
    <p>Each site has one status, in one word: ${statusList()}. <b>${esc(groupLabel())}</b>: ${esc(groupDesc().charAt(0).toLowerCase() + groupDesc().slice(1))}. The default view shows these: ${statusList((v) => v.legacy)}. "Abandoned" is a view, not a legal finding: each publisher uses its own words, and the mapping from those words is on the <a href="#/sources">sources</a> page.</p>
    <h2>Where it comes from</h2>
    <p>Open government datasets from ${esc(names)}, harmonised and merged into one record per site where several sources describe the same place. Every record links back to its source rows.</p>
    <h2>Known gaps</h2>
    <ul><li>Some regional sources publish no status, so their sites are <b>unknown</b> unless another source says otherwise, and mostly stay out of the default view; the sources page shows each status map.</li>
    <li>Commodities are not mapped for every source.</li>
    <li>Federal records that match no state record have no region.</li>
    <li>Some federal records are outside Australia and have no country.</li>
    <li>Merging by name and distance can join two different places, or miss a pair; the match rule and score are shown on each site page.</li>
    <li>Positions come from the publishers and are sometimes rough.</li></ul>
    <h2>Site induction</h2>
    <p>The first visit opens a short safety and licence acknowledgment. <button type="button" class="btn" data-induction>Show the site induction again</button></p>
    <h2>Credits</h2>
    <p>The loading console, the site induction and the miner are adapted from Stope, the owner's earlier landing page. <a href="https://www.youtube.com/@qldabandonedmines" rel="noopener">Built by Buck and John c/o QLD Abandoned Mines</a>.</p>
    <h2>Safety</h2>
    <p><b>Old mine workings are dangerous. Recorded positions can be wrong. This atlas is not for navigation or safety decisions.</b> Shafts and subsidence are often unmarked. Do not enter workings. Check with the land manager and the state mines department before visiting any site.</p>
  </div>`;
}
