"""Which listed key spaces a column's values are keys of (`openspec/changes/unify-layer`, design section 5)."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from minetl.unify.columns import Column
from minetl.unify.relations import listed_keys

pytestmark = pytest.mark.fast


def _stored(root: Path, source: str, columns: dict[str, list[int]]) -> dict[str, list[Path]]:
    path = root / f"{source}.parquet"
    pq.write_table(pa.table(columns), path)
    return {"data": [path]}


def test_a_column_says_which_listed_key_spaces_hold_its_values(tmp_path: Path) -> None:
    numbers = [n * n + 1000 for n in range(200)]
    stored = {
        "xx_register": _stored(tmp_path, "xx_register", {"NUM": numbers, "ROW": list(range(200))}),
        "xx_other": _stored(
            tmp_path, "xx_other", {"SITE": numbers[:150] * 2, "YEAR": [1900 + n % 90 for n in range(300)]}
        ),
    }
    found = listed_keys(stored, {"xx_register": "xx_register"})
    held = {"key_space": "xx_register", "source": "xx_register", "share_found": 1.0}
    assert found == {("xx_other", "data", "SITE"): [held]}  # its own source's numbering says nothing about it
    # of two that hold each other's, only the later is shown the earlier
    both = listed_keys(stored, {"xx_register": "xx_register", "xx_other": "xx_other"})
    assert list(both) == [("xx_other", "data", "SITE")]
    shown = Column("xx_other", "data", "SITE", _FACTS, listed=(held,)).shown(3)
    assert shown["equals"] == [held]
    assert "equals" in shown["may_rest_on"]


_FACTS = dict.fromkeys(("alias", "description", "unit", "low", "high", "shapes", "words", "separator")) | {
    "type": "int64",
    "rows": 300,
    "count": 300,
    "distinct": 150,
    "names_people": False,
}
