# Tasks: model-endpoint

Approved by the owner, 2026-12-30. Waits for `unify-ai` to be merged. In this order; 1.2 and 1.4 can be built beside each
other. Every test runs on a fake endpoint in the test's own process: no network, no download, no paid call, no install
but the SDK of 1.3.

- [ ] 1.1 Settings: `endpoints`, and a route for each kind of question and look. Files: `unify/settings.py`, `unify/names.py`, `catalog/unify.yaml`. Check: a file with `provider:` or `anthropic:` is refused and names the key; a route to an endpoint that is not listed is refused; the file as shipped asks exactly as before (`test_ask.py` passes unchanged but for its settings).
- [ ] 1.2 The address rule. Files: `unify/providers/address.py`. Check: `http` to loopback and to a private range passes; `http` to a public address, and a name that resolves to one, is refused before anything is sent; a redirect is not followed; `OPENAI_BASE_URL` and `OPENAI_API_KEY` in the environment change nothing.
- [ ] 1.3 The provider `openai` behind the port, with the SDK's retries off. Files: `unify/providers/openai.py`, `providers/__init__.py`, `pyproject.toml`, `uv.lock`. Check: an answer comes back from the fake under each of `schema`, `json` and `none`; one that breaks its schema is refused with the reason under each; with `key_env: null` no credential is in the request; the pull request lists the packages the SDK brought.
- [ ] 1.4 Prices by endpoint and model. Files: `usage/pricebook.py`, `catalog/minetl/prices.yaml`. Check: a model with no row at its endpoint is refused and nothing is written; a row of 0 gives calls that cost 0 and take no lock; the same model name at two endpoints has two prices.
- [ ] 1.5 The most a call can cost, and what it did cost. Files: `unify/providers/openai.py`. Check: the most is never under the cost worked out from the fake's reply, over a set of prompts in several scripts; a reply with no usage leaves a priced call at the most; with no cap left nothing is sent.
- [ ] 1.6 The outcomes: a refusal, a filtered reply, a reply cut short, another model in the reply, a dropped connection. Files: `unify/providers/openai.py`, `unify/names.py`. Check: a test for each row of design section 4.
- [ ] 1.7 The record. Files: `unify/calls.py`. Check: a line of each protocol read back holds every field of design section 4; a line written before this change still reads.
- [ ] 1.8 A model of our own machine names a declared file. Files: `unify/settings.py`, the file of declared tools. Check: a route to a local model with no declared revision is refused; the record of its call has the revision and the SHA-256.
- [ ] 1.9 `ask` hands each question to its route's provider, under one ledger and one lock. Files: `unify/ask.py`, `runner/__main__.py`. Check: two kinds routed to two fakes each reach their own and no other; the caps count both; `ask --dry-run` prints each route.
- [ ] 1.10 The bar. Files: `unify/derive.py` (after `unify-layer` 1.3). Check: an answer of a proposer with no score, below 0.95, or over the share of failed questions is a candidate and changes nothing; a new revision is not scored by the old one's answers.
- [ ] 1.11 The documents: the guide's Settings and CLI pages, `docs/COSTS.md`, an ADR for the protocol and for not taking LiteLLM, and the spec. Check: `test_guide.py`; `openspec validate --all --strict`.
