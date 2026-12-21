"""`infer:judge_links`: a model reads each link and says whether the record is about the site (D160, an `infer` case).

Only for what rules could not settle (D134). The request carries the site's name and area and the record's kind,
title and
how the link was found; the answer is one of `about`, `field`, `neighbour`, `unrelated` with a one-line reason,
validated
against a JSON schema. Answers are `inferred`, stamped with the adapter and model, memoised by input hash and prompt
version, and never promote to `source`. With no answer yet the facet is `pending` and the requests file says what is
wanted (the `session` adapter, D161); with the `batch` adapter the budget level `model` is checked first.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.core.errors import FacetFailedError
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext
from minetl.facets.runner_errors import FacetPendingError
from minetl.services.claude import AiRequest

PROMPT_VERSION = "judge-links-1"
SYSTEM = (
    "You judge whether a historical or administrative record is about one specific mine site in Queensland, "
    "Australia. Answer `about` when the record is clearly about this very site (its name and place agree), `field` "
    "when it is about the district, field or town the site lies in or a group of workings, `neighbour` when it names "
    "a different mine or site close by, `unrelated` when it is about something else or you cannot tell from the text "
    "given. Do not guess: when the text does not support `about`, choose `field`, `neighbour` or `unrelated`. "
    "Reply with the JSON object only."
)
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {"enum": ["about", "field", "neighbour", "unrelated"]},
        "reason": {"type": "string", "maxLength": 200},
    },
    "required": ["verdict", "reason"],
    "additionalProperties": False,
}


@executor("infer", "judge_links", uses=["links", "sites", "areas"])
def judge_links(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    if ctx.ai is None:
        raise FacetFailedError("judge_links needs an AI adapter")
    sites = {r["site_id"]: r for r in inputs["sites"].to_pylist()}
    areas = {r["site_id"]: r for r in inputs["areas"].to_pylist()}
    links = inputs["links"].to_pylist()
    wanted = cast("list[str] | None", ctx.params.get("methods"))
    requests: list[tuple[dict[str, Any], AiRequest]] = []
    per_group = ctx.params.get("per_group")  # an eval: a fixed, hash-ordered sample of each source and method
    seen: dict[tuple[str, str], int] = {}
    if per_group:
        links.sort(key=lambda r: hashlib.sha256(f"{r['site_id']}|{r['record_id']}".encode()).hexdigest())
    for link in links:
        if wanted and link["link_method"] not in wanted:
            continue
        group = (str(link["source_id"]), str(link["link_method"]))
        if per_group:
            seen[group] = seen.get(group, 0) + 1
            if seen[group] > int(per_group):
                continue
        site, area = sites.get(link["site_id"]), areas.get(link["site_id"], {})
        if site is None:
            continue
        text = (
            f"Site: {site['name']}\nLocality: {area.get('locality') or 'unknown'}; local government area: "
            f"{area.get('lga') or 'unknown'}; mining district: {area.get('mining_district') or 'unknown'}\n"
            f"Record kind: {link['record_kind']}\nRecord title: {link['title']}\nFound by: {link['link_method']} "
            f"({link['evidence']})"
        )
        digest = hashlib.sha256(text.encode()).hexdigest()
        requests.append((link, AiRequest(
            subject=f"urn:minetl:site:{str(link['site_id']).lower().removeprefix('ama-')}",
            input_hash=f"{link['record_id']}:{digest}"[:120], prompt_version=PROMPT_VERSION, system=SYSTEM,
            input=text, output_schema=SCHEMA, max_tokens=200,
        )))  # fmt: skip
    got = ctx.ai.submit([r for _, r in requests])
    if got.pending.custom_ids:
        raise FacetPendingError(f"{len(got.pending.custom_ids)} judgements wanted in {got.pending.requests_path}")
    cols: dict[str, list[Any]] = {
        c: [] for c in ("site_id", "source_id", "record_kind", "record_id", "verdict", "reason", "model", "adapter")
    }
    for link, req in requests:
        a = got.answers[req.custom_id]
        for c, v in zip(
            cols,
            (
                link["site_id"],
                link["source_id"],
                link["record_kind"],
                link["record_id"],
                a.output["verdict"],
                a.output["reason"],
                a.model,
                a.adapter,
            ),
            strict=True,
        ):
            cols[c].append(v)
    return pa.Table.from_pydict({c: pa.array(v, type=pa.string()) for c, v in cols.items()})
