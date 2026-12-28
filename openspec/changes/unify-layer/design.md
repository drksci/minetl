# Design: the unify layer

**Status: proposed. Not approved. Nothing here may be built.** It is written to be attacked: an adversarial review
comes first, then the owner. The public page of it is [`docs/guide/unify.md`](../../../docs/guide/unify.md).

Input: [comparison.md](comparison.md), [findings.md](findings.md) and [review.md](review.md) (where they differ, the
review wins), the rules agreed on 22 December (`docs/guide/policies.md`, "Rules"), and three additions of the owner on
28 December: the vocabulary and the mappings adapt by themselves through a model; documents and other files are first
class; and every earlier discussion is taken stock of (section 17).

## 0. What was read

| Read | How |
|---|---|
| `AGENTS.md`, `openspec/config.yaml`, `OPERATING.md` (roles, scope, held, iMac, design check) | in full |
| `comparison.md`, `findings.md`, `review.md` of this change | in full |
| `later-shared-work`, `mapping-as-built`, `errata-application`, `layer-names` proposals; ADR 0010 | in full |
| `docs/guide`: policies, corrections, glossary, roadmap, README, schema (the unify part) | in full |
| `NAMING.md` sections 2 to 8, `GLOSSARY.md` | in full |
| `catalog/ontology/attributes.yaml`, `catalog/model/{attributes,kinds}.yaml`, the mappings of `au_qld_minocc`, `cz_cgs_dulni_dila`, the head of `au_qld_minocc_db`, one vocabulary, one crosswalk | in full or as said |
| `source-review/review.md` sections 7 and 10 (another working copy) | in full |
| CocoIndex: the project skill; the documentation's full text for entity resolution, change detection, granularity, mounting, the two knowledge-graph examples | the parts named |
| The lead's answers of 22 December on cells, polyfills, acceptance, rules and the reconciler (a private log, 200 KB) | seven sections in full, the rest by its headings |
| The owner's 711 messages of 21 to 28 December, and the 47 that the comparison did not quote (private notes) | the 47 in full by the architect; all 711 in full by a reading agent, which listed 60 more that bear on this layer |
| The long answers of 21 to 28 December (private notes, 480 KB, 6,012 lines) | in full, in two halves, by two reading agents that reported every idea and whether a later answer or decision overtook it; the architect read their digests, not the text |
| `HARMONISE.md`, `ONTOLOGY.md`, `IDENTIFIERS.md`, `FACETS.md`, `EXAMPLE.md`; history: `SPEC-UOD`, `SPEC-MODEL`, `SPEC-INGEST`, `SPEC-IDS`, `COCOINDEX-REVIEW` | by a reading agent, 8 to 12 lines each; not by the architect |
| What is built for documents (`ckan_files`, `document`, `chunk`, `document_extent`, `site_document`, packs), PLAN.md sections 1b, 2a and 9, ADR 0006, `s4` to `s6`, `storage-destinations`, the inference design on branch `inference-layer` | by a reading agent, with paths and lines; the inference design's first five sections also by the architect |
| `DECISIONS.md` D67, D77, D79, D86, D103, D112, D116, D118, D154, D163 to D181 | the rows, in full |
| **Not read:** `PIPELINE.md` (3,141 lines), `ARCHITECTURE.md` and `PLATFORM.md` beyond a summary, PLAN.md outside the sections named, `PARITY.md` beyond its headings and the items the comparison cites, the code of `sources/harmonise.py`, `features.py`, `registry/sites.py` beyond their heads, the specs in history beyond the summaries | |

Standards were checked on 28 December in their own documents: SSSOM's schema (`sssom:NoTermFound`, `extension_definitions`,
`mapping_justification`, `confidence`, `author_id`, `reviewer_id`, `mapping_tool`, `curation_rule`, `subject_source`),
LinkML's list of generators (JSON Schema, Pydantic, TypeScript, GraphQL, SQL DDL, SHACL, documentation, SSSOM), and
linkml-map's own statement that its model "is not yet fully stable" and that its SQL backend handles renames only.

## 1. The idea

**A row that says one thing, who says it and how sure; and one written rule that chooses.** The layer asks three
questions, and answers all three in that one shape.

| Question | A row of | Says | Who may say it |
|---|---|---|---|
| What does this column, or this code, mean? | `mapping` | this column is that property; this code is that term | a person, the publisher's own description, a rule, a model |
| What does this record say? | `statement` | this record has this value for that property | the publisher, a person (an erratum), a rule that reads text, a model |
| How are these two records related? | `link` | they are the same thing, or one is part of, or about, the other | a person, the publisher, a rule, a model |

Every row carries `origin`, `confidence` and what it rests on. Rows that disagree are all kept. What a reader sees is
chosen from them: `member` (which thing a record belongs to), one table for each kind (`site`, `working`, …) and `cell`
(which statement a shown value came from).

**What this deletes.** There is no separate machinery for automatic mapping (a proposal is a `mapping` row of another
origin), for corrections (an erratum is a row said by a person, which comes first), for documents (a document is a
source whose records are found by reading), for conflicts (they are the rows not chosen), for old ids (`member` leads
from any record to its site), or for a queue (what is missing is worked out each run).

Concepts a reader has to hold: **kind, property, term, mapping, statement, link, choice, rule.** Eight. The layer as
built has those and also: interpreter, crosswalk, namespace, registry, anchor, priority, alias, conflict table, staging,
compaction, base and derived stage.

**Words.** New to `GLOSSARY.md`, to be added with the build: *record* (one publisher's row about one thing), *key
space*, *term*, *piece*, *choice*. *Rule* was reserved there and is now used. Every other word is the glossary's.

**In what the public reads**, the guide and the cards, the work of a model is called *analysis*; the data stays exact:
such a value is `inferred`, with its method and version.

## 2. Universe of discourse

Seven kinds. Each is a class of the vocabulary and a published table.

| Kind | Is | Standard it follows | Today |
|---|---|---|---|
| `site` | a mine, prospect or mineral occurrence; a group of mines is a site of kind group | INSPIRE MineralOccurrence, Mine; EarthResourceML | `site` |
| `working` | one physical feature of mining: shaft, adit, pit, dump, opening | INSPIRE MiningFeatureOccurrence | made and dropped (finding 1) |
| `document` | a report, plan, map, article or image set, with its files | INSPIRE DocumentCitation; CSL-JSON for the citation | `document`, built by a producer of its own |
| `place` | a named area or point that is not a mine: town, region, country, mining field, map sheet, basin | none; `place_kind` terms | made and dropped |
| `party` | a person or body with a role | INSPIRE RelatedParty | in `catalog/model/kinds.yaml`, not built |
| `tenure` | a title to mine or explore | referenced by INSPIRE | as above |
| `event` | something dated that happened or was measured at a site: production, a resource estimate, exploration, a find | INSPIRE MiningActivity, OreMeasure | `activity` and `measure`, not built |

- **Folded:** `activity` and `measure` become `event`, told apart by `event_type`. Both are "at a site, at a time, an
  amount of a commodity". Unsure: section 16.
- **Not kinds:** a *term* (commodity, status, type: a value from a vocabulary); a *file* (bytes, known by SHA-256: a
  value of type `blob`); a *piece* of a file (a page, a passage, a figure: section 8).
- **Identity.** A thing is known by its records. A **record** is one publisher's row about one thing:
  `urn:minetl:<kind>:<key space>/<key>`, the URN of `IDENTIFIERS.md` without an edition. The *key space* is the
  publisher's numbering, declared in the mapping; two tables that share a numbering (the two MINOCC distributions)
  give the same record id, so their statements meet with no matching at all (D163).
- **Relations** are properties whose value is another record: `site` of a working, `about` of a document, `within` of a
  place, `holder` of a tenure, `same` between two records. Each is declared with its target kind, whether it is many
  and whether it is required. A stored relation is a `link` row.
- **Out of scope:** geology beyond a term; rasters and imagery as pixels (source layer, by reference); any judgement of
  access or safety (private, never in these tables); scenes, posters, pages and slugs (consumers); who may spend
  (rules, section 9, and the inference change).

## 3. Vocabulary

**One file, `catalog/ontology/minetl.yaml`, in LinkML**, with one included file for each large enumeration. It
replaces `catalog/ontology/attributes.yaml`, `catalog/model/attributes.yaml`, `catalog/model/kinds.yaml`, the 32
vocabulary files in their own format, and the lists in `registry/sites.py`.

| Need | LinkML's own way (verified in its documentation unless marked) |
|---|---|
| kinds, properties, relations | classes, slots, slots whose `range` is a class |
| type, required, many | `range`, `required`, `multivalued` |
| unit | `unit: {ucum_code: m}` |
| range of values | `minimum_value`, `maximum_value`, `pattern` |
| terms | `enums` with `permissible_values`, each with `description`, `title`, `aliases` (other labels, any language), `is_a` (a broader term), `meaning` (an outside concept) |
| the same idea elsewhere | `exact_mappings`, `close_mappings`, `broad_mappings` to INSPIRE, EarthResourceML, CGI, QUDT |
| which value wins; a computed property; a term that judges | `annotations`: `choose`, `from` with `sql`, `judgement: true`. Our three additions, in the standard's own place for additions |
| columns, JSON Schema, types for consumers | its generators: JSON Schema, Pydantic, TypeScript, GraphQL, documentation |

- **Read at run time** by `linkml-runtime`'s `SchemaView` (unconfirmed: its weight and speed on our file; experiment E4).
  Generators run in the build, not in a run.
- **Names in code.** `contracts` gets its enums and column names from the generated module, so an attribute name is
  never a bare string (row 12).
- **How it changes.** A commit to the file, or an accepted addition (section 5). No migration: the tables are rebuilt
  from stored tables and replaced (D174). A term is never renamed; a new term is added and the old one mapped to it.
- **How a version is read.** Each published commit holds `ontology/minetl.yaml` as built, `schemas/*.json`, and the
  tables `catalog_property` and `term`. `manifest.json` gains `ontology_hash`. A consumer pins a commit and has the
  vocabulary of exactly that data; two commits are compared with one `EXCEPT` query over `term` and `mapping`. There is
  no version number to keep in step (owner, 22 December 16:53: "dead simple versionng system").

`origin` gains one value, **`curated`**: said by a named person, with a reason. Errata need it today (a replaced value
is none of `source`, `derived`, `inferred`), and hand-written mapping rows use it. `missing` gains **`unknown`**: the
publisher says that it is not known (D77).

## 4. Mapping

A mapping is rows. A row says: this column of this table is that property (or part of it), with the facts needed to
read it. A code row says: this value of this column is that term.

| Fact on a row | For | Example |
|---|---|---|
| `is` | the property, or `position.lat`, or a relation | `depth_m` |
| `unit` | the column's unit, UCUM | `[ft_i]` |
| `nothing` | values that mean no value | `["", "0", "Neuveden"]` |
| `split` | a list in one cell | `";"` |
| `when` | a condition, a DuckDB SQL predicate over the row | `druh_dila IN ('Jáma','Vrt')` |
| `value` | a DuckDB SQL expression in place of the bare column | `-y_sour` |
| `read` | a named reader in code, for free text | `dimensions` |
| `aside` | set aside, with the reason | `the server's own row number` |
| `confidence` | how sure, default 1.0 for a person's row | `0.8` |

**A row is a query.** Each row becomes one `SELECT` of a fixed shape over the stored table, with the errata of that
table laid over it; the rows of a table are joined with `UNION ALL BY NAME`. DuckDB runs it. Codes are joined as data.
Our code only writes the query text. Tried on the real table of `au_qld_minocc` (21,380 records): five rows gave
`name` 21,380, `status` 21,378 (all with a term), `position` 21,380, `commodity` 31,770, `description` 1,206, the
counts of today's `statement` file but one description; 0.23 s.

```python
def select_of(row: MappingRow, table: TableInfo) -> str:
    """The query of one mapping row: record key, property, the value in its type, the publisher's own text, the row's id."""

def map_table(table: StoredTable, rows: Sequence[MappingRow], codes: Sequence[CodeRow],
              errata: Sequence[Erratum], properties: Mapping[str, Property]) -> Statements:
    # 1. overlay = table with each fitting erratum applied (ADR 0010); a stale one is reported, not used
    # 2. sql = " UNION ALL BY NAME ".join(select_of(r, table) for r in rows if r.is_)
    # 3. statements = duckdb(sql) joined to codes on (column, said); convert units; hold to the property's range
    # 4. every column of the table has a row, or the load fails naming it (coverage is total by construction)
```

### Three forms, on two real sources

`au_qld_minocc` (Queensland, English, sites, 31 columns) and `cz_cgs_dulni_dila` (Czech, workings, 27 columns, one
column that is a depth or a length by the kind of working).

**Rows** (proposed).

```yaml
au_qld_minocc:
  data:
    is: site
    key: site_no
    columns:
      occur_name: name
      mine_status: [status, site_kind]
      exposure_type: working_type
      all_commodities: {is: commodity, split: ";"}
      main_commodity_code: primary_commodity
      geometry_wkb: position
      loc_accuracy: position.accuracy_m
      work_extent_comments: description
      work_extent: {read: dimensions}
      objectid: {aside: the server's own row number}
cz_cgs_dulni_dila:
  data:
    is: working
    key: id_dd
    lang: cs
    columns:
      nazev_dila: name
      druh_dila: working_type
      kategorie_dila: [legal_category, working_status]
      hloubka_delka_dila:
        - {is: depth_m, when: "druh_dila IN ('Jáma','Šachtice','Komín','Vrt')"}
        - {is: length_m, when: "druh_dila IN ('Štola','Úpadnice')"}
      surovina: commodity
      z_sour: {is: elevation_m, nothing: [0]}
      geometry_wkb: position
```

**SQL**, one file a table.

```sql
-- au_qld_minocc/data.sql
SELECT site_no AS key,
       occur_name AS name,
       term('site_status', 'mine_status', mine_status) AS status,
       term('site_kind', 'mine_status', mine_status) AS site_kind,
       exposure_type AS working_type,
       terms('commodity', 'commodity_code', string_split(all_commodities, ';')) AS commodity,
       term('commodity', 'commodity_code', main_commodity_code) AS primary_commodity,
       geometry_wkb AS position, loc_accuracy AS position_accuracy_m,
       work_extent_comments AS description,
       dimensions(work_extent) AS dimensions
FROM data;
-- cz_cgs_dulni_dila/data.sql
SELECT id_dd AS key, nazev_dila AS name,
       term('working_type', 'druh_dila', druh_dila) AS working_type,
       term('legal_category', 'kategorie_dila', kategorie_dila) AS legal_category,
       term('working_status', 'kategorie_dila', kategorie_dila) AS working_status,
       CASE WHEN druh_dila IN ('Jáma','Šachtice','Komín','Vrt') THEN hloubka_delka_dila END AS depth_m,
       CASE WHEN druh_dila IN ('Štola','Úpadnice') THEN hloubka_delka_dila END AS length_m,
       terms('commodity', 'surovina', [surovina]) AS commodity,
       nullif(z_sour, 0) AS elevation_m, geometry_wkb AS position
FROM data;
```

**Python**, a function in a CocoIndex component.

```python
@mapping("au_qld_minocc", "data", kind=SITE, key="site_no")
def minocc(row: Row, say: Say) -> None:
    say(NAME, row["occur_name"], column="occur_name")
    say(STATUS, term(SITE_STATUS, MINE_STATUS, row["mine_status"]), column="mine_status")
    say(SITE_KIND, term(SITE_KIND_VOCAB, MINE_STATUS, row["mine_status"]), column="mine_status")
    say(WORKING_TYPE, row["exposure_type"], column="exposure_type")
    for code in (row["all_commodities"] or "").split(";"):
        say(COMMODITY, term(COMMODITY_VOCAB, COMMODITY_CODE, code), column="all_commodities")
    say(POSITION, point(row["geometry_wkb"], accuracy_m=row["loc_accuracy"]), column="geometry_wkb")
    say(DESCRIPTION, row["work_extent_comments"], column="work_extent_comments")
    for prop, value in dimensions(row["work_extent"]).items():
        say(prop, value, column="work_extent", origin=DERIVED)

@mapping("cz_cgs_dulni_dila", "data", kind=WORKING, key="id_dd", lang="cs")
def dulni_dila(row: Row, say: Say) -> None:
    say(NAME, row["nazev_dila"], column="nazev_dila")
    say(WORKING_TYPE, term(WORKING_TYPE_VOCAB, DRUH_DILA, row["druh_dila"]), column="druh_dila")
    if row["druh_dila"] in VERTICAL:
        say(DEPTH_M, row["hloubka_delka_dila"], column="hloubka_delka_dila")
    elif row["druh_dila"] in HORIZONTAL:
        say(LENGTH_M, row["hloubka_delka_dila"], column="hloubka_delka_dila")
    ...
```

| Measured on the text above | Rows | SQL | Python |
|---|---|---|---|
| lines for the two sources | 27 | 22 | about 30 |
| who executes | DuckDB, from generated text | DuckDB | Python, a row at a time |
| checked before it runs | the row's shape; column exists; property exists; unit known; `when` and `value` parse and bind | parses and binds; nothing about properties or units | types, if written with care |
| what it says it left out | every column has a row or the load fails | the columns the query names, from DuckDB's parser (`json_serialize_sql`; tried: 4 of 31 found, 27 listed as left out). So the review's point holds: SQL *can* say it | only by watching which keys a function reads, at run time |
| which column a value came from | the row | lineage worked out from the query; lost through a function such as `dimensions` | whatever the author passes |
| the publisher's own text beside the value | always | a second column for each, by hand | by hand |
| a confidence and a reason for each line | yes | a comment | a comment |
| one line proposed, accepted or corrected alone | yes: a row | no: the file is the unit | no |
| a change without a release | a rule's or a model's row: yes. A person's row: a merge, like a catalogue entry | a merge | a merge and a deploy of code |
| shown on a card | the rows | the text | the code |
| our own code | the writer of the query, about 200 lines, and readers such as `dimensions` | `term`, `terms`, the readers | `say`, `term`, the readers, the wiring |
| replaces | `sources/harmonise.py`, `statements.py`, `crosswalk.py`: about 1,100 of the 1,630 lines | the same | the same |

**Recommended: rows.** The owner asked for mapping that is proposed and applied by itself, and for cards that show the
mapping. Only a row can be proposed, trusted, corrected and shown one at a time. SQL stays where it is strongest: as the
language of `when`, `value`, a rule's `scope` and a computed property, and as what runs.

**This is our own part, and the owner's to agree (question 1).** The framework's way is a plain function (the Python
form); the way we proposed on 22 December was a SQL view a source. linkml-map, LinkML's own mapping language, was
looked at and set aside: its model is not stable and its SQL backend is a stub.

**Where a person's rows live.** In `catalog/mappings/<source>.yaml`, as today, merged like a catalogue entry: a
column's meaning changes seldom and deserves a second pair of eyes. What must not wait for a merge does not: a rule's or
a model's rows are data (section 5), and a single record is an erratum. This answers the review's B1 on "every rule
kept in YAML". The loader refuses a key it does not know (row 31).

**Published** as the table `mapping`, in SSSOM's columns: `subject_id` (`<source>:<table>.<column>`, with `=<code>`
for a code row), `predicate_id`, `object_id` (the property or term, or `sssom:NoTermFound`), `mapping_justification`,
`confidence`, `author_id`, `mapping_tool`, `comment`, and our facts as declared extension columns. The 49 crosswalk
files are already SSSOM and stay.

## 5. Adaptation: mappings and vocabulary that grow by themselves

The owner, 28 December: the automated versioning and adaptation should "just work" through a model. So a model is the
normal way, not a last resort, and no list waits for a person.

**It is the same loop as every other gap.** A column with no meaning is a missing cell of `mapping`. A rule
(section 9) says which producers may fill it and for how much. Nothing new is built for it.

```python
def gaps(tables: Sequence[TableInfo], mapping: Mapping) -> list[Gap]:
    """Columns with no row, codes with no term, a column whose type or values changed. Worked out each run."""

def propose(gap: Gap, profile: ColumnProfile, vocabulary: SchemaView, known: Mapping) -> list[MappingRow]:
    """Each proposer gives rows with its justification and confidence; none is used yet."""

def trial(candidate: MappingRow, table: StoredTable, built: Published, golden: Golden) -> Verdict:
    """Build the table's statements with the candidate, to one side, and compare."""
```

| Proposer, in order | Uses | SSSOM justification | Costs |
|---|---|---|---|
| publisher's description | the alias, domain and unit that the service states (asked of `table-identity`) | `semapv:LexicalMatching` | nothing |
| standard schema | a column named as a property's `exact_mappings` says (an INSPIRE or EarthResourceML service) | `semapv:LogicalReasoning` | nothing |
| same column elsewhere | the mapping of other tables of the same publisher and connector | `semapv:BackgroundKnowledgeBasedMatching` | nothing |
| values | the share of a column's values that are terms or known codes; a number's range and unit words | `semapv:InstanceBasedMatching` | nothing |
| a model | the column's description, type, fill, a sample of values, the candidates of the rules, the vocabulary | `semapv:SemanticSimilarityThresholdMatching`, with the call's id | money, under a rule's limit |

(The `semapv` names are from memory of its vocabulary and are to be checked when the proposers are built.)

**The trial decides, not the proposer.** A candidate is applied when all of these hold:

1. its type fits the property; its unit is known; at least 98% of the filled values parse and lie in the property's range;
2. for a code row, the term exists and is not marked `judgement`;
3. every golden record (section 11) still gives its expected statements;
4. **no site id moves and no shown value changes.** A new row may fill gaps and add to what is said; if it would change
   a value that is shown today for more than 1 site in 1,000 of the source, or contradict a `source` value on more than
   1 in 20 of the sites where both speak, it fails. `name`, `position` and keys feed matching, so for them a model's
   row is never applied without the next point as well as a rule's agreement;
5. **a second look agrees:** another proposer, or the model asked again with another sample and no sight of the first
   answer, names the same property;
6. the proposer's measured precision is above the bar. Each run, every proposer is scored against the curated mappings
   with one source left out. **Measured today:** the name rule alone proposed 168 of 358 curated columns and was right
   for 98 (precision 0.58, recall 0.27; a crude score, by exact meaning); and of 9,497 columns of sources with no
   mapping, 1,560 carry a name some mapping knows. So names alone are far below any bar, and the loop cannot rest on them.

| What a model may do | Applied by itself | A person |
|---|---|---|
| give a column a meaning; give a code a term | yes, after the trial | may correct it after |
| add a term, or another label for a term | yes: only values that had no term are touched | may correct it after |
| add a property | yes, for a kind that exists, with a type, unit and range that the trial holds the column to | may correct it after |
| change or remove a term or property; change `choose`; add a kind | **no** | writes it; the trial shows what it would change |
| a term marked `judgement` (rehabilitated, remediated, accessible) | **no** | writes the code row |
| spend beyond a rule's limit | **no** | the owner |

**Where the rows live, and how nothing is paid twice.** A model's call is recorded as the inference design records
every call: what was shown, the whole reply, the model, the cost, in `inference_call`; its key is the hash of the
question and of exactly what was shown. A `mapping` row of origin `inferred` names that call. A rebuild reads the
records and calls nothing. So the applied mapping is a pure function of four things: the person's rows in the
repository, the rules, the recorded answers in the lake, and the trial. It is repeatable, and it survives the loss of
the engine's state. The question is `of: column`, one more kind of evidence in that design (its departure C6 named
model-made mapping rules as a change of their own; this is it).

**How a bad change is limited.**

- Additions only, and the trial's point 4: a wrong row can only fill a gap wrongly; it cannot change what was right.
- The trial is run again on every build. A row that no longer passes (the publisher changed the column) drops out by
  itself, and the column is listed as not understood.
- Every statement names its mapping row, so the reach of one row is one query, and its statements are marked `inferred`.
- At most 50 new terms and 5 new properties a run; beyond that the rest wait for the next run, and the run row says so.
- **Rollback is a row.** A correction that names the column (an erratum with no `key`: section 7) outranks the model's
  row on the next run, with no release. Rolling everything back is reading the previous commit.

**How it learns.** A corrected row becomes (1) a golden record, so the same mistake fails the trial; (2) an example
shown with later questions about the same publisher or a like column (the inference design's *lessons*); and (3) a
miss in that proposer's measured precision, which lowers what it may apply. Periodically `ontology adopt` writes the
accepted additions into the repository's files; nothing depends on it (errata have the same state, `adopted`).

**With no model at hand** the recorded answers still apply, the rules still propose, and new columns wait as not
understood. No money is spent without a rule that the owner has approved.

**Estimate, for the owner to approve (question 2). Nothing is spent now.**

| Assumption | Value | From |
|---|---|---|
| tables, columns | 833 tables, 16,900 columns for 589 sources | measured: 522 tables and 10,568 columns in 369 stored sources |
| columns that hold codes and need terms | 3 a table | a guess from the 38 mappings (49 crosswalks) |
| one question | a table's columns together; or one coded column's values | |
| tokens | 12,000 in (8,000 of it the vocabulary, the same each time) and 4,000 out for a table; 10,000 and 2,000 for codes | a guess; to be measured on 10 tables first |
| looks | two: the first by `claude-sonnet-5-6`, the second by `claude-haiku-5-5` | the model routing in `openspec/config.yaml` |
| prices, US dollars a million tokens | Sonnet 5.6: 2 in, 10 out; Haiku 5.5: 0.10 in, 0.50 out; a cached read about a tenth | the `claude-api` skill's table, cached 10 December 2026 |

About **6,700 calls** and **115 to 160 US dollars** once (the lower figure if the vocabulary is read from the cache
each time). With Haiku 5.5 for both looks: about 15 dollars. Which model is needed is itself measured first, on the 38
curated mappings with one left out, for about 3 dollars. Direct calls, as the inference design chose (C4); the batch
interface would halve it. After the first pass, only new and changed columns are asked: a few dollars a month.

## 6. Matching

**Our own rules decide which records are one thing** (findings, decision 3; to be recorded as an ADR). CocoIndex's
`resolve_entities` takes names only (verified in its documentation and source: review F4). Splink gives probabilities;
it may be tried as one more proposer of pairs and never decides.

Every candidate is a `link` row: `from_id`, `relation`, `to_id`, `method`, `confidence`, `origin`, `evidence`, `used`,
`unused_reason`. For `same`:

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
    """Pairs in the order (method, confidence descending, ids). A pair is used unless it would put two records of one
    key space into one thing, or an `unlink` forbids it; then it is kept with the reason. Union-find over the used pairs."""
```

- The order is total, so the result does not depend on the order of work. Each refusal is a row. Disagreement is data.
- **Names.** The name key is the name in Unicode NFKC, case-folded, letters and digits of any script kept, the words in
  `name_noise` for the mapping's language left out. Tried on the Czech table: all 30,966 names keep a key (the fault of
  finding 3 was in our own 26 letters, not in the idea). Names are compared in their own script; no transliteration
  until a source needs it.
- **Ids.** A thing's `id` is the id of its **first record**: the member whose mapping has the highest default
  confidence, then the least record id. `member` (`record_id`, `id`, `method`, `link_id`) says where every record is
  today. A reader who keeps any record id finds the thing after any merge or split. Nothing reads the last build, and
  there is no alias table (D174; D118 is superseded and is marked so).
- **At the cutover** every site id changes form, from `AMA-…` to a record's URN: 142,061 today. No table leads from the
  old to the new. `member` leads from each record to its site, and the old `site_uid` is the record's key space and key.
- **Measured** on golden pairs (same, and not the same), with precision and recall for each method published in `check`.
  A method's confidence is its measured precision, not a figure written by hand.
- **Other relations** are resolved the same way: a working's `site`, a document's `about`. A reference that finds no
  record stays a link with an empty `to_id` and a reason, never dropped (row 21). Required relations are checked.

## 7. Values

`statement` (partition: the source): `id`, `record_id`, `kind`, `property`, `of_term`, the value in the column of its
type (`text`, `number` with `unit` and `qualifier`, `term`, `geometry_wkb`, `ref_id`, `starts`, `ends`), `said` (the
publisher's own text), `confidence`, `mapping_id`, `evidence` (table, key and column; or file, page, box and quote),
`erratum_id`, and the common columns. The statement's id is the hash of record, property, column and the value's place
in a list; not of a position in a file (row 19: `source_row` goes).

**Confidence** is the product of the mapping row's, the code row's and the reader's. **Origin** is `source` for a
mapped column, `derived` for a reader's or a computed value, `inferred` for a model's, `curated` for an erratum's.

**The choice is one `ORDER BY`**, generated from the vocabulary:

```sql
SELECT * FROM said                       -- statements joined to member
QUALIFY row_number() OVER (PARTITION BY id, property ORDER BY
    origin_rank,                          -- curated, source, derived, inferred
    choose_key,                           -- largest: -number; smallest: number; else 0
    confidence DESC, as_at DESC, statement_id) = 1
```

- `choose` on the property: nothing (the order alone), `largest`, `smallest`, or `every` (a list: all distinct values).
  It replaces `survivorship` and the one priority a source (row 20). A source that compiles others is given a lower
  default confidence in its mapping, which is what the old priority meant.
- **A computed property** names its inputs and a SQL expression (`from: [length_m, width_m]`). It is worked out after
  the choice, in the same step, so it is made again whenever an input changes (row 49).
- `cell` (partition: the area): `id`, `property`, `statement_id`, `origin`, `confidence`, `said_count`, `value_count`.
  More than one value is a disagreement; `site_conflict` is the view `value_count > 1`. Provenance no longer crowds the
  table of sites (row 42).
- **Each kind's table** has `id`, one column for each property, `<property>_missing` where it can be missing, `country`,
  `region`, and the common columns. Every property of the vocabulary has a column in its kind's table or is a relation
  with a link; none exists only in `statement` (row 15).

| `missing` | Means |
|---|---|
| `unknown` | the publisher says that it is not known (new) |
| `not_asked` | a producer could fill it and no rule asks |
| `pending`, `error` | a rule asks: not done yet, or the attempt failed |
| `invalid` | it was stated and failed a check; the statement is kept and marked |
| `not_fillable` | no source says and no producer could |

**Errata** (ADR 0010 stands). `replace` and `clear` are laid over the table before it is mapped, so the corrected
statement has origin `curated`, the erratum's id, and the publisher's value in `said`. `exclude` keeps the record's
statements and leaves it out of `member`, with the reason. `link` and `unlink` are `link` rows. **New: an erratum with
no `key` is about the column**: `replace` gives its meaning, `clear` sets it aside. That is how a wrong mapping row is
corrected without a release (section 5). `erratum_use` reports each use. Two errata on one cell hold that table's
partition, not all sites.

## 8. Documents and files

The owner, 28 December: blob sources and stores, "i.e. documents etc", are to be covered. They are the same model.

| | Source layer | Unify |
|---|---|---|
| **The bytes** | stored once under their SHA-256, or only pointed to (`storage: keep`, `reference`, `never`, as built) | never copied; named by SHA-256 |
| **The publisher's record** | a table like any other (`document_files`, a collection's listing) | mapped by rows to a `document`: title, author, date, type, licence, the publisher's id, `file` |
| **Pieces** | | what a producer cuts from a file: `piece` |
| **What is read out** | | `statement` and `link` rows, with file, page and box |

- **`blob`** (source layer, new as a table; asked of the source layer): one row for each file known: `sha256`,
  `media_type`, `byte_count`, `source`, `url`, `storage`, and for a file not kept, the marker the listing gave. It is
  what `PLAN.md` 2a calls the blob table and the owner asked for on 22 December ("a table with <source, content
  address>"). A raster or an elevation file is a row here and nothing more in this layer.
- **`document`** is a thing. Its record is mapped like a site's. Its `file` property has the type `blob`; a document
  may have several. Two portals that hold the same file give two records and one SHA-256.
- **`piece`** (partition: the collection): `id` (`<sha256>/p<page>/<kind><ordinal>`), `sha256`, `page`, `box`, `span`,
  `kind` (`page`, `passage`, `table`, `figure`), `text` or `content_sha256` (a crop, held as a row with a bytes
  column, not as a file), `content_type` (`text/markdown` for a passage), `token_count`, and the common columns with the
  producer and its version. A piece belongs to the **file**, so a file held by two reports is read once. `chunk` as
  built is `piece` of kind `passage`; `document.text` becomes the passages in order; the planned `page`, `block`,
  `table` and `figure` of `s6-document-layout` are kinds of it.
- **Readers, cheapest first** (ADR 0006 stands): the publisher's own text; the text inside a PDF; OCR for the pages
  that fail the usability test; a layout parser for the pages a rule selects. Each is a producer behind the one port,
  and each writes pieces of the same shape.
- **A document's things are records.** What a document says about "No. 2 shaft" is said by a record whose key space is
  the document and whose key is the label: `urn:minetl:working:<document>/<label>`. Its statements carry
  `evidence: {sha256, page, box, quote}` (a W3C Web Annotation selector). Matching (section 6) joins that record to a
  known working or site by the document's links, the name and any position; if it cannot, the record stays, attached
  to its document only. **So a depth read on page 12 is a statement like any other**, and `site.depth_m` chooses among
  it and the register's by the same order, where a publisher's table comes first. The inference design's `answer` is
  what a call said; each answer that passes its checks is one such statement.
- **Links to sites**: `site_document` as built (`stated`, `tenement_name`, name inside the stated extent, `tenement`,
  `name`) becomes `link` rows of relation `about`, with the same methods, scores and evidence, and `link_level`
  (D160). `document_extent` becomes the property `extent` of a document.
- **Which files are fetched and read** is chosen by rules (section 9): fetching by the source entry's `select` as
  built; reading by a rule whose `fields` are `document.text` or a question. The owner's example, the reports of the 25
  deepest sites, is one rule.
- **Search.** A reader narrows by place first (`extent`, the `about` links), then by words: `piece` holds `text` and
  `token_count`, and DuckDB's full-text search builds its index from the table (unconfirmed at our size: E6). Search by
  meaning needs a vector for each passage: `piece_vector` (`piece_id`, `model`, `vector`), filled under a rule by a
  local model at no cost in money. It is not in the first milestones (the inference design's C1).

**Layout in the lake.** Hugging Face advises under 100,000 files a dataset and at most 10,000 entries a folder
(`PLAN.md`, lines 225 to 240), and a commit of ours is under 100 files and 3 GB.

| What | Where | Why |
|---|---|---|
| a file of 8 MiB or more that is kept | `raw/<source>/<aa>/<sha256>.<ext>`, as built | 256 folders of at most 10,000 |
| a smaller file that is kept | a row of a pack, `raw/<source>/<snapshot>-<n>.parquet`, as built | a million small files are a few hundred packs |
| a file not kept | a row of `blob` with its `url` | the publisher's copy is the copy |
| pieces, crops, vectors | rows of tables, bytes in a column | no file for each |
| a rendered file a page links to | `blobs/<aa>/<sha256>.<ext>` in the facets dataset, add only | few, and chosen by a rule |

A folder and S3 use the same paths under `storage-destinations`' `objects/<sha256>`; nothing here is particular to a
destination. **What does not fit:** all the files of one report portal are about 2.4 TB in 107,791 reports. They are
not kept whole. They are pointed to, and a rule selects what is fetched; paid storage is the owner's (question 4).

## 9. Rules

Agreed on 22 December and written in `docs/guide/policies.md`: a rule has `trigger`, `scope`, `fields`, `mode`, `limit`;
reading never starts a fill; every gap says why; a fill is safe to repeat; a source's own limits come first.

```yaml
deep_site_reports:
  scope: "site_id IN (SELECT id FROM site ORDER BY depth_m DESC LIMIT 25)"
  fields: [document.text, working.depth_m]
  mode: background          # upfront | background | request
  limit: {usd: 5, by: month, requests: 2000}
```

- **`fields`** are properties, or pieces, or a question of the inference design. Each is made by a **producer** that
  declares what it gives, what it reads and what it costs (`cpu`, `net`, `metered`). A mapping names, for a column of
  free text, the readers allowed (the owner's "polyfills", declared by the source: row 23).
- **Free producers need no rule.** Whatever costs only our CPU (a reader of text, a computed property, a region from a
  boundary) runs for every record, upfront: "procedural for every record first". A rule is for what is metered or slow.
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

- **Reading never starts a fill.** A reader reads files. Nothing on the reading side can write; a request is a row in
  a list, and only a rule that names the list, with a limit, acts on it.
- **Mapping and vocabulary gaps are filled by this loop** (section 5), with `mapping` as the table.
- **One grammar.** The inference design's rule (`question`, `where`, `priority`, `limit`, `refresh`) is this rule, with
  `fields` a question and `where` the scope. One file, `catalog/rules.yaml`.
- **Departure, the owner's to agree (question 3): no `trigger`.** A reconciler looks at every rule on every run, so a
  trigger decides nothing; and a trigger that fires once is exactly what loses work when a run dies.

## 10. Execution

CocoIndex runs every step. What is claimed of it is marked.

| Step | Component | Reads | Writes |
|---|---|---|---|
| map | one for each source table, or each bounded part of a large one (by key hash) | the table's content hash, its mapping and code rows, the properties they name, its errata | `statement/<source>`, the table's stated links |
| bucket | one for each source | its statements, `member` | staging: its statements by area |
| pairs | one for each area (country, then a coarse H3 cell with a margin) | record positions and name keys | `link` rows of that area |
| join | one, over all pairs (`use_mount`: its result is awaited) | every `link` of relation `same` | `member` |
| choose | one for each area | that area's staged statements | `cell`, the kinds' tables |
| check | one | all of it | `check` |

- **Grain.** A table or a bounded part, never a row (review B3, F2, F3: measured, about 3 minutes and 3 GB for 2.5
  million rows by part, against about an hour and 16 GB by row). Rows are compared inside a part; a part whose file is
  unchanged has the same content hash, so everything below it is a memo hit and stops.
- **What a step depends on is its arguments** (verified: CocoIndex memoises on arguments, the function's code, and
  context values marked `detect_change`). The map step is given only the rows and terms it reads, so one changed
  crosswalk redoes the tables that use it (finding 5), and one changed mapping row its own table.
- **The pattern is the framework's own** (verified in its two knowledge-graph examples): per-item work, then one step
  that resolves across items and is awaited, then the writing of what depends on it.
- **Targets** are whole files through the built-in file target (review F1). `runner/compact.py` is deleted: with one
  component a file it has nothing to merge. Publishing, and skipping what is unchanged, stay the store's.
- **Atomic.** A run publishes all changed files of the layer in one commit, or none (ADR 0004). A killed run leaves the
  lake as it was; the engine's state is a cache, and without it everything is rebuilt from the stored tables.
- **Isolation.** A table that fails keeps its last statements, and the run says so. An area that fails keeps its last
  rows. Only the join is shared; it works on ids alone.
- **Scale**, for 589 sources, 10 million sites, a billion statements:

| Step | At that size | Basis |
|---|---|---|
| map | DuckDB, a part at a time; a billion statements are about 1,000 parts | 21,380 records in 0.23 s, measured; parts of a million rows are an assumption (E2) |
| join | 10 million records and 6 million pairs: 2.9 s, 430 MB | measured, synthetic, with SciPy; the ordered form with refusals is slower (E3) |
| choose | one area in memory; an area is bounded by its cell | not measured (E2) |
| files | `statement` by source and part; `cell` and the kinds by area, sorted by a fine H3 cell with a box column (row 38) | as `PLAN.md` promised and never built |

No file is written for a source that says nothing (row 39). Everything is stored; `site_conflict` and a few joins are
views published as SQL, each with its reason (rows 39, 53).

## 11. Quality, and parity

- **Golden records.** For every mapping, one pinned real record and the statements it must give; run in seconds with no
  network (row 46). A proposal that breaks one fails its trial.
- **Golden pairs.** Records that are, and are not, one site, from the frozen edition's members and from errata.
- **Checks on every build**, each a row of `check`: every term is in its vocabulary; provenance is complete; statement
  ids are unique; no statement lacks a record; every join is recorded; disagreements are kept; required relations have
  a target; every column of every table has a mapping row. Ported from the 12 of `checks/harmonise.py`, without
  `retirement-aliased` and `no-legacy-flag`. The guard on lost ids becomes a guard on lost *records*: more than a set
  share of a source's records gone holds that source.
- **Measures, published:** coverage of each source (columns with a meaning, set aside, not understood); the share of
  each origin for each property (the fill rates of D125); precision and recall of each proposer and each matching
  method; the rate of disagreement.
- **Parity** (`PARITY.md`). The frozen edition is compared once more, as the test of the new layer: the same sites by
  membership, the same shown values, and a written list of every wanted difference (ids' form; `choose` where the
  vocabulary and the old priority differ; names outside a to z). Workings, places and links (O8, O9, O27), the checks
  (P3 to P6) and the vocabularies (H1) are covered by milestones 2 to 4. Nothing is deployed and nothing is cut over
  by this change.
- **Abroad.** `cz_cgs_dulni_dila` is one of the first two sources mapped (milestone 2), so the design is proven on a
  source that is not Australian and not in English before it is called done (row 16).
- **Safety.** Terms that judge access or safety are marked in the vocabulary and no rule or model may give one; cards
  and the guide state a recorded status in the publisher's word, and never that a mine is open, safe or accessible.

## 12. The framework's way, and what is ours

| Part | Framework or standard way | Ours | Owner |
|---|---|---|---|
| vocabulary | LinkML, with SKOS-style labels and mappings, UCUM units | three annotations | no: it is the standard's extension point |
| code mappings | SSSOM | none | no |
| column mappings | SSSOM's columns for publishing; a plain function in CocoIndex | rows and the writer of their query | **question 1** |
| running a mapping | DuckDB SQL | readers of free text, as plain functions | no |
| units | UCUM codes; conversion by a library (`pint` with a UCUM registry: unconfirmed, E5) | none intended; today `core/measure.py`, 91 lines | no |
| provenance | PROV-O terms behind short column names; W3C Web Annotation selectors for page and box | none | no |
| incremental work, memo, deletion, isolation | CocoIndex | none | no |
| matching | none fits (`resolve_entities`: names only; Splink: probabilities) | the rules and the ordered join | architect, by ADR (findings, decision 3) |
| the choice of a value | SQL `ORDER BY` | the order itself | no |
| errata | ADR 0010 | as accepted there | accepted |
| the reconciler | CocoIndex converges declared outputs; a rule's limit has no counterpart | one query and one loop, as the inference design's accepted bespoke part | accepted (D180) for inference; the same code |
| model calls | the inference design: a recorded call, a quote checked by code | one more evidence kind, `column` | accepted there; **question 2** for the money |
| publishing | the store's commit; DCAT and Croissant on the cards | none | no |

## 13. Kept, replaced, deleted

| Today | Becomes |
|---|---|
| 38 mappings in format 2, 1,996 lines | the same facts as rows, converted once by a script and checked by the golden records |
| 49 SSSOM crosswalks | kept as they are |
| 32 vocabulary files, two attribute lists, `kinds.yaml`, the lists in `registry/sites.py` | one LinkML file with includes |
| `sources/{harmonise,statements,features,crosswalk}.py`, about 1,630 lines | the query writer and the readers; the old files are deleted at the cutover, and the new layer imports none of them (row 45) |
| `registry/sites.py`, 687 lines | pairs, join, choose: SQL and one function |
| `producers/{statement,site}.py`, the hand wiring in `runner/run.py` | declared producers, base ones included (row 10); each names what it reads, and the order follows (row 34) |
| `runner/compact.py`, staging between a mapping and its file | deleted; staging remains only for statements by area |
| `site_alias` (49,813 rows), `site_conflict` as a table | deleted; `member`, and a view of `cell` |
| `site_member`, `site_document`, `document_extent`, `chunk` | `member`, `link`, a property, `piece` |
| `runner/errata.py` | kept; applied in `map_table` |

Moving parts between a stored table and a published site, before: interpreter, statements file, staging, compaction,
registry, two memo systems, alias carry-forward. After: map, pairs, join, choose.

## 14. Needed from `table-identity`

1. **The key column** of each table, in the file's metadata (`minetl.key_column`), and for a table with none, a column
   holding the hash of the row, so that a record's id is the same until the row changes. The mapping's `key` may name
   another column; without either, the load fails.
2. **A row hash for each row**, as a column of ours, so that a part's hash is read from one column.
3. **The CRS**, in the metadata, refused when it does not fit the data. A mapping then never states a CRS.
4. **Types that do not drift:** a held table when a column's type changes, as for a missing column.
5. **The publisher's description of each column** as rows: name, type, alias, description, unit, and the coded values
   with their labels. It is the first evidence of the proposers, and it is thrown away today.
6. **The `blob` table** (section 8).
7. Not needed: which page a row came from; when a row was first seen. A table is taken as of its `fetched_at`.

## 15. Answers of 21 to 23 December that were overtaken, and are not revived

| Then | Overtaken by | Here |
|---|---|---|
| numbered migrations, version folders, tombstones with `superseded_by`, an old-id table, aliases | D174 | none |
| a read that starts a fill; `inline`; a page view that sends a claim; polling a cell | 22 Dec 16:01 and 17:22; the policies page | a reader reads; a request is a row |
| a queue of fills, leases for each cell, a service holding claims (D1, Turso, a Worker) | 22 Dec 16:03; `openspec/config.yaml` | a reconciler; attempts as a table |
| a component for each record | review B3 | a table or a part |
| six kinds of provenance; five or more cell states; an availability axis | the inference design's C2; `NAMING.md` | four origins, six reasons |
| a custom Parquet target; an H3 layout for the base tables | ADR 0003, review F1; 22 Dec 17:42 | whole files; base tables by source |
| acceptance profiles as a named thing | 22 Dec 16:01 | a reader's filter on `cell.origin` |
| GraphQL SDL with directives as the schema's form | the catalogue work of 23 December | LinkML, which generates GraphQL |
| impossible values written empty and counted | D176 | kept as stated, marked `invalid` |
| the words node, field, edge, derivation, profile, wave | `GLOSSARY.md` | row, property, link, origin, runner, run |

## 16. Unsure, and the experiment that would settle each

| | Unsure of | Experiment | Cost |
|---|---|---|---|
| E1 | whether rows cover all 38 mappings without a new fact, above all the 19 tables of `au_qld_minocc_db` | convert them by script; count what does not fit | a day, no build |
| E2 | parts of a million rows, and choosing by area, in time and memory | map a synthetic table of 20 million rows by part; choose one dense area | an hour on the iMac |
| E3 | the ordered join with refusals at 10 million records | the same test with the refusal rule | an hour |
| E4 | LinkML's weight at run time, and whether its generators give what `contracts` needs | write `site` and three enums; generate; time `SchemaView` | half a day |
| E5 | a unit library that takes UCUM codes | try `pint` on the 20 units of `au_qld_minocc_db` | an hour |
| E6 | DuckDB full-text search over a million passages | index the passages we have | an hour |
| E7 | which model is enough for a column's meaning, and the real tokens | 38 mappings, one left out, both models | about 3 US dollars: the owner's yes |
| | whether `event` is one kind or two | map `Production` and `Resources` of `au_qld_minocc_db` on paper | with E1 |
| | the trial's thresholds (98%, 1 in 1,000, 1 in 20) | set from E7's errors | with E7 |
| | whether the first record is the right anchor: a new source with a higher confidence moves ids | count moves when each source is added in turn | with milestone 3 |

Done already, read-only, counts only (28 December, the iMac, the store's own tables): the name rule's score; the known
names among unmapped columns; a row as a query against the built statements; the parser's list of columns; the Czech
name keys and the split of depth and length (15,859 depths, 2,040 lengths, 2,613 neither); the join at 10 million.

## 17. Every statement of the owner, and what this design does

**Better** than what was discussed, **same**, or **departs**. Words in quotation marks are the owner's, a few at a
time. Numbers are the rows of [comparison.md](comparison.md), as corrected by [review.md](review.md).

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
| 8 | "mapping / protobuf libraries or CEL" | rows, run as SQL; three forms compared on two sources | departs from the SQL view we proposed; question 1 |
| 9 | "mapping etc is meant to be automated" | section 5: a loop that closes by itself | better: no list waits for a person |
| 10 | "done abstractly / reusably" | every table is made by a declared producer; one shape for three kinds of row | better |
| 11 | "less-is-more smart way" | eight concepts; four moving parts for seven | better |
| 12 | "strings as constants" | names generated from the vocabulary into `contracts` | same |
| 13 | "current ontology schema as the intermediate schema" | the same content, in one file; three lists become one | same in content, departs in form (LinkML) |
| 14 | "all sorts of tables / facets / nodes" | seven kinds from the first milestone; workings, places and links are no longer dropped | same |
| 15 | "confirmed / expressed / materialsied through our ontology" | every property has a column or a link; a gap says why | same |
| 16 | "ensure our schemas and onto etc work well with other regional data" | the Czech source is one of the first two; names in any script | same |
| 17 | "supprot both and harmonise" | one key space, one record; declared rules for the rest; Splink only as a proposer | same; the departure from Splink is recorded |
| 18 | "mutability without baggage" | an id is a record's id; `member` in place of aliases; D118 superseded | better: no id is lost while its record lives, with no table of old ids |
| 19 | "stanard confidence / provenance scheme" | PROV terms; a statement names its mapping row and its evidence; no row position | better |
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
| 31 | "reject invalid configs only one valid live config" | the loader refuses unknown keys; the migration half is overridden by D174 | same |
| 32 | "integrity and completion" | checks as rows of `check`, on every build | same |
| 33 | "won't cause cacscade udpates ietc if unchanged" | a part is the unit; each step is given only what it reads | same |
| 34 | "cascade updates in the uopd materialisation layer" | a producer names what it reads; the order follows | same |
| 35 | "may change intermediat emappings … and have to rerun" | one changed row redoes its own table | better |
| 36 | "idempotency if a backfill fails" (of fills) | every step is safe to repeat; a failed table or area keeps its last rows | same |
| 37 | "foreseeable data / scaling" | by part and by area; the join measured at 10 million | same |
| 38 | "h3 layout or whatever" | base tables by source; chosen tables by area, sorted by H3, with a box | same |
| 39 | "views (virtual, material, cache)" | stored by default; a view gives its reason; no empty file | same |
| 40 | "structured / useful / stanadrdised cards for each" | cards generated from the vocabulary and the mapping table | same |
| 41 | "visualise how it maps" | a card shows the golden record before and after, and the rows | same |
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
| 55 | "just works / autoconfiures runs itself recovers" | a new source needs no setting beyond its entry: rules and a model propose its mapping | better |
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
| every gap says why | six reasons | same, with `unknown` added |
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
| 22 15:55, 16:08 | "graphql keywrds … interfaces" | LinkML generates a GraphQL schema for readers; not the source of truth | departs in form |
| 22 15:59 | "rules engine on the actual data side" | rules are data in the catalogue, worked out over the tables | same |
| 22 16:01 | "only those meeting a subquery criteria" | `scope` | same |
| 22 16:01 | "deduplcating multiple dependencies … schema versioning" | one key for one fill; the commit is the version | same |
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
| 28 10:10 | "'just works' via ai" | section 5 | same |
| 28 | "blob sources / stores too i.e. documents" | section 8 | same |

### D. Further messages that bear on the layer (found by reading all 711)

| When | Their words | This design |
|---|---|---|
| 21 11:17, 11:19, 11:20 | "plans / docs repos too"; "everythign we can find / per site"; "link in any articles" | documents are things; an article is a document whose file is only pointed to |
| 21 11:49, 12:54; 22 18:02 | "hierarchically named"; "our own urn"; "swap to doi later" | record URNs as `IDENTIFIERS.md`; a DOI would be one more id of a document |
| 21 12:14; 22 13:29 | "adits portals declines"; "industry standard markers" | `working`, with `working_type` terms; symbols are a consumer's |
| 21 12:20, 12:21, 12:22, 16:58, 18:56 | "standardised streams"; "acquired upfront"; "procedural code to offloat"; "no inference … by default" | free producers for all, first; a model only under a rule |
| 21 12:36, 17:07 | "claude harness / sdk"; "only do relevant docs" | the inference design; a question's `only`, and a rule's scope |
| 21 12:51 | "version / updated and changelog" | the commit is the version; two commits are compared by a query; the run row counts what changed |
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
| 22 16:53 | "dead simple versionng system" | the commit |
| 22 17:26 | "inherit using stemming … document type" | lessons by type path (the inference design) |
| 22 17:36, 17:47 | "a different backend"; "already provide ocr" | one port; the publisher's text first |
| 22 17:59 | "optimal modalities" | storage modes, as built |
| 22 18:36 | "optimised markdown / tables" | a passage's text is Markdown |
| 23 02:34 | "don't reject or just mark as unlkown licence" | D177, on every row |
| 28 08:07, 08:14, 09:16 | "any storage backend"; "single words"; "source > unify" | the lake; one-word names; Unify |

## 18. Questions for the owner

1. **Rows for mappings**, with about 200 lines of ours that write their queries, in place of the framework's plain
   function or a hand-written SQL file. *Recommended: yes.* Section 4.
2. **Money for a model to propose mappings and vocabulary:** about 115 to 160 US dollars once for 589 sources, a few a
   month after. *Recommended: a cap of 200 once and 5 a month, released only when E7 has named the model and the free
   proposers have been measured.* Section 5.
3. **A rule without `trigger`.** *Recommended: yes.* Section 9.
4. **Report files stay with their publisher**, pointed to, and are fetched where a rule selects them; no paid storage
   now. *Recommended: yes; decide on a bucket when a rule's selection no longer fits.* Section 8.

Decided by the architect under the delegation of 23 December, and reported: a new layer and not a wrap; the unit of
work; our own matching rules, by ADR; LinkML as the vocabulary's form; `event` as one kind; `curated` and `unknown`;
ids that change at the cutover with no table of old ids (D174).
