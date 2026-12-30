"""The one provider of every API endpoint, over Pydantic AI's direct request (`model-endpoint`)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any, cast

from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.output import OutputObjectDefinition

from minetl.unify.parts import Json


class SchemaError(RuntimeError):
    """The schema of an answer would not arrive as it is."""


def enforced(schema: Json) -> ModelRequestParameters:
    """An answer of this schema, enforced by the endpoint."""
    # a copy with no object in two places: the library rewrites such a one once for each place, and sends `{}`
    copy: Json = json.loads(json.dumps(schema))
    return ModelRequestParameters(output_mode="native", output_object=OutputObjectDefinition(json_schema=copy))


def schemas_in(body: Json) -> list[Any]:
    """Every schema that a request's body asks to be enforced, in the order of the body."""
    if "requests" in body:  # a batch
        return [s for r in cast("list[Json]", body["requests"]) for s in schemas_in(r["params"])]
    found: list[Any] = []
    if form := cast("Json", body.get("output_config") or {}).get("format"):
        found.append(cast("Json", form).get("schema"))
    if form := cast("Json", body.get("response_format") or {}).get("json_schema"):
        found.append(cast("Json", form).get("schema"))
    return found


def check_schemas(content: bytes, expected: Sequence[Json]) -> None:
    """Raise unless a request's body carries exactly the schemas that it is to carry: it is then not sent."""
    if schemas_in(json.loads(content)) != list(expected):
        raise SchemaError("the schema of the answer would not arrive as it is: nothing was sent")
