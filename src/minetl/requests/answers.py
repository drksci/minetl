"""What the data service answers to `GET /documents/<urn>` and `GET /requests/<id>`, as pure functions (DELIVERY
section 9).

The Worker is a thin transcription of these: it holds no logic of its own, so the test vectors here are its contract
(DL1).
Statuses: 200 (the request or a small body), 303 (see other: the immutable Hub URL of a stored artifact), 202 (accepted:
being built, with `Location` to the request), 404, 406 (no such representation)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

from minetl.core.errors import NotAcceptableError
from minetl.requests.model import Request, State
from minetl.requests.renditions import negotiate


class Answer(NamedTuple):
    status: int
    location: str | None = None
    media_type: str | None = None
    retry_after: int | None = None
    links: tuple[tuple[str, str], ...] = ()  # (media type, ?format= value): the renditions on offer
    note: str = ""


def artifact_answer(
    *,
    stored: Sequence[str],
    renditions: Sequence[str],
    accept: str | None,
    fmt: str | None,
    original_media_type: str,
    url_of: dict[str, str],
    request_url: str | None,
) -> Answer:
    """`stored`: media types already in a store (with an immutable URL in `url_of`). `renditions`: types a converter
    could
    still build. A stored type is 303; a buildable one is 202 with the request URL; anything else is 406."""
    offered = list(dict.fromkeys([*stored, *renditions]))
    links = tuple((m, m) for m in offered)
    try:
        chosen = negotiate(accept, offered, fmt=fmt, original=original_media_type)
    except NotAcceptableError as exc:
        return Answer(406, links=links, note=str(exc))
    if chosen in stored and chosen in url_of:
        return Answer(303, location=url_of[chosen], media_type=chosen, links=links)
    return Answer(
        202, location=request_url, media_type=chosen, retry_after=5, links=links, note="rendition is being built"
    )


def request_answer(request: Request | None) -> Answer:
    if request is None:
        return Answer(404)
    if request.state in (State.QUEUED, State.RUNNING):
        return Answer(200, retry_after=5, note=request.state.value)
    return Answer(200, note=request.state.value)
