# Adversarial review of the comparison

Reviewed on 28 December 2026: [comparison.md](comparison.md) and [findings.md](findings.md) at `d9378109`. The reviewer
wrote neither. Times are UTC, December 2026. Paths follow the comparison's convention.

**Result: the gate does not pass yet. Four findings block it (B1 to B4).** All four are corrections to the text. None
needs code. The comparison is otherwise sound: most verdicts hold when the code is opened.

## How it was checked

- **Owner's words.** A script took every plain-text owner message (user entries, queued commands, queue operations) from
  the three `ama` sessions: 680 distinct messages, 21 to 28 December. The `minetl` project folder holds no session file.
  They were read before the comparison's list. A few long messages of 21 December were read only in part.
- **Quotations.** All 85 quotations of the owner were matched by script. Every one is verbatim, and every time given is
  right. The 9 quotations of our own answers are verbatim too.
- **Verdicts.** Every "contradicts" and "missing" was opened in the code or document it names, and 8 of the 12 "agrees"
  (1, 4, 17, 19, 20, 28, 36, 44).
- **Not checked.** The row counts read from the store: `~/minetl-runs/source` was off limits. That includes the "24 of
  38 files are empty" of row 14 and the empty files of row 25. The code that drops the features is confirmed.
- **CocoIndex.** Version 1.4.0 as installed on the iMac, its source, its current documentation (through a page
  summariser), and a synthetic trial.

## Blocks the gate

### B1. Things the owner said about this layer are missing

Each needs a row, or a line in section G with the reason it is not this layer's.

| Owner, verbatim | Why it matters here |
|---|---|
| "do an initial test of cpu tokenisatin / embedding of coupled / mapped facets / nodes i.e. a Location or Coordiante or Mapsheet facet assocaited with docuemnt[s] that can be optional required, etc etc -- just translates to synthetic data / faets [tables in the intermediate layer]" (22 Dec 17:07) | The owner places these tables **in the intermediate layer**. Section G says embeddings and tokens are not this layer's, and rows 22 and 25 quote parts of this sentence without its end. The producer may live elsewhere; the tables and their links are this layer's |
| "conscuious that there maybe synthetic fields in the onotlog ylayer i.e. field 1 + field two, so if one of them is backfileld hte othjer changes or updates idk" (22 Dec 15:07) | A property computed from other properties, recomputed when one changes. No row covers it. Row 34 covers cascades between facets only |
| "can cocoindex sparse or dense manifese i.e. lazy or upfront the ontolgoy layer tables or views of that (materialized or not)?" (22 Dec 15:07) | The direct question behind row 39, and not quoted there |
| "plus row level versioning (or more etc)" (22 Dec 14:57); "give a view row or field a version" (22 Dec 15:28); "etags / versioning and cascading updaets / deletes / inserts or whatever?" (22 Dec 15:51) | Asked three times. `row_hash` and the Hub commit may be the answer (D174). The comparison must say so |
| "it will just be really slow and cumbersome do do a whole cicd round if they live in soruce control" (23 Dec 20:35) | The constraint that decides where errata live. Row 29 stops before it. It bears on every rule kept in YAML, so on question 2 too |
| "much of the value is having the source and synthesized strucuted dataset generated as part of the end result" and "only truly transient artifacts should be expunged or not persisted" (22 Dec 17:35) | It pulls against row 39 ("each facet says stored or view"). The default is stored; a view is the exception and needs a reason |
| "why can't we use osm data for all place names distnaces coords towns whatever pois etc -- rather than disparate datasets" (21 Dec 23:52) | The original OSM decision, and what sets its scope. Row 24 quotes only the reply to it, "that takes care of things globally" |
| "even more egant and buaetifully designed than the conversaoit and specs we discussed around it" (24 Dec 15:05) | The header cuts the sentence after "designed". The cut half is the standard: better than what was discussed, not equal to it |
| "keep ensuring all work and changs are anaysed planned ideated and extend ontop existin specificaitons" (24 Dec 16:26) | The new change must extend the specs in force |

Notes, for one line each: content types on properties ("field is a bad name since sources could just have blbos idk --
relation?", 22 Dec 17:38), and "pretty much just works / autoconfiures runs itself recovers" (22 Dec 17:40).

### B2. Row 13 and finding 6 state something false

"No code under `src/minetl` reads `catalog/model`" is wrong. `runner/add.py:415` reads `catalog/model/attributes.yaml` to
draft a mapping. `runner/catalog_tables.py:209` reads `catalog/ontology/attributes.yaml` for the labels and units of `site`.

The truth is worse than the row says. There are **three** lists of attributes: `catalog/ontology/attributes.yaml`,
`catalog/model/attributes.yaml`, whose header says it extends the first and is to be folded into it, and
`registry/sites.py:46-62`. The verdict "contradicts" stands, because the producers read neither file.

**Correction:** say that no *producer* reads either, name the two readers, and require one registry of attributes. "Generate
from the ontology" is not a design while there are two. `survivorship` is indeed read by no code, and is in both files.

### B3. Principle 2 and row 33 point at the wrong unit of work

"Its unit is the smallest thing that can change alone" means a component for each record. Measured, that is the wrong
grain for a full table (F2 below). It is also not what CocoIndex says: its guide asks for one component per source item,
such as a file, and calls the choice a sync boundary. "Recompute rows, not shards" (row 33) was **our** answer, not the
owner's. The owner asked for no needless cascade and no full rescan.

**Correction:** the unit is a source table, or a bounded partition of a large one. Rows are compared inside it, and an
unchanged result stops the cascade. Row 33's real defects stay: one crosswalk redoes every source, and one change
rebuilds every site. Both are too coarse, and partitions fix both.

### B4. The five owner questions are mostly not the owner's

See "The owner questions". One remains, and it is asked too early.

## To correct

1. **Row 6 leaves open what can be settled.** See F1. ADR 0003's reason, "batches per component, not per output file", is
   not true of 1.4.0: actions are batched by sink, across components. Its decision still holds, for another reason.
2. **Row 8, "PLAN.md ... never mentions the SQL proposal again", is too strong.** PLAN.md:979 and :1000 keep "DuckDB SQL as
   the one expression language". It never applies it to mappings. So PLAN.md contradicts itself, which is the better finding.
3. **Row 2, "No direct answer", is out of date.** On 23 December at 20:35 the owner pasted our list, whose first item was
   "approving a new layer", and answered "I want you do do everything except spending and deploys". `OPERATING.md`
   already says that the architect approves each layer.
4. **Row 18 is softer than it looks.** D118 is marked "design", D174 is the owner's, later, and forbids "old-id maps".
   That is a superseded decision, not two in force. Mark D118 superseded.
5. **Row 32 and finding 9, "port the checks":** one of the 12, `retirement-aliased` (`checks/harmonise.py:170`), enforces
   D118. Porting it would restore what D174 forbids. Another, `no-legacy-flag`, guards a word already removed. The guard on
   lost ids (`runner/publish_facets.py:260-263`) also counts an alias as a rescue, and must change with it.
6. **Quotations used for something else.** The words are right and the subject is not. Say so in the row, as row 8 does.
   - Row 20: "select what provenance ... it would accept" is about a caller and a backfill, not conflicting values.
   - Row 32: "enum values / ranges / validations" is about the schema visualiser, not checks after mapping.
   - Row 34: "any query must be determnistic" is about queries and their cost.
   - Row 36: "idempotency if a backfill fails" is about fills.
   - Row 39: "pass-throigh without persistance" is about sources.
   - Row 16: "we want all regions in" is about the list of underground mines.
   - Row 14: "type Working implements Node & Spatial" is an example of GraphQL syntax. The better evidence is 22 Dec 14:57.
7. **Row 31 cuts the sentence.** It goes on "and has to be migrated (old versions arcbhived)". D174, later, overrides
   that half. Quote it and say so.
8. **Row 20 has two verdicts in one cell.** Split it: keeping both values *agrees*, ranking *contradicts*.
9. **In question 2, "SQL cannot say what it left out", is not shown.** The columns a query reads can be compared
   with the columns the table has. Unmapped *words* are the harder case, for either form. Remove it or test it.

## Framework facts

Trial: synthetic rows of five short columns, through `~/bin/imac-build`, one process, CocoIndex 1.4.0, usage tracking off.
The machine was shared, so times are rough. The folder was deleted. Figures for 2.5 million rows are straight-line
extrapolations, not measurements.

### F1. Can a Parquet target own rows declared by components? Yes, but it should not be used for a published file

The API supports it. `TargetActionSink.from_fn(..., child_handler=...)` makes a container, and each component declares its
own rows under it (`_internal/target_state.py`). In the trial, a file was the container and rows were its children:

- A row whose component was gone was deleted from the file: 2,000 rows became 1,999.
- The sink receives **only the changed rows**. Parquet cannot be edited in place, so each batch reads and rewrites the
  whole file. 10,000 row components caused **93 rewrites** of one file. Ten partition components with 40,000 rows caused 3.
- **When the state is lost, rows that left stay in the file.** After the state was deleted and 1,990 rows were declared,
  the file still held 1,999. Our rule is that the state is a rebuildable cache, so this target would break it unless the
  file is thrown away with the state.

So: keep whole files as the target state, through the built-in file target. `runner/compact.py` does not earn its place by
the API's limits, though. With one component for each published file, the merge has nothing to merge. What it still does is
publish to the store and skip what is unchanged. The design should say what remains of it.

### F2. What does a component for each row cost?

| Grain | Rows tried | First run | Nothing changed | One changed | State | Peak memory |
|---|---|---|---|---|---|---|
| One component a row | 10,000 | 11.1 s | 1.5 s | 1.5 s | 7 MB | 132 MB |
| One component a row | 40,000 | 58.7 s | not reached (60 s limit) | not reached | 26 MB | 330 MB |
| 10 components, rows declared | 40,000 | 3.8 s | 0.2 s | 0.75 s | 12 MB | 98 MB |
| 10 components, rows declared | 200,000 | 12.9 s | 0.2 s | 1.3 s | 59 MB | 270 MB |

At 2.5 million rows, **a component a row** would take about 45 to 60 minutes for the first run, about 6 minutes to find
that nothing changed, 1.6 GB of state and, if memory keeps growing as it did, about 16 GB on a machine that has 17 GB.
**Partition components that declare rows** would take about 3 minutes, a fraction of a second when unchanged, 0.7 GB of
state and about 3 GB of memory. None of this includes the mapping itself. A component that declares one whole file, as
today, tracks no row at all.

### F3. Is a table or a partition the intended grain?

It is within the framework's guidance, not prescribed by it. The guide says that a single component is simple for small
data, and that as data grows one should break it down "into one component per source item (e.g., one per file)". Our source
item is a stored table. The guide says nothing of a row or a partition and gives no costs, so the numbers above are the
argument. A component a partition also isolates failure, which row 36 wants for `site`.

### F4. `resolve_entities`

The claim in question 3 is right, and confirmed in the source: it takes names only, embeds each, and compares pairs above
a cosine threshold with a resolver we supply. It has no place for coordinates or keys. It does not do what site matching needs.

## The owner questions

| # | Whose | Why | Recommendation |
|---|---|---|---|
| 1. New layer or wrap | **Architect. Answered** | The delegation of 23 December names approving a layer, and a design better than the specs (24 Dec 15:05) rules out wrapping | The recommendation is right. Record it, do not ask |
| 2. Our own mapping reader | **Owner**, later | A mapping language of our own, where the framework offers plain functions and we proposed SQL. It needs agreement by the rule of 23 Dec 15:32 | **Premature.** It asks for a yes and promises the evidence afterwards. Build neither: map one real source on paper both ways, count, then ask once with the numbers |
| 3. Our own matching rules | **Architect** | No framework feature is replaced (F4) | Right. Record an ADR that says why neither `resolve_entities` nor Splink decides an id, and that we once proposed Splink |
| 4. Population of places | **Architect**, and not this layer | It belongs to `places` in `s9-app-tables` | **Wrong.** Accepting a loss contradicts "not lose progress" (23 Dec 20:35). There is no conflict to settle: the OSM decision covers names, distances, coordinates, towns and points of interest. Population can come from Wikidata as an ordinary source and stay a separate, credited value. The old rule already uses it only where OSM has none (`facets/gis/gazetteer.py:8`) |
| 5. Ids at the cutover | **Answered** by D174 | "No ... old-id maps" | Right, and not a question. State how many ids change |

Also answered already, and rightly not asked: D176 (nothing in this layer alters or filters source data).

**What is left for the owner: question 2, once, with numbers.** Nothing in the design so far needs spending or a deploy.

## Notes

- `inference-layer`, cited in row 23 and section G, is not in this branch. Name the branch, or the reference cannot be followed.
- Finding 11 is confirmed: the comment at `runner/cycle.py:539` and the early return at `runner/run.py:546-549` both
  disagree with what the run does.
- Row 29 is confirmed: only the command line imports `runner/errata.py`. No producer does.

## To pass the gate

Correct B1 to B4 in the two files, then have the changed rows read once more. The other corrections can go in the same edit.
