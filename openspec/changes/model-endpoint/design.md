# Design: model-endpoint

Read for it on 2026-12-30: `unify-ai` (`providers/port.py`, `settings.py`, `spending.py`, `calls.py`, `catalog/unify.yaml`);
`docs.litellm.ai/docs/simple_proxy` and `docs.litellm.ai/blog/security-update-march-2026`; the advisories of
`github.com/BerriAI/litellm`; PyPI's metadata of `litellm` 1.116.0; OSV `MAL-2026-2144` and `PYSEC-2026-2`;
`openrouter.ai/docs` (structured outputs, the API overview). Each claim below is marked **read** (in those pages) or
**unconfirmed**, with what settles it.

## 1. Four ways, compared

| | LiteLLM as a library | LiteLLM as a gateway, in a process of its own | A hosted router | A provider of ours for the OpenAI-compatible protocol |
|---|---|---|---|---|
| What it is | a Python package in our process that turns one call into each vendor's | a server we run that offers the OpenAI-compatible API and holds the vendors' keys | someone else's server that does the same, with one key | one file behind our port, as `anthropic.py` is, with the official `openai` SDK |
| New in our process | 23 required packages, `boto3`, `tokenizers`, `huggingface-hub` and `aiohttp` among them (**read**: PyPI) | nothing; it needs a Postgres database (**read**: its setup steps) and a container | nothing | one SDK; its HTTP library is already here with the Anthropic SDK |
| Holds our secrets | it runs where the Hugging Face token is | every model key, in one place | one key of theirs | only the key of the endpoint a call goes to |
| Known incidents | malicious releases on PyPI: 1.82.7 and 1.82.8 on 24 March 2026 (**read**: the project's own notice), 1.107.0 on 21 October 2026 (**read**: OSV; the project's statement as reported) | the October release was in the official container images too (as reported). Ten advisories of 16 to 18 December 2026, two critical: taking over the admin without a key, and reading the gateway's credentials (**read**) | not looked for | none looked for; one vendor's SDK, already of the kind we use |
| Local models | yes | yes | no | yes: a local server is an address |
| Cost and caps | its own price table and budgets | its own, in its database | reports the cost of each call (**read**) | our price book and ledger, as built |
| Enforced structured answers | passes it on | passes it on | some endpoints only; a request can require it (**read**) | says for each endpoint what it can; our own check of the answer decides either way |
| What we would still write | a provider behind the port, the record, the caps | the same provider as the fourth column | the same provider as the fourth column | that provider |

**Recommended: the fourth.** The second and third are then addresses that it can be pointed at, by settings, without a
line of code; the first is not taken. The reasons are in the proposal. A pinned and hashed lock file would have kept
both bad releases out unless the pin was moved inside the hours they were live, so the case against the library is the
size of what it brings into the process that holds our token, for work we do not need done.

**Why the SDK and not a request of our own:** `openspec/config.yaml` puts a mainstream library before our code. It
reads replies, errors and streams that we would otherwise parse. Its own retries are off, as D180 has them, and it is
loaded only when a route names this protocol. **Unconfirmed:** its required packages at the version taken; the task
that adds it lists them in the pull request.

## 2. Settings

One file, as today. `provider:` and `anthropic:` go; a file that still has them is refused and names them.

```yaml
endpoints:                       # who can answer
  session: {protocol: session}
  claude:  {protocol: anthropic, address: https://api.anthropic.com, key_env: ANTHROPIC_API_KEY, timeout_s: 600}
  # an example only, set by nobody yet:
  # nearby: {protocol: openai, address: http://127.0.0.1:8080/v1, key_env: null, timeout_s: 600,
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
    protocol: Protocol                    # session | anthropic | openai, a name in `unify/names.py`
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

def provider_of(endpoint: Endpoint, ...) -> Provider   # one provider an endpoint; `ask` gives each open question to its route's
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
  with `key_env: null` no credential is sent. What the environment says of another address or key (`OPENAI_BASE_URL`,
  `OPENAI_API_KEY` and the like) is not used, as for `anthropic` today.
- **A hosted router passes the question on** to a vendor it chooses. What is sent is public data already; the owner
  agrees to a router by setting its address, and the record says which vendor answered where the reply says so.

## 4. Caps, cost and the record

Unchanged: a call is written at the most it can cost before it is sent; both caps are checked first; one ledger and one
lock a machine.

| Case | What happens |
|---|---|
| a model of our own machine | it has a price row like any other, with `usd: 0` and a `source` that says whose machine. Its calls cost 0, need no key and no cap, and are recorded all the same |
| a model with no price row for its endpoint | refused before anything is written or sent, naming the missing row. Never priced by guess, and never taken as free because the address is local |
| the most a call can cost, where nothing counts tokens beforehand | the prompt's length in bytes as tokens in (a token is at least a byte), and `max_tokens` out. Crude and never too low |
| a reply that says what was used | the cost is worked out from it and replaces the most |
| a reply that does not, or `counts_tokens: false` | a priced call stays at the most; a free one is 0. The record says that the tokens are not known |
| the endpoint enforces a schema (`answers: schema`) | the question's schema is sent as the protocol has it |
| it does not (`json`, `none`) | the schema is in the instructions. **Either way the answer is read and checked by our own code, as a session's is**, and one that fails is refused with the reason, at its cost, and tried again up to `tries` |
| the reply is a refusal, or filtered | recorded as a refusal with its cost; not tried again in this run |
| the reply is cut at its length | tried once more with twice the room, as today |
| the reply names another model than the route's | recorded, and not used: a score belongs to one model |

**The price book** gains the endpoint: a row prices a model at an endpoint, so one model's name at two addresses is two
rows. **The record of a call** gains: the endpoint's name and protocol; the host of the address; the model as set and
the model as the reply names it; the vendor, the reply's id and its fingerprint where the reply gives them; the
settings that change an answer (effort, `max_tokens`, `extra`); whether the schema was enforced; and, for a model of
our own, the revision and SHA-256 of its declared file and the declared version of the server. So an answer leads to
the exact model that gave it.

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
| the `openai` SDK | `pyproject.toml`, exact and hashed in `uv.lock` | `uv sync --frozen` |
| a local server, when one is chosen | the repository's file of declared tools: name, version, address of the release, SHA-256, licence | that file's command |
| a model file, when one is chosen | the same file: repository, revision, file name, SHA-256, size, licence | the same |

This change chooses neither a server nor a model and fetches nothing. A route that names a model of our own machine
which has no declared revision is refused. **Unconfirmed:** the name of that file and of its command, which the rule's
own change sets; task 1.8 uses them and adds no second mechanism.

## 7. Not in this change

Choosing a local server or model; a machine to run it; streaming; tools given to a model; embeddings; batches for the
`openai` protocol; any change to the questions, the trial or the bounds.
