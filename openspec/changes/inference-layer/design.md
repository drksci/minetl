# Design: the inference layer

**Ask each question once, of the right evidence, and keep the answer.** *What* is asked is kept apart from *how* it is
sent. This is the second version; what the reviews broke in the first is in `review.md`.

"Inference layer" is read as: models that read documents, remarks and plans to give what the source tables lack. The
mapping of source columns is another layer and another change; the owner is asked to confirm this reading (task 0.4).

## 1. Four nouns

| Noun | Is | Lives in |
|---|---|---|
| **question** | what to find in one kind of evidence: a kind of thing, and the attributes of it wanted together | `catalog/questions/<id>.yaml` |
| **answer** | one attribute of one thing found, with the words that say so | the table `answer` |
| **call** | one request to a model: what it asked, the whole reply, what it cost | the table `inference_call` |
| **rule** | which questions, of which documents, for how much money | `catalog/questions/rules.yaml` |

A **lesson** is a row of a public list, read as errata are, and belongs to the wording of a question.

```yaml
# catalog/questions/workings.yaml
id: workings                    # fixed; the file may move
version: 1                      # raised only when a different answer would be right
of: passage                     # passage | remark | mention | figure
finds: working                  # a kind of thing in the ontology
gives: [type, depth_m]          # its attributes, read together in one pass
only: "text ILIKE '%shaft%' OR text ILIKE '%winze%'"
asks: Which mine workings does this passage describe?
```

**A question is a pass.** Attributes wanted together are in one question and are read at one time. One wanted later is a
new question, run once by itself, that `finds` the same kind of thing. This is the owner's rule of 22 December, and it
needs no code to group or split requests. An assay is the same shape: `finds: assay`, `gives: [sample, element, grade,
interval]`.

| Evidence | Is | Shown |
|---|---|---|
| `passage` | a chunk of a document's text | its text; with `with: before`, the passage before it too, for a heading or a unit |
| `remark` | a text column of a source marked `infer` in its mapping (16 are today) | the text |
| `mention` | a passage that names a site, which S5 left undecided | the passage and the numbered candidates that code found |
| `figure` | a figure cut out by S6 | the image and its caption |

## 2. One key

```
ask_key = sha256(question id, question version, exactly what is shown)
```

No title, no document id, no tokenizer. Which documents hold the passage is a join, made when reading.

| What changes | Paid for |
|---|---|
| nothing; the work folder is lost | nothing |
| a title, a date, a link | nothing |
| a lesson, a wording, a model | nothing, until a rule says `refresh` |
| a question is added | that question |
| `version` is raised | that question |
| a report's text, or how text is cut | the passages whose text is new |
| the vocabulary of an attribute gains a term | nothing; `refresh` if old answers should use it |
| the same passage is in another report | nothing |

`recipe = sha256(wording, lessons, models in order, answer type, reply limit, adapter)` belongs to the question, not to a
reply. Each attempt is recorded with it.

**Wanted** = asks with no attempt; or, under a rule that says `refresh`, asks with no attempt of today's recipe. An attempt
that fails its checks counts, so nothing is retried for ever. An old answer stays until a new one passes.

## 3. The work is a query

```sql
WITH shown AS (                                    -- one row for each different text
  SELECT q.id AS question, q.version, r.name AS rule, r.priority, r.refresh, q.recipe,
         ask_key(q.id, q.version, e.text) AS ask_key, min(e.document_id) AS document_id
  FROM rules r JOIN questions q ON q.id = r.question
  JOIN evidence e ON e.kind = q.of JOIN document d USING (document_id)
  WHERE <rule.where on document> AND <question.only on evidence>
  GROUP BY ALL)
SELECT * FROM shown s
WHERE NOT EXISTS (SELECT 1 FROM attempt a WHERE a.ask_key = s.ask_key AND (NOT s.refresh OR a.recipe = s.recipe))
QUALIFY row_number() OVER (PARTITION BY ask_key ORDER BY priority) = 1
```

`where` uses the columns of `document` alone. `attempt` is a view of `inference_call`. There is no queue: the query finds
the same work again after any stop.

**Code first** is not in this query, because which working a passage describes is not known until it is read. Code comes
first in three other places: a pattern that reads a value with certainty is a producer, and `only` leaves out what it
read; code reads every number (section 4); and a reader of one value gets the source's, then a derived, then an inferred.

## 4. The model points, code reads

A reply is a list of things. Each has a **label** quoted from the text ("No. 2 shaft"), and for each attribute a quote; for a
category, also the term chosen. Where the text says nothing the list is empty, and that is recorded as `not_stated`.

Code then, for each quote:

1. finds it in what was shown, on whole words and numbers, once. Not found, or found twice, fails;
2. reads the quantity from it with one parser: one value, or a range, with its unit. No unit in the quote needs a second
   quote that gives it. **No unit is ever assumed**, and two candidate values fail;
3. holds it to the attribute's range and vocabulary.

A figure that is not in the evidence cannot pass. One that is misread can: a depth given to the wrong shaft, a bore taken
for a shaft, a wrong category. The examples measure how often (section 6), and the quote stands beside every value.

The parser does not exist. The reviewer ran the present one: it reads nothing from "about 200 ft" and 200 from "1,200
feet deep". It is the first thing built (task 1.1), and the producers in code use it as well.

| Column of `answer` | |
|---|---|
| `ask_key`, `evidence_sha256`, `question`, `question_version` | what was asked; joins to every place that holds the text |
| `thing`, `label`, `label_span` | which thing in the passage: two questions that quote one label at one place mean one thing |
| `attribute`, `value`, `unit`, `qualifier`, `missing` | the answer |
| `quote`, `span` (or `box`) | the words; a W3C text quote selector |
| `call_id`, `recipe`, `model`, `confidence`, `right`, `tried` | how, and how good (section 6) |
| the common columns | `origin` is always `inferred` |

**Which site a thing belongs to is a second step.** Code matches the label and the document's links to known sites and
workings. One match is a link with its method and confidence. Several make a `mention`, asked as a question whose answer
is the number of a candidate, which code checks is on the list. None leaves the answer with its document, published and
not attached to a site.

**Terms no model may give.** The loader refuses a question that gives `working_status`, or any attribute that the ontology
marks as speaking of access or safety. A model never says that a working can be entered or was made safe.

## 5. Sending and paying

`run` asks as its last stage: the query, then for each question and document **one direct call** with the passages wanted, up
to the reply limit; the reply is written to the store, checked, and the next call is made. A few go at once.

- **After a stop,** the calls that were in progress are lost, a few cents at most, and are asked again. Nothing has to be
  recovered from the provider. Replies are published with the run, as other tables are.
- **Two limits, both checked before every call:** the rule's, and one for everything in a month (USD 10, as D133 set).
  What is spent is the sum of `inference_call` for the month. A call is counted beforehand at its worst: the provider's
  free token count and a tenth, at the full input price, and the whole reply limit at the output price.
- **The SDK's own retries are off.** A request that got no answer is counted at its worst and left for the next run.
- **Only a finished reply is read** (`end_turn`). One cut short, refused or outside its type is an attempt that failed, with
  its cost; it goes once to the next model up, then rests.
- **Two switches:** a rule with a limit, and a key on the machine. `run --dry-run` gives the calls and the worst cost.
- **The whole reply is kept,** so a better parser rereads it and pays nothing.
- **A document is data.** The model has no tools; a reply that is not the typed answer is dropped.

The port has two adapters: `api` and `session` (D161). A session is for trying a question before there is a key: its replies
stay in the work folder and are never published.

**Why not the half-price batches of D145.** All the report text stored today costs about USD 1.20 to read once by direct
calls to the cheapest model and 0.60 by batch, before replies. For that, batches bring a reply up to a day later, calls in
flight between runs, a search for lost ones, and an expiry; seven of the review's findings were about these. Batches
come back as an adapter when a month's direct cost makes the half worth it. **D145 names batches, so this is the owner's
decision.**

## 6. How it gets better, and how we know

- **Examples** are of two sets, drawn at random from the evidence a rule would ask. The **test set** (100) is seen by no prompt, no
  lesson and no correction. The **practice set** is for wording and lessons.
- **Marking is mostly a check, not work.** Where a source already gives a working's depth and we hold its report, the source
  marks the example. For the rest a stronger model proposes and a person accepts or corrects. How many the sources can mark is
  measured first (task 1.3).
- **The bar:** the lower end of the 95% interval (Wilson) of precision is at least 0.80, which needs 88 right of 100; and at
  least 0.70 of what is there is found. The cheapest model that passes is used (D49, D53). If a second or third has to be
  tried on the same test set, 100 fresh examples decide.
- **Confidence** is that lower end, for the question and recipe, with `right` and `tried` beside it. At 0.80 an answer is in the band
  shown plainly, marked inferred (D111).
- **Testing costs money and has its own rule** with its own limit.
- **A lesson** has a scope, a text and a version. The scope is a path of the document's own type, as `document/report/annual`,
  and may name a question. A question asked of an annual report gets the lessons for `document`, `document/report` and
  `document/report/annual`, in that order. This is the owner's "documents > document type or tag", on our names. The recipe is then one for each
  question and document type.
- **Lessons learn by themselves.** `check` proposes one from failed checks and errata, tries it on the practice set, and uses it if more
  come out right. Old answers stay and no limit is raised by it. The test set still decides whether the question may go on being
  asked. A person can strike a lesson out, as an erratum. (C5: the owner's decision.)
- **Widening** (D134): a rule widens by an edit of its `where`, with the measured precision, recall and price in the pull request.
- **The funnel is recorded** on every run (D53): evidence, after `where`, after `only`, already answered, sent, passed, cost.

## 7. What it covers, and what stays a gap

| In the current pipeline | Here |
|---|---|
| depth, length and type of workings; digest facts; openings recorded in text (not their state) | questions |
| which site a report means (P12) | the evidence `mention` |
| choosing which documents to read (`document_triage`, `document_survey`) | `where` and `only`; no model |
| classes of figures and tables | a question `of: figure` for what the parser is unsure of; it has no quote, so it is measured apart |
| assays and drill logs | questions, once the kind of thing is in the ontology |
| answers already paid for (H6) | land as a source as they are; read into `answer` where question and evidence agree, else kept |

**Not covered. Each stays open in `PARITY.md` and blocks cutover until it has its own change:** plans read into geometry
(P20); ground features read from aerial and laser images (`surface_reading`); one account made of documents, plans, marks and records
(`workings_synthesis`), and conflicts between depths; prose, dossiers and step by step summaries (P19); posters
(P21); private assessments (P23), since every answer here is published; assisted and deep research with its workflows (D145
tiers 2 and 3, D135, D136); mapping rules proposed by a model (D112).

`inference_call`, the port and the month's limit are made for these to share.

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
