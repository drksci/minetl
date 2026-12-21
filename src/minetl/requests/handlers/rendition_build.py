"""`rendition.build`: derive one representation of a stored artifact. Itself a request, so it is built once, keyed by
source sha, target media type and converter version, and served from the store afterwards."""

from __future__ import annotations

from minetl.core.errors import MinetlError
from minetl.core.ids import Kind, Urn
from minetl.core.telemetry import span
from minetl.publish.artifacts import ArtifactStore, original_urn
from minetl.requests.model import RequestSpec
from minetl.requests.ports import Context, Estimate, HandlerResult
from minetl.requests.renditions import EXTENSIONS, ConversionError, ConverterRegistry

KIND = "rendition.build"


def rendition_spec(sha256: str, source_media_type: str, target: str, *, requested_by: str = "owner") -> RequestSpec:
    return RequestSpec(
        kind=KIND,
        targets=(original_urn(sha256),),
        requested_by=requested_by,
        params={"source_media_type": source_media_type, "target": target},
    )


class RenditionHandler:
    kind = KIND

    def __init__(self, converters: ConverterRegistry) -> None:
        self._converters = converters
        # one handler version covers the registry; a converter's own version is in `params` via `version_of`
        self.version = "1"

    def validate(self, spec: RequestSpec) -> None:
        if len(spec.targets) != 1 or spec.targets[0].kind is not Kind.ORIGINAL:
            raise MinetlError("rendition.build takes exactly one `original` target")
        source, target = str(spec.params.get("source_media_type")), str(spec.params.get("target"))
        if self._converters.find(source, target) is None:
            raise MinetlError(f"no converter from {source} to {target}")

    def estimate(self, spec: RequestSpec, ctx: Context) -> Estimate:
        return Estimate(usd=0.0, latency="instant", note="local conversion, no metered service")

    def run(self, spec: RequestSpec, ctx: Context) -> HandlerResult:
        artifacts = ArtifactStore(ctx.objects)
        sha = spec.targets[0].id.removeprefix("sha256/")
        source, target = str(spec.params["source_media_type"]), str(spec.params["target"])
        converter = self._converters.find(source, target)
        pointer = artifacts.pointer(sha)
        if converter is None or pointer is None:
            raise MinetlError(f"original {sha} is not stored here")
        ext = EXTENSIONS.get(target)
        if ext is None:
            raise ConversionError(f"no file extension known for {target}", code="unsupported_target")
        existing = artifacts.rendition(pointer, ext, converter.version)
        if existing is not None:
            result = artifacts.put_rendition(pointer, target, ext, converter.version, existing)
            return HandlerResult(results=(result,), cache="hit", inputs=((original_urn(sha), sha),))
        data = artifacts.read(sha)
        if data is None:
            raise MinetlError(f"original {sha} is not readable")
        ctx.progress(0.3, f"converting {source} to {target}")
        with span("convert", **{"minetl.converter": f"{source}->{target}@{converter.version}"}):
            rendered = converter.convert(data, source)
        result = artifacts.put_rendition(pointer, target, ext, converter.version, rendered)
        return HandlerResult(results=(result,), inputs=((original_urn(sha), sha),), message=f"{len(rendered)} bytes")


__all__ = ["KIND", "RenditionHandler", "Urn", "rendition_spec"]
