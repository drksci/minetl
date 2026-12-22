"""Source entries: the catalogue files in `catalog/sources/*.yaml`, loaded and validated (ARCHITECTURE section 4).

`catalog/sources` is minetl's to maintain (D162). An entry's hash goes into the extraction's memo key and
into an edition, so a changed entry refetches and an unchanged one does not.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal, cast

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from minetl.connectors.ports import ConnectorSpec
from minetl.core.errors import ChangedShapeError, IdError
from minetl.core.ids import source_id_to_path
from minetl.core.sourceinfo import SourceInfo
from minetl.sources.study import load_study_area

BBox = tuple[float, float, float, float]  # lon_min, lat_min, lon_max, lat_max


class Admission(BaseModel):
    """What an entry says about its own admission checks (PIPELINE 5.2); the defaults are the strict ones."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_row_drop: float = 0.10
    min_in_bbox: float = 0.99
    min_in_bbox_reason: str | None = None  # why a lower `min_in_bbox` is right for this source
    count_mismatch_reason: str | None = None
    repeated_native_ids_reason: str | None = (
        None  # the publisher serves a key on more than one row, and says why it is kept
    )
    native_id_unique: Literal["table", "source"] = "table"  # the key is unique within a table, or across all of them


class IdentityPeer(BaseModel):
    """Another source whose keys are compared with this one's (the same publisher's number may be held there)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    column: str | None = None  # that source's name for the key, when it differs


class IdentityMatch(BaseModel):
    """How the records of a compiled or supplementary source find the register's site they are another record of
    (`registry/sites.py`): the same normalised name within `within_m`, else any record within `copied_within_m`. Such a
    record joins at most one site and never joins two; a record that finds none is a site of its own."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    within_m: float
    copied_within_m: float = 0.0
    reason: str = ""


class Identity(BaseModel):
    """How rows of one source are one site: the key and who else holds it (`registry/identity.py`), and how its records
    join another source's (`match`, `registry/sites.py`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str | None = None  # the column that carries the publisher's number
    match: IdentityMatch | None = None
    object_id: str = (
        "objectid"  # the column that orders rows of one layer; the kept row is the first by layer, then this
    )
    compare_with: tuple[IdentityPeer, ...] = ()


class SourceEntry(BaseModel):
    """The fields extraction reads. Licence and attribution fields stay in the file for the gate and the cards."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    source_id: str
    kind: str  # a connector kind (connectors/registry.py): a protocol, never a source
    url: str
    options: dict[str, Any] = {}  # the kind's own keys, validated by its `Options` model when the connector is built
    country: str
    cadence: str = "weekly"  # weekly or monthly
    native_id: str = ""  # the publisher's key column; a raster source has none
    priority: int = 100  # lower outranks when two sources state the same site
    crs: str | None = None  # "EPSG:4283"
    mapping: str | None = None  # the stem of `catalog/mappings/<stem>.yaml` that expresses the source's rows
    admission: Admission = Admission()
    identity: Identity | None = None  # present when rows of several layers can be one site
    entry_sha256: str = ""

    @property
    def spec(self) -> ConnectorSpec:
        return ConnectorSpec(source_id=self.source_id, kind=self.kind, url=self.url, crs=self.crs, options=self.options)

    def mapping_table(self, table: str) -> str:
        """The mapping's table for one of the source's tables: the layer itself, or for a single layer its id."""
        return table if "layers" in self.options else self.url.rstrip("/").rsplit("/", 1)[-1]


def entry_hash(raw: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(raw, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def _with_envelopes(catalog_dir: Path, body: dict[str, Any]) -> dict[str, Any]:
    """An `arcgis` entry that names a study area reads the area's boxes: the name becomes `options.envelopes`, so the
    entry's hash changes when the area does."""
    options = cast("dict[str, Any]", body.get("options") or {})
    if body.get("kind") != "arcgis" or "study_area" not in options:
        return body
    area = load_study_area(catalog_dir, str(options["study_area"]))
    rest = {k: v for k, v in options.items() if k != "study_area"}
    return {**body, "options": {**rest, "envelopes": [list(box) for box in area.boxes()]}}


def load_entry(catalog_dir: Path, source_id: str) -> SourceEntry:
    """The entry for `source_id` from `catalog/sources/*.yaml`; the other entries are not validated."""
    source_id_to_path(source_id)  # raises IdError outside the grammar
    for path in sorted((catalog_dir / "sources").glob("*.yaml")):
        data = cast("object", yaml.safe_load(path.read_text()))
        raw = cast("dict[str, Any]", data).get(source_id) if isinstance(data, dict) else None
        if not isinstance(raw, dict):
            continue
        body = _with_envelopes(catalog_dir, cast("dict[str, Any]", raw))
        try:
            return SourceEntry.model_validate({**body, "source_id": source_id, "entry_sha256": entry_hash(body)})
        except ValidationError as exc:
            first = exc.errors()[0]
            raise ChangedShapeError(
                f"catalogue entry {source_id} in {path.name}: {first['loc']}: {first['msg']}"
            ) from None
    raise ChangedShapeError(f"no catalogue entry for {source_id} in {catalog_dir / 'sources'}")


def load_raw_entries(catalog_dir: Path, folder: str = "sources") -> dict[str, dict[str, Any]]:
    """Every entry of `catalog/<folder>/*.yaml` as written (study areas expanded), by source id, unvalidated: for a
    sweep over the catalogue, the planned entries of `enrich/sources` included."""
    out: dict[str, dict[str, Any]] = {}
    for path in sorted((catalog_dir / folder).glob("*.yaml")):
        data = cast("object", yaml.safe_load(path.read_text()))
        if not isinstance(data, dict):
            continue
        for source_id, raw in cast("dict[str, Any]", data).items():
            if isinstance(raw, dict):
                out[str(source_id)] = _with_envelopes(catalog_dir, cast("dict[str, Any]", raw))
    return out


def country_bbox(catalog_dir: Path, country: str) -> BBox | None:
    """The country's sanity box from `catalog/countries.yaml`; None when it has none."""
    data = cast("object", yaml.safe_load((catalog_dir / "countries.yaml").read_text()))
    if not isinstance(data, dict):
        return None
    entry = cast("dict[str, Any]", data).get(country)
    box = cast("dict[str, Any]", entry).get("bbox") if isinstance(entry, dict) else None
    if isinstance(box, list) and len(cast("list[Any]", box)) == 4:
        lon0, lat0, lon1, lat1 = (float(v) for v in cast("list[Any]", box))
        return lon0, lat0, lon1, lat1
    return None


def load_source_infos(catalog_dir: Path) -> dict[str, SourceInfo]:
    """The descriptive and licence fields of every entry in `catalog/sources/*.yaml`, for the gate and the cards."""
    countries = cast("object", yaml.safe_load((catalog_dir / "countries.yaml").read_text()))
    country_table = cast("dict[str, Any]", countries) if isinstance(countries, dict) else {}
    out: dict[str, SourceInfo] = {}
    for path in sorted((catalog_dir / "sources").glob("*.yaml")):
        data = cast("object", yaml.safe_load(path.read_text()))
        if not isinstance(data, dict):
            continue
        for source_id, raw in cast("dict[str, Any]", data).items():
            if not isinstance(raw, dict):
                continue
            body = cast("dict[str, Any]", raw)
            try:
                source_id_to_path(str(source_id))
            except IdError:
                continue  # an id with no URN (the survey's two-part ids) cannot be published or gated yet
            country = str(body.get("country", ""))
            entry = country_table.get(country)
            names = cast("dict[str, Any]", entry) if isinstance(entry, dict) else {}
            admin1 = body.get("admin1")
            admin1_names = cast("dict[str, Any]", names.get("admin1") or {})
            out[str(source_id)] = SourceInfo(
                source_id=str(source_id),
                title=str(body.get("title", source_id)),
                publisher=str(body.get("publisher", "")),
                country=country,
                country_name=str(names.get("name", country)),
                admin1=str(admin1) if admin1 else None,
                admin1_name=str(admin1_names.get(str(admin1), admin1)) if admin1 else None,
                kind=str(body.get("kind", "")),
                url=str(body["url"]) if body.get("url") else None,
                licence=str(body["licence"]) if body.get("licence") else None,
                licence_url=str(body["licence_url"]) if body.get("licence_url") else None,
                licence_evidence=str(body["licence_evidence"]) if body.get("licence_evidence") else None,
                attribution=str(body["attribution"]) if body.get("attribution") else None,
                redistribute=body["redistribute"] if isinstance(body.get("redistribute"), bool) else None,
                entry_sha256=entry_hash(body),
            )
    return out
