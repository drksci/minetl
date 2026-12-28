"""Answers through the Claude API, by the official SDK: structured output, and the shared start of a prompt cached.

Checked on platform.claude.com on 28 December 2026. `output_config` holds the schema and the effort. Thinking is left as
each model has it, because it cannot be turned off on every one. A reply is read only when it stopped at `end_turn`. One
that ended by `refusal`, `max_tokens` or `schema_enforcement_failed` is billed, and recorded so.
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
from minetl.unify.providers.port import StopAskingError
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
# What a call that gives no reply can raise. The SDK lets a connection that drops within a stream through as it is.
_NO_REPLY = (anthropic.APIError, httpx2.HTTPError)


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
        self._client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=said.timeout_s)  # D180: none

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

    def _usd(self, meter: str, tokens: Decimal | int, model: str) -> Decimal:
        cost = self._prices.cost(meter, float(tokens), model)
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
            raise _stop(exc) from None
        if counted > self._settings.max_input_tokens:
            raise ValueError(f"{counted} tokens to read, and {self._settings.max_input_tokens} are allowed")
        is_batch = self.goes_together(call)
        dearest = CACHE_WRITE_1H if is_batch else CACHE_WRITE
        cost = self._usd(dearest, counted * COUNT_MARGIN, params["model"])
        cost += self._usd(OUTPUT, params["max_tokens"], params["model"])
        return cost * BATCH_SHARE if is_batch else cost

    def _read(self, call: Call, message: Message) -> Call:
        """A reply with its real cost, and its answer if it is one."""
        if message.stop_reason is None:  # it broke off, and what it says of its cost is not the whole
            return call.ended(CallState.BROKEN, reason="the reply broke off")
        usage, model = message.usage, call.model or message.model
        written = usage.cache_creation_input_tokens or 0
        long = usage.cache_creation.ephemeral_1h_input_tokens if usage.cache_creation else 0
        read = usage.cache_read_input_tokens or 0
        cost = self._usd(INPUT, usage.input_tokens, model) + self._usd(OUTPUT, usage.output_tokens, model)
        cost += self._usd(CACHE_WRITE, written - long, model) + self._usd(CACHE_WRITE_1H, long, model)
        cost += self._usd(CACHE_READ, read, model)
        text = "".join(block.text for block in message.content if isinstance(block, TextBlock))
        # what cannot be written down would lose the record of its cost
        text = text.encode(errors="backslashreplace").decode()
        found: dict[str, Any] = {
            "model": message.model,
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
        return call.ended(CallState.ANSWERED, answer=answer, **found)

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
            raise _stop(exc) from None
        yield self._read(call, message)

    def collect(self, waiting: Sequence[Call], log: Callable[[str], None]) -> Iterator[Call]:
        batches: dict[str | None, dict[str, Call]] = {}
        for call in waiting:
            batches.setdefault(call.batch_id, {})[call.id] = call
        for call in batches.pop(None, {}).values():  # the run ended between the record and the reply
            yield call.ended(CallState.BROKEN, reason="no reply is on record: counted at the most it can have cost")
        for batch_id, calls in batches.items():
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
                        yield call.ended(CallState.BROKEN, reason=line.result.type, cost_usd=Decimal(0))
            except _NO_REPLY as exc:
                raise _stop(exc) from None
            for call in calls.values():
                yield call.ended(CallState.BROKEN, reason="the batch ended without it")


def _broken(call: Call, exc: Exception) -> Call:
    """A call that got no reply. One that was refused costs nothing. One that was taken, and then broke off or fell
    silent, is counted at the most: an error within a stream comes after a 200."""
    is_refused = isinstance(exc, anthropic.APIStatusError) and exc.status_code >= HTTPStatus.BAD_REQUEST
    free = {"cost_usd": Decimal(0)} if is_refused else {}
    return call.ended(CallState.BROKEN, reason=type(exc).__name__, **free)


def _stop(exc: Exception) -> StopAskingError:
    """Why asking stops, without the provider's text: an error can repeat what was sent."""
    status = f" ({exc.status_code})" if isinstance(exc, anthropic.APIStatusError) else ""
    return StopAskingError(
        f"the Claude API gave no answer: {type(exc).__name__}{status}. The rest is left for the next run"
    )
