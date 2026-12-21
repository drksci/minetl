"""Request records in an object store: `requests/<id>.json` (the `minetl-ops` bucket in production, DELIVERY section
9)."""

from __future__ import annotations

from collections.abc import Iterator

from minetl.core.canon import canonical_json
from minetl.core.ids import Urn
from minetl.core.objects import ObjectStore
from minetl.core.paths import REQUESTS_PREFIX, request_path
from minetl.requests.model import Request


class ObjectRequestStore:
    """Implements `requests.ports.RequestStore`. One writer at a time (the Job holds the lease); readers need no
    lock."""

    def __init__(self, objects: ObjectStore) -> None:
        self._objects = objects

    def get(self, urn: Urn) -> Request | None:
        data = self._objects.get(request_path(urn))
        return None if data is None else Request.model_validate_json(data)

    def put(self, request: Request) -> None:
        self._objects.put(request_path(request.urn), canonical_json(request), overwrite=True)

    def all(self) -> Iterator[Request]:
        for path in self._objects.list(REQUESTS_PREFIX):
            data = self._objects.get(path)
            if data is not None:
                yield Request.model_validate_json(data)

    def by_target(self, target: Urn) -> Iterator[Request]:
        wanted = str(target)
        for request in self.all():
            if wanted in request.spec.sorted_targets():
                yield request
