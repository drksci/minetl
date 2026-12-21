"""The `classify_documents` facet: document type and file role by rule
(`catalog/minetl/facets/documents/classify_documents.yaml`).

Implements `facets.ports.Facet`. Inputs by table URN: a source's `documents` and `document_files` rows. Output rows:
one per
document (`level: document`, a `document_type` term) and one per file (`level: file`, a role), each with the rule's
`basis`."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import yaml

from minetl.core.ids import Urn
from minetl.facets.rules import RuleSet


class ClassifyDocuments:
    def __init__(self, spec_path: Path, documents: Urn, files: Urn) -> None:
        spec = cast("dict[str, Any]", yaml.safe_load(spec_path.read_text()))
        params = cast("dict[str, Any]", spec["executors"][0]["params"])
        self.version = str(spec["version"])
        self._types, self._roles = (
            RuleSet.model_validate(params["document_type"]),
            RuleSet.model_validate(params["file_role"]),
        )
        self._documents, self._files = documents, files
        self.urn = Urn.parse(f"urn:minetl:facet:{spec['group']}/{str(spec['id']).replace('_', '-')}")
        self.inputs: Sequence[Urn] = [documents, files]
        self.depends_on: Sequence[Urn] = []

    def run(self, inputs: Mapping[Urn, Sequence[Mapping[str, object]]]) -> Sequence[Mapping[str, object]]:
        files = inputs[self._files]
        formats: dict[str, list[str]] = {}
        for f in files:
            formats.setdefault(str(f["document_urn"]), []).append(str(f.get("format") or ""))
        out: list[dict[str, object]] = []
        for d in inputs[self._documents]:
            facts = {
                "record_type": d.get("record_type"),
                "code": d.get("publisher_type"),
                "title": d["title"],
                "formats": tuple(formats.get(str(d["urn"]), ())),
            }
            term, basis = self._types.decide(facts)
            out.append({"urn": d["urn"], "level": "document", "term": term, "basis": basis})
        for f in files:
            term, basis = self._roles.decide({"name": f["name"], "format": f.get("format")})
            out.append({"urn": f["urn"], "level": "file", "term": term, "basis": basis})
        return out
