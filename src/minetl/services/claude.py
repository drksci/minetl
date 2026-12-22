"""The AI port: the only place model work enters minetl (D145, D161).

One contract, the Message Batches shape. A facet's `infer` executor builds `AiRequest`s; an adapter answers them:

* `session`: the requests go to `<root>/ai/requests.jsonl` and a Claude Code agent session writes
  `<root>/ai/responses.jsonl`. Used to test before an API key exists. Answers are `inferred`, `adapter: session`.
* `batch`: the Message Batches API. A stub until `ANTHROPIC_API_KEY` is set: it builds the request parameters and
  refuses to send.

A request may carry `attachments`: images (a page of a scanned report, a plan, an imagery chip) addressed by SHA-256.
Their bytes are part of the question, so their hashes are in `custom_id`. The `batch` adapter embeds them as base64
image blocks; the `session` adapter writes them once to `<root>/ai/attachments/<sha256>.<ext>` and lists the paths in
the request's `meta`, so the session reads the same pixels the API would. A `view` is a picture the answerer fetches
itself at answer time and never stores (a licence that allows reading but not keeping): it carries the request's
parameters, not bytes, and its hash is the hash of those parameters.

Request line (`requests.jsonl`), the Batches request plus our `meta`:
    {"custom_id": "r-...", "params": {"model", "max_tokens", "system", "messages", "output_config"}, "meta": {...}}
Response line (`responses.jsonl`), the Batches result:
    {"custom_id": "r-...", "result": {"type": "succeeded", "message": {"model", "content": [{"type": "text",
     "text": "<json>"}], "usage": {"input_tokens", "output_tokens"}}}}

A validated answer is memoised in `<root>/ai/answers.jsonl` under (custom_id, adapter, model), so nothing is asked
twice and moving from `session` to `batch` is a change of configuration.
"""

from __future__ import annotations

import base64
import fcntl
import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol, cast

import jsonschema
from pydantic import BaseModel, ConfigDict

from minetl.core import telemetry
from minetl.core.errors import MinetlError
from minetl.core.files import write_atomic

SESSION_MODEL = "claude-sonnet-5-5"


class AiNotConfiguredError(MinetlError):
    """The adapter cannot answer: no API key for `batch`."""


IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}


class Attachment(BaseModel):
    """An image that is part of a question. `data` travels with the request and is never serialised into the
    request record; `label` says what it is (`page 3 of cr015690_1`, `aerial 2019 0.2 m, 250 m window`)."""

    model_config = ConfigDict(frozen=True)

    sha256: str
    media_type: str
    label: str
    data: bytes | None = None  # None for a `view`: the answerer fetches it from `view` and keeps nothing
    view: dict[str, Any] | None = None

    def ref(self) -> dict[str, Any]:
        out: dict[str, Any] = {"sha256": self.sha256, "media_type": self.media_type, "label": self.label}
        if self.view is not None:
            out["view"] = self.view
        return out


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
    attachments: tuple[Attachment, ...] = ()
    model: str | None = None  # a question its facet asks of one model; None: the adapter's own

    @property
    def custom_id(self) -> str:
        """Valid for the Batches API (`[a-zA-Z0-9_-]{1,64}`): a hash of subject, input hash, prompt version and the
        attachments' hashes."""
        pictures = ",".join(a.sha256 for a in self.attachments)
        key = f"{self.subject}|{self.input_hash}|{self.prompt_version}" + (f"|{pictures}" if pictures else "")
        key += f"|model={self.model}" if self.model else ""
        digest = hashlib.sha256(key.encode()).hexdigest()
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


_API_UNSUPPORTED = frozenset(
    {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength", "maxItems"}
)


def api_schema(schema: Any) -> Any:
    """The schema as the API's structured outputs accept it: numeric and length constraints removed (they are still
    checked here, against the full schema, when the answer comes back)."""
    if isinstance(schema, dict):
        return {k: api_schema(v) for k, v in cast("dict[str, Any]", schema).items() if k not in _API_UNSUPPORTED}
    if isinstance(schema, list):
        return [api_schema(v) for v in cast("list[Any]", schema)]
    return schema


def request_line(request: AiRequest, model: str, *, embed: bool = False) -> dict[str, Any]:
    """The Message Batches request for `request`, with `meta` that identifies it to us. With `embed`, attachments with
    bytes become base64 image blocks before the text (the API's shape); without, they are only listed in `meta`."""
    content: str | list[dict[str, Any]] = request.input
    if embed and request.attachments:
        blocks: list[dict[str, Any]] = []
        for a in request.attachments:
            if a.data is None:
                continue
            blocks.append({"type": "text", "text": a.label})
            source = {"type": "base64", "media_type": a.media_type, "data": base64.b64encode(a.data).decode()}
            blocks.append({"type": "image", "source": source})
        content = [*blocks, {"type": "text", "text": request.input}]
    meta: dict[str, Any] = {
        "subject": request.subject,
        "input_hash": request.input_hash,
        "prompt_version": request.prompt_version,
    }
    if request.attachments:
        meta["attachments"] = [a.ref() for a in request.attachments]
    return {
        "custom_id": request.custom_id,
        "params": {
            "model": model,
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": [{"role": "user", "content": content}],
            "output_config": {"format": {"type": "json_schema", "schema": api_schema(request.output_schema)}},
        },
        "meta": meta,
    }


def response_line(custom_id: str, output: Mapping[str, Any], model: str) -> dict[str, Any]:
    """A Message Batches result line carrying `output` as the answer (what a session answerer writes)."""
    text = json.dumps(output, ensure_ascii=False)
    message = {
        "model": model,
        "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": 0, "output_tokens": 0},
    }
    return {"custom_id": custom_id, "result": {"type": "succeeded", "message": message}}


def _trimmed(value: Any, schema: Mapping[str, Any]) -> Any:
    """`value` with every string longer than its schema's `maxLength` cut to fit (ending in an ellipsis)."""
    if isinstance(value, str):
        limit = schema.get("maxLength")
        if isinstance(limit, int) and len(value) > limit:
            return value[: max(limit - 1, 0)].rstrip() + "…"
        return value
    if isinstance(value, dict):
        props = cast("Mapping[str, Any]", schema.get("properties") or {})
        return {
            k: _trimmed(v, cast("Mapping[str, Any]", props.get(k) or {}))
            for k, v in cast("dict[str, Any]", value).items()
        }
    if isinstance(value, list):
        items = schema.get("items")
        inner: Mapping[str, Any] = cast("Mapping[str, Any]", items) if isinstance(items, dict) else {}
        return [_trimmed(v, inner) for v in cast("list[Any]", value)]
    return value


def conform(output: Any, schema: Mapping[str, Any]) -> dict[str, Any]:
    """The one validation of a model's answer, for every adapter and for `minetl dossier answer`: over-long strings
    are trimmed to their `maxLength` (the API's structured outputs drop length bounds, `api_schema`), then the answer
    must satisfy the full schema. Raises `jsonschema.ValidationError` with the first fault."""
    fitted = _trimmed(output, schema)
    jsonschema.validate(fitted, schema)
    return cast("dict[str, Any]", fitted)


def parse_response_line(line: Mapping[str, Any], request: AiRequest, adapter: str) -> Answer | None:
    """The answer in a Batches result line, validated against the request's schema (`conform`); None when it did not
    succeed.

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
        output = conform(json.loads(text), request.output_schema)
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
        self.pending: list[str] = []  # the custom ids this adapter left unanswered, in the order it was asked them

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
            hit = known.get((r.custom_id, self.adapter, r.model or self.model))
            if hit is None and r.model:  # the id carries the model asked for; an answerer may have used another
                hit = next((a for k, a in known.items() if k[:2] == (r.custom_id, self.adapter)), None)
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
                    fresh.append(answer.model_copy(update={"model": answer.model or request.model or self.model}))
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
            self.pending += [r.custom_id for r in todo if r.custom_id not in self.pending]
            self._write_pending(todo)
            path = str(self.requests_path)
        return Answered(
            answers=answers, pending=Pending(custom_ids=tuple(r.custom_id for r in todo), requests_path=path)
        )

    def _write_pending(self, todo: Sequence[AiRequest]) -> None:
        """Add `todo` to the pending file. Work items other facets left there stay until they are answered, so
        facets of one stage that run side by side each find their items in the file (a lock serialises writers)."""
        self.requests_path.parent.mkdir(parents=True, exist_ok=True)
        with (self.requests_path.parent / ".requests.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            answered = {key[0] for key in self._cache.load()}
            kept: dict[str, str] = {}
            if self.requests_path.exists():
                for text in self.requests_path.read_text().splitlines():
                    if text.strip():
                        cid = str(json.loads(text).get("custom_id"))
                        if cid not in answered:
                            kept[cid] = text
            for r in todo:
                kept[r.custom_id] = json.dumps(self._line(r), sort_keys=True)
            write_atomic(self.requests_path, "\n".join(kept.values()) + "\n")

    def _line(self, request: AiRequest) -> dict[str, Any]:
        """The request line, its attachments written once by hash beside it and their paths in `meta`."""
        line = request_line(request, request.model or self.model)
        # the full schema, with the bounds the API strips (`api_schema`), so a session answerer checks its answer
        # against what the facet will validate
        line["meta"]["output_schema"] = request.output_schema
        if request.attachments:
            folder = self._root / "ai" / "attachments"
            folder.mkdir(parents=True, exist_ok=True)
            refs: list[dict[str, Any]] = []
            for a in request.attachments:
                ref = a.ref()
                if a.data is not None:
                    path = folder / f"{a.sha256}.{IMAGE_TYPES.get(a.media_type, 'bin')}"
                    if not path.exists():
                        path.write_bytes(a.data)
                    ref["path"] = str(path)
                refs.append(ref)
            line["meta"]["attachments"] = refs
        return line


class BatchAdapter:
    """The Message Batches API, stubbed behind the port: builds requests, refuses to send until a key exists."""

    adapter = "batch"

    def __init__(self, model: str, api_key: str | None) -> None:
        self.model = model
        self._api_key = api_key

    def build(self, requests: Sequence[AiRequest]) -> list[dict[str, Any]]:
        """The `requests` argument of `client.messages.batches.create`, without our `meta`."""
        lines = [request_line(r, r.model or self.model, embed=True) for r in requests]
        return [{"custom_id": x["custom_id"], "params": x["params"]} for x in lines]

    def submit(self, requests: Sequence[AiRequest]) -> Answered:
        if not self._api_key:
            raise AiNotConfiguredError("ANTHROPIC_API_KEY is not set: the batch adapter is a stub until it is")
        raise AiNotConfiguredError("the batch adapter's transport is not built yet (EN1 follow-up, needs the key)")
