"""The AI port: the only place model work enters minetl (D145, D161).

One contract, the Message Batches shape. A facet's `infer` executor builds `AiRequest`s; an adapter answers them:

* `session`: the requests go to `<root>/ai/requests.jsonl` and a Claude Code agent session writes
  `<root>/ai/responses.jsonl`. Used to test before an API key exists. Answers are `inferred`, `adapter: session`.
* `batch`: the Message Batches API. A stub until `ANTHROPIC_API_KEY` is set: it builds the request parameters and
  refuses to send.

Request line (`requests.jsonl`), the Batches request plus our `meta`:
    {"custom_id": "r-...", "params": {"model", "max_tokens", "system", "messages", "output_config"}, "meta": {...}}
Response line (`responses.jsonl`), the Batches result:
    {"custom_id": "r-...", "result": {"type": "succeeded", "message": {"model", "content": [{"type": "text",
     "text": "<json>"}], "usage": {"input_tokens", "output_tokens"}}}}

A validated answer is memoised in `<root>/ai/answers.jsonl` under (custom_id, adapter, model), so nothing is asked
twice and moving from `session` to `batch` is a change of configuration.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol, cast

import jsonschema
from pydantic import BaseModel, ConfigDict

from minetl.core import telemetry
from minetl.core.errors import MinetlError

SESSION_MODEL = "claude-sonnet-5-5"


class AiNotConfiguredError(MinetlError):
    """The adapter cannot answer: no API key for `batch`."""


class AiRequest(BaseModel):
    """One question. `subject` is the URN of what it is about; `input_hash` pins its input."""

    model_config = ConfigDict(frozen=True)

    subject: str
    input_hash: str
    prompt_version: str
    system: str
    input: str
    output_schema: dict[str, Any]
    max_tokens: int = 1024

    @property
    def custom_id(self) -> str:
        """Valid for the Batches API (`[a-zA-Z0-9_-]{1,64}`): a hash of subject, input hash and prompt version."""
        digest = hashlib.sha256(f"{self.subject}|{self.input_hash}|{self.prompt_version}".encode()).hexdigest()
        return f"r-{digest[:40]}"


class Answer(BaseModel):
    """A validated answer, ready to be imported as `inferred`."""

    model_config = ConfigDict(frozen=True)

    custom_id: str
    adapter: str
    model: str
    output: dict[str, Any]
    input_tokens: int = 0
    output_tokens: int = 0


class Pending(BaseModel):
    """Questions no adapter has answered yet."""

    model_config = ConfigDict(frozen=True)

    custom_ids: tuple[str, ...]
    requests_path: str | None = None


class Answered(BaseModel):
    model_config = ConfigDict(frozen=True)

    answers: dict[str, Answer]
    pending: Pending


def request_line(request: AiRequest, model: str) -> dict[str, Any]:
    """The Message Batches request for `request`, with `meta` that identifies it to us."""
    return {
        "custom_id": request.custom_id,
        "params": {
            "model": model,
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": [{"role": "user", "content": request.input}],
            "output_config": {"format": {"type": "json_schema", "schema": request.output_schema}},
        },
        "meta": {
            "subject": request.subject,
            "input_hash": request.input_hash,
            "prompt_version": request.prompt_version,
        },
    }


def parse_response_line(line: Mapping[str, Any], request: AiRequest, adapter: str) -> Answer | None:
    """The answer in a Batches result line, validated against the request's schema; None when it did not succeed.

    Raises `MinetlError` for a line that claims success and does not satisfy the schema: a wrong answer is never
    imported, and the facet fails with the reason.
    """
    result = cast("Mapping[str, Any]", line.get("result") or {})
    if result.get("type") != "succeeded":
        return None
    message = cast("Mapping[str, Any]", result.get("message") or {})
    blocks = cast("list[Mapping[str, Any]]", message.get("content") or [])
    text = "".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
    try:
        output = cast("dict[str, Any]", json.loads(text))
        jsonschema.validate(output, request.output_schema)
    except (json.JSONDecodeError, jsonschema.ValidationError) as exc:
        raise MinetlError(f"{request.custom_id}: the answer does not satisfy the output schema: {exc}") from None
    usage = cast("Mapping[str, Any]", message.get("usage") or {})
    return Answer(
        custom_id=request.custom_id,
        adapter=adapter,
        model=str(message.get("model") or ""),
        output=output,
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
    )


class AiPort(Protocol):
    """Answers questions. Contract: `submit` returns every answer it has and names the rest as pending.

    Invariants: an answer is validated against its request's schema before it is returned; a question already
    answered by this adapter and model is not asked again. Errors: `AiNotConfiguredError` when the adapter cannot
    answer at all; `MinetlError` for an answer that breaks its schema. Versioning: `adapter` and `model` are
    stamped on every value that comes from an answer.
    """

    @property
    def adapter(self) -> str: ...

    @property
    def model(self) -> str: ...

    def submit(self, requests: Sequence[AiRequest]) -> Answered: ...


class _AnswerCache:
    """`ai/answers.jsonl`: validated answers keyed by (custom_id, adapter, model)."""

    def __init__(self, root: Path) -> None:
        self._path = root / "ai" / "answers.jsonl"

    def load(self) -> dict[tuple[str, str, str], Answer]:
        if not self._path.exists():
            return {}
        answers = (Answer.model_validate_json(x) for x in self._path.read_text().splitlines() if x.strip())
        return {(a.custom_id, a.adapter, a.model): a for a in answers}

    def add(self, answers: Sequence[Answer]) -> None:
        if not answers:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a") as fh:
            for a in answers:
                fh.write(a.model_dump_json() + "\n")


class SessionAdapter:
    """A Claude Code session answers: the requests file out, the responses file back (D161)."""

    adapter = "session"

    def __init__(self, root: Path, model: str = SESSION_MODEL) -> None:
        self._root = root
        self.model = model
        self._cache = _AnswerCache(root)

    @property
    def requests_path(self) -> Path:
        return self._root / "ai" / "requests.jsonl"

    @property
    def responses_path(self) -> Path:
        return self._root / "ai" / "responses.jsonl"

    def submit(self, requests: Sequence[AiRequest]) -> Answered:
        known = self._cache.load()
        answers: dict[str, Answer] = {}
        for r in requests:
            hit = known.get((r.custom_id, self.adapter, self.model))
            if hit is not None:
                answers[r.custom_id] = hit
        todo = [r for r in requests if r.custom_id not in answers]
        if todo and self.responses_path.exists():
            by_id = {r.custom_id: r for r in todo}
            fresh: list[Answer] = []
            for text in self.responses_path.read_text().splitlines():
                if not text.strip():
                    continue
                line = cast("dict[str, Any]", json.loads(text))
                request = by_id.get(str(line.get("custom_id")))
                if request is None:
                    continue
                answer = parse_response_line(line, request, self.adapter)
                if answer is not None:
                    fresh.append(answer.model_copy(update={"model": answer.model or self.model}))
            for a in fresh:  # a session answer costs nothing, but its tokens are metered like an API call's
                attrs = {
                    "gen_ai.system": "anthropic",
                    "gen_ai.request.model": a.model or self.model,
                    "adapter": self.adapter,
                }
                with telemetry.span("gen_ai.chat", **attrs):
                    telemetry.emit("ai.input_tokens", a.input_tokens, "token", model=a.model or self.model)
                    telemetry.emit("ai.output_tokens", a.output_tokens, "token", model=a.model or self.model)
            self._cache.add(fresh)
            answers.update({a.custom_id: a for a in fresh})
            todo = [r for r in todo if r.custom_id not in answers]
        path: str | None = None
        if todo:
            self.requests_path.parent.mkdir(parents=True, exist_ok=True)
            lines = (json.dumps(request_line(r, self.model), sort_keys=True) for r in todo)
            self.requests_path.write_text("\n".join(lines) + "\n")
            path = str(self.requests_path)
        return Answered(
            answers=answers, pending=Pending(custom_ids=tuple(r.custom_id for r in todo), requests_path=path)
        )


class BatchAdapter:
    """The Message Batches API, stubbed behind the port: builds requests, refuses to send until a key exists."""

    adapter = "batch"

    def __init__(self, model: str, api_key: str | None) -> None:
        self.model = model
        self._api_key = api_key

    def build(self, requests: Sequence[AiRequest]) -> list[dict[str, Any]]:
        """The `requests` argument of `client.messages.batches.create`, without our `meta`."""
        lines = [request_line(r, self.model) for r in requests]
        return [{"custom_id": x["custom_id"], "params": x["params"]} for x in lines]

    def submit(self, requests: Sequence[AiRequest]) -> Answered:
        if not self._api_key:
            raise AiNotConfiguredError("ANTHROPIC_API_KEY is not set: the batch adapter is a stub until it is")
        raise AiNotConfiguredError("the batch adapter's transport is not built yet (EN1 follow-up, needs the key)")
