"""What this machine spent on questions, whatever the store: the ledger that the caps are held against.

The caps are the owner's, and a store can be copied, emptied or made anew. So the ledger lies at one place outside any
store, by default in the user's state folder, with the lock that lets one paid run ask at a time. A paid call has a line
there, at the most that it can cost, before it is sent; when its real cost is known a second line takes back the rest.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict

from minetl.core.lines import read_lines
from minetl.runner.fill import only_run
from minetl.unify.calls import Call, CallBook, append_lines, drop_cut_line
from minetl.unify.settings import Cap

FILE = "spent.jsonl"
FOLDER = Path("minetl") / "unify"  # in the user's state folder


class CapError(RuntimeError):
    """Nothing more may be spent. Nothing was sent."""


class _Line(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    store: str
    call: str
    asked_at: datetime  # of the call: the month that a line counts in
    usd: Decimal


def folder_of(cap: Cap) -> Path:
    if cap.ledger is not None:
        return cap.ledger.expanduser()
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / FOLDER


class Spending:
    def __init__(self, cap: Cap) -> None:
        self.path = folder_of(cap) / FILE
        self._lines, self.unread = read_lines(self.path, _Line.model_validate_json)
        self.was_cut = False  # whether `held` dropped a last line that was cut short

    @classmethod
    @contextmanager
    def held(cls, cap: Cap, book: CallBook) -> Generator[Self]:
        """The ledger, for the one paid run of this machine. Raises when it cannot vouch for what was spent."""
        folder, store = folder_of(cap).resolve(), book.path.parent.resolve()
        if folder.is_relative_to(store):
            raise CapError(f"the ledger is to lie outside the store, and {folder} is in it")
        with only_run(folder) as is_alone:
            if not is_alone:
                raise CapError("another paid run is asking on this machine: nothing was sent")
            was_cut = drop_cut_line(folder / FILE, _Line.model_validate_json)
            found = cls(cap)
            found.was_cut = was_cut
            found._vouch(book)
            yield found

    def _vouch(self, book: CallBook) -> None:
        if self.unread or book.unread:  # a line that cannot be read may be money
            raise CapError(
                f"{self.unread} lines of {self.path} and {book.unread} of the store's {book.path.name} cannot be read,"
                " so what was spent is not known: nothing was sent"
            )
        ids = {c.id for c in book.calls}  # by its calls and not by its place: a store can be moved
        here, store = sum((r.usd for r in self._lines if r.call in ids), Decimal(0)), book.spent()
        if store > here:
            state = f"holds {here:.4f} USD of them" if self.path.exists() else "is missing"
            raise CapError(
                f"the calls of this store come to {store:.4f} USD, and {self.path} {state}: nothing was sent. Put the"
                " ledger back, or a line for what was spent"
            )

    def spent(self, month: datetime | None = None) -> Decimal:
        """Everything, or what was asked in the calendar month (UTC) of a time."""
        at = (month.year, month.month) if month else None
        return sum((r.usd for r in self._lines if at in (None, (r.asked_at.year, r.asked_at.month))), Decimal(0))

    def room(self, cap: Cap) -> None:
        """Raise when a cap is used up: not even the count of a prompt is then asked for."""
        for name, limit, so_far in self._against(cap):
            if so_far >= limit:
                raise CapError(
                    f"the cap `{name}_usd` is {limit} USD, and {so_far:.2f} is spent or promised: nothing was sent"
                )

    def _against(self, cap: Cap) -> tuple[tuple[str, Decimal, Decimal], ...]:
        return ("once", cap.once_usd, self.spent()), ("month", cap.month_usd, self.spent(datetime.now(UTC)))

    def promise(self, book: CallBook, call: Call, cap: Cap) -> None:
        """Count a call at the most that it can cost, or raise when that could pass a cap."""
        for name, limit, so_far in self._against(cap):
            if so_far + call.cost_usd > limit:
                raise CapError(
                    f"the cap `{name}_usd` is {limit} USD: {so_far:.2f} is spent or promised, and the next call can"
                    f" cost {call.cost_usd:.4f}. Nothing was sent for it"
                )
        self._add(book, call, call.cost_usd)

    def settle(self, book: CallBook, call: Call, before: Decimal) -> None:
        if call.cost_usd != before:
            self._add(book, call, call.cost_usd - before)

    def _add(self, book: CallBook, call: Call, usd: Decimal) -> None:
        line = _Line(store=str(book.path.parent.resolve()), call=call.id, asked_at=call.asked_at, usd=usd)
        append_lines(self.path, [line.model_dump_json()])
        self._lines.append(line)
