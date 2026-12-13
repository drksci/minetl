# Delegation plan

The spec ([SPEC.md](SPEC.md)) was written once by the lead model. Implementation goes
to cheaper models, one session at a time (never two sessions on this repository at
once), each on its own branch with a draft pull request into the integration branch.
The lead reviews at each gate against the acceptance tests before the next task starts.

## Tiers

| Tier | Use for | Why |
|---|---|---|
| Sonnet | Work with a worked example to copy and tests that decide pass/fail: fetch kinds, new sources, UI screens, workflows | The contract tests catch most mistakes; the remaining risk is judgement on status maps, which the gate reviews |
| Opus | Work where the design leaves real judgement and errors are quiet: entity resolution | A wrong merge passes every schema test; it needs a model that will measure and question its own thresholds |
| Haiku | Mechanical generation from existing files: attribution file, README | No judgement, fully checkable |
| Lead (review) | Gates only | Reads diffs and evidence, does not re-implement |

Cost drivers, in order: (1) how much upstream data a session pulls into its context
(profile with DuckDB and print aggregates, never dump rows); (2) retries against slow
or flaky government servers (SARIG returned HTTP 502 for several minutes during the
slice); (3) UI iteration with screenshots; (4) for T3, reading match samples. No
dollar figures are given because none were measured.

## Order and gates

```
T1 (sonnet) ─ G1 ─ T2 (sonnet) ─ G2 ─ T3 (opus) ─ G3 ─ T4 (sonnet) ─ G4 ─ T5 (sonnet) ─ T6 (haiku) ─ G5
```

Gate checklist (every gate):

1. `uv run pytest -q` and `uv run python -m ama.checks` pass on the branch; CI is green.
2. `git diff --stat` touches only the files the task names. `schema.py`, existing
   priorities, buckets and pinned lines are unchanged unless the task says otherwise.
3. Rebuild from a cold cache gives no diff under `data/`.
4. For each new source: the pull request lists every distinct status value with its
   count and its mapping; the reviewer reads that table, since it is where judgement
   lives. Licence line in SOURCES.md has a link.
5. Nothing in the "Do not" list of SPEC section 11 was done.

Extra at G3: read the review sample of matched and near-miss pairs; send it to the
owner. Extra at G4: run the page in a headless browser and look at the screenshots.

## Tasks

Common to every brief: read `docs/SPEC.md` in full first; work on branch
`claude/<task id>-<slug>` created from `claude/ama-foundation`; open a **draft** pull
request with base `claude/ama-foundation`; follow SPEC section 11; finish by reporting
what ran, with counts, and what did not.

### T1. Fetch kinds `arcgis` and `csv_zip`, with QLD and NT (Sonnet)

Depends on: nothing. Files: `src/ama/fetch.py`, `src/ama/transform.py` (new ops only),
`tests/test_transform.py`, `tests/test_fetch.py` (new), `pyproject.toml` (add `pyproj`),
`catalog/sources.yaml`, `catalog/mappings/au_qld_minocc.yaml`,
`catalog/mappings/au_nt_modat.yaml`, `data/**` for those two sources, `docs/SOURCES.md`
(state column only).

Do:
1. Add `fetch_arcgis` and `fetch_csv_zip` exactly as SPEC section 4 describes, and
   register them in `FETCHERS`. Unit-test paging and parsing with small in-memory
   fixtures (no network in tests).
2. Add mapping ops `int`, `float`, `upper` and list-valued `from` (first non-null), each
   with a unit test. Bump `PIPELINE_VERSION`.
3. Add `au_qld_minocc` (priority 20) and `au_nt_modat` (priority 30) using the
   endpoints, id fields and licence text in SOURCES.md. Profile each status field
   with DuckDB before writing its map.
4. Fetch, run the pipeline, gold and checks, commit the data.

Done when: the gate checklist passes; `tests/test_data_contract.py` passes for three
sources with no change to that file; the pull request shows row counts per source and
the status tables. Expected from SOURCES.md: about 21,380 QLD rows and 3,461 NT rows;
say so if you see something different, do not force a match.

### T2. Sources NSW, WA, VIC, GA (Sonnet)

Depends on: T1 merged. Files: `catalog/sources.yaml`, four new mapping files, `data/**`
for those sources, `docs/SOURCES.md` (state column).

Do: add `au_nsw_mineview` (40), `au_wa_minedex` (50), `au_vic_minsite` (60, with
`status_available: false`, every status `UNKNOWN`), `au_ga_mineview` (90). NSW and GA
native ids are URIs: use the last path segment only if it is unique across the layer
(check), otherwise the whole URI. Choose `buckets` per SPEC section 3. No code changes
are expected; if you think one is needed, stop and report why.

Done when: gate checklist passes for seven sources; total silver rows and legacy counts
per source are in the pull request.

### T3. Cross-source resolution and survivorship (Opus)

Depends on: T2 merged. Files: `src/ama/gold.py`, `catalog/pins/merges.yaml` (new, may
be empty lists), `tests/test_gold.py` (new), `data/gold/**`, `docs/resolution-report.md`
(new).

Do: implement SPEC section 7 in DuckDB SQL plus the minimum Python needed for
clustering. Keep it deterministic (explicit `ORDER BY` everywhere a tie can occur).
Unit-test with a synthetic silver fixture: an xref pair, a name-and-distance pair, two
same-source neighbours that must not merge, a pinned merge, a pinned split, a cluster
whose anchor has `UNKNOWN` status. Write `docs/resolution-report.md`: clusters by size,
edges by rule, legacy sites per jurisdiction before and after merging, 50 matched pairs
and 50 near misses (name, source, distance, similarity) chosen by a fixed rule so the
report is reproducible, and your own assessment of which thresholds look wrong.

Done when: gate checklist passes; `test_gold_contract` passes unchanged; every
`ama_id` that existed before this task for an SA-anchored site is unchanged (assert it
in the pull request with a query); the report exists.

### T4. Site screens (Sonnet)

Depends on: T3 merged. Files: `site/**` only, plus `tests/ui_smoke.mjs` (new).

Do: build the routes in SPEC section 8 (site permalink, Sources, Data, About) and put
filters in the URL hash. Generate nothing at build time: the Sources screen reads a
small `data/gold/sources.json`; add its generation to `ama.gold` (catalogue fields plus
row counts and the status maps, sorted keys). Turn on MapLibre clustering. Keep it to
plain ES modules, no dependencies beyond the two CDN libraries already used.

Done when: `node tests/ui_smoke.mjs` (Playwright, already installed in the cloud
environment) loads each route, applies a filter, opens a site, and finds no console
errors; screenshots at 1280 and 390 px wide are attached to the pull request.

### T5. Actions hardening (Sonnet)

Depends on: T4 merged. Files: `.github/workflows/**`, `README.md`.

Do: add `pages.yml` (publish `site/` with `data/` copied in, resolving the symlink);
make `sync.yml` open an issue when a run fails and create the `drift` label if missing;
add the UI smoke test to CI. Do not add secrets. List any repository setting the owner
must change (Pages source, workflow permissions) in the pull request.

Done when: CI is green; workflows pass `actionlint` if available; the pull request
states plainly which workflows could not be exercised before merge to main.

### T6. Attribution and README (Haiku)

Depends on: T5 merged. Files: `scripts/gen_attribution.py` (new), `ATTRIBUTION.md`
(generated), `tests/test_attribution.py` (new), `README.md`.

Do: generate `ATTRIBUTION.md` from `catalog/sources.yaml` (title, publisher, licence,
link, attribution text; sorted by priority); test that the committed file equals the
generator's output; write a README with the quickstart commands from SPEC section 2
and three example DuckDB queries, each of which you ran.

Done when: tests pass and the README commands were run as written.

### T7. Optional mapping proposer (Sonnet, only if the owner asks)

SPEC section 6.3. Not scheduled.
