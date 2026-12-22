"""STUB (prints/select-tune): stands in for the vectorise, tuning and render executors so the dossier's stages load
and run before the other prints branch is merged. Delete with the stub facet files."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext


def _uses(p: Mapping[str, Any]) -> list[str]:
    return cast("list[str]", p["reads"])


@executor("rule", "print_stub", uses=_uses)
def print_stub(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    ints = ("order", "print_w", "print_h", "preview_w", "preview_h", "print_dpi", "heat")
    types = {**dict.fromkeys(ints, pa.int64()), "poster_score": pa.float64(), "prescore": pa.float64()}
    columns = {
        "dossier/plan_prints": [
            "site_id",
            "sheet_id",
            "file_urn",
            "variant",
            "label",
            "title",
            "plan",
            "credit",
            "licence",
            "style_version",
            "renderer_version",
            "tuning_basis",
            "source_sha256",
            "vector_sha256",
            "svg_sha256",
            "print_sha256",
            "preview_sha256",
            "print_w",
            "print_h",
            "preview_w",
            "preview_h",
            "variant_kind",
            "order",
            "poster_score",
            "prescore",
            "date",
            "print_size",
            "print_dpi",
            "orientation",
            "heat",
            "palette",
        ]
    }.get(ctx.facet, ["site_id", "sheet_id"])
    return pa.table({c: pa.array([], types.get(c, pa.string())) for c in columns})
