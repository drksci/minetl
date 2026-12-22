"""The `minetl` command line."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from minetl import __version__

app = typer.Typer(help="minetl: open government mine-site data.", no_args_is_help=True)
# The Jobs. Each is one command that runs the same wherever it is started (a Hugging Face Job, a runner, a laptop).
job_app = typer.Typer(help="The scheduled Jobs.", no_args_is_help=True)
app.add_typer(job_app, name="job")


def _show_version(value: bool) -> None:
    if value:
        typer.echo(f"minetl {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(False, "--version", callback=_show_version, is_eager=True, help="Show the version."),
) -> None:
    """minetl: open government mine-site data."""


@app.command()
def status() -> None:
    """Show what is published. Nothing is yet; this is the frame later slices fill."""
    typer.echo("minetl: no editions published yet")


@app.command()
def extract(
    sources: Annotated[list[str], typer.Argument(help="Source ids to extract, e.g. au_qld_minocc.")],
    out: Annotated[Path, typer.Option(help="Local root: source/, runs/, quarantine/ and state/ go under it.")] = Path(
        ".minetl"
    ),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
    refresh: Annotated[bool, typer.Option(help="Fetch even when the probe says nothing changed.")] = False,
    limit: Annotated[
        int | None, typer.Option(help="Read only this many rows a table (a sample; use a new --out).")
    ] = None,
) -> None:
    """Extract sources into the local `source/` layer and write a run record. Publishes nothing."""
    from minetl.jobs.wiring import load_fetch_config
    from minetl.services.http import Client
    from minetl.sources.extract import run_extract

    record = run_extract(
        out_dir=out,
        catalog_dir=catalog,
        source_ids=sources,
        limit=limit,
        http=Client(config=load_fetch_config(catalog)),
        full_reprocess=refresh,
    )
    for s in record.statuses:
        typer.echo(
            f"{s.source_id}: {s.state.value}"
            + (f" ({s.reason_code}: {s.detail})" if s.reason_code else "")
            + f", rows={s.rows} fields={s.fields} bytes={s.bytes} requests={s.requests} seconds={s.seconds}"
            + f" sha256={s.content_sha256}"
        )
    typer.echo(f"run {record.outcome.value}")
    if record.outcome.value == "failed":
        raise typer.Exit(1)


@app.command()
def probe(
    country: Annotated[str | None, typer.Option(help="Ask one country's sources (iso2, e.g. au).")] = None,
    everywhere: Annotated[bool, typer.Option("--all", help="Ask every country's sources.")] = False,
    enrich: Annotated[bool, typer.Option(help="Include catalog/enrich/sources.")] = False,
    timeout: Annotated[float, typer.Option(help="Seconds a request may stall.")] = 30.0,
    retry_delay: Annotated[float, typer.Option(help="Seconds before the failed ones are asked once more.")] = 120.0,
    out: Annotated[Path, typer.Option(help="Local root: the report goes under <out>/probe/.")] = Path(".minetl"),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
) -> None:
    """Check which catalogued sources answer today (plain requests only). Reads; publishes nothing."""
    import os

    from minetl.jobs.probe import run_probe, summary

    if (country is None) != everywhere:
        raise typer.BadParameter("give --country or --all, one of the two")
    results, report = run_probe(
        catalog=catalog,
        root=out,
        country=country,
        enrich=enrich,
        timeout=timeout,
        retry_delay=retry_delay,
        runtime=os.environ.get("MINETL_RUNTIME"),
        log=lambda line: typer.echo(line, err=True),
    )
    for line in summary(results):
        typer.echo(line)
    typer.echo(f"report: {report} (and .csv)")


@app.command()
def harmonise(
    out: Annotated[
        Path, typer.Option(help="Local root holding source/ and runs/; harmonised/, registry/, ids/ go under it.")
    ] = Path(".minetl"),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
    sources: Annotated[
        list[str] | None, typer.Argument(help="Source ids; default: every harmonised source in publish.yaml.")
    ] = None,
    refresh: Annotated[bool, typer.Option(help="Rebuild even when nothing changed.")] = False,
) -> None:
    """Harmonise sources into statements, features and the registry. Publishes nothing."""
    from minetl.core.status import Level
    from minetl.jobs.harmonise import is_harmonised, run_harmonise
    from minetl.publish.config import load_config

    configured = load_config(catalog / "minetl" / "publish.yaml").sources
    ids = sources or [s for s in configured if is_harmonised(catalog, s)]
    ids = [s for s in ids if any((out / "source" / s).glob("*.parquet"))]
    result = run_harmonise(out_dir=out, catalog_dir=catalog, source_ids=ids, full_reprocess=refresh, log=typer.echo)
    for f in result.findings:
        if f.level is not Level.PASS:
            typer.echo(f"{f.level.value}: {f.check.id}: {f.message}")
    typer.echo(f"statements: {result.report.get('statements')}")
    typer.echo(f"registry: {result.report.get('registry')}")
    typer.echo(
        f"harmonise {result.outcome.value} in {result.seconds}s" + (f" ({result.error})" if result.error else "")
    )
    if result.outcome.value == "failed":
        raise typer.Exit(1)


@app.command("stage-evidence")
def stage_evidence(
    sources: Annotated[list[str], typer.Argument(help="Sources with `options.staged`, e.g. au_qld_am.")],
    out: Annotated[Path, typer.Option(help="Local root: staged/ goes under it.")] = Path(".minetl"),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
) -> None:
    """Stage the pinned files of sources from the evidence bucket (`catalog/minetl/fetch.yaml`), checked by hash."""
    from huggingface_hub import HfApi

    from minetl.connectors.arcgis import ArcgisOptions
    from minetl.connectors.arcgis_staged import acquire
    from minetl.core.errors import ChangedShapeError
    from minetl.jobs.wiring import load_fetch_config
    from minetl.publish.stores import LocalObjectStore
    from minetl.services.hf import HfBucket
    from minetl.sources.catalogue import load_entry

    fetch = load_fetch_config(catalog)
    bucket = fetch.evidence_bucket
    if not bucket:
        raise typer.BadParameter("catalog/minetl/fetch.yaml names no evidence_bucket")
    origin = HfBucket(HfApi(), bucket)
    staging = LocalObjectStore(out)
    for source_id in sources:
        entry = load_entry(catalog, source_id)
        staged = ArcgisOptions.model_validate(entry.options).staged if entry.kind == "arcgis" else None
        if staged is None:
            raise ChangedShapeError(f"{source_id} has no `options.staged` pins")
        fetched = acquire(staged.product, staged.pins, origin, staging, origin_root=fetch.evidence_root)
        typer.echo(f"{source_id}: {len(staged.pins)} layers pinned, {fetched} files staged")


# -- ingest, fetch, requests, ledger (PLATFORM 4: no command per source or dataset)
# ------------------------------------------

request_app = typer.Typer(help="The generic async request mechanism.", no_args_is_help=True)
app.add_typer(request_app, name="request")

RootOpt = Annotated[Path, typer.Option(help="Local root: blobs/ (the stores) and the page cache go under it.")]
CatalogOpt = Annotated[Path, typer.Option(help="The catalogue folder.")]
OpsOpt = Annotated[
    str | None,
    typer.Option(help="Keep requests, private copies, the ledger and traces in this Hub bucket, not locally."),
]


def _wired(root: Path, catalog: Path, ops_bucket: str | None = None):
    from minetl.jobs.wiring import default_browser, wire

    return wire(root=root, catalog=catalog, browser=default_browser(Path.cwd()), ops_bucket=ops_bucket)


def _echo_request(request: object) -> None:
    from minetl.requests.model import Request

    assert isinstance(request, Request)
    typer.echo(
        f"{request.urn} {request.state.value} kind={request.spec.kind} results={len(request.results)} "
        f"calls={request.usage.calls} bytes={request.usage.bytes} cost={request.usage.cost_usd} "
        f"marginal={request.usage.marginal_cost_usd} cache={request.usage.cache} trace={request.trace_id}"
        + (f" error={request.error_code}: {request.error}" if request.error_code else "")
    )


@app.command("ingest")
def ingest_source(
    source_id: Annotated[str, typer.Argument(help="A catalogue source id whose kind decodes to tables (`ckan`).")],
    root: RootOpt = Path(".minetl"),
    catalog: CatalogOpt = Path("catalog"),
    sites_file: Annotated[Path | None, typer.Option(help="Scope to these sites: a title query per name.")] = None,
    bbox: Annotated[
        list[str] | None, typer.Option(help="Scope also to footprints meeting lon0,lat0,lon1,lat1.")
    ] = None,
) -> None:
    """Ingest a source's tables (metadata only). Scoped runs upsert, so a narrow run and the full harvest share one
    table."""
    from minetl.jobs.ingest import run_ingest

    typer.echo(
        run_ingest(root=root, catalog=catalog, source_id=source_id, sites_file=sites_file, bbox=bbox).model_dump_json()
    )


@app.command("fetch")
def fetch(
    target: Annotated[str, typer.Argument(help="A document URN (a file, or a record: all its files) or a site URN.")],
    param: Annotated[
        list[str] | None, typer.Option(help="key=value, JSON allowed: levels, roles, max_documents.")
    ] = None,
    root: RootOpt = Path(".minetl"),
    catalog: CatalogOpt = Path("catalog"),
) -> None:
    """Fetch bytes if not stored, persist them content-addressed and print the request. Later calls read the store."""
    from minetl.core.ids import Urn
    from minetl.jobs.wiring import load_params
    from minetl.requests.model import RequestSpec

    wired = _wired(root, catalog)
    spec = RequestSpec(kind="document.fetch", targets=(Urn.parse(target),), params=load_params(param or []))
    _echo_request(wired.engine.wait(wired.engine.submit(spec).request.urn))


@request_app.command("submit")
def request_submit(
    kind: str,
    targets: Annotated[list[str], typer.Argument(help="Target URNs.")],
    param: Annotated[list[str] | None, typer.Option(help="key=value (JSON allowed) or key=@file.yaml.")] = None,
    budget: Annotated[
        float | None, typer.Option(help="Budget in USD; the request is held if the estimate is over it.")
    ] = None,
    dry_run: Annotated[bool, typer.Option(help="Estimate only; store nothing.")] = False,
    requested_by: Annotated[str, typer.Option()] = "owner",
    root: RootOpt = Path(".minetl"),
    catalog: CatalogOpt = Path("catalog"),
    ops_bucket: OpsOpt = None,
) -> None:
    from minetl.core.ids import Urn
    from minetl.jobs.wiring import load_params
    from minetl.requests.model import RequestSpec

    wired = _wired(root, catalog, ops_bucket)
    spec = RequestSpec(
        kind=kind,
        targets=tuple(Urn.parse(t) for t in targets),
        params=load_params(param or []),
        budget_usd=budget,
        requested_by=requested_by,
    )
    submission = wired.engine.submit(spec, dry_run=dry_run)
    est = submission.estimate
    typer.echo(
        f"{'(dry run) ' if dry_run else ''}{'created' if submission.created else 'existing'}"
        + (f" estimate={est.usd} latency={est.latency} known={est.known} {est.note}" if est else "")
    )
    _echo_request(submission.request)


@request_app.command("status")
def request_status(urn: str, root: RootOpt = Path(".minetl"), catalog: CatalogOpt = Path("catalog")) -> None:
    from minetl.core.ids import Urn

    request = _wired(root, catalog).engine.get(Urn.parse(urn))
    if request is None:
        typer.echo("not found")
        raise typer.Exit(1)
    _echo_request(request)


@request_app.command("wait")
def request_wait(
    urn: str, root: RootOpt = Path(".minetl"), catalog: CatalogOpt = Path("catalog"), ops_bucket: OpsOpt = None
) -> None:
    """Run the local executor until the request ends (or is held)."""
    from minetl.core.ids import Urn

    _echo_request(_wired(root, catalog, ops_bucket).engine.wait(Urn.parse(urn)))


@request_app.command("release")
def request_release(
    urn: str,
    budget: Annotated[float | None, typer.Option(help="A new budget in USD.")] = None,
    root: RootOpt = Path(".minetl"),
    catalog: CatalogOpt = Path("catalog"),
) -> None:
    """Let a held request go (a person answered its model work, or raised its budget); it runs again from where it
    stopped, since its finished steps are stored."""
    from minetl.core.ids import Urn

    engine = _wired(root, catalog).engine
    engine.release(Urn.parse(urn), budget_usd=budget)
    _echo_request(engine.wait(Urn.parse(urn)))


@request_app.command("run")
def request_run(root: RootOpt = Path(".minetl"), catalog: CatalogOpt = Path("catalog")) -> None:
    """Run every queued request once (what the scheduled Job does), then write the `requests` index."""
    from minetl.requests.index import write_index

    wired = _wired(root, catalog)
    for request in wired.engine.run_pending():
        _echo_request(request)
    typer.echo(f"index rows: {write_index(wired.buckets['ops'], wired.engine.store.all())}")


@app.command("run-on", context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def run_on(
    ctx: typer.Context,
    runtime: Annotated[str, typer.Argument(help="A runtime named in catalog/minetl/fetch.yaml, e.g. home-imac-01.")],
    catalog: CatalogOpt = Path("catalog"),
) -> None:
    """Run a minetl command on a named runtime: sync the working tree there over ssh, `uv sync`, run it. Everything
    after the runtime name is the command, e.g. `minetl run-on home-imac-01 request submit url.fetch urn:... --param
    urls=@urls.json --ops-bucket drksci/minetl-ops`."""
    from minetl.jobs.wiring import load_fetch_config
    from minetl.services.runtime import run_on_runtime

    spec = load_fetch_config(catalog).runtimes.get(runtime)
    if spec is None:
        raise typer.BadParameter(f"{runtime!r} is not in `runtimes:` of fetch.yaml")
    raise typer.Exit(run_on_runtime(runtime, spec, ctx.args))


@app.command("ledger")
def ledger_rollup(
    by: Annotated[
        str, typer.Option(help="request, artifact, site, source, handler, facet, consumer, edition, day or meter.")
    ] = "meter",
    root: RootOpt = Path(".minetl"),
) -> None:
    """Roll the usage ledger up (DuckDB). Aggregates only."""
    from minetl.jobs.wiring import local_buckets
    from minetl.usage.ledger import read_ledger
    from minetl.usage.rollup import rollup

    for row in rollup(read_ledger(local_buckets(root)["ops"]), by):
        typer.echo(
            f"{row['group']}\t{row['meter']}\tqty={row['quantity']:.0f} {row['unit']}\t"
            f"events={row['events']}\tcost={row['cost']}\tunpriced={row['unpriced']}"
        )


@app.command()
def identity(
    sources: Annotated[list[str], typer.Argument(help="Sources whose entry declares `identity:`.")],
    out: Annotated[Path, typer.Option(help="Local root holding source/; identity/ goes under it.")] = Path(".minetl"),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
) -> None:
    """Collapse each source's layers to sites and list the keys it shares with others. Publishes nothing."""
    from minetl.jobs.identity import run_identity

    for source_id in sources:
        for key, value in run_identity(out, catalog, source_id).items():
            typer.echo(f"{key}: {value}")


@app.command()
def facets(
    root: Annotated[Path, typer.Option(help="Local root: registry/, source/, derived/, state/, ai/ and runs/.")] = Path(
        ".minetl"
    ),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
    facet: Annotated[
        list[str] | None, typer.Option(help="`group/name` of a facet to run (and its dependencies).")
    ] = None,
    site: Annotated[list[str] | None, typer.Option(help="Site id to scope the run to; repeat for several.")] = None,
    sites_file: Annotated[
        Path | None, typer.Option(help="A file of site ids, one a line, to scope the run to.")
    ] = None,
    ai: Annotated[str, typer.Option(help="`session` answers `infer` executors from ai/responses.jsonl.")] = "session",
    refresh: Annotated[bool, typer.Option(help="Run even when nothing changed.")] = False,
) -> None:
    """Run facets over the local layers and write their outputs under `derived/`. Publishes nothing."""
    from minetl.facets.runner import Scope, run_facets
    from minetl.services.claude import SessionAdapter

    ids = set(site or [])
    if sites_file is not None:
        ids |= {line.strip() for line in sites_file.read_text().splitlines() if line.strip()}
    record = run_facets(
        root=root,
        catalog_dir=catalog,
        facet_ids=set(facet) if facet else None,
        scope=Scope(frozenset(ids) if ids else None),
        ai=SessionAdapter(root) if ai == "session" else None,
        full_reprocess=refresh,
    )
    for s in record.statuses:
        typer.echo(f"{s.facet}: {s.state.value} rows={s.rows} seconds={s.seconds} {s.reason}".rstrip())
    typer.echo(f"run {record.outcome.value}")
    if record.outcome.value == "failed":
        raise typer.Exit(1)


@app.command("capture-views")
def capture_views_command(
    sources: Annotated[list[str], typer.Argument(help="Raster source ids (entries with `options.views` set).")],
    root: Annotated[Path, typer.Option(help="Local root holding registry/; imagery/ goes under it.")] = Path(".minetl"),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
    first: Annotated[list[str] | None, typer.Option(help="Site id whose tiles are fetched first; repeatable.")] = None,
    limit: Annotated[int | None, typer.Option(help="Fetch at most this many tiles this run.")] = None,
) -> None:
    """Fetch the decimated elevation tiles every site's 3D scene is cut from. Resumable; publishes nothing."""
    from minetl.jobs.views import capture_views
    from minetl.jobs.wiring import load_fetch_config
    from minetl.publish.stores import LocalObjectStore
    from minetl.services.http import Client

    http = Client(config=load_fetch_config(catalog))
    for source_id in sources:
        r = capture_views(
            root=root,
            catalog_dir=catalog,
            source_id=source_id,
            http=http,
            staging=LocalObjectStore(root),
            first=tuple(first or ()),
            limit=limit,
            log=typer.echo,
        )
        typer.echo(
            f"{r.source_id}: sites={r.sites} tiles_needed={r.tiles_needed} held={r.tiles_held} "
            f"fetched={r.tiles_fetched} no_data={r.no_data}"
        )


VerifyOpt = Annotated[str, typer.Option(help="The data service's blob route; every pushed file must answer 200 there.")]
VERIFY_BASE = "https://drksci.com/dossier/minetl/data/v1/blobs/"


@app.command("blobs-push")
def blobs_push(
    root: Annotated[Path, typer.Option(help="The local root whose figure index and blobs to push.")] = Path(".minetl"),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
    site: Annotated[list[str] | None, typer.Option(help="Push only these sites' figures; repeat for several.")] = None,
    verify_base: VerifyOpt = VERIFY_BASE,
) -> None:
    """Push the public dossier figures and plan sheets to the blob store, then check each one resolves. Adds only
    what the store lacks; prints counts. (`minetl dossier run` does this for its request's sites.)"""
    from minetl.jobs.dossier import push_figures
    from minetl.publish.blobs import require

    n, bad = push_figures(root, catalog, site or None, verify_base, log=typer.echo)
    require(bad)
    typer.echo(f"verified {n} through {verify_base}")


@app.command("results-push")
def results_push(
    root: Annotated[Path, typer.Option(help="The local root holding the request's table.")],
    table: Annotated[
        str, typer.Option(help="The table URN, e.g. urn:minetl:table:derived/terrain/site-scene-enhanced.")
    ],
    request: Annotated[str, typer.Option(help="The request URN that produced it.")],
    facet: Annotated[str, typer.Option(help="The facet id that wrote it, e.g. terrain/site_scene_enhanced.")],
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
) -> None:
    """Push a request's output table and its manifest to the blob store in one commit, so the next edition's Job reads
    it. Idempotent; prints counts."""
    import os

    from minetl.publish.blobs import HfBlobs
    from minetl.publish.config import load_config
    from minetl.publish.results import push_result

    config = load_config(catalog / "minetl" / "publish.yaml")
    if config.blobs is None:
        raise typer.BadParameter("catalog/minetl/publish.yaml names no `blobs` store")
    got = push_result(
        HfBlobs(os.environ.get("HF_TOKEN")), config.blobs, root=root, table=table, request=request, facet=facet
    )
    typer.echo(f"{config.blobs}: sites={got.sites} added={got.added}")


@app.command("capture")
def capture(
    sources: Annotated[
        list[str], typer.Argument(help="Raster source ids (kind `arcgis_image`) to capture around their study area.")
    ],
    out: Annotated[Path, typer.Option(help="Local root for originals/, imagery/ and source/.")] = Path(".minetl"),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
    area: Annotated[str | None, typer.Option(help="A study area to capture instead of the entry's own.")] = None,
    window_m: Annotated[
        float | None, typer.Option(help="Ground a side, instead of the entry's `options.window_m`.")
    ] = None,
) -> None:
    """Capture each raster source's windows at native resolution, with derivatives. Publishes nothing."""
    from minetl.jobs.capture import capture_windows
    from minetl.publish.stores import LocalObjectStore
    from minetl.services.http import Client

    http = Client()
    for source_id in sources:
        r = capture_windows(
            out_dir=out,
            catalog_dir=catalog,
            source_id=source_id,
            http=http,
            staging=LocalObjectStore(out),
            area_name=area,
            window_m=window_m,
        )
        typer.echo(
            f"{r.source_id}: points={r.points} surfaces={r.surfaces} no_coverage_or_data={r.no_coverage} "
            f"requests={r.requests} raw_bytes={r.raw_bytes} product_bytes={r.product_bytes}"
        )


@job_app.command("ingest")
def ingest(
    home: Annotated[Path, typer.Option(help="Working root: source/, harmonised/, registry/, state/, runs/.")] = Path(
        ".minetl"
    ),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
    ops_dir: Annotated[
        Path | None, typer.Option(help="Use this directory as the ops store instead of the bucket (dry runs).")
    ] = None,
    refresh: Annotated[bool, typer.Option(help="Rebuild even when nothing changed.")] = False,
    init: Annotated[bool, typer.Option(help="Create the repositories, bucket and collection first if absent.")] = False,
    publish: Annotated[
        bool, typer.Option(help="Publish the edition; --no-publish runs everything but touches neither bucket nor Hub.")
    ] = True,
    limit: Annotated[
        int | None,
        typer.Option(help="Read only this many rows a table, locally: touches neither the bucket nor the Hub."),
    ] = None,
) -> None:
    """The `minetl-ingest` Job: extract, harmonise, check, gate, publish one edition. Needs HF_TOKEN set."""
    import os
    import socket
    from datetime import UTC, datetime

    from huggingface_hub import HfApi

    from minetl.jobs.minetl_ingest import IngestContext, code_digest, run_ingest
    from minetl.jobs.wiring import load_fetch_config
    from minetl.publish.blobs import HfBlobs
    from minetl.publish.config import load_config
    from minetl.publish.stores import LocalObjectStore
    from minetl.services import hf
    from minetl.services.http import Client

    token = os.environ.get("HF_TOKEN")
    if not token:
        typer.echo("HF_TOKEN is not set (the bootstrap passes it with --secrets HF_TOKEN)", err=True)
        raise typer.Exit(2)
    if publish and not limit:
        from minetl.jobs.source_tree import publish_refusal

        if why := publish_refusal(Path.cwd()):
            typer.echo(f"refusing to publish: {why} (--no-publish runs from any tree)", err=True)
            raise typer.Exit(2)
    config = load_config(catalog / "minetl" / "publish.yaml")
    fetch = load_fetch_config(catalog)
    api = HfApi(token=token)
    namespace = config.ops_bucket.split("/")[0]
    if init:
        slug = hf.ensure_estate(api, datasets=config.datasets, ops_bucket=config.ops_bucket, namespace=namespace)
        typer.echo(f"estate ready; collection {slug}")
    if limit and (init or ops_dir):
        raise typer.BadParameter("--limit runs only locally; it takes neither --init nor --ops-dir")
    ops = (
        LocalObjectStore(ops_dir or home / ".ops")
        if (ops_dir or limit or not publish)
        else hf.HfBucket(api, config.ops_bucket)
    )
    ctx = IngestContext(
        home=home,
        catalog=catalog,
        config=config,
        ops=ops,
        repos={d: hf.HfRepo(api, repo_id) for d, repo_id in config.datasets.items()},
        http=Client(),
        code_version=code_digest(Path.cwd()),
        blobs=HfBlobs(token) if config.results else None,
        evidence=hf.HfBucket(api, fetch.evidence_bucket) if fetch.evidence_bucket else None,
        evidence_root=fetch.evidence_root,
        full_reprocess=refresh,
        limit=limit,
        announce=lambda previous, outcome, line: hf.announce(
            api, config.datasets["registry"], previous=previous, outcome=outcome, line=line
        ),
        publish=publish,
        owner=f"{socket.gethostname()}-{datetime.now(UTC):%Y%m%dT%H%M%S}",
    )
    result = run_ingest(ctx, log=typer.echo)
    for note in result.notes:
        typer.echo(note)
    typer.echo(f"ingest {result.outcome.value}; edition {result.edition or 'none'}; published={result.published}")
    if result.outcome.value == "failed":
        raise typer.Exit(1)


StateOpt = Annotated[Path, typer.Option(help="Where the scheduler keeps what it has built.")]


@job_app.command("due")
def job_due(
    state: StateOpt,
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
) -> None:
    """Print why an edition run should start now (a: main moved, b: new request results, c: six hours passed), or
    nothing. Run from the checkout that would be built."""
    import os
    import subprocess
    from datetime import UTC, datetime

    from huggingface_hub import HfApi

    from minetl.jobs.edition_schedule import due
    from minetl.publish.config import load_config
    from minetl.services import hf

    config = load_config(catalog / "minetl" / "publish.yaml")
    main_sha, results = None, None
    try:
        out = subprocess.run(
            ["git", "ls-remote", "origin", "refs/heads/main"], capture_output=True, text=True, check=True, timeout=60
        ).stdout.split()
        main_sha = out[0] if out else None
    except (subprocess.SubprocessError, OSError) as exc:
        typer.echo(f"cannot read origin/main: {type(exc).__name__}", err=True)
    if config.blobs:
        try:
            results = hf.HfRepo(HfApi(token=os.environ.get("HF_TOKEN")), config.blobs).last_change("results")
        except Exception as exc:  # the Hub is slow or down: the other triggers still work
            typer.echo(f"cannot list request results: {type(exc).__name__}", err=True)
    if trigger := due(state, main_sha=main_sha, results=results, now=datetime.now(UTC)):
        typer.echo(trigger)


@job_app.command("record-run")
def job_record_run(
    state: StateOpt,
    log: Annotated[Path, typer.Option(help="The run's log.")],
    exit_code: Annotated[int, typer.Option(help="What the run exited with.")],
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
) -> None:
    """Record a scheduled edition run in the ops bucket, and the public status if it changed."""
    import os
    import subprocess
    from datetime import UTC, datetime

    from huggingface_hub import HfApi

    from minetl.jobs.edition_schedule import record
    from minetl.publish.config import load_config
    from minetl.services import hf

    token = os.environ.get("HF_TOKEN")
    config = load_config(catalog / "minetl" / "publish.yaml")
    api = HfApi(token=token)
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False).stdout.strip()
    record(
        state,
        log=log,
        exit_code=exit_code,
        main_sha=head or None,
        ops=hf.HfBucket(api, config.ops_bucket),
        registry=hf.HfRepo(api, config.datasets["registry"]),
        now=datetime.now(UTC),
        secrets=(token or "",),
        say=typer.echo,
    )


@app.command()
def schemas(
    out: Annotated[Path, typer.Option(help="Where the JSON Schemas are written.")] = Path("schemas"),
    check: Annotated[bool, typer.Option(help="Fail if the files on disk differ, writing nothing.")] = False,
) -> None:
    """Write the JSON Schemas of the delivered artefacts (edition manifest, pointer, card, status manifest)."""
    from minetl.cards.model import published_schemas

    stale: list[str] = []
    for name, text in published_schemas().items():
        target = out / f"{name}.schema.json"
        if check:
            if not target.is_file() or target.read_text() != text:
                stale.append(name)
        else:
            out.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
    if stale:
        typer.echo(f"stale schemas: {', '.join(stale)}; run `minetl schemas`", err=True)
        raise typer.Exit(1)


# -- the site dossier: the one workflow (docs/minetl/DOSSIER-RUNBOOK.md) --------------------------------------------

dossier_app = typer.Typer(help="Site dossiers: run, export work items, answer, status.", no_args_is_help=True)
app.add_typer(dossier_app, name="dossier")


def _workflow(root: Path, catalog: Path, *, push: bool = True, verify_base: str = VERIFY_BASE):
    from minetl.jobs.dossier import open_workflow

    return open_workflow(root, catalog, push=push, verify_base=verify_base, log=typer.echo)


def _print(report: object) -> None:
    from minetl.jobs.dossier import Report

    assert isinstance(report, Report)
    for line in report.lines():
        typer.echo(line)
    if not report.ok:
        raise typer.Exit(1)


@dossier_app.command("run")
def dossier_run(
    sites: Annotated[list[str] | None, typer.Argument(help="Site ids (or site URNs) of the template's list.")] = None,
    area: Annotated[str | None, typer.Option(help="Every listed site in this study area (study_areas.yaml).")] = None,
    top: Annotated[int | None, typer.Option(help="The first N sites of the template's list (rank order).")] = None,
    request: Annotated[str | None, typer.Option(help="Resume this dossier.build request instead.")] = None,
    chunk: Annotated[
        int | None, typer.Option(help="One request per N sites, in rank order, run one after another.")
    ] = None,
    push: Annotated[bool, typer.Option(help="On success, push the results and figures and verify them.")] = True,
    verify_base: VerifyOpt = VERIFY_BASE,
    root: RootOpt = Path(".minetl"),
    catalog: CatalogOpt = Path("catalog"),
) -> None:
    """Submit (or resume) the dossier request for these sites and run it until it is held for model work or done;
    print the stage, the held items by kind and the QA gates. With no sites, resume the current request."""
    flow = _workflow(root, catalog, push=push, verify_base=verify_base)
    chosen = flow.select(sites or (), area=area, top=top) if (sites or area or top) else []
    _print(flow.run(chosen, request=request, chunk=chunk))


@dossier_app.command("items")
def dossier_items(
    out: Annotated[Path, typer.Option(help="The folder to write the item folders into.")],
    kind: Annotated[list[str] | None, typer.Option(help="Only this kind (prompt id, e.g. plan_digitise).")] = None,
    max_items: Annotated[int | None, typer.Option("--max", help="At most this many items.")] = None,
    copy_pictures: Annotated[bool, typer.Option(help="Copy each item's pictures into its folder.")] = False,
    root: RootOpt = Path(".minetl"),
    catalog: CatalogOpt = Path("catalog"),
) -> None:
    """Export the current run's pending work items, one folder each under <out>/<kind>/<site>/<id>/: system.txt,
    input.json, schema.json, pictures.txt, meta.json. Write answer.json (and model.txt) beside them."""
    items = _workflow(root, catalog, push=False).export(
        out, kinds=kind or (), max_items=max_items, copy_pictures=copy_pictures
    )
    by: dict[str, int] = {}
    for i in items:
        by[f"{i.kind} {i.site_id}"] = by.get(f"{i.kind} {i.site_id}", 0) + 1
    for k, n in sorted(by.items()):
        typer.echo(f"{k}: {n}")
    typer.echo(f"{len(items)} items in {out}")


@dossier_app.command("answer")
def dossier_answer(
    folder: Annotated[Path, typer.Argument(help="The folder `dossier items` wrote, with answer.json files.")],
    model: Annotated[str, typer.Option(help="The model that answered, where an item has no model.txt.")] = "",
    resume: Annotated[bool, typer.Option(help="Resume the run once the answers are in.")] = True,
    push: Annotated[bool, typer.Option(help="On success, push the results and figures and verify them.")] = True,
    verify_base: VerifyOpt = VERIFY_BASE,
    root: RootOpt = Path(".minetl"),
    catalog: CatalogOpt = Path("catalog"),
) -> None:
    """Validate every answer.json against its question's schema (reasoning required, over-long strings trimmed),
    append the valid ones to ai/responses.jsonl, report the invalid ones, and resume the run."""
    from minetl.services.claude import SESSION_MODEL

    got, report = _workflow(root, catalog, push=push, verify_base=verify_base).answer(
        folder, model=model or SESSION_MODEL, resume=resume
    )
    for line in got.lines():
        typer.echo(line)
    if report is not None:
        _print(report)
    if got.invalid:
        raise typer.Exit(1)


@dossier_app.command("status")
def dossier_status(root: RootOpt = Path(".minetl"), catalog: CatalogOpt = Path("catalog")) -> None:
    """The current run's requests: state and stage, held items by kind and site, QA gates and push of each."""
    _print(_workflow(root, catalog, push=False).report())
