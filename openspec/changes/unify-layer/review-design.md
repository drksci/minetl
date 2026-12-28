# Adversarial review of the design

Reviewed: `design.md`, `proposal.md`, `tasks.md`, the three spec deltas and `docs/guide/unify.md` at commit `03a0771a`.
`§` is a section of `design.md`. Written by a reviewer who had no part in the design. Counts come from the stored
tables on the iMac, read only.

**Verdict.** The shape is right: one row that says one thing, and one written order that chooses. The design is not
ready to build. It copies today's vocabulary instead of deriving a better one, its adaptation loop cannot start on a new
source, and its row format does not yet hold the harder mappings we already have.

| | Findings |
|---|---|
| True north | 3 (N1 to N3), all serious |
| Serious | 8 (S1 to S8) |
| Should fix | 14 (F1 to F14) |
| Minor | 9 (M1 to M9) |

## 1. True north

The aim on record is a vocabulary and mappings that are **golden** (the best shared model of the field, worked out by AI
from the standards and from what the sources have in common), **adaptive and automatic**, and **versioned**. This is the
first test of the design. It meets the third in part and the first two not yet.

### N1. The vocabulary is carried over, never derived

**Where.** §3 "replaces" today's files. §17 row 13 says "the same content, in one file". Task 1.1 passes when names and
terms equal the old files. §5 then maps each new column onto that list, one gap at a time.

**What goes wrong.** No step ever looks at all the columns together: 10,568 in the 369 stored sources, about 16,900
expected for 589. The list was written from Australian site registers, so its gaps and errors become the standard that
every other source is bent to. It already shows:

- The design's own Czech example (§4) uses `length_m` and `elevation_m` on a working. Neither today's
  `catalog/ontology/attributes.yaml` nor `catalog/model/attributes.yaml` has them for a working, so a list that passes
  task 1.1 cannot hold milestone 2.
- `catalog/ontology/proposed/global-sources.yaml` lists what the United States and Czech trial found missing: a name,
  elevation, azimuth and length for a working, `within_area`, twelve working types. The design does not mention it.
- The standard matches are wrong. INSPIRE's `EarthResourceDimension.depth` is "the depth of the Earth Resource", the
  deposit. The page gives it as an *exact* match for the depth of the *workings*. The error is copied from
  `catalog/model/attributes.yaml`. §2 gives `MiningFeatureOccurrence` as the standard for a shaft or adit; INSPIRE
  defines it as "a spatial representation of a MiningFeature".
- `ONTOLOGY.md` J20 left the Northern Territory's `DEPTH` unmapped because 266 of its 752 rows are unworked occurrences,
  so it reads as the orebody's depth. With one `depth_m`, a proposer would map it, and the range check would probably pass.

**Smallest change: one step, `derive`, before anything is mapped.**

1. **Profile** every stored column: name, alias, description, type, unit, fill, a few values, its codes with labels.
   This needs no model.
2. **Group** the columns that mean the same, across publishers and languages. The model reads them kind by kind.
3. **Align** each group with the definition in INSPIRE, EarthResourceML, GeoSciML and the CGI vocabularies. It quotes
   the definition and says exact, close, broad or none.
4. **Propose** the kinds, properties and terms. Each carries its evidence: how many columns, sources, publishers and
   countries need it, and the standard's text. Today's list is one input, not the answer.
5. **Score** it against today's list, and publish the comparison.

We have done this by hand once: `ONTOLOGY.md` counted every commodity token of every source and let in a new term only
above a stated count (J12). The step also makes most column mappings as a by-product, since a group *is* its columns'
mapping. That could replace much of the 833 per-table questions in §5, and should be costed with them.

**How to tell that a vocabulary is golden.** Publish these with every version:

| Measure | Better when |
|---|---|
| columns with a meaning, by source and weighted by fill | higher |
| properties and terms with a checked match to a standard, and the quoted definition | higher |
| pairs of properties that a blind second look calls the same | none |
| properties that mix two meanings (deposit depth and working depth) | none |
| properties used by no source, or by one publisher only | few, each with a reason |
| the vocabulary derived again with a tenth of the sources left out | nearly the same |
| columns of the left-out sources that still find a property | higher |

### N2. The model may only add

**Where.** §5: "Additions only". It may not "change or remove a term or property; change `choose`; add a kind". §3: "A
term is never renamed". §17 marks this row "same".

**What goes wrong.** Two properties that mean the same can never be merged and one that means two things can never be
split. A list that only grows moves away from golden with every source. The rule is not the owner's: they asked for
evolution that is automatic (21 December 11:40 and 28 December). The answer of 21 December 11:41 promised changes
applied when checks pass, blocks marked `pinned` left alone, and a weekly digest to review afterwards. "Never
renamed" comes from the old published ids, which D174 removed. The digest and `pinned` are missing from the design.

**Is the caution right?** For a change with no trial, yes. But the layer is rebuilt from stored originals, so any change
can be tried whole and undone whole. That is a better guard than forbidding it.

**Smallest change.** One path for every change, with bounds that depend on its reach:

| Change | Applied by itself when |
|---|---|
| add a property, a term or a label | the checks of §5 pass, repaired as S1 to S3 below |
| rename | the rebuilt tables are equal but for the name |
| merge two | the units and kinds agree, no record states different values for the two, and a blind second look agrees |
| split one | every old statement falls on one side by a written condition, with none lost |
| restructure: a new kind, or a property moved | as a split, and every golden record and pair passes |
| `choose` | the shown values that change are counted and are under the bound |
| a term about access, safety or rehabilitation; anything `pinned`; money | never: a person |

The bounds, for all of them:

1. The layer is rebuilt aside, all of it for a restructure and the affected tables otherwise.
2. The difference is measured: statements lost (none allowed), statements re-termed, shown values changed, sites joined
   or split, golden measures before and after.
3. It goes live only when the golden measures do not fall, the golden records and pairs pass, and the shown values that
   change are under a stated share. Above that share it waits in the digest.
4. If a later build breaks a check, the change is undone by a new row that reverses it, and the last good vocabulary is
   used.
5. The weekly digest lists what was applied, refused and undone, with reasons.

Golden records must be written as facts about the source ("this column of this record is 36.6 m deep"), not as property
names. Otherwise every rename fails them.

### N3. Versions can be compared, but nothing says why

**Where.** §3, "How a version is read".

**What holds.** Each commit carries its vocabulary, `ontology_hash` and the `term` table, so two can be compared. Good.

**What is missing.** The difference shows that a term went, not that it was merged into another, on what evidence, by
whom, or what it did to the data. On 21 December (12:51) the owner asked for a changelog on the cards.

**Smallest change.** One published table, `vocabulary_change`, one row a change: what, before, after, reason, evidence,
trial figures, who or which model, the commit, and the row it reverses if any. The schema page, the card's changelog and
the digest are three views of it. It is also the stored list of accepted changes that S2 needs. It is a record of what
happened and not an alias table, so D174 holds.

## 2. Serious

### S1. The loop cannot start on a new source

**Where.** §5, `gaps`: "columns with no row, codes with no term". The trial's points 3, 4 and 6.

**Case.** One of the 551 sources with no mapping arrives. Before any column can be a statement, the table needs its
kind, key, key space, language, matching distance and country. These are facts of the table, so no gap is counted for
them and nobody proposes them. Then:

- `name`, `position` and the key need "a rule's agreement". The one rule measured is right 58% of the time and finds
  27%. For most foreign tables no rule will speak, so no record ever gets a name or a place.
- "No site id moves" fails the whole row when a single record joins two sites that were apart, or sorts first.
- "Every golden record" says nothing about a new source: it has none.
- "The proposer's precision is above the bar" gives no bar.

§17 row 55 says "a new source needs no setting beyond its entry: better". That is not yet true.

**Smallest change.** Add a gap of the kind *table*: one question that gives the table facts and its columns together. Its
trial is a check of the table itself: the key is unique and filled, the points lie in the stated country, and the names
read as names. Replace "no id moves" by a rule in the join (S7), so that a new source
cannot move one. State the bar.

### S2. What is accepted depends on when it was tried

**Where.** §5: the applied mapping "is a pure function of four things"; `trial(…, built: Published, …)`; "the trial is
run again on every build"; at most 50 terms and 5 properties a run.

**Case.** The trial compares with what is shown today, which is the last build's output, and §6 says "nothing reads the
last build". Two rows that each pass alone may fail in the other order. A rebuild from empty has nothing shown, so other
rows pass. The caps make the result depend on how many runs there were. Each correction lowers a proposer's precision,
so rows accepted long ago can drop out, and the sites they joined come apart.

**Smallest change.** Accept once and record it. Acceptance is a stored row (the table of N3) with its trial figures, and
the build reads it like any other input. Try again only when the column's profile changes or an erratum names it. The
baseline of a trial is the layer built from the rows already accepted.

### S3. The key of a recorded answer makes us pay again, or never look again

**Where.** §5: the key is "the hash of the question and of exactly what was shown". The vocabulary is shown, and so is
a sample of values.

**Case.** One new term changes the 8,000 tokens shown with every question, so all 6,664 calls get a new key: another
115 to 160 dollars by the design's own estimate. A refreshed table changes its sample and asks again. If the
vocabulary is left out of the key instead, a column answered "not understood" stays so after the right property is
added. Either way "nothing is paid twice", also on the page, does not hold as written.

**Smallest change.** The key is the question's version and the column's profile: description, type, unit and set of
codes, not the sample and not the vocabulary. When a property is added, ask again only about columns that are *not
understood* and whose type and unit fit it, under the same limit.

### S4. Mapping rows do not hold the mappings we have

**Where.** §4: nine facts, "about 200 lines", tried on five columns of `au_qld_minocc`, the easiest table. E1 is left
for later, yet question 1 asks the owner to agree now.

**Measured**, on the 38 files. Two of them are stubs that say they cannot run, `cz_cgs_dulni_dila` among them. So one
of the two mappings that the comparison of three forms rests on has never made a statement.

| In use today | Uses / files | In the nine facts |
|---|---|---|
| a value *of* a term (the grade of this commodity) | 32 / 2 | no |
| several columns that make one value | 29 / 3 | no |
| a relation whose key is built from a template | 15 / 5 | no |
| the unit is in another column | 10 / 1 | no |
| a start and an end that make one period | 7 / 2 | no |
| a link to another table or source, by named columns | 51 / 3 | the target's key space has no place |
| a term from the publisher's name for it, not its code | 18 / 12 | no |
| key space, language, distance, what a point represents | every file or most | in prose, not in the table |

**Smallest change.** Do E1 on paper before the owner is asked: the hardest tables of `au_qld_minocc_db` (`Oreobs`,
`Production`, `Workings`), one text table and the Czech one, written out in full. Three facts probably cover most of it:
`of` (the term it is about), `about` (the record it is about) and `value` over several columns. Then give the real line
count. Whatever does not fit is a SQL file for that table. Say so: a mapping may be rows or a query.

### S5. Statements collide, and the choice hides values

**Where.** §7: a statement's id is the hash of "record, property, column and the value's place in a list"; the choice is
`PARTITION BY id, property`.

**Measured** on `au_qld_minocc_db`, whose tables hold many rows for one site:

- `oreobs`: 76,264 values give at most 26,047 ids, so about two thirds collide. `orebodyobs`: 39,064 give 29,580.
  §11's own check, "statement ids are unique", would fail on the first build.
- `workings`: 37,467 flags at 15,578 sites, 9,915 of them with more than one. A choice without `of_term` keeps one a
  site and hides 21,889 of them.

**Smallest change.** Put the source row's own key (from `table-identity`) and `of_term` in the id, and `of_term` in
the partition and in `cell`. Better still, the rows of such a table are records of their own (an `event`, a `working`)
that point at the site.

### S6. A model-mapped value is `inferred` in one section and `source` in another

**Where.** §5: "its statements are marked `inferred`". §7: origin is "`source` for a mapped column".

**Case.** The order puts `source` before `derived` before `inferred`, so this decides what readers see. If `inferred`,
then most of 589 sources, whose publishers stated the value in plain figures, rank below our own reading of free text,
and a reader who hides inferred values loses most of the world. If `source`, a new depth from a model's mapping can
replace a shown one through `choose: largest`, and the trial's point 4 then fails the row for doing its job.

**Smallest change.** Two facts, two columns. `origin` says who said the *value* (the publisher). `mapping_origin` says
who said what the *column means*. The order uses both: a stated value under a curated mapping, then a stated value under
an accepted proposal, then what a rule reads, then what a model infers. Point 4 compares values where both speak, and
does not count a `choose` that works as written.

### S7. Site ids move when a source is added

**Where.** §6: a site's id is the member "whose mapping has the highest default confidence, then the least record id".
The least id is alphabetical. §16 lists this as unsure, to be counted at milestone 3.

**Measured** on 163,682 stored records, by adding one key space last:

| Added last | Ids that vanish, all at confidence 1.0 | With compiled sources at 0.9 |
|---|---|---|
| `au_nsw_mineview` | 13,720 | 13,931 |
| `au_nat_eno` | 4,470 | 47 |
| `au_wa_minedex` | 0 to 2 | 2,704 |
| `au_qld_minocc` | 0 to 2 | 964 |
| `au_vic_minsite` | 0 to 2 | 295 |

A record that stood alone as its own site and then joined another counts as moved. The rebuild has met this before: the
catalogue notes that one layer used as an anchor retired 47 ids, with the rule that "a layer added never moves a
published id" (D73). With 551 sources still to map, pages and links could move with each.

The page's promise "a link to any record still finds its site" also fails when a record is withdrawn, and for every
table with no key, whose record id is the hash of the row (§14.1) and changes with any edit.

**Smallest change.** Order key spaces by when they joined the catalogue, a number in the source entry that only grows;
the first record is the one from the earliest. A new source then takes over no id; ids go only when two sites are truly
joined. Say on the page what happens to a withdrawn record and to a table with no key.

### S8. One small change rebuilds and uploads far more than is said

**Where.** §10. The page: "a change to one mapping row redoes the tables that use it, and no others".

- `bucket` reads the whole of `member`, so one join gained anywhere runs that step again for every source. Give it only
  the members of its own records.
- One changed row that touches a name or position redoes the table, the pairs of its areas, the one join, the bucket
  step, and the `cell` and kind files of every area it touches, and uploads them. For a national source that is a
  country. State the cost.
- The area of a site is undefined when it has no position (157 records today; far more once documents are records), or
  when its records lie in two areas or two countries. Define it: the area of the first record's position, or a part of
  its own for those with none.
- "All changed files in one commit, or none" meets the project's own cut of a commit at 99 files or 3 GB
  (`OPERATING.md`, line 157; also quoted in §8). A billion statements are about 1,000 parts. Say how a run stays whole:
  a pointer moved by the last commit, or a larger commit for this dataset.
- "About three seconds" on the page is a join without refusals. The ordered join with refusals took 6.8 s for 1 million
  records and 600,000 pairs here (plain Python, a laptop, made-up data, 178 MB). That suggests about a minute at 10
  million. It is still good; the page should give the right figure.

## 3. Should fix

| | Where | What goes wrong | Smallest change |
|---|---|---|---|
| F1 | §6, `join` | The order is method, confidence, ids; distance is not in it. Of 1,253 records with two or more candidates in one key space, 446 joined one that was not the nearest or best. Today's code takes the nearest | Put distance in the order, before ids |
| F2 | §6, order 0, and the refusal rule | A correction that says two records of one key space are the same mine is refused, though the page says a correction "decides". A publisher's own stated duplicate is refused too | The refusal applies to rules (orders 3 to 5) only |
| F3 | §6 | Today a compiled source attaches to a site and never bridges two registers (`HARMONISE.md`, Identity 3). In the design one compiled record can join two registers' mines. It did no harm in the data tried; 589 sources are another matter | Keep the rule: a compiled record joins one site and links to the rest |
| F4 | §5, spec "One vocabulary" | A property that a model adds lives in the lake, but columns, checks and `contracts` are generated at build time from the file. It has no column until someone runs `ontology adopt`, while the text says "nothing depends on it" | At run time, build the tables from the file plus accepted changes. Generated code covers only names that code uses |
| F5 | §5, §4 | A person's rows are never tried again. A publisher who changes a column from feet to metres is mapped wrongly in silence | Every row stores the profile it was written for; a change of profile is a gap, whoever wrote the row |
| F6 | §8, question 4 | A file and its pieces are named by SHA-256, but question 4 leaves most files unfetched, and they have none. The key of `blob` is empty for them | The split agreed on 22 December (16:07): `blob`, one row for each content, and `blob_origin`, one for each place it is offered. `file` points to the origin |
| F7 | §7, `value_count` | Positions a metre apart, or 36.6 and 36.58 m, count as disagreement. Today 10 m and six digits are allowed | A tolerance on the property |
| F8 | §7, kinds' tables | The qualifier ("at least 5 m") and the accuracy of a position stay in `statement`. A site then says 5 m, which is untrue | Carry `<property>_qualifier` and `position_accuracy_m` |
| F9 | §7, `missing` | D77 and the answer of 22 December have "not applicable". Without it an adit's empty depth looks like a gap, and rules will pay to fill it | Add `not_applicable`, from a property's `applies when` in the vocabulary |
| F10 | §11 | P4 (ten admission checks) is called covered, but no check or task holds them. Not named at all: O10 to O26, O28 to O36, H2 to H4, R12 (going back). `s9-app-tables` is built on the tables this replaces, and neither the design nor task 0.7 names it | One table: each item is here, in another named change, or dropped by a ruling |
| F11 | `tasks.md` | The first milestone moves YAML into LinkML, where little can go wrong. The risks (do rows fit, does adaptation work, is the vocabulary good) come at 0.3, 5 and 6 | See section 4 |
| F12 | §3 | LinkML is justified by its generators, of which the page needs one or two, and E4 has not been run. Its one clear gain is the slot for standard matches, which are wrong today | Run E4 first. If it is heavy or `contracts` cannot use its output, keep one YAML file of the same shape and export LinkML from it |
| F13 | Page, "Matching" | "Two records that one publisher lists apart are never joined." The rule is one *key space*; a publisher with two registers has two | Say "in one list" |
| F14 | Page, "Trial" | "No shown value changes"; §5 allows 1 site in 1,000 of the source | Give the bound |

## 4. Order of work

The first milestone should be the smallest thing that proves the riskiest belief: that a source nobody has mapped gets
good meanings by itself.

1. **Paper and one evening of measuring.** E1 on the hard tables; E4; the ordered join. No build.
2. **Derive.** The profile of all stored columns, the derived vocabulary, its golden measures and the comparison with
   today's list. The owner reads this, not a schema format. It needs a small sum approved (question 2).
3. **One loop, end to end, on four sources:** one easy, one hard (`au_qld_minocc_db`), one Czech, and one with no
   mapping that the proposers never saw. Map, try, accept, match, choose. Report what it got right.
4. **All mapped sources, and parity.** 5. **The change path of N2.** 6. **Documents.** 7. **Rules.**

As written, milestone 2 can show statements but no site, since the choice is in milestone 4. So nothing a reader would
recognise exists until half the work is done.

## 5. Minor

- **M1.** Page: `name` and `status` are "first in the order", but both publishers state them at the same confidence and
  no date is given, so a reader cannot work out the result. Give the dates.
- **M2.** Page: `LADY JANE` becomes "Lady Jane" and nothing says a mapping may change case. A plain title case also
  breaks names such as McDonald.
- **M3.** Page: "the id of its first record" is not explained there.
- **M4.** Page: "gold mine" is left out of names. If commodities are such words, "Lady Jane Gold" and "Lady Jane Copper"
  are one name. Say which words, and let the commodity count against a match.
- **M5.** §5: a cached read on Sonnet 5.6 is a twentieth of the price, not "about a tenth".
- **M6.** §5: Sonnet 5.6 always thinks, and thinking is billed as output. 4,000 and 2,000 output tokens may be low.
  Measure on ten tables, as the design says, before the sum is approved.
- **M7.** §5: the five `semapv` names exist. `SemanticSimilarityThresholdMatching` describes a similarity score, which a
  model's judgement is not.
- **M8.** §14.1: E5 has an answer: `ucumvert` lets `pint` read UCUM codes.
- **M9.** The page never says where the vocabulary comes from. After N1 it should, in two sentences.

## 6. What the owner should be asked, and the page does not ask

1. May the AI also merge, split, rename and restructure the vocabulary, within measured bounds, and not only add?
   *Recommended: yes, as in N2.*
2. Should the vocabulary be worked out afresh from all sources and the standards, with today's list as one input?
   *Recommended: yes, before anything is built.*
3. May a site's id change when a source is added? *Recommended: no; only when two sites are truly joined.*
4. Is the weekly digest of changes, offered on 21 December, still the way to review them? *Recommended: yes.*

Question 1 on the page (rows) should wait for E1. Question 2 (money) should cover `derive`.

## 7. What was tried and did not break

- **Chains.** The matching rules, run on 163,682 real records in 14 key spaces, gave 145,234 sites. The largest holds
  three records and none is wider than 1 km. Only Australian sources were tried, few of them compiled.
- **Speed and memory of the join** at that size: 1.7 s, under 400 MB.
- **The order of pairs.** The order is total, so the result does not depend on the order of work.
- **The cost sum.** 833 tables and 2,499 coded columns, twice, are 6,664 calls. I get about 161 dollars, 110 to 113
  with the cache, and 15 with Haiku for both. The prices are right.
- **What is said of the tools.** SSSOM's columns, LinkML's `unit.ucum_code`, CocoIndex's memo rules, its
  `resolve_entities` (names only) and the state of `linkml-map` are as stated.
- **Safety.** No sentence on the page says or implies that a mine is open, safe or accessible.

## 8. What was not checked

- Matching with sources from many countries, across a border, or with documents as records.
- The time to choose one dense area, and parts of a million rows (E2). The join at 10 million (6.8 s is for 1 million).
- How many stored tables have no key, and the columns of awkward sources that have no mapping.
- The EarthResourceML schema itself; the match was checked in INSPIRE's version of it.
- LinkML's weight at run time, and full-text search (E4, E6). No model was called, so the quality of proposals is unknown.
- `comparison.md` against its sources, and the check table of §17 row by row. I checked the rows named here.

**Read in full:** this change but for `comparison.md`; the owner's 711 messages and the 47 set apart; the long answers of
21 to 28 December; the guide's unify, policies, schema and corrections pages; `HARMONISE.md`, `IDENTIFIERS.md`,
`SPEC-UOD`; ADR 0002, 0003 and 0010; six mappings. **In part:** `ONTOLOGY.md`, `PARITY.md`, `PLAN.md`, `DECISIONS.md`,
the inference design, `SPEC-PIPELINE` (section 12), `registry/sites.py`. **Not read:** `NAMING.md`, `GLOSSARY.md` and
`OPERATING.md` as a whole, `FACETS.md`, `EXAMPLE.md`, `ARCHITECTURE.md`, `SPEC-MODEL`, `SPEC-INGEST`, `SPEC-IDS`,
`COCOINDEX-REVIEW`.

## 9. The architect's answer, finding by finding

Added by the architect with the second version of the design (28 December). "§" is a section of
[design.md](design.md); "page" is `docs/guide/unify.md`. Nothing was run for this version: the iMac did not answer.
The reviewer's figures are used and marked as the reviewer's.

| Finding | Answer | Where, or why not |
|---|---|---|
| N1 vocabulary carried over | **Fixed** | §3: `derive` (profile, group, align, name and define, measure) before any mapping; today's lists and `proposed/global-sources.yaml` are inputs; a group is the mapping; a free form and what a model adds, with what the free form cannot do; the golden measures as rows of `check`; golden facts with no property name. §2 asserts no match to a standard; the wrong INSPIRE matches are gone from §2, §3 and the page. Spec: "The vocabulary is worked out" |
| N2 the model may only add | **Fixed** | §5: one path for `map`, `add`, `rename`, `merge`, `split`, `restructure`, `choose`, `undo`, each with the reviewer's condition; tried aside, applied whole, undone by itself; `pinned`; the weekly digest; a person asked for money, access and safety terms, and pins only. "A term is never renamed" is deleted |
| N3 nothing says why | **Fixed, under a shorter name** | §5, table `change` (not `vocabulary_change`: it holds mapping changes too, and the owner asked for single words). The schema page's history, the cards' changelog and the digest are views of it; it is also the stored list of what was accepted (S2) |
| S1 cannot start on a new source | **Fixed** | §5 "It starts by itself": a gap of kind table, asked with its columns; the bounds of its trial; the bar (0.95); "no id moves" replaced by a rule on joining. Milestone 2 has an unseen source |
| S2 acceptance depends on timing | **Fixed** | §5 "Repeatable": accepted once, stored as a `change` row, read as an input; the baseline is the file and the applied rows; tried again only to undo |
| S3 the key of an answer | **Fixed** | §5: question version and column profile; when a property is added only *not understood* columns that fit are asked. §4: every row stores its profile (also F5) |
| S4 rows do not hold the mappings | **Fixed by changing the recommendation** | §4: rows lose `when`, `value` and `read`; a closed list of facts (`of`, `part`, `names`, `to`, `by`, `record`, …) holds the seven measured shapes; a table that must be reshaped has a shape query ("a mapping may be rows or a query", as proposed); readers of free text are producers, not mapping. Paper test on `OreObs`, `Workings`, `Text`, the Czech table and `Production`, written and not run. **Not shown lossless:** `Production`'s memo, whose query cannot be written without counting its patterns, and which today's code does not read either. Compared with SQL alone in a table. E1 is still to run (task 0.2) |
| S5 statement ids collide | **Fixed; the better way taken in part** | §7: the id has the row and `of`; the partition and `cell` have `of`. `Production` rows are records of their own (events). `OreObs` and the working counts stay statements of the site: a count of shafts is a fact about the site, and the id no longer hides it |
| S6 `inferred` or `source` | **Fixed** | §7: `origin` and `mapping_origin`; the order of five ranks; the trial does not count `choose` working as written (§5, `map`). Spec delta of `naming-and-contracts` |
| S7 ids move when a source is added | **Fixed** | §6 "Ids": ordered by when a key space joined the catalogue; a table of what ends an id; keyless tables last; a withdrawn first record moves the id and is counted (unsure whether that is right: §16). Needs a number on each key space from the catalogue (§14) |
| S8 one change rebuilds more than said | **Fixed but for one point** | §10: `bucket` reads its own records' members; a table of what each change redoes; a thing's area is its first record's, `none` for no position; the join's timing corrected. **Open:** how a build of more than 99 files is published whole (E9, task 0.6); milestone 2 keeps to builds that fit one commit |
| F1 distance not in the order | Fixed | §6, `join` |
| F2 a correction refused | Fixed | §6: the refusal holds for methods 3 to 5 only; spec scenario "A correction joins them" |
| F3 a compiled record bridges | Fixed | §6: joins one site, `compiles` links to the rest; task 3.3 |
| F4 generated at build time | Fixed | §3: tables built at run time from the file and the applied changes; code generated only for names code uses |
| F5 a person's rows never tried again | Fixed | §4, last paragraph; §5 gaps; task 2.5 |
| F6 a file with no SHA-256 | Fixed | §8: `blob` and `blob_origin` |
| F7 a metre apart is a disagreement | Fixed | §3 `tolerance`; §7 `cell` |
| F8 qualifier and accuracy lost | Fixed | §7, the kinds' tables |
| F9 not applicable | Fixed | §3 `applies`; §7; it also carries the Czech depth-or-length column (§4) |
| F10 parity items not named | Fixed, with one thing reported | §11, the table. P4, P6 and H2 are the source layer's and in no change: told to the lead (task 0.9), not solved here |
| F11 the order of milestones | Fixed | proposal and tasks, in the reviewer's order |
| F12 LinkML before E4 | Fixed | §3: LinkML's shape and export are kept; its reader at run time waits for E4, which is first (task 0.3) |
| F13 "one publisher" | Fixed | page, Matching: "in one list (one numbering)" |
| F14 "no shown value changes" | Fixed | page, Adaptation: the bound is given |
| M1 dates in the example | Fixed | page, Example |
| M2 `LADY JANE` | Fixed another way | a name is kept as written; no mapping changes case; the key for matching folds it |
| M3 "first record" | Fixed | page, Example and Matching |
| M4 "gold mine" | Fixed | §6 and page: words for a kind of place only; a commodity never; commodities that share nothing lower the pair |
| M5 cached read | Fixed | §5 cost: a twentieth |
| M6 thinking billed as output | Fixed as a range | §5 cost: each sum is given with the written tokens as guessed and at twice that; E7 measures ten tables |
| M7 `semapv` for a model | Changed, still unsure | §5: `semapv:UnspecifiedMatching` with the model in `mapping_tool`; to be checked at the build |
| M8 `ucumvert` | Taken | §12, §16: on the reviewer's word, not tried |
| M9 where the vocabulary comes from | Fixed | page, top and Vocabulary |
| §6, question 1 (merge, split, rename, restructure) | Decided, not asked | the architect's decision of 28 December, from the owner's "automated fully"; §18 lists it as decided |
| §6, question 2 (work the vocabulary out afresh) | Decided, not asked | the same; it overtakes "the current ontology schema", which §15 and §17 row 13 now say |
| §6, question 3 (ids) | Decided, not asked | §6 |
| §6, question 4 (the digest) | Decided, not asked | §5 |
| §6, "the question on rows should wait for E1" | **Not taken as written** | the question stays on the page, because a part of our own needs the owner's agreement before anything is built; it now carries the paper test's result, and E1 is the first task after approval. If E1 finds a table that neither rows nor a shape query hold, the design changes before the build |
| §6, "the money question should cover `derive`" | Fixed | §5 cost and question 1: free, cheap and full |
| §8, not checked by the review | Still not checked | EarthResourceML's own schema; matching across a border; E2, E4, E6; the quality of any proposal. Each is in §16 |

## 10. Second look

By the reviewer, on the second version (`ed9159ed`). This time the queries were run, on the iMac, on copies of the
stored tables. Counts only.

**Verdict.** The three aims are now met on paper, and the claim that the design rests on holds: rows, with a query
where a table needs one, give what we publish today. Two rules of the loop contradict themselves and must be put right
before it is built (R1, R2). Neither changes what the owner is asked. **Ready for the owner to read.**

### 10.1 The paper test, run

A throwaway writer of 24 lines turned rows in the design's format into SQL. Each result was compared with today's
`statement` rows for the same table: by count, and then every value, not a sample.

| Table of `au_qld_minocc_db` | Needs a query | New | Today | Values that differ (new, today) |
|---|---|---|---|---|
| `OreObs` | no | 81,691 | 81,678 | 25, 12: comments that are blank or end in a line break |
| `OrebodyObs` | no | 48,456 | 48,451 | 21, 16: the same |
| `OrebodyOrient` | tested with one | 24,048 | 24,048 | 0 |
| `Total_Ores_Prod` | no | 8,076 | 8,076 | 0; units equal |
| `Workings` | yes | 58,843 | 58,843 | 0 |
| `Text` | yes | 35,790 | 35,790 | 0, when joined as today (see R4) |
| `Host_Rock` | yes | 55,379 | 55,379 | 0 |
| `Location`, commodities only | yes | 31,495 | 31,495 | 0 |

| Other source | Result |
|---|---|
| `au_wa_minedex`: name, status, kind, working type, commodity | 239,174 values, all equal, rows alone |
| `au_qld_minocc`: name, status, kind, main commodity | 85,513 values, all equal, rows alone |
| `au_qld_minocc`: the commodity list | **0 of 31,770** with `split` and the code rows: a cell says `Au(vs)`, and no code row does (343 different tokens). It needs a short query, or 343 code rows |
| `cz_cgs_dulni_dila` | today has no statements to compare with. `applies` gives 15,859 depths, 2,040 lengths and 2,613 neither, the same row by row as the stub's written rule. Every code has a code row |

**`Production`** can be written, and was. Its reader did exist: `production_items_v1`, in commit `25e5a847`, deleted
later. The query below gave all 8,396 items that the old reader gave, each with the same amount, unit, commodity, form,
grade and grade unit, from 6,924 filled memos. Two memos are misprints; the old reader refused them whole, and the
query gives 4 items from them, 2 of them wrong. A check for a commodity with no code row finds both. The ore amount
matches on 4,756 of 4,756. It takes 0.07 s.

```sql
-- T is the stored table with _row, its row number; FORMS stands for the publisher's 23 words for a product form, longest first
WITH s AS (SELECT * EXCLUDE PRODUCTION, upper(trim(regexp_replace(PRODUCTION, '\s+', ' ', 'g'))) p FROM T),
m AS (SELECT * EXCLUDE p, list_filter(list_transform(string_split(
        regexp_replace(regexp_replace(p, '(^| )(\d[\d.,]*) (KG|T|A\$|KL|CM|M\*3)( |$)', '|\2 \3 ', 'g'),
          '(\d[\d.,]*) (G/T|%|G/M\*3)( |$)', '\1 \2|', 'g'), '|'), lambda x: trim(x)), lambda x: x <> '') items FROM s),
i AS (SELECT * EXCLUDE items, unnest(items) it, generate_subscripts(items, 1) item FROM m),
g AS (SELECT *, regexp_extract(it, '^(?:(\d[\d.,]*) (KG|T|A\$|KL|CM|M\*3)(?: |$))?(.*?)(?: ?(\d[\d.,]*) (G/T|%|G/M\*3))?$',
        ['amount', 'unit', 'words', 'grade', 'grade_unit']) x FROM i)
SELECT SITE_NO, _row, item, "Start Year", "End Year", "Ore Type", x.amount, x.unit, x.grade, x.grade_unit,
       regexp_extract(x.words, '(?:^| )(FORMS)$', 1) AS form,
       trim(regexp_replace(x.words, '(?:^| )(FORMS)$', '')) AS commodity, COMMENTS FROM g
```

**Not shown:** the other 10 tables of that source, `Resources` above all (47 and 109 different patterns in its two
memos); relations and positions; the readers of free text; the other mappings. E1 still has to do them.

### 10.2 Each finding

| Finding | Now |
|---|---|
| N1, N3 | fixed |
| N2 | fixed, but for R1 and R2 |
| S1, S3, S6 | fixed |
| S2 | partly: changes are tried one by one and applied together (R3) |
| S4 | fixed, and shown by 10.1. The count of tables that need a query was too low (R5) |
| S5 | partly: rows that come out of a shape query still collide (R4) |
| S7 | fixed, and measured: over 11 key spaces, each added last in turn, no id ends (R6) |
| S8 | fixed but for the publishing of a large build, which is open as E9 and said to be |
| F1 to F14 | fixed. F10: P4, P6 and H2 are rightly the source layer's; somebody has to own them |
| M1 to M9 | fixed. M7: `semapv:UnspecifiedMatching` exists |

**The designer's rejections.** Two are right: `change` is a better name than mine, and `LADY JANE` kept as written is
better than a declared change of case. "The question on rows need not wait for E1" was not safe when it was written; it
is now, because of 10.1. Deciding my four questions instead of asking them is within the delegation, but the owner should
see that they were decided (R8).

### 10.3 What the second version got wrong

**R1 (serious). The loop would refuse nearly every addition.** §5 applies a change only when "no golden measure falls".
Among the measures of §3 are the *share* of properties matched to a standard, and "few" properties stated by one
publisher only. A new property that one publisher states and no standard has makes both worse, so it is refused. That is the
common case for a new source. The leave-a-tenth-out measure would also need `derive` run again for each change.
*Smallest change:* a change is stopped only by the measures whose wanted value is "none" and by coverage. The others are
published, once a run, and a fall is shown in the digest.

**R2 (serious). Undo has no answer for what was built on a change.** Two properties are merged in March. In April forty
columns are mapped to the merged one. In May the merge is undone. The forty rows name a property that no longer exists.
*Smallest change:* `undo` finds the later applied changes that name what it takes away, tries them again on the new
baseline, and those that fail wait, in the same commit.

**R3 (should fix). Two changes that each pass can fail together.** `settle` applies all that passed alone. Two columns
each mapped to `depth_m` pass one by one and contradict each other together. *Smallest change:* try all the changes to
one table as one, then the run's whole set once before it is applied; if that fails, leave out the last and try again.
It is also far fewer trials for the first `derive`, which proposes thousands of changes.

**R4 (should fix). Shape queries need two rules.**
(a) Several rows can come from one source row, so the id of §7 repeats: 3,157 of the 55,379 statements of `Host_Rock`.
A shape query must give a number for each of its rows within the source row, and the id must hold it.
(b) `Text.sql` joins the pieces with nothing between them; today's code puts a space. **Both are wrong.** The
publisher cuts at 254 characters, in the middle of a word. Of 6,202 cuts between two letters in full rows, 5,118 make a
known word only when joined with nothing; in shorter rows, 1,060 make words only with a space. So: nothing after a row
of 254 characters or more, else a space. **The text we publish today has at least 5,118 words broken by a space, in up
to 7,407 sites.** That is a fault of the present layer, for the lead.

**R5 (should fix). More tables need a query than was said.** Read against their cells, 9 of the 19, not 5: also `Location`
(the commodity list), and `Explorer`, `Gen_Model` and `Det_Model`, where one cell holds the numbering and the number
(`EPM 123`, `ERMS 45` or `BR 6`). `au_qld_minocc`, called the easy one, needs one too. The design holds; the estimate
of lines and the word "most" should follow. I corrected the counts in §4 and on the page.

**R6 (should fix). One more step makes "adding a source changes nothing" true by construction.** As written, no id ended, but
one record moved to another site when `au_nat_eno` came last: a new source's pair is taken before an older pair, and
then blocks it. *Smallest change:* put the later of the two key spaces' numbers first in the order of pairs. Run that
way, no id ended and no record moved, for the same 145,242 sites.

**R7 (should fix). A column with several `is` has two readings.** §4 says the value goes "to each one that applies" in the
table of facts, and "to the one that applies" in the Czech example. `extent_m` has no `applies`, so by the first reading
all 17,899 depths and lengths are extents as well. *Smallest change:* the first in the list that applies.

**R8 (should fix). The page does not say what was decided without the owner.** Four lines under Questions would do: the
vocabulary is worked out afresh; the loop may merge, split and restructure by itself; ids change form once, at the
cutover; a digest is written each week. On 22 December the owner was told that such changes go live only once approved.

**R9 (minor).** On the page, `evidence` and `matches` in the `depth_m` example are not LinkML's shape, which the text
below it says the file has. How a proposer is scored once `derive` has renamed the properties that people mapped to
is not said: it should be by group, not by name.

**Is it still one mechanism?** Yes. `derive`, a new source and a merge are one loop, and `change` replaced three things.
Nine concepts is a fair count for a reader. I would take nothing out. The page is long, about 3,500 words, but its
first screen and the example say what the owner gets.

### 10.4 The local embedding model

**Realistic, without PyTorch and without a container.** §3 and E8 look at the wrong obstacle. ONNX Runtime has builds for
this machine (Intel, macOS 13, Python 3.13) up to 1.23, and `pyproject.toml` already bounds it to them for OCR. It
is not installed in the environment I used; `tokenizers` is. No model was downloaded.

| To download, if the lead agrees | Size | Licence |
|---|---|---|
| `onnxruntime` 1.23.2 from PyPI | 18 MB | MIT |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, `onnx/model_quint8_avx2.onnx` and its tokenizer | 112 MB and 8 MB | Apache 2.0 |
| or `intfloat/multilingual-e5-small`, `onnx/model.onnx` and its tokenizer | 448 MB and 16 MB | MIT |

Measured: the arithmetic of a network of that shape (12 layers, 384 wide), with random weights, in plain numpy on 2
threads while a gate ran: 8.4 texts a second at 64 tokens and 6.0 at 128, in under 300 MB. The 16,900 columns would
take 33 to 47 minutes; ONNX Runtime should be quicker. This says that it runs, **not** how well it groups columns.

### 10.5 Changed by the reviewer

Plain mistakes only: §4 (the paper test's status and counts, `Production`, the claim that its reader was never
written), §6 (the measured result on ids), §17 row 11 (nine concepts), and the paper-test lines on the page.

## 11. The architect's answer to the second look

| Finding | Answer | Where |
|---|---|---|
| R1 | Fixed | §5, after the table of operations: only coverage and the measures that must be "none" stop a change; the rest are published once a run. Spec scenario "A property only one publisher states" |
| R2 | Fixed | §5 "Undone by itself": later changes that name what an undo takes away are tried again in the same run; those that fail wait. Task 2.5 |
| R3 | Fixed | §5 `settle`: one table's changes as one, then the run's set once, leaving out the last on failure. Task 2.4 |
| R4 | Fixed | §4: a shape query numbers its rows (`item`) and §7's id holds it; `Text.sql` joins with nothing after a piece of 254 characters or more, else a space. The broken words in today's text are named as a change of their own (task 0.10) |
| R5 | Fixed | §4: 9 of 19, the estimate of lines, "most", and a paragraph on why rows still hold; one line on the page |
| R6 | Fixed | §6 `join`: the later key space's number comes first in the order |
| R7 | Fixed | §4: the first in the list that applies |
| R8 | Fixed | page, under Questions: four lines |
| R9 | Fixed | page: evidence and matches are marked as published beside the file; §5: a proposer is scored by group |
| E9 | Settled on paper | §10: files sent first with `preupload_lfs_files`, then one `create_commit`; limits and sources given; to be tried on a scratch dataset (task 0.6) |
| 10.4 | Taken | §3, §12, §16, task 0.5: ONNX Runtime and the quantised MiniLM model, downloaded only after the owner's yes |
