"""Canonical schemas. This file is the single source of truth for silver and gold columns.

Changing a column here is a schema change: bump SCHEMA_VERSION and update docs/SPEC.md.
"""

from __future__ import annotations

import pyarrow as pa

from . import attributes as _attrs

SCHEMA_VERSION = 9  # 9: gold sites gain the canonical model's site columns (docs/SPEC-MODEL.md 9.2), declared by `gold:` in catalog/model/attributes.yaml and appended after `licences` with their companions; has_resource joins gold (additive). 8: 8: sites gain depth_m, length_m, width_m (additive; docs/SPEC-ATTRIBUTES.md A1.8b, c). 7: features gain DECLINE, depth_min_m, depth_max_m (additive). 6: value-model companion columns on every attribute (docs/SPEC-UOD.md), appended after the base columns; base columns unchanged. 5: feature entity added (SILVER_FEATURES, GOLD_FEATURES); site columns unchanged. 4: silver gains admin1_reported

STATUS = [
    "OPERATING",  # producing now
    "INTERMITTENT",  # worked seasonally / on and off
    "CARE_MAINTENANCE",
    "CLOSED",  # ceased / shut / historic, no remediation information
    "ABANDONED",  # source explicitly says abandoned
    "REHABILITATED",  # closed and remediated
    "UNDEVELOPED",  # occurrence / prospect / never worked
    "OTHER",
    "UNKNOWN",
]
LEGACY_STATUS = ["CLOSED", "ABANDONED", "REHABILITATED"]  # the default "abandoned" view

WORKING_TYPE = ["UNDERGROUND", "OPEN_CUT", "QUARRY", "DIGGINGS", "ALLUVIAL", "OTHER"]

_S = pa.string()

# One row per (source, native id). Sorted by site_uid. The base columns, then the value-model companions.
SILVER_BASE = pa.schema(
    [
        ("site_uid", _S),  # "<source_id>:<native_id>", stable primary key
        ("source_id", _S),
        ("native_id", _S),
        ("name", _S),
        ("alt_names", pa.list_(_S)),
        ("status", _S),  # one of STATUS
        ("status_raw", _S),  # source value, verbatim
        ("site_class_raw", _S),
        ("working_type", _S),  # one of WORKING_TYPE or null
        ("working_type_raw", _S),
        ("commodities_raw", _S),
        ("commodity_codes", pa.list_(_S)),  # source codes, upper-cased, sorted
        ("primary_commodity_code", _S),
        ("lon", pa.float64()),  # geographic degrees, WGS84-compatible (see coord_crs_src)
        ("lat", pa.float64()),
        ("coord_crs_src", _S),
        ("coord_accuracy_m", pa.float64()),
        ("discovery_year", pa.int32()),
        ("has_production", pa.bool_()),
        ("has_resource", pa.bool_()),
        ("depth_m", pa.float64()),  # depth of the workings, metres (SPEC-ATTRIBUTES row 1, 2)
        ("length_m", pa.float64()),
        ("width_m", pa.float64()),
        ("description", _S),
        ("country", _S),  # ISO 3166-1 alpha-2, from the catalogue
        ("admin1", _S),  # ISO 3166-2 (e.g. AU-SA), from the catalogue; null for national sources
        ("admin1_reported", _S),  # ISO 3166-2 mapped from the source's own state column; never used by the resolver
        ("licence", _S),  # licence id of the source, from the catalogue
        ("source_rows", pa.int32()),  # bronze rows collapsed into this site
        ("row_hash", _S),  # sha256 of the bronze rows for this site, first 16 hex
    ]
)

# One row per real-world site of any status, one file per country/admin1. Sorted by ama_id.
GOLD_SITES_BASE = pa.schema(
    [
        ("ama_id", _S),  # "AMA-" + 10 base32 chars, derived from the anchor member
        ("name", _S),
        ("alt_names", pa.list_(_S)),
        ("status", _S),
        ("is_legacy", pa.bool_()),  # status in LEGACY_STATUS; the atlas's default filter
        ("working_type", _S),
        ("commodity_codes", pa.list_(_S)),
        ("primary_commodity_code", _S),
        ("lon", pa.float64()),
        ("lat", pa.float64()),
        ("coord_accuracy_m", pa.float64()),
        ("discovery_year", pa.int32()),
        ("has_production", pa.bool_()),
        ("depth_m", pa.float64()),  # the greatest across members; length_m and width_m likewise
        ("length_m", pa.float64()),
        ("width_m", pa.float64()),
        ("description", _S),
        ("country", _S),
        ("admin1", _S),
        ("anchor_site_uid", _S),  # the member the id and default values come from
        ("member_count", pa.int32()),
        ("sources", pa.list_(_S)),  # distinct source_ids of members, sorted
        ("licences", pa.list_(_S)),
    ]
)

# One row per (ama_id, member silver row): the provenance of every merge.
GOLD_MEMBERS = pa.schema(
    [
        ("ama_id", _S),
        ("site_uid", _S),
        ("source_id", _S),
        ("is_anchor", pa.bool_()),
        ("match_rule", _S),  # self | pin | xref | name_exact | name_geo
        ("match_score", pa.float64()),  # 1.0 for self/xref/pin
    ]
)

FEATURE_TYPE = ["SHAFT", "ADIT", "DECLINE", "PIT", "OPEN_CUT", "DUMP", "TAILINGS", "COSTEAN", "SUBSIDENCE", "OTHER"]
REMEDIATION_STATUS = ["REMEDIATED", "NOT_REMEDIATED", "UNKNOWN"]

# SPEC section 9. One row per (source, native id), sorted by feature_uid. Never a site.
SILVER_FEATURES_BASE = pa.schema(
    [
        ("feature_uid", _S),  # "<source_id>:<native_id>"
        ("source_id", _S),
        ("native_id", _S),
        ("site_native_ref", _S),  # the source's own reference to a site row of the catalogue's `site_ref.source`
        ("feature_type", _S),  # one of FEATURE_TYPE
        ("feature_type_raw", _S),
        ("condition_raw", _S),
        ("hazard_raw", _S),
        ("remediation_status", _S),  # one of REMEDIATION_STATUS
        ("depth_m", pa.float64()),  # a measured depth; null where the source gives only a band
        ("depth_min_m", pa.float64()),  # lower bound of the depth the source states (= depth_m when measured)
        ("depth_max_m", pa.float64()),  # upper bound; null for an open band such as ">20 m"
        ("lon", pa.float64()),
        ("lat", pa.float64()),
        ("coord_crs_src", _S),
        ("country", _S),  # from the catalogue
        ("admin1", _S),
        ("licence", _S),
        ("row_hash", _S),
    ]
)

# Silver features plus the link to a site (SPEC section 9): the source's own reference where
# there is one (`ref`), else the nearest gold site within 250 m (`nearest`), else none.
GOLD_FEATURES_BASE = pa.schema(
    [
        ("feature_uid", _S),
        ("source_id", _S),
        ("native_id", _S),
        ("ama_id", _S),  # null when no site was found
        ("link_rule", _S),  # ref | nearest | none
        ("link_distance_m", pa.float64()),  # metres to the linked site's position; null for `none`
        ("site_native_ref", _S),
        ("feature_type", _S),
        ("feature_type_raw", _S),
        ("condition_raw", _S),
        ("hazard_raw", _S),
        ("remediation_status", _S),
        ("depth_m", pa.float64()),  # a measured depth; null where the source gives only a band
        ("depth_min_m", pa.float64()),  # lower bound of the depth the source states (= depth_m when measured)
        ("depth_max_m", pa.float64()),  # upper bound; null for an open band such as ">20 m"
        ("lon", pa.float64()),
        ("lat", pa.float64()),
        ("coord_crs_src", _S),
        ("country", _S),
        ("admin1", _S),
        ("licence", _S),
    ]
)


def _with_companions(base: pa.Schema, entity: str, table: str) -> pa.Schema:
    """The base columns, then the registry's companion columns (catalog/ontology/attributes.yaml)."""
    return pa.schema(list(base) + _attrs.companion_fields(entity, table))


_TYPES = {
    "text": _S,
    "term": _S,
    "texts": pa.list_(_S),
    "terms": pa.list_(_S),
    "year": pa.int32(),
    "number": pa.float64(),
    "flag": pa.bool_(),
    "count": pa.int32(),
}


def model_fields() -> list[pa.Field]:
    """Gold value columns of the registry's site attributes that are not in GOLD_SITES_BASE: has_resource and the
    model's columns (SPEC-MODEL 9.2), in registry order."""
    base = set(GOLD_SITES_BASE.names)
    return [
        pa.field(c, _TYPES[a["type"]])
        for a in _attrs.entries("site", "gold")
        for c in _attrs.columns(a)
        if c not in base
    ]


SILVER = _with_companions(SILVER_BASE, "site", "silver")
GOLD_SITES_VALUES = pa.schema(list(GOLD_SITES_BASE) + model_fields())  # gold sites before their companions
GOLD_SITES = pa.schema(list(GOLD_SITES_BASE) + model_fields() + _attrs.companion_fields("site", "gold"))
# The full compatibility silver of a re-expressed source (data/silver_full/, SPEC-MODEL 9.1): silver plus the value
# columns gold reads for the model's attributes and their companions (no __member: that is gold's).
_MODEL_SILVER = [
    a for a in _attrs.attributes("site", "gold") if a.get("model_attribute") and a["survivorship"] != "derived_at_gold"
]
SILVER_FULL = pa.schema(
    list(SILVER)
    + [pa.field(a["id"], _TYPES[a["type"]]) for a in _MODEL_SILVER]
    + [
        pa.field(n, pa.float32() if n.endswith(_attrs.CONF) else pa.int32() if n.endswith(_attrs.BASIS) else _S)
        for a in _MODEL_SILVER
        for n in _attrs.companion_names(a, "site", "silver")
    ]
)
SILVER_FEATURES = _with_companions(SILVER_FEATURES_BASE, "feature", "silver")
GOLD_FEATURES = _with_companions(GOLD_FEATURES_BASE, "feature", "gold")
