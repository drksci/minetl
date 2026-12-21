"""Renditions: one canonical artifact, many representations, chosen by standard HTTP content negotiation.

The artifact is stored once, content-addressed. A rendition is derived on request by a registered converter and is
itself
an idempotent request (`rendition.build`) keyed by source sha, target media type and converter version, so it is
built once,
persisted like any artifact and served from there. `Accept` chooses; `?format=` overrides it for links; an unsupported
type is 406; a rendition not built yet is 202 with the status URL (`answers.py`).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from minetl.core.errors import MinetlError, NotAcceptableError

ORIGINAL = "original"
# `?format=` values: short names for links, mapped to media types.
FORMATS = {
    "txt": "text/plain",
    "text": "text/plain",
    "md": "text/markdown",
    "markdown": "text/markdown",
    "json": "application/json",
    "csv": "text/csv",
    "parquet": "application/vnd.apache.parquet",
    "html": "text/html",
    "geojson": "application/geo+json",
    "png": "image/png",
    "webp": "image/webp",
}
EXTENSIONS = {
    "text/plain": "txt",
    "text/markdown": "md",
    "application/json": "json",
    "text/csv": "csv",
    "application/vnd.apache.parquet": "parquet",
    "text/html": "html",
    "application/geo+json": "geojson",
}


class ConversionError(MinetlError):
    """A converter cannot make its rendition from these bytes (a scan with no text layer, a damaged file)."""

    def __init__(self, message: str, *, code: str = "conversion_failed") -> None:
        super().__init__(message)
        self.code = code


class Converter(Protocol):
    """Contract: `convert(data, source_media_type)` is pure: the same bytes give the same rendition. Plug-ins register
    one per (source, target) pair, the way handlers register by kind. `version` is in the rendition's key."""

    sources: frozenset[str]
    target: str
    version: str

    def convert(self, data: bytes, source_media_type: str) -> bytes: ...


class ConverterRegistry:
    def __init__(self) -> None:
        self._converters: dict[tuple[str, str], Converter] = {}

    def register(self, converter: Converter) -> None:
        for source in converter.sources:
            key = (source, converter.target)
            if key in self._converters:
                raise ValueError(f"a converter for {source} -> {converter.target} is already registered")
            self._converters[key] = converter

    def find(self, source: str, target: str) -> Converter | None:
        return self._converters.get((source, target))

    def targets(self, source: str) -> list[str]:
        """Media types a source can be rendered as, the original included, in a stable order."""
        return [source, *sorted({t for (s, t) in self._converters if s == source and t != source})]


def parse_accept(header: str | None) -> list[tuple[str, float]]:
    """`Accept` as (media range, q) pairs, best first; ties keep the order the client wrote (RFC 9110 12.5.1)."""
    if not header:
        return [("*/*", 1.0)]
    parsed: list[tuple[str, float, int]] = []
    for i, part in enumerate(header.split(",")):
        pieces = [p.strip() for p in part.split(";")]
        if not pieces[0]:
            continue
        q = 1.0
        for param in pieces[1:]:
            name, _, value = param.partition("=")
            if name.strip() == "q":
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        parsed.append((pieces[0].lower(), q, i))
    return [(m, q) for m, q, _ in sorted(parsed, key=lambda t: (-t[1], t[2])) if q > 0]


def _matches(range_: str, media_type: str) -> bool:
    if range_ in ("*/*", media_type):
        return True
    major, _, sub = range_.partition("/")
    return sub == "*" and media_type.startswith(major + "/")


def negotiate(
    accept: str | None, available: Sequence[str], *, fmt: str | None = None, original: str | None = None
) -> str:
    """The media type to serve. `fmt` (the `?format=` value) wins over `Accept`; `original` as a format means the
    stored bytes. Raises `NotAcceptableError` (406) when nothing available matches."""
    if fmt:
        wanted = original if fmt == ORIGINAL and original else FORMATS.get(fmt.lower(), fmt.lower())
        if wanted in available:
            return wanted
        raise NotAcceptableError(f"no {fmt!r} rendition; available: {', '.join(available)}")
    for range_, _ in parse_accept(accept):
        for media_type in available:
            if _matches(range_, media_type):
                return media_type
    raise NotAcceptableError(f"nothing matches Accept: {accept!r}; available: {', '.join(available)}")
