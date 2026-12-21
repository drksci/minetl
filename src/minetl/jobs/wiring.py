"""The composition root of the request engine: ports wired once per Job or command (PLATFORM 4, rank 5).

Local adapters for the stores (`LocalObjectStore`, one directory per role under `<root>/blobs/`); the Hub adapter
(`HfBucket`)
binds the same roles in a Job. Everything else is the one implementation: one `Client`, one engine, one ledger."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple, cast

import yaml

from minetl.core.http import FetchConfig
from minetl.core.objects import ObjectStore
from minetl.core.paths import DERIVED, OPS, ORIGINALS, SOURCES
from minetl.jobs.document_facets import DocumentFacetRunner
from minetl.policy.gate import RedistributeGate
from minetl.publish.stores import LocalObjectStore
from minetl.requests.converters import default_registry
from minetl.requests.engine import HandlerRegistry, RequestEngine
from minetl.requests.handlers.document_fetch import DocumentFetchHandler
from minetl.requests.handlers.facet_run import FacetRunHandler, FacetRunner
from minetl.requests.handlers.rendition_build import RenditionHandler
from minetl.requests.notify import WebhookNotifier
from minetl.requests.store import ObjectRequestStore
from minetl.services.browser import ScriptBrowser
from minetl.services.http import BrowserFetcher, Client
from minetl.sources.catalogue import load_source_infos
from minetl.usage import tracing
from minetl.usage.budget import Budgets, LedgerBudget
from minetl.usage.ledger import UsageLedger
from minetl.usage.pricebook import PriceBook

ROLES = (ORIGINALS, OPS, SOURCES, DERIVED)


class Wired(NamedTuple):
    engine: RequestEngine
    buckets: dict[str, ObjectStore]
    ledger: UsageLedger
    http: Client


def local_buckets(root: Path) -> dict[str, ObjectStore]:
    return {role: LocalObjectStore(root / "blobs" / role) for role in ROLES}


def load_fetch_config(catalog: Path) -> FetchConfig:
    return FetchConfig.model_validate(yaml.safe_load((catalog / "minetl" / "fetch.yaml").read_text()))


def wire(
    *,
    root: Path,
    catalog: Path,
    browser: BrowserFetcher | None = None,
    facet_runner: FacetRunner | None = None,
    webhook_secrets: dict[str, bytes] | None = None,
    edition: str | None = None,
    trace: bool = True,
    sleep: Callable[[float], None] = time.sleep,
    http: Client | None = None,
    config: FetchConfig | None = None,
) -> Wired:
    run_id = datetime.now(UTC).strftime("%Y-%m-%dt%H%M%Sz")
    buckets = local_buckets(root)
    ledger = UsageLedger(buckets[OPS], PriceBook.load(catalog / "minetl" / "prices.yaml"), run_id=run_id)
    exporter = tracing.install(buckets[OPS], run_id) if trace else None
    config = config or load_fetch_config(catalog)
    client = http or Client(config=config, browser=browser, pinned=buckets[OPS], sleep=sleep)
    handlers = HandlerRegistry()
    handlers.register(DocumentFetchHandler(config))
    handlers.register(RenditionHandler(default_registry()))
    handlers.register(FacetRunHandler(facet_runner or DocumentFacetRunner(catalog)))
    budgets_path = catalog / "minetl" / "budgets.yaml"
    budget = LedgerBudget(Budgets.load(budgets_path), ledger, buckets[OPS]) if budgets_path.exists() else None
    engine = RequestEngine(
        store=ObjectRequestStore(buckets[OPS]),
        handlers=handlers,
        buckets=buckets,
        ledger=ledger,
        http=client,
        gate=RedistributeGate(load_source_infos(catalog)),
        budget=budget,
        notifier=WebhookNotifier(webhook_secrets or {}, client),
        edition=edition,
        flush=lambda: None if exporter is None else _flush(exporter),
    )
    return Wired(engine, buckets, ledger, client)


def _flush(exporter: tracing.ParquetSpanExporter) -> None:
    exporter.flush()


def default_browser(repo: Path) -> BrowserFetcher:
    return ScriptBrowser(repo / "scripts" / "browser_fetch.mjs")


def load_params(items: list[str]) -> dict[str, object]:
    """`key=value` (JSON when it parses) or `key=@file.yaml` (the file's content; a top-level entry named `key` is taken)."""
    import json

    out: dict[str, object] = {}
    for item in items:
        key, _, value = item.partition("=")
        if value.startswith("@"):
            loaded = yaml.safe_load(Path(value[1:]).read_text())
            out[key] = loaded[key] if isinstance(loaded, dict) and key in loaded else loaded
            continue
        try:
            out[key] = json.loads(value)
        except ValueError:
            out[key] = value
    return out
