"""`facet.run`: run named facets for named subjects through the one facet runner (PLATFORM 3.4, 3.6).

The handler fixes how a request reaches the runner and how it is metered and recorded: `run_facets` is called inside the
request's trace and usage scope, so its AI and HTTP calls land in the ledger against the request, and
`ctx.check_budget()` is
the hold. The runner is `facets/runner.py::run_facets` from the enrichment work; `jobs/wiring.py` binds it. With no
runner
bound the request is `held` (`not_wired`), never failed."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol

from minetl.core.errors import HeldError, MinetlError
from minetl.core.ids import Kind, Urn
from minetl.core.results import Result
from minetl.requests.model import RequestSpec
from minetl.requests.ports import Context, Estimate, HandlerResult

KIND = "facet.run"


class FacetRunner(Protocol):
    """The seam to `facets/runner.py`. `run_facets` computes the facets for the subjects, writes their tables with
    provenance,
    and returns what it wrote; it calls `ctx.check_budget()` between steps and records usage with `emit`, and is
    memoised on
    `inputs_id`, so a second call writes nothing."""

    def estimate(self, facets: Sequence[Urn], subjects: Sequence[Urn], level: str | None) -> Estimate: ...

    def run_facets(
        self,
        facets: Sequence[Urn],
        subjects: Sequence[Urn],
        level: str | None,
        ctx: Context,
        params: Mapping[str, object],
    ) -> Sequence[Result]: ...


class FacetRunHandler:
    kind = KIND

    def __init__(self, runner: FacetRunner | None = None, *, version: str = "1") -> None:
        self._runner = runner
        self.version = version

    @staticmethod
    def _facets(spec: RequestSpec) -> list[Urn]:
        raw = spec.params.get("facets")
        if not isinstance(raw, list) or not raw:
            raise MinetlError("facet.run needs `params.facets`: a list of facet URNs")
        return [Urn.parse(str(f)) for f in raw]  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]

    def validate(self, spec: RequestSpec) -> None:
        if any(f.kind is not Kind.FACET for f in self._facets(spec)):
            raise MinetlError("`params.facets` must be facet URNs")
        if not spec.targets:
            raise MinetlError("facet.run needs at least one subject in `targets`")

    def estimate(self, spec: RequestSpec, ctx: Context) -> Estimate:
        if self._runner is None:
            return Estimate(note="the facet runner is not wired (EN1)")
        level = spec.params.get("level")
        return self._runner.estimate(self._facets(spec), spec.targets, str(level) if level else None)

    def run(self, spec: RequestSpec, ctx: Context) -> HandlerResult:
        if self._runner is None:
            raise HeldError("the facet runner is not wired yet (EN1)", reason="not_wired")
        level = spec.params.get("level")
        results = self._runner.run_facets(
            self._facets(spec), spec.targets, str(level) if level else None, ctx, spec.params
        )
        return HandlerResult(results=tuple(results), inputs=tuple((t, None) for t in spec.targets))
