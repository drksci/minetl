"""Every name, path, id and hash of the rebuild (docs/minetl/rebuild/NAMING.md). Pure: no I/O, no clock, no environment.

Nothing outside this package builds a dataset path or a key; `tests/minetl/rebuild/test_contracts.py` enforces it and
runs the conformance vectors under `vectors/`, which a TypeScript implementation must pass unchanged.
"""

from minetl.contracts.columns import BASE_COLUMNS, COMMON_COLUMNS
from minetl.contracts.errors import ContractError
from minetl.contracts.keys import (
    base32,
    cell_id,
    input_hash,
    jcs,
    params_hash,
    plain,
    row_hash,
    sha256_hex,
    snapshot_id,
    unit_id,
)
from minetl.contracts.names import check_name, check_source_id, resource_name
from minetl.contracts.paths import (
    blob_path,
    docs_path,
    facet_card_path,
    facet_partition,
    facet_path,
    facet_prefix,
    part_number,
    raw_pack_path,
    raw_path,
    raw_prefix,
    schema_path,
    snapshot_path,
    snapshot_prefix,
    source_card_path,
    staging_path,
    table_path,
    table_resource,
    table_staging_path,
    tables_prefix,
)
from minetl.contracts.types import Completion, ErrorClass, Missing, Origin, ResourceKind, Storage, UnitStatus

__all__ = [
    "BASE_COLUMNS",
    "COMMON_COLUMNS",
    "Completion",
    "ContractError",
    "ErrorClass",
    "Missing",
    "Origin",
    "ResourceKind",
    "Storage",
    "UnitStatus",
    "base32",
    "blob_path",
    "cell_id",
    "check_name",
    "check_source_id",
    "docs_path",
    "facet_card_path",
    "facet_partition",
    "facet_path",
    "facet_prefix",
    "input_hash",
    "jcs",
    "params_hash",
    "part_number",
    "plain",
    "raw_pack_path",
    "raw_path",
    "raw_prefix",
    "resource_name",
    "row_hash",
    "schema_path",
    "sha256_hex",
    "snapshot_id",
    "snapshot_path",
    "snapshot_prefix",
    "source_card_path",
    "staging_path",
    "table_path",
    "table_resource",
    "table_staging_path",
    "tables_prefix",
    "unit_id",
]
