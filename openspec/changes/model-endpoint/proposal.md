# Proposal: model-endpoint

**Status: approved by the owner, 2026-12-30**, without LiteLLM as a dependency. Built after `unify-ai` is merged. Which
machine is "local" is still open, and holds nothing up. A paid endpoint still needs the owner's word. Written 2026-12-30 on the owner's request that where a model runs, on our own machine or in a cloud, be a setting
behind a router or one API, "LiteLLM or similar", and that it be specified first.

## Why

The Unify layer asks a model what columns mean. On the branch `unify-ai` two providers stand behind one port
(`src/minetl/unify/providers/port.py`): `session` and `anthropic`. One provider answers every question, and its address
has to be `https`, so a model on our own machine cannot be named at all.

## What Changes

- **A third provider speaks the OpenAI-compatible chat protocol**, which local servers, hosted routers and gateways
  offer alike. Which of them answers is then an address in the settings.
- **A route for each kind of question and each look**: an endpoint and a model. A cheap local model can take one and a
  cloud model another. `provider:` and `anthropic:` leave `catalog/unify.yaml`; nothing reads the old form (D174).
- **Unchanged:** the bounds, the trial, the caps checked before each call at the most it can cost, one record a call,
  and that changing who answers asks nothing again.
- **A model's answers go live only after it is scored** on the curated mappings, model by model and revision by revision.

**The recommendation differs from the owner's example, and the owner agreed to it (2026-12-30).** LiteLLM is not made a
dependency of ours, as a library or as a gateway we run. Releases of it on PyPI carried a credential stealer twice in
2026, the second time in its official container images too; the machine that runs minetl holds our Hugging Face token
and would hold the model keys. Its gateway had ten security advisories in three days of December 2026, two of them
critical. What it would give us we already have, or need less of: one protocol (the third provider), prices (our price
book), caps (our ledger), a record of each call (ours). And it stays open: a LiteLLM gateway that somebody runs, on
another machine, is one more address that the same provider can be pointed at. The comparison is in
[design.md](design.md), section 1.

**Milestone:** none of `unify-layer`'s depends on it. **Shows:** `ask` sends each kind of question to the endpoint set
for it, a local one included, under the same caps and with the same record. **Time target:** 6 agent hours.
**Implementer:** Sonnet. **Reviewer:** Opus, for the address rule, the caps and the record.

## How it is shown

| Command | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/unify/test_endpoint.py` | every scenario of the delta, on a fake endpoint in the test's own process; no network, no download | 30 s |
| `python -m minetl.runner ask --dry-run` | names the endpoint and model of each kind and look, and `not scored` beside a model with no score | 20 s |

## Capabilities

### Modified Capabilities

- `unify`: who answers is a route for each kind of question and look; what may be sent where; when a model's answers may be used.

## Impact

`src/minetl/unify/{settings,names,calls,ask}.py`, `src/minetl/unify/providers/**`, `src/minetl/usage/pricebook.py`,
`catalog/unify.yaml`, `catalog/minetl/prices.yaml`, the file of declared tools and models, `pyproject.toml` and
`uv.lock` (the `openai` SDK, exact), `tests/minetl/rebuild/unify/**`, `docs/guide/{settings,cli,model}.md`,
`docs/COSTS.md`, one ADR. Built only after `unify-ai` is merged.

**Owner decisions touched, none contradicted:** D180 (direct calls, the SDK's own retries off: kept for every
endpoint); D184 (AI for all of the layer, a session first, the SDK by settings: kept, one more protocol); D174 (no
compatibility layer: the old keys are refused); "no lock-in: model provider behind a narrow port" and "mainstream
maintained libraries before our own code" (`openspec/config.yaml`); no spending without the owner (a paid endpoint is
under the same caps, and none is set by this change).

**For the owner, still open:** which machine is "local". The iMac is an i5-7500 with 16 GB, and
whether a model that passes the bar of section 5 of the design runs on it usefully is not measured.
