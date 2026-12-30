"""The record of every question asked: `calls.jsonl` in the store's root, a line when a question is asked and a line
when its call ends. One form whoever answered. A rebuild reads this file and asks nothing.

A paid call is written down at the most that it can cost before it is sent, and its real cost replaces that. What the
caps are held against is not this file, which is one store's, but the machine's own (`spending.py`).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, JsonValue

from minetl.core.lines import read_lines
from minetl.unify.names import CallState, Effort, Look, ProviderName, QuestionKind
from minetl.unify.parts import Question

FILE = "calls.jsonl"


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
    endpoint: str | None = None  # its name in the settings
    revision: str | None = None  # of a model of our own machine, as the route declares it
    sha256: str | None = None  # of its file
    host: str | None = None  # of the endpoint's address
    extra: dict[str, JsonValue] | None = None  # the endpoint's, as sent
    enforced: bool | None = None  # whether the endpoint was asked to enforce the schema
    replied: str | None = None  # the model as the reply names it, beside the model as set
    reply_id: str | None = None
    reply_said: dict[str, JsonValue] | None = None  # what else the reply says of itself
    batch_id: str | None = None
    batch: dict[str, JsonValue] | None = None  # the library's handle on it, whole: all that a later run needs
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


def append_lines(path: Path, lines: Sequence[str]) -> None:
    """Add lines, and be sure that they are on the disk: what follows may be paid for."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as file:
        if file.tell():
            file.seek(-1, os.SEEK_END)
            if file.read(1) != b"\n":  # end a line cut short, so that the next is not lost with it
                file.write(b"\n")
        file.write(("\n".join(lines) + "\n").encode())
        file.flush()
        os.fsync(file.fileno())


def drop_cut_line(path: Path, parse: Callable[[bytes], object]) -> bool:
    """Take away a last line that was cut short, when `parse` refuses it: it was never whole on the disk, so nothing
    was sent on the strength of it. Whether there was one."""
    data = path.read_bytes() if path.is_file() else b""
    start = data.rfind(b"\n") + 1
    if not data[start:].strip():
        return False
    try:
        parse(data[start:])
    except ValueError:
        with path.open("r+b") as file:
            file.truncate(start)
            os.fsync(file.fileno())
        return True
    return False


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

    def mend(self) -> bool:
        """Drop a last line that was cut short, before anything is added after it. Whether there was one."""
        if not drop_cut_line(self.path, Call.model_validate_json):
            return False
        self.unread -= 1
        return True

    def write(self, calls: Iterable[Call]) -> None:
        lines: list[str] = []
        for call in calls:
            is_known = call.id in self._calls
            lines.append(call.model_dump_json(exclude_none=True, exclude={"shown"} if is_known else None))
            self._keep(call)
        if not lines:
            return
        append_lines(self.path, lines)

    def cost(self, call: Call) -> Decimal:
        """What is on record for a call now: nothing, before it is asked."""
        known = self._calls.get(call.id)
        return known.cost_usd if known else Decimal(0)

    def spent(self) -> Decimal:
        return sum((c.cost_usd for c in self.calls), Decimal(0))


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
