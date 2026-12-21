"""`rule:vocabulary`: the controlled vocabularies of `catalog/ontology/*.yaml` as one table.

One row a term: vocabulary id, term id, label, description, parent (a term's `group` or `parent`, where it has one)
and the
vocabulary's version. The files are the facet's input (the `catalogue` binding hashes them), so an edited term reruns
it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa
import yaml

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext


@executor("rule", "vocabulary", uses=lambda p: [str(p["files"])])
def vocabulary(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    files = inputs[str(ctx.params["files"])]
    cols: dict[str, list[Any]] = {
        c: [] for c in ("vocabulary_id", "term_id", "label", "description", "parent", "version")
    }
    for name, text in zip(files["file"].to_pylist(), files["text"].to_pylist(), strict=True):
        doc = cast("object", yaml.safe_load(str(text)))
        if not isinstance(doc, dict):
            continue
        body = cast("dict[str, Any]", doc)
        terms = body.get("terms")
        if not isinstance(terms, dict):
            continue
        vocab = str(body.get("name") or str(name).removesuffix(".yaml"))
        for term, spec in cast("dict[str, Any]", terms).items():
            s = cast("dict[str, Any]", spec) if isinstance(spec, dict) else {}
            parent = s.get("parent") or s.get("group")
            for c, v in zip(
                cols,
                (
                    vocab,
                    str(term),
                    s.get("label") or s.get("name"),
                    s.get("description"),
                    None if parent is None else str(parent),
                    str(body.get("version", "")),
                ),
                strict=True,
            ):
                cols[c].append(None if v is None else str(v))
    return pa.Table.from_pydict({c: pa.array(v, type=pa.string()) for c, v in cols.items()})
