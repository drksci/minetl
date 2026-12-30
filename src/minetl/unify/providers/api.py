"""The one provider of every API endpoint, over Pydantic AI's direct request (`model-endpoint`).

The Claude API and any address that offers the OpenAI-compatible chat protocol. The library shapes and reads the
messages; everything that concerns money, keys and addresses is ours: the client it is given, the schema that is sent,
what a call can cost and what it did. A reply is read only when it ended as a whole. One that was refused, filtered or
cut off is billed, and recorded so.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Callable, Coroutine, Iterator, Sequence
from decimal import Decimal
from http import HTTPStatus
from typing import Any, NamedTuple, cast

import anthropic
import httpx2
import openai
from pydantic import TypeAdapter
from pydantic_ai import direct
from pydantic_ai.exceptions import ModelHTTPError, UserError
from pydantic_ai.messages import CachePoint, ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
from pydantic_ai.models.batch import Batch, BatchRequest, BatchResult
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.output import OutputObjectDefinition
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from minetl.unify.calls import Call
from minetl.unify.names import CallState, Enforced, ProviderName
from minetl.unify.parts import Json
from minetl.unify.providers.address import AddressError, http_client
from minetl.unify.providers.port import RefusedQuestionError, StopAskingError
from minetl.unify.questions import SCHEMAS, blocks, instructions, read_answer
from minetl.unify.settings import Endpoint, Route, Settings
from minetl.usage.pricebook import PriceBook

INPUT, OUTPUT = "ai.input_tokens", "ai.output_tokens"
CACHE_READ, CACHE_WRITE, CACHE_WRITE_1H = "ai.cache_read_tokens", "ai.cache_write_tokens", "ai.cache_write_1h_tokens"
LONG_WRITE = "ephemeral_1h_input_tokens"  # of a reply's usage
BATCH_SHARE = Decimal("0.5")  # of each price (pricing page, 2026-12-28)
COUNT_MARGIN = Decimal("1.1")  # the free count is an estimate
# tokens of a chat template beside the text, where no endpoint counts them: far above any there is
TEMPLATE_ROOM = 1000
# how a reply that is whole says that it ended
WHOLE = {ProviderName.ANTHROPIC: "end_turn", ProviderName.OPENAI: "stop"}
_STATES = {"content_filter": CallState.DECLINED, "length": CallState.CUT_SHORT}  # the library's words
ENDED = "ended"  # a batch
SUCCEEDED, ERRORED, INVALID_REQUEST = "succeeded", "errored", "invalid_request_error"  # a request of a batch
# How the message of a 400 starts when a spend limit is reached (docs, rate limits). It has no code of its own.
LIMIT_REACHED = "You have reached your specified"
# the SDKs put these over their own headers, the key among them
HEADERS_ENV = {ProviderName.ANTHROPIC: "ANTHROPIC_CUSTOM_HEADERS", ProviderName.OPENAI: "OPENAI_CUSTOM_HEADERS"}
_NO_KEY = "none-is-sent"  # the SDKs are not built without one, and our client takes the header off
_SENDS = ("/messages", "/chat/completions", "/batches")  # where a body carries the schema to be enforced
_OF_THE_QUESTION = {400, 413, 422}  # invalid, too large, or not to be processed: the next question can be well
OVERLOADED = 529
_BATCH = TypeAdapter(Batch)
type _Client = anthropic.AsyncAnthropic | openai.AsyncOpenAI


class SchemaError(RuntimeError):
    """The schema of an answer would not arrive as it is."""


def enforced(schema: Json) -> ModelRequestParameters:
    """An answer of this schema, enforced by the endpoint."""
    # a copy with no object in two places: the library rewrites such a one once for each place, and sends `{}`
    copy: Json = json.loads(json.dumps(schema))
    return ModelRequestParameters(output_mode="native", output_object=OutputObjectDefinition(json_schema=copy))


def schemas_in(body: Json) -> list[Any]:
    """Every schema that a request's body asks to be enforced, in the order of the body."""
    if "requests" in body:  # a batch
        return [s for r in cast("list[Json]", body["requests"]) for s in schemas_in(r["params"])]
    found: list[Any] = []
    if form := cast("Json", body.get("output_config") or {}).get("format"):
        found.append(cast("Json", form).get("schema"))
    if form := cast("Json", body.get("response_format") or {}).get("json_schema"):
        found.append(cast("Json", form).get("schema"))
    return found


def check_schemas(content: bytes, expected: Sequence[Json]) -> None:
    """Raise unless a request's body carries exactly the schemas that it is to carry: it is then not sent."""
    if schemas_in(json.loads(content)) != list(expected):
        raise SchemaError("the schema of the answer would not arrive as it is: nothing was sent")


class _Request(NamedTuple):
    """One question as the library takes it."""

    messages: list[ModelMessage]
    settings: ModelSettings
    parameters: ModelRequestParameters


class Api:
    """The provider of one endpoint."""

    def __init__(self, settings: Settings, prices: PriceBook, endpoint: str) -> None:
        self._settings, self._prices, self._endpoint = settings, prices, endpoint
        self._said: Endpoint = settings.endpoints[endpoint]
        self._expected: list[Json] = []  # the schemas of the request that is being sent

    @property
    def name(self) -> ProviderName:
        return self._said.provider

    @property
    def _routes(self) -> list[Route]:
        return [route for _, _, route in self._settings.routes() if route.endpoint == self._endpoint]

    def _meters(self) -> Iterator[tuple[str, str]]:
        """Every meter and model that a route here can be billed by, the ones that must have a price first."""
        for route in self._routes:
            assert route.model is not None
            yield INPUT, route.model
            yield OUTPUT, route.model
            if self.name == ProviderName.ANTHROPIC:
                yield CACHE_WRITE, route.model
                yield CACHE_READ, route.model
                if route.batch:
                    yield CACHE_WRITE_1H, route.model

    @property
    def is_paid(self) -> bool:
        """Whether anything here has a price above nothing. A price that is not known is taken to be one."""
        prices = [self._prices.price_of(meter, model, self._endpoint) for meter, model in self._meters()]
        return any(price is None or price.usd > 0 for price in prices)

    def ready(self) -> None:
        for meter, model in self._meters():
            if self._prices.price_of(meter, model, self._endpoint) is None:
                raise StopAskingError(
                    f"catalog/minetl/prices.yaml has no price of {meter} for {model} at `{self._endpoint}`: "
                    "nothing was sent"
                )
        self._build()

    def _build(self) -> _Client:
        """A client for one piece of work: its connections belong to the loop that the work runs on."""
        said = self._said
        assert said.address is not None and said.timeout_s is not None
        key = None
        if said.key_env is not None:
            key = os.environ.get(said.key_env)
            if not key:
                raise StopAskingError(f"{said.key_env} is not set: nothing was sent and nothing was spent")
        if os.environ.get(headers := HEADERS_ENV[self.name]):
            raise StopAskingError(f"{headers} is set, and could replace the key: unset it. Nothing was sent")
        client = http_client(said, self._check)
        # an address and a key that are given are the only ones: the SDK then reads neither from the environment. The
        # key is said again as a header, so that nothing of the environment can replace it.
        if self.name == ProviderName.ANTHROPIC:
            return anthropic.AsyncAnthropic(
                api_key=key or _NO_KEY,
                base_url=said.address,
                max_retries=0,  # D180: no retries
                timeout=said.timeout_s,
                http_client=client,
                default_headers={"X-Api-Key": key or _NO_KEY},
                open_telemetry=False,
            )
        unsaid: Any = {"OpenAI-Organization": openai.Omit(), "OpenAI-Project": openai.Omit()}
        return openai.AsyncOpenAI(
            api_key=key or _NO_KEY,
            base_url=said.address,
            max_retries=0,
            timeout=said.timeout_s,
            http_client=client,
            default_headers={**unsaid, "Authorization": f"Bearer {key or _NO_KEY}"},
        )

    async def _check(self, request: httpx2.Request) -> None:
        if request.method == "POST" and request.url.path.endswith(_SENDS):
            check_schemas(request.content, self._expected)

    def _model(self, name: str, client: _Client | None = None) -> Model:
        client = client or self._build()
        if isinstance(client, anthropic.AsyncAnthropic):
            return AnthropicModel(name, provider=AnthropicProvider(anthropic_client=client))
        # `max_tokens` is what the servers of this protocol know: one that does not would have no cap
        return OpenAIChatModel(
            name,
            provider=OpenAIProvider(openai_client=client),
            profile=OpenAIModelProfile(openai_chat_supports_max_completion_tokens=False),
        )

    def _run[T](self, work: Callable[[_Client], Coroutine[Any, Any, T]]) -> T:
        async def opened() -> T:
            async with self._build() as client:
                return await work(client)

        return asyncio.run(opened())

    def goes_together(self, call: Call) -> bool:
        return self._settings.route_for(call.kind, call.look).batch

    # ---- what is sent

    def _request(self, call: Call) -> _Request:
        if call.model is None or call.max_tokens is None:
            raise ValueError(f"{call.id}: no model is set")
        lists, evidence = blocks(call.question)
        system, schema = instructions(call.kind), SCHEMAS[call.kind]
        if self.name == ProviderName.ANTHROPIC:
            assert call.effort is not None
            ttl = "1h" if self.goes_together(call) else "5m"
            part = UserPromptPart([lists, CachePoint(ttl=ttl), evidence])
            settings: ModelSettings = AnthropicModelSettings(
                max_tokens=call.max_tokens, anthropic_effort=call.effort.value
            )
            parameters = enforced(schema)
        else:
            settings = OpenAIChatModelSettings(max_tokens=call.max_tokens, openai_include_unmapped_response_data=True)
            if call.effort is not None:
                settings["openai_reasoning_effort"] = call.effort.value
            if self._said.extra:
                settings["extra_body"] = dict(self._said.extra)
            match self._said.answers:
                case Enforced.SCHEMA:
                    parameters = enforced(schema)
                case Enforced.JSON:
                    parameters = ModelRequestParameters(output_mode="prompted", prompted_output_template=False)
                case Enforced.NONE:
                    parameters = ModelRequestParameters()
            if self._said.answers != Enforced.SCHEMA:  # not enforced, so said
                system += f"\n\nAnswer with one JSON object and nothing else, of this schema:\n{json.dumps(schema)}"
            part = UserPromptPart(lists + evidence)  # one text: not every server takes a list of them
        return _Request([ModelRequest(parts=[part], instructions=system)], settings, parameters)

    def _schemas(self, parameters: ModelRequestParameters) -> list[Json]:
        found = parameters.output_object
        return [found.json_schema] if found else []

    # ---- what it costs

    def _usd(self, meter: str, tokens: Decimal | int, model: str) -> Decimal:
        # a cache that has no price of its own is counted as input
        if self._prices.price_of(meter, model, self._endpoint) is None and tokens == 0:
            return Decimal(0)
        found = meter
        if meter in (CACHE_READ, CACHE_WRITE) and self._prices.price_of(meter, model, self._endpoint) is None:
            found = INPUT
        cost = self._prices.cost(found, float(tokens), model, self._endpoint)
        if cost is None:
            raise StopAskingError(f"catalog/minetl/prices.yaml has no price of {meter} for {model}")
        return cost

    def _count(self, call: Call) -> Decimal:
        """The tokens that the call reads, or more."""
        request = self._request(call)
        if self.name == ProviderName.ANTHROPIC:

            def count(client: _Client) -> Coroutine[Any, Any, Any]:
                model = self._model(cast("str", call.model), client)
                return model.count_tokens(request.messages, request.settings, request.parameters)

            try:
                usage = self._run(count)
            except Exception as exc:
                if _is_of_the_question(exc):
                    raise RefusedQuestionError(_why(exc)) from None
                raise self._stop(exc) from None
            return Decimal(usage.input_tokens)
        # no count to ask for: a token is at least a byte of what is sent
        turn = cast("ModelRequest", request.messages[0])
        sent = [str(cast("UserPromptPart", turn.parts[0]).content), turn.instructions or ""]
        sent += [json.dumps(s) for s in self._schemas(request.parameters)]
        return Decimal(sum(len(text.encode()) for text in sent) + TEMPLATE_ROOM)

    def most(self, call: Call) -> Decimal:
        counted = self._count(call)
        if counted > self._settings.max_input_tokens:
            raise ValueError(f"{counted} tokens to read, and {self._settings.max_input_tokens} are allowed")
        assert call.model is not None and call.max_tokens is not None
        is_batch = self.goes_together(call)
        dearest = INPUT
        if self.name == ProviderName.ANTHROPIC:
            dearest = CACHE_WRITE_1H if is_batch else CACHE_WRITE
            counted *= COUNT_MARGIN
        cost = self._usd(dearest, counted, call.model) + self._usd(OUTPUT, call.max_tokens, call.model)
        return cost * BATCH_SHARE if is_batch else cost

    # ---- what came back

    def _read(self, call: Call, response: ModelResponse) -> Call:
        """A reply with its real cost, and its answer if it is one. One that cannot be read, however it is spoilt, is
        counted at the most, and the next is asked."""
        try:
            return self._read_whole(call, response)
        except StopAskingError:
            raise
        except Exception as exc:
            return call.ended(CallState.BROKEN, reason=f"the reply cannot be read: {type(exc).__name__}")

    def _read_whole(self, call: Call, response: ModelResponse) -> Call:
        if response.finish_reason is None:  # it broke off, and what it says of its cost is not the whole
            return call.ended(CallState.BROKEN, reason="the reply broke off")
        assert call.model is not None
        usage = response.usage
        text = "".join(part.content for part in response.parts if isinstance(part, TextPart))
        # what cannot be written down would lose the record of its cost
        text = text.encode(errors="backslashreplace").decode()
        details = response.provider_details or {}
        said = {"finish_reason": response.finish_reason, **{k: v for k, v in details.items() if k != "unmapped"}}
        found: dict[str, Any] = {
            "reply": text,
            "replied": response.model_name,
            "vendor": _vendor(details),
            "reply_id": response.provider_response_id,
            "reply_said": json.loads(json.dumps(said, default=str)),
        }
        # where no count comes back, the call keeps the most it could cost
        if self._said.counts_tokens and (usage.input_tokens or usage.output_tokens):
            written, read = usage.cache_write_tokens, usage.cache_read_tokens
            long = usage.details.get(LONG_WRITE, 0)
            uncached = max(usage.input_tokens - written - read, 0)
            meters = {INPUT: uncached, OUTPUT: usage.output_tokens, CACHE_READ: read}
            meters |= {CACHE_WRITE: written - long, CACHE_WRITE_1H: long}
            cost = sum((self._usd(meter, n, call.model) for meter, n in meters.items()), Decimal(0))
            found |= {
                "input_tokens": uncached,
                "output_tokens": usage.output_tokens,
                "cache_write_tokens": written,
                "cache_read_tokens": read,
                "cost_usd": cost * BATCH_SHARE if call.batch_id else cost,
            }
        stopped = str(details.get("finish_reason") or response.finish_reason)
        if stopped != WHOLE[self.name] or details.get("refusal"):
            why = ": ".join(str(w) for w in (stopped, details.get("refusal_category")) if w)
            state = CallState.DECLINED if details.get("refusal") else None
            state = state or _STATES.get(response.finish_reason, CallState.INVALID)
            return call.ended(state, reason=why, **found)
        if not _is_the_model(call.model, response.model_name):  # a score belongs to one model
            return call.ended(CallState.INVALID, reason=f"another model answered than {call.model}", **found)
        answer, faults = read_answer(call.question, text)
        if answer is None:
            return call.ended(CallState.INVALID, reason="; ".join(faults[:20]), **found)
        return call.ended(CallState.ANSWERED, answer=answer, **found)

    # ---- sending and collecting

    def send(self, calls: Sequence[Call]) -> Iterator[Call]:
        if len(calls) == 1 and not self.goes_together(calls[0]):
            yield from self._direct(calls[0])
            return
        of_model: dict[str, list[Call]] = {}
        for call in calls:
            of_model.setdefault(cast("str", call.model), []).append(call)
        for name, together in of_model.items():
            yield from self._batch(name, together)

    def _batch(self, name: str, calls: Sequence[Call]) -> Iterator[Call]:
        requests = [(c.id, self._request(c)) for c in calls]
        self._expected = [s for _, r in requests for s in self._schemas(r.parameters)]

        async def create(client: _Client) -> Batch:
            model = self._model(name, client)
            encoded = [await model.batch_encode(_batched(i, r)) for i, r in requests]
            return await model.batch_create(encoded)

        try:
            batch = self._run(create)
        except Exception as exc:
            yield from (_broken(c, exc) for c in calls)
            if _is_of_the_question(exc):  # it does not say which of them: each has a try less
                return
            raise self._stop(exc) from None
        kept: Json = json.loads(_BATCH.dump_json(batch))
        yield from (c.model_copy(update={"batch_id": batch.id, "batch": kept}) for c in calls)

    async def _stream(self, client: _Client, name: str, request: _Request) -> ModelResponse:
        model = self._model(name, client)
        # streamed: a long reply outlives a plain request
        async with direct.model_request_stream(
            model, request.messages, model_settings=request.settings, model_request_parameters=request.parameters
        ) as events:
            async for _ in events:
                pass
            return events.get()

    def _direct(self, call: Call) -> Iterator[Call]:
        request = self._request(call)
        self._expected = self._schemas(request.parameters)
        try:
            response = self._run(lambda client: self._stream(client, cast("str", call.model), request))
        except Exception as exc:
            # a connection that drops within a stream, or a reply that the SDK cannot read, comes as it is
            yield _broken(call, exc)
            if _is_of_the_question(exc) or not _is_of_the_endpoint(exc):
                return
            raise self._stop(exc) from None
        yield self._read(call, response)

    def collect(self, waiting: Sequence[Call], log: Callable[[str], None]) -> Iterator[Call]:
        batches: dict[str | None, dict[str, Call]] = {}
        for call in waiting:
            batches.setdefault(call.batch_id if call.batch else None, {})[call.id] = call
        for call in batches.pop(None, {}).values():  # the run ended between the record and the reply
            yield call.ended(CallState.BROKEN, reason="no reply is on record: counted at the most it can have cost")
        for batch_id, calls in batches.items():
            yield from self._collect_batch(cast("str", batch_id), calls, log)

    def _collect_batch(self, batch_id: str, calls: dict[str, Call], log: Callable[[str], None]) -> Iterator[Call]:
        why = "the batch ended without it"
        try:
            batch = _BATCH.validate_python(next(iter(calls.values())).batch)

            def status(client: _Client) -> Coroutine[Any, Any, Batch]:
                return self._model(batch.model_name, client).batch_status(batch)

            if self._run(status).status != ENDED:
                log(f"batch {batch_id}: {len(calls)} questions are still being answered")
                return
            # by the SDK, a line at a time: the library gives all of them or none, and one bad line is one question's
            model = self._model(batch.model_name)
            for line in self._run(lambda client: _lines(cast("anthropic.AsyncAnthropic", client), batch_id)):
                try:
                    said = cast("Json", json.loads(line))
                    custom_id, result = str(said["custom_id"]), cast("Json", said["result"])
                except (ValueError, KeyError, TypeError):  # whose it was cannot be said: the rest are read
                    continue
                if call := calls.pop(custom_id, None):
                    yield self._read_line(model, call, result)
        except UserError:  # the library will not take another key or address for the one that made it
            raise StopAskingError(
                f"batch {batch_id} was made with another key or at another address: it is left for a later run"
            ) from None
        except ModelHTTPError as exc:
            if exc.status_code != HTTPStatus.NOT_FOUND:
                raise self._stop(exc) from None
            why = "the batch is gone"
        except anthropic.NotFoundError:
            why = "the batch is gone"
        except (anthropic.APIError, httpx2.HTTPError) as exc:
            raise self._stop(exc) from None
        except Exception as exc:  # it has no results to give, or not ones to read
            why = f"the results of the batch cannot be read: {type(exc).__name__}"
        for call in calls.values():
            yield call.ended(CallState.BROKEN, reason=f"{why}: counted at the most it can have cost")

    def _read_line(self, model: Model, call: Call, result: Json) -> Call:
        try:
            if (kind := result["type"]) != SUCCEEDED:  # errored, expired and canceled requests are not billed
                is_refused = kind == ERRORED and result["error"]["error"]["type"] == INVALID_REQUEST
                state = CallState.REFUSED if is_refused else CallState.BROKEN
                return call.ended(state, reason=str(kind), cost_usd=Decimal(0))
            found = BatchResult(custom_id=call.id, status=SUCCEEDED, body=json.dumps(result))
            response = model.batch_decode(found, _batched(call.id, self._request(call)))
        except Exception as exc:
            return call.ended(CallState.BROKEN, reason=f"the reply cannot be read: {type(exc).__name__}")
        return self._read(call, response)

    def _stop(self, exc: Exception) -> StopAskingError:
        if unsent := _unsent(exc):
            return StopAskingError(str(unsent))
        who = "the Claude API" if self.name == ProviderName.ANTHROPIC else f"the endpoint `{self._endpoint}`"
        return StopAskingError(f"{who} gave no answer: {_why(exc)}. The rest is left for the next run")


def _batched(custom_id: str, request: _Request) -> BatchRequest:
    return BatchRequest(
        custom_id=custom_id,
        messages=request.messages,
        model_settings=request.settings,
        model_request_parameters=request.parameters,
    )


async def _lines(client: anthropic.AsyncAnthropic, batch_id: str) -> list[str]:
    async with client.beta.messages.batches.with_streaming_response.results(batch_id) as response:
        return [line async for line in response.iter_lines() if line.strip()]


def _vendor(details: Json) -> str | None:
    """Who a router says it passed the request to: in a body, or in the chunks of a stream."""
    unmapped = cast("Json", details.get("unmapped") or {})
    for part in [unmapped, *cast("list[Json]", unmapped.get("chunks") or [])]:
        if found := cast("Json", part.get("response") or {}).get("provider"):
            return str(found)
    return None


def _is_the_model(asked: str, replied: str | None) -> bool:
    """Whether a reply names the model that was asked, or a dated release of it."""
    return bool(re.fullmatch(rf"{re.escape(asked)}(-\d{{8}}|-\d{{4}}-\d{{2}}-\d{{2}})?", replied or ""))


def _chain(exc: BaseException) -> Iterator[BaseException]:
    seen: set[int] = set()
    at: BaseException | None = exc
    while at is not None and id(at) not in seen:
        seen.add(id(at))
        yield at
        at = at.__cause__ or at.__context__


def _unsent(exc: Exception) -> BaseException | None:
    """Our own refusal to send, which an SDK wraps."""
    return next((e for e in _chain(exc) if isinstance(e, (AddressError, SchemaError))), None)


def _status(exc: Exception) -> int | None:
    """The status of the reply itself. The library gives an error within a stream the status of its kind, though the
    reply began with a 200: the SDK's error, which it wraps, says the truth."""
    for at in _chain(exc):
        if isinstance(at, anthropic.APIStatusError | openai.APIStatusError):
            return at.status_code
    return exc.status_code if isinstance(exc, ModelHTTPError) else None


def _is_of_the_endpoint(exc: Exception) -> bool:
    """Whether the next question would meet it too: else it is of the reading of this one reply."""
    return any(isinstance(e, anthropic.APIError | openai.APIError | httpx2.HTTPError) for e in _chain(exc)) or bool(
        _status(exc)
    )


def _is_of_the_question(exc: Exception) -> bool:
    """Whether the API would not take this question, and could take the next. A spend limit answers with a 400 too."""
    if _status(exc) not in _OF_THE_QUESTION:
        return False
    body = getattr(exc, "body", None)
    said: Any = cast("dict[str, Any]", body).get("error") if isinstance(body, dict) else None
    message = cast("dict[str, Any]", said).get("message") if isinstance(said, dict) else None
    return not str(message or "").startswith(LIMIT_REACHED)


def _broken(call: Call, exc: Exception) -> Call:
    """A call that got no reply. One that was turned away, with a 4xx or because the API is overloaded, costs nothing,
    and so does one that we did not send. Anything else can have been worked on, and is counted at the most: a 500, a
    connection that fell silent, an error within a stream, which comes after a 200."""
    status = _status(exc) or 0
    is_free = HTTPStatus.BAD_REQUEST <= status < HTTPStatus.INTERNAL_SERVER_ERROR or status == OVERLOADED
    state = CallState.REFUSED if _is_of_the_question(exc) else CallState.BROKEN
    return call.ended(state, reason=_why(exc), **({"cost_usd": Decimal(0)} if is_free or _unsent(exc) else {}))


def _why(exc: Exception) -> str:
    """Without the provider's text: an error can repeat what was sent."""
    status = _status(exc)
    named = exc.__cause__ if exc.__cause__ is not None else exc  # the library wraps the SDK's error
    return type(named).__name__ + (f" ({status})" if status else "")
