# Tasks: model-endpoint

Approved by the owner, 2026-12-30, on condition that 1.0 passes. Waits for `unify-ai` to be merged. 1.0 first, alone:
if it fails, nothing else here is built and the owner is asked. Then in this order; 1.2 and 1.3 can be built beside each other. Every
test replays replies in its own process: no network, no download, no paid call, no install but the library of 1.0.

- [x] 1.0 The proof. `pydantic-ai-slim` at one exact version (2.82.0 since the review of 2026-12-30, with `openai` a dependency of its own), and a test that adds no product code. Files: `pyproject.toml`, `uv.lock`, `tests/minetl/rebuild/unify/test_endpoint_proof.py`. The pull request lists the packages that came. **The pass list, each a test, on the library's `FunctionModel` or on its real model classes over a client of ours whose transport replays the vendor's documented reply:**
  1. a direct request makes one request: no second one after a reply that fails, and none after an error, with `max_retries=0`;
  2. a refusal of the Claude API, and a filtered reply of the compatible protocol, come back as a reply or one named error, with the tokens used, and can be told from an answer; a refusal's own words are kept where the reply has them;
  3. a reply cut at its length says so, with what was written so far;
  4. the reply gives the model as the vendor names it, the vendor's id of the reply, and for a router the vendor that answered where the body has it;
  5. tokens in, out, written to the cache and read from it come back from a direct request to the Claude API, the two cache lifetimes apart;
  6. effort, `max_tokens`, a cache point on the shared prompt and a schema for the answer reach the request body of the Claude API as `anthropic.py` sends them today;
  7. tokens are counted before sending through the Claude API's counting endpoint;
  8. a Message Batch is sent and collected, or the pull request says what of today's batches does not come through;
  9. with a client of ours, a redirect is not followed, and `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL` and keys in the environment change nothing;
  10. with the banner off and nothing instrumented, no connection is opened but to the endpoint: none for a version check, a price table or telemetry (sockets are refused in the test);
  11. the schema of an answer is sent enforced, as JSON only, or not at all, as asked.
  Check: all eleven pass, and `anthropic.py`'s own tests still pass untouched. **One that fails: stop and report it; the change goes back to the owner** (design section 1).
  2026-12-30: lines 6 and 11 failed on a shared sub-schema; the owner said yes to a copy of the schema and a check of
  what is sent. Both pass with it, and a test fails when the library mends the fault.
- [x] 1.1 Settings: `endpoints`, and a route for each kind of question and look. Files: `unify/settings.py`, `unify/names.py`, `catalog/unify.yaml`. Check: a file with top-level `provider:` or `anthropic:` is refused and names the key; a route to an endpoint that is not listed is refused; the file as shipped asks exactly as before.
- [x] 1.2 The address rule, and the client that holds it. Files: `unify/providers/address.py`. Check: `http` to loopback and to a private range passes; `http` to a public address, and a name that resolves to one, is refused before anything is sent; with `key_env: null` no credential is in the request.
- [x] 1.3 Prices by endpoint and model. Files: `usage/pricebook.py`, `catalog/minetl/prices.yaml`. Check: a model with no row at its endpoint is refused and nothing is written; a row of 0 gives calls that cost 0 and take no lock; the same model name at two endpoints has two prices.
- [x] 1.4 `providers/api.py`: the one provider of every API endpoint, behind the port, over the library's direct request; `providers/anthropic.py` and the dependency line for `anthropic` alone are deleted. Files: `unify/providers/{api,anthropic,__init__}.py`, `pyproject.toml`, `uv.lock`. Check: the tests of `anthropic.py` pass against `api.py` with only their setup changed, and the pull request lists each test whose promise changed; an answer comes back from a replayed compatible endpoint under each of `schema` and `none`, and one that breaks its schema is refused with the reason under each.
- [x] 1.5 The most a call can cost, and each outcome of design section 4. Files: `unify/providers/api.py`, `unify/names.py`. Check: the most is never under the cost worked out from the reply, over prompts in several scripts; a reply with no usage leaves a priced call at the most; with no cap left nothing is sent; a test for each row of the table.
- [x] 1.6 The record gains its fields. Files: `unify/calls.py`. Check: a line of each provider read back holds every field of design section 4; the calls on record in a copy of the store's `calls.jsonl` load with no line unread, through the one model, and no field is renamed.
- [ ] 1.7 A model of our own machine names a declared file. Files: `unify/settings.py`, the file of declared tools. Check: a route to a local model with no declared revision is refused; the record of its call has the revision and the SHA-256.
  2026-12-30, the first step only: a route over plain `http` names `revision` and `sha256`, else it is refused, and its calls
  record both. Fetching and verifying the files is open: the repository has no file of declared tools yet.
- [x] 1.8 `ask` hands each question to its route's provider, under one ledger and one lock. Files: `unify/ask.py`, `runner/__main__.py`. Check: two kinds routed to two replayed endpoints each reach their own and no other; the caps count both; `ask --dry-run` prints each route.
- [ ] 1.9 The bar. Files: `unify/derive.py` (after `unify-layer` 1.3). Check: an answer of a proposer with no score, below 0.95, or over the share of failed questions is a candidate and changes nothing; a new revision is not scored by the old one's answers.
  Not built, 2026-12-30: `unify/derive.py` comes with `unify-layer` 1.3, which is open.
- [x] 1.10 The documents: the guide's Settings and CLI pages, `docs/COSTS.md`, an ADR for the library, for what of it is not used and for not taking LiteLLM, and the spec. Check: `test_guide.py`; `openspec validate --all --strict`.
