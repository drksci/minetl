"""What a provider of answers has to do. A new one is a class with these methods and a line in `providers_of`."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from decimal import Decimal
from typing import Protocol

from minetl.unify.calls import Call
from minetl.unify.names import ProviderName


class StopAskingError(RuntimeError):
    """Nothing more can be asked now, with the reason in plain words."""


class RefusedQuestionError(RuntimeError):
    """The provider will not take this one question: it is not sent, and the next can be."""


class Provider(Protocol):
    @property
    def name(self) -> ProviderName: ...

    @property
    def is_paid(self) -> bool: ...

    def ready(self) -> None:
        """Raise `StopAskingError` when it cannot be asked at all, before anything is written down."""
        ...

    def goes_together(self, call: Call) -> bool:
        """Whether the call can wait and go with others; else it is sent by itself, and its real cost is known before
        the next is priced."""
        ...

    def most(self, call: Call) -> Decimal:
        """The most that the call can cost, in USD. Raises `ValueError` for one that must not be sent, and
        `RefusedQuestionError` for one that the provider does not take."""
        ...

    def send(self, calls: Sequence[Call]) -> Iterable[Call]:
        """Hand over calls that are on record. Gives each back that ended, or that has news to record."""
        ...

    def collect(self, waiting: Sequence[Call], log: Callable[[str], None]) -> Iterable[Call]:
        """The calls that ended since. One that is still open is not given."""
        ...
