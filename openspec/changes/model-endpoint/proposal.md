# Proposal: model-endpoint

**Status: approved by the owner on 2026-12-30, on one condition.** The first version was approved that day without
LiteLLM as a dependency. This revision follows the owner's question whether a lighter, well maintained and popular
Python adapter exists, and puts Pydantic AI behind our port in place of a provider of our own. The owner said yes to
it the same day, **on condition that the proof of task 1.0 passes**; the yes covers installing the slim package, at its
exact pin, on the iMac when the build starts. **If the proof fails, the change comes back to the owner before anything
else of it is built.** Nothing is built, downloaded or installed yet. Built after `unify-ai` is merged. Which machine is "local" is still open, and holds
nothing up. A paid endpoint still needs the owner's word.

**The proof, 2026-12-30.** Lines 6 and 11 failed: the library rewrites a sub-schema that sits in two places once for
each place, so it could not send our schema to the Claude API and sent `{}` for a part of it to the compatible protocol.
The owner said yes the same day to the library with the workaround: we hand it a copy that shares nothing, and our
client sends no request whose schema is not ours.

## Why

The Unify layer asks a model what columns mean. On the branch `unify-ai` two providers stand behind one port
(`src/minetl/unify/providers/port.py`): `session` and `anthropic`. One provider answers every question, and its address
has to be `https`, so a model on our own machine cannot be named at all. The owner asked that where a model runs, on
our own machine or in a cloud, be a setting behind a router or one API, and that it be specified first.

## What Changes

- **One library calls every API model:** Pydantic AI's slim package (`pydantic-ai-slim`), through its direct request,
  which makes one request and runs no agent. It speaks to the Claude API through Anthropic's own SDK, and to any address
  that offers the OpenAI-compatible chat protocol: a local server, a hosted router, a gateway.
- **Our own `providers/anthropic.py` is replaced by it**, if the proof of task 1.0 passes whole. Then there is one way
  to call an API model, and less code of ours. If the proof fails on any point, nothing more is built and the owner
  is asked ([design.md](design.md), section 1).
- **A route for each kind of question and each look**: an endpoint and a model. A cheap local model can take one and a
  cloud model another. `provider:` and `anthropic:` leave `catalog/unify.yaml`; nothing reads the old form (D174).
- **Ours, and unchanged:** the port, the bounds, the trial, the caps checked before each call at the most it can cost,
  the ledger, one record a call, the rule on addresses, our own check of every answer, the bar, and that changing who
  answers asks nothing again. The library's agents, retries, price table and telemetry are not used.
- **A model's answers go live only after it is scored** on the curated mappings, model by model and revision by revision.

**LiteLLM is still not a dependency**, as approved: its releases on PyPI carried a credential stealer twice in 2026,
and its gateway had ten security advisories in three days of December. A LiteLLM gateway that somebody runs elsewhere
is one more address.

**Milestone:** none of `unify-layer`'s depends on it. **Shows:** `ask` sends each kind of question to the endpoint set
for it, a local one included, under the same caps and with the same record. **Time target:** 6 agent hours.
**Implementer:** Sonnet. **Reviewer:** Opus, for the proof of 1.0, the address rule, the caps and the record.

## How it is shown

| Command | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/unify/test_endpoint_proof.py` | the pass list of task 1.0, every line | 30 s |
| `pytest tests/minetl/rebuild/unify/test_endpoint.py` | every scenario of the delta, with replies replayed in the test's own process; no network, no download | 30 s |
| `python -m minetl.runner ask --dry-run` | names the endpoint and model of each kind and look, and `not scored` beside a model with no score | 20 s |

## Capabilities

### Modified Capabilities

- `unify`: who answers is a route for each kind of question and look; what may be sent where; when a model's answers may be used.

## Impact

`src/minetl/unify/{settings,names,calls,ask}.py`, `src/minetl/unify/providers/**` (`anthropic.py` deleted),
`src/minetl/usage/pricebook.py`, `catalog/unify.yaml`, `catalog/minetl/prices.yaml`, the file of declared tools and
models, `pyproject.toml` and `uv.lock` (`pydantic-ai-slim` with its extras `anthropic` and `openai`, exact; the line
for `anthropic` alone goes), `tests/minetl/rebuild/unify/**`, `docs/guide/{settings,cli,model}.md`, `docs/COSTS.md`, one
ADR. Built only after `unify-ai` is merged.

**Owner decisions touched, none contradicted:** D180 (direct calls, an SDK's own retries off: kept for every
endpoint); D184 (AI for all of the layer, a session first, the SDK by settings: kept, the SDK now behind a library);
D174 (no compatibility layer: the old keys are refused, and no second way to call a model is left); "no lock-in: model
provider behind a narrow port" and "mainstream maintained libraries before our own code" (`openspec/config.yaml`); no
spending without the owner (a paid endpoint is under the same caps, and none is set by this change).

**For the owner:** which machine is "local"; and, as before, a separate yes for any paid call. The iMac is an i5-7500 with 16 GB, and
whether a model that passes the bar runs on it usefully is not measured.
