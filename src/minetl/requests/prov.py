"""Provenance of a result in W3C PROV terms (PROV-JSON serialisation), written beside the artifact as `<sha>.prov.json`.

The public form names no consumer: who asked is in the private request record and the ledger only."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from minetl.core.ids import Urn
from minetl.core.results import Result
from minetl.requests.model import Request


def prov_document(
    request: Request,
    result: Result,
    inputs: tuple[tuple[Urn, str | None], ...],
    model: str | None,
    *,
    ended: datetime | None = None,
) -> dict[str, Any]:
    activity = str(request.urn)
    entity = str(result.urn)
    agent = f"urn:minetl:handler:{request.spec.kind}@{request.handler_version}"
    doc: dict[str, Any] = {
        "prefix": {"prov": "http://www.w3.org/ns/prov#", "minetl": "urn:minetl:"},
        "entity": {
            entity: {
                "minetl:sha256": result.sha256,
                "minetl:media_type": result.media_type,
                "minetl:bytes": result.bytes,
            }
        },
        "activity": {
            activity: {
                "prov:startTime": request.started_at.isoformat() if request.started_at else None,
                "prov:endTime": end.isoformat() if (end := ended or request.finished_at) else None,
                "minetl:kind": request.spec.kind,
                "minetl:trace_id": request.trace_id,
            }
        },
        "agent": {agent: {"prov:type": "prov:SoftwareAgent"}},
        "wasGeneratedBy": {"_:g1": {"prov:entity": entity, "prov:activity": activity}},
        "wasAssociatedWith": {"_:a1": {"prov:activity": activity, "prov:agent": agent}},
        "used": {},
        "wasDerivedFrom": {},
        "minetl:usage": request.usage.model_dump(mode="json"),
    }
    for i, (urn, sha) in enumerate(inputs, 1):
        doc["entity"].setdefault(str(urn), {"minetl:sha256": sha})
        doc["used"][f"_:u{i}"] = {"prov:activity": activity, "prov:entity": str(urn)}
        doc["wasDerivedFrom"][f"_:d{i}"] = {"prov:generatedEntity": entity, "prov:usedEntity": str(urn)}
    if model:
        doc["agent"][f"urn:minetl:model:{model}"] = {"prov:type": "prov:SoftwareAgent"}
        doc["wasAssociatedWith"]["_:a2"] = {"prov:activity": activity, "prov:agent": f"urn:minetl:model:{model}"}
    return doc
