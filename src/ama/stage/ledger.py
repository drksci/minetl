"""The record ledger (SPEC-INGEST 13.1): every row accounted for at every stage.

A table's ledger is an ordered list of stages. Each stage says how many rows are present (`count`) and,
for the arrow out of it to the next stage, how many stopped there and why (`stopped`, reasons from the
closed list REASONS). The numbers must balance: the count at a stage equals the count at the next
plus what stopped between them, for every arrow of every table, or the run fails.

Later layers extend a ledger without changing its shape: they append stages ("mapped", "resolved",
"in_view", "on_card") to `stages`, and fill the `stopped` of the stage before. Per extraction facet the
same list goes under `facets[<name>]` ("eligible", "handled", "queued", "inferred", "left_as_text").
`check` walks both, so an added stage is balanced by the same code.
"""

from __future__ import annotations

import pyarrow.parquet as pq

from . import Context, pretty, write_if_changed

# The closed list of reasons a row stops (SPEC 13.1), plus the two that the evidence layer can state in writing.
REASONS = (
    "excluded_table",
    "duplicate_row",
    "no_key",
    "failed_check",
    "outside_country",
    "withheld_by_licence",
    "no_rule_yet",
    "budget_reached",
    "publisher_count_mismatch",
    "no_subject",  # L3b: a mapped row whose subject is in neither release (SPEC-MODEL 2.2, 7.2)
)
L2_STAGES = ("discovered", "fetched", "persisted", "staged")


class LedgerError(RuntimeError):
    pass


def stage_entry(stage: str, count: int, stopped: dict[str, int] | None = None) -> dict:
    return {"stage": stage, "count": int(count), "stopped": dict(sorted((stopped or {}).items()))}


def staged_rows(ctx: Context, product: str, table: dict) -> int:
    """Rows actually present in the table's Parquet files (read from the file footers)."""
    total = 0
    for f in table["files"]:
        uri = f"ama://stage/{product}/{table['dir']}/{f['name']}"
        if not ctx.store.exists(uri):
            continue  # a missing file contributes nothing, so the ledger will not balance
        fs, path = ctx.store.resolve(uri)
        with fs.open(path, "rb") as fh:
            total += pq.ParquetFile(fh).metadata.num_rows
    return total


def table_ledger(ctx: Context, product: str, table: dict | None, expected: dict | None = None) -> dict:
    """Ledger of one table. `table` is a unit result's table entry (None when nothing was staged);
    `expected` the manifest's own numbers for a service table whose unit produced no result."""
    t = table or {}
    e = expected or {}
    fetched = t.get("fetched", e.get("fetched"))
    discovered = t.get("discovered", e.get("discovered"))
    discovered = fetched if discovered is None else discovered
    fetched = discovered if fetched is None else fetched
    reason = t.get("reason", e.get("reason"))
    persisted = t.get("rows_read", 0)
    staged = staged_rows(ctx, product, t) if t else 0
    stop_discovered: dict[str, int] = {}
    if discovered is not None and fetched is not None and discovered > fetched and reason:
        stop_discovered[reason if reason in REASONS else "publisher_count_mismatch"] = discovered - fetched
    return {
        "stages": [
            stage_entry("discovered", discovered or 0, stop_discovered),
            stage_entry("fetched", fetched or 0),
            stage_entry("persisted", persisted),
            stage_entry("staged", staged),
        ]
    }


def check_stages(stages: list[dict], label: str) -> list[str]:
    problems: list[str] = []
    for i, s in enumerate(stages):
        bad = [r for r in s["stopped"] if r not in REASONS]
        if bad:
            problems.append(f"{label}: stage {s['stage']} stops rows for reasons outside the closed list: {bad}")
        stopped = sum(s["stopped"].values())
        if i + 1 < len(stages):
            nxt = stages[i + 1]
            if s["count"] != nxt["count"] + stopped:
                problems.append(
                    f"{label}: {s['stage']} {s['count']} != {nxt['stage']} {nxt['count']} + stopped {stopped} "
                    f"({s['count'] - nxt['count'] - stopped:+d} rows unaccounted for)"
                )
        elif stopped:
            problems.append(
                f"{label}: last stage {s['stage']} stops {stopped} rows with no later stage to carry the rest"
            )
    return problems


def check(ledger: dict) -> list[str]:
    """Every arrow of every table (and facet) balances. Returns the problems found; empty means balanced."""
    problems: list[str] = []
    for tid, t in sorted(ledger["tables"].items()):
        problems += check_stages(t["stages"], tid)
        for facet, stages in sorted((t.get("facets") or {}).items()):
            problems += check_stages(stages, f"{tid} [{facet}]")
    return problems


def build(
    ctx: Context, product: str, results: dict[str, dict], expected: dict[str, dict], excluded: dict[str, str]
) -> dict:
    """`results`: staged table id -> unit result table entry. `expected`: manifest service table id -> its own numbers."""
    tables: dict[str, dict] = {}
    for tid in sorted(set(results) | set(expected)):
        tables[tid] = table_ledger(ctx, product, results.get(tid), expected.get(tid))
    ledger = {
        "product": product,
        "reasons": list(REASONS),
        "tables": tables,
        "excluded": dict(sorted(excluded.items())),
    }
    ledger["problems"] = check(ledger)
    ledger["totals"] = totals(ledger)
    return ledger


def totals(ledger: dict) -> dict:
    out: dict[str, int] = {}
    for t in ledger["tables"].values():
        for s in t["stages"]:
            out[s["stage"]] = out.get(s["stage"], 0) + s["count"]
    return {"tables": len(ledger["tables"]), "excluded_tables": len(ledger["excluded"]), "rows_by_stage": out}


def write(ctx: Context, ledger: dict) -> bool:
    """Write `data/manifests/ledger/<product>.json`; raise LedgerError if it does not balance (the file
    is still written, so the imbalance can be read)."""
    changed = write_if_changed(ctx.out_dir("ledger") / f"{ledger['product']}.json", pretty(ledger))
    if ledger["problems"]:
        raise LedgerError(
            f"{ledger['product']}: ledger does not balance: "
            + "; ".join(ledger["problems"][:5])
            + (f" (and {len(ledger['problems']) - 5} more)" if len(ledger["problems"]) > 5 else "")
        )
    return changed
