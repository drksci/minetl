"""What every question is made of: the question itself, the pieces of an answer's schema, and the checks they share."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from minetl.contracts.keys import params_hash
from minetl.unify.names import Basis, Look, QuestionKind

type Json = dict[str, Any]


@dataclass(frozen=True)
class Question:
    """`covers` are the keys of what is asked about, in the order in which `shown` numbers them. They, with the kind,
    the version and the look, are what the question is known by: not the rows, the lists or the model."""

    kind: QuestionKind
    look: Look
    covers: tuple[str, ...]
    shown: Json  # {"lists": ..., "evidence": ...}
    version: int = 1

    @property
    def key(self) -> str:
        return params_hash([self.kind, self.version, self.look, sorted(self.covers)])


# ---- a schema: what the API's structured outputs accept, so no bounds; the checks hold those


def object_of(**properties: Any) -> Json:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def list_of(items: Json) -> Json:
    return {"type": "array", "items": items}


def one_of(names: Iterable[StrEnum | str]) -> Json:
    return {"type": "string", "enum": [str(n) for n in names]}


def or_null(schema: Json) -> Json:
    return {"anyOf": [schema, {"type": "null"}]}


TEXT: Json = {"type": "string"}
MAYBE = or_null(TEXT)
SURE: Json = {"type": "number", "description": "0 to 1: how likely this is right"}
RESTS_ON = list_of(one_of(Basis))


# ---- checks


def repeated(ids: Sequence[str]) -> list[str]:
    return sorted({i for i in ids if ids.count(i) > 1})


def each_once(said: Sequence[str], asked: Iterable[str]) -> list[str]:
    wanted = set(asked)
    out = [f"{i}: answered twice" for i in repeated(said)]
    out += [f"{i}: no answer" for i in sorted(wanted - set(said))]
    return out + [f"{i}: was not asked" for i in sorted(set(said) - wanted)]


def rests(row: Json, shown: Mapping[str, Any]) -> list[str]:
    always = {Basis.TABLE, Basis.LISTS}
    absent = [b for b in row["rests_on"] if b not in always and b not in shown]
    return [f"{row['column']}: rests on {', '.join(absent)}, which it was not shown"] if absent else []
