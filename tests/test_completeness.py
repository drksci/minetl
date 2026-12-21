"""The generated completeness matrix: current, well formed, and computed from manifests."""

from __future__ import annotations

import json
import re

import yaml

from ama import completeness, config
from stage_fixtures import make_ctx, put_service, rec, table_entry, write_manifest
from ama.stage import app

CELL = re.compile(r"^(done|not started|partial \(.+\))$")
COLUMNS = ("raw", "staged", "mapped", "harmonised", "gold", "explorer", "text", "tests")


def test_committed_file_is_current():
    path = config.ROOT / "docs" / "SOURCE-COMPLETENESS.md"
    assert path.read_text() == completeness.generate(), "stale: run `uv run python -m ama.completeness` and commit"


def parse_rows(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        if line.startswith("| ") and not line.startswith("| Publisher"):
            rows.append([c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]])
    return rows


def test_every_status_cell_is_done_partial_or_not_started():
    rows = parse_rows((config.ROOT / "docs" / "SOURCE-COMPLETENESS.md").read_text())
    assert len(rows) >= 80  # nothing known was lost: 15 + 50 + 17 hand-written rows and then some
    for r in rows:
        assert len(r) == 13
        for name, cell in zip(COLUMNS, r[4:12]):
            assert CELL.match(cell), (r[1], name, cell)


def test_no_hand_written_row_was_lost_in_the_move_to_yaml():
    known = yaml.safe_load((config.ROOT / "docs" / "completeness-known.yaml").read_text())
    tables = {r["table"] for s in known["sections"] for r in s["rows"]}
    text = (config.ROOT / "docs" / "SOURCE-COMPLETENESS.md").read_text()
    assert len(tables) == 68 and all(t in text for t in tables)


def tree(tmp_path):
    ctx = make_ctx(tmp_path, "data/manifests")
    h1 = put_service(ctx, "prod", "sites", [rec(str(i), {"a": i, "b": "x" if i < 40 else 2}) for i in range(50)])
    h2 = put_service(ctx, "prod", "partial", [rec(str(i), {"a": i}) for i in range(10)])
    write_manifest(
        ctx,
        "prod",
        {
            "sites": table_entry([h1], 50, [("a", "esriFieldTypeInteger"), ("b", "esriFieldTypeInteger")]),
            "partial": table_entry([h2], 10, publisher_rows=30, count_mismatch_reason="server stopped at 10"),
        },
        excluded={"9": "group layer"},
    )
    app.run(ctx, db_path=tmp_path / "db")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/completeness-known.yaml").write_text(
        yaml.safe_dump(
            {
                "preamble": "# T",
                "sections": [
                    {
                        "id": "s",
                        "title": "Known ({n})",
                        "rows": [
                            {
                                "publisher": "P",
                                "table": "Sites: `sites`",
                                "upstream_rows": "?",
                                "columns": "?",
                                "raw": "x",
                                "staged": "x",
                                "mapped": "partial (some)",
                                "harmonised": "not started",
                                "gold": "not started",
                                "explorer": "not started",
                                "text": "not started",
                                "tests": "x",
                                "notes": "by hand",
                                "match": {"product": "prod", "table": "sites"},
                            },
                            {
                                "publisher": "P",
                                "table": "Elsewhere",
                                "upstream_rows": "5",
                                "columns": "2",
                                "raw": "not started",
                                "staged": "not started",
                                "mapped": "not started",
                                "harmonised": "not started",
                                "gold": "not started",
                                "explorer": "not started",
                                "text": "not started",
                                "tests": "not started",
                                "notes": "",
                            },
                        ],
                    }
                ],
            }
        )
    )
    return tmp_path


def test_cells_come_from_the_manifests_and_unmatched_tables_get_rows(tmp_path):
    root = tree(tmp_path)
    text = completeness.generate(root)
    rows = {r[1]: r for r in parse_rows(text)}
    s = rows["Sites: `sites`"]
    assert s[2:4] == ["50", "2"] and s[4] == "done" and s[5] == "done" and s[6] == "partial (some)"
    assert s[11].startswith("partial (ingest and stage contracts and the record ledger cover it")
    assert "by hand" in s[12] and "1 column(s) hold values that do not fit their type" in s[12]
    assert rows["Elsewhere"][2] == "5"
    p = rows["prod: `partial`"]  # not described by hand: a generated row
    assert p[4] == "partial (10 of 30 rows landed: server stopped at 10)" and p[5] == "done"
    assert rows["prod: `9`"][4] == "not started" and "excluded: group layer" in rows["prod: `9`"][12]
    assert "## Known (2)" in text and "## Tables of the evidence layer (generated from the manifests)" in text
    assert text == completeness.generate(root)  # deterministic


def test_a_changed_manifest_makes_the_file_stale(tmp_path):
    root = tree(tmp_path)
    before = completeness.generate(root)
    path = root / "data/manifests/stage/prod.json"
    m = json.loads(path.read_text())
    m["tables"]["sites"]["rows"] = 49
    path.write_text(json.dumps(m))
    after = completeness.generate(root)
    assert after != before and "partial (49 of 50 rows staged)" in after
