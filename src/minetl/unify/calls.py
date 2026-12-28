"""The record of every question asked: `calls.jsonl` in the store's root, a line when a question is asked and a line
when its call ends. One form whoever answered. A rebuild reads this file and asks nothing.

A paid call is written down at the most that it can cost before it is sent, and its real cost replaces that. So a run
that is killed is counted, and the sum of the file is what may have been spent.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel, ConfigDict

from minetl.core.lines import read_lines
from minetl.unify.names import CallState, Effort, Look, ProviderName, QuestionKind
from minetl.unify.parts import Question
from minetl.unify.settings import Cap

FILE = "calls.jsonl"


class CapError(RuntimeError):
    """The next call could pass a cap. Nothing was sent."""


class Call(BaseModel):
    """One question to one provider, once (`inference_call` in the design)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str  # unique, and fit to be a batch's `custom_id`
    key: str  # of the question: `Question.key`
    kind: QuestionKind
    version: int
    look: Look
    covers: tuple[str, ...]
    shown: dict[str, Any] | None = None  # on the line of the asking only
    state: CallState = CallState.ASKED
    provider: ProviderName
    model: str | None = None  # as set; once answered, as the reply names it
    effort: Effort | None = None
    max_tokens: int | None = None
    batch_id: str | None = None
    asked_at: datetime
    ended_at: datetime | None = None
    input_tokens: int | None = None
    cache_write_tokens: int | None = None
    cache_read_tokens: int | None = None
    output_tokens: int | None = None  # the thinking is among them
    cost_usd: Decimal = Decimal(0)  # while it is asked, the most that it can cost
    reply: str | None = None  # the whole of it, so that a better reader pays nothing
    answer: dict[str, Any] | None = None  # the reply as read, when it passed its checks
    reason: str | None = None  # why there is no answer

    @property
    def question(self) -> Question:
        return Question(self.kind, self.look, self.covers, self.shown or {}, self.version)

    def ended(self, state: CallState, **found: Any) -> Call:
        """The call with its outcome, checked as a line read back would be."""
        return Call.model_validate({**self.model_dump(), "state": state, "ended_at": datetime.now(UTC), **found})


class CallBook:
    """The calls on record. The latest line of a call stands."""

    def __init__(self, root: Path) -> None:
        self.path = root / FILE
        lines, self.unread = read_lines(self.path, Call.model_validate_json)
        self._calls: dict[str, Call] = {}
        for call in lines:
            self._keep(call)

    def _keep(self, call: Call) -> None:
        before = self._calls.get(call.id)
        shown = call.shown if call.shown is not None else before.shown if before else None
        self._calls[call.id] = call.model_copy(update={"shown": shown})

    @property
    def calls(self) -> Sequence[Call]:
        return tuple(self._calls.values())

    def write(self, calls: Iterable[Call]) -> None:
        """Append, and be sure that it is on the disk: what follows may be paid for."""
        lines: list[str] = []
        for call in calls:
            is_known = call.id in self._calls
            lines.append(call.model_dump_json(exclude_none=True, exclude={"shown"} if is_known else None))
            self._keep(call)
        if not lines:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a+b") as file:
            if file.tell():
                file.seek(-1, os.SEEK_END)
                if file.read(1) != b"\n":  # end a line cut short, so that this one is not lost with it
                    file.write(b"\n")
            file.write(("\n".join(lines) + "\n").encode())
            file.flush()
            os.fsync(file.fileno())

    def spent(self, month: datetime | None = None) -> Decimal:
        """Everything, or what was asked in the calendar month (UTC) of a time."""
        at = (month.year, month.month) if month else None
        return sum(
            (c.cost_usd for c in self.calls if at is None or (c.asked_at.year, c.asked_at.month) == at), Decimal(0)
        )

    def refuse_beyond(self, cap: Cap, cost: Decimal, now: datetime) -> None:
        """Raise unless a call of at most `cost` fits under both caps."""
        for name, limit, spent in (("once", cap.once_usd, self.spent()), ("month", cap.month_usd, self.spent(now))):
            if spent + cost > limit:
                raise CapError(
                    f"the cap `{name}_usd` is {limit} USD: {spent:.2f} is spent or promised, and the next call can cost"
                    f" {cost:.4f}. Nothing was sent for it"
                )
        if cost and self.unread:  # a line that cannot be read may be money
            raise CapError(f"{self.unread} lines of {self.path.name} cannot be read, so what was spent is not known")


def json_of(text: str | bytes) -> Any:
    """What a reply says, or a `ValueError` for one that is not JSON, is nested too deep to read, or holds text that
    cannot be written down again (half of a surrogate pair)."""
    try:
        found = json.loads(text)
        json.dumps(found, ensure_ascii=False).encode()
    except RecursionError:
        raise ValueError("nested too deep") from None
    return found


def is_json_object(text: str | bytes) -> dict[str, Any] | None:
    try:
        found = json_of(text)
    except ValueError:
        return None
    return cast("dict[str, Any]", found) if isinstance(found, dict) else None
