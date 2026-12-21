"""Webhook callbacks: signed with HMAC-SHA256 over the exact body, sent by the one HTTP client (retries and backoff
are its),
never a reason to change a request."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from datetime import datetime

from minetl.core.canon import canonical_json
from minetl.core.errors import MinetlError
from minetl.core.http import HttpClient
from minetl.requests.model import Request

SIGNATURE_HEADER = "X-Minetl-Signature"  # "sha256=<hex>", as GitHub's webhooks do


def sign(secret: bytes, body: bytes) -> str:
    return "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()


def verify(secret: bytes, body: bytes, header: str) -> bool:
    return hmac.compare_digest(sign(secret, body), header)


class WebhookNotifier:
    """Implements `requests.ports.Notifier`. `secrets` maps a callback's `secret_name` to the key held by the Job."""

    def __init__(
        self,
        secrets: Mapping[str, bytes],
        http: HttpClient,
    ) -> None:
        self._secrets, self._http = secrets, http

    def notify(self, request: Request, at: datetime) -> bool:
        callback = request.spec.callback
        if callback is None:
            return True
        secret = self._secrets.get(callback.secret_name)
        if secret is None:
            return False
        body = canonical_json(
            {
                "request": str(request.urn),
                "state": request.state.value,
                "at": at.isoformat(),
                "results": [str(r.urn) for r in request.results],
                "error_code": request.error_code,
            }
        )
        headers = {
            "Content-Type": "application/json",
            SIGNATURE_HEADER: sign(secret, body),
            "Idempotency-Key": f"{request.urn.id}:{request.state.value}:{request.attempts}",
        }
        try:
            return (
                200 <= self._http.post(str(callback.url), body, headers).status < 300
            )  # retries and backoff are the client's
        except MinetlError:
            return False  # recorded by the caller as undelivered; the request itself is unchanged
