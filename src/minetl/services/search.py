"""The search port: web search behind one interface (D135, ARCHITECTURE section 4 "Replaceability").

Every query is metered at level `search` and cached by (provider, query), so a query is never paid twice. The only
adapter today refuses to run: the API search tool needs `ANTHROPIC_API_KEY`, and a search run in a Claude Code
session is flagged `session` and is not used for published values until the API adapter has rerun it (D161).
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict

from minetl.core.errors import MinetlError


class SearchUnavailableError(MinetlError):
    """No search provider is configured."""


class SearchHit(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str
    title: str
    snippet: str = ""


class SearchResults(BaseModel):
    model_config = ConfigDict(frozen=True)

    query: str
    provider: str
    session: bool = False  # run in a Claude Code session: flagged, not used for published values
    hits: tuple[SearchHit, ...] = ()


class SearchPort(Protocol):
    """Contract: `search(query)` returns ranked hits. Invariants: one query costs one unit of the `search` budget
    level, charged by the caller before the call; the same query is answered from the cache. Errors:
    `SearchUnavailableError` when no provider is configured. Versioning: `provider` is stamped on every result."""

    @property
    def provider(self) -> str: ...

    def search(self, query: str) -> SearchResults: ...


class UnconfiguredSearch:
    """The adapter until a key is set: it says so instead of returning nothing."""

    provider = "none"

    def search(self, query: str) -> SearchResults:
        raise SearchUnavailableError("no search provider is configured: the API search tool needs ANTHROPIC_API_KEY")
