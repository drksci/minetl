# Handoff 2026-12-16: explorer works without a map (PR "Explorer works")

## What was wrong

On a browser without WebGL the whole explorer showed "Could not load data": `init()` in `site/app.js` awaited
the map before anything else, so a map that could not start (MapLibre and Mapbox both throw
`webglcontextcreationerror` / "Failed to initialize WebGL") threw into the one `try` that also builds the facets and
results. The map also blocked the facets in time: a slow or refused Mapbox start (20 s timeout, then MapLibre) held
the facet rail back by the same amount.

## What changed

- `site/map.js`: `webglSupported()` is checked before a library is loaded (no 800 KB download that cannot run);
  `createMap` rejects with `code: "no-webgl"` then. Every other export is a no-op without a map, and `getView()`
  reports the whole world, so "in view" is every matching site. New `hasMap()`.
- `site/app.js`: nothing waits for the map. The facet engine path (facets, results, table, search, drawer, URL
  state, pages) runs on its own; the map step runs beside it. If the map fails, `mapOff()` puts a short note where
  the map would be ("No map ... Filters, results, search and the site details still work; every matching site is
  listed"), marks `body[data-map-state="off"]`, and the results header says "listed" instead of "in map view". If
  the map starts after the facets, `syncMap()` hands it the points, region cards, radius, selection and the URL's
  view (or fits it to the matches). A failure of the first-paint points file no longer stops the explorer either.
- `site/app.css`: the note's style (tokens only); map tools and legend hidden when there is no map.
- `scripts/explorer_harness.mjs` (new): builds as `deploy.yml` does (`--build`: `python -m ama.pages`, `npm run build`),
  serves the built Worker with `wrangler dev` at the production paths, routes cdn.jsdelivr.net and api.mapbox.com to
  local npm copies (`--prepare-cdn` installs them in `$AMA_CDN_DIR`, default `/tmp/explorer-cdn`, and bundles
  DuckDB's `+esm`), answers tiles with a blank tile (OSM) or 401 (Mapbox), and runs Chromium with and without WebGL
  at desktop and phone width: load, facets, table, drawer, search, `?sel=` and `?a1=&leg=0` links, reload, the
  Sources/Data/About pages, `#/site/<id>`, links from the landing, Queensland and Victoria index and site pages.
  `--mapbox` also exercises "Mapbox refused, fall back to MapLibre". `--shots <dir>` writes screenshots.
- `scripts/explorer_domcheck.mjs` (new): the no-browser fallback. Runs `site/app.js` in jsdom (no WebGL) against the
  served build, with the real facet engine in a worker thread and DuckDB stubbed; checks the map-less path.

## Verified, and how

- `wrangler dev` serves the production layout locally: `/dossier-ama`, `/dossier-ama-queensland`, `/dossier-ama-victoria`,
  site pages (Worker-rendered) 200; `/dossier-ama-explore/` 307 and `/dossier-ama/explore` 301 to the explorer. Static
  pages link into the explorer with `?a1=AU-QLD&leg=0`, `?a1=AU-VIC&leg=0`, `?sel=AMA-...`, `#/sources`, `#/data`, `#/about`.
- `scripts/explorer_domcheck.mjs`: all checks pass on this branch (6 URLs: load in about 2 s, 52,031 sites listed,
  37 facet values in the rail, table, row click opens the drawer, Escape closes it, search for "Mount Morgan" opens
  the site, `?sel=` opens the drawer, `?a1=AU-QLD&leg=0` gives 22,090, the three pages render). On main the same check
  never gets past "Loading…".
- The facet engine run in Node over the served `all.json`: load 1.0 s (fetch and parse 0.9 s), default query 115 ms,
  Queensland 20 ms, a name search 33 ms.

## Not verified (no browser in this container)

The brief said Chromium was installed under `/tmp/pw`; only the Playwright package is there, `/opt/pw-browsers` is
empty and downloads are switched off. Running a Chromium fetched from the npm registry was refused by the session's
permission check. So `scripts/explorer_harness.mjs` has not run, the WebGL path was not exercised, and there are no
screenshots. Next session with a browser: `node scripts/explorer_harness.mjs --prepare-cdn --shots docs/img/pr/<branch> --tag after`
(and once on main with `--tag before`), then `AMA_SMOKE_PREBUILT=1 node tests/ui_smoke.mjs` (it needs the real CDN,
or route it with `routeCdn` from the harness).

## all.json and the registry facets (lead-5 follow-up 4)

`all.json` is 14.86 MB (3.73 MB gzip). The 13 registry facets (`facets`: commodity groups, deposit model, documents,
era, exploration status, first and last worked, recorded resource, host rock, kind of site, size class, realms and
kinds of workings) are 4.98 MB of it raw but only 0.30 MB gzip, and the engine ignores them: the rail and worker for
them are still not built. Loading them costs parse time (about a third of the 0.9 s), not transfer. Building their
rail is a feature for its own PR; splitting them into a lazily loaded file is the alternative if the rail waits.

## Open

- Run the harness with a browser (above), with and without WebGL, and add the screenshots to the PR.
- `python -m ama.pages` rewrote `data/pages/manifest.json` (4,865 changed lines) from the committed gold; not part
  of this change, restored before commit. Worth a look by whoever owns the pages build.
