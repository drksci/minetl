"""The executor registry: a facet file names an executor by (kind, name); a module registers it with `@executor`.

A new facet is a YAML file and one registered function. `load_builtin()` imports the executor modules of every group
so their decorators run; the runner never imports a group module by name.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Iterable, Mapping
from typing import Any, cast

from minetl.core.errors import MinetlError
from minetl.facets.ports import Executor, ExecutorFn

_REGISTRY: dict[tuple[str, str], Executor] = {}
BUILTIN_MODULES = (  # generic executors, never named after one source: a source or facet is configuration
    "minetl.facets.derive.dimensions",
    "minetl.facets.derive.profile",
    "minetl.facets.derive.vocabulary",
    "minetl.facets.derive.fill",
    "minetl.facets.derive.project",
    "minetl.facets.gis.areas",
    "minetl.facets.gis.gazetteer",
    "minetl.facets.gis.near",
    "minetl.facets.gis.overlay",
    "minetl.facets.gis.within",
    "minetl.facets.derive.decide",
    "minetl.facets.gis.nearest",
    "minetl.facets.terrain.summary",
    "minetl.facets.terrain.scene",
    "minetl.facets.derive.union",
    "minetl.facets.discovery.link",
    "minetl.facets.discovery.judge",
    "minetl.facets.dossier.work_item",
    "minetl.facets.dossier.candidates",
    "minetl.facets.dossier.assemble",
    "minetl.facets.dossier.placement",
    "minetl.facets.dossier.plan_files",
    "minetl.facets.dossier.page_text",
    "minetl.facets.dossier.overrides",
    "minetl.facets.dossier.print_candidates",
    "minetl.facets.dossier.print_stubs",  # STUB: drop with the real prints executors
    "minetl.facets.dossier.qa",
    "minetl.facets.documents_figures",
)


def executor(
    kind: str, name: str, *, uses: Iterable[str] | Callable[[Mapping[str, Any]], Iterable[str]]
) -> Callable[[ExecutorFn], ExecutorFn]:
    """`uses` names the input bindings the executor reads: a fixed list, or a function of the facet's params for an
    executor whose bindings the facet chooses (`areas_of` reads the polygon layers the facet lists)."""

    def register(fn: ExecutorFn) -> ExecutorFn:
        key = (kind, name)
        if key in _REGISTRY:
            raise MinetlError(f"executor {kind}:{name} is registered twice")
        fixed = None if callable(uses) else frozenset(uses)

        def used(p: Mapping[str, Any]) -> frozenset[str]:
            return (
                fixed if fixed is not None else frozenset(cast("Callable[[Mapping[str, Any]], Iterable[str]]", uses)(p))
            )

        _REGISTRY[key] = Executor(kind=kind, name=name, uses=used, fn=fn)
        return fn

    return register


def load_builtin() -> None:
    for module in BUILTIN_MODULES:
        try:
            importlib.import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name != module:
                raise


def lookup(kind: str, name: str) -> Executor:
    found = _REGISTRY.get((kind, name))
    if found is None:
        raise MinetlError(f"no executor {kind}:{name} is registered")
    return found
