# Design: the unify layer

**Status: second version, approved by the owner on 28 December 2026 and being built** ([proposal](proposal.md)), and
amended the same day (below). The first version was reviewed adversarially ([review-design.md](review-design.md)) and
found not ready: its shape held, its vocabulary was copied and not worked out, its loop could not start on a new source,
and its rows did not hold the harder mappings. This version answers every finding; the table at the end of the review
says where. The public page is [`docs/guide/unify.md`](../../../docs/guide/unify.md) and the pages it lists.

**Amended after the approval.** The owner, 28 December: "ai has to be used for mappings / ontolgoy etc -- all of that
layer -- do it yourself first but include relevant provider / anthropic sdk settings". So the model is the proposer
from milestone 1, for all of it, and milestone 1b is part of milestone 1. Rules give it evidence and check its answers.
Its first answers are made by Claude in a Claude Code session. The free form is what still works with no model, and
the local embedding model is dropped. Kept as approved: the bounds, the trial, the record in `change`, and that a
question is asked once. Changed: section 3 ("The model proposes"), section 5 ("Proposers", "Questions and answers",
"Cost") and the rows of sections 8, 9, 10, 12, 16 and 18 that named the free form or the embedding.

The owner, 28 December, on what the layer is for: "true north i.e. automated adaptive / 'golden' (i.e. ai inferred
best use of standards / commonality) for ontology / mappings". So three things rule this version:

- **Golden.** The vocabulary is worked out from all the sources and the standards together, and is measured.
- **Adaptive.** It changes by itself, inside bounds, and undoes its own change when a later check fails.
- **Versioned.** Every change is a row that says why, on what evidence, and what it did to the data.

Input: [comparison.md](comparison.md), [findings.md](findings.md), [review.md](review.md) and
[review-design.md](review-design.md); the rules agreed on 22 December (`docs/guide/policies.md`, "Rules"); the
owner's messages of 21 to 28 December and the answers given to them (section 17).

## 0. What was read

| Read | How |
|---|---|
| `AGENTS.md`, `openspec/config.yaml`, `OPERATING.md` (roles, scope, held, iMac, design check) | in full |
| `comparison.md`, `findings.md`, `review.md`, `review-design.md` of this change | in full |
| `later-shared-work`, `mapping-as-built`, `errata-application`, `layer-names` proposals; ADR 0010 | in full |
| `docs/guide`: policies, corrections, glossary, roadmap, README, schema (the unify part) | in full |
| `NAMING.md` sections 2 to 8, `GLOSSARY.md` | in full |
| The owner's 711 messages of 21 to 28 December (private notes, 1,603 lines) | **in full, by the architect, for this version** |
| The 47 messages that the comparison did not quote (private notes) | in full, by the architect |
| The answers of 21 to 28 December (private notes, 6,012 lines) | **by the architect, for this version:** lines 1 to 5,480 in full, in pieces; the last 530 lines (24 to 28 December: run reports, milestone tables, the inference design's rounds) by their headings and by every line that names the vocabulary, a mapping, matching, a version or a standard |
| `catalog/mappings/au_qld_minocc_db.yaml` (454 lines), `cz_cgs_dulni_dila.yaml`, `au_qld_minocc.yaml`; `catalog/ontology/proposed/global-sources.yaml`; `catalog/ontology/attributes.yaml`, `catalog/model/{attributes,kinds}.yaml`; one vocabulary, one crosswalk; `core/rules.py` by its signatures | in full or as said |
| `PARITY.md`: the lists O1 to O48, P1 to P24, R1 to R17, H1 to H10 and their states | the tables in full; the prose not |
| `source-review/review.md` sections 7 and 10 (another working copy) | in full, for the first version |
| CocoIndex: the project skill; the documentation's text for entity resolution, change detection, granularity, mounting, the two knowledge-graph examples | the parts named, for the first version |
| `HARMONISE.md`, `ONTOLOGY.md`, `IDENTIFIERS.md`, `FACETS.md`, `EXAMPLE.md`; history: `SPEC-UOD`, `SPEC-MODEL`, `SPEC-INGEST`, `SPEC-IDS`, `COCOINDEX-REVIEW` | by a reading agent, 8 to 12 lines each; not by the architect. `ONTOLOGY.md` J12 and J20 and `HARMONISE.md` Identity 3 as the review quotes them |
| What is built for documents, `PLAN.md` sections 1b, 2a and 9, ADR 0006, `s4` to `s6`, `storage-destinations`, the inference design on branch `inference-layer` | by a reading agent, with paths and lines; the inference design's first five sections also by the architect |
| `DECISIONS.md` D67, D77, D79, D86, D103, D112, D116, D118, D154, D163 to D181 | the rows, in full |
| **Not read:** `PIPELINE.md` (3,141 lines), `ARCHITECTURE.md` and `PLATFORM.md` beyond a summary, `PLAN.md` outside the sections named, the code of `sources/harmonise.py`, `features.py`, `registry/sites.py` beyond their heads, the specs in history beyond the summaries, the text of INSPIRE's and EarthResourceML's schemas (the review read INSPIRE's; this design asserts no match of its own, see section 3) | |

**Checked, and by whom.** In their own documents on 28 December, by the architect: SSSOM's columns, LinkML's
generators and `unit.ucum_code`, linkml-map's statement that its model "is not yet fully stable". By the reviewer,
on the stored tables and in the standards: every measured figure marked *(review)* below. **Not run for this
version:** anything. The iMac did not answer, so this version is writing only; what it says of SQL is written and not
run, and is marked.

## 1. The idea

**A row that says one thing, who says it and how sure; one written order that chooses; and one loop that changes the
rows and writes down why.**

| Question | A row of | Says | Who may say it |
|---|---|---|---|
| What does this column, this code, or this property mean? | `mapping` | this column is that property; this code is that term; this property is that concept of a standard | a person, the publisher's own description, a rule, a model |
| What does this record say? | `statement` | this record has this value for that property | the publisher, a person (an erratum), a rule that reads text, a model |
| How are these two records related? | `link` | they are the same thing, or one is part of, or about, the other | a person, the publisher, a rule, a model |
| What changed, and why? | `change` | this property, term, mapping row or order was added, renamed, merged, split or undone, for this reason, with these figures | the loop, or a person |

Every row carries `origin`, `confidence` and what it rests on. Rows that disagree are all kept. What a reader sees is
chosen from them: `member` (which thing a record belongs to), one table for each kind (`site`, `working`, …) and `cell`
(which statement a shown value came from).

**One loop.** It finds what has no meaning (a table, a column, a code), proposes, tries the proposal on the real
tables to one side, applies it whole when the trial passes, writes a `change` row, and takes its own change back when
a later build fails the same trial. Working out the vocabulary for the first time (`derive`, section 3), mapping a
source nobody has seen (section 5), and merging two properties a year from now are the same loop with a different
size of input.

**What this deletes.** There is no separate machinery for automatic mapping (a proposal is a `mapping` row of another
origin), for the vocabulary's history (it is the `change` rows), for corrections (an erratum is a row said by a
person, which comes first), for documents (a document is a source whose records are found by reading), for conflicts
(they are the rows not chosen), for old ids (`member` leads from any record to its site), or for a queue (what is
missing is worked out each run).

Concepts a reader has to hold: **kind, property, term, mapping, statement, link, choice, rule, change.** Nine. The
layer as built has the first eight in other words and also: interpreter, crosswalk, namespace, registry, anchor,
priority, alias, conflict table, staging, compaction, base and derived stage.

**Words.** New to `GLOSSARY.md`, to be added with the build: *record* (one publisher's row about one thing), *key
space*, *term*, *piece*, *choice*, *change*, *golden* (a fact or a measure that the vocabulary must keep true).
*Rule* was reserved there and is now used. Every other word is the glossary's.

## 2. Universe of discourse

Seven kinds to start from. They are today's, and they are an input to `derive`, not a result of it: `derive` may
propose another kind or fold two, as a change of the kind *restructure* (section 5).

| Kind | Is | Nearest in a standard | Today |
|---|---|---|---|
| `site` | a mine, prospect or mineral occurrence; a group of mines is a site of kind group | INSPIRE `Mine`, `MineralOccurrence`; EarthResourceML | `site` |
| `working` | one physical feature of mining: shaft, adit, pit, dump, opening | none that is the same. INSPIRE's `MiningFeatureOccurrence` is "a spatial representation of a MiningFeature" (a mine or an activity), not a shaft *(review)* | made and dropped (finding 1) |
| `document` | a report, plan, map, article or image set, with its files | INSPIRE `DocumentCitation`; CSL-JSON for the citation | `document`, built by a producer of its own |
| `place` | a named area or point that is not a mine: town, region, country, mining field, map sheet, basin | none; `place_kind` terms | made and dropped |
| `party` | a person or body with a role | INSPIRE `RelatedParty` | in `catalog/model/kinds.yaml`, not built |
| `tenure` | a title to mine or explore | referenced by INSPIRE | as above |
| `event` | something dated that happened or was measured at a site: production, a resource estimate, exploration, a find | INSPIRE `MiningActivity`, `OreMeasure` | `activity` and `measure`, not built |

**No match to a standard is asserted in this design.** The first version copied "exact" matches from
`catalog/model/attributes.yaml`, and the review found two of them wrong (the depth of a working is not INSPIRE's
`EarthResourceDimension.depth`, which is the deposit's). The column above says *nearest*. Each match is made by
`derive`, with the standard's definition quoted beside it, and is one of `exact`, `close`, `broad`, `none`.

- **Folded:** `activity` and `measure` become `event`, told apart by `event_type`. Unsure: section 16.
- **Not kinds:** a *term* (a value from a vocabulary); a *file* (bytes, known by SHA-256); a *piece* of a file
  (section 8).
- **Identity.** A thing is known by its records. A **record** is one publisher's row about one thing:
  `urn:minetl:<kind>:<key space>/<key>`, the URN of `IDENTIFIERS.md` without an edition. The *key space* is the
  publisher's numbering; two tables that share a numbering (the two MINOCC distributions) give the same record id, so
  their statements meet with no matching at all (D163).
- **Relations** are properties whose value is another record: `site` of a working, `about` of a document, `within` of a
  place, `holder` of a tenure, `same` between two records. Each is declared with its target kind, whether it is many
  and whether it is required. A stored relation is a `link` row.
- **Out of scope:** geology beyond a term; rasters and imagery as pixels (source layer, by reference); any judgement of
  access or safety (private, never in these tables); scenes, posters, pages and slugs (consumers); who may spend
  (rules, section 9, and the inference change).

## 3. Vocabulary: worked out, not carried over

The first version moved today's lists into one file. Today's lists were written for Queensland and grew source by
source. They are **one input**. The vocabulary is the result of a step that runs before any mapping, and again
whenever sources are added.

### `derive`

```python
def profile(table: StoredTable, described: PublisherDescription) -> list[ColumnProfile]:
    """One row a column: name, the publisher's alias, description and unit, type, fill, distinct count, the commonest
    values with counts, the labels of coded values, a number's range, the language. No row of data leaves the table."""

def group(profiles: Sequence[ColumnProfile], prior: Vocabulary) -> list[Group]:
    """Columns that mean one thing, across publishers and languages. The same for the labels of coded values."""

def align(groups: Sequence[Group], standards: Sequence[StandardElement]) -> list[Match]:
    """Each group against each standard: exact, close, broad or none, with the standard's definition quoted."""

def derive(profiles, prior, standards, answers: Sequence[Call]) -> list[Change]:
    """The recorded answers become properties, terms and mapping rows, each a proposed change with its evidence. The
    loop of section 5 tries and applies them. It reads answers and asks nothing, so it is the same with no network."""
```

| Step | What it reads | What it gives |
|---|---|---|
| 1. profile | every stored table, and the publisher's own description of its columns (asked of the source layer: section 14) | `profile`: about 16,900 rows for 589 sources, and one row for each coded value |
| 2. group: the model, question `vocabulary` | profiles; today's lists, crosswalks and mappings as groups already made by a person; the proposals of 21 December for the United States and the Czech Republic (`catalog/ontology/proposed/global-sources.yaml`: a name, an elevation, an azimuth and a length for a working, `within_area`, twelve working types) | groups of columns; groups of labels |
| 3. align: the model, question `standard` | the groups; INSPIRE Mineral Resources, EarthResourceML, GeoSciML and the CGI vocabularies, each landed as a source like any other and read as rows of element, label, definition, parent | `mapping` rows from a property or term to a standard's concept, with the definition quoted |
| 4. name and define: the model, in its answers to `vocabulary` and `change` | a group, its evidence, its matches | a property or term: name, definition, type, unit, kind, range, and when it applies |
| 5. measure | the result | the golden measures below, and a comparison with today's list: which of its properties and terms were found again, which were not, which are new |

**A group is the mapping.** Putting a column in a group *is* its mapping row: the column means the group's property.
So there are not two mechanisms, one that builds the vocabulary and one that maps columns to it. A new source's
column is a profile that joins a group or starts one (section 5).

**Evidence on every property and term:** how many columns, tables, sources, publishers and countries state it; how
full they are; the standard matches. A property that only one publisher states is kept, and says so. This replaces
`ONTOLOGY.md` J12, which let a term in only above a stated count, and it re-opens J20, which left the Northern
Territory's `DEPTH` unmapped because 266 of its 752 rows are occurrences never worked, where it is the depth of the
orebody *(review)*: two meanings in one column are a case for section 4, not a reason to leave the column out.

### The model proposes; rules give evidence and check

| Part | The model | Rules |
|---|---|---|
| which kinds, properties and terms exist; which columns are one group | proposes, names and defines them | measure the columns (`profile`), sort them so that like columns are asked about together |
| a match to a standard | says `exact`, `close`, `broad` or `none` | find the quoted definition in the standard's own text, or refuse the answer |
| a table's kind, key and language | proposes | test the key, the country and the names (the bounds of section 5) |
| what a column or a code means | proposes, with what it rests on and how sure it is | check that every column is answered, every name exists, every citation is in the evidence and a shape query runs |
| a column that repeats another, or is the code of a label | is not asked | measure it by a join, and set it aside |
| merge, split, restructure, rename | proposes, with the written condition a split needs | find the pairs to ask about: one column given two properties, one name given two meanings |
| the blind second look | another model, or another agent of a session, shown the same evidence and not the first answer | compare the two |
| whether a proposal is used | nothing | the trial and its bounds, as approved |

**With no model** what was answered before still holds, because answers are recorded inputs. New columns wait as *not
understood*, except the empty ones and the measured repeats, which rules set aside (section 5). That is all the free form is now: names alone scored
precision 0.58 and recall 0.27 on the curated mappings, far below the bar, and nothing is built to raise it.

**The local embedding model is dropped** (it was E8 and task 0.5). It was there to group across languages without a
model; the model reads the languages. It would be needed again only if so many columns came at once that like ones
could not be put in one question, and the class of a column's values, which needs no language, does that sorting.

### The form of the vocabulary

- **The truth is a file plus the changes.** `catalog/unify/minetl.yaml` holds what a person has written or
  pinned, and what has been adopted (below). The `change` rows in the repository that are `applied` are laid over it at the
  start of a build. The result is published as the tables `property` and `term`, and as the same file as built.
- **The file has LinkML's shape** (classes, slots, enums, `unit: {ucum_code}`, `exact_mappings`,
  `close_mappings`, `broad_mappings`). **We do not run LinkML:** our loader reads the
  file as plain YAML and checks it with our own pydantic model. Measured on a vocabulary of today's size (E4,
  28 December): 0.17 s and 28 MB, nothing new to install; LinkML's reader takes 0.52 s and 51 MB with 29 packages, and
  loads a range that names no enum without a word, which our check refuses.
- **Our additions**, in LinkML's `annotations`: `choose` (which value wins), `tolerance` (how near two numbers are
  one value), `applies` (when the property applies to a record: a SQL predicate over the record's own terms),
  `judgement: true` (a term that judges access or safety), `pinned: true` (the loop never changes it). Also, for the tables: `of`, `required`, `from`, `expression`;
  on a term `group`, `realm`, `from_year`, `to_year`, `summable`.
- **Names in code.** Tables and their columns are built at run time from the vocabulary as it stands. Code is
  generated only for the names that code itself uses: the kinds, the common columns, `origin`, `missing`, the
  operations of a change. A property that the loop adds needs no release.
- **Adopted.** `ontology adopt` writes the applied changes into the file from time to time, so the file does not
  drift far from what is live. Nothing depends on it; errata have the same state.

`origin` gains **`curated`**: said by a named person, with a reason. `missing` gains **`unknown`** (the publisher
says that it is not known, D77) and **`not_applicable`** (the property does not apply to this record, by its
`applies`: an adit has no depth to be missing).

### Golden

The vocabulary is good when these hold. Each is a row of `check` in every build, with its figure and its bound, and
each is shown on the schema page. A change that makes one fall is not applied (section 5).

| Measure | Wanted |
|---|---|
| columns with a meaning, by source, weighted by how full they are | rises; never falls through a change |
| properties and terms with a match to a standard that a second look has checked, the definition quoted | rises |
| pairs of properties that a blind second look calls the same thing | none |
| properties under which two meanings are mixed (a group whose golden facts are marked different, or whose values fall in two clusters that a look calls two things) | none |
| properties stated by no source; properties stated by one publisher only | none; few, each with its reason |
| the vocabulary worked out again with a tenth of the sources left out | nearly the same: the share of columns that land in the same group is published |
| columns of the left-out sources that still find a property | the share is published; it is the best single figure for "will the next source just work" |
| precision and recall of each proposer against what a person has written, one source left out | published; a proposer below the bar applies nothing by itself |

**Golden facts** are the fixed points. Each is a fact about the source, written by a person, with no property name
in it, so it stays true through a rename, a merge or a split:

```yml
# the form; the values and the second and third table names are invented
- record: au_qld_minocc/36271
  column: work_extent
  says: "a shaft 36.6 m deep"            # in plain words
  value: {number: 36.6, unit: m}
- same: [au_qld_minocc.work_extent, a_shaft_register.DEPTH]          # these two columns mean one thing
- different: [an_occurrence_table.DEPTH, au_qld_minocc.work_extent]   # the depth of an orebody is not a shaft's
```

A build passes when each fact gives exactly one statement with that value and unit, each `same` pair lands in one
property, and each `different` pair in two.

## 4. Mapping: rows for meaning, a query for shape

The first version said a mapping is rows, and gave rows three escapes: `when` and `value` (pieces of SQL inside a
row) and `read` (a named function). The review measured today's 38 mappings and found seven shapes the rows did not
hold. The coordinator asked for a paper test on the hardest tables, and for a fair look at the other way: SQL that a
model writes and the same trial judges. Both are below. **The recommendation changes.**

A range is two properties, `_min` and `_max`, and an end that is not stated has no value. A figure keeps the
publisher's word wherever its commodity is a close match.

**A table's mapping is one or more blocks. A block is an optional query, the record its rows are about, and a row
for each column.** A plain table is one block with no query. A table that also holds a list in a cell, or a report
beside the site, has a block for each: the plain columns are said once, in the block with no query, and each query
gives only what it reshapes. Milestone 0 measured why: 17 tables need a query's result beside their plain rows, and
one query over the whole table said the plain columns' statements twice (section 16). The rows hold no expression;
the three escapes are gone. What a mapping may say is a closed list, **as it stands after milestone 0**:

| Fact | On | Says |
|---|---|---|
| `lang`, `country`, `distance_m`, `copied_m` | table | the language; where its points must fall; how near another record of an equal name must lie to be matched to one of its own; of a source that copies positions, how near any record must (section 6) |
| `aside` | table | each stored column that no block reads, with one reason: `system`, `repeated`, `constant`, `projection`, `code_of`, `empty`, `not_understood` (not judged yet: it waits for the AI step; a model's draft of a table gives it only for a column with no settled property). A table outside the subject says `aside: out_of_scope` and nothing else: said of a whole table, never of a column |
| `record` | block | the record a row speaks of, or is: kind, key space, key columns; `compiles` (section 6); `lists`: this table lists the key space's things as its own source does |
| `query` | block | the file of a query that runs first (below) |
| `point_is`, `constant` | block | what a point stands for; a property with one value for every row of the block |
| `is` | column | the property. Several: the value goes to the first in the list that applies to the record (the vocabulary's `applies`); one with no `applies` always does, so it stands last |
| `of` | column | the term the value is about, a fixed term written with its list (`place_kind.MAP_SHEET`, `text_kind.LOCALITY`), or another column: a count *of shafts*, a report that is the reference *for the genetic model*. A bare name is a column, and the loader refuses one that is none |
| `part`, `with` | column | the column is one part of another column's value: `lat`, `lon`, `zone`, `from`, `to`, `unit`, `qualifier`, `accuracy`, `note`, `label` (the publisher's own name for the term, or for the record, that the other column holds) |
| `names` | column | its value names the property of another column (a table of type and value) |
| `to` | column | a relation: the kind and key space the column's value is a key in |
| `by` | column | terms are found by the publisher's `code` or by its `label`. A value with no code row has not been judged: it is a term of the publisher's own list, kept under the source's name, with the publisher's word as its label, until `derive` groups it. A code row with no term (`sssom:NoTermFound`) has been judged: the word names nothing of this list, so it makes no statement of that property and is kept as text in `<property>_raw`. A publisher's text is never lost |
| `unit`, `nothing`, `split` | column | the unit (UCUM); values that mean no value; a list in one cell, by a pattern DuckDB reads |
| `codes` | column | the file of the column's code rows, by its stem, in the source's mapping folder or in `catalog/crosswalks/`; a column may name two (approved 30 December; built with `map_table`, task 2.1c) |
| `readers` | column | the readers of free text allowed on it (the owner's "polyfills": the source says), each by name or with what the source tells it: the publisher's kinds it reads, key spaces, district letters |

That is 5 keys on a table (`copied_m` was added on 30 December), 4 on a block and 12 on a column (`codes` was added on 30 December), with 10 parts and 8 reasons (the eighth, `out_of_scope`, was added on 29 December). Against the list the owner
read: `shape` is `query` and stands on a block; `aside` stands on the table; one part (`label`) and one reason
(`constant`) are added. Nothing else is, and each misfit of milestone 0 is taken below.

**No presence or count from a word without a term**, judged or not: the word alone is kept, as the source's own term or as text. A judged word is never written as an `of`; where only an `of` names its column, it is kept as text.

**What the writer always does, and no row says** (found by milestone 0; today's mappings ask for each by a flag):
text is trimmed, and empty text is no value; a key that is a whole number served as a decimal is the whole number;
codes and labels are matched trimmed and without regard to case, and exactly only in a column where two code rows
differ by case alone; a number written with its unit ("999 metres") is read as the number and the unit, which must be
one UCUM knows or the value is `invalid`; the publisher's own text of every value is kept in the statement's `said`.

A crosswalk of the rebuild lies beside the mapping and its queries, in `catalog/mappings/<source>/`, which the
frozen pipeline's harmoniser does not read; a column names its files with `codes: <file stem>`, which also reaches `catalog/crosswalks/`.

Codes are rows too, in the 49 crosswalk files as they are (SSSOM): this value of this column is that term, or, for a
column that `names`, that property.

**A query** is one DuckDB `SELECT` over the stored table, kept beside the rows
(`catalog/mappings/<source>/<table>.<name>.sql`) and named by its block. Its result is a table whose rows are one
fact each; the block's rows say what its columns mean. It may unpivot, split a cell, join rows, cast, and cut or
build a key out of the publisher's own words and codes. It may not name a property or a term of ours: meaning stays
in rows. Its result holds the key columns of the block's record, the stored row it came from (`_row`; the first,
where it joins several), and, where one stored row gives several, their number (`item`), which the statement's id
holds: without it 3,157 of the 55,379 statements of `Host_Rock` shared an id *(review, R4)*.

**Every column is accounted for, by construction.** A stored column is in the table's `aside`, or has a row in a
block with no query, or is read by a block's query: DuckDB's own parser lists the columns a query reads
(`json_serialize_sql`, tried in the first version: 4 of 31 found). Every column a query gives, but for the key,
`_row` and `item`, has a row in its block. Otherwise the load fails and names the column.

**What is not mapping at all.** Reading a depth out of a sentence is not what a column means; it is a value worked
out from text. The 7 uses of `depth_phrase_v1`, and `dimensions_v1`, `mining_field_v1`, `location_note_v1` and the
like, are *readers*: free producers (section 9) that read a mapped text and say `derived` statements with the words
quoted. The mapping only says which readers a column allows, and what each is told.

- The readers are Python functions, not rows, since the three tables of rows cost 15.3 s against 12.6.
- A depth that a mining-history text states is the site's, and its evidence keeps the history row.
- A size stated as a range keeps the larger end, qualified `range`, and gives both ends as `_min` and `_max`.

### Paper test: the hardest tables

Written from `catalog/mappings/au_qld_minocc_db.yaml` (454 lines, 19 tables) and the Czech stub. Written here without
a machine to run them; **run since by the review, on nine of the 19 tables** ([second look](review-design.md)).

**`OreObs`** (76,293 rows; a table of type and value; today `route_by` with four routes). Rows alone.

```yml
OreObs:
  record: {kind: site, key_space: au_qld_minocc, key: SITE_NO}
  columns:
    Observation Type: {names: VALUE}        # code rows: MINERALS is ore_mineral; MINERAL DEPOSIT FORM is deposit_form; …
    VALUE: {by: label}                       # 612 distinct words: terms of the publisher's own list until derive groups them
    QUALIFIER: {part: note, with: VALUE}
    Ore Rock Name: {part: note, with: VALUE}
    COMMENTS: note
    Mine Name: {aside: empty}
    LAT94: {aside: repeated}                 # and long94; of Location
    MGA_ZONE: {aside: projection}            # and EASTING94, NORTHING94
```

**`Workings`** (21,251 rows; 13 columns, one a type of working, each `Y`, `0` or a count; today a named function,
`working_flag_v1`, 13 times). A shape query, then three rows.

```sql
-- Workings.sql: one row a site and a type of working
SELECT SITE_NO, type,
       v = 'Y' OR try_cast(v AS INTEGER) > 0 AS present,     -- Y: present; 0: stated absent; n: present, n of them
       try_cast(v AS INTEGER) AS count
FROM (UNPIVOT (SELECT SITE_NO, CAST(COLUMNS('^(OPEN_CUT|UNDERGROUND_WORKINGS|SHAFTS|ADIT|STOPES|INCLINED|DECLINE|PITS|TRENCHES|INSITU|SURFACE_WORKINGS|DREDGING|GULLY_RAKING)$') AS VARCHAR) FROM Workings)
      ON COLUMNS(* EXCLUDE SITE_NO) INTO NAME type VALUE v)
```

```yml
Workings:
  shape: Workings.sql
  record: {kind: site, key_space: au_qld_minocc, key: SITE_NO}
  columns:
    type: {by: label}                        # code rows: SHAFTS is the working type SHAFT; …
    present: {is: working_presence, of: type}
    count: {is: working_count, of: type}
    # the 14 columns the query does not read: each `aside: repeated` or `aside: code_of`, as today
```

**`Text`** (51,978 rows; 34 kinds; a long text is cut across rows of 255 characters; today `text_join_v1`).

```sql
-- Text.sql: one row a site and a kind of text
-- the publisher cuts at 254 characters, in the middle of a word: nothing after a full piece, a space after a short one
SELECT SITE_NO, "Type of Text" AS kind,
       trim(string_agg(TEXT || CASE WHEN length(TEXT) >= 254 THEN '' ELSE ' ' END, '' ORDER BY _ord)) AS text
FROM Text GROUP BY ALL
```

```yml
Text:
  shape: Text.sql
  record: {kind: site, key_space: au_qld_minocc, key: SITE_NO}
  columns:
    kind: {by: label}                        # the 34 kinds: terms of text_kind
    text: {is: narrative, of: kind, readers: [depth_phrase, old_tenure, location_note, mining_field, url]}
    MAIN_OCCUR_NAME: {aside: repeated}
```

The query needs the order in which the publisher served the rows (`_ord`). The first version told the source layer
that this was not needed. It is (section 14).

**`cz_cgs_dulni_dila`** (30,966 workings, Czech; one column that is a depth or a length by the kind of working).
Rows alone, and no condition in them: the vocabulary says when a property applies, in terms and not in Czech.

```yml
data:
  record: {kind: working, key_space: cz_cgs_dulni_dila, key: id_dd}
  lang: cs
  country: CZ
  columns:
    nazev_dila: name
    druh_dila: {is: working_type, by: label}
    kategorie_dila: {is: [legal_category, working_status], by: label}
    hloubka_delka_dila: {is: [depth_m, length_m, extent_m]}   # to the one that applies to this working's type
    profil_dila: {is: opening_profile, by: label}
    surovina: {is: commodity, by: label}
    z_sour: {is: elevation_m, nothing: [0]}
    cis_podd_uzemi: {is: within, to: {kind: place, key_space: cz_cgs_poddolovana_uzemi}}
    shape: position
    x_sour: {aside: projection}              # and y_sour
```

with, in the vocabulary, `depth_m: {applies: "working_type IN ('SHAFT','SHALLOW_SHAFT','RAISE','DRILLHOLE')"}` and
`length_m: {applies: "working_type IN ('ADIT','INCLINE')"}`. Measured in the first version: 15,859 depths, 2,040
lengths, 2,613 neither. The same fact answers the Northern Territory's `DEPTH`, which is a working's depth on a
worked site and an orebody's on an occurrence. A value stated where the vocabulary says a property does not apply is
kept and counted; many of them mean the `applies` is wrong, which is a gap for the loop.

**`Production`** (7,408 rows; one row a period; a memo that holds one to six items of commodity, amount, form and
grade; an amount and its unit in one cell). It did not fit on paper. **The review wrote its query and ran it:** all 8,396
items that our earlier reader gave (commit `25e5a847`, since deleted), the same in every part. Today's code does not
read the table (`HARMONISE.md`: `Production` and `Resources` are deferred).

```yml
Production:
  shape: Production.sql                      # one row an item of the memo: the query is in review-design.md, 10.1
  record: {kind: event, key_space: au_qld_minocc_db.production, key: [row, item]}
  constant: {event_type: PRODUCTION}
  columns:
    SITE_NO: {is: site, to: {kind: site, key_space: au_qld_minocc}}
    Start Year: {is: period, part: from}
    End Year: {is: period, part: to}
    Ore Type: {is: ore_type, by: label}
    ore_amount: ore_amount
    ore_unit: {part: unit, with: ore_amount}
    commodity: {is: commodity, by: label}
    amount: {is: commodity_amount, of: commodity}
    unit: {part: unit, with: amount}
    form: {is: product_form, by: label}
    grade: recovered_grade
    COMMENTS: note
```

### What the paper test shows

| | |
|---|---|
| Rows alone hold | `OreObs`, the Czech table, and by the review's reading 10 of the 19 tables of `au_qld_minocc_db` |
| A shape query is needed for | 9 of the 19: `Workings`, `Text`, `Production`, `Resources`, `Host_Rock`, `Location`, `Explorer`, `Gen_Model`, `Det_Model`; and `au_qld_minocc`, for its commodity list. Across all 38 files, named functions that change a table's shape occur in 3 |
| Nothing is lost when | the rows hold `of`, `part`, `names`, `to` and `by`, and the vocabulary holds `applies` |
| The rows would have grown into a language of our own if | they had kept `when` and `value`: each new hard table would have added one more keyword. They are gone; what needs an expression is SQL in a file, which DuckDB checks |
| Lines | today 454 for this source; as rows and nine queries about 360 (an estimate: a line a column, three a table, eight a query) |
| Still to prove | that a script converts all 36 real mappings with nothing left over (E1, first milestone). This test read three files by eye |
| Found on the way | the source layer must keep the order of rows as served; statement ids need the row (section 7) |

**Run in milestone 0 (E1, section 16): disproved in part, and settled in the next part.** Rows and queries give
today's values, but the list as first written did not hold all 36 mappings, 13 of the 19 tables need a query (not 9),
and 17 tables need a query's result beside their plain rows. The paper test above is kept as it was written, in the
first form: one `shape` a table.

### After milestone 0: two blocks, and each misfit

**A table that needs two blocks:** `Location` of `au_qld_minocc_db`. Its other columns are plain; one holds a list of
commodities with marks on its items (`Au(vs) Cu Ag`).

```yml
Location:
  lang: en
  country: au-qld
  aside: {MGA_ZONE: projection, EASTING94: projection, NORTHING94: projection}
  blocks:
    - record: {kind: site, key_space: au_qld_minocc, key: SITE_NO}
      point_is: SITE_CENTRE
      columns:
        Mine Name: name
        LAT94: {is: position, part: lat}
        long94: {part: lon, with: LAT94}
        # … seventeen more, a line each
    - query: Location.commodities.sql
      record: {kind: site, key_space: au_qld_minocc, key: SITE_NO}
      columns:
        code: {is: commodity, by: code}
```

```sql
-- Location.commodities.sql: one row for each item of the list; the letters before a mark are the publisher's code
SELECT SITE_NO, _row, i AS item, regexp_extract(x, '^[A-Za-z]+') AS code
FROM (SELECT SITE_NO, _row, unnest(regexp_split_to_array(trim("All Commodities"), '\s+')) AS x,
             generate_subscripts(regexp_split_to_array(trim("All Commodities"), '\s+'), 1) AS i FROM T)
WHERE regexp_extract(x, '^[A-Za-z]+') <> ''
```

The form is the one milestone 0 ran (`Location.1.sql`, which carried the writer's trimming inside it); this shorter
text is **not run**. `Biblio` is the other kind of two blocks: one about the site (the link to the report), one
whose record is the document (its authors, year, title and source).

**Each misfit of milestone 0** (uses / tables), settled in the order of the ruling: first what today's mappings do
without need, then a query, and a fact only where many tables need it and a query would be worse.

| What today's mappings do | Uses / tables | Settled | On paper |
|---|---|---|---|
| a second row for the publisher's own word (`_raw`) | 31 / 16 | **dropped**: a statement keeps what was said, in `said` | `feature_type: {is: working_type, by: label}`, one row |
| the publisher's values are themselves the terms | 21 / 20 | **no fact**: it is what `by` means where no code row fits | `vent_const: {is: vent_construction, by: label}` |
| a link's level | 19 / 11 | **dropped**: the level is the kind of what the link leads to, a site or a place of a kind (section 6) | `program_site_id: {is: working_place, to: {kind: place, key_space: au_qld_am_program}}` |
| codes matched without regard to case | 16 / 16 | **dropped**: the writer always does | |
| the label of a term, as a value | 14 / 7 | **the one part added: `label`.** It is meaning, so no query can say it, and set aside it would lose the publisher's names of its own terms | `group_name: {part: label, with: group_code}` |
| the name of the thing linked to | 7 / 7 | the same part | `sheet_100_name: {part: label, with: sheet_100_no}` |
| a column set aside for a reason not in the list | 12 / 10 | a constant: **the one reason added, `constant`** (its profile says one value; when that changes the row is a gap again). A geometry's measure: `system`. Another register's key joins sources, so it is never set aside: a row with `to` where the register is a key space here, else the property `identifier` with the register beside it, the `{scheme, value}` pair PLAN.md has for documents: `OTHER_ID: {is: identifier, of: register.au_act_minocc_other_id}` | `site_type: constant` |
| a rule not built today | 8 / 8 | the size band is a computed property (section 9); a prefix is cut by a query | |
| a property of another record | 4 / 1 | **a second block**, whose record is the document | `Biblio`, above |
| one column with a second meaning | 4 / 3 | **a second block** with no query over the same record, for the second row. Where the second is the first item of a list, a query that keeps `item` 1 | status and kind of site: two blocks, a row each |
| one cell, two properties | 2 / 1 | the same | `ftr_sub`: `working_type` in one block, `tailings_containment` in the next |
| a link to the nearest site | 3 / 3 | **not a mapping's**: matching by place, with the table's `distance_m` (section 6) | `distance_m: 250` |
| a role on a relation | 2 / 2 | **`of`** | `REFERENCE: {is: site_document, of: role.reference_for_model, to: {kind: document, key_space: minocc-br}}` |
| a second constant on a value (tin, as concentrate) | 2 / 2 | **a query** that turns the amount columns into rows and gives the column's name twice; code rows say which commodity and which form each name is | `what: {names: amount}`, `form: {is: product_form, by: code}`, `amount`, `unit` |
| a constant accuracy of position | 1 / 1 | **a query** adds the number as a column | `_accuracy: {part: accuracy, with: geometry_wkb}` |
| a key that holds a term (a permit's type and number) | 1 / 1 | **a query** builds the key from the publisher's own code and the number | `Tenure`, as run in milestone 0 |
| the label a link goes to (an age as two names and two numbers) | 1 / 1 | **a query** gives two rows, the older and the younger bound | `age: {is: mineralisation_age, by: label, of: bound}`, `ma: {part: from, with: age}` |
| a split pattern DuckDB refuses (look-ahead) | 3 / 3 | the pattern written without it, as milestone 0 ran it | |
| queries written by hand (`Production`, `Resources`) | 6 / 2 | they are blocks: two of `Production`, three of `Resources` | run in milestone 0, equal as cut |

**Used by today's mappings, run by nothing, and where each now stands:** `attach_only` and `exclude_keys_in` (which
records make a site): section 6, the key space's own source. A priority by namespace, precedence by release,
`newer_release_wins`: the order of section 7, not a mapping's. A former name: a property. A key space that depends
on a rule: a block for each key space, each with a query that keeps its rows.

**Run on 29 December** with this list (section 16): every difference is accounted for.

### Rows with a query, or SQL alone

The other way, compared fairly: no rows; a model writes one `SELECT` a table that gives a column for each property,
and the same trial judges it.

| | Rows, and a shape query where needed | SQL alone, written by a model |
|---|---|---|
| holds every table | yes: what rows cannot say goes in the query | yes |
| what a model writes for a plain table | a row a column | a query whose lines are `column AS property`: the same facts, as text |
| what a model writes for a hard table | a query, and rows | a longer query |
| the trial | the same | the same; it can score each output column apart, so a column can be judged alone |
| `derive`'s groups | are the rows: a column in a group *is* its row | have to be written into each query, and read back out of it to know what a column means |
| who said a column's meaning, how sure, on what evidence | on the row | in a second table beside the query, keyed by output column: rows again |
| what was left out | every column has a row or is read by the query | the parser lists what a query reads; the rest are listed as left out, with no reason |
| shown on a card, with unmapped columns greyed and their reason | the rows | the query's text; the reasons have nowhere to be |
| one column undone, pinned or corrected alone | a row | the query is rewritten; a pin on one output column has to be checked against every rewrite |
| our own code | a writer of the query text from rows: about 260 lines, and 180 around it (below) | `term()` and the reader of output columns, about 100 lines |
| goes wrong when | a fact is missing from the closed list: then it is a shape query, never a new keyword | a model's rewrite of a long query changes a column nobody asked it to; the trial catches a changed value, not a changed intent |

**Recommended: rows, with a shape query where a table needs one.** SQL alone works, and is what was offered on
22 December ("one view per source mapping"). But it needs a table of rows beside it to carry who said what and why,
and its plain lines repeat what those rows say. So the rows are the mapping, and SQL does the one thing rows
are bad at.

**Does that hold when 9 of 19 tables need a query, and not 5?** Yes, for three reasons. A query reshapes a few
columns and leaves the rest of its table to plain rows: 13 of the 28 columns of `Workings`, one of the 21 of
`Location`. Who said a column's meaning, and why a column was left out, is needed for every column of every table,
query or not, and only rows hold it. And the review's run gave today's values from rows and queries together, value
for value. What changes is the expectation: shape queries are not rare. In an old database with memo cells, about
half the tables need one; in a flat register (`au_wa_minedex`: 239,174 values equal from rows alone) none does, or
one for a list in a cell (`au_qld_minocc`). The loop's model therefore has to write SQL well, which E7 must test.

**This is our own part, and its honest size is more than was first said.** Question 2 asked for "about 200 lines"
that write a query from rows. Milestone 0's runner wrote the queries in 225 lines (the selects,
the table of codes, five helpers), with no blocks, no check of the file and no errata. With the list above:

| Part | Lines, about | Basis |
|---|---|---|
| `select_of`: the query of a block | 260 | the runner's 225, less what was dropped (the `_raw` row, the level, the case flag), plus `label`, the block's key and `item` |
| the pydantic model of the closed list, and the loader that refuses an unknown key | 90 | 19 keys, 10 parts, 8 reasons |
| the check that every column is read | 40 | the parser's list against the rows |
| `map_table`: errata laid over, codes joined, units, `applies` | 50 | the calls; the work is DuckDB's and the table of factors' |
| **all** | **about 440** | an estimate, from code that ran |

**The owner agreed on 2026-12-29 to our writing this part ourselves**, at an estimate of about 440 lines; the count is no limit. What would make it smaller is a shorter list, and
each fact left is used by many tables. The framework's way is a plain function a source: 36 of them today, more
lines in all and no rows to show. linkml-map, LinkML's own mapping language, was looked at and set aside: its model
is not stable and its SQL backend handles renames only.

```python
def select_of(block: Block, table: TableInfo) -> str:
    """The query of one block: over its query's result if it has one, one SELECT a row that has `is`, joined with
    UNION ALL BY NAME. Each gives record id, row, item, property, of, the value in its type, the publisher's text,
    the row's id."""

def map_table(table: StoredTable, mapping: TableMapping, codes: Sequence[CodeRow],
              errata: Sequence[Erratum], properties: Mapping[str, Property]) -> Statements:
    # 1. overlay = table with each fitting erratum applied (ADR 0010); a stale one is reported, not used
    # 2. statements = for each block, duckdb(select_of(block, table)) joined to codes; units converted; `applies` decides among several `is`
    # 3. every stored column is set aside, has a row in a block with no query, or is read by a query; or the load fails naming it
```

**Tried in the first version** on the real table of `au_qld_minocc` (21,380 records): five rows gave `name` 21,380,
`status` 21,378, `position` 21,380, `commodity` 31,770, `description` 1,206, the counts of today's `statement` file
but one description; 0.23 s.

**Where the rows live.** A person's rows and queries are in `catalog/mappings/<source>/`, merged like a catalogue
entry. The loop's rows are `change` rows in the repository (section 5). Both are published as one table, `mapping`, in
SSSOM's columns: `subject_id` (`<source>:<table>.<column>`, with `=<code>` for a code row, or a property or term of
ours for a match to a standard), `predicate_id`, `object_id` (or `sssom:NoTermFound`), `mapping_justification`,
`confidence`, `author_id`, `mapping_tool`, `comment`, and our facts as declared extension columns.

**Every row remembers the column it was written for:** the hash of the column's profile (the publisher's
description, type, unit, set of codes). When the profile changes, the row is a gap again, whoever wrote it. A
publisher who changes a column from feet to metres is then caught for a person's row as for a model's.

## 5. Change: one loop, inside bounds

Promised on 21 December, when the owner wrote "automated fully" and "the ontolgoy evolution and mapping etc is meant
to be automated remember": changes are applied when the checks pass, what is pinned is never touched, and a person
reviews after the fact through a weekly digest. The first version let the loop only add. This one lets it do
everything a person could, inside bounds that are measured.

```python
def gaps(profiles: Sequence[ColumnProfile], mapping: Mapping, checks: Sequence[Check]) -> list[Gap]:
    """A table with no facts; a column with no row; a code with no term; a row whose column's profile changed;
    a golden measure out of bounds (two properties a look calls the same; one that mixes two meanings)."""

def propose(gap: Gap, profiles, vocabulary: Vocabulary, accepted: Sequence[Change], asker: Asker | None) -> list[Change]:
    """Each proposer gives changes with its justification and confidence. None is used yet."""

def trial(change: Change, baseline: Layer, golden: Golden) -> Trial:
    """Build the tables the change touches, to one side, from the stored tables and the changes already accepted.
    Count what differs from the baseline."""

def settle(trials: Sequence[Trial]) -> list[Change]:
    """applied, waiting or refused, each with its figures. Changes to one table are tried as one, then the run's whole
    set once; if the set fails, the last is left out and it is tried again. What is applied goes live together."""
```

### It starts by itself on a new source

A new source has no mapping at all, so its first gap is the **table**: what kind of thing a row is, its key, its key
space, its language, its country, how near two records must be, what its points stand for. These are asked together
with its columns, as one question, and tried like anything else.

| A table's facts pass when | Bound |
|---|---|
| the key is filled and, **where a row is a record**, no two rows share it (milestone 0: 9 of 21 tables repeat their key, 8 of them by design, because their rows are about a record and are not one) | filled on 99.9% of rows; unique on all that are filled. Else the row's own hash is the key, and the table is marked keyless |
| its points fall in the stated country | 98% |
| the column taken as `name` reads as names | text, mostly distinct, 2 to 120 characters, not a code list |
| the kind fits what its columns turned out to mean | most of its mapped columns are properties of that kind |
| a key space said to be an existing one really is | 90% of its keys are there, and their names or positions agree at the bar of matching (section 6) |
| joining the layer does no harm | it may join its records to sites that exist. It may not be the only reason two sites that exist become one: such a pair is kept and not used (section 6) |

The first version's "no site id moves" is gone: a new source that joined nothing would be useless. The rule is the
last row, and section 6's rule on ids.

**What the bounds take as their figures** (task 2.3a). Names: 98% of the filled cells have 2 to 120 characters, and
more than half hold a letter and more than half of the records with a name have their own (the names of the curated
mappings are 87 to 93% distinct and over 99% lettered). A key space: 90% of those compared agree, and where nothing can
be compared another table of the source in that key space has to agree. A kind: more than half of its columns with a
meaning. `distance_m` and `copied_m`: at most 250 m, which is the catalogue's. A point that no system places, and a
point of a table that states no country, is in no country. The points bound does not see a shift of a datum within the
country (AGD66 read as WGS 84 is some 200 m off), so the system of a table has to come from its publisher.

**Which listed key spaces hold a key.** A `table` or `vocabulary` question says of a column that could be a key which
listed key spaces' own sources, of those asked about in the run and joined before the column's source, tell their rows
apart by most of its values, and what share.

**Where the two looks differ.** A disagreement on a column sets aside that column and what depends on it. The table is
stopped only for what decides identity or counting (language and country, read as the bounds read them, out of scope, and
of its first block with no query the kind, key, key space and `compiles`); elsewhere the value that claims least is used,
or the further or queried block is left out with the columns that only it reads. Two `split` patterns that cut every value
that the profile holds of the column into the same pieces, and at least one into several, are one, the first look's; the words of a cut column are its
pieces. A disagreement is reported and comes
back only when its evidence changes. A changed profile (type, description, unit or codes) is a gap, built in task 2.10.

### Proposers

| Evidence laid before the model, strongest first | Is |
|---|---|
| publisher's description | the alias, description, unit and coded values that the service states |
| standard schema | the elements of the landed standards, with their definitions |
| same column elsewhere | the property a like column was given, in the present list with its definition |
| values | the commonest with their counts, a number's range, the commonest words of long text |

The proposer is the model (`semapv:UnspecifiedMatching`, with the model in `mapping_tool` and the call's id; semapv has no
word of its own for a model's judgement that I know of, to be checked when `mapping` is published). A row the model
gives cites what it rests on. A person's row and an erratum come before it, as in section 7.

**The bar.** Each run, every proposer is scored against what a person has written, with one source left out. It is scored by group, not by name: right when the column lands with the columns a person mapped to the same thing,
whatever `derive` has since called it. A
proposer's change is applied by itself only while its measured precision is 0.95 or more, the trial passes, and a
second look agrees. Below the bar its changes are kept as candidates: shown, not used, and counted as *not
understood* in coverage. Names alone score 0.58, so the loop cannot rest on them.

**What is scored so far** (`unify/answers.py` and `unify/score.py`, task 2.3c): the columns of `table` answers and the
words of `code` answers, by author (provider, model, look, question version). A column is scored by its statements: the
draft and the person's mapping of its source are mapped over the same stored records, the same every run: those of one
value in *n* of the person's first key column (about 3,000 rows of the source's largest table), and for every column of
every table at least 20 of its filled rows. A statement is said when the other side has one of the same record,
property, `of` and value, in the same unit; of a column that is a part of another's value, the field that it fills has
to be the same. A part is right where the person's mapping gives the column the same part of the same property, or where
what it changes of the draft's statements is said; where it changes nothing it is `unscored`. An invalid statement is never a match, and one that the person's mapping reads as invalid from the same column counts neither way. A
column that the draft gives a meaning is right when at least 99% of its statements are said by the person's mapping, and
the draft says at least 99% of what the person's mapping makes of the column; else it is `contradicts` or `unsaid`
(nobody has confirmed it). A column set aside is right when what the person's mapping says of it is said of another
column too, else `missed`. A column of which neither says anything is `unscored`. A column's words are read with the
person's code rows but where a `code` answer judged one. A word is right when the person's code row gives the same term,
or none. Only words and columns given a meaning count towards an author's precision. An author with fewer than 59 scored
answers has none: a proposer under 0.95 gets 59 of 59 right less than one time in twenty.

### What may change, and when it goes live

Every change is tried the same way: the tables it touches are built to one side, and the difference is counted.
`lost` is statements that exist before and not after. `moved` is statements under another property or term.
`shown` is values in the kinds' tables that differ.

| Operation | What it does | Goes live by itself when |
|---|---|---|
| `map` | gives a table its facts, a column its row or a code its term; or replaces one | types and units fit; 98% of filled values parse and lie in the property's range; `shown` changes on at most 1 site in 1,000 of the source; it contradicts a publisher's value under a person's mapping on at most 1 in 20 of the records where both speak (a difference that is only `choose` working as written is not counted) |
| `add` | a property or a term | only values that had no meaning are touched: `moved` 0, `shown` changes only from empty |
| `rename` | another name, another definition of the same thing | the rebuilt tables are equal but for the name |
| `merge` | two properties, or two terms, become one | kinds and units agree; no record states different values for the two beyond the tolerance; a blind second look calls them the same; `lost` 0 |
| `split` | one becomes two | a written condition puts every statement on exactly one side; `lost` 0 |
| `restructure` | a property moves to another kind; rows that were statements become records of their own; a kind is added or folded | as `split`, and the sites' membership is unchanged |
| `choose` | which value wins for a property | `shown` changes on at most 1 site in 1,000 |
| `undo` | takes back one applied change | always |

And for every one of them: **coverage does not fall, no measure whose wanted value is "none" rises (two properties
that are the same; one that mixes two; one that no source states), every golden fact and pair holds, and the tables
that feed matching (`name`, `position`, keys) change no membership beyond the bound of `map`.** A join counts as two
things in the 1 in 1,000. The other measures
(the share matched to a standard, properties of one publisher only, the tenth left out) stop nothing: a new
property that one publisher states and no standard has would otherwise always be refused. They are worked out once a
run and published, and a fall is shown in the digest. A change that fails is not
lost: it is a `change` row in state `waiting`, with its figures, in the digest.

**Never by itself:**

- a term marked `judgement` (rehabilitated, remediated, accessible): a person writes the code row;
- anything marked `pinned`: the proposal is recorded as blocked by the pin;
- money beyond a rule's limit: the owner.

**Applied whole.** All the changes a run applies go live in that run's one commit, with the tables rebuilt under
them, or none does. There is no state in which the vocabulary has moved and the tables have not.

**Undone by itself.** Every build runs the trial of every applied change again that the build's inputs touch: a
publisher changed the column, a new source states values that contradict a merge, a golden fact was added. A change
that no longer passes is taken back by an `undo` row with the reason and the figures, and the next build is made
without it. Because the tables are rebuilt from the stored ones, taking back is simply not applying. An undone
change is not proposed again until the column's profile changes. **What was built on it is tried again:** `undo`
finds the later applied changes that name what it takes away (the forty columns mapped to a merged property), tries
each on the new baseline in the same run, and those that fail wait. One commit holds the undo and its consequences.

**As built** (`unify/loop.py`, tasks 2.5 and 2.10). `unify` runs, before it maps: the applied rows tried again, the
gaps, the proposals of the answers on record, the scores, the trial, the `change` rows written whole, then the map and
the steps after it. It does so only where there is a `table` or `code` answer on record or an applied change, and only
when something it reads has changed. It asks nobody: the words that the gaps name go to `gaps.json` in the store's
root, which `ask` reads. The applied rows are tried again run by run,
in the order they were applied, each run on what the earlier runs applied and still passes; a bound that fails without
them too is not theirs. The bounds carry a version, and a new one tries every applied row again. A row is undone only
for a fault of its own (`ValueError`, `KeyError`, `ContractError`, `RecursionError`, DuckDB's programming and data
errors); no memory, no time or no disk stops the loop, which then changes no row.
A row that a person wrote is never undone: the run says what it fails. A row whose column has another profile is
tried like the others and, if it passes, written again with the new profile; its table's statements are the last ones
until then, because nothing is mapped before the trial. Where another run has written `changes.parquet` in between,
nothing is written. A query that a draft needs cannot be a row, and is counted by table.

**Pinned.** A person marks a property, a term, a mapping row or a `choose` as `pinned` in the repository's file.
That is the whole of the control a person needs; everything else is the loop's.

**The digest.** Each week one page is written from the `change` table: what was applied and why, with the figures;
what was undone and why; what waits and what it would take; what a pin blocked; what was spent. It informs. Nothing
waits for it to be read.

**A person is asked for three things only:** money beyond a limit; a term that judges access or safety; a change to
something pinned.

### What a row may say, and when it comes back

- **Every text of a `change` row is checked** (reason, evidence, author, profile, subject and `after`), save the publisher's own names and values, and a row refused for its wording is published with no more of its subject than the part above what was refused.
- **A person's row waits only if it cannot be laid or built**; any other proposal that was stored comes back only when its profile, the elements of the baseline that it names or its author's rank changes, and a refusal is known by its hash.
- **A mapping says who gave each column and code its meaning**, and `map_table` alone stamps `mapping_origin` from it.
- **What a source shows adds up** from the last run in which a person mapped it (of a property that keeps every value only a lost value counts), and proposals are sorted before the trial, so their order picks no winner.
- **The wording check is a first filter, of words** (the text normalised; English and the sources' languages; our own words in Latin letters), and the second look judges the meaning.

### Repeatable

The first version tried a proposal against the layer as it stood, so what was accepted depended on the order of
runs; and it keyed a recorded answer by the sample and the vocabulary, so adding one term asked every question again.

- **Accepted once.** An applied change is a `change` row in the repository. A build reads the applied rows as an input,
  like errata, and does not decide them again. It tries them again (above) only to take one back.
  They are kept under `catalog/unify/`: task 2.4b writes them there, and task 2.8b lays them over the vocabulary with
  `changes.lay` in place of `load`.
- **The baseline of a trial** is the layer built from the person's rows and the changes already applied, in their
  order. So a trial's result is a function of the stored tables, the file and the applied rows, and of nothing else.
- **The key of a recorded answer** is the question's kind and version, which look it is, and for each column it covers the
  column's own facts: its name, type and unit and the publisher's description and declared codes. Not the rows shown,
  not the vocabulary, not the model. A question is asked again only when its column changed, or an erratum names it.
- **A new code asks about itself only.** The first version put every value met in the column's key, so one new word in
  a list would have asked again what the column means. A value the publisher did not declare is covered by its own key.
- **When a property or term is added**, the only columns asked again are those still *not understood* whose type and
  unit fit the new one. Columns that have a meaning keep it.
- A model's call is recorded as the inference design records every call (`inference_call`: what was shown, the
  whole reply, the model, the cost). A rebuild reads the records and calls nothing, and survives the loss of the
  engine's state.

### `change`: the version, the history and the digest are one table

| Column | Holds |
|---|---|
| `id`, `at`, `run`, `commit` | which change, when, in which run, live from which commit |
| `operation` | `map`, `add`, `rename`, `merge`, `split`, `restructure`, `choose`, `undo` |
| `subject` | the table, column, code, property, term or order it is about |
| `before`, `after` | the row or the definition, as text |
| `reason` | one sentence, in plain words |
| `evidence` | the counts it rests on (columns, sources, publishers, records), the standard's definition quoted, the ids of the calls |
| `trial` | `lost`, `moved`, `shown`, sites joined and split, each golden measure before and after |
| `origin`, `author` | `curated` and the person; or `derived` and the proposers; or `inferred` and the model with its version |
| `profile` | the hash of the column's profile it was written for |
| `state` | `applied`, `waiting`, `refused`, `undone`, `adopted` |
| `reverses` | the change an `undo` takes back |

- `subject` is the element's LinkML path and `after` its JSON definition there.
- An undo is never undone; the change is added again.
- The engine stamps `at`, later than every stored row; a run id is never reused.
- **Two versions are compared** by reading the rows between their two commits: what changed, why, on what evidence,
  with what effect, by whom. The first version could show *that* two commits differed (one `EXCEPT` query); it could
  not say why.
- **The schema page, the changelog on each dataset card and the weekly digest are views of this table.** None is
  written by hand, and there is no other record to keep in step.
- **D174 stands.** A renamed property is renamed everywhere in the next build. No old name is kept in any table, no
  alias, no deprecated column. The `change` row is a history, not a way back in: a reader who pins a commit has the
  vocabulary of that commit, published with it.
- The commit is still the version (owner, 22 December: "dead simple versionng system"). `manifest.json` gains
  `vocabulary_hash`.

### How it learns

A corrected row becomes (1) a golden fact, so the same mistake fails the trial; (2) an example shown with later
questions about the same publisher or a like column (the inference design's *lessons*); and (3) a miss in that
proposer's measured precision, which can take it below the bar.

### Repeats are measured, not asked

Round one asked about 61 columns that only repeat another table's column or are the code beside a label. Both looks gave
them a property, and agreed on every one. A profile of one column cannot show a repeat. A join can. So `relations`, a
step beside `profile`, compares the columns of one source before any question opens. It is DuckDB over the stored tables,
memoised on the content hashes of all the source's tables, and it keeps counts and names, never a value.

| `relation` | Holds when | Then |
|---|---|---|
| `repeated` | two tables join on a key; **every filled row of the repeat joins, and agrees, and where one is blank the other is**; at least 20 different values agree; the column is no run of whole numbers | set aside, naming the column it repeats |
| `code_of` | the code classifies (10 to 400 different values, two rows a value or more on average, no table joined on it), and either the publisher declares the codes, at least 10 of them differ from their labels, and the label beside each is the declared one on every row; **or** the two are one to one, over pairs of which at least half are on more than one row, neither is a date or a measure, **and the one is named as the code of the other** | the label is asked about. The code is set aside, naming its label, and is used by the `code` question |
| `near` | a pair misses one of those bounds, and most of its rows agree; two measures never differ by more than a hundredth of their range; or two columns are one to one and nothing says that one is a code | both are asked about, with the count, the greatest difference or `one_to_one` as evidence |

- **Named as a code** means: the name has a word for code (`code`, `cod`, `codigo`, `kod`, `cd`), the label's has none, and
  without those words and the words for a label (`name`, `desc`, `text` and the like) both names have the same words, one at
  least, a number being a word: `STATUS_CODE` of `STATUS` or of `StatusDesc`. One to one alone proves nothing: in ten years of twelve mines the
  owner, the year of opening and the depth all go one to one with the mine's name, and each is a fact of its own.
- **A run** is a column of whole numbers that holds at least half of all the steps between its ends, the outer twentieth of its
  values at each end left out, a step being the greatest common divisor of how far the numbers lie apart: an object id, ids
  in tens, a year, a count. Two runs hold each other's values by chance, so nothing is
  joined on one, and none is a repeat. A number of sites with wide, uneven gaps is none.
- **Columns that a reader added** (`minetl.added`) are neither compared nor asked about: what they hold is known.

- **The key** of a join is a column that is filled and unique in one table, and whose values hold nearly all those of the
  column joined to it. No answer is needed for it. Two tables are joined on one key, the one that shows the most repeats,
  and **a column that joins tables is never set aside**: joined on the name, the number would seem to repeat. The key that a source table
  names (`minetl.key_column`) is not used for it: for an ArcGIS table that is the object id, which numbers rows and joins
  nothing.
- **Why so strict.** A column wrongly set aside is a fact lost with nobody told. One missed costs one more question. A
  row that joins nothing holds a value found nowhere else, so one is enough to keep the column. Columns with few values
  (one state, a flag) agree under any join, true or false: hence the 20. A commodity and its unit can be one to one
  in a small table: hence the 10. Both numbers are starting points, to be set by the count of columns set aside wrongly.
- **Equal** means the same text, or the same number when both are numbers. There is no tolerance. A position in another datum
  is not a repeat, unless its difference is measured to be one constant, documented shift. It is asked about, with the
  greatest difference as evidence.
- **Which of two is kept:** the one in the table where the key is unique; where it is in both, the one in the table with more
  columns, then the first by table and name. A column is never set aside for one that is itself set aside.
- **Two equal columns of one table are not set aside.** They are shown as `near`: a record's date of creation equals its
  date of change until somebody edits it.
- **It is worked out again when a table changes.** A repeat that stops agreeing is asked about on that run. Relations are not
  part of an answer's key, so new rows ask no answered column again.

This is the one case where a rule says what a column is, and it says only that another column says it already.

### Questions and answers

**Five kinds of question**, a closed set. Each has a version, typed evidence and a JSON schema for its answer. **Built:
`vocabulary`, `change`, `table` and `code`.** `standard` waits for a landed standard (task 1.1).

| Kind | Asks | Opens when | One question holds |
|---|---|---|---|
| `vocabulary` | which property each column is; new kinds and properties, named and defined | a column has no answer, and `relations` has not set it aside | up to 45 columns of any sources, put together by the class of their values, which needs no language |
| `standard` | the match of a property to the landed standards, with the definition quoted | a property has no match, and a standard is landed (task 1.1) | 20 properties |
| `table` | what a row is, its key, key space, language, country; each column's row; a shape query | every column has its answers or rests, and `change` has its own: a resting column does not stop its table | one table |
| `code` | the term each value means; new terms | the table's answer says a column holds terms | 120 values |
| `change` | which new properties are one, and which are two; which of two answers is right about a column | every column asked about has its answers, or rests | up to 60 properties of one kind |

- A draft of a table gives no `codes`: a column's code rows come from the answers to `code` questions.
- An answer to each part has a reason, a confidence, and the ids of the evidence it rests on. `not_understood` is an
  answer, and is recorded like one.
- **One value on every row is an answer like any other.** If it means something of the records, such as one accuracy for all,
  the column is that property, and it holds for the whole table. `constant` is only for one that says nothing of them.
- **A column can have more than one meaning.** `property` names one. `depends_on` names the column that decides (a VALUE
  beside "Observation type") and the properties that are evident. `several` names each property that one cell holds (a
  category and a tonnage). Neither maps the column by itself: each tells the `table` question that a query is needed.
- **Dates of the record are kept.** The publisher's date of making or changing a record is `record_created` or
  `record_updated`. In round one neither was in the lists, because the registry marks them as bookkeeping, and both looks set
  such columns aside. `system` is now only the server's own ids and bookkeeping, such as an object id or a shape's length.
- **Every listed property has one line of definition, and every list shows its terms:** the first 12 and how many there are. The
  lines are in `catalog/unify/minetl.yaml`, in our own words until the standards are landed (task 1.1). They are
  written from the files of terms in `catalog/ontology` and the standards, never from a mapping, and not from
  `docs/minetl/ONTOLOGY.md`, whose decisions name publishers and their columns.
- **Areas and roles.** A map sheet, a municipality or a cadastral area is a `place` with a `place_kind`, and the column on
  a site's row says that the site is within it. A person or body is a `party`, and its role is a `party_role` on its
  relation to the site, not a property of the party. An answer says either in `about`, the listed term that a column
  speaks of (`place_kind.MAP_SHEET`, `party_role.OWNER`): the fact `of` of section 4.
- **The second look is blind by construction:** it is the first question's stored evidence again, with the vocabulary as
  it stood before the first answer. In a session it goes to another agent, in a folder of its own.
- **Two looks that agree prove nothing.** In round one both were wrong together about the date of change and about a deposit's
  name taken for the site's. Agreement orders what a person reads first. Whether an answer is used is decided by the trial and
  by its proposer's measured precision, never by agreement alone.
- **Two answers cannot name one property twice for long.** Each vocabulary answer names new properties without seeing
  the others. When all are in, a `change` question holds every new property of one kind, from every answer and both
  looks, beside the listed ones, and one answer merges, splits or keeps them. Tables are asked about only after that.
- **A property has one place.** No two operations of an answer may end at one id, and only a merge may end at a listed one.
  The questions of two kinds do not see each other, and each has two looks. So a property is settled when both looks end the same properties together, and at the same listed one if any. The name is no part of it: the first look's is used. It is not settled if the first look moves it to a name that it empties elsewhere. Otherwise it is **disputed**:
  `ask` counts it, and no column has it. A choice between two answers about a column is settled likewise, or when both
  choices come to the same property. In round two the looks moved a report's reference in opposite directions, and the
  program followed the first look and said nothing of the second.
- **A report's reference is the document's,** also in the row of a site, which then relates the two. It is listed as
  `document.report_reference`, and the other names of a site as `site.alt_names`, so that neither is worked out again.
- **A publisher's text is data.** It is shown only as JSON strings inside one marked block, with `<` and `>` escaped so
  that no text can close the block. The instructions stand apart, in the system prompt, and say that nothing in
  the block is an instruction. Through the API the model has no tools, and can only give an answer. An agent in a session
  has tools, and nothing but the words of the pack's README keeps it to the files it was given. Either answer has to fit the
  schema and pass the checks, and then the trial. A shape query is tried on an empty table, with no access to files or network.
- **No question shows an answer.** The curated mappings are the key that a model is scored against, so nothing of them,
  of a crosswalk or of a source's notes is in a question. The registry's notes name publishers' columns, so a listed
  property is shown by its name, label, type, unit, list and definition, and never by its note; the names themselves came
  from the mapped sources, which flatters a score on those.
- **No personal data is shown.** No row is. Values of a column that names people (a list of words in the settings) are
  never profiled. Of long text only the commonest words are kept. E-mail addresses and telephone numbers are cut out.

**One record, whoever answered** (`inference_call`): the question's kind, version, look and key; provider, model and settings;
tokens and cost where there are any; the times; what was shown; the whole reply. It is appended to a file in the
store's root, as the run history is, and published as a table. `derive` reads it and nothing else.

**Providers** stand behind one port: price a question, send some, collect what has come.

| Provider | Sends | Collects |
|---|---|---|
| `session` | writes a pack of files: the system prompt, the schemas, one file a question | reads the answer files; an answer that fails its checks is refused with the reason, and the question stays open |
| `anthropic` | the official SDK: structured output, the shared prompt cached; direct calls and no retries of the SDK's own, as D180 has them. Message Batches are built and are a setting that is off | the reply, or the ended batch. `refusal`, `max_tokens` and `schema_enforcement_failed` are recorded with their cost; a reply cut short is tried once more with twice the room |

**Settings** are one file, `catalog/unify.yaml`: the provider; model, effort, tokens and batch for each kind and look;
the caps; the name of the variable that holds the key. A call is written down at the most it can cost before it is
sent, so a killed run is counted. With no key or no cap left the command says so, sends nothing and spends nothing. The
address and the key come from the settings alone: what the environment says of another address or credential is not used.

**The caps are the owner's, not a store's.** What was spent is in one ledger, with one lock, at a fixed place outside any
store (`cap.ledger`; by default the user's state folder). A store that has paid and finds the ledger missing, or holding less,
asks nothing. A call's id is unique across stores. A last line cut short is dropped and said. The spend limit of the Console is the second guard: the ledger does not know another machine.

| What comes of a paid call | Costs | A try | Then |
|---|---|---|---|
| 400, 413, 422: the question is refused | nothing | yes | the next is asked |
| every question of a run refused, none like it ever answered with that model and effort | nothing | no | the run stops |
| 400 of a spend limit, any other 4xx, 529 | nothing | no | the run stops |
| any other failure: 5xx, a dropped connection, an error within the reply | the most it can cost | yes | the run stops |
| a reply that cannot be read, or fails its checks | what it cost, or the most where that is not said | yes | the next is asked |
| a batch that is gone or has no results | the most, for each call | yes | the run goes on |

**D180 stands:** direct calls, and the SDK's own retries off. For this layer batches would halve the price of the same
answers, because a vocabulary can wait a day; retries would save no money, only a second run after a dropped
connection, and a retried call whose first reply was lost would be billed twice and counted once. Both are the owner's
to change, and each is one line of the settings.

**The models set are those of the cheap run,** Haiku 5.5 for both looks. The second look then differs from the first by
its effort and by not being shown the first answer, and an error that the model itself makes can pass both. That is
weaker than two models, and is one of the things the test has to show.

### How the questions are scored

| Round | Sources | Says |
|---|---|---|
| one | the four of the first pack, answers of 28 December | the baseline |
| two, **held out** | `au_nt_modat`, `au_tas_minocc` | how good the questions are |
| two, the same four | reported apart | whether the faults were mended; no proof, since the changes were made from them |

Until round two is scored, nobody who writes or answers the questions opens the mappings, notes or conversions of the held-out
sources, or `docs/minetl/ONTOLOGY.md`, which speaks of both; the lead scores. **Not wholly unseen:** this design (`derive`) already says how the depth column of
`au_nt_modat` was read, so that column is left out of its score, and those who answer are not given this file. The listed
names also came from all the mapped sources, these two among them.

`relations` is scored against the curated mappings of the first sources: found, missed, and **set aside wrongly**, which is
to be none. On 29 December, over the 59 columns that they set aside as repeats and codes: 38 found, 21 missed. Of the
missed, 11 are codes or classes with too few values (5 classes of size), and 10 differ on some rows: `workings` has another
latitude than `location`. It also set aside 24 columns that a person called projections, which repeat across tables, and two
that a person mapped: a commodity's code, whose label it keeps, and `Deposit Name` of `minehist`, "the name the mine had in
that period", which equals the site's name on all 8,916 rows. After the second review tightened the rules, the same 38 are
found, and one column more is asked about: the number of a map sheet beside its name, which is one to one with it and is not
named as its code.

### Cost, for the owner to approve (question 1). A session's answers cost nothing.

| Assumption | Value | From |
|---|---|---|
| tables, columns | 833 tables, 16,900 columns for 589 sources | measured: 522 tables and 10,568 columns in 369 stored sources |
| columns that hold codes | 3 a table: 2,499 | a guess from the 38 mappings (49 crosswalks) |
| questions | one a table (its facts and its columns together); one a coded column, as an upper bound (`derive` asks once a *group* of like labels, so fewer); one for every 20 groups, to name, define, match to the standards and look for two meanings: about 200 | |
| tokens shown | 12,000 a table and 10,000 a coded column, of which 8,000 are the vocabulary, the same each time and read from the cache; 15,000 a batch of groups | a guess |
| tokens written | 4,000 a table, 2,000 a coded column, 4,000 a batch, **or twice that**: both models always think, and thinking is billed as written | the review's M6; to be measured on ten tables |
| looks | two, the second blind | |
| prices, US dollars a million tokens | `claude-sonnet-5-6`: 2 shown, 10 written, 0.10 read from the cache (a twentieth). `claude-haiku-5-5`: 0.10 and 0.50 | the `claude-api` skill's table, cached 10 December 2026; the review's M5 |

| Run | Calls | Once | Then | Gives |
|---|---|---|---|---|
| **Session** (first) | none through the API | 0 | 0 | the model's own answers, by Claude in a working session; the same records and checks |
| **Cheap:** Haiku 5.5 for both looks | about 7,100 | 12 to 21 US dollars | under 1 a month | unmeasured. E7 measures it on the curated mappings, one left out, before the run |
| **Full:** Sonnet 5.6 first, Haiku 5.5 as the blind second | about 7,100 | 120 to 220 US dollars; half by the batch interface, which the inference design did not choose (C4) | a few a month | unmeasured; the same test |

The lower figure of each range is with the tokens written as guessed, the higher with twice that. E7 itself costs
about 3 to 5 dollars. **Agreed:** answers from the session first; through the API a test and one cheap run, up to 25
dollars once for everything; a stronger model needs a new yes, with the test's figures. A monthly cap of 5 dollars
only lowers that, so that the first month is the test.

## 6. Matching

**Our own rules decide which records are one thing** (findings, decision 3; to be recorded as an ADR). CocoIndex's
`resolve_entities` takes names only (verified in its documentation and source: review F4). Splink gives probabilities;
it may be tried as one more proposer of pairs and never decides.

Every candidate is a `link` row: `from_id`, `relation`, `of`, `to_id`, `reference` (the publisher's text),
`method`, `confidence`, `distance_m`, `origin`, `evidence`, `used`, `unused_reason`. For `same`:

| Order | Method | A pair when | Origin |
|---|---|---|---|
| 0 | `erratum` | an erratum says `link`, or `unlink` (never the same) | `curated` |
| 1 | `key` | not a link at all: one key space, one key, one record | |
| 2 | `stated` | a mapped column of one record names the other | `source` |
| 3 | `place_name` | within the distance the mapping gives, and equal name keys | `derived` |
| 4 | `place` | within a smaller distance, for a source that copies positions | `derived` |
| 5 | a model's answer to a `mention` (inference design) | it names one candidate from a list that code made | `inferred` |

```python
def join(pairs: Iterable[Link]) -> Members:
    """The errata's pairs first; then pairs in the order (the later of the two key spaces' numbers, method, confidence descending, distance
    ascending, ids), so a pair of older sources is settled before any pair with a newer one, and an added source
    can move no record (review, R6: no id ended and no record moved over 11 key spaces, each added last in turn).
    An erratum is never out-ordered: an `unlink` forbids whatever the order. A pair of method 3 to 5 is not
    used when it would put two records of one key space into one thing, or be the only tie between two things that
    each have a record of an earlier source, or when an `unlink` forbids it; it is kept with the reason.
    Union-find over the used pairs."""
```

- **Nearest first.** Distance is in the order, before the ids. In the review's run, 446 of the 1,253 records that
  had two or more candidates in one key space were joined to one that was not the nearest; with distance in the
  order they are not.
- **The refusal is for rules, not for people or publishers.** A correction that says two records of one key space
  are the same mine is used; so is a publisher's own statement that one record duplicates another. Only methods 3 to
  5 are held to "one key space, one record a thing".
- **A compiled record joins one site and links to the rest.** A national list whose record covers what three state
  records describe joins the one its best pair names, and its pairs with the others are kept as links of relation
  `compiles`, not as `same`. So a compilation never welds registers together (`HARMONISE.md`, Identity 3). The
  mapping says a source compiles (`record: {compiles: true}`).
- The order is total, so the result does not depend on the order of work. Each refusal is a row. Disagreement is data.
- **Names.** The name key is the name in Unicode NFKC, case-folded, letters and digits of any script kept, a short
  form read as one word ("Mount" as "mt", "&" as "and"), without the words of `name_noise` for the mapping's language.
  `name_noise` holds words for a kind of place only ("mine", "shaft", "prospect", "workings", "No.", and their like
  in each language), and the article. **A commodity is not such a word:** "Lady Jane Gold" and "Lady Jane Copper" keep different
  keys, and two records whose commodities share nothing lose the pair to any other candidate (their confidence is
  lowered, and it is in the order). **A name that names nothing has no key:** one that says it is unnamed or
  unrecorded, and one where no word with a letter is left beyond noise, "unknown", "abandoned", "disused" and "name".
  So 2,294 of the 30,966 Czech names have none, rightly: 149 only noise, 1,895 only digits, 138 said to be
  unnamed, 112 nothing but "unknown".
- **Distances.** Of two records' `distance_m` the larger holds, of their `copied_m` the smaller; where one record
  alone gives a distance, it holds.
- **Confidence** is a setting (`catalog/unify.yaml`): 1.0 for an erratum and a publisher's statement, 0.5 for both
  rule methods, not measured until task 3.6.
- **For `join`** (task 2.6b): an `unlink` forbids the whole group and not only its pair; rule pairs within one key
  space are refused; for `place`, the nearest is taken; self-links are ignored.

**Settled by the review of `join`** (30 December). An erratum's pairs are taken before every other, so that a correction
to the right site is not welded to one that a rule chose first. A `same` between records of two kinds is not used. A
compiling list may number as two what a register numbers as one, so two of its records may join one thing through
the register's (Geoscience Australia numbers a deposit and its zones apart). An `unlink` of `compiles` keeps that link
from being made, and a `compiles` link runs from the compiled record. A table of another source may list a key
space's things (`lists`): `Location` of `au_qld_minocc_db` holds nine sites that no other table lists.

### Ids

**A thing's `id` is the id of its first record.** Records are ordered by when their key space joined the catalogue,
a number in the source's entry that is given once and only grows, then by key. A keyless table comes after every
keyed one.

| What happens | The id |
|---|---|
| a source is added | no id that exists changes. The new source's key spaces come last; its records join sites or make new ones |
| a mapping, a confidence, the vocabulary or `choose` changes | no id changes: none of them is in the order |
| two sites are truly joined (a correction, a publisher's statement, or a rule's pair between records that were apart) | the thing keeps the id of the earlier first record; the other id ends. This is the one way an id ends through matching |
| a site is split by `unlink` | the part with the first record keeps the id; the other takes its own first record's |
| the publisher withdraws the first record | the id moves to the next member, or the site ends with its last record. It is the publisher's change, and it is counted in `check`; more than a set share of a source's records gone holds that source |
| a keyless table's row changes | its record is another record. It is never a first record while a keyed one is a member |

Measured by the review on the first version's rule (highest confidence first): adding `au_nsw_mineview` last ended
13,720 ids. With the order above it ends none, for any of 11 key spaces added last
*(review, second look)*. D73 ("a layer added never moves a published id") holds again.

`member` (`id`, the record's; `thing_id`; `method`; `link_id`) says where every record is today. A reader who keeps any record id
finds the thing after any join or split. Nothing reads the last build, and there is no alias table (D174; D118 is
superseded and is marked so).

- **At the cutover** every site id changes form, from `AMA-…` to a record's URN: 142,061 today. No table leads from the
  old to the new. `member` leads from each record to its site, and the old `site_uid` is the record's key space and key.
- **Measured** on golden pairs (same, and not the same), with precision and recall for each method published in `check`.
  A method's confidence is its measured precision, not a figure written by hand.
- **Other relations** are resolved the same way: a working's `site`, a document's `about`. A reference that finds no
  record stays a link with an empty `to_id` and a reason, never dropped (row 21). Required relations are checked.
- **A link has no level of its own** (settled after milestone 0), but a document's, whose `link_level` D160 asks for. Today's mappings write one on 19 links: `site`,
  `group`, `field`, `region`. It is the kind of what the link leads to: a site, or a place whose kind its own table
  states. A reader takes it from there.
- **A working with no stated site** is linked to the nearest site within its table's `distance_m`, by method `place`,
  with the distance on the link; today's three mappings that ask for "the nearest site" say no more than that. The
  golden pairs measure it like any other method.
- **Which records make a thing.** Each key space has one source of its own, said where its number is (below). A
  block of another source that names the key space speaks of its records and makes none (the 19 tables of
  `au_qld_minocc_db` speak of the sites of `au_qld_minocc`). A key that the key space's own source does not hold
  makes no thing, unless a table that `lists` holds it: its statements are kept, and `check` counts them. That is what `attach_only` and `exclude_keys_in`
  were for; neither is read by any code today.
- **The number of a key space** is its line in `catalog/key_spaces.yaml`: one line a key space, with its own source,
  in the order they joined. A new one is added at the end, by the change that maps its source. From the first
  publication on, no line moves or goes (change `key-space-order`).

## 7. Values

`statement` (partition: the source): `id`, `record_id`, `kind`, `property`, `of`, the value in the column of its
type (`text`, `number` with `unit` and `qualifier`, `term`, `geometry_wkb`, `ref_id`, `starts`, `ends`), `said` (the
publisher's own text), `origin`, `mapping_origin`, `confidence`, `mapping_id`, `row`, `evidence` (table, key and
column; or file, page, box and quote), `erratum_id`, `accuracy_m`, `is_invalid`, and the common columns.
`as_at`: the stored table's `minetl.fetched_at`; not part of `row_hash`.

A value that records what has happened (the vocabulary's `past`) and is dated after the fetch, by the day where one
is stated and with a day of grace for time zones, is `invalid`; a period, a rehabilitation or an expiry may lie ahead.
A number with no unit in the mapping, or in a unit that is not converted yet, is no fault of the publisher's: it is not
`invalid`, its `evidence` says which `gap` it is, and no column of a property with a unit takes it. A table has one CRS,
and one that differs by row is refused. The geometry as served stays in the stored table; the statement holds it in
WGS 84.

**A statement's id** is the hash of record, property, `of`, mapping row (the column, and its block by the block's query
and record, never by its place), the source row (its key, or its hash where
it has none), the shape query's `item` number where there is one, and the value's place in a list. The first version left out the row and `of`, and the review counted
the cost on `au_qld_minocc_db`: 76,264 values of `OreObs` fell on at most 26,047 ids, and of the 37,467 working flags
at 15,578 sites, 21,889 were hidden by the choice. Now two rows that say two things are two statements, and a count
of shafts and a count of pits are two cells.

**Who said it has two parts**, which the first version ran together:

| | Says | Values |
|---|---|---|
| `origin` | who said the value | `source` (the publisher's cell), `curated` (an erratum), `derived` (a reader or a computed property), `inferred` (a model read it out of text or a picture) |
| `mapping_origin` | who said what the column means | `curated` (a person's row), `derived` (the free proposers), `inferred` (a model) |

A publisher's value under a mapping that a model proposed is `source`, with `mapping_origin: inferred`. It is the
publisher's value; what is in doubt is our reading of the column, and the row says so.

**The choice is one `ORDER BY`**, generated from the vocabulary:

```sql
SELECT * FROM said                       -- statements joined to member
QUALIFY row_number() OVER (PARTITION BY thing_id, property, of ORDER BY
    rank,                                 -- 1 curated value; 2 source under a person's mapping; 3 source under an
                                          -- accepted proposal; 4 derived; 5 inferred
    CASE WHEN rank >= 4 THEN -confidence END,
    choose_key,                           -- largest: -number; smallest: number; else 0
    confidence DESC, as_at DESC, statement_id) = 1
```

Among derived and inferred statements the surer comes before the property's rule, so that a larger depth read from a
narrative does not replace the one of the dimension text.

- `choose` on the property: nothing (the order alone), `largest`, `smallest`, or `every` (a list: all distinct values).
  It replaces `survivorship` and the one priority a source (row 20). A source that compiles others is given a lower
  default confidence in its mapping, which is what the old priority meant.
- **A computed property** names its inputs and a SQL expression (`from: [length_m, width_m]`). It is worked out after
  the choice, in the same step, so it is made again whenever an input changes (row 49). Computed `cell` rows wait for the
  first expression.
- `cell` (partition: the area): `id`, `thing_id`, `property`, `of`, `statement_id`, `origin`, `mapping_origin`,
  `confidence`, `said_count`, `value_count`; `statement_id` and `mapping_origin` may be empty. The `id` of a `link`,
  `cell`, `mapping` or `check` row is the hash of its key columns (`NAMING.md` section 3). **Two numbers within the property's `tolerance` are one value**, and two positions
  within the larger of their stated accuracies: 36.6 m and 36.58 m do not disagree (today's rule allows 10 m and six
  digits; the tolerances start from those). More than one value is a disagreement; `site_conflict` is the view
  `value_count > 1`.
  - Values are taken in the order of choice, and one that is near none already taken is a new value.
  - `UNKNOWN` is a reason, never a value.
  - `said_count` counts the valid statements with a value for one thing, property and `of`, and `value_count` the
    distinct values among them; invalid and `UNKNOWN` statements are in neither.
  - References to two records of one thing are one value.
  - A position's `tolerance` applies only where neither position states an accuracy.
  - A flag is written to `term`, as `true` or `false`.
- **Each kind's table** has `id`, one column for each property, `<property>_missing` where it can be missing,
  `<property>_qualifier` where the property can be "at least" or "about" (a site that says 5 m when the source said
  "at least 5 m" would mislead), `position_accuracy_m` and the common columns. A property with
  `of` is a list of term and value. Every property of the vocabulary has a column in its kind's table or is a
  relation with a link; none exists only in `statement` (row 15).
- **Ruled when the tables were built** (2.7b):
  - `country` and `admin1` are the properties, and there is no second `region`.
  - `<property>_unit` stands only where the vocabulary fixes no unit, and an expression may not read such a property (refused at load).
  - A period is written in ISO 8601-2 (`1902/1905`, `../1905`, a start alone as that date), and text that is no date is `invalid`.
  - A stated value beats a computed one, which replaces only a reason.
  - One input that is present is enough for a computed property to be worked out.
  - A list without `of` holds plain distinct values, and a property is such a list only where its statements carry no `of`.
  - There is no `_raw` column: the publisher's text is `statement.said`, reached by `cell.statement_id`, or by `member` where it is invalid.

| `missing` | Means |
|---|---|
| `unknown` | the publisher says that it is not known |
| `not_applicable` | the property does not apply to this record (the vocabulary's `applies`) |
| `not_asked` | a producer could fill it and no rule asks |
| `pending`, `error` | a rule asks: not done yet, or the attempt failed |
| `invalid` | it was stated and failed a check; the statement is kept and marked |
| `not_fillable` | no source says and no producer could |

Until task 6.1b a plain gap is `not_asked`, never empty and never `not_fillable`.

**Errata** (ADR 0010 stands). `replace` and `clear` are laid over the table before it is mapped, so the corrected
statement has origin `curated`, the erratum's id, and the publisher's value in `said`. `exclude` keeps the record's
statements and leaves it out of `member`, with the reason. `link` and `unlink` are `link` rows. **An erratum with
no `key` is about the column**: `replace` gives its meaning, `clear` sets it aside. It is a `change` of origin
`curated`, made without a release, and it outranks the loop's row. `erratum_use` reports each use. Two errata on one
cell hold that table's partition, not all sites.

## 8. Documents and files

The owner, 28 December: blob sources and stores, "i.e. documents etc", are to be covered. They are the same model.

| | Source layer | Unify |
|---|---|---|
| **The bytes** | stored once under their SHA-256, or only pointed to (`storage: keep`, `reference`, `never`, as built) | never copied; named by SHA-256 |
| **The publisher's record** | a table like any other (`document_files`, a collection's listing) | mapped by rows to a `document`: title, author, date, type, licence, the publisher's id, `file` |
| **Pieces** | | what a producer cuts from a file: `piece` |
| **What is read out** | | `statement` and `link` rows, with file, page and box |

- **`blob` and `blob_origin`** (source layer, new as tables; asked of it), as agreed on 22 December. `blob`: one row
  for each content: `sha256`, `media_type`, `byte_count`, `storage`. `blob_origin`: one row for each place a file is
  offered: `id`, `source`, `url`, the marker the listing gave, and `sha256` once the file has been fetched. The same
  PDF under two listings is one `blob` and two origins. **A file that has not been fetched has an origin and no
  SHA-256**, which the first version could not say: most report files are of that kind.
- **`document`** is a thing. Its record is mapped like a site's. Its `file` property points to a `blob_origin`; a
  document may have several.
- **`piece`** (partition: the collection): `id` (`<sha256>/p<page>/<kind><ordinal>`), `sha256`, `page`, `box`, `span`,
  `kind` (`page`, `passage`, `table`, `figure`), `text` or `content_sha256` (a crop, held as a row with a bytes
  column, not as a file), `content_type` (`text/markdown` for a passage), `token_count`, and the common columns with the
  producer and its version. A piece belongs to the **content**, so a file held by two reports is read once. Only a
  fetched file has pieces. `chunk` as built is `piece` of kind `passage`; `document.text` becomes the passages in
  order; the planned `page`, `block`, `table` and `figure` of `s6-document-layout` are kinds of it.
- **Readers, cheapest first** (ADR 0006 stands): the publisher's own text; the text inside a PDF; OCR for the pages
  that fail the usability test; a layout parser for the pages a rule selects. Each is a producer behind the one port,
  and each writes pieces of the same shape.
- **A document's things are records.** What a document says about "No. 2 shaft" is said by a record whose key space is
  the document and whose key is the label: `urn:minetl:working:<document>/<label>`. Its statements carry
  `evidence: {sha256, page, box, quote}` (a W3C Web Annotation selector). Matching (section 6) joins that record to a
  known working or site by the document's links, the name and any position; if it cannot, the record stays, attached
  to its document only. **So a depth read on page 12 is a statement like any other**, and `site.depth_m` chooses among
  it and the register's by the same order, where a publisher's table comes first. A document's key space joins the
  catalogue when the document does, so what is read out of a report never takes over a site's id.
- **Links to sites**: `site_document` as built (`stated`, `tenement_name`, name inside the stated extent, `tenement`,
  `name`) becomes `link` rows of relation `about`, with the same methods, scores and evidence, and `link_level`
  (D160). `document_extent` becomes the property `extent` of a document.
- **Which files are fetched and read** is chosen by rules (section 9): fetching by the source entry's `select` as
  built; reading by a rule whose `fields` are `document.text` or a question. The owner's example, the reports of the 25
  deepest sites, is one rule.
- **Search.** A reader narrows by place first (`extent`, the `about` links), then by words: `piece` holds `text` and
  `token_count`, and DuckDB's full-text search builds its index from the table (unconfirmed at our size: E6). Search by
  meaning needs a vector for each passage: `piece_vector` (`piece_id`, `model`, `vector`), filled under a rule by a
  model chosen then. It is not in the first milestones (the inference design's C1).

**Layout in the repository.** Hugging Face advises under 100,000 files a dataset and at most 10,000 entries a folder
(`PLAN.md`, lines 225 to 240), and a commit of ours is under 100 files and 3 GB.

| What | Where | Why |
|---|---|---|
| a file of 8 MiB or more that is kept | `raw/<source>/<aa>/<sha256>.<ext>`, as built | 256 folders of at most 10,000 |
| a smaller file that is kept | a row of a pack, `raw/<source>/<snapshot>-<n>.parquet`, as built | a million small files are a few hundred packs |
| a file not kept | a row of `blob_origin` with its `url` | the publisher's copy is the copy |
| pieces, crops, vectors | rows of tables, bytes in a column | no file for each |
| a rendered file a page links to | `blobs/<aa>/<sha256>.<ext>` in the facets dataset, add only | few, and chosen by a rule |

A folder and S3 use the same paths under `storage-destinations`' `objects/<sha256>`; nothing here is particular to a
destination. **What does not fit:** all the files of one report portal are about 2.4 TB in 107,791 reports. They are
not kept whole. They are pointed to, and a rule selects what is fetched. No paid storage is asked for.

## 9. Rules

Agreed on 22 December and written in `docs/guide/policies.md`: a rule has `trigger`, `scope`, `fields`, `mode`, `limit`;
reading never starts a fill; every gap says why; a fill is safe to repeat; a source's own limits come first.

```yaml
deep_site_reports:
  scope: "site_id IN (SELECT id FROM site ORDER BY depth_m DESC LIMIT 25)"
  fields: [document.text, working.depth_m]
  mode: background          # upfront | background | request
  budget: {most: 500, per: month}   # was `limit` (owner, 2026-12-29)
```

- **`fields`** are properties, or pieces, or a question of the inference design. Each is made by a **producer** that
  declares what it gives and what it reads, and works out the **budget** of a fill before it starts: one whole number, from the
  requests, pages, tokens or money it uses. Rules, grants and readers see the number alone. A limit in money stays in the settings of the
  service that charges it, and is the owner's. A mapping names, for a column of
  free text, the readers allowed (`readers`, section 4).
- **Free producers need no rule.** Whatever costs only our CPU (a reader of text, a computed property, a region from a
  boundary, the profiles of section 3) runs for every record, upfront: "procedural for every record first". A
  rule is for what is metered or slow.
- **`mode`**: `upfront`, the build is not published without it; `background`, a slice each run, the gap shown as
  `pending`; `request`, only for records in the list of requests, which is data that a rule's scope names.
- **The reconciler.** `wanted = rules × scope × fields`, as one query; `have` = the cells that are filled, or tried
  and failed with today's producer version; `work = wanted − have`, in the rule's order, within its limit. Nothing is
  queued. Attempts are rows of a published table (`attempt`: cell, rule, producer, outcome, cost, tries), which is all
  that has to last, and losing it costs only a few repeats.

```python
def work(rules: Sequence[Rule], lake: Published) -> Iterator[Fill]:
    """wanted minus have, cheapest producer first, each fill charged to its rule before it starts."""
```

- **A read may ask, and only a rule fills** (amended 2026-12-29, D182). A read is answered at once. Where a rule of mode
  `request` covers the gap, it may leave a request: one row for each cell, so repeats are one. The next run acts on the
  list within the rule's limit, and never starts a paid producer for a reader who is not known.
- **The loop of section 5 is this loop**, with `mapping` as the table and a column's meaning as the field. A model
  proposes only under a rule with a limit.
- **One grammar.** The inference design's rule (`question`, `where`, `priority`, `limit`, `refresh`) is this rule, with
  `fields` a question and `where` the scope. One file, `catalog/rules.yaml`.
- **Departure, the owner's to agree (question 3): no `trigger`.** A reconciler looks at every rule on every run, so a
  trigger decides nothing; and a trigger that fires once is exactly what loses work when a run dies.

## 10. Execution

CocoIndex runs every step. What is claimed of it is marked.

| Step | Component | Reads | Writes |
|---|---|---|---|
| derive | one for the profile of each table; one that turns answers into changes (awaited) | the tables' content hashes; the recorded answers; the standards; the applied changes | `profile`; proposed changes |
| trial | one for each proposed change | the tables it touches, the baseline | its figures; the `change` row |
| map | one for each source table, or each bounded part of a large one (by key hash) | the table's content hash, its rows and query, its code rows, the properties they name, its errata | `statement/<source>`, the table's stated links |
| pairs | one for each area (country, then a coarse H3 cell with a margin) | record positions and name keys | `link` rows of that area |
| join | one, over all pairs (`use_mount`: its result is awaited) | every `link` of relation `same`; the key spaces' order | `member` |
| bucket | one for each source | its statements, and **the members of its own records only** | staging: its statements by the area of each thing |
| choose | one for each area, or each slice of a large one | that area's staged statements, or the slice's | `cell`, the kinds' tables |
| check | one | all of it | `check` |

- **Grain.** A table or a bounded part, never a row (review B3, F2, F3: measured, about 3 minutes and 3 GB for 2.5
  million rows by part, against about an hour and 16 GB by row). A part whose file is unchanged has the same content
  hash, so everything below it is a memo hit and stops.
- **What a step depends on is its arguments** (verified: CocoIndex memoises on arguments, the function's code, and
  context values marked `detect_change`). The map step is given only the rows and terms it reads. `bucket` is given
  only the member rows of its own source's records, so one join elsewhere does not redo every source (the first
  version gave it all of `member`).
- **Every step's key holds the version of the step that made its input,** so rows kept from an older version of the
  code are never taken for rows of the new one.
- **The first build** decodes every source again from the stored originals: that changes the bytes of the table files
  and no id, so the next cycle publishes those sources anew.
- **H3 waits until an area needs it.** Until then an area is a country (task 2.8b): the records of all sources are
  paired in one step, a record of a table with no country is in the area `all`, and there is no box column.
- **A thing's area** is the area of its first record's position, so it does not move when a member is added. A
  thing whose first record has no position (157 sites today) is in the area `none` of its country. A thing whose
  members lie in two areas is whole in the first record's.
- **What one change costs**, said plainly:

| A change to | Redoes |
|---|---|
| a row or a code of a property that does not feed matching | that table's map; the choose of the areas its records are in |
| a row of `name`, `position` or a key | also the pairs of those areas, the join, and the choose of every area where membership changed. For a national source that is the country |
| a property's `choose`, `tolerance` or `applies` | the choose of every area that has the property |
| a rename | the map of every table that names it, and every kind's table that holds it: a rebuild of that kind |
| the order of key spaces | never changes |

- **The pattern is the framework's own** (verified in its two knowledge-graph examples): per-item work, then one step
  that resolves across items and is awaited, then the writing of what depends on it.
- **Targets** are whole files through the built-in file target (review F1). `runner/compact.py` is deleted. Publishing,
  and skipping what is unchanged, stay the store's.
- **Whole or not at all: one commit, whatever its size (E9, settled on paper).** The facets stage already publishes
  in one commit, with `manifest.json`, refused when the dataset moved (`runner/publish_facets.py`, `runner/hub.py`).
  The 99 files are a limit of our own (`MAX_FILES` in `runner/publish.py`, for the source dataset), taken from the
  Hub's advice for commits made by hand: "keep around 50-100 files per commit". The same page says of the number of
  operations in a commit: "There is no hard limit here." The hard limits are `create_commit`'s: "25k LFS files and a
  1GB payload for regular files". **The way is the Hub's own:** the Parquet files are sent first with
  `preupload_lfs_files`, in as many calls as it takes and safe to repeat; "until the commit is actually made, the
  upload files are not accessible on the repo"; then one `create_commit` names them all, with `parent_commit` as
  today. Only the adapter behind `Publisher.commit` changes. A reader never sees a half build, because `main` goes
  from one whole commit to the next. Limits: 25,000 Parquet files a commit, far above a file an area and a file a
  source; 1 GB for the files that are not LFS (cards, JSON); files sent and never committed stay in storage, unseen
  (whether the Hub collects them was not found). A pull request merged at once was looked at and not needed; what a
  merge does is not documented where it was read. Sources, read 28 December: `huggingface.co/docs/huggingface_hub/guides/upload`
  ("Preupload LFS files before commit"), `huggingface.co/docs/hub/storage-limits`, the `HfApi.create_commit`
  reference. **Not tried:** task 0.6 tries a commit of 500 files on a private scratch dataset, killed between the
  sending and the commit.
- **Isolation.** A table that fails keeps its last statements, and the run says so. An area that fails keeps its last
  rows. Only the join is shared; it works on ids alone.
- **Choosing is by slice inside an area** (settled after milestone 0; the change `choose-in-slices`, approved by the
  architect). Memory follows the number of things chosen at once, and nothing bounds the things of an area: 450,000
  took 4.05 GB, and 1,000,000 starved the iMac. A slice is the things of one area whose id hashes to it, at most
  45,000 (the real rows of Queensland, six times over, took 2.46 GB and 725 s at 128,334 things, and 2.03 GB at
  45,000). An area under that is one slice. A larger one is chosen slice by slice, each in a process of its own, and its rows are then put together, sorted and
  written as the area's files. **The area stays the unit of files and of what a change redoes;** a slice is a work
  file that no reader sees. Slices over the whole layer in place of areas were weighed and set aside: ids spread
  evenly, so any change would touch nearly every slice, and every published file would cover the world.
  `memory_limit` and a spill folder are set on every DuckDB step.
- **Rows of a licence that binds what is made from them stay in files of their own** (ADR 0005; today that is
  OpenStreetMap's ODbL, and the rule was `s5-links`'s with no place here). Such a source is mapped and matched like
  any other. Its statements and links are files of its own, named by source as all statements are. Its statements
  take no part in the choice that fills an area's files, so `cell` and the kinds' tables stay under the open
  licences of the rest. Whether a second set of an area's files, chosen with them and under their licence, is worth
  publishing is left open until someone needs it (section 16).
- **Scale**, for 589 sources, 10 million sites, a billion statements:

| Step | At that size | Basis |
|---|---|---|
| map | DuckDB, a part at a time; a billion statements are about 1,000 parts | 21,380 records in 0.23 s, measured; parts of a million rows are an assumption (E2) |
| join | about a minute for 10 million records | the ordered join with refusals took 6.8 s for 1 million records and 600,000 pairs, in plain Python *(review)*; ten times that is an assumption (E3). The first version's "three seconds" was SciPy's connected components with no order and no refusal, which is not this join. On real data: 163,682 records in 14 key spaces gave 145,234 sites in 1.7 s under 400 MB *(review)* |
| choose | a slice at a time: at most about 45,000 things | 128,334 of Queensland's in one slice took 2.46 GB and 725 s of the 900; at 45,000, 2.03 GB and at most 281 s (task 2.8b) |
| files | `statement` by source and part; `cell` and the kinds by area, sorted by a fine H3 cell with a box column (row 38) | as `PLAN.md` promised and never built |

No file is written for a source that says nothing (row 39). Everything is stored; `site_conflict` and a few joins are
views published as SQL, each with its reason (rows 39, 53).

**Run in milestone 0 (figures in section 16):** map by part **verified**; join at 10 million **replaced** (19 s, not
about a minute); choose "one area in memory" **disproved** for the densest area expected at that size, and
**replaced** by slices inside an area (above).

## 11. Quality, and parity

- **Golden facts and measures** (section 3) for the vocabulary and the mappings: every curated mapping has a pinned
  real record and the facts it must give; run in seconds with no network (row 46).
- **Golden pairs.** Records that are, and are not, one site, from the frozen edition's members and from errata.
- **Checks on every build**, each a row of `check` with its figure and its bound: every term is in its vocabulary;
  provenance is complete; statement ids are unique; no statement lacks a record; every join is recorded;
  disagreements are kept; required relations have a target; every column of every table has a row or is read by its
  query; the golden measures. Ported from the 12 of `checks/harmonise.py`, without `retirement-aliased` and
  `no-legacy-flag`. The guard on lost ids becomes a guard on lost *records*: more than a set share of a source's
  records gone holds that source.
- **Measures, published:** coverage of each source; the share of each origin and mapping origin for each property (the
  fill rates of D125); precision and recall of each proposer and each matching method; the rate of disagreement.
- **Abroad.** The first full loop (milestone 2) runs on a Czech source and on one source that no mapping and no
  proposer has seen, so the design is proven on what is not Australian and not in English before it is called done.
- **Safety.** Terms that judge access or safety are marked in the vocabulary and no rule or model may give one; cards,
  the digest and the guide state a recorded status in the publisher's word, and never that a mine is open, safe or
  accessible. The digest is our own generated text, so the wording check of P22 runs on it.

**Parity** (`PARITY.md`). The frozen edition is compared once more, as the test of the new layer: the same sites by
membership, the same shown values, and a written list of every wanted difference (ids' form; `choose` where the
vocabulary and the old priority differ; names outside a to z; properties that `derive` renamed or regrouped, each
with its `change` row). Nothing is deployed and nothing is cut over by this change. Every item of `PARITY.md` that
touches this layer, and where it goes:

| Item | Where |
|---|---|
| O1 to O4 (sites, members, conflicts, aliases), O7 (statements), P1, P2 | here: milestone 3. O4 is dropped by D174 (`member` instead) |
| O8, O9 (workings, places and their links), P3 (coverage) | here: milestones 2 and 3 |
| P5 (12 checks after mapping) | here: `check`, milestone 3 |
| P4 (10 checks on a fetch), P6 (hold on 10% of rows lost), H2 (limits in the source entries) | the source layer's, not this one's. No spec in force and no open change holds them (searched for "admission"): reported to the lead, to be a change of its own. Here: the guard on lost records, and the trial's bound that a table's points fall in its country |
| O10 `site_profile`, O30 `work_extent`, O35 `biblio_links`, O36 `company_report_links` | here: properties, readers and links of milestones 3 and 5; the tables of those names are views a consumer may make |
| O11 `vocabulary` | here: `term` and `property` |
| O12, O17 to O21, O26 to O28 (geography, places, nearest towns, map areas, waypoints) | here for the kind `place` and the relation `within`; the "nearest" tables are computed properties under `s9-app-tables`, which must be re-based on these tables when this change is approved (tasks, group 0) |
| O13 to O16, O22 to O25, O29, O31 to O34 (neighbours, heritage, land, access, water, terrain, ground, scene, tenements, leases, accidents, Wikidata) | `s9-app-tables`, re-based. `site_access` stays private in what it judges |
| H3, H4 (decisions in the dossier site files) | `errata`, 3.5, for those that are corrections; the rest stay with the dossier, which no change carries. Reported, not solved here |
| R12 (going back to an earlier build) | not this layer's: any commit can be read; a command for it is the store's. The loop's own going back is `undo` |
| O44 (changelog) | here, where `PARITY.md` has "not needed": the `change` table gives one |

## 12. The framework's way, and what is ours

| Part | Framework or standard way | Ours | Owner |
|---|---|---|---|
| vocabulary | LinkML's shape, SKOS-style labels and mappings, UCUM units | our annotations; our loader and its check | no: the standard's own place for additions |
| code mappings; matches to standards | SSSOM | none | no |
| column mappings | SSSOM's columns for publishing; a plain function in CocoIndex | rows, and the writer of their query | about 440 lines, agreed 2026-12-29; 444 measured (section 16) |
| reshaping a table; running a mapping | DuckDB SQL | none | no |
| grouping columns | a model's answer, in the provider's structured output | the class of a column's values, which sorts the questions | no |
| units | UCUM codes; a short table of factors converts those the mappings name | none intended; today `core/measure.py`, 91 lines | no |
| provenance | PROV-O terms behind short column names; W3C Web Annotation selectors for page and box | none | no |
| incremental work, memo, deletion, isolation | CocoIndex | none | no |
| matching | none fits (`resolve_entities`: names only; Splink: probabilities) | the rules and the ordered join | architect, by ADR (findings, decision 3) |
| the choice of a value | SQL `ORDER BY` | the order itself | no |
| errata | ADR 0010 | as accepted there | accepted |
| the loop: trial, bounds, undo, digest | none: CocoIndex converges declared outputs and knows nothing of a trial | `trial` and `settle`: a build to one side with CocoIndex itself, and counting by SQL | architect, by ADR; it is the owner's "automated fully" made safe |
| the reconciler | CocoIndex converges declared outputs; a rule's limit has no counterpart | one query and one loop, as the inference design's accepted bespoke part | accepted (D180) for inference; the same code |
| model calls | the provider's own SDK: structured output, caching, batches, retries. CocoIndex memoises `profile`; an answer is a recorded input and not a memo, because its state may be deleted | the record, the pack of files, the cap | accepted there; **question 1** for the money |
| publishing | the store's commit; DCAT and Croissant on the cards | none | no |

## 13. Kept, replaced, deleted

| Today | Becomes |
|---|---|
| 38 mappings in format 2, 1,996 lines (2 are stubs) | the same facts as rows and shape queries, converted once by a script (E1) and checked by the golden facts; then an input that the loop may improve |
| 49 SSSOM crosswalks | kept as they are |
| 32 vocabulary files, two attribute lists, `kinds.yaml`, the lists in `registry/sites.py`, `proposed/global-sources.yaml` | inputs to `derive`; then one file in LinkML's shape, with includes |
| `core/rules.py` (97 lines) | `working_flag` and `text_join` become shape queries; the rest are readers |
| `sources/{harmonise,statements,features,crosswalk}.py`, about 1,630 lines | the query writer and the readers; the old files are deleted at the cutover, and the new layer imports none of them (row 45) |
| `registry/sites.py`, 687 lines | pairs, join, choose: SQL and one function |
| `producers/{statement,site}.py`, the hand wiring in `runner/run.py` | declared producers, base ones included (row 10); each names what it reads, and the order follows (row 34) |
| `runner/compact.py`, staging between a mapping and its file | deleted; staging remains only for statements by area |
| `site_alias` (49,813 rows), `site_conflict` as a table | deleted; `member`, and a view of `cell` |
| `site_member`, `site_document`, `document_extent`, `chunk` | `member`, `link`, a property, `piece` |
| `runner/errata.py` | kept; applied in `map_table` |

Moving parts between a stored table and a published site, before: interpreter, statements file, staging, compaction,
registry, two memo systems, alias carry-forward. After: map, pairs, join, choose, and the loop around them.

## 14. Needed from other changes

From `table-identity` (the source layer):

1. **The key column** of each table, in the file's metadata (`minetl.key_column`), and for a table with none, a column
   holding the hash of the row. The mapping's `record` may name another column; without either, the load fails.
2. **A row hash for each row**, as a column of ours: a part's hash is read from one column, and a statement names its row.
3. **The order of rows as served**, as a column of ours, for a table the publisher cuts a text across (found by the
   paper test; the first version said it was not needed).
4. **The CRS**, in the metadata, refused when it does not fit the data. A mapping then never states a CRS.
5. **Types that drift: not asked of the source layer** (`table-identity` hands it here). A column's type is in its
   profile, so a changed type makes the column's row a gap again (section 4), and the table keeps its last
   statements until the row is tried on the new type (task 2.10).
6. **The publisher's description of each column** as rows: name, type, alias, description, unit, and the coded values
   with their labels. It is the first evidence of `derive`, and it is thrown away today.
7. **`blob` and `blob_origin`** (section 8).
8. Not needed: which page a row came from; when a row was first seen. A table is taken as of its `fetched_at`.

What is left of these eight after `table-identity`, and **the number of each key space**
(`catalog/key_spaces.yaml`, section 6), is the change `unify-inputs`. From the store: its Hub adapter sends files before the one commit
(section 10, E9). From the standards' publishers: nothing asked; their schemas are landed as sources by catalogue
entries, under their own licences, recorded as stated.

**Three rows of `PARITY.md` that were in no change**, and where each belongs:

| Row | Is | Belongs in |
|---|---|---|
| P4 | 10 checks on a fetch, with limits by source | the change `fetch-checks`, a change of the source layer: they judge a fetch before anything is mapped. Two of the ten are already this change's as bounds on a table: a repeated id (the key bound) and positions outside the country (section 5) |
| P6 | a hold when a table loses more than a tenth of its rows | the same change: it compares a fetch with the last. What follows from it here is in section 6: a set share of a source's records gone holds that source (task 3.4) |
| H2 | rules of identity, precedence and limits in the source entries | split. Identity and precedence: this change (a block's `record`, section 6's order, section 7's `choose`; tasks 2.6, 2.7, 3.1). The `admission` limits of 12 entries: with P4 |

`blob` and `blob_origin` (7 above) are in `unify-inputs`; milestone 5 needs them.

## 15. Answers of 21 to 23 December that were overtaken, and are not revived

| Then | Overtaken by | Here |
|---|---|---|
| "the current ontology as the intermediate schema, built side by side" (recorded 22 December 17:09) | the owner, 28 December: the vocabulary is to be "'golden' (i.e. ai inferred best use of standards / commonality)" | today's lists are an input and a yardstick; the vocabulary is derived |
| a model's proposals and lessons "only go live once approved"; "someone only checks that the meaning is right" (22 December 17:27, 17:40) | the owner, 21 December, "automated fully", and 28 December, "'just works' via ai"; the architect's decision of today | applied inside bounds; a person is asked for money, access and safety terms, and pins |
| fields with ids apart from their names; numbered migrations with rollout modes; a feed of renamed, added, deprecated and retired entries; version folders; tombstones with `superseded_by`; an old-id table; aliases | the owner, 22 December 16:03, "too complicated … only one valid live config"; D174 | one live vocabulary; a rename is a rebuild; `change` is a history, not a way back in |
| `inline`; polling a cell. (A page view that leaves a request was listed here too, and came back on 2026-12-29, D182) | 22 Dec 16:01 and 17:22; the policies page | a reader is answered at once; a request is a row |
| a queue of fills, leases for each cell, a service holding claims (D1, Turso, a Worker); claims merged by priority | 22 Dec 16:19; `openspec/config.yaml` | a reconciler; attempts as a table |
| a component for each record | review B3 | a table or a part |
| six kinds of provenance; five or more cell states; an availability axis | the inference design's C2; `NAMING.md` | four origins, three mapping origins, seven reasons |
| a custom Parquet target; an H3 layout for the base tables | ADR 0003, review F1; 22 Dec 17:42 | whole files; base tables by source |
| acceptance profiles as a named thing; a capability manifest for each provider | 22 Dec 16:01 | a reader's filter on `cell.origin`; a producer declares what it gives and costs |
| GraphQL SDL with directives as the schema's form | the catalogue work of 23 December | LinkML's shape, read by our own loader |
| "DuckDB SQL: one view per source mapping", Splink for matching registers (22 Dec 16:55) | this design, sections 4 and 6, with the reasons | rows with a shape query (question 2); our own rules, by ADR |
| impossible values written empty and counted | D176 | kept as stated, marked `invalid` |
| the words node, field, edge, derivation, profile, wave | `GLOSSARY.md` | row, property, link, origin, runner, run |

## 16. Unsure, and the experiment that would settle each

| | Unsure of | Experiment | Cost |
|---|---|---|---|
| E1 | whether rows and shape queries hold all 36 real mappings with no new fact | convert them by script; count what does not fit; write the queries of `Resources`, `Explorer`, `Gen_Model` and `Det_Model`, which the review did not run | a day, no build |
| E2 | parts of a million rows, and choosing by area, in time and memory | map a synthetic table of 20 million rows by part; choose one dense area | an hour on the iMac |
| E3 | the ordered join with refusals at 10 million records | the review's test at ten times the size | an hour |
| E4 | LinkML's weight at run time, and whether its generators give what `contracts` needs | write `site` and three enums; generate; time `SchemaView`. **Run first** | half a day |
| E6 | DuckDB full-text search over a million passages | index the passages we have | an hour |
| E7 | which model is enough for a column's meaning and a table's facts, and the real tokens, thinking included; the session's answers are the first ones scored | the curated mappings, one left out, both models; ten tables for the tokens | 3 to 5 US dollars: the owner's yes |
| E8 | dropped with the local embedding model (section 3) | none | none |
| E9 | settled on paper (section 10): files sent first, then one commit. Whether it behaves as documented | a commit of 500 files on a private scratch dataset, killed between the sending and the commit, as on 23 December | half a day; a scratch dataset the owner allowed once before |
| | how good a session's answers are | the curated mappings, not shown, against the answers for the same sources | with milestone 1 |
| | the bounds (0.95, 98%, 1 in 1,000, 1 in 20, 90%) | set from E7's and milestone 1's errors: a bound is right when the changes it passes are right on the left-out sources | with E7 |
| | whether `event` is one kind or two, and whether a row of `Production` is an event or statements of the site | `derive` proposes; the paper test of section 4 wrote it as an event | with milestone 1 |
| | whether a first record withdrawn by its publisher should end the id | count how often it has happened between two stored snapshots | with milestone 3 |
| | how many stored tables have no key | count | with E1 |
| | matching across a border, and with documents as records | golden pairs from two neighbouring countries | with milestone 3 |

E5 (a unit library that reads UCUM) is answered: none for now, a short table of factors. Done in the first version,
read-only, counts only (28 December, the store's own tables): the name rule's score; the known names among unmapped
columns; a row as a query against the built statements; the parser's list of columns; the Czech name keys and the
split of depth and length; SciPy's components at 10 million.

### Milestone 0: what was measured (28 December)

On the iMac (i5-7500, 4 cores, 16 GB). Real tables: copies of the stored ones, counts only.

| | Claim | Result | Figures |
|---|---|---|---|
| E1 | rows and shape queries give today's values | **verified**, with the differences below | statements today 2,425,309, only from rows 788, only today 387; feature rows 3,221,315 and 14 only from rows; links 21,533 and 6 only today; dimensions read from text 59,663, no difference |
| E1 | the closed list holds all 36 mappings (section 4) | **disproved** | the list below |
| E1 | a shape query is needed for 9 of the 19 tables of `au_qld_minocc_db` | **replaced:** 13 | across the 36: 31 of 71 tables, in 13 mappings |
| E1 | one query a table, then rows say what its columns mean | **disproved** | 17 tables need a query's result beside their plain rows; one query over the whole table would say the plain columns' statements twice |
| E1 | `Production`'s query gives the deleted reader's items | **verified** | 8,396 and 8,396; 2 memos that reader refused give 4 items. `Resources`: 1,467 ore items, 2,240 tonnage and 2,229 grade items, all equal as cut |
| E1 | `OreObs` gives a statement for every value | **verified** | 77,377 and 77,377 |
| E1 | 38 mappings in format 2 (section 13) | **disproved** | 36 and 2 stubs; 3 of the 36 are format 1 and read by no producer |
| E1 | about 360 lines for this source against 454 (section 4) | **not verified** | the converted rows note where each fact came from, so their length is not comparable |
| E2 | parts of a million rows (section 10) | **verified** | 20 parts, 20 million rows to 189 million statements (9.1 GB) in 373 s, 11 to 30 s a part, 1.75 GB; splitting 20 million rows by key hash 50 s at 2.12 GB with DuckDB limited to 2 GB |
| E2 | choosing one dense area in memory (section 10) | **disproved** above about 250,000 things | 100,000 things: 4.0 s, 1.23 GB. 450,000: 36 s, 4.05 GB. 1,000,000 with DuckDB limited to 4 GB: the iMac starved and restarted (4 threads in these three) |
| E2 | the same, in slices by hash of the thing id (change `choose-in-slices`) | **verified** | DuckDB 2 GB, 2 threads. 100,000: 5.2 s, 1.20 GB. 250,000: 15.2 s, 2.15 GB. 450,000 in 2 slices: 32 s and 6 s to put together. 1,000,000 in 4: 86 s and 15 s. Never over 2.15 GB. Two slices gave the same rows as one at 250,000 |
| E3 | the ordered join at 10 million takes about a minute | **replaced** | 10 million records, 5.1 million pairs, 589 key spaces, synthetic, integer ids: 19.4 s (order 0.9, union-find 9.2, `member` written 9.3), 1.38 GB. Turning pairs named by URN into numbers first: 5.2 s, 2.67 GB |
| E4 | LinkML's weight at run time | measured; section 3 | a vocabulary of today's size: 0.52 s and 51 MB with `linkml-runtime` 1.12.2 (29 packages), 0.17 s and 28 MB with YAML and pydantic (nothing new). Ten times: 1.17 s and 78 MB, against 0.21 s and 32 MB. LinkML loads a range that names no enum without a word; the small check refuses it. Its generators give pydantic with the annotations, JSON Schema without them, and no column-name constants |

**What does not fit the closed list** (uses / tables):

| What today's mappings do | Uses / tables | What it needs |
|---|---|---|
| a second column for the publisher's own word (`_raw`) | 31 / 16 | nothing, if `said` on the statement is enough; else a fact |
| the publisher's values are themselves the terms, with no code rows | 21 / 20 | a fact |
| a link's level | 19 / 11 | a fact |
| codes matched without regard to case | 16 / 16 | a fact |
| the label of a term, as a value | 14 / 7 | a fact |
| a column set aside for a reason not in the list (constant, another key, a geometry's measure) | 12 / 10 | three more reasons |
| a rule not built today (`size_band_v2`, strips a prefix) | 8 / 8 | a reader or a query |
| the name of the thing linked to (a map sheet's name) | 7 / 7 | a fact |
| a property of another record (a report's author, year, title, source) | 4 / 1 | `to` with a record, or a second record in the block |
| one column with a second meaning (status and kind of site; commodity and the first one) | 4 / 3 | two rows a column |
| a link to the nearest site | 3 / 3 | section 6's, not a mapping's |
| one cell, two properties; a role on a relation; a second constant on a value | 2 each | a query, or a fact each |
| a constant accuracy of position; a key that holds a term; the label a link goes to | 1 each | a fact or a query |

Also needed and not said in the design: a number written with its unit as text ("999 metres"), codes in upper case,
whole numbers as keys, and a default null value, all done by the query writer. Today's mappings also use `attach_only`,
a priority by namespace, precedence by release, `newer_release_wins`, a former name, and a key space that depends on a
rule: none is run by the interpreter compared here, and none is in the list.

**The key bound of section 5 is wrong for a table whose rows speak of a record and are not the record.** Of 21 mapped
tables with a copy and key columns, 9 repeat their key, 8 of them in `au_qld_minocc_db`, where the key is the site and
many rows speak of one. By the bound they would be called keyless. (53 tables were not counted, so how many stored
tables have no key is still open.)

**Why the queries** (tables): a reference cut or built 12; a list with marks 9; a key cut from a longer value 4; the word
says what is there ("present") 4; a number and its numbering in one cell 4; a key made from a name 2; one each: a wide
table, an age as two names and two numbers, one cell of three values, a reference from two columns and a code, text cut
across rows, a relation that only some rows state.

**Today's own faults, found by the comparison** (the rows are right in each): the size class of coal drops the commodity
(387); a period with only an end year is dropped (401); a list of commodities in a program's sites is not split (14); a
file-name template is filled and then split, so only the first of several plan numbers gets its prefix
(`au_qld_am_ugo`, 270 links).

**Not compared:** confidence, the publisher's text, evidence, geometry passed through, links to the nearest site, and
the dates of `production_date_v1`, which need a query.

### Settled after milestone 0 (architect, 28 December)

| Measured | Settled | Where |
|---|---|---|
| the closed list does not hold all 36 mappings | blocks; one part (`label`) and one reason (`constant`) added; the rest dropped, or a query | section 4, "After milestone 0" |
| 17 tables need a query's result beside their plain rows | a table's mapping is one or more blocks | section 4 |
| the size of our own part | about 440 lines, not about 200: agreed by the owner, 2026-12-29 | section 4; ADR 0013 |
| choosing an area in memory does not fit above about 250,000 things | slices by thing inside an area; the area stays the unit of files | section 10; `choose-in-slices` |
| LinkML at run time: 0.52 s and 51 MB, 29 packages, and it loads a range that names no enum without a word | the file keeps LinkML's shape and is read as plain YAML with our own pydantic check (0.17 s, 28 MB, nothing new). LinkML is something we can export to, not something we run. Section 3 says so | section 3; the guide |
| the key bound calls 9 of 21 tables keyless | it holds only where a block's rows are its records; the sentence is given to the lead for section 5 | section 5 (there) |
| types that drift; OpenStreetMap's rows; the number of a key space | a gap by the profile; files of their own, out of the open choice; a file of this change | sections 14, 10, 6; tasks 2.10, 3.8, 2.9 |
| P4, P6, H2 in no change | P4 and P6: a change of the source layer. H2: split | section 14 |
| `mapping-as-built`, `errata-application` | archived without their specs; three requirements and one task moved here. A conflict of two errata holds the table, as section 7 has it, not the source | the `errata` delta; task 3.9 |

**Still open after this:** the 397 columns that wait for the AI step (below). Whether a second set of an
area's files under a binding licence is wanted. How many stored tables have no key (53 were not counted).
Sorting by H3 in the putting together of slices, a real area, and more than 1,000,000 things (`choose-in-slices`).

### Task 0.2 run again with the settled form (29 December)

The 36 mappings in exactly the form of section 4 (blocks, 19 keys, ten parts, eight reasons), 65 queries and their code
rows, run over the stored copies by a runner written cleanly, and compared with today's output value by value. The first
of these runs left four things over; the architect ruled on each (section 4), and the second run accounts for all.
**0.2 is ticked.**

| Ruled | Shown by the second run |
|---|---|
| a stored column that today's mapping never names is `not_understood`: the AI step exists for it, and no person judges it here. **Open, not failed** | 397 columns, 26 tables |
| `out_of_scope`, for a whole table only | 6 tables; the loader refuses it on a column |
| another register's key is the property `identifier` | 76 new statements |
| a word judged to name nothing of its list (`NoTermFound`) makes no statement and is kept as text; a word with no code row is the source's own term; neither states a presence | of today's words without a term, 23,838 statement rows, 14 feature rows and 1 commodity of a `Production` item are all judged, none unjudged, and each is found again as text. A further 632 `_raw` rows are presence words not yet judged: each is found as the source's own term. No presence or count is stated of a word without a term |
| a fixed term is written with its list | the loader refuses a bare `of` that is no column |

| Compared | Result |
|---|---|
| statements (today's, without derived ones, `_raw` and the deferred tables) | 1,733,527 today, 1,753,382 from the blocks; 27,682 only new and 7,827 only today, all but 1 each explained below (the one is a position differing in the 7th decimal) |
| publisher's text, 1,608,567 values | none of today's is missing |
| positions 191,689; feature geometry 512,574; document properties 27,857 distinct | equal |
| dimensions read from text | 59,663, no difference |
| feature rows | 2,575,577 today, 2,577,626: 2,010 a second cell of one row, where today keeps the last; 39 own terms |
| links | 21,533 today; 6 only today, each with no key |
| `Production`, `Resources` against the deleted readers | dates 4,672, ore amounts 4,756, grades 1,734 and 2,045, ore tonnage 1,329, product forms 8,390 equal; 2 commodity amounts more, from memos that reader refused; 2 more where it read carats (`CM`) as centimetres |
| confidence | 2,022 differ: today drops the crosswalk's confidence for the working flags of `Workings` |
| the 3 format-1 mappings | run: 3,090, 8,345 and 10,439 rows, 121,668 statements. No producer reads them, so **nothing was compared** |
| errata and `applies`, which no real mapping uses | one small case each: an erratum that replaces, one that clears, one stale; the first `is` that applies, and the last otherwise |

| Difference from today, by the design or a fault of today's | Only new | Only today |
|---|---|---|
| a word with no code row is the source's own term | 6,369 | |
| two cells of a row say the same, today says it once | 7,762 | |
| a unit as UCUM has it (`KG` becomes `kg`) | 4,937 | 4,937 |
| the product form of tin is a statement | 3,972 | |
| the role of a report is in `of` | 1,790 | 1,790 |
| the size word cut by a query (today says nothing) | 1,275 | |
| a record's date as a period | 712 | 712 |
| a period with only an end | 401 | |
| the coal size class keeps its commodity | 387 | 387 |
| another register's key | 76 | |

**The writer does these, and section 4 does not say them** (no new key): a statement is no surer than its least sure
code row; `nothing` is said of the number in "0 metres"; a query keeps the publisher's text of what it builds in a
`label` column; a column that only an `of` names needs no row; a table with a built record key is all queries.

**Two readings for the architect.** `LOCALITY` as a kind of text is in the list `text_kind`, not `place_kind`, so it is
written `text_kind.LOCALITY`. The role of a report is written `role.reference_for_model`: the roles are a list on the
relation kind, not a vocabulary file.

**The size: 444 lines**, formatted, without blank lines, comments and docstrings (536 with them): the closed list and
its loader 96, SQL helpers 20, the column check 57, the query writer 176 (35 of them for words without a term), errata 23,
`map_table` and the choice among several `is` 60, imports 12. No converter or comparison code is counted.

## 17. Every statement of the owner, and what this design does

**Better** than what was discussed, **same**, or **departs**. Words in quotation marks are the owner's, a few at a
time. Numbers are the rows of [comparison.md](comparison.md), as corrected by [review.md](review.md).

**Corrected in this version.** The first version called row 13 "same in content" when it carried the vocabulary over
unexamined, and it marked as "same" a rule ("a term is never renamed") that departed from the owner's "automated
fully". Rows 8, 9, 13, 16 to 19, 31, 40, 41 and 55, the rows on versions, and the owner's words of 28 December at
the end of C are rewritten.

### A. The comparison and the review

| # | Their words | This design | |
|---|---|---|---|
| 1 | "source data, then ontology / harmonised layer on top" | two datasets, no third layer | same |
| 2 | "had not started building the intermediate" | a new layer; section 13 says piece by piece what is kept, replaced, deleted | same |
| 3 | "maybe facets yea" | a published table is a facet; the layer is Unify everywhere | same |
| 4 | "can contain source data and synthetic" | `origin` on every row, of every one of the three tables | better: the mapping and the links carry it too |
| 5 | "leverage that as much as possible" | CocoIndex runs every step, on its own grain and its own pattern (section 10) | same |
| 6 | "custom hf or generic parquet target fine" | the built-in file target; `compact.py` deleted; ADR 0003's reason corrected | departs from a custom target, for the reason measured in review F1 |
| 7 | "ensure you'r enot doing tthat" | section 12 names each part of ours; two go to the owner | same |
| 8 | "mapping / protobuf libraries or CEL" | rows for meaning and a query for shape, run by DuckDB; compared with SQL alone on the hardest tables (section 4) | **departs** from the SQL view offered on 22 December, and has a part of our own; question 2 |
| 9 | "mapping etc is meant to be automated" | sections 3 and 5: the vocabulary is worked out and the loop adds, renames, merges, splits and restructures by itself, inside bounds | same as promised on 21 December; the first version only added |
| 10 | "done abstractly / reusably" | every table is made by a declared producer; one shape for three kinds of row | better |
| 11 | "less-is-more smart way" | nine concepts; four moving parts and a loop for seven | better |
| 12 | "strings as constants" | names generated from the vocabulary into `contracts` | same |
| 13 | "current ontology schema as the intermediate schema" | today's lists are an input and a yardstick; the vocabulary is derived from all sources and the standards (section 3) | **departs**: overtaken by the owner's words of 28 December ("golden") |
| 14 | "all sorts of tables / facets / nodes" | seven kinds from the first milestone; workings, places and links are no longer dropped | same |
| 15 | "confirmed / expressed / materialsied through our ontology" | every property has a column or a link; a gap says why | same |
| 16 | "ensure our schemas and onto etc work well with other regional data" | `derive` reads every source at once, with the proposals made for the United States and the Czech Republic; the first full loop has a Czech source and an unseen one; a measure says how the left-out sources fare | better |
| 17 | "supprot both and harmonise" | one key space, one record; declared rules for the rest; Splink only as a proposer | same in aim; **departs** from Splink, offered on 22 December, by ADR |
| 18 | "mutability without baggage" | an id is its first record's, in the order key spaces joined; `member` in place of aliases; D118 superseded | better: adding a source ends no id, with no table of old ids |
| 19 | "stanard confidence / provenance scheme" | PROV terms; who said the value and who said what the column means, apart; a statement names its mapping row, its row and its evidence | better |
| 20 | "what provenance … it would accept" (of a caller) | all values kept; one order; `choose` on the property | same; the order now follows the vocabulary |
| 21 | "deep linking / graphing documents" | one `link` shape with method, confidence, evidence; required relations checked | same |
| 22 | "optional required" | on the relation, in the vocabulary | same |
| 23 | "souce data needs to define polyfills" | the mapping names the readers allowed for a column | same |
| 24 | "why can't we use osm data for all place names" | places are a kind; OSM is their source; population a separate credited value | same |
| 25 | "mapsheets goldfields mineral fields" | places | same |
| 26 | "documents / repositories should be treated as sources" | section 8: a document is a mapped record, and a source of records | better: one model, no document pipeline of its own |
| 27 | "categorise and tag / classify" | terms only; documents and pieces are classified by the same code rows | same |
| 28 | "do not contamiante the source data" | the layer writes its own tables only; every column has a row | same |
| 29 | "slow and cumbersome … whole cicd round" | errata as accepted; and a column's correction is an erratum too | better |
| 30 | "rules / filters idk based on all the fixups" | a whole column: a mapping row; one record: an erratum; an unread key fails | same |
| 31 | "reject invalid configs only one valid live config" | the loader refuses unknown keys; one vocabulary is live; a commit holds its own; nothing is migrated (D174) | same |
| 32 | "integrity and completion" | checks as rows of `check`, on every build | same |
| 33 | "won't cause cacscade udpates ietc if unchanged" | a part is the unit; each step is given only what it reads | same |
| 34 | "cascade updates in the uopd materialisation layer" | a producer names what it reads; the order follows | same |
| 35 | "may change intermediat emappings … and have to rerun" | one changed row redoes its own table | better |
| 36 | "idempotency if a backfill fails" (of fills) | every step is safe to repeat; a failed table or area keeps its last rows | same |
| 37 | "foreseeable data / scaling" | by part and by area; the join measured at 10 million | same |
| 38 | "h3 layout or whatever" | base tables by source; chosen tables by area, sorted by H3, with a box | same |
| 39 | "views (virtual, material, cache)" | stored by default; a view gives its reason; no empty file | same |
| 40 | "structured / useful / stanadrdised cards for each" | cards generated from `property`, `term`, `mapping` and `change` | same |
| 41 | "visualise how it maps" | a card shows a record before and after, the rows, the query where there is one, who said each row, and the columns not used with their reasons | same |
| 42 | "useful as a dataset for professionals" | one column a property; provenance in `cell` | better |
| 43 | "intutiively and succinctly / cleanly named" | `number`, `term`, `said`; no `v_num`, no `ama` | same |
| 44 | "not lose progress, then cutover" | the frozen edition as the test, with a list of wanted differences | same |
| 45 | "no tech debt end state" | the new layer imports nothing of the old | same |
| 46 | "pinned record lcoally and quicky" | a golden record for every mapping | same |
| 47 | "cannot proceed to buil;d it until" | this change is proposed, and builds nothing | same |
| 48 | "just translates to synthetic data / faets" | `piece`, and vectors as one more piece; their links are this layer's | same |
| 49 | "field 1 + field two" | a computed property names its inputs | same |
| 50 | "lazy or upfront" | free work upfront for all; the rest by rules; never on a read | same |
| 51 | "row level versioning" | `row_hash` is a row's version, the commit a table's | same |
| 52, 53 | "only truly transient artifacts should be expunged" | stored by default | same |
| 54 | "field is a bad name … relation?" | a property is a value, a relation or content, and says which | same |
| 55 | "just works / autoconfiures runs itself recovers" | a new source needs its entry only: the loop gives its table facts, rows and terms, tries them, and takes back what fails later | same; the first version could not start on a new source |
| 56 | "extend ontop existin specificaitons" | the specs in force are added to, not restated | same |
| 57 | "even more egant and buaetifully designed" | section 1; the rows marked better | to be judged |

### B. The rules of 22 December (`docs/guide/policies.md`)

| Agreed | This design | |
|---|---|---|
| `trigger`: what makes it look again | none: every run looks at every rule | **departs**; question 3 |
| `scope`: a query over our own tables | the same | same |
| `fields`: what to fill | properties, pieces or a question | same |
| `mode`: upfront, in the background, on request | the same three | same |
| `limit`: money, time or requests | the same, charged before a fill starts | same |
| reading never starts a fill | the reading side cannot write | same |
| every gap says why | seven reasons | same, with `unknown` and `not_applicable` added |
| a fill is safe to repeat | the same inputs give the same key | same |
| a source's own limits come first | a rule can only narrow | same |
| no queue; a killed run is made good by the next | the reconciler | same |

### C. Messages the comparison did not quote (by time, December)

| When | Their words | This design | |
|---|---|---|---|
| 21 12:21 | "trigger backfill or grade sites based on predefined" | a rule's scope is a query, so a grade is a column | same |
| 21 12:30 | "3d / feature modelling stream" | consumers' work; what it rests on (workings, their depth and length, evidence) is here | out of this layer |
| 21 12:42 | "earlier art like quinten's 'facets'" | a facet is a table; the old meaning, a unit of computation, is a producer | same |
| 21 12:45 | "split out these dossiers" | the layer names no consumer | same |
| 21 14:01 | "cache / efficentyl deliver … free tier" | readers; this layer gives sorted, boxed files | out of this layer |
| 21 14:12 | "equivalent to back filling on demand" | research results are fills: rows, under a rule | same |
| 21 14:41 | "more generic mechanism for showing / indexing async" | `missing: pending`, and the `attempt` table | same |
| 21 14:43 | "tree and fields visible in nodes" | the schema page is generated from the vocabulary | same |
| 21 17:06 | "generic template … facets that can exist on other sites" | a rule widens its scope; no code names a site | same |
| 21 17:31 | "embed any images like plans" | figures are pieces, with page and box | same |
| 21 18:03 | "where no iference required" | free producers run for all | same |
| 22 11:04 | "spatially and semantically index the pages" | place first, then words; vectors as a piece | same, vectors later |
| 22 11:53, 12:25, 13:06 | posters | consumers; a poster is a blob made under a rule | out of this layer |
| 22 14:59 | "search on a document near x site" | section 8, search | same |
| 22 15:02 | "where is a query rewuring … backfill intercepted" | nowhere: a query never fills | departs from the question, as agreed on 22 Dec 16:01 |
| 22 15:04 | "polyfills kinda have to be baked into our ontolgoy" | producers are declared with what they give; the mapping allows them a column | same |
| 22 15:14 | "depentecy chains … cardinality estimate" | a producer names what it reads; the plan counts work before it starts | same |
| 22 15:23 | "a stanadrd for kinda factoring polyfills" | origin and missing reason, close to HL7's null flavours and PROV | same |
| 22 15:37 | "tokenisation / embedding … an assay" | pieces; an assay is a record of a document | same |
| 22 15:40 | "avoid hammering on demand soures" | the layer reads stored tables only | same |
| 22 15:42 | "what do we need duckdb for" | to run a mapping row and the choice; no service | same |
| 22 15:50 | "upfront, latent, or ..." | `mode` | same |
| 22 15:55, 16:08 | "graphql keywrds … interfaces" | no GraphQL schema is made; the source of truth is the vocabulary file | departs in form |
| 22 15:59 | "rules engine on the actual data side" | rules are data in the catalogue, worked out over the tables | same |
| 22 16:01 | "only those meeting a subquery criteria" | `scope` | same |
| 22 16:01 | "deduplcating multiple dependencies … schema versioning" | one key for one fill; the commit is the version, and `change` says what each version changed and why | same |
| 22 16:03 | "of the netire source and uod" | the vocabulary of a commit is published with it | same |
| 22 16:07 | "materialied tables/faets (parquests) <- duckdb" | the same stack, without the service in the middle | same |
| 22 16:17 | "defautls to lazy" | free work is upfront; metered work waits for a rule | same |
| 22 16:20 | "fill at your own pace" | `mode: background` | same |
| 22 16:23, 16:33 | "what awakes / triggers the next thing" | the next run; nothing is notified | same |
| 22 16:35, 16:36, 16:42 | the flow of an app; the free tiers; GraphQL transport | readers and hosting | out of this layer |
| 22 17:16 | "pseudocode / interface too for primitives" | the signatures in sections 4 to 9 | same |
| 22 17:20 | "worker that does the data materialisation" | the runner; no worker | same |
| 23 18:27 | "common standardised states / connecotr schemas" | the source layer's; the column descriptions are asked of it (section 14) | same |
| 28 08:49 | "a better name for intermediate" | Unify | same |
| 28 08:56 | "rules / configs / routing / policies" | section 9, and the policies page | same |
| 28 09:13 | "publish the docs for it first for me to review" | the guide page, marked as a proposal | same |
| 28 09:15 | "shorter and mor euntiitive" | Unify | same |
| 28 10:09 | "take stock of all existing docs / discussions" | section 0 | same |
| 28 10:10 | "'just works' via ai" | sections 3 and 5 | same |
| 28 | "blob sources / stores too i.e. documents" | section 8 | same |
| 28, after the review | "true north i.e. automated adaptive" | the three rules at the head of this design; sections 3 and 5 | the measure of this version |
| 28, after the review | "'golden' (i.e. ai inferred best use of standards / commonality) for ontology / mappings" | `derive`; the golden measures and facts; matches to standards with the definition quoted | same |
| 28, after the review | "let me know once done and we'll execute" | nothing is built before that | same |

### D. Further messages that bear on the layer (found by reading all 711)

| When | Their words | This design |
|---|---|---|
| 21 11:17, 11:19, 11:20 | "plans / docs repos too"; "everythign we can find / per site"; "link in any articles" | documents are things; an article is a document whose file is only pointed to |
| 21 11:49, 12:54; 22 18:02 | "hierarchically named"; "our own urn"; "swap to doi later" | record URNs as `IDENTIFIERS.md`; a DOI would be one more id of a document |
| 21 12:14; 22 13:29 | "adits portals declines"; "industry standard markers" | `working`, with `working_type` terms; symbols are a consumer's |
| 21 12:20, 12:21, 12:22, 16:58, 18:56 | "standardised streams"; "acquired upfront"; "procedural code to offloat"; "no inference … by default" | free producers for all, first; a model only under a rule |
| 21 12:36, 17:07 | "claude harness / sdk"; "only do relevant docs" | the inference design; a question's `only`, and a rule's scope |
| 21 12:51 | "version / updated and changelog" | the commit is the version; the changelog on each card is a view of `change`, with the reason of each entry |
| 21 14:04, 14:48, 18:04 | "stays generic"; "supporting data belongs in the … data layer" | no consumer's name in the layer |
| 21 14:37; 22 18:00 | "retreive and persist in rlevant blob"; "build our dataset corpus" | a file is kept once by SHA-256 when a rule selects it |
| 21 14:42 | "annotation / metadata for these too" | each attempt and call is a row with its cost |
| 21 15:43, 17:32 | "excerpts quotes citations"; "short step by step summary" | evidence with the words quoted; a call's whole reply is kept |
| 21 15:43, 15:46 | "reported finds"; "land tenure" | `event`, `tenure` |
| 21 17:10, 17:32; 22 06:39, 06:49 | "synthezie / estimate"; "just itemise"; "estimated position"; "unknwon or caved" | `inferred` values with confidence; a working may have no position; states are terms |
| 21 18:02 | "commodities, regions / cities, goldfields" | terms and places |
| 21 18:07, 18:23, 19:55, 23:07, 23:18, 23:27 | plans, map tagging, 3D from documents, OCR to Markdown, imagery, assays | pieces and their classes; passages as Markdown; an assay is a record of a document; imagery pixels are not kept |
| 22 10:59, 11:01, 15:31 | "one pass"; "added or revised later"; "bungled together into a single inference pass" | a question gives several properties in one pass; a new one runs once by itself (the inference design) |
| 22 13:42 | "decoupling data from presentation" | the layer publishes data only |
| 22 15:38, 15:50, 15:52 | "caching keys and lifecycle"; "simple and robust"; "adapter / provider specifies the rules and cost" | keys from content; a producer declares its cost |
| 22 15:40, 15:47 | "just parquets or blobs"; "query directly out of hte parquets" | Parquet and files; no service |
| 22 16:07, 16:40 | "a table with <source, content address>"; "typed 'tables' for each blob tpe" | `blob`; `piece` by kind |
| 22 16:11 | "fill / dependency / precedence" | a rule's order; one key for one fill |
| 22 16:53 | "dead simple versionng system" | the commit; nothing to migrate; `change` beside it as the history |
| 21 11:40 | "automated fully"; "ontolgoy evolution and mapping etc is meant to be automated" | section 5: applied inside bounds, pinned things untouched, a weekly digest after the fact |
| 21 12:11 | "inference generated pattern mapping / backfill of missing fields" | the proposers; a model writes rows and shape queries under a rule |
| 21 13:11, 13:14 | "source cards should show their mappings … generated mappings"; "enum values / ranges / validations" | `mapping` with who said each row; the schema page from `property` and `term` |
| 21 14:24 | "do not maintain and old mappings … all living surfaces only" | a rename rebuilds; no old name stays (D174) |
| 22 14:57 | "data shapes may expand evolve" | `add` and `restructure` |
| 22 16:03 | "too complicated … only one valid live config" | no feed of deprecated and retired entries; one live vocabulary |
| 22 17:26 | "inherit using stemming … document type" | lessons by type path (the inference design) |
| 22 17:36, 17:47 | "a different backend"; "already provide ocr" | one port; the publisher's text first |
| 22 17:59 | "optimal modalities" | storage modes, as built |
| 22 18:36 | "optimised markdown / tables" | a passage's text is Markdown |
| 23 02:34 | "don't reject or just mark as unlkown licence" | D177, on every row |
| 28 08:07, 08:14, 09:16 | "any storage backend"; "single words"; "source > unify" | the lake; one-word names; Unify |

## 18. Questions for the owner

Three. Each is money, or departs from the owner's own words or from the rule that nothing of our own is built
without the owner's agreement.

1. **Money for a model to work out and keep up the vocabulary and the mappings.** Free: nothing. Cheap: 12 to 21 US
   dollars once. Full: 120 to 220 once. Then under 1 to a few dollars a month (section 5). *Recommended: nothing
   until the free run is measured (milestone 1); then 25 dollars once for the cheap run, inside the 10 dollars a
   month already set; the full run only if a 5-dollar test shows that it finds what the cheap one does not.*
2. **Rows for mappings, with about 440 lines of ours that check them and write their query** (asked at about 200; agreed at 440 on 2026-12-29), and a hand- or model-written query
   where a table needs reshaping; in place of a plain function a source (the framework's way) or SQL alone (offered
   on 22 December). *Recommended: yes.* Section 4.
3. **A rule without `trigger`**, which was agreed on 22 December. *Recommended: yes, drop it.* Section 9.

**Answered on 28 December:** 1, as agreed in section 5, with the model as the proposer from the first milestone; 2, yes;
3, yes.

Decided by the architect under the delegation of 23 December, and reported: the vocabulary is derived, with today's
lists as an input; the loop may add, rename, merge, split and restructure inside bounds, and undoes itself; a person
is asked only for money, for terms of access and safety, and for what is pinned; a weekly digest informs; every
change is a row of `change`; a site's id is its first record's and ends only when two sites are truly joined or the
publisher withdraws the record; a new layer and not a wrap; the unit of work; our own matching rules and our own
trial, each by ADR; LinkML's shape for the vocabulary, read by our own loader; `event` as one kind until `derive`
says otherwise; `curated`, `unknown`, `not_applicable` and `mapping_origin`; report files stay with their publisher
and no paid storage is asked for; ids change form at the cutover with no table of old ids (D174).
