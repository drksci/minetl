"""`catalog/unify.yaml`: who answers the questions of the unify layer, how and for how much at most, and how far a
link is trusted."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from minetl.unify.names import Effort, LinkMethod, Look, ProviderName, QuestionKind

FILE = "unify.yaml"


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Anthropic(_Part):
    key_env: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")  # a name: a key put here by mistake does not fit
    base_url: str = Field(pattern=r"^https://")  # where the key is sent, so it is said here and not in the environment
    timeout_s: float = Field(gt=0)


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


class Model(_Part):
    model: str
    effort: Effort
    max_tokens: int = Field(ge=1024, le=64_000)
    batch: bool = False


class Asking(_Part):
    first: Model
    second: Model | None


class Size(_Part):
    columns: int = Field(ge=1)
    candidates: int = Field(ge=2)


class Profiling(_Part):
    commonest: int = Field(ge=1)
    repeats: int = Field(ge=2)
    coded_at_most: int = Field(ge=1)
    value_length: int = Field(ge=10)


class Settings(_Part):
    provider: ProviderName
    anthropic: Anthropic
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
        if unsure := set(LinkMethod) - set(self.confidence):
            raise ValueError(f"no confidence is set for: {', '.join(sorted(unsure))}")
        return self

    def model_for(self, kind: QuestionKind, look: Look) -> Model:
        asking = self.questions[kind]
        found = asking.first if look == Look.FIRST else asking.second
        if found is None:
            raise ValueError(f"{kind}: no second look is set")
        return found

    @classmethod
    def load(cls, catalog: Path) -> Settings:
        return cls.model_validate(yaml.safe_load((catalog / FILE).read_text()))
