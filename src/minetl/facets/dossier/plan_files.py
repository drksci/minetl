"""Plan files of a site, by rule and with no fetch: the files of its open catalogue documents whose published names
show a plan or section of the workings (level plans, longitudinal and cross sections, mine and surface plans of
workings, stope and underground surveys). A site selection's plan multiplier reads `n_plan_files` (FACETS.md)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, cast

import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

COLUMNS = ("site_id", "n_plan_files", "n_plan_documents", "files")


def _uses(p: Mapping[str, Any]) -> list[str]:
    return [str(p["candidates"])]


def plan_names(
    rows: Sequence[Mapping[str, Any]], include: re.Pattern[str], subject: re.Pattern[str], exclude: re.Pattern[str]
) -> dict[str, list[str]]:
    """Per site, the `urn | name` of each file of an open document whose name is a plan or section (`include`) of the
    workings (`subject`) and not of exploration or regional data (`exclude`)."""
    out: dict[str, list[str]] = {}
    for r in rows:
        if not (r.get("in_catalogue") and r.get("is_open")) or r.get("override") == "exclude":
            continue  # a document a reviewer excluded is about another site
        for f in cast("list[str]", r.get("files") or []):
            urn, _, rest = f.partition(" | ")
            name = rest.split(" | ", 1)[0]
            if include.search(name) and subject.search(name) and not exclude.search(name):
                got = out.setdefault(str(r["site_id"]), [])
                if f"{urn} | {name}" not in got:
                    got.append(f"{urn} | {name}")
    return out


@executor("rule", "plan_files", uses=_uses)
def plan_files(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    include = re.compile(str(p["include"]), re.IGNORECASE)
    subject = re.compile(str(p["subject"]), re.IGNORECASE)
    exclude = re.compile(str(p["exclude"]), re.IGNORECASE)
    found = plan_names(inputs[str(p["candidates"])].to_pylist(), include, subject, exclude)
    sites = sorted(found)
    return pa.table({
        "site_id": sites,
        "n_plan_files": [len(found[s]) for s in sites],
        "n_plan_documents": [len({f.split(" | ")[0].rsplit("/", 1)[0] for f in found[s]}) for s in sites],
        "files": [found[s] for s in sites],
    })  # fmt: skip
