"""The conformance vectors of `minetl.contracts`, and the rule that nothing else builds a dataset path.

The vector files are the contract shared with any other implementation (NAMING.md section 8): this test only runs them.
"""

from __future__ import annotations

import json
import re
import struct
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from minetl import contracts
from minetl.contracts import names, paths, types

pytestmark = pytest.mark.fast

ROOT = Path(contracts.__file__).parent
SRC = ROOT.parent

# a cell JSON cannot hold is written in a vector as `{"$<type>": <text>}`
CELLS: dict[str, Callable[[str], object]] = {
    "$datetime": datetime.fromisoformat,
    "$date": date.fromisoformat,
    "$bytes": bytes.fromhex,
    "$decimal": Decimal,
    "$integer": int,
}


def _cell(value: Any) -> Any:
    if isinstance(value, list):
        return [_cell(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    if not isinstance(value, dict):
        return value
    struct_ = cast("dict[str, Any]", value)
    names = list(struct_)
    if len(names) == 1 and names[0] in CELLS:
        return CELLS[names[0]](struct_[names[0]])
    return {k: _cell(v) for k, v in struct_.items()}


# what a vector names that is not a function of the package as it is: each takes the one value the vector gives
OF_ONE: dict[str, Callable[[Any], object]] = {
    "sha256_hex_text": lambda s: contracts.sha256_hex(s.encode()),
    "base32_text": lambda s: contracts.base32(s.encode()),
    "jcs": lambda v: contracts.jcs(v).decode(),
    "jcs_hex": lambda v: contracts.jcs(v).hex(),
    "jcs_ieee754": lambda bits: contracts.jcs(struct.unpack(">d", bytes.fromhex(bits))[0]).decode(),
    "plain": lambda v: contracts.plain(_cell(v)),
}


FUNCTIONS: dict[str, Any] = {
    **{n: getattr(contracts, n) for n in contracts.__all__ if callable(getattr(contracts, n))},
    **OF_ONE,
    "check_name": names.check_name,
    "check_source_id": names.check_source_id,
}


def _vectors() -> list[Any]:
    out: list[Any] = []
    for name in ("keys.json", "paths.json", "names.json"):
        for v in json.loads((ROOT / "vectors" / name).read_text()):
            out.append(pytest.param(v, id=f"{v['fn']}: {v['name']}"))
    return out


@pytest.mark.parametrize("vector", _vectors())
def test_vector(vector: dict[str, Any]) -> None:
    fn = FUNCTIONS[vector["fn"]]
    if vector.get("error"):
        with pytest.raises(contracts.ContractError):
            fn(*vector["input"])
    else:
        assert fn(*vector["input"]) == vector["expected"]


def test_every_path_and_key_function_has_a_vector() -> None:
    covered = {v.values[0]["fn"] for v in _vectors()}
    public = {n for n in contracts.__all__ if n.endswith(("_path", "_id", "_hash")) or n in {"jcs", "plain"}}
    assert public <= covered, sorted(public - covered)


def test_every_type_of_cell_has_a_vector() -> None:
    used = " ".join(json.dumps(v.values[0]["input"]) for v in _vectors() if v.values[0]["fn"] == "plain")
    assert not [name for name in CELLS if f'"{name}"' not in used]


def test_enums_match_the_vectors() -> None:
    expected = json.loads((ROOT / "vectors" / "enums.json").read_text())
    for name, values in expected.items():
        assert [m.value for m in getattr(types, name)] == values, name


LITERAL = re.compile(r"""["'](raw|blobs|tables|facets|snapshots|staging)/""")
REBUILD_PACKAGES = ("store", "landing", "producers", "engine", "harness", "runner")


def test_no_dataset_path_literal_outside_contracts() -> None:
    offenders: list[str] = []
    for package in REBUILD_PACKAGES:
        for file in sorted((SRC / package).rglob("*.py")) if (SRC / package).is_dir() else []:
            for n, line in enumerate(file.read_text().splitlines(), 1):
                if LITERAL.search(line):
                    offenders.append(f"{file.relative_to(SRC)}:{n}")
    assert not offenders, f"dataset paths are built by minetl.contracts.paths only: {offenders}"


def test_the_literal_check_catches_a_planted_path() -> None:
    assert LITERAL.search('path = "facets/site"')
    assert not LITERAL.search("path = contracts.facet_path('site', 'all', 0)")


def test_the_manifest_has_one_name() -> None:
    assert paths.MANIFEST == "manifest.json"


def test_the_engine_hashes_rows_as_the_contract_does() -> None:
    from datetime import UTC, datetime
    from decimal import Decimal

    import pyarrow as pa

    from minetl.engine.stamp import row_hashes

    rows = [
        {
            "a": "é\n",
            "n": 1,
            "big": 2**60,
            "x": 1.5,
            "whole": 9007199254740992.0,
            "money": Decimal("12.50"),
            "t": datetime(2026, 1, 2, tzinfo=UTC),
            "b": b"\x00\xff",
            "l": ["x", None],
            "ok": True,
            "none": None,
        },
        {
            "a": None,
            "n": None,
            "big": -(2**60),
            "x": 1e-7,
            "whole": 1e21,
            "money": None,
            "t": None,
            "b": None,
            "l": None,
            "ok": False,
            "none": None,
        },
    ]
    schema = pa.schema(
        [
            ("a", pa.string()),
            ("n", pa.int32()),
            ("big", pa.int64()),
            ("x", pa.float64()),
            ("whole", pa.float64()),
            ("money", pa.decimal128(19, 4)),
            ("t", pa.timestamp("s", tz="UTC")),
            ("b", pa.binary()),
            ("l", pa.list_(pa.string())),
            ("ok", pa.bool_()),
            ("none", pa.string()),
        ]
    )
    table = pa.Table.from_pylist(rows, schema=schema)
    assert row_hashes(table) == [contracts.row_hash(r) for r in table.to_pylist()]
