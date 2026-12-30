"""Answers through the Claude API, by the official SDK: structured output, and the shared start of a prompt cached.

Checked on platform.claude.com on 28 and 29 December 2026. `output_config` holds the schema and the effort. Thinking is
left as each model has it, because it cannot be turned off on every one. A reply is read only when it stopped at
`end_turn`. One that ended by `refusal`, `max_tokens` or `schema_enforcement_failed` is billed, and recorded so.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Sequence
from decimal import Decimal
from http import HTTPStatus
from typing import Any, cast

import anthropic
import httpx2
from anthropic.types import Message, MessageParam, OutputConfigParam, TextBlock, TextBlockParam
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

from minetl.unify.calls import Call
from minetl.unify.names import CallState, ProviderName
from minetl.unify.providers.port import RefusedQuestionError, StopAskingError
from minetl.unify.questions import SCHEMAS, blocks, instructions, read_answer
from minetl.unify.settings import Settings
from minetl.usage.pricebook import PriceBook

INPUT, OUTPUT = "ai.input_tokens", "ai.output_tokens"
CACHE_READ, CACHE_WRITE, CACHE_WRITE_1H = "ai.cache_read_tokens", "ai.cache_write_tokens", "ai.cache_write_1h_tokens"
BATCH_SHARE = Decimal("0.5")  # of each price (pricing page, 2026-12-28)
COUNT_MARGIN = Decimal("1.1")  # the free count is an estimate
_STATES = {"refusal": CallState.DECLINED, "max_tokens": CallState.CUT_SHORT}
# words of the API
END_TURN = "end_turn"  # a reply that is whole
SUCCEEDED = "succeeded"  # a request of a batch
ENDED = "ended"  # a batch
ERRORED, INVALID_REQUEST = "errored", "invalid_request_error"  # of a batch: a request that failed, and one not taken
# How the message of a 400 starts when a spend limit is reached (docs, rate limits). It has no code of its own.
LIMIT_REACHED = "You have reached your specified"
HEADERS_ENV = "ANTHROPIC_CUSTOM_HEADERS"  # the SDK puts these over its own, the key among them
# What a call that gives no reply can raise. The SDK lets a connection that drops within a stream through as it is.
_NO_REPLY = (anthropic.APIError, httpx2.HTTPError)
_OF_THE_QUESTION = {400, 413, 422}  # invalid, too large, or not to be processed: the next question can be well
OVERLOADED = 529


class Anthropic:
    name = ProviderName.ANTHROPIC
    is_paid = True

    def __init__(self, settings: Settings, prices: PriceBook, client: anthropic.Anthropic | None = None) -> None:
        self._settings, self._prices, self._client = settings, prices, client

    def ready(self) -> None:
        if self._client is not None:
            return
        said = self._settings.anthropic
        key = os.environ.get(said.key_env)
        if not key:
            raise StopAskingError(f"{said.key_env} is not set: nothing was sent and nothing was spent")
        if os.environ.get(HEADERS_ENV):
            raise StopAskingError(f"{HEADERS_ENV} is set, and could replace the key: unset it. Nothing was sent")
        # an address and a key that are given are the only ones: the SDK then reads neither from the environment
        self._client = anthropic.Anthropic(
            api_key=key,
            base_url=said.base_url,
            max_retries=0,
            timeout=said.timeout_s,  # D180: no retries
        )

    @property
    def _api(self) -> anthropic.Anthropic:
        self.ready()
        assert self._client is not None
        return self._client

    def goes_together(self, call: Call) -> bool:
        return self._settings.model_for(call.kind, call.look).batch

    # ---- what is sent

    def _params(self, call: Call) -> MessageCreateParamsNonStreaming:
        if call.model is None or call.effort is None or call.max_tokens is None:
            raise ValueError(f"{call.id}: no model is set")
        ttl = "1h" if self.goes_together(call) else "5m"
        system: list[TextBlockParam] = [
            {"type": "text", "text": instructions(call.kind)},
        ]
        lists, evidence = blocks(call.question)
        shared: TextBlockParam = {"type": "text", "text": lists, "cache_control": {"type": "ephemeral", "ttl": ttl}}
        turn: MessageParam = {"role": "user", "content": [shared, {"type": "text", "text": evidence}]}
        output: OutputConfigParam = {
            "effort": call.effort.value,
            "format": {"type": "json_schema", "schema": SCHEMAS[call.kind]},
        }
        return {
            "model": call.model,
            "max_tokens": call.max_tokens,
            "system": system,
            "messages": [turn],
            "output_config": output,
        }

    # ---- what it costs

    def _usd(self, meter: str, tokens: Decimal | int, model: str, prompt: Decimal | int) -> Decimal:
        """The price depends on the length of the whole prompt, what is cached included."""
        cost = self._prices.cost(meter, float(tokens), model, prompt_tokens=float(prompt))
        if cost is None:
            raise StopAskingError(f"catalog/minetl/prices.yaml has no price of {meter} for {model}")
        return cost

    def most(self, call: Call) -> Decimal:
        params = self._params(call)
        try:
            counted = self._api.messages.count_tokens(
                model=params["model"],
                system=cast("list[TextBlockParam]", params.get("system")),
                messages=params["messages"],
                output_config=params.get("output_config", {}),
            ).input_tokens
        except _NO_REPLY as exc:
            if _is_of_the_question(exc):
                raise RefusedQuestionError(_why(exc)) from None
            raise _stop(exc) from None
        if counted > self._settings.max_input_tokens:
            raise ValueError(f"{counted} tokens to read, and {self._settings.max_input_tokens} are allowed")
        is_batch = self.goes_together(call)
        dearest = CACHE_WRITE_1H if is_batch else CACHE_WRITE
        prompt = counted * COUNT_MARGIN
        cost = self._usd(dearest, prompt, params["model"], prompt)
        cost += self._usd(OUTPUT, params["max_tokens"], params["model"], prompt)
        return cost * BATCH_SHARE if is_batch else cost

    def _read(self, call: Call, message: Message) -> Call:
        """A reply with its real cost, and its answer if it is one. One that cannot be read, however it is spoilt, is
        counted at the most, and the next is asked."""
        try:
            return self._read_whole(call, message)
        except StopAskingError:
            raise
        except Exception as exc:
            return call.ended(CallState.BROKEN, reason=f"the reply cannot be read: {type(exc).__name__}")

    def _read_whole(self, call: Call, message: Message) -> Call:
        if message.stop_reason is None:  # it broke off, and what it says of its cost is not the whole
            return call.ended(CallState.BROKEN, reason="the reply broke off")
        usage, model = message.usage, call.model or message.model
        written = usage.cache_creation_input_tokens or 0
        long = usage.cache_creation.ephemeral_1h_input_tokens if usage.cache_creation else 0
        read = usage.cache_read_input_tokens or 0
        prompt = usage.input_tokens + written + read
        meters = {INPUT: usage.input_tokens, OUTPUT: usage.output_tokens, CACHE_READ: read}
        meters |= {CACHE_WRITE: written - long, CACHE_WRITE_1H: long}
        cost = sum((self._usd(meter, n, model, prompt) for meter, n in meters.items()), Decimal(0))
        text = "".join(block.text for block in message.content if isinstance(block, TextBlock))
        # what cannot be written down would lose the record of its cost
        text = text.encode(errors="backslashreplace").decode()
        found: dict[str, Any] = {  # the model stays as set, unless there is an answer: a try is counted against it
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cache_write_tokens": written,
            "cache_read_tokens": read,
            "cost_usd": cost * BATCH_SHARE if call.batch_id else cost,
            "reply": text,
        }
        stopped = str(message.stop_reason)
        if stopped != END_TURN:
            details = getattr(message, "stop_details", None)
            why = ": ".join(str(w) for w in (stopped, getattr(details, "category", None)) if w)
            return call.ended(_STATES.get(stopped, CallState.INVALID), reason=why, **found)
        answer, faults = read_answer(call.question, text)
        if answer is None:
            return call.ended(CallState.INVALID, reason="; ".join(faults[:20]), **found)
        return call.ended(CallState.ANSWERED, model=message.model, answer=answer, **found)

    # ---- sending and collecting

    def send(self, calls: Sequence[Call]) -> Iterator[Call]:
        if len(calls) == 1 and not self.goes_together(calls[0]):
            yield from self._direct(calls[0])
            return
        requests = [Request(custom_id=c.id, params=self._params(c)) for c in calls]
        try:
            batch = self._api.messages.batches.create(requests=requests)
        except _NO_REPLY as exc:
            yield from (_broken(c, exc) for c in calls)
            if _is_of_the_question(exc):  # it does not say which of them: each has a try less
                return
            raise _stop(exc) from None
        yield from (c.model_copy(update={"batch_id": batch.id}) for c in calls)

    def _direct(self, call: Call) -> Iterator[Call]:
        try:
            with self._api.messages.stream(
                **cast("Any", self._params(call))
            ) as stream:  # a long reply outlives a plain request
                message = stream.get_final_message()
        except _NO_REPLY as exc:
            yield _broken(call, exc)
            if _is_of_the_question(exc):
                return
            raise _stop(exc) from None
        except Exception as exc:  # the SDK could not read what came
            yield _broken(call, exc)
            return
        yield self._read(call, message)

    def collect(self, waiting: Sequence[Call], log: Callable[[str], None]) -> Iterator[Call]:
        batches: dict[str | None, dict[str, Call]] = {}
        for call in waiting:
            batches.setdefault(call.batch_id, {})[call.id] = call
        for call in batches.pop(None, {}).values():  # the run ended between the record and the reply
            yield call.ended(CallState.BROKEN, reason="no reply is on record: counted at the most it can have cost")
        for batch_id, calls in batches.items():
            why = "the batch ended without it"
            try:
                if self._api.messages.batches.retrieve(cast("str", batch_id)).processing_status != ENDED:
                    log(f"batch {batch_id}: {len(calls)} questions are still being answered")
                    continue
                for line in self._api.messages.batches.results(cast("str", batch_id)):
                    call = calls.pop(line.custom_id, None)
                    if call is None:
                        continue
                    if line.result.type == SUCCEEDED:
                        yield self._read(call, line.result.message)
                    else:  # errored, expired and canceled requests are not billed
                        is_refused = line.result.type == ERRORED and line.result.error.error.type == INVALID_REQUEST
                        state = CallState.REFUSED if is_refused else CallState.BROKEN
                        yield call.ended(state, reason=line.result.type, cost_usd=Decimal(0))
            except anthropic.NotFoundError:
                why = "the batch is gone"
            except _NO_REPLY as exc:
                raise _stop(exc) from None
            except Exception as exc:  # it has no results to give, or not ones to read
                why = f"the results of the batch cannot be read: {type(exc).__name__}"
            for call in calls.values():
                yield call.ended(CallState.BROKEN, reason=f"{why}: counted at the most it can have cost")


def _status(exc: Exception) -> int | None:
    return exc.status_code if isinstance(exc, anthropic.APIStatusError) else None


def _is_of_the_question(exc: Exception) -> bool:
    """Whether the API would not take this question, and could take the next. A spend limit answers with a 400 too."""
    if _status(exc) not in _OF_THE_QUESTION:
        return False
    body = getattr(exc, "body", None)
    said: Any = cast("dict[str, Any]", body).get("error") if isinstance(body, dict) else None
    message = cast("dict[str, Any]", said).get("message") if isinstance(said, dict) else None
    return not str(message or "").startswith(LIMIT_REACHED)


def _broken(call: Call, exc: Exception) -> Call:
    """A call that got no reply. One that was turned away, with a 4xx or because the API is overloaded, costs nothing.
    Anything else can have been worked on, and is counted at the most: a 500, a connection that fell silent, an error
    within a stream, which comes after a 200."""
    status = _status(exc) or 0
    is_free = HTTPStatus.BAD_REQUEST <= status < HTTPStatus.INTERNAL_SERVER_ERROR or status == OVERLOADED
    state = CallState.REFUSED if _is_of_the_question(exc) else CallState.BROKEN
    return call.ended(state, reason=_why(exc), **({"cost_usd": Decimal(0)} if is_free else {}))


def _why(exc: Exception) -> str:
    """Without the provider's text: an error can repeat what was sent."""
    status = _status(exc)
    return type(exc).__name__ + (f" ({status})" if status else "")


def _stop(exc: Exception) -> StopAskingError:
    return StopAskingError(f"the Claude API gave no answer: {_why(exc)}. The rest is left for the next run")
