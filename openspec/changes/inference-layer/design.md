# Design: the inference layer

**Ask each question once, of the right evidence, and keep the answer.** Everything below follows from keeping two things
apart that the earlier design joined: *what* is asked, and *how* it is sent.

## 1. Five nouns

| Noun | Is | Lives in |
|---|---|---|
| **question** | one thing worth knowing of one kind of evidence, with a typed answer, the ontology attribute it answers, its examples and its bar | `catalog/questions/<path>.yaml` |
| **ask** | a question put to one piece of evidence | nowhere: it is a row of a query |
| **answer** | what came back, checked, with where it was found | the table `answer` |
| **lesson** | something learned that helps a question to be answered | `lessons/lessons.csv`, a public list read like errata |
| **rule** | which questions, where, and for how much money | `catalog/questions/rules.yaml` |

A call to a model is not a noun of the design. It is an envelope: it is recorded for its cost in `inference_call`, and
nothing else depends on which asks shared one.

```yaml
# catalog/questions/document/text/working/depth.yaml
version: 1                      # raised only when a different answer would be right
of: chunk                       # chunk | figure | document; the evidence
answers: working.depth_m        # an ontology attribute: gives the type, unit, range and vocabulary
only: "text ILIKE '%shaft%' OR text ILIKE '%winze%'"   # optional SQL on the evidence: a cheap filter
asks: How deep is each working that this passage describes?
bar: {precision: 0.9, examples: 40}
```

The path is the question's id (`document/text/working/depth`) and the path lessons are inherited along. The type of the
answer is made from the attribute, never written twice.

```python
@dataclass(frozen=True)
class Question:                       # the base class: evidence on one side, an attribute on the other
    id: str; version: int; of: Evidence; answers: Attribute; asks: str; only: str | None; bar: Bar

class Answerer(Protocol):             # the one port; two adapters, `session` and `batch`
    def offers(self) -> Sequence[ModelOffer]: ...                    # model, limits, price; rules can only narrow it
    async def send(self, calls: Sequence[Call]) -> None: ...         # returns once the provider holds them
    async def collect(self) -> AsyncIterator[RawAnswer]: ...         # whatever has finished, known by call id
```

## 2. Two keys

```
ask_key = H(question id, question version, sha256 of the evidence as shown)       WHAT was asked
recipe  = H(model, prompt text, lessons used, answer type)                        HOW it was asked
```

**Only `ask_key` decides whether an answer exists.** `recipe` is a column of the answer.

| What changes | `ask_key` | `recipe` | Paid for |
|---|---|---|---|
| nothing | same | same | nothing |
| a question is added | new, for it alone | | that question |
| a lesson, a wording, a model | same | new | nothing |
| what counts as right (`version`) | new | | that question |
| a report's text | new, for the passages that changed | | those passages |
| the filter `only` lets in more | new, for what it lets in | | those passages |
| the same passage in another report | same | same | nothing: one answer, joined to both |

A rule may say `refresh: true`: its answers with another recipe than today's are asked again, within its limit. The old
answer is replaced when the new one passes its checks, and not before. That is the whole of "roll out a better prompt".

*Evidence as shown* is the passage and a fixed heading (the document's type, title and year), because they are what the
model reads. The evidence of an ask is one passage or one figure. A question `of: document` reads the whole text, and is
for what no single passage can answer. Joining the answers of many passages into one statement about a site is a producer
in code, not a question: a new report then costs only its own passages.

*An answer is not a pure function of its key.* A model may answer differently on another day, or beside other passages.
The first answer that passes its checks is kept as the answer to that key. `call_id` says which call it came in.

## 3. The work to do is a query

```sql
wanted   = rules ⋈ questions ⋈ evidence   WHERE rule.where AND question.only AND the attribute has no source or derived value
asks     = wanted  ANTI JOIN answer USING (ask_key)     -- and, for a rule that says refresh, those of another recipe
```

It is one DuckDB statement over published tables, computed on every run. Nothing is queued, so nothing is lost: a run that
dies, or a state folder that is deleted, changes nothing in it. `not_stated` is an answer, so a passage that says nothing
is asked once. An ask that failed its checks at every model leaves an answer `invalid` with its recipe, and is wanted again
only when the recipe changes.

```yaml
# catalog/questions/rules.yaml
qld_workings:
  ask: [document/text/working]            # a path: every question under it
  where: "state = 'QLD'"                  # SQL over the document and its sites
  limit: {usd: 5, by: month}              # no limit, no asking
```

A question with no rule is asked of nothing. Where two rules want an ask it is one row, charged to the first by name.

## 4. One pass over a document

```
report ─► text ─► chunk ──┐                                  each arrow is a CocoIndex step that is there already (S4, S6)
                figure ───┴─► asks ─► pack ─► send ┈┈► collect ─► check ─► answer ─► attribute tables ─► site, search
                                                                                     (origin = inferred)
```

`pack` is a GROUP BY: the asks of one document and one model make one call, up to a limit of tokens and of questions that
the examples set (section 7). The questions come first in the prompt, in a fixed order, then each passage once with its
number. The provider can then reuse the first part from its cache, and no passage is sent twice in a call. The steps are
joined by stored tables alone, so fetching, reading and asking each go at their own pace.

Code comes first at three points: an ask exists only where no source or rule gave the value; `only` drops evidence that
cannot hold it; and code reads the value (section 5). Embeddings are a fourth, added if task 3.4 shows that words miss
more than one passage in ten that holds an answer.

## 5. The model points, code reads

For text, a model returns for each ask `not_stated`, or one or more of: the passage's number, **a verbatim quote**, and for
a category its term from the vocabulary. It returns no number of its own. Code then

1. finds the quote in that passage (white space aside); not found, the answer fails;
2. reads the value and unit from the quote with the parser the procedural steps use, so "about 200 ft" becomes a number
   with a unit and its qualifier in one place in the code, whoever found it;
3. holds it to the attribute's range and vocabulary.

A made-up figure cannot pass: it would have to be in the document. For a figure the evidence is an image, so the quote is
a transcription and its box; step 1 cannot be done, and its confidence is measured apart (section 7).

| Column of `answer` | |
|---|---|
| `ask_key`, `question`, `question_version` | what was asked |
| `evidence_id`, `span` or `box`, `quote` | where the answer is; a W3C `TextQuoteSelector` or `FragmentSelector` |
| `value`, `unit`, `qualifier`, `missing` | the answer; `missing` gains one value, `not_stated` |
| `confidence`, `confidence_n` | section 7 |
| `recipe`, `model`, `adapter`, `call_id` | how; a PROV activity |
| the common columns | `origin` is always `inferred` |

One ask with several answers (three shafts in a passage) has one row for each, numbered in the order of the text. Answers
stand in their own table and never replace a source or derived value. The order when a reader wants one value is source,
derived, inferred, the same for every attribute, and it is applied where the shared model is built. An erratum can correct
an answer like any record.

The provider's own citations cannot be used with a typed answer (its documentation: the request is refused), which is why
the quote is a field of ours.

## 6. Sending, paying, and coming back after a crash

`run` asks as its last stage: collect what has finished, check it, publish it, then send what is newly wanted, and exit.
The next run collects. Nothing waits for a model.

- **Before:** `run --dry-run` prints for each rule the asks, calls, tokens, and the most it can cost, from the text's
  counted tokens and the largest allowed reply. When a key is set the provider's free counting call replaces the estimate.
- **The limit is kept by reservation.** A call is sent only if the most it can cost fits in what is left of its rule's
  limit; when it is collected its real cost replaces that. The provider's own cap can be passed slightly (its
  documentation), so ours comes first. The price of each model is in the catalogue, with the day it was read.
- **Two switches:** a rule with a limit, and a key on the machine. Without a key `run` uses `session` if told to, and
  otherwise says what waits. Neither is ever set by an agent.
- **After a crash.** `call_id = sha256(its ask keys, recipe)`, 64 hexadecimal characters, which is the longest `custom_id`
  the batch API takes. Before sending, the ids are written beside the run history. A run that finds ids written and not
  confirmed lists the provider's batches made since, waits for those to end, reads their ids, and sends only what is
  not there. Results are kept there for 29 days; a batch not collected by then is asked again, and `status` says so
  from day 7.
- **Outcomes.** `succeeded` is still checked for its stop reason: a reply cut short or refused is not an answer. `errored`,
  `expired` and `canceled` cost nothing and are wanted again. After three failures an ask is `error`, and `status` counts it.
- **The whole reply is kept** in `inference_call`, so a better parser rereads it and nothing is paid twice.
- **A document is data, not instructions.** The model has no tools and no network; its reply can only be the typed answer,
  and a quote must be in the text. The most a hostile document can do is to be misread.

`session` writes the same calls to a file, and reads the same replies from one (D161). Its answers are marked with it, are
measured apart, and are not mixed with those of `batch` when confidence is worked out.

## 7. How it gets better, and how we know

Each question has **examples**: evidence with the right answer, marked by a person, half kept out of the prompt.

- **The model is measured, not chosen.** `check` puts the examples to the models from the cheapest up; the question uses the
  first that reaches its bar. A question that reaches it with none is not asked of anything. An answer that fails its
  checks is asked once more, of the next model up. (D49, D53)
- **Confidence is a measurement.** It is the lower end of the 95% interval (Wilson) of the share of examples that were
  right, for that question, recipe and kind of evidence; `confidence_n` is how many there were. The model's own opinion of
  itself is not asked for.
- **A lesson** has a scope, a text, a status, evidence and a version. A question gets the approved lessons whose scope is a
  whole-segment start of its path, general first: `document`, then `document/text`, then `document/text/working`. This
  is the stemming the owner described, on names we chose, so nothing has to be guessed. Lessons sit after the fixed part of
  the prompt.
- **The loop.** A person corrects an answer with an erratum. The corrected record becomes an example. If a lesson would
  have prevented it, it is proposed; `check` runs the question's examples with and without it; a person approves it if they
  improve. New asks use it. Old answers stay, until a rule says `refresh`. A lesson that code can check becomes a check.
- **Widening** (D134): a rule starts on the exemplar documents. It is widened in a pull request that shows the measured
  precision and the price.

## 8. What it covers, and what waits

| Need in the current pipeline | Here |
|---|---|
| Depth, length, type and date of workings; which site a report means; figure and table classes the parser is unsure of | the first questions |
| Assays, drill logs | later questions, no new code |
| Plans read into geometry (P20) | a question `of: figure` with a structured answer. What joins plans into 3D is code. Its own change |
| Answers already paid for (H6) | land as a source, bytes as they are. They are read into `answer` where the question and evidence are the same, else kept for the pages that cite them. Never thrown away |
| Prose about a site (P19) | **not here.** An answer here is a value and a quote, so our own words are never written by a model, and no sentence can say that a mine is safe or open. Prose needs its own change, with that check |
| Posters (P21), research on the web, chat | not here. The port and the table `inference_call` are theirs to use |
| Private assessments (P23) | a question cannot be private: every answer is published. Its own change |

The rows that say "its own change" are gaps for parity and stay open in `PARITY.md`.

## 9. What is the framework's, and what is ours

From the `cocoindex` skill and its references (v1), and the provider's documentation, read on 2026-12-25.

| Part | Whose |
|---|---|
| Steps, memo, removal of what is no longer declared, batching of CPU work | CocoIndex |
| Finding work, packing, joining | DuckDB, in SQL |
| Typed answers | the provider's structured outputs, from a Pydantic type |
| Half-price asynchronous calls, results by id | the provider's Message Batches, through its own SDK |
| Lists edited without a merge | Hugging Face, as errata (ADR 0010) |
| **The query of section 3, two keys, quote check, reservation, and send now, collect later** | **ours** |

**Why not CocoIndex's own way,** a memoised function that calls the model: it is right for a call that returns in seconds
and may be repeated. Here the reply comes in up to 24 hours, after `run` has gone; and its memory is engine state, which we
may delete, so a lost folder would be paid for. A direct call also costs twice as much. This is the one bespoke part.
**It needs the owner's agreement before building**, and is then ADR 0011. D145 says calls are "memoised by CocoIndex";
this reads it as: never paid twice.

To prove before anything else is built (tasks, group 1):

| Unconfirmed | Test |
|---|---|
| That a batch we did not get an answer for can be found again by listing | stop the process between sending and writing; the next run sends nothing |
| That answers in a call do not get worse as questions and passages are added | the examples at 1, 5 and 20 to a call |
| That a quote is returned verbatim from poor OCR text | the share of quotes found, on 40 marked passages |
| The size of `answer` at one million asks, and the time of the anti join | made-up rows on the iMac |

## 10. What was left out, and why

A ledger, leases, a planner, grants, profiles, fallback chains, fill modes, a vector store, a prompt framework, an agent
framework, a state machine: each had a job in the conversation, and each job is done by a key, a query or a column here.
A sixth noun is added when a real question cannot be written with these five.
