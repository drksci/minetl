# Universe of discourse and the value model

**Status:** design by the lead, 2026-12-13, at the owner's direction (DECISIONS D77). This
is the core data architecture. `SPEC-ONTOLOGY.md` (how each source is harmonised),
`SPEC-ATTRIBUTES.md` (which attributes each source can supply), the facet section of
`SPEC-UX.md`, the scales of `SPEC-INTEREST.md` and the dataset layouts of `SPEC-HF.md`
follow from it. Where one of them disagrees with this document, this document wins and the
other is corrected.

## 1. Principles

1. **One schema for everything.** Every record of every source, whatever it is about, is
   expressed in the same vocabulary of entities and attributes. A site from a rich source
   and a site from a bare one have the same fields.
2. **Nothing is absent.** A field with no value says so: `unknown` (the sources are
   silent) or `not_applicable` (the attribute has no meaning for this record). A filter
   never drops a record because a column happened to be empty.
3. **Every value says where it came from and how far to trust it.** Provenance,
   confidence, basis and source reference travel with each value, in the files people
   download as well as in the interface.
4. **Layers never overwrite.** What a publisher said, what a rule derived from it and what
   a model inferred are kept apart and ranked; a weaker layer never replaces a stronger
   one, and inferred values are opt-in for the reader.
5. **Deterministic first.** Rules fill what rules can; models are optional, budgeted and
   last (D49, D53). Every rule and model is versioned (D37), so a value can be reproduced
   or recomputed exactly.
6. **Additive.** Existing ids, columns and members do not change; this adds companions to
   them.

## 2. Entities and relations

| Entity | What it is | Identity | Lives in |
|---|---|---|---|
| **Source** | a dataset from a publisher, with its licence, access and cadence | `source_id` | `catalog/sources/` |
| **Record** | one row as a source published it, about a site, a feature or a document | `site_uid`, `feature_uid`, `document_id` (`source_id` plus the publisher's id) | bronze (verbatim), silver (harmonised) |
| **Site** | a place where mining or mineral occurrence is recorded: the golden record resolved from one or more records | `ama_id` | gold sites |
| **Feature** | an individual working or hazard: a shaft, adit, decline, pit, dump | `feature_uid` | gold features |
| **Document** | a report, plan, map or image about a site or region | `document_id` | documents dataset |
| **Region** | a place in the hierarchy country, first-level region, district or field (D67) | ISO 3166 code, then a district id | `regions.json`, boundary layers |
| **Term** | a member of a controlled vocabulary: a commodity, a site kind, a working type, a status | the term's code and its vocabulary's version | `catalog/ontology/` |
| **Observation** | one statement: *this subject has this value for this attribute*, made by a record, a rule or a model | (subject, attribute, basis) | carried as the value model of section 4 |

Relations: a source **publishes** records; a record **asserts** observations; a site
**resolves from** records (its members, `site_members`); a feature **belongs to** a site
(by the source's own reference or by distance) or to none; a document **is about** sites
and regions; a site and a feature **lie in** a region; an observation's value **is** a
term, a quantity with a unit, a date, a text, a position, or a list of those.

The observation is the atom. A gold site is nothing more than the best observation per
attribute chosen from its members' observations by a stated rule, plus derived and
inferred observations about the site itself. Everything in sections 4 to 7 is about
observations; everything a reader filters or searches is an attribute.

## 3. Attributes

Every field of every entity is declared once, in `catalog/ontology/attributes.yaml`. No
attribute exists that is not in the registry, and code reads the registry instead of
naming fields.

```yaml
- id: site_kind                  # the column name everywhere
  entity: site                   # site | feature | document
  label: Kind
  type: term                     # term | terms | number | year | text | texts | position | flag
  vocabulary: site_kind          # for term and terms
  unit: null                     # for number: m, t, g/t ...
  applies_when: always           # or an expression over other attributes (section 4.2)
  survivorship: first_known      # how gold picks among members (section 5.3)
  derivations: [kind_from_name_tokens, kind_from_features]   # rule ids, in order (section 6)
  inferable: true                # a model may propose a value (section 7)
  facet: {control: checklist, order: by_count}    # absent: not a facet
  search: false                  # true: included in text search
  note_kinds: []                 # e.g. [accuracy_m] for position, [band] for depth
```

The registry is the single source for: gold and silver columns, their companions, the
contract test, the facet list and its controls, the search index, the coverage report,
the Data pages and the variables a scale expression may use (`SPEC-INTEREST.md` section
0). Adding an attribute is one entry plus the mappings that feed it.

Attribute groups (the full list is the registry; `SPEC-ATTRIBUTES.md` gives each
attribute's sources and coverage):

- identity and naming: `name`, `alt_names`, `description`
- place: `position`, `country`, `admin1`, `district`
- what it is: `site_kind`, `status`, `is_legacy`, `working_types`, `working_realms`,
  `mining_method`, `deposit_type`
- what was there: `commodity_symbols`, `commodity_groups`, `primary_commodity`
- how big and how deep: `size_class` (with its basis), `depth_m` (minimum and maximum),
  `extent`, workings counts by type (from linked features)
- what came out: `has_production`, production (commodity, quantity, unit, period),
  resources and grade
- when: `discovery_year`, opening and closure years, `era`
- who and what is written: operator, references, report links
- condition: `remediation_status`, hazard notes (features)

## 4. The value model

### 4.1 Logical form

Every value of every attribute is

| Part | Meaning |
|---|---|
| `value` | the value, or the stated absence of one (4.2) |
| `provenance` | `source`: a publisher's record says so. `derived`: a deterministic rule computed it from other values. `inferred`: a model proposed it. `unknown`: nothing says. |
| `confidence` | 0 to 1: how far to trust this value as stated (4.3). Shown as a grade: high (0.8 and over), medium (0.5 to under 0.8), low (under 0.5) |
| `basis` | what produced it: a source and field under a mapping version; or a rule id and version; or a model, prompt and pipeline version. Each basis has a D37 identity |
| `source_ref` | the record it rests on: source, record id, when retrieved, licence. For a derived or inferred value, the records its inputs rest on |
| `notes` | qualifiers the publisher or the rule attached: "position ±500 m per publisher", "depth from text band 20 to 50 m", "approximate" |

### 4.2 Absence is a value

- `unknown`: provenance `unknown`, confidence 0. For a `term`, the value is the
  vocabulary's `UNKNOWN` term (every vocabulary has one); for other types the value is
  null and the provenance says why.
- `not_applicable`: the attribute's `applies_when` is false for this record (depth for a
  mineral occurrence that was never worked; closure year for an operating mine). The value
  is the vocabulary's `NOT_APPLICABLE` term or null; provenance is `derived` (a rule
  decided it), basis is the registry's `applies_when` rule, and the state is recorded in
  the provenance companion as `not_applicable` so readers need not evaluate the rule.
- An empty list is a value only when a source positively says "none"; otherwise a list
  attribute with nothing in it is `unknown`.

So the provenance companion has five codes: `source`, `derived`, `inferred`, `unknown`,
`not_applicable`. The first four are the owner's provenance tags; the fifth is a derived
statement common enough to deserve its own code.

### 4.3 Confidence

Confidence is computed, never typed in by hand per row, and every factor is in a versioned
file.

- **Source values.** The mapping's field confidence (mappings already carry one per
  field: how well the source field's meaning matches the attribute) multiplied by a
  qualifier from the record itself where the publisher gives one: a positional accuracy
  code or metres, an "approximate" or "estimated" flag, a text band in place of a number,
  a compiled-from-literature marker. Qualifier tables are per source in the mapping
  (`qualifiers:`), reviewed like status maps.
- **Derived values.** The rule's declared reliability (section 6) multiplied by the lowest
  confidence among its inputs.
- **Inferred values.** The model's calibrated score for that prompt version on the
  labelled sample (section 7), never above 0.9, multiplied by the lowest input confidence.
- **Corroboration at gold.** When members from independent sources assert the same value,
  the confidence is `1 - product(1 - c_i)` over those members, capped at 0.99; when they
  disagree, the surviving value keeps its own confidence and the disagreement is a note.
  Sources that copy one another (declared in the catalogue as `derived_from`) count once.
- **Unknown** is 0. **Not applicable** takes the confidence of the values its rule read.

### 4.4 Physical form

The logical struct is stored flat, so files stay small, columnar and queryable in SQL,
and existing columns keep their names and types. For an attribute `depth_m`:

| Column | Type | Content |
|---|---|---|
| `depth_m` | as declared | the value (existing columns are unchanged) |
| `depth_m__provenance` | dictionary string | one of the five codes |
| `depth_m__confidence` | float32, 2 decimals | 0 to 1, never null |
| `depth_m__basis` | int32 | key into `basis.json` |
| `depth_m__member` | string | gold only: the `site_uid` of the record the value rests on (null for derived values with several inputs) |
| `depth_m__note` | string | only for attributes that declare `note_kinds` |

- `data/gold/basis.json` (listed in the index) is the dictionary of bases: for each key,
  its kind, the source and field and mapping version, or the rule and version, or the
  model, prompt and pipeline version, and its D37 `analysis_id`. A few hundred entries.
- `source_ref` is resolved, not repeated: `__member` gives the record; the record's
  source gives licence and publisher (`sources.json`); the source's manifest gives when it
  was retrieved. No timestamp is written in a row, so rebuilds stay byte-identical (D37).
- In silver the companions are near-constant within a source's files and cost almost
  nothing after encoding. In gold they vary with membership; the builder measures the
  size of every gold file before and after and reports it, and every file stays under the
  25 MB limit by the existing partitioning.
- The explorer's compact file carries, per facet attribute, the value and a packed byte
  of provenance code and confidence grade; full detail for a site is read from Parquet
  when its drawer opens. The load budgets of `SPEC-UX.md` hold; the builder measures the
  file before and after.
- Downloads (Parquet, CSV) carry the same flat columns. Hugging Face dataset cards list
  the companions once, by rule, not per column.

Inferred values use a parallel set: `depth_m__inferred`, `depth_m__inferred_confidence`,
`depth_m__inferred_basis` (section 7). They never occupy the main columns.

## 5. From records to golden values

### 5.1 Silver: one harmonised record per source record

A mapping line produces a value with provenance `source`, the mapping's confidence and
qualifiers, and a basis naming the source field and mapping version. A mapping line that
reads a field whose meaning *is* the attribute (a class field for kind, a commodity field
for commodities, a state column for region) is `source`. A rule that reaches a value
through other evidence (a quarry inferred from its commodities, a kind from words in the
name, an era from a year) is `derived` and is registered (section 6). Where the source has
nothing, silver writes `unknown`; where `applies_when` is false, `not_applicable`. Silver
never has a missing attribute.

### 5.2 Features and documents

The same model. A feature's `feature_type`, `depth_m`, `remediation_status` and position
carry companions; its link to a site is itself an observation (`link_rule`, distance,
confidence: a publisher's reference is high, nearest-within-250 m is medium and falls with
distance). Counts of features per site by type are derived site attributes.

### 5.3 Gold: survivorship

Each attribute names one rule; members are ordered by (source priority, `site_uid`) as
today.

| Rule | Value | Provenance and confidence |
|---|---|---|
| `first_known` | the first member whose value is known | that member's; corroboration applies |
| `union` | sorted distinct union of members' known lists | the strongest provenance present; confidence is the highest among contributing members at that provenance |
| `anchor` | the anchor's value (position and its accuracy travel together) | the anchor's |
| `min` / `max` | the extreme across members (earliest year, greatest depth) | the member that supplied it |
| `derived_at_gold` | computed from gold attributes (era from the surviving year; group from symbols; counts from linked features) | `derived` |

Order of layers for the main columns: a known `source` value beats a `derived` one beats
`unknown`. A derived value fills only what no member's source value fills. Inferred values
never enter the main columns.

## 6. Derivation rules

`catalog/ontology/derivations.yaml` registers every rule that produces a `derived` value:

```yaml
- id: era_from_discovery_year
  version: 1
  output: era
  inputs: [discovery_year]
  reliability: 0.95
  rule: vocabulary mining_era year bounds
- id: region_from_boundary
  version: 1
  output: admin1
  inputs: [position]
  reliability: 0.98         # multiplied by the position's confidence
  rule: point in first-level boundary polygon (dataset and version named)
- id: kind_from_features
  version: 1
  output: site_kind
  inputs: [feature counts by type]
  reliability: 0.7
  rule: a site with a linked shaft, adit or decline is at least WORKINGS
- id: size_from_production
- id: depth_from_text_band
- id: kind_from_name_tokens
- id: quarry_from_construction_commodities     # SPEC-ONTOLOGY J2
```

A rule is pure, has tests, a version and a D37 identity; changing it without a version
bump fails CI. Reliabilities are hypotheses until checked against a labelled sample, and
are reported with the sample when they are.

## 7. Inferred values

> **Proposed successor (2026-12-21, not built):** the reader's opt-in below, and the default of the
> "Include inferred" toggle in section 8, are superseded by D125: derived and inferred values are shown
> by default with provenance and confidence band, and the toggle is on by default
> ([SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 12.5). Storage, calibration and the spend rules stand.


Optional and last. A model (embedding similarity to a concept, or an answer extracted
from a site's text and documents with retrieval) may propose a value for an attribute
marked `inferable` on records where the main value is `unknown`, or as a second opinion
recorded beside a known value. Rules:

- stored only in the `__inferred` columns, with the model, prompt version, pipeline
  version and calibrated confidence in the basis; never copied into the main column;
- run under D49 and D53: deterministic filters first, tier-1 candidates first, cheapest
  capable model, a hard spend cap, a recorded funnel; prompts designed and reviewed on
  Opus, bulk on Haiku or Sonnet;
- calibrated per prompt version on a labelled sample committed with the prompt; an
  uncalibrated prompt's output is not published;
- the reader opts in ("include inferred values"); the interface then treats an inferred
  value as the value where the main one is unknown, and marks it wherever it appears.

## 8. Facets, search and the reader's controls

Facets are not designed one by one; they are the registry's attributes that declare
`facet`, with these rules for all of them:

- **Unknown is a bucket.** Every facet lists "Unknown" with its count, and "Not
  applicable" where it occurs. Selecting values never hides the fact that records without
  a value exist; excluding Unknown is an explicit choice.
- **Counts** are disjunctive within a facet and conjunctive across facets, as now.
- **Minimum confidence** (one control, default off): with a threshold set, a record
  counts under a facet value only when that value's confidence meets it; otherwise it
  counts under Unknown for that facet. Records are regraded, never dropped.
- **Include inferred** (one toggle, default off): section 7.
- **Controls** come from the attribute's type: `term` and `terms` give a checklist with
  include and exclude; `number` and `year` give a range with a histogram; `flag` gives
  yes, no, unknown; `position` gives region, radius and area.
- **Coverage is stated.** Each facet shows how its values are known: the share that is
  source, derived, inferred and unknown, from `coverage.json`. The note "not in the
  sources yet" is replaced by real numbers per attribute.
- **Search** covers the attributes marked `search`, and a hit reports which attribute
  matched, so the results can show why a record matched.
- **The site drawer** shows, for each attribute, the value, a grade mark, and on demand
  its provenance, basis, source record and notes. An inferred value is visibly different
  from a source value everywhere.
- Scale expressions (`SPEC-INTEREST.md` section 0) may read an attribute's value, its
  provenance and its confidence, so a tier can require, say, a depth known from a source.

## 9. Versions and licences

- **Versions (D37).** A value's basis identifies the mapping version, rule version or
  model and prompt version that produced it; vocabularies carry versions; the edition
  manifest lists schema version, vocabulary versions, the registry version and every
  basis identity in use. Rows hold no run ids or timestamps.
- **Licences attach to sources and follow values.** A value's licence is that of the
  source of the record it rests on. A derived value takes the most restrictive licence
  among its inputs; an inferred value also records the model's licence. The licence gate
  (`SPEC-HF.md`) is applied per value at publication: a public edition contains a site's
  record with only the values whose licences allow it, the others published as `unknown`
  with a note that a restricted source holds a value. Required attribution is generated
  from the sources actually present in the values shown.

## 10. Published files and the contract

Added to `data/gold/index.json`: `attributes` (the registry as JSON), `basis`
(`basis.json`), `coverage` (`coverage.json`: per attribute, per source and per region, the
counts by provenance code and by confidence grade). `docs/SOURCE-ATTRIBUTES.md` and the
Data pages are generated from these.

Contract, in a new `tests/test_uod_contract.py` (the existing data contract test is not
edited; this stands beside it as the features contract does), on the committed data:

1. every attribute in the registry is a column of its entity's gold and silver tables,
   with its companions; no attribute column lacks a registry entry;
2. every provenance is one of the five codes; every confidence is between 0 and 1 and
   not null;
3. `unknown` has confidence 0 and an `UNKNOWN` or null value; a known value never has
   provenance `unknown`;
4. `source` values have a member (gold) and a basis naming a mapping field; `derived`
   values have a basis that is a registered rule at its current version;
5. no main column holds a value whose only support is inferred;
6. `coverage.json` equals a recount of the tables;
7. existing ids, members and the pre-existing columns' values are unchanged by adding
   the companions.

## 11. What follows in the other documents

- `SPEC-ONTOLOGY.md`: its rules and tables stand. Each `harmonise` rule is marked
  `source` or `derived` by section 5.1 (the quarry rule, name-token rules and era are
  derived; class, commodity and size maps are source); `UNKNOWN` outputs become the
  `unknown` state; build steps B2 (silver) and B3 (gold) write the companions from the
  start; `ontology.json` gains provenance counts or is folded into `coverage.json`.
- `SPEC-ATTRIBUTES.md` (in design): lists what each source can supply for each registry
  attribute and the parsing rules; it does not define storage.
- `SPEC-UX.md` section 4: replaced by section 8 here plus the list of facet attributes.
- `SPEC-INTEREST.md`: expressions read values with provenance and confidence.
- `SPEC.md` sections 6, 7 and 9: columns are defined by the registry; survivorship by
  section 5.3; features carry the same model.

## 12. Build order

Each step is one Sonnet medium session and one pull request, releasable on its own.

| Step | Does | Exit |
|---|---|---|
| U1 | `attributes.yaml` for the attributes that exist today (sites and features), `derivations.yaml` with the rules already in use, a small `ama.values` module (codes, confidence arithmetic, corroboration), `basis.json` and `coverage.json` writers, `tests/test_uod_contract.py` | companions on every existing gold and silver column; contract green; existing values, ids and members byte-identical apart from added columns; file sizes reported |
| U2 | SPEC-ONTOLOGY B2 and B3 on this model (kind, commodity symbols and groups, working types and realms, size, era) | the SPEC-ONTOLOGY counts reproduced, with provenance; Unknown buckets counted |
| U3 | explorer: Unknown and Not applicable buckets from the registry, coverage shown per facet, provenance and confidence in the drawer, the minimum-confidence control | smoke test; budgets hold |
| U4 onward | attribute capture per source per `SPEC-ATTRIBUTES.md` (depth and workings first, Queensland first), each adding registry entries, mappings and qualifiers | coverage per attribute per source as that document predicts |
| U-last | inferred values: the first prompt, its sample, calibration, the toggle | a calibrated prompt with its funnel and cost |
