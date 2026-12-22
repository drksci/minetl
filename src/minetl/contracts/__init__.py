"""Every name, path, id and hash of the rebuild (docs/minetl/rebuild/NAMING.md). Pure: no I/O, no clock, no environment.

Nothing outside this package builds a dataset path or a key; `tests/minetl/rebuild/test_contracts.py` enforces it and
runs the conformance vectors under `vectors/`, which a TypeScript implementation must pass unchanged.
"""

from minetl.contracts.errors import ContractError
from minetl.contracts.keys import (
    base32,
    cell_id,
    input_hash,
    jcs,
    params_hash,
    row_hash,
    sha256_hex,
    snapshot_id,
    unit_id,
)
from minetl.contracts.names import check_name, check_source_id
from minetl.contracts.paths import (
    blob_path,
    edition_path,
    facet_path,
    history_path,
    raw_path,
    snapshot_path,
    staging_path,
    table_path,
)
from minetl.contracts.types import Backfill, ErrorClass, Missing, Origin, ResourceKind, RowStatus, Storage, UnitStatus

__all__ = [
    "Backfill",
    "ContractError",
    "ErrorClass",
    "Missing",
    "Origin",
    "ResourceKind",
    "RowStatus",
    "Storage",
    "UnitStatus",
    "base32",
    "blob_path",
    "cell_id",
    "check_name",
    "check_source_id",
    "edition_path",
    "facet_path",
    "history_path",
    "input_hash",
    "jcs",
    "params_hash",
    "raw_path",
    "row_hash",
    "sha256_hex",
    "snapshot_id",
    "snapshot_path",
    "staging_path",
    "table_path",
    "unit_id",
]
