"""What an ArcGIS layer says about itself, how its JSON answers are read, and how it is queried by object id (shared by
the live and staged layers and the image service's catalogue)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Sequence
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, ValidationError
from pyproj import CRS
from pyproj.exceptions import CRSError

from minetl.connectors.drive import Ask, Get, json_answer
from minetl.connectors.ports import FIELD_ALIAS, FIELD_CODES, FIELD_DESCRIPTION
from minetl.core.errors import ChangedShapeError, HtmlAnswerError, RefusedError, TransientError

ID_CHUNK = 100  # object ids a request names (200 seven-digit ids made a URL a host refused)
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
        oid = [f.name for f in fields if f.type == OID_TYPE]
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


OID_TYPE = "esriFieldTypeOID"


class ArcgisQueryError(ChangedShapeError):
    """The server answered a query with `{"error": {"code": ...}}`. `code` is the one it gave."""

    def __init__(self, message: str, *, code: int | None) -> None:
        super().__init__(message)
        self.code = code


def arcgis_json(body: bytes) -> dict[str, Any]:
    """Parse a body and turn an ArcGIS `{"error": ...}` (often served with HTTP 200) into a typed error."""
    try:
        data = cast("object", json_answer(body, "response is not JSON"))
    except TransientError:
        if body.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
            raise HtmlAnswerError(f"response is HTML, not JSON ({len(body)} bytes)") from None
        raise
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


def stated_crs(body: bytes) -> str | None:
    """The `spatialReference` of a query page, in a form pyproj reads; None where it states none. Esri's numbers are
    EPSG's where EPSG has one, and its own otherwise."""
    said = cast("dict[str, Any]", arcgis_json(body).get("spatialReference") or {})
    if not (number := said.get("latestWkid") or said.get("wkid")):
        return cast("str | None", said.get("wkt"))
    try:
        return CRS.from_epsg(number).to_string()
    except CRSError:
        return f"ESRI:{number}"


def described(body: bytes) -> dict[str, dict[str, str]]:
    """What a layer's description says of each field, as served: its alias where that is not its name, its description
    and its coded values."""
    out: dict[str, dict[str, str]] = {}
    for said in cast("list[dict[str, Any]]", arcgis_json(body).get("fields") or []):
        name, alias = str(said["name"]), said.get("alias")
        codes = cast("dict[str, Any]", said.get("domain") or {}).get("codedValues")
        found = {
            FIELD_ALIAS: str(alias) if alias and alias != name else "",
            FIELD_DESCRIPTION: str(said.get("description") or ""),
            FIELD_CODES: json.dumps(codes, ensure_ascii=False) if codes else "",
        }
        if kept := {k: v for k, v in found.items() if v}:
            out[name] = kept
    return out


def copyright_texts(get: Get, asks: Iterable[Ask]) -> Iterator[str]:
    """The `copyrightText` of each description that `get` holds."""
    for ask in asks:
        if held := get.held(ask):
            yield str(arcgis_json(held.reply.body).get("copyrightText") or "")


def query_params(
    where: str,
    *,
    crs: str | None,
    order: str | None = None,
    offset: int | None = None,
    geometry: bool = True,
    out_fields: str = "*",
) -> dict[str, str | int]:
    """The parameters of a `/query`, with geometry in `crs` when it is an EPSG code."""
    params: dict[str, str | int] = {
        "where": where,
        "outFields": out_fields,
        "returnGeometry": "true" if geometry else "false",
        "f": "json",
    }
    if order is not None:
        params["orderByFields"] = order
    if offset is not None:
        params["resultOffset"] = offset
    if crs is not None and crs.startswith("EPSG:") and crs[5:].isdigit():
        params["outSR"] = int(crs[5:])
    return params


def object_ids(
    get: Get, url: str, where: str, envelopes: Sequence[tuple[float, float, float, float]] = ()
) -> tuple[int, ...]:
    """Every object id a `/query` address gives, sorted: one request, or one for each envelope of a study area."""
    found: set[int] = set()
    for envelope in envelopes or (None,):
        params: dict[str, str | int] = {"where": where, "returnIdsOnly": "true", "f": "json"}
        if envelope is not None:
            params |= {
                "geometry": ",".join(f"{v:.6f}" for v in envelope),
                "geometryType": "esriGeometryEnvelope",
                "inSR": 4326,
                "spatialRel": "esriSpatialRelIntersects",
            }
        ids = arcgis_json(get(Ask(url, params, hold=True)).body).get("objectIds")
        if ids is not None and not (
            isinstance(ids, list) and all(isinstance(i, int) for i in cast("list[object]", ids))
        ):
            raise ChangedShapeError("returnIdsOnly gave no list of integer `objectIds`")
        found |= set(cast("list[int]", ids or []))
    return tuple(sorted(found))


def features_of(body: bytes) -> list[Any]:
    """The `features` of a query page."""
    features = arcgis_json(body).get("features")
    if not isinstance(features, list):
        raise ChangedShapeError("a query page has no `features` list")
    return cast("list[Any]", features)


def require_rows(body: bytes, oid: str, ids: Sequence[int]) -> None:
    """A query by object id gives every row asked for."""
    got = {cast("dict[str, Any]", f.get("attributes") or {}).get(oid) for f in features_of(body)}
    if missing := set(ids) - got:
        raise ChangedShapeError(f"a query by object id gave {len(missing)} of {len(ids)} rows too few")
