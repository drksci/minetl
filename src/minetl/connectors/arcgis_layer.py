"""What an ArcGIS layer says about itself, and how its JSON answers are read (shared by the live and staged layers)."""

from __future__ import annotations

import hashlib
import json
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, ValidationError

from minetl.core.errors import ChangedShapeError, HtmlAnswerError, RefusedError, TransientError

JSON = "application/json"
_TRANSIENT_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})
_REFUSED_CODES = frozenset({401, 403, 498, 499})


class LayerField(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    type: str  # esriFieldTypeInteger, ...
    alias: str | None = None
    length: int | None = None


class LayerInfo(BaseModel):
    """What a layer says about itself (its metadata JSON), reduced to what extraction reads."""

    model_config = ConfigDict(frozen=True)

    geometry_type: str | None
    object_id_field: str
    fields: tuple[LayerField, ...]
    max_record_count: int | None = None
    paginates: bool = True  # false only when the layer says it takes no `resultOffset` or `resultRecordCount`
    last_edit_ms: int | None = None
    etag: str | None = None
    digest: str = ""  # of the field list, the geometry type and the edit date: what a schema change would move

    @classmethod
    def parse(cls, body: bytes, etag: str | None) -> LayerInfo:
        data = arcgis_json(body)
        try:
            fields = tuple(LayerField.model_validate(f) for f in cast("list[Any]", data["fields"]))
        except (KeyError, ValidationError, TypeError) as exc:
            raise ChangedShapeError(f"layer metadata has no readable `fields`: {type(exc).__name__}") from None
        oid = [f.name for f in fields if f.type == "esriFieldTypeOID"]
        if len(oid) != 1:
            raise ChangedShapeError(f"layer metadata names {len(oid)} object id fields, expected 1")
        editing = cast("dict[str, Any]", data.get("editingInfo") or {})
        last_edit = editing.get("lastEditDate")
        max_records = data.get("maxRecordCount")
        geometry_type = cast("str | None", data.get("geometryType"))
        can = cast("dict[str, Any]", data.get("advancedQueryCapabilities") or {})
        shape = "|".join(f"{f.name}:{f.type}" for f in fields) + f"|{geometry_type}|{last_edit}"
        return cls(
            digest=hashlib.sha256(shape.encode()).hexdigest()[:16],
            geometry_type=geometry_type,
            object_id_field=oid[0],
            fields=fields,
            max_record_count=max_records if isinstance(max_records, int) else None,
            last_edit_ms=last_edit if isinstance(last_edit, int) else None,
            paginates=can.get("supportsPagination") is not False,
            etag=etag,
        )


class ArcgisQueryError(ChangedShapeError):
    """The server answered a query with `{"error": {"code": ...}}`. `code` is the one it gave."""

    def __init__(self, message: str, *, code: int | None) -> None:
        super().__init__(message)
        self.code = code


def arcgis_json(body: bytes) -> dict[str, Any]:
    """Parse a body and turn an ArcGIS `{"error": ...}` (often served with HTTP 200) into a typed error."""
    try:
        data = cast("object", json.loads(body))
    except ValueError:
        # An HTML error page from a proxy, or a body cut short: worth another try, so transient.
        if body.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
            raise HtmlAnswerError(f"response is HTML, not JSON ({len(body)} bytes)") from None
        raise TransientError(f"response is not JSON ({len(body)} bytes)") from None
    if not isinstance(data, dict):
        raise ChangedShapeError("response is JSON but not an object")
    obj = cast("dict[str, Any]", data)
    if "error" in obj:
        err = obj["error"]
        code = cast("dict[str, Any]", err).get("code") if isinstance(err, dict) else None
        message = str(cast("dict[str, Any]", err).get("message", "")) if isinstance(err, dict) else str(err)
        text = f"arcgis error {code}: {message}"
        if code in _TRANSIENT_CODES:
            raise TransientError(text)
        if code in _REFUSED_CODES:
            raise RefusedError(text)
        raise ArcgisQueryError(text, code=code if isinstance(code, int) else None)
    return obj
