# Design

## Context

Read at `origin/main` `92f7d8f3`, 2026-12-24. The history begins on 2026-12-13, so "how often" covers twelve days, most of
them spent adding sources. `mapping-as-built` is on hold, and only 38 mappings exist.

### Inventory: what is fixed by hand today

Counts are from parsing the files. "Commits" leaves out merges.

| Kind of fix-up | Count | Examples | Commits to those files | Starts the live edition |
|---|---|---|---|---|
| **1. One record's value is wrong** | 0 corrected. 3 known and only written down | `catalog/model/rules.yaml:292` (ALBION, 2,015 m deep); `catalog/mappings/au_qld_miningresources.yaml:51` (a date in 2099); `catalog/model/rules.yaml:188` ("MILLION TONES", 3 rows) | `catalog/model` 5 | yes |
| **2. A publisher's word means our term** | 967 rows in 49 crosswalks, 38 of them "names no term"; 208 more inline in the mappings | `catalog/crosswalks/au_wa_minedex.status.sssom.tsv` ("Shut" is CLOSED); `au_vic_shafts.remediation.sssom.tsv`; `catalog/mappings/cz_cgs_dulni_dila.yaml` (`maps:`) | 2, on 12-14 and 12-22; each file once | yes |
| **3. A value that is not a value** (0, -999, "Unnamed") | 22 settings | `catalog/mappings/au_tas_minocc.yaml:20`, `:34`; `au_vic_minsite.yaml:33` | `catalog/mappings` 23 | yes |
| **4. A constant, unit, datum or limit is declared** | 330 entries and 33 places in mappings state a CRS; 30 constants; 6 units; 3 limits | `catalog/mappings/au_wa_minedex.yaml:38`; `au_nsw_mineview.yaml:18`; `au_qld_minocc.yaml:36` | as 3; `catalog/sources` 59 | yes |
| **5. A column is set aside** | 161: 50 repeated, 48 projections, 32 system ids, 31 other | `au_vic_shafts.yaml:22`; `au_act_minocc.yaml` (`STATE`) | as 3 | yes |
| **6. Records are left out** | 1 rule for a source, and it is read by no code; 5 `where` filters on what is asked for | `catalog/sources/au.yaml:125` (`exclude_keys_in`) | as 4 | yes |
| **7. Records are one site, or are not** | 0 pairs named by hand. 1 rule by key, 5 by distance and name, 3 to the nearest site; 2 sites grouped for a dossier | `au_nsw_mineview.yaml:26`; `catalog/sources/au.yaml:67`, `:255`; `catalog/dossier/sites/AMA-HI345ZFFHR.yaml:4` | `src/minetl/registry` 5 | yes |
| **8. A document is, or is not, about a site** | 8 excluded, 1 included | `AMA-HI345ZFFHR.yaml:13`; `AMA-IYX7WQ5GYR.yaml:4`; `AMA-S7L6GRDB6F.yaml:4` | `catalog/dossier/sites` 13, all on 12-22 | yes |
| **9. A reviewer's remark or setting for a site** | 30 notes, 9 thresholds, 5 plans held, 1 tie | `AMA-Y22WUQNSR3.yaml:3` (position about 1 km out); `AMA-KJJR3NAMZW.yaml:3` | as 8 | yes |
| **10. Parsing works round a fault** | 31 rules and 6 checks described; 8 settings for case; per-source options such as `encoding`, `min_page_size`, `gappy`, `staged` | `catalog/sources/au.yaml:509` (no geometry for objects 1210 to 9554), `:1363` (`encoding: cp1252`) | `src/minetl/connectors` 44, `core/rules.py` 1 | connectors yes |
| **11. Words built into code** | 4 word lists for comparing names | `src/minetl/registry/sites.py:69`, `:73`, `:74`; `src/minetl/producers/resolve.py:56` | 3 for `sites.py` | `sites.py` yes; `producers/` no |

One place in `src/minetl` names a source in code: `facets/dossier/assemble.py:338`, a label on a fact. No other was
found. `catalog/enrich/` is a list of planned sources and holds no fix-ups; it starts no edition.

What starts an edition is `DATA_PATHS` and `NOT_DATA` in `src/minetl/jobs/edition_schedule.py`: all of `catalog/` but
`enrich/`, `minetl/prompts/`, `minetl/facets/dossier/` and three files. **There is no hosted CI** (no `.github/`
folder, no workflow on GitHub). The round the owner means is a pull request, the gate on the iMac (about 2 minutes) and the edition (about 90).

**What this says.**

1. Kinds 2 to 5, 10 and 11 say how to read a source. They are the mapping, and most of the volume.
2. Kinds 1, 7, 8 and part of 9 are about single records. They are few, they came in a burst when someone looked closely
   at 16 sites, and there is no good place for them.
3. Three things are written as if they took effect and do not: `depth_consistency_v1`, `exclude_keys_in` and the `check`
   on `date_recorded` are read by nothing in `src/minetl`.

## Goals / Non-Goals

**Goals:** a correction to a record without a merge; the publisher's data untouched; no correction silently applied to
data it was not written for; every corrected value traceable.

**Non-Goals:** a rule language. A second place for what a mapping says. Editing screens of our own.

## Decisions

### 1. Errata are data, read as a source

```yaml
xx_minetl_errata:
  kind: file
  url: https://huggingface.co/datasets/drksci/minetl-facets/resolve/main/errata/errata.csv
  options: {format: csv}
  native_id: id
  storage: keep
  cadence: always        # new: due on every run; an unchanged file costs one conditional request
  row_schema: erratum    # new: the JSON Schema in contracts/schemas its rows must meet
```

**Does the candidate hold?** In five parts:

| Claim | Holds? | Why |
|---|---|---|
| The standard connector reads it unchanged | yes | `file` reads CSV from a URL. The Hub answers a conditional request for an unchanged file with 304; checked on `manifest.json` of our own dataset |
| No code change, merge or edition | yes | nothing in git changes |
| Live on the next run | with one addition | a source is asked no more than daily today, so a second correction the same day would wait. `cadence: always` settles it (below) |
| Only the touched rows are redone | **no** | a step is one producer on one partition (`engine/app.py`), and `statement`'s partition is a source. The errata of a source go into that source's input hash, so other sources are not redone. `site` is one partition over every source and is redone whenever a statement changes |
| It is a source like any other | nearly | the publisher is us, so landing also puts the list in `minetl-source`. Harmless, and listed as unsure |

For scale: decoding nothing and building every facet from all mapped sources took 3 min 26 s (MEASUREMENTS.md, S7). One
source and `site` alone has not been measured.

**Why a new cadence.** No value in use means "ask on every run". The catalogue has `annual`, `continuous`, `daily`, `frozen`,
`irregular`, `monthly` and `one-off`; the runner knows `daily`, `weekly` and `monthly` and asks any other weekly
(`fill.py:58`, `:186`). `continuous` is the publisher's word on 84 entries, and giving it this meaning would ask those
publishers on every run. `always` is a period of zero in the runner's
table. A run makes passes until nothing is due, so a source that is always due is asked once in a run.

**Why in `drksci/minetl-facets`.** The owner's decision is two datasets, and what we say about a source is on the facets
side. The facets publisher deletes only under `facets/`, `cards/` and `schemas/`, and re-plans once when the dataset
moved under it (`publish_facets.py`), so a person's commit and a run's do not undo each other. A dataset of its own would
let write permission be given for errata alone. That is the better separation, and it needs the owner to change a
decision. With one writer today it is not worth asking for.

**Why CSV.** Data Studio edits CSV, TSV and Parquet in the browser and commits the result; the `file` kind reads CSV now.
JSON Lines has neither.

### 2. One shape

One row is one erratum, about one record. A blank cell means "not given".

| Column | Holds |
|---|---|
| `id` | chosen by the writer, unique, never used again |
| `source`, `table` | the catalogue id and the table resource, as in `tables/<source>/<table>/` |
| `key_column`, `key` | the publisher's column that identifies the record, and its value. Neither may be blank |
| `column` | the publisher's column that is corrected; for `link` and `unlink`, the relation (`same_as`, `part_of`, `site_document`) |
| `op` | one of the six below |
| `match_column`, `match_value` | the guard: what the publisher's value was when this was written. A blank `match_column` means `column`; a blank `match_value` means the cell was empty |
| `value` | the new value |
| `reason` | in our own words |
| `evidence` | a URL, or `<source>:<key>` of a record |
| `author`, `written_on` | who and when, as they say; the dataset's commit is the proof |

**The operations** (`contracts.ErratumOp`):

| `op` | Does | `value` |
|---|---|---|
| `replace` | the column is read as `value` | text in the column's own type; a geometry as WKT in the table's CRS |
| `clear` | the column is read as empty | blank |
| `exclude` | the record is not read | blank |
| `link` | the record has this relation | `<source>:<key>`, or a document's URN |
| `unlink` | the record does not have this relation | the same |
| `note` | nothing; says what is known to be wrong | blank |

**Six, and how there come to be more.** A CRS, a unit and the meaning of a word say how to read a source, so they stay in
the catalogue. An operation is added when a second real case needs it, and not before.

**The guard compares values, not a hash.** A person can read it, and it fails only when the thing the erratum is about
has changed. The hash of the whole record would go stale each time the publisher touched any column. Text over 200
characters is given as `sha256:<hex>`, which `errata draft` writes. Comparison is with the cell as decoded, not trimmed.

**Every kind in the inventory in this shape:**

| Kind | As an erratum |
|---|---|
| 1 | `au_qld_minocc, data, site_no, 578045, work_extent, replace`, guard the served text |
| 6 | `exclude`, guard the record's name |
| 7 | `link` or `unlink`, `column` `same_as` or `part_of` |
| 8 | `link` or `unlink`, `column` `site_document` |
| 9 | `note`. Thresholds, held plans and ties are settings of the dossier, not statements about a source |
| 2 to 5, 10, 11 | not expressible, on purpose: they are how a source is read |

A guard is one equality. A range ("deeper than 2,500 m") stays a limit in the mapping.

### 3. Order, conflicts, withdrawal

- Every guard is tested against **the publisher's value**, never against what another erratum made of it. So the order of
  rows in the file means nothing.
- A `link` or `unlink` says something of a pair, not of a cell, so what must be single is its relation and `value`
  together: a record can be parted from two documents (the architect's ruling, 2026-12-24).
- For one column of one record, at most one erratum applies. Two are a **conflict**: neither applies, the source keeps
  its last good facets, and both are reported. An `exclude` conflicts with any other erratum on its record. A `note`
  conflicts with nothing.
- A `link` and an `unlink` of the same pair are refused when the list is read. A pair that an `unlink` parts and a third
  record joins again is a conflict.
- To withdraw an erratum, delete its row in a commit. The dataset's history and the landed snapshots keep it. Deleting
  more than half the file is held by landing's existing drop rule until `run --accept xx_minetl_errata`.

### 4. What can become of an erratum

`contracts.ErratumState`:

| State | When | The source's facets |
|---|---|---|
| `applied` | the guard fits | are built with it |
| `recorded` | it is a `note` | are built |
| `adopted` | the publisher now says what we said | are built from the publisher's value |
| `stale` | the record is there and the guard no longer fits | are built from the publisher's value |
| `unmatched` | no such table or column, the key finds no record or more than one, or `value` is not of the column's type; the reason is printed | are built, without it |
| `conflict` | section 3 | **are held**: the last good ones stay |

`stale` does not hold, because the publisher's newer value is better evidence than a correction of the old one. A
conflict holds, because building either way would publish something nobody decided. `status` names every erratum that is not
`applied` or `recorded`.

### 5. Checks

Nothing on the Hub stops a bad commit. The roles its documentation lists are for a whole repository, and no required
check is described for a pull request. So every check is made on reading:

The first check is one function, `row_faults` in `contracts/rows.py`, for the rules of a row and those of the list as a
whole (a repeated id, a pair both linked and unlinked). Landing calls it with the record the entry's `row_schema` names,
and so does the command. JSON Schema cannot say the second kind of rule, so it is kept beside the schema, by record.

1. **Shape.** Each row meets `erratum.json`: a known `op`, a `value` where the `op` needs one, a reason, evidence, a
   guard. Ids are unique. A failure makes the body unreadable, and quarantine, which exists, sets it aside and keeps the
   last readable one. **The list is taken whole or not at all.**
2. **Sense.** The source, table, columns and relation exist, and `value` can be read in the column's type.
3. **Reach.** The key finds exactly one record. No erratum can touch more, so no cap is needed.

```python
# runner/errata.py: reads the store, writes nothing
async def check(errata: Sequence[Erratum], store: Files) -> list[Outcome]: ...   # id, state, records found, why unmatched
async def draft(store: Files, source, table, key_column, key, column, reason, author, today) -> str: ...   # a CSV row
```

Chosen while it was built, and accepted by the architect on 2026-12-24:

- An `exclude`, `link` or `unlink` has to give `match_column`: it has no column of its own that could stand for it.
- A geometry over 200 characters is hashed from its stored bytes, not from its WKT, which a new version of the library
  could write differently.
- `draft` writes a `note`, and asks for `--reason` and `--author`, which only the writer knows. The writer then changes
  `op` and gives a `value`.
- What a `link` points to is checked for its form only: `<source>:<key>` names no table or column to look in.
- `status` and `run` exit 1 for an erratum that is neither `applied` nor `recorded`.
- An erratum that cannot be compared, or whose table cannot be read, is `unmatched` with the reason: no row ends a run.
- `5.0` is the whole number 5, and a time that names no zone is in the column's zone, so a bare date is its midnight.
- `draft` prints the header and the row, a `replace` with `--value` and else a `note`. It refuses a value that is not of
  the column's type or is there already.
- Why a list was refused is found by reading the stored body again (`status`), as a run row keeps the class alone.
- A list is under the same drop rule and the same wait after failures as any source. `run --accept xx_minetl_errata`
  releases both.
- The columns that find a record are read whole. Of any other column only the row group with the record is read.

`python -m minetl.runner errata` prints an id, a state and the number of records its
key finds for each, then the count of each state, and never a publisher's value. `--file` checks a local copy
before it is committed, or a pull request's copy once downloaded. This is the dry run. It cannot be forced on a
person who commits straight to the dataset, which is why `run` makes the same checks.

**Who may write:** whoever has write permission on the dataset. Anyone else can propose, by a pull request or a
discussion on it.

**When the list cannot be had:**

| What happens | What the run does |
|---|---|
| The Hub does not answer | uses the last good list, and `status` says the source is failing |
| The new list is malformed | the same, and names the row and column |
| No list was ever landed, or its tables are missing | builds no facet that reads errata; the published ones stay |

An empty list is a file with a header and no rows. It is never the same thing as no list.

### 6. Applying them

Moved to the change `errata-application`, on hold with the mapping layer.

### 7. What moves and what stays

| Fix-up | Where | Why |
|---|---|---|
| Known faults of kind 1; the position of General Grant and CR2109's labels as `note` | errata, as its first rows | about one record; no home today |
| Documents excluded or included (9), grouped sites (2) | errata, **at the cutover** | about one record. The frozen pipeline reads the YAML until then, and two copies would be a compatibility layer (D174). The rows are written and the YAML deleted in one step |
| Thresholds, held plans, ties | stay | settings of the dossier |
| Crosswalks | stay | the meaning of a publisher's vocabulary, already in a standard format (SSSOM) with author, justification and confidence; not changed since they were written |
| Placeholders, CRS, units, constants, limits, columns set aside | stay | how a column is read; changing one goes with changing the mapping |
| Match rules, word lists, parsing | stay | code, with tests |
| `size_band_v2`'s "MILLION TONES" | stays | the rule is written, and not yet built |

### 8. Alternatives

| Alternative | For | Against |
|---|---|---|
| **YAML in `catalog/`** (today) | reviewed before it takes effect; tested with the code | a merge and an edition for each; no guard; nowhere for a record |
| **DuckDB SQL** | an engine we would not write; any condition | a file of statements says neither why nor on what evidence, and cannot say it is stale; a patch can do anything, so nothing can be checked before it runs |
| **JSON Patch (RFC 6902)** | a standard; its `test` operation is exactly our guard, and a failed `test` fails the patch | addresses one JSON document by a path, not a record by its key; no place for reason or evidence; nobody can edit it as a table. We take its idea and the word `replace` |
| **JSON Logic** | a small, portable rule format | decides and cannot set: "no setters", in its own words. We would still need the rest |
| **Frictionless Table Schema** | a standard for checking tables | checks and does not correct. For checking, JSON Schema does the same and is in use here |
| **SSSOM for everything** | in use here | maps a term to a term; has no record, guard or new value |
| **Hub discussions or pull requests as the store** | a conversation with each proposal | text, not rows. Good for proposing, and used for that |
| **Hub revisions** | history, authors, the way back | a version of the list, not the list. Used |
| **A webhook that checks each commit** | early warning | needs a listener that stays up, which the standing brief rules out (`openspec/config.yaml:22`) |

One web search for a standard format for corrections to tables found none, only features of single products.

### 9. Claims about other people's software

| Claim | State |
|---|---|
| Data Studio edits cells of CSV, TSV and Parquet and commits them | verified: <https://huggingface.co/docs/hub/en/datasets-editing> |
| It can add a row; it works on one table of many; what someone without write permission gets | **untried, for the owner**: it commits as whoever is signed in, and nobody signed in for this. To try: open `errata/errata.csv` in the dataset's Data Studio, edit a cell, add a row |
| Anyone can open a pull request on a dataset, without a fork; a file can be proposed as one from the browser | verified: <https://huggingface.co/docs/hub/repositories-pull-requests-discussions>, <https://huggingface.co/docs/hub/repositories-getting-started> |
| Roles are for a repository, not a path | the documentation lists none for a path, <https://huggingface.co/docs/hub/organizations-security>; that none exists is **unconfirmed** |
| No required check or review can block a merge on the Hub | not described on the pages read; **unconfirmed** |
| Webhooks fire on commits and pull requests, after the event | verified: <https://huggingface.co/docs/hub/webhooks> |
| `resolve/main` answers `If-None-Match` with 304 for an unchanged file | verified by `curl` on `manifest.json`, 2026-12-24. Through our own client: **unconfirmed**; task 1.3 |
| JSON Patch's operations and `test` | verified: <https://datatracker.ietf.org/doc/html/rfc6902> |
| JSON Logic has no setters | verified: <https://jsonlogic.com/> |
| Table Schema validates only | verified: <https://specs.frictionlessdata.io/table-schema/> |
| SSSOM has no record-level correction | **unconfirmed**: its specification pages did not load; read from our own files |
| A CocoIndex component whose memo key is unchanged is not run | as this repository uses it (`engine/app.py`, `test_run.py`) and the `cocoindex` skill says |

### 10. Later, if needed

Nothing here is specified or built. It is written down so that it is not worked out again.

- **An erratum for every row with a value** (no key). It would need a stated limit on how many rows it may touch, and an
  order: one that names a record beats one that matches by value. Today those cases are the mapping's.
- **Operations for a CRS, a unit or a term of one record.**

## Risks / Trade-offs

- **A wrong correction is live after one run, with no reviewer.** → Each touches one record; the
  audit shows every use; deleting the row undoes it on the next run.
- **Errata become a second mapping.** → It cannot say one: every erratum names a record, and there are no
  rules, ranges or expressions.
- **A conflict holds a whole source.** → Only its facets, and the last good ones stay. `status` names the two rows.
- **Publishers renumber.** → `key_column` lets the writer choose the publisher's own number over a server's object id,
  and the guard catches a number that now means another record.
- **The list is public.** → The reason and evidence are published. Access judgements may not be written there; the card
  says so, and no check can tell.
