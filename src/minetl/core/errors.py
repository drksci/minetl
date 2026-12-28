"""Typed errors shared across minetl. Each names a recovery, so callers never catch `Exception`."""

from __future__ import annotations

from collections.abc import Mapping


class MinetlError(Exception):
    """Base of every error minetl raises on purpose."""


class IdError(MinetlError, ValueError):
    """A URN or machine id is outside the grammar of docs/minetl/IDENTIFIERS.md."""


class TransientError(MinetlError):
    """An upstream failure worth retrying later (timeout, 5xx, a server that is down). `status` is the HTTP status the
    upstream answered with, when it answered."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class HostAwayError(TransientError):
    """The host would answer no other request now either: it answered 429, named a time to come back, or no connection
    to it could be made. `retry_after` is the seconds it named."""

    def __init__(self, message: str, *, host: str, status: int | None = None, retry_after: float | None = None) -> None:
        super().__init__(message, status=status)
        self.host = host
        self.retry_after = retry_after


class NotAskedError(TransientError):
    """A request that was not sent, because the time for it is up or nobody waits for its answer."""


class RefusedError(MinetlError):
    """An upstream refused a plain request: climb the access ladder (D83), never call it blocked untried."""


class HtmlAnswerError(TransientError):
    """A page of HTML where data was expected. Perhaps a proxy's error page, so a caller that retries still does; more
    often the address serves a website, so a run records a changed shape."""


class NotStagedError(RefusedError):
    """A pinned copy (D83) is not in the staging store: an input is missing here, and no publisher was asked."""


class UpstreamError(MinetlError):
    """An upstream answered with a status that waiting will not fix and that is not a refusal (404, 400, 410)."""

    def __init__(self, message: str, *, status: int | None = None, headers: Mapping[str, str] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.headers = dict(headers or {})  # of an answer whose body was not wanted


class CertificateError(UpstreamError):
    """The server's certificate did not verify, so the publisher was never reached. Never answered by relaxing TLS."""


class ChangedShapeError(MinetlError):
    """An upstream answered with a shape the source entry does not describe: quarantine, keep last good."""


class OptionsError(ChangedShapeError):
    """A catalogue entry's `options:` that its connector kind does not accept."""


class QuarantinedError(MinetlError):
    """A fetch failed an admission check: the candidate is set aside and the last good data stays."""


class StoreConflictError(MinetlError):
    """A write would replace different content at an existing address. Conflicts are errors, never merges."""


class FacetFailedError(MinetlError):
    """A facet produced no output; the message is the reason row. A facet never writes a partial result."""


class GateRefusedError(MinetlError):
    """A file the gate did not mark public was about to be published. The publisher checks again at write time."""


class EditionError(MinetlError):
    """An edition cannot be built or published as given (a path outside its table's folder, an unknown dataset)."""


class HeldError(MinetlError):
    """Work stopped before or during a run because a budget, a licence or an approval does not allow it. The request
    ends `held` with this reason and waits for a person; it is never retried by itself."""

    def __init__(self, message: str, *, reason: str = "budget") -> None:
        super().__init__(message)
        self.reason = reason


class NotAcceptableError(MinetlError):
    """No rendition of an artifact matches what the caller accepts (HTTP 406)."""
