# Options memo

Decision: **option B**. It is also the cheapest credible option.

| | Option | Runs on | Monthly cost | For | Against |
|---|---|---|---|---|---|
| A | Plain Python scripts, Parquet in git, Actions | Actions | 0 | Fewest parts | No incremental engine: every mapping change rebuilds everything, and stale output cleanup is hand-written. Not what was asked. |
| **B** | **CocoIndex per-bucket bronze/silver, DuckDB gold, Parquet in git, Actions, static DuckDB-WASM site** | Actions + Pages | 0 | Incremental by construction, deterministic, no server, no secrets | CocoIndex owns its outputs, which needs the state guard in SPEC section 5 |
| C | B, plus an LLM mapping proposer in the sync workflow | Actions | LLM spend on drift | Less manual work when a source changes | Non-deterministic step in a scheduled job; needs a key and a cost cap; a new source is a once-only task an agent or person does in a pull request anyway |
| D | CocoIndex with Postgres/PostGIS targets, Parquet as an export | A database host | Hosting | Spatial SQL, live queries | Brings back the server Quinten is trying to lose; Parquet-in-git stops being the source of truth |
| E | Everything in CocoIndex, including entity resolution | Actions | 0 | One engine | Resolution is a whole-dataset join, not a per-item transform; memoisation gives nothing and the code gets harder |

Why B over A when the data is this small: the engine earns its place at the edges, not
on throughput. Per-bucket memoisation makes a mapping edit re-run one source, removes
stale files when inputs disappear, and gives per-component change counts for the sync
report. It was also the stated direction.

## Golden-record design choices

| Question | Choice | Alternative rejected |
|---|---|---|
| Layers | bronze (source rows), silver (one row per source site), gold (one row per real site, legacy only) | Skipping bronze: loses source fidelity and makes drift checks impossible |
| Resolution | Deterministic rules over name, distance and commodity, with explicit cross-references and human pins | A trained or LLM matcher: not explainable, not reproducible, and unnecessary before the rules have been measured |
| Same-source rows | Never merged automatically | Merging them: the custodian already says they are distinct |
| Survivorship | Source priority order, first non-null | Per-field voting: harder to explain for no measured gain |
| Stable id | Hash of the anchor member's `site_uid` | A sequence or registry file: needs state and merge handling |
| Provenance | `site_members` table plus `*_raw` columns | Per-field lineage columns: wide and mostly redundant with the priority rule |
| Partitioning | Hash buckets of the native id | By state or map sheet: uneven sizes, and a moved point changes partition |
| Big files | Stay under 25 MB per file by bucketing; no LFS | LFS or release assets as primary storage: breaks plain HTTP reads |
