"""`catalog/unify.yaml`: who answers the questions of the unify layer, how and for how much at most, and how far a
link is trusted."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Self
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from minetl.unify.calls import Call
from minetl.unify.names import CallState, Effort, Enforced, LinkMethod, Look, ProviderName, QuestionKind

FILE = "unify.yaml"


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# of the body of a request of the compatible protocol: ours to say, so `extra` cannot
_OURS = {"model", "messages", "max_tokens", "max_completion_tokens", "response_format", "stream", "stream_options", "n"}
# a router's switches that change who answers or what it costs
_REFUSED = {"models", "tools", "plugins", "service_tier"}
_OF_OPENAI = ("answers", "extra")


class Endpoint(_Part):
    """Who can answer. A key is said by the name of the variable that holds it, and is sent to this address alone."""

    provider: ProviderName  # the API that it speaks
    address: str | None = None  # none for a session
    key_env: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]*$")  # none: no key is sent
    timeout_s: float | None = Field(default=None, gt=0)
    answers: Enforced = Enforced.NONE
    extra: dict[str, JsonValue] = {}  # sent in the body as it is, for a router's own switches

    @field_validator("address")
    @classmethod
    def _is_an_address(cls, address: str | None) -> str | None:
        if address is None:
            return None
        parts = urlsplit(address)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("an http or https address")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("an address with no user, password, query or fragment")
        return address

    @property
    def host(self) -> str | None:
        return urlsplit(self.address).hostname if self.address else None

    @model_validator(mode="after")
    def _fits_its_provider(self) -> Self:
        if self.provider == ProviderName.SESSION:
            if said := self.model_fields_set - {"provider"}:
                raise ValueError(f"a session has no {', '.join(sorted(said))}")
            return self
        if self.address is None or self.timeout_s is None:
            raise ValueError("an address and timeout_s are needed")
        if self.provider != ProviderName.OPENAI and (said := self.model_fields_set & set(_OF_OPENAI)):
            raise ValueError(f"{', '.join(sorted(said))}: of the compatible protocol only")
        if ours := (_OURS | _REFUSED) & self.extra.keys():
            raise ValueError(f"extra cannot say {', '.join(sorted(ours))}")
        return self


class Route(_Part):
    """Who answers one look at one kind of question."""

    endpoint: str  # a key of `endpoints`
    model: str | None = None  # none for a session, which records the model that answered
    effort: Effort | None = None
    max_tokens: int | None = Field(default=None, ge=1024, le=64_000)
    batch: bool = False
    revision: str | None = None  # of a model of our own machine, with the SHA-256 of its file
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class Cap(_Part):
    once_usd: Decimal = Field(ge=0, le=25)  # what the owner agreed: more needs a new yes, and a change here
    month_usd: Decimal = Field(ge=0)
    ledger: Path | None = None  # the folder of what this machine spent; none: minetl/unify in the user's state folder

    @field_validator("ledger")
    @classmethod
    def _is_fixed(cls, ledger: Path | None) -> Path | None:
        if ledger is not None and not ledger.expanduser().is_absolute():
            raise ValueError("a folder that does not depend on where the command runs")
        return ledger


class Asking(_Part):
    first: Route
    second: Route | None


class Size(_Part):
    columns: int = Field(ge=1)
    candidates: int = Field(ge=2)
    values: int = Field(ge=1)


class Profiling(_Part):
    commonest: int = Field(ge=1)
    repeats: int = Field(ge=2)
    coded_at_most: int = Field(ge=1)
    value_length: int = Field(ge=10)


class Settings(_Part):
    endpoints: dict[str, Endpoint]
    cap: Cap
    tries: int = Field(ge=1)
    # with the margin of the count, under the 100,000 above which Haiku 5.5 costs more
    max_input_tokens: int = Field(ge=1000, le=90_000)
    questions: dict[QuestionKind, Asking]
    size: Size
    profile: Profiling
    people: tuple[str, ...]
    confidence: dict[LinkMethod, Annotated[float, Field(ge=0, le=1)]]  # of a link, by how it was found

    @model_validator(mode="after")
    def _every_kind(self) -> Settings:
        if missing := set(QuestionKind) - set(self.questions):
            raise ValueError(f"no model is set for: {', '.join(sorted(missing))}")
        one_look = {kind for kind, asking in self.questions.items() if asking.second is None}
        if alone := one_look - {QuestionKind.WORDING}:
            raise ValueError(f"a second look is needed for: {', '.join(sorted(alone))}")
        if unsure := set(LinkMethod) - set(self.confidence):
            raise ValueError(f"no confidence is set for: {', '.join(sorted(unsure))}")
        return self

    @model_validator(mode="after")
    def _every_route(self) -> Self:
        for kind, look, route in self.routes():
            at = f"{kind}/{look}"
            if (endpoint := self.endpoints.get(route.endpoint)) is None:
                raise ValueError(f"{at}: the endpoint `{route.endpoint}` is not listed")
            said = route.model_fields_set - {"endpoint"}
            if endpoint.provider == ProviderName.SESSION:
                if said:
                    raise ValueError(f"{at}: a session is asked with no {', '.join(sorted(said))}")
                continue
            is_plain = (endpoint.address or "").startswith("http:")  # this machine or a private network: our own
            if is_plain and (route.revision is None or route.sha256 is None):
                raise ValueError(f"{at}: a model over plain http is named with its revision and sha256")
            if route.model is None or route.max_tokens is None:
                raise ValueError(f"{at}: model and max_tokens are needed")
            if endpoint.provider == ProviderName.ANTHROPIC and route.effort is None:
                raise ValueError(f"{at}: effort is needed")
            if route.batch and endpoint.provider != ProviderName.ANTHROPIC:
                raise ValueError(f"{at}: batch is of the Claude API only")
        return self

    def routes(self) -> Iterator[tuple[QuestionKind, Look, Route]]:
        for kind, asking in self.questions.items():
            for look, route in ((Look.FIRST, asking.first), (Look.SECOND, asking.second)):
                if route is not None:
                    yield kind, look, route

    def at(self, kind: QuestionKind, look: Look) -> Route | None:
        asking = self.questions[kind]
        return asking.first if look == Look.FIRST else asking.second

    def endpoint_of(self, call: Call) -> str | None:
        """Where a call was sent. A line from before endpoints had names was sent where its API is spoken."""
        if call.endpoint is not None:
            return call.endpoint if call.endpoint in self.endpoints else None
        return next((name for name, e in self.endpoints.items() if e.provider == call.provider), None)

    def needed(self, calls: Iterable[Call]) -> set[str]:
        """The endpoints that a route names, and those where a call still waits."""
        waiting = {self.endpoint_of(call) for call in calls if call.state == CallState.ASKED}
        return {route.endpoint for _, _, route in self.routes()} | {name for name in waiting if name}

    def route_for(self, kind: QuestionKind, look: Look) -> Route:
        found = self.at(kind, look)
        if found is None:
            raise ValueError(f"{kind}: no second look is set")
        return found

    def is_at_route(self, call: Call) -> bool:
        """Whether a call is at the endpoint that its kind and look are routed to now. A line from before routes names
        no endpoint, and is at one that speaks the same API."""
        route = self.at(call.kind, call.look)
        if route is None:
            return False
        if call.endpoint is None:
            return call.provider == self.endpoints[route.endpoint].provider
        return call.endpoint == route.endpoint

    @classmethod
    def load(cls, catalog: Path) -> Settings:
        return cls.model_validate(yaml.safe_load((catalog / FILE).read_text()))
