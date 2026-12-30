# Design: model-endpoint

Read for it on 2026-12-30. For LiteLLM and a router: `docs.litellm.ai/docs/simple_proxy` and
`docs.litellm.ai/blog/security-update-march-2026`; the advisories of `github.com/BerriAI/litellm`; OSV `MAL-2026-2144`
and `PYSEC-2026-2`; `openrouter.ai/docs`. For Pydantic AI: PyPI's metadata of `pydantic-ai-slim` 2.85.0; under
`pydantic.dev/docs/ai` the pages on the direct request, messages, exceptions, the OpenAI and Anthropic models, testing,
Logfire and the version policy; the advisories of `github.com/pydantic/pydantic-ai`. Each claim is marked **read** (in
those pages), **reported** (read by the lead or a helper, not by the architect) or **to prove** (task 1.0).

## 1. The ways, compared

| | LiteLLM, as a library or a gateway we run | A hosted router | A provider of ours over the `openai` SDK (approved first) | Pydantic AI's slim package behind our port |
|---|---|---|---|---|
| What it is | one call turned into each vendor's, in our process or in a server that holds the keys | someone else's server, one key | one file of ours a protocol: `anthropic.py` as built, `openai.py` new | a library that makes one request to a model, whichever API it has, and gives one form of reply |
| Brings | 23 required packages (**read**), or a server with a Postgres database (**read**) | nothing | one SDK | 10 required packages, `opentelemetry-api`, a price table (`genai-prices`) and `pydantic-graph` among them, and the two vendors' SDKs as extras (**read**) |
| Known incidents | malicious releases on PyPI in March and October 2026; ten advisories of the gateway in December, two critical (**read**) | not looked for | none looked for | none of a release. The project lists advisories, ten on the first of five pages, of November and December 2026: on its browser tool, MCP apps, realtime sessions, evaluation and harness, one of them high. None read is about a plain request. Not checked version by version (**read**) |
| Maintained | yes | | by the vendor | MIT, about 22,000 stars, 103 releases since 1 July 2026 (**reported**); version 2 with a written policy: no intended break in a minor release, nothing deprecated removed before the next major (**read**). So many releases mean an exact pin |
| Code of ours | a provider, the record, the caps | the same | two providers, about 270 lines each | one provider for both APIs; `anthropic.py` goes |
| Local models, routers, gateways | yes | no | an address | an address: its OpenAI chat model takes a client we build (**read**) |
| The Claude API | yes | by a vendor it picks | as built | through Anthropic's own SDK, with cache points and their two lifetimes, effort, Message Batches and the token-counting endpoint (**read**) |
| Tests with no network | ours | ours | ours | its `TestModel` and `FunctionModel`, and a switch that forbids real requests (**read**) |
| Others weighed | | | | `any-llm-sdk`: smaller, with no documented token counting, test model, cache settings or version policy. `aisuite`: one release since July. `instructor`: 17 required packages, and it is for structured output, not for calling (**reported**) |

**Taken: the fourth, if task 1.0 passes whole** (the owner, 2026-12-30). It is the lightest of the maintained adapters that does what
`anthropic.py` does today, and it leaves one way to call an API model. A hosted router, a local server and a gateway
are addresses under it. LiteLLM stays out, as approved.

**What is used of it, and what is not.** Used: the direct request (`model_request`), which "skip[s] everything else an
agent run does"; the Anthropic model and the OpenAI chat model, each given a client that we build; the reply
(`ModelResponse`: `finish_reason`, `model_name`, `provider_name`, `provider_response_id`, `provider_url`,
`provider_details`, `usage` with the cached tokens). Not used: agents, tools, its retries, its limits on usage, its
price table and `cost()`, its gateway, Logfire.

**Nothing is sent but the question.** `opentelemetry-api` comes as an interface only, and "nothing is sent" unless
instrumentation is switched on (**read**), which we never do. One thing does go out by default: a banner on the first
agent run announces "a daily version check for newer releases" (**read**). It is switched off
(`pydantic_ai.BANNER_ENABLED = False`), and **to prove**: that this stops the check, and that a direct request starts
neither.

**The ruling on `providers/anthropic.py`.** It is replaced, in the same change, when every line of the pass list of
task 1.0 holds. If one fails, nothing more is built and the change goes back to the owner, with the line that failed. What the
architect would then propose is the first version: `anthropic.py` as built, and `providers/openai.py` over the `openai`
SDK for the compatible protocol, with tasks 1.1 to 1.9 as they are. In neither end state are there two ways to call
the same API, and the library is not kept beside a provider of ours.

**What the proof found, 2026-12-30.** Lines 6 and 11 failed: the library's schema walk rewrites one object once for
each place it is in, and `parts.MAYBE` and `parts.TEXT` are in several. **The owner's answer, the same day:** yes, with
the workaround. `providers/api.py` hands the library a fresh copy of the schema on every request, and the client refuses
to send a body whose schema is not the one of the question.

## 2. Settings

One file, as today. `provider:` and `anthropic:` go; a file that still has them is refused and names them.

```yaml
endpoints:                       # who can answer
  session: {provider: session}
  claude:  {provider: anthropic, address: https://api.anthropic.com, key_env: ANTHROPIC_API_KEY, timeout_s: 600}
  # an example only, set by nobody yet:
  # nearby: {provider: openai, address: http://127.0.0.1:8080/v1, key_env: null, timeout_s: 600,
  #          answers: schema, counts_tokens: true, extra: {}}

questions:                       # a route for each kind and look
  vocabulary:
    first:  {endpoint: session}
    second: {endpoint: session}
  table:
    first:  {endpoint: claude, model: claude-haiku-5-5, effort: high, max_tokens: 32000, batch: false}
    second: null
```

```python
class Endpoint(_Part):
    provider: ProviderName                # session | anthropic | openai: the API it speaks. `openai` is new
    address: str | None                   # none for a session
    key_env: str | None                   # the NAME of a variable; never a key. None: no key is sent
    timeout_s: float | None
    answers: Enforced = Enforced.NONE     # openai only: schema | json | none, what the endpoint can be asked to enforce
    counts_tokens: bool = True            # openai only: whether its replies say what was used
    extra: dict[str, JsonValue] = {}      # openai only: sent in the body as it is, for a router's own switches

class Route(_Part):
    endpoint: str                         # a key of `endpoints`, or the load fails and names it
    model: str | None                     # required but for a session
    effort: Effort | None
    max_tokens: int | None
    batch: bool = False                   # anthropic only

class Api:                                # providers/api.py: the one provider of every API endpoint, behind `port.Provider`
    def __init__(self, endpoint: Endpoint, routes: Sequence[Route], prices: PriceBook, model: Model | None = None): ...
    # `model` is the library's: built from the endpoint with a client of ours, or given by a test
```

`ask` works out what is open as today, and hands each question to the provider of its route. The caps and the lock are
one for the run, whatever the number of endpoints. **A changed route asks nothing again:** the key of an answer holds
neither endpoint nor model (design of `unify-layer`, section 5), which stays.

## 3. What may be sent, and where

- **What:** a question as it is made today and nothing else. So only what may already be shown to a model: no row, no
  value of a column that names people, publisher's text as data in its marked block.
- **Plain `http`** only to this machine or a private network: the address the name resolves to, at the moment of
  sending, is loopback or a private range (RFC 1918, RFC 4193). Anything else is `https`. A redirect is not followed.
- **Keys** by the name of an environment variable only. A key is sent to the endpoint that names it and to no other;
  with `key_env: null` no credential is sent.
- **The rule is ours and is held in the client we hand to the library**: the vendor's client is built with the
  address, the key and `max_retries=0`, over an HTTP client that follows no redirect and reads nothing of the
  environment. **To prove:** that the library then asks no other address and reads no `OPENAI_BASE_URL`,
  `ANTHROPIC_BASE_URL` or key of its own accord.
- **A hosted router passes the question on** to a vendor it chooses. What is sent is public data already; the owner
  agrees to a router by setting its address, and the record says which vendor answered where the reply says so.

## 4. Caps, cost and the record

Unchanged, and ours: a call is written at the most it can cost before it is sent; both caps are checked first; one
ledger and one lock a machine. The library prices nothing here.

| Case | What happens |
|---|---|
| a model of our own machine | it has a price row like any other, with `usd: 0` and a `source` that says whose machine. Its calls cost 0, need no key and no cap, and are recorded all the same |
| a model with no price row for its endpoint | refused before anything is written or sent, naming the missing row. Never priced by guess, and never taken as free because the address is local |
| the most a call can cost | for the Claude API, from its token-counting endpoint, as today. Where nothing counts beforehand: the prompt's length in bytes as tokens in (a token is at least a byte), and `max_tokens` out. Crude and never too low |
| a reply that says what was used | the cost is worked out from it, cached tokens at their own prices, and replaces the most |
| a reply that does not, or `counts_tokens: false` | a priced call stays at the most; a free one is 0. The record says that the tokens are not known |
| the endpoint enforces a schema (`answers: schema`) | the question's schema is sent as the API has it |
| it does not (`json`, `none`) | the schema is in the instructions. **Either way the answer is read and checked by our own code, as a session's is**, and one that fails is refused with the reason, at its cost, and tried again up to `tries` |
| the reply is a refusal, or filtered (`finish_reason` is `content_filter`) | recorded as a refusal with its cost; not tried again in this run. Which of the two it was is kept from `provider_details` where the reply says so |
| the reply is cut at its length (`length`) | tried once more with twice the room, as today |
| the reply names another model than the route's | recorded, and not used: a score belongs to one model |

**The price book** gains the endpoint: a row prices a model at an endpoint, so one model's name at two addresses is two
rows.

**The record of a call is one form, and lines on record are read as they are.** `provider` keeps its meaning and its
values, and gains `openai`. Added, each empty on a line that was written before: the endpoint's name; the host of the
address; the model as set, beside the model as the reply names it; the vendor, the reply's id and what else the reply
says of itself; the settings that change an answer (effort, `max_tokens`, `extra`); whether the schema was enforced;
and, for a model of our own, the revision and SHA-256 of its declared file and the declared version of the server. So
an answer leads to the exact model that gave it. **This is not a compatibility layer (D174):** `calls.jsonl` is
recorded input, kept like a stored original, and what was asked is not asked again. D174 rebuilds published tables
from such inputs; it does not ask that the inputs be thrown away. No field is renamed and no second reader is written.

## 5. The bar for a model

A proposer is one model at one revision behind one endpoint, with the settings that change its answers. The rule of
`unify-layer` (design section 5) holds for each: its changes are applied by themselves only while its measured
precision is 0.95 or more, the trial passes and a second look agrees.

- **Before any answer of a new proposer is used**, it answers the questions of the curated sources, one source left out
  in turn, and of the two held-out sources, and is scored by group as today. Until then, and below the bar, its answers
  are recorded and are candidates: shown, not used.
- **It must also answer.** More than one in twenty of those questions refused, unread or failing their checks, and it
  is not used. The figure is a starting point, to be set from the first scores.
- **A new revision of the file, or another quantisation, is another proposer** and is scored again.
- **As a second look** a model below the bar may still be asked: agreement never decides use (design section 5).
- Scoring a local model costs nothing. Scoring a paid one is under the caps like any other asking.

## 6. Tools, libraries and model files

Every one is declared in the repository at an exact version or revision, and fetched by a command.

| What | Declared | Fetched by |
|---|---|---|
| `pydantic-ai-slim[anthropic,openai]` | `pyproject.toml`, at one exact version (`==`), hashed with all it brings in `uv.lock`. A newer release is taken by a pull request that runs the proof of 1.0 again | `uv sync --frozen` |
| a local server, when one is chosen | the repository's file of declared tools: name, version, address of the release, SHA-256, licence | that file's command |
| a model file, when one is chosen | the same file: repository, revision, file name, SHA-256, size, licence | the same |

This change chooses neither a server nor a model and fetches nothing. A route that names a model of our own machine
which has no declared revision is refused. **Unconfirmed:** the name of that file and of its command, which the rule's
own change sets; task 1.7 uses them and adds no second mechanism.

## 7. Not in this change

Choosing a local server or model; a machine to run it; streaming; tools given to a model; agents; embeddings; batches
for the `openai` protocol; any change to the questions, the trial or the bounds.
