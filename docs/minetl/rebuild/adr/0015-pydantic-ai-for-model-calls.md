# ADR 0015: Model APIs are asked through Pydantic AI's direct request

**Status:** the change `model-endpoint`; the owner approved the library on 2026-12-30 on condition that a proof passes, and the
same day said yes to it with the workaround below.

**Context.** Questions go to the Claude API and are to go to any endpoint of the OpenAI-compatible chat protocol, a local
server among them. Both need messages shaped, replies read, usage counted and batches sent.

**Decision.** `pydantic-ai-slim[anthropic]` and `openai`, at exact versions, behind our port (`unify/providers/api.py`): its model
classes and its direct request. What concerns money, keys and addresses is ours: the HTTP client it is given, the caps, the
prices, the record and the check of every answer.

**Not used.** Its agents, tools, output validation and retries, instrumentation, gateway and pricing. An answer is checked by
our code as a session's is, a call is sent once, and a price is from our book.

**What is worked around.** The library rewrites a sub-schema that sits in two places once for each place, so it refused our
schema for the Claude API and sent `{}` for a part of it to the compatible protocol. It is handed a copy that shares nothing,
and our client sends no request whose schema is not the question's. An expected failure in `test_endpoint_proof.py` turns red
when the library mends it: the copy can then go. The library gives the results of a batch all or none, so they are read a line
at a time through Anthropic's SDK.

**Alternatives.** LiteLLM: a proxy or a far larger library that prices, retries and routes by its own rules, which are the parts
we have to own. A provider of our own for each protocol: two sets of request and reply shapes to keep.

**Consequences.** A newer release is taken by a pull request that runs the proof again.
