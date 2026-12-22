"""The composition root of the request engine: ports wired once per Job or command (PLATFORM 4, rank 5).

Local adapters for the stores (`LocalObjectStore`, one directory per role under `<root>/blobs/`); the Hub adapter
(`HfBucket`)
binds the same roles in a Job. Everything else is the one implementation: one `Client`, one engine, one ledger."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import yaml

from minetl.core.errors import MinetlError
from minetl.core.http import FetchConfig
from minetl.core.objects import ObjectStore
from minetl.core.paths import DERIVED, OPS, ORIGINALS, SOURCES
from minetl.facets.dossier.pages import page_count
from minetl.jobs.document_facets import DocumentFacetRunner
from minetl.jobs.facet_runner import LocalFacetRunner
from minetl.policy.gate import RedistributeGate
from minetl.publish.artifacts import ArtifactStore
from minetl.publish.stores import LocalObjectStore
from minetl.requests.converters import default_registry
from minetl.requests.engine import HandlerRegistry, RequestEngine
from minetl.requests.handlers.document_fetch import DocumentFetchHandler
from minetl.requests.handlers.dossier_build import DossierBuildHandler
from minetl.requests.handlers.facet_run import FacetRunHandler, FacetRunner
from minetl.requests.handlers.rendition_build import RenditionHandler
from minetl.requests.handlers.url_fetch import UrlFetchHandler
from minetl.requests.notify import WebhookNotifier
from minetl.requests.store import ObjectRequestStore
from minetl.services.browser import ScriptBrowser
from minetl.services.claude import AiPort, SessionAdapter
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


def local_buckets(root: Path, ops_bucket: str | None = None) -> dict[str, ObjectStore]:
    """One local directory per role; with `ops_bucket` the `ops` role is that Hub bucket instead (private staging,
    requests, ledger and traces live there), read with the token from `HF_TOKEN` or `~/.config/minetl/hf_token`."""
    buckets: dict[str, ObjectStore] = {role: LocalObjectStore(root / "blobs" / role) for role in ROLES}
    if ops_bucket:
        from huggingface_hub import HfApi

        from minetl.services.hf import HfBucket

        buckets[OPS] = HfBucket(HfApi(token=hf_token()), ops_bucket)
    return buckets


def hf_token() -> str:
    token_file = Path.home() / ".config" / "minetl" / "hf_token"
    token = os.environ.get("HF_TOKEN") or (token_file.read_text().strip() if token_file.is_file() else "")
    if not token:
        raise MinetlError("no Hugging Face token: set HF_TOKEN or write ~/.config/minetl/hf_token")
    return token


def load_fetch_config(catalog: Path) -> FetchConfig:
    config = FetchConfig.model_validate(yaml.safe_load((catalog / "minetl" / "fetch.yaml").read_text()))
    return config.model_copy(update={"host_ca": {h: str(catalog / "certs" / f) for h, f in config.host_ca.items()}})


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
    ops_bucket: str | None = None,
    ai: AiPort | None = None,
) -> Wired:
    """The engine and its ports. `ai` answers the dossier's work items (default: the `session` adapter on `root`)."""
    run_id = datetime.now(UTC).strftime("%Y-%m-%dt%H%M%Sz")
    buckets = local_buckets(root, ops_bucket)
    ledger = UsageLedger(buckets[OPS], PriceBook.load(catalog / "minetl" / "prices.yaml"), run_id=run_id)
    exporter = tracing.install(buckets[OPS], run_id) if trace else None
    config = config or load_fetch_config(catalog)
    client = http or Client(
        config=config,
        browser=browser,
        pinned=buckets[OPS],
        sleep=sleep,
        runtime=os.environ.get("MINETL_RUNTIME"),
    )
    handlers = HandlerRegistry()
    handlers.register(DocumentFetchHandler(config))
    handlers.register(UrlFetchHandler(config))
    handlers.register(RenditionHandler(default_registry()))
    handlers.register(FacetRunHandler(facet_runner or DocumentFacetRunner(catalog)))
    template = catalog / "minetl" / "dossier.yaml"
    if template.exists():
        runner = LocalFacetRunner(root, catalog, ai or SessionAdapter(root), ArtifactStore(buckets))
        infos = load_source_infos(catalog)
        files = LocalObjectStore(root)
        handlers.register(
            DossierBuildHandler(
                runner,
                yaml.safe_load(template.read_text()),
                read_derived=runner.read_output,
                page_count=page_count,
                read_root=runner.read_root,
                read_file=files.get,
                licence_of=lambda s: (infos[s].licence, infos[s].attribution) if s in infos else (None, None),
                title_of=lambda s: infos[s].title if s in infos else None,
                write_root=runner.write_root,
                catalog_dir=catalog,
            )
        )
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
    """`key=value` (JSON when it parses) or `key=@file.yaml` (the file's content, or its entry named `key`)."""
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
