# Design: the inference layer

**Ask each question once, of the right evidence, and keep the answer.** *What* is asked is kept apart from *how* it is
sent. What the reviews broke in earlier versions is in `review.md`.

"Inference layer" is read as: models that read documents, remarks and plans to give what the source tables lack. The
mapping of source columns is another layer and another change; the owner is asked to confirm this reading (task 0.4).

## 1. Four nouns

| Noun | Is | Lives in |
|---|---|---|
| **question** | what to find in one kind of evidence: a kind of thing, and the attributes of it wanted together | `catalog/questions/<id>.yaml` |
| **answer** | one attribute of one thing found, with the words that say so | the table `answer` |
| **call** | one request to a model: what it asked, the whole reply, what it cost | the table `inference_call` |
| **rule** | which questions, of which sources and types, for how much money | `catalog/questions/rules.yaml` |

A **lesson** is a row of a public list, read as errata are, and belongs to the wording of a question.

```yaml
# catalog/questions/workings.yaml
id: workings                    # fixed; the file may move
version: 1                      # raised only when a different answer would be right
of: passage                     # passage | remark | mention | figure
finds: working                  # a kind of thing in the ontology
gives: [working_type, depth_m]          # its attributes, read together in one pass
only: "text ILIKE '%shaft%' OR text ILIKE '%winze%'"
asks: Which mine workings does this passage describe?

# catalog/questions/rules.yaml
qld_workings: {question: workings, where: "source = 'au_qld_gsq_report_files'", priority: 1, limit: {usd: 2, by: month}}
```

**A question is a pass.** Attributes wanted together are in one question and are read at one time. One wanted later is a
new question, run once by itself, that `finds` the same kind of thing. This is the owner's rule of 22 December, and it
needs no code to group or split requests. Things of different kinds are different
questions, so a report is read once for workings and once for assays (C10). An assay is the same shape: `finds: assay`, `gives: [sample, element, grade,
interval]`.

| Evidence | Is | Shown |
|---|---|---|
| `passage` | a chunk of a document's text | its text; with `with: before`, the passage before it too, marked as context, for a heading or a unit: a label must be in the passage itself |
| `remark` | a text column of a source marked `infer` in its mapping (16 are today) | the text |
| `mention` | a passage that names a site, which S5 left undecided | the passage, the name in question, and the candidates that code found, numbered in the order of their ids |
| `figure` | a figure cut out by S6 | the image and its caption |

## 2. One key

```
ask_key = sha256(question id, question version, exactly what is shown)
```

No title, no document id, no tokenizer. The type of the parent is told with the call, as part of *how*: the lessons need it. A
passage held by two types is read once, under the type of its first parent. Which documents hold the passage is a join, made when reading.

| What changes | Paid for |
|---|---|
| nothing; the work folder is lost | nothing that was published (at most the last 100 calls) |
| a title, a date, a link | nothing |
| a lesson, a wording, a model | nothing, until a rule says `refresh` |
| a question is added | that question |
| `version` is raised | that question |
| a report's text, or how text is cut | the passages whose text is new |
| the vocabulary of an attribute gains a term | nothing; `refresh` if old answers should use it |
| the same passage is in another report | nothing |
| a new site becomes a candidate for a mention | that mention |

`recipe = sha256(wording, lessons, models in order, answer type, reply limit, adapter)` belongs to the question, not to a
reply or a type of document. Each attempt is recorded with it.

**Wanted** = asks with no attempt; or, under a rule that says `refresh`, asks with no attempt of today's recipe. An attempt
that fails its checks counts, so nothing is retried for ever. An old answer stays until a new one passes.

## 3. The work is a query

```sql
WITH asked AS (                -- evidence: kind, source, type, parent, own text and its hash, shown
  SELECT q.id AS question, q.version, q.recipe, r.name AS rule, r.priority, r.refresh, e.parent, e.text_sha256,
         ask_key(q.id, q.version, e.shown) AS ask_key
  FROM rules r JOIN questions q ON q.id = r.question JOIN evidence e ON e.kind = q.of
  WHERE <rule.where on source and type> AND <question.only on the text>)
SELECT * FROM asked k
WHERE NOT EXISTS (SELECT 1 FROM read_by_code c WHERE c.question = k.question AND c.text_sha256 = k.text_sha256)
  AND NOT EXISTS (SELECT 1 FROM attempt a WHERE a.ask_key = k.ask_key AND (NOT k.refresh OR a.recipe = k.recipe))
QUALIFY row_number() OVER (PARTITION BY ask_key ORDER BY priority, parent) = 1
```

`evidence` is one view over the kinds. Each row has its own `source` and `type`, and a `parent`: the document, or for a remark the
source's record, which already names its site. `shown` is built first and is what the key is made of. `attempt`
is a view of `inference_call`: a *finished* check of one ask. A call written down and not answered is none. There is no queue:
the query finds the same work again after any stop.

**Code first.** `read_by_code` lists the passages from which a producer in code has read all that the question gives, with
certainty; they are never sent. A model gets the remainder only (D53, D134). `only` leaves out what cannot hold an answer. Code reads
every number (section 4). A reader of one value gets the source's, then a derived, then an inferred.

## 4. The model points, code reads

A reply is a list of things. Each has a **label** quoted from the text ("No. 2 shaft"), and for each attribute a quote; for a
category, also the term chosen. Where the text says nothing the list is empty, and that is recorded as `not_stated`.

Code then, for each quote:

1. finds it in what was shown, on whole words and numbers, once. Not found, or found twice, fails. A label may
   occur often, and is the one nearest its value;
2. reads the quantity from it with one parser: one value, or a range, with its unit. No unit in the quote needs a second
   quote that gives it. **No unit is ever assumed**, and two candidate values fail;
3. holds it to the attribute's range and vocabulary.

A figure that is not in the evidence cannot pass. One that is misread can: a depth given to the wrong shaft, a bore taken
for a shaft, a wrong category. The examples measure how often (section 6), and the quote stands beside every value.

The parser does not exist. The reviewer ran the present one: it reads nothing from "about 200 ft" and 200 from "1,200
feet deep". It is the first thing built (task 1.1), and the producers in code use it as well.

| Column of `answer` | |
|---|---|
| `ask_key`, `text_sha256`, `question`, `question_version` | what was asked; the hash of the passage by itself joins to every place that holds it |
| `thing`, `label`, `label_span` | which thing in the passage: two questions whose labels overlap in the text mean one thing, and otherwise stay apart |
| `attribute`, `value`, `unit`, `qualifier`, `missing` | the answer |
| `quote`, `span` (or `box`) | the words; a W3C text quote selector |
| `call_id`, `recipe`, `model`, `confidence`, `right`, `tried` | how, and how good (section 6) |
| the common columns | `origin` is always `inferred` |

A remark that names nothing ("Sunk to 30 m") speaks of its own record, and needs no label. The reply to a `mention` is the number of a
candidate: code checks that it is on the list and stores the candidate's id.

**Which site a thing belongs to is a second step.** Code matches the label and the document's links to known sites and
workings. One match is a link with its method and confidence. Several make a `mention`, asked as a question whose answer
is the number of a candidate, which code checks is on the list. None leaves the answer with its document, published and
not attached to a site.

**Terms no model may give.** The ontology gets a mark for terms that judge access or safety (`ACCESSIBLE`, `REHABILITATED`, `REMEDIATED`, `PARTLY_REMEDIATED`), and
the loader refuses a question whose answer could be one. The recorded state and hazards of an opening are a gap (section 7). A model never says that a working can be entered or was made safe.

## 5. Sending and paying

`run` asks as its last stage: the query, then for each question and parent (for remarks, each question and source) **one direct call** with the passages wanted, up
to the reply limit; the reply is written to the store, checked, and the next call is made. A few go at once.

- **A call is written down before it is sent,** at its worst cost, and its real cost replaces that. So calls that go at once each
  see what the others may spend, and a killed one is counted. After a stop the calls in progress are asked again and paid
  twice, a few cents at most (C4). Replies and calls are published every 100 calls and at the end.
- **Two limits, both checked before every call:** the rule's, and one for this layer in a month (USD 10). Research and
  requests of readers have their own, as D133 says.
  What is spent is the sum of `inference_call` for the month. A call is counted beforehand at its worst: the provider's
  free token count and a tenth, at the full input price, and the whole reply limit at the output price.
- **The SDK's own retries are off.** A request that got no answer is counted at its worst and left for the next run. One the
  provider refuses with an error costs nothing, and rests after three.
- **Only a finished reply is read** (`end_turn`). When one is cut short, refused or outside its
  type, its passages are sent again one by one, once. A passage that fails alone goes once to the next model up, if one has
  passed the bar; then its attempt is recorded, and rests. Of a reply with several things, those that pass are published.
- **Two switches:** a rule with a limit, and a key on the machine. `run --dry-run` gives the calls and
  an estimate of the worst cost, offline, and says that it is one.
- **The whole reply is kept,** so a better parser rereads it and pays nothing.
- **A document is data.** The model has no tools; a reply that is not the typed answer is dropped.

The port has two adapters: `api` and `session` (D161). A session is for trying a question before there is a key: its replies
stay in the work folder and are never published.

**Why not the half-price batches of D145.** All the report text stored today costs about USD 1.20 to read once by direct
calls to the cheapest model and 0.60 by batch, before replies. For that, batches bring a reply up to a day later, calls in
flight between runs, a search for lost ones, and an expiry; seven of the review's findings were about these. **The whole library is another matter:** about
2 GB of Queensland report text, some 500 million tokens, is about USD 50 for each question by direct calls and 25 by batch, before
replies, and more than the month's limit either way. Batches come back as an adapter before a rule is widened that far. **D145 names batches, so this is the owner's
decision.**

## 6. How it gets better, and how we know

- **Examples** are of two sets, drawn at random from the evidence a rule would ask. The **test set** (100 values given, and
  at least 50 there to be found) is seen by no prompt, no
  lesson and no correction. The **practice set** is for wording and lessons.
- **Marking is mostly a check, not work.** Where a source already gives a working's depth and we hold its report, the source
  marks the example. For the rest a stronger model proposes and a person accepts or corrects. How many the sources can mark is
  measured first (task 1.3).
- **The bar:** the lower end of the 95% interval (Wilson) of precision is at least 0.80, which needs 88 right of 100; and at
  least 0.70 of what is there is found. The cheapest model that passes is used (D49, D53). If a second or third has to be
  tried on the same test set, 100 fresh examples decide.
- **Confidence** is that lower end, for the question over all types of document, with `right` and `tried` beside it. At 0.80 an answer is in the band
  shown plainly, marked inferred (D111).
- **Testing costs money and has its own rule** with its own limit.
- **A lesson** has a scope, a text and a version. The scope is a path of document types, as `report/annual`, and may name a
  question; one table maps the types in force (`permit-report-annual`) to paths. The question's wording holds its lessons
  under the headings of their types, general first, so an annual report is read by the lessons for `report`, then `report/annual`.
  This is the owner's "documents > document type or tag". There is one wording for a question, so one recipe and one measurement.
- **Lessons learn by themselves, in editions.** `check` proposes lessons from failed checks and errata, in words that quote no document,
  and tries each on the practice set. Those that help are gathered into a new wording, and that is measured once on fresh test
  examples. If it passes the bars and is no worse, it is in force; if not, the old wording stays. Old answers stay. A person can
  strike out a lesson as an erratum, and it is dropped at once: the wording without it was measured before. An edition waits until there are
  100 fresh values, marked by sources or a person. (C5: the owner's decision.)
- **Widening** (D134): a rule widens by an edit of its `where`, with the measured precision, recall and price in the pull request.
- **The funnel is recorded** on every run (D53): evidence, after `where`, after `only`, already answered, sent, passed, cost.

## 7. What it covers, and what stays a gap

| In the current pipeline | Here |
|---|---|
| depth, length and type of workings; digest facts; openings recorded in text | questions |
| which site a report means (P12) | the evidence `mention`, for what rules leave undecided |
| choosing which documents to read (`document_triage`, `document_survey`) | `where` and `only`; no model |
| classes of figures and tables | a question `of: figure` for what the parser is unsure of; it has no quote, so it is measured apart |
| assays and drill logs | questions, once the kind of thing is in the ontology |
| answers already paid for (H6) | land as a source as they are; read into `answer` where question and evidence agree, else kept |

**Not covered. Each stays open in `PARITY.md` and blocks cutover until it has its own change:** plans read into geometry
(P20); ground features read from aerial and laser images (`surface_reading`); one account made of documents, plans, marks and records
(`workings_synthesis`), conflicts between depths, ore against metal tonnes, grouping of unnamed workings; the recorded state and
hazards of openings (`recorded_openings`); a check of links that rules have made (`link_judgement`); prose, dossiers and step by step summaries (P19); posters
(P21); private assessments (P23), since every answer here is published; assisted and deep research with its workflows (D145
tiers 2 and 3, D135, D136); mapping rules proposed by a model (D112).

`inference_call` and the port are made for these to share. The ontology has no `working` or `assay` yet: the mapping layer adds
them, and `depth_m` moves with them. Fill rates by attribute (D125) are published with the funnel.

## 8. What is the framework's, and what is ours

| Part | Whose |
|---|---|
| Text, passages, figures, links, and what is made from answers | CocoIndex steps, as built |
| Finding work, joining | DuckDB |
| Typed replies, token count, price by model | the provider, through its own SDK |
| Edited lists | Hugging Face, as errata (ADR 0010) |
| **The key, the query, the quote check, the two limits** | **ours** |

**Why the model call is not a memoised CocoIndex function.** The engine's memory is a cache we may delete, and what the
engine finds again in published tables it finds by whole parts: one new passage would pay for its part again. An answer
has to be found by itself. So the loop of section 5 is ours, `answer` and `inference_call` are written only by it and only ever
added to or replaced by `refresh`, and CocoIndex takes over from there. It is about a query and a loop. **The rule on
bespoke parts needs the owner's agreement**; it is then ADR 0011.

## 9. To prove first

| Unconfirmed | Test |
|---|---|
| that models quote poor OCR text word for word | the share of quotes found, on 40 passages |
| that the provider's citations are not better than our quotes (they cannot be used with typed replies, but point without error) | both, on the same 40 |
| that many passages in a call do not make answers worse | 1, 5 and 20 to a call |
| that sources can mark examples | how many workings with a depth have a report we hold |

## 10. Left out

Queues, leases, a planner, grants, profiles, a chain for each field, fill modes, a vector store, a prompt or agent framework,
batches, call recovery. Each comes back when something measured asks for it, as its own change. Embeddings: see C1.
