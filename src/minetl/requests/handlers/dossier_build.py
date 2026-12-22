"""`dossier.build`: the on-demand site dossier for any site, in stages over the one facet runner (PLATFORM 3.4, 3.6).

One template, no per-site code. The stages and their facets are configuration (`catalog/minetl/dossier.yaml`):

1. **triage**: the document candidates (procedural) and the model's triage of them, kept and skipped with reasons;
2. **fetch**: the files the triage kept, through `document.fetch` sub-requests (the one client, the access ladder,
   the gate), then the fetch index `dossier/fetched_files` (file, document, SHA-256, media type, page count) in the
   derived bucket, which the reading facets bind;
3. the reading stages (survey, digest, plans, surface, synthesis, history), each a list of facets;
4. **figures**: the plans, sections, photographs and maps the reading found, cut from their pages, and the open
   imagery chips with the ground marks drawn on, stored as public originals (content-addressed, with licence and
   attribution from their source) and indexed in `dossier/figures` for the dossier to cite by URN; nothing from a
   source the gate withholds is stored where the public can read it;
5. **assemble**: the dossier document;
6. **qa**: the gates of every site (`dossier/qa`, thresholds in the template's `qa:`); a site with a gate at `hold` is
   left out of the stages that publish (`scene`, `results`, each naming the gates' table in `hold:`).

What differs between sites is data, never code: a reviewer's overrides (`catalog/dossier/sites/<site id>.yaml`) reach
the stages as the table `dossier/site_overrides`, an ordinary input of the facets that apply them.

A stage whose model work is not answered yet holds the request (`awaiting_model`, with where the work items are);
answering them (`ai/responses.jsonl` for the session adapter) and releasing the request runs it on from where it
stopped, because every facet is memoised on its inputs and every fetch is stored by hash: nothing is done twice.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import pyarrow as pa
import yaml

from minetl.core.arrow import parquet_bytes, read_parquet_bytes, read_parquet_matching
from minetl.core.errors import FacetFailedError, HeldError, MinetlError
from minetl.core.ids import Kind, Urn, from_urn, source_of_document, to_urn
from minetl.core.paths import DERIVED, OPS, SOURCES, fetched_path, source_table
from minetl.core.results import Result
from minetl.core.status import Destination
from minetl.policy.ports import GateItem
from minetl.requests.handlers.facet_run import FacetRunner
from minetl.requests.model import RequestSpec
from minetl.requests.ports import Context, Estimate, HandlerResult

if TYPE_CHECKING:
    from minetl.facets.dossier.print_render import Assets, Pictures

KIND = "dossier.build"
FETCH_INDEX = "dossier/fetched_files.parquet"
FIGURE_INDEX = "dossier/figures.parquet"
FIGURE_PRODUCT = "dossier-figures"
PRINTS_INDEX = "dossier/prints.parquet"  # the `dossier_prints` rows of every site rendered so far
PRINTS_MEMO = "dossier/print_renders/{key}.json"  # one rendered poster by everything it is made from
PRINTS_VECTOR = "dossier/print_vectors/{sha}-p{page}-v{version}.svg"  # one traced sheet
PRINTS_PAGE_PX = 7000  # the long side a PDF or multi-page original is rendered at for tracing
PRINTS_PRODUCT = "dossier-prints"
PRINTS_SCHEMA = pa.schema(
    [(c, pa.string()) for c in ("site_id", "sheet_id", "file_urn", "source_sha256", "vector_sha256", "variant",
                                "label", "variant_kind", "svg_sha256", "print_sha256", "preview_sha256", "title",
                                "plan", "date", "credit", "licence", "style_version", "renderer_version",
                                "tuning_basis", "print_size", "orientation", "palette", "poster_reason")]
    + [(c, pa.int64()) for c in ("order", "print_w", "print_h", "preview_w", "preview_h", "print_dpi", "heat")]
    + [(c, pa.float64()) for c in ("poster_score", "prescore")]
)  # fmt: skip
INDEX_EVERY = 10  # files fetched between writes of the fetch index: what an interrupted stage keeps
FIGURE_SCHEMA = pa.schema(
    [
        ("site_id", pa.string()),
        ("figure_urn", pa.string()),
        ("sha256", pa.string()),
        ("store", pa.string()),
        ("kind", pa.string()),
        ("caption", pa.string()),
        ("document_urn", pa.string()),
        ("file_urn", pa.string()),
        ("page", pa.int64()),
        ("crop", pa.list_(pa.float64())),  # the figure on its page, as fractions; none: the whole page
        ("plan_ids", pa.list_(pa.string())),
        ("sheets", pa.string()),  # plan sheets only: each sheet's id, title, drawing frame, plans and fit (JSON)
        ("markup", pa.string()),  # imagery only: the ground marks as data (JSON, `markup_of`), never drawn in the image
        ("thumb_sha256", pa.string()),  # a WebP about 480 px wide, for galleries
        ("thumb_store", pa.string()),
        ("display_sha256", pa.string()),  # a WebP about 1600 px wide, for the lightbox
        ("display_store", pa.string()),
        ("scale", pa.string()),
        ("source_id", pa.string()),
        ("licence", pa.string()),
        ("attribution", pa.string()),
        ("width", pa.int64()),
        ("height", pa.int64()),
        ("destination", pa.string()),
    ]
)
FETCH_SCHEMA = pa.schema(
    [
        ("site_id", pa.string()),
        ("document_urn", pa.string()),
        ("file_urn", pa.string()),
        ("name", pa.string()),
        ("sha256", pa.string()),
        ("media_type", pa.string()),
        ("bytes", pa.int64()),
        ("pages", pa.int64()),
        ("source_url", pa.string()),
        ("retrieved_at", pa.string()),
    ]
)


def facet_urn(facet_id: str) -> Urn:
    group, name = facet_id.split("/", 1)
    return Urn.parse(f"urn:minetl:facet:{group}/{name.replace('_', '-')}")


def sheet_index(svg: bytes, fits: Mapping[tuple[str, str], Mapping[str, Any]], site_id: str) -> list[dict[str, Any]]:
    """Each sheet of a plan-sheet SVG: its id and title, its drawing frame (x y width height in the sheet's viewBox
    millimetres, for cropping a thumbnail to the workings), the digitised plans it draws from and each plan's fit
    to the ground (ties, RMS in metres) from the placement table."""
    import xml.etree.ElementTree as ET

    out: list[dict[str, Any]] = []
    for s in ET.fromstring(svg):
        if not str(s.get("class") or "").startswith("mp-sheet"):
            continue
        frame = [float(v) for v in str(s.get("data-frame") or "").split()] or None
        plans: list[dict[str, Any]] = []
        for plan_id in str(s.get("data-plans") or "").split():
            fit = fits.get((site_id, plan_id)) or {}
            plans.append({"plan_id": plan_id, "n_ties": fit.get("n_ties"), "rms_m": fit.get("rms_m"),
                          "method": fit.get("method")})  # fmt: skip
        out.append({"id": s.get("data-sheet"), "title": s.get("data-title"), "frame": frame, "plans": plans})
    return out


def imagery_caption(prod: Mapping[str, Any], spec: Mapping[str, Any], title: str | None, window_m: float) -> str:
    """`<product label> from <source title> (<item> <year>), <n> m square, ...`: the product's label from the template's
    `labels`, the source's catalogue title, and the brackets only when the capture names an item or a year."""
    labels = cast("Mapping[str, str]", spec.get("labels") or {})
    product = str(prod.get("product") or "")
    when = " ".join(str(v) for v in (prod.get("item_name"), prod.get("epoch_year")) if v not in (None, "", "None"))
    source = title or str(prod["source_id"])
    return (
        f"{labels.get(product, product)} from {source}{f' ({when})' if when else ''}, {int(window_m)} m square, "
        "north up, centred on the recorded position"
    )


_WORDS = re.compile(r"[a-z0-9]+")
_BRACKET = re.compile(r"^(.*\S)\s*\(([^()]*)\)$")


def plain_name(name: str) -> str:
    """A working's name without a closing bracket that only says the name again in the plan's own lettering
    ("1 Level (1/LEVEL)" is "1 Level"; "Old 3 Level (OLD 3/LEVEL)" is "Old 3 Level"). A bracket that adds anything (a
    height, a side, a doubt) is kept."""
    m = _BRACKET.match(name.strip())
    if m is None:
        return name
    said, again = (set(_WORDS.findall(part.lower())) for part in m.groups())
    return m.group(1) if again and again <= said else name


def _named(elements: Sequence[Any]) -> list[Any]:
    return [{**e, "name": plain_name(e["name"])} if isinstance(e, dict) and isinstance(e.get("name"), str) else e
            for e in elements]  # fmt: skip


class DossierBuildHandler:
    kind = KIND

    def __init__(
        self,
        runner: FacetRunner | None,
        template: Mapping[str, Any],
        *,
        read_derived: Callable[[str, Sequence[Urn]], pa.Table | None],
        page_count: Callable[[bytes], int],
        read_root: Callable[[str], pa.Table | None] | None = None,
        read_file: Callable[[str], bytes | None] | None = None,
        licence_of: Callable[[str], tuple[str | None, str | None]] | None = None,
        title_of: Callable[[str], str | None] | None = None,
        write_root: Callable[[str, bytes], None] | None = None,
        catalog_dir: Path | None = None,
        version: str = "1",
    ) -> None:
        self._runner = runner
        self._template = template
        self._read = read_derived
        self._page_count = page_count

        def no_root(_: str) -> pa.Table | None:
            return None

        def no_file(_: str) -> bytes | None:
            return None

        def no_licence(_: str) -> tuple[str | None, str | None]:
            return None, None

        self._read_root: Callable[[str], pa.Table | None] = read_root or no_root
        self._read_file: Callable[[str], bytes | None] = read_file or no_file
        self._licence_of: Callable[[str], tuple[str | None, str | None]] = licence_of or no_licence
        self._title_of: Callable[[str], str | None] = title_of or (lambda _: None)
        self._write_root = write_root
        self._catalog_dir = catalog_dir
        self.version = version

    def _stages(self, spec: RequestSpec) -> list[Mapping[str, Any]]:
        stages = cast("list[Mapping[str, Any]]", self._template["stages"])
        wanted = cast("list[str] | None", spec.params.get("stages"))
        return [s for s in stages if wanted is None or s["id"] in wanted]

    def validate(self, spec: RequestSpec) -> None:
        if not spec.targets or any(t.kind is not Kind.SITE for t in spec.targets):
            raise MinetlError("dossier.build takes `site` URNs as targets")
        allowed = self._template.get("sites")
        if allowed is not None:  # the template's list of sites the model may read (owner's rule, D170)
            listed = {str(a) for a in cast("list[Any]", allowed)}
            outside = sorted({from_urn(t).machine_id for t in spec.targets} - listed)
            if outside:
                raise MinetlError(
                    f"dossier.build runs only for the sites listed in dossier.yaml: not {', '.join(outside)}"
                )
        self._stages(spec)

    def estimate(self, spec: RequestSpec, ctx: Context) -> Estimate:
        facets = [f for s in self._stages(spec) for f in cast("list[str]", s.get("facets") or [])]
        note = f"{len(spec.targets)} site(s), {len(facets)} facet(s) in {len(self._stages(spec))} stages"
        per_site = float(cast("float", self._template.get("estimate_usd_per_site") or 0.0))
        return Estimate(usd=per_site * len(spec.targets), latency="long", note=note)

    def run(self, spec: RequestSpec, ctx: Context) -> HandlerResult:
        if self._runner is None:
            raise HeldError("the facet runner is not wired", reason="not_wired")
        results: list[Result] = []
        stages = self._stages(spec)
        for i, stage in enumerate(stages):
            ctx.check_budget()
            ctx.progress(i / len(stages), f"stage {stage['id']}")
            if stage.get("fetch"):
                results += self._fetch(spec, ctx, cast("Mapping[str, Any]", stage["fetch"]))
                continue
            if stage.get("figures"):
                results += self._figures(spec, ctx, cast("Mapping[str, Any]", stage["figures"]))
                continue
            if stage.get("prints"):
                results += self._prints(spec, ctx, cast("Mapping[str, Any]", stage["prints"]))
                continue
            if stage.get("results"):
                how = cast("Mapping[str, Any]", stage["results"])
                index = ctx.objects[DERIVED].get(str(how["index"])) if how.get("index") else None
                self._results(spec, how, None if index is None else read_parquet_bytes(index))
                continue
            if stage.get("private"):
                self._private(spec, ctx, cast("Mapping[str, Any]", stage["private"]))
                continue
            if stage.get("scene"):
                self._scene(spec, cast("Mapping[str, Any]", stage["scene"]))
                if not stage.get("facets"):
                    continue
            facets = [facet_urn(f) for f in cast("list[str]", stage["facets"])]
            # Each stage runs only its own facets: the earlier stages ran theirs, in order, and are read as written.
            params = {**spec.params, "upstream": False}
            results += self._runner.run_facets(facets, spec.targets, None, ctx, params)  # holds when pending
        return HandlerResult(
            results=tuple(results),
            inputs=tuple((t, None) for t in spec.targets),
            message=f"{len(stages)} stage(s) done",
        )

    def _publishable(self, spec: RequestSpec, how: Mapping[str, Any]) -> set[str]:
        """These sites, less any the gates' table named in `how.hold` holds."""
        from minetl.facets.dossier.qa import held_sites

        sites = {from_urn(t).machine_id for t in spec.targets}
        if how.get("hold"):
            sites -= set(held_sites(self._read(str(how["hold"]), spec.targets)))
        return sites

    def _results(self, spec: RequestSpec, how: Mapping[str, Any], index: pa.Table | None = None) -> None:
        """A facet's rows for these sites, as published request results: written at the table's root path `how.table`
        (these sites' rows replaced, the runner's stamps kept) for `minetl results-push`, which the next edition's Job
        reads (publish.yaml `results`). A site the gates hold (`how.hold`) is not written. The rows are a facet's
        (`how.from`) or a stage's index in the derived bucket (`how.index`)."""
        if self._write_root is None:
            raise HeldError("dossier.build: nothing writes request results here", reason="not_wired")
        table = index if how.get("index") else self._read(str(how["from"]), spec.targets)
        sites = self._publishable(spec, how)
        rows = [r for r in (table.to_pylist() if table is not None else []) if str(r["site_id"]) in sites]
        old = self._read_root(str(how["table"]))
        kept = [r for r in (old.to_pylist() if old is not None else []) if str(r["site_id"]) not in sites]
        merged = sorted([*kept, *rows], key=lambda r: str(r["site_id"]))
        if merged:
            self._write_root(f"{how['table']}.parquet", parquet_bytes(pa.Table.from_pylist(merged), {}))

    def _private(self, spec: RequestSpec, ctx: Context, how: Mapping[str, Any]) -> None:
        """A private reading (the owner's own, never published) to the ops bucket at `how.path`, these sites' rows
        replaced. The ops bucket is never part of an edition, the blob store or a request's published results."""
        table = self._read(str(how["from"]), spec.targets)
        sites = {from_urn(t).machine_id for t in spec.targets}
        rows = [r for r in (table.to_pylist() if table is not None else []) if str(r["site_id"]) in sites]
        old = ctx.objects[OPS].get(str(how["path"]))
        kept = [
            r for r in ([] if old is None else read_parquet_bytes(old).to_pylist()) if str(r["site_id"]) not in sites
        ]
        merged = sorted([*kept, *rows], key=lambda r: (str(r["site_id"]), str(r.get("item_id") or "")))
        if merged:
            ctx.objects[OPS].put(str(how["path"]), parquet_bytes(pa.Table.from_pylist(merged), {}), overwrite=True)

    def _scene(self, spec: RequestSpec, how: Mapping[str, Any]) -> None:
        """The reconstructed workings as the site scene's enhancements (`terrain/site_scene` merges them by element
        id): one row a site of `how.table` (site_id, elements, unplaced, rules as JSON), these sites' rows replaced. A
        site the gates hold (`how.hold`) is not written."""
        if self._write_root is None:
            raise HeldError("dossier.build: nothing writes the scene enhancements here", reason="not_wired")
        table = self._read(str(how["from"]), spec.targets)
        sites = self._publishable(spec, how)
        rows: dict[str, dict[str, Any]] = {}
        for r in table.to_pylist() if table is not None else []:
            if str(r["site_id"]) not in sites:
                continue
            payload = cast("dict[str, Any]", json.loads(str(r["payload"])))
            basis = str(r.get("basis") or "model")
            rules = {basis: str(how.get("rule") or "workings reconstructed from documents, plans and ground evidence")}
            rules |= {f"rule:{k}": str(v) for k, v in cast("Mapping[str, Any]", how.get("rules") or {}).items()}
            rows[str(r["site_id"])] = {
                "site_id": str(r["site_id"]),
                "elements": json.dumps(_named(payload.get("elements") or []), ensure_ascii=False),
                "unplaced": json.dumps(payload.get("unplaced") or [], ensure_ascii=False),
                "rules": json.dumps(rules, ensure_ascii=False),
                "basis": basis,
                "prompt_version": str(r.get("prompt_version") or ""),
            }
        old = self._read_root(str(how["table"]))
        kept = [r for r in (old.to_pylist() if old is not None else []) if str(r["site_id"]) not in rows]
        merged = sorted([*kept, *rows.values()], key=lambda r: str(r["site_id"]))
        if merged:
            self._write_root(f"{how['table']}.parquet", parquet_bytes(pa.Table.from_pylist(merged), {}))

    def _fetch(self, spec: RequestSpec, ctx: Context, how: Mapping[str, Any]) -> list[Result]:
        """Fetch what the triage kept and write the fetch index the reading facets bind: site by site in the
        request's target order (which is rank order), within a site the files whose catalogue name holds one of
        `how.first` (drawings) before the rest. The index is written as it goes."""
        table = self._read(str(how["from"]), spec.targets)
        if table is None:
            raise MinetlError(f"dossier.build: no {how['from']} to fetch from; run the triage stage first")
        sites = {from_urn(t).machine_id for t in spec.targets}
        wanted: dict[str, tuple[str, str]] = {}  # file urn -> (site, document urn)
        for row in table.to_pylist():
            if str(row["site_id"]) not in sites or not row.get("kept"):
                continue
            for f in cast("list[str]", row.get("wanted_files") or [])[: int(how.get("max_files") or 8)]:
                if f.startswith("urn:minetl:document:"):
                    wanted.setdefault(f, (str(row["site_id"]), str(row["item_id"])))
        indexed = self._indexed(ctx)
        names = self._file_names(ctx, [f for f, (site_id, _) in wanted.items() if (site_id, f) not in indexed])
        first = [str(word).upper() for word in cast("list[Any]", how.get("first") or [])]
        rank = {site: i for i, site in enumerate(dict.fromkeys(from_urn(t).machine_id for t in spec.targets))}

        def order(entry: tuple[str, tuple[str, str]]) -> tuple[int, bool, str]:
            file_urn, (site_id, _) = entry
            return rank[site_id], not any(word in names.get(file_urn, "").upper() for word in first), file_urn

        limit = int(how.get("max_bytes_per_file") or 0)
        results: list[Result] = []
        rows: list[dict[str, Any]] = []
        for file_urn, (site_id, document_urn) in sorted(wanted.items(), key=order):
            known = indexed.get((site_id, file_urn))
            if known is not None:  # fetched and indexed before: content-addressed, so nothing upstream is asked again
                results.append(Result(urn=Urn.parse(file_urn), sha256=str(known["sha256"]), role="artifact"))
                continue
            sub = ctx.submit(RequestSpec(kind="document.fetch", targets=(Urn.parse(file_urn),)))
            if sub.state.value != "succeeded":
                continue  # a file that could not be fetched is not read; the request record says why
            raw = ctx.objects[OPS].get(fetched_path(Urn.parse(file_urn)))
            if raw is None:
                continue
            record = cast("dict[str, Any]", yaml.safe_load(raw))
            pointer = ctx.artifacts.pointer(str(record["sha256"]))
            data = ctx.artifacts.bucket(pointer.bucket).get(pointer.path) if pointer else None
            if data is None or (limit and len(data) > limit):
                continue
            try:
                pages = self._page_count(data)
            except Exception:  # a file the page reader cannot open is listed with no pages
                pages = 0
            rows.append(
                {
                    "site_id": site_id,
                    "document_urn": document_urn,
                    "file_urn": file_urn,
                    "name": names[file_urn],
                    "sha256": str(record["sha256"]),
                    "media_type": str(record["media_type"]),
                    "bytes": int(record["bytes"]),
                    "pages": pages,
                    "source_url": str(record.get("source_url") or ""),
                    "retrieved_at": str(record.get("retrieved_at") or ""),
                }
            )
            results.append(Result(urn=Urn.parse(file_urn), sha256=str(record["sha256"]), role="artifact"))
            if len(rows) % INDEX_EVERY == 0:
                self._write_index(ctx, rows, sites, set(wanted))
        self._write_index(ctx, rows, sites, set(wanted))
        return results

    def _write_index(self, ctx: Context, rows: Sequence[dict[str, Any]], sites: set[str], wanted: set[str]) -> None:
        index = self._merge_index(ctx, rows, sites, wanted)
        ctx.objects[DERIVED].put(FETCH_INDEX, parquet_bytes(index, {}), overwrite=True)

    @staticmethod
    def _file_names(ctx: Context, file_urns: list[str]) -> dict[str, str]:
        """The publisher's name for each file (`FIGURE 5: LONGITUDINAL PROJECTION ...`), from its catalogue."""
        by_source: dict[str, list[str]] = {}
        for file_urn in file_urns:
            by_source.setdefault(source_of_document(Urn.parse(file_urn)), []).append(file_urn)
        names = {urn: urn.rsplit("/", 1)[-1] for urn in file_urns}
        for source_id, wanted in by_source.items():
            data = ctx.objects[SOURCES].get(source_table(source_id, "document_files"))
            if data is None:
                continue
            for r in read_parquet_matching(data, ("urn",), wanted).to_pylist():
                if r["name"]:
                    names[str(r["urn"])] = str(r["name"])
        return names

    @staticmethod
    def _indexed(ctx: Context) -> dict[tuple[str, str], dict[str, Any]]:
        """The fetch index so far, by (site, file): a file in it is not fetched, read or counted again."""
        old = ctx.objects[DERIVED].get(FETCH_INDEX)
        return {} if old is None else {(r["site_id"], r["file_urn"]): r for r in read_parquet_bytes(old).to_pylist()}

    @staticmethod
    def _merge_index(ctx: Context, rows: Sequence[dict[str, Any]], sites: set[str], wanted: set[str]) -> pa.Table:
        """The index with these rows; a file of these sites the triage no longer keeps (a reviewer excluded its
        document) leaves it, so no later stage reads it. Other sites' rows are kept as they are."""
        old = ctx.objects[DERIVED].get(FETCH_INDEX)
        keep = {} if old is None else {(r["site_id"], r["file_urn"]): r for r in read_parquet_bytes(old).to_pylist()}
        keep = {k: v for k, v in keep.items() if k[0] not in sites or k[1] in wanted}
        keep.update({(r["site_id"], r["file_urn"]): r for r in rows})
        ordered = [keep[k] for k in sorted(keep)]
        return pa.Table.from_pylist(ordered, schema=FETCH_SCHEMA)

    # -- prints -------------------------------------------------------------------------------------------------------

    def _prints(self, spec: RequestSpec, ctx: Context, how: Mapping[str, Any]) -> list[Result]:
        """Every variant of every picked sheet of these sites (`how.specs`, facets/dossier/plan_prints.py) rendered and
        stored as public artifacts, one `dossier_prints` row each. A scan is traced once a vectoriser version and a
        poster rendered once for what it is made from. A sheet whose source may not be redistributed, whose original is
        not held, or that cannot be drawn gets no row."""
        from minetl.facets.dossier import print_render

        if self._catalog_dir is None:
            raise HeldError("dossier.build: no catalogue to read the prints recipe from", reason="not_wired")
        recipe, styles = print_render.read_recipe(self._catalog_dir)
        variants = sorted(cast("list[dict[str, Any]]", recipe["variants"]), key=lambda v: int(v["order"]))
        assets = print_render.Assets.load(self._catalog_dir)
        sites = {from_urn(t).machine_id for t in spec.targets}
        table = self._read(str(how["specs"]), spec.targets)
        rows: list[dict[str, Any]] = []
        results: list[Result] = []
        for sheet in [] if table is None else table.to_pylist():
            if sheet["site_id"] not in sites:
                continue
            source = to_urn(Kind.SOURCE, source_of_document(Urn.parse(str(sheet["file_urn"]))))
            if ctx.gate.destination(GateItem(urn=source)) is not Destination.PUBLIC:
                continue
            data = ctx.artifacts.read(str(sheet["source_sha256"]))
            if data is None:
                ctx.progress(1.0, f"prints: {sheet['sheet_id']} skipped, its original is not held")
                continue
            try:
                vector = self._vector(ctx, data, int(sheet["page"]), str(sheet["source_sha256"]))
                made, stored = self._posters(ctx, sheet, vector, recipe, styles, variants, assets)
            except FacetFailedError as exc:
                ctx.progress(1.0, f"prints: {sheet['sheet_id']} not drawn: {exc}")
                continue
            results += [vector[1], *stored]
            rows += [
                row | {k: sheet[k] for k in ("site_id", "sheet_id", "file_urn", "source_sha256", "licence", "credit",
                                             "poster_score", "poster_reason")}
                | {"prescore": sheet["poster_score"], "vector_sha256": vector[1].sha256,
                   "style_version": str(recipe["style_version"]), "renderer_version": print_render.RENDERER_VERSION,
                   "print_size": recipe["print"]["size"], "print_dpi": recipe["print"]["dpi"]}
                for row in made
            ]  # fmt: skip
        old = ctx.objects[DERIVED].get(PRINTS_INDEX)
        kept = [r for r in ([] if old is None else read_parquet_bytes(old).to_pylist()) if r["site_id"] not in sites]
        merged = sorted([*kept, *rows], key=lambda r: (r["site_id"], -r["poster_score"], r["sheet_id"], r["order"]))
        ctx.objects[DERIVED].put(
            PRINTS_INDEX, parquet_bytes(pa.Table.from_pylist(merged, schema=PRINTS_SCHEMA), {}), overwrite=True
        )
        return results

    def _vector(self, ctx: Context, data: bytes, page: int, source_sha: str) -> tuple[str, Result]:
        """The sheet's vector (SVG text and its public artifact), traced once for its original, page and vectoriser."""
        from minetl.facets.dossier import print_vectorise
        from minetl.facets.dossier.pages import page_count, render_pages

        path = PRINTS_VECTOR.format(sha=source_sha, page=page, version=print_vectorise.VECTORISER_VERSION)
        held = ctx.objects[DERIVED].get(path)
        if held is None:
            if data.startswith(b"%PDF") or page_count(data) > 1:  # the vectoriser reads one image
                pages = render_pages(data, [page], max_px=PRINTS_PAGE_PX)
                if not pages:
                    raise FacetFailedError(f"the original has no page {page}")
                data = pages[0].png
            held = print_vectorise.vectorise(data, potrace="potrace").svg.encode()
            ctx.objects[DERIVED].put(path, held)
        stored = ctx.artifacts.put(
            held, product=PRINTS_PRODUCT, media_type="image/svg+xml", ext="svg", destination=Destination.PUBLIC
        )
        return held.decode(), stored

    def _posters(
        self, ctx: Context, sheet: Mapping[str, Any], vector: tuple[str, Result], recipe: Mapping[str, Any],
        styles: Mapping[str, Mapping[str, Any]], variants: Sequence[Mapping[str, Any]], assets: Assets,
    ) -> tuple[list[dict[str, Any]], list[Result]]:  # fmt: skip
        """One row (the columns a rendering decides) and its stored files for each variant of one sheet."""
        from minetl.facets.dossier import print_render

        layers, traced = vector
        answer = cast("dict[str, Any]", json.loads(str(sheet["spec"]))) if sheet.get("spec") else None
        facts = {k: sheet.get(k) for k in ("title", "plan", "date", "place")} | {"source": sheet["credit"]}
        parts = cast("Mapping[str, Any]", (answer or {}).get("variants") or {})
        asked = hashlib.sha256(json.dumps([answer, facts], sort_keys=True, default=str).encode()).hexdigest()
        rows: list[dict[str, Any]] = []
        results: list[Result] = []
        for variant in variants:
            key = json.dumps(
                [traced.sha256, asked, str(recipe["style_version"]), print_render.RENDERER_VERSION, variant["key"]]
            )
            path = PRINTS_MEMO.format(key=hashlib.sha256(key.encode()).hexdigest())
            held = ctx.objects[DERIVED].get(path)
            record = None if held is None else cast("dict[str, Any]", json.loads(held))
            if record is None or any(ctx.artifacts.pointer(r["sha256"]) is None for r in record["results"]):
                style = styles[str(variant["style"])]
                own = parts.get(str(variant["key"]))
                asked_of = dict(cast("Mapping[str, Any]", own)) if isinstance(own, dict) else {}
                if answer is not None:  # this variant's part of the style answer, plus the sheet's own
                    asked_of |= {"title": answer.get("title"), "remove": answer.get("remove")}
                svg, info = print_render.render(layers, facts, recipe, style, variant, asked_of, assets)
                record = self._store_poster(ctx, svg, info, print_render.pictures(svg, recipe))
                record["row"]["tuning_basis"] = str(sheet["spec_basis"]) if answer else "rule:defaults"
                ctx.objects[DERIVED].put(path, json.dumps(record, sort_keys=True).encode(), overwrite=True)
            results += [Result.model_validate(r) for r in record["results"]]
            rows.append(record["row"] | {
                "variant": variant["key"], "label": variant["label"], "variant_kind": variant["kind"],
                "order": variant["order"],
            })  # fmt: skip
        return rows, results

    @staticmethod
    def _store_poster(ctx: Context, svg: str, info: Mapping[str, Any], drawn: Pictures) -> dict[str, Any]:
        """The SVG, print and preview of one poster as public artifacts, and the row columns they decide."""

        def put(data: bytes, media_type: str, ext: str) -> Result:
            return ctx.artifacts.put(
                data, product=PRINTS_PRODUCT, media_type=media_type, ext=ext, destination=Destination.PUBLIC
            )

        vector = put(svg.encode(), "image/svg+xml", "svg")
        png = put(drawn.png, "image/png", "png")
        webp = put(drawn.webp, "image/webp", "webp")
        return {
            "results": [r.model_dump(mode="json") for r in (vector, png, webp)],
            "row": {
                "svg_sha256": vector.sha256, "print_sha256": png.sha256, "print_w": drawn.print_w,
                "print_h": drawn.print_h, "preview_sha256": webp.sha256, "preview_w": drawn.preview_w,
                "preview_h": drawn.preview_h, "title": str(info.get("title") or ""),
                "plan": str(info.get("plan") or ""),
                "date": info.get("date"), "orientation": "landscape" if drawn.print_w >= drawn.print_h else "portrait",
                "heat": info.get("heat"),
                "palette": json.dumps({**info["colours"], "text": info["text"]}, sort_keys=True),
            },
        }  # fmt: skip

    # -- figures -------------------------------------------------------------------------------------------------------

    def _store_figure(self, ctx: Context, png: bytes, source_id: str) -> tuple[Result, str, dict[str, str]]:
        """The figure, and its WebP thumbnail and display size beside it (same destination, content-addressed)."""
        item = GateItem(urn=to_urn(Kind.SOURCE, source_id))
        destination = ctx.gate.destination(item)
        if destination is Destination.LINK_ONLY:
            destination = Destination.WITHHELD
        result = ctx.artifacts.put(
            png, product=FIGURE_PRODUCT, media_type="image/png", ext="png", destination=destination
        )
        sizes: dict[str, str] = {}
        for name, width in VARIANTS.items():
            webp = _webp(png, width)
            v = ctx.artifacts.put(
                webp, product=FIGURE_PRODUCT, media_type="image/webp", ext="webp", destination=destination
            )
            sizes[f"{name}_sha256"], sizes[f"{name}_store"] = str(v.sha256), str(v.store)
        return result, destination.value, sizes

    def _figures(self, spec: RequestSpec, ctx: Context, how: Mapping[str, Any]) -> list[Result]:
        from minetl.facets.dossier.chips import Point, render_chips
        from minetl.facets.dossier.pages import PLAN_PX, render_pages

        sites = {from_urn(t).machine_id for t in spec.targets}
        old = ctx.objects[DERIVED].get(FETCH_INDEX)
        fetched = {} if old is None else {r["file_urn"]: r for r in read_parquet_bytes(old).to_pylist()}
        wanted: dict[tuple[str, str, int, str], dict[str, Any]] = {}
        for facet in cast("list[str]", how.get("documents") or []):
            table = self._read(facet, spec.targets)
            for row in [] if table is None else table.to_pylist():
                if row["site_id"] not in sites:
                    continue
                payload = cast("dict[str, Any]", json.loads(str(row["payload"])))
                found = cast("list[dict[str, Any]]", payload.get("plans") or [])
                if "elements" in payload:  # a digitised plan: one figure, the plan it came from
                    found = [{**payload, "file_urn": str(row["item_id"]).rsplit("/", 1)[0], "plan_id": payload["id"]}]
                for fig in found:
                    key = (
                        row["site_id"],
                        str(fig.get("file_urn")),
                        int(fig.get("page") or 1),
                        json.dumps(fig.get("crop")),
                    )
                    entry = wanted.setdefault(key, {**fig, "plan_ids": []})
                    if fig.get("plan_id"):
                        entry["plan_ids"].append(str(fig["plan_id"]))
        rows: list[dict[str, Any]] = []
        results: list[Result] = []
        for (site_id, file_urn, page, _), fig in sorted(wanted.items()):
            f = fetched.get(file_urn)
            if f is None:
                continue
            pointer = ctx.artifacts.pointer(str(f["sha256"]))
            data = ctx.artifacts.bucket(pointer.bucket).get(pointer.path) if pointer else None
            pages = render_pages(data, [page], max_px=PLAN_PX) if data else []
            if not pages:
                continue
            png = _crop(pages[0].png, cast("list[float] | None", fig.get("crop")))
            source_id = source_of_document(Urn.parse(file_urn))
            licence, attribution = self._licence_of(source_id)
            result, dest, sizes = self._store_figure(ctx, png, source_id)
            results.append(result)
            w, h = _size(png)
            rows.append({"site_id": site_id, "figure_urn": str(result.urn), "sha256": result.sha256,
                         "store": result.store, "kind": str(fig.get("kind") or "figure"),
                         "caption": str(fig.get("title") or ""),
                         "document_urn": str(f["document_urn"]), "file_urn": file_urn, "page": page,
                         "crop": fig.get("crop"),
                         "plan_ids": fig["plan_ids"], "scale": fig.get("scale"), "source_id": source_id,
                         "licence": licence, "attribution": attribution, "width": w, "height": h,
                         "destination": dest, **sizes})  # fmt: skip
        rows += self._imagery_figures(spec, ctx, how, sites, results, Point, render_chips)
        if how.get("sheets"):
            rows += self._sheets(spec, ctx, cast("Mapping[str, Any]", how["sheets"]), sites, results)
        old_fig = ctx.objects[DERIVED].get(FIGURE_INDEX)
        keep = (
            {}
            if old_fig is None
            else {(r["site_id"], r["figure_urn"]): r for r in read_parquet_bytes(old_fig).to_pylist()}
        )
        keep = {k: v for k, v in keep.items() if k[0] not in sites}  # a site's figures are rebuilt whole
        keep.update({(r["site_id"], r["figure_urn"]): r for r in rows})
        table = pa.Table.from_pylist([keep[k] for k in sorted(keep)], schema=FIGURE_SCHEMA)
        ctx.objects[DERIVED].put(FIGURE_INDEX, parquet_bytes(table, {}), overwrite=True)
        return results

    def _sheets(
        self, spec: RequestSpec, ctx: Context, how: Mapping[str, Any], sites: set[str], results: list[Result]
    ) -> list[dict[str, Any]]:
        """The workings as print sheets (plan, long and cross sections; SVG and PDF) through the `plan_sheet`
        rendition converter, from the synthesis named in `how.from`, with the triage's kept documents as sources."""
        from minetl.requests.converters.plan_sheet import SHEET_JSON, SVG, PlanSheetConverter

        registry = self._read_root("registry/sites")
        by_site = {} if registry is None else {str(r["site_id"]): r for r in registry.to_pylist()}
        triage = self._read(str(how.get("sources") or "dossier/document_triage"), spec.targets)
        kept: dict[str, list[dict[str, Any]]] = {}
        for row in [] if triage is None else triage.to_pylist():
            doc = cast("dict[str, Any]", json.loads(str(row["payload"])))
            if doc.get("keep"):
                kept.setdefault(str(row["site_id"]), []).append(doc)
        table = self._read(str(how["from"]), spec.targets)
        placement = self._read(str(how.get("placement") or "dossier/plan_placement"), spec.targets)
        fits = {(str(r["site_id"]), str(r["plan_id"])): r for r in ([] if placement is None else placement.to_pylist())}
        rows: list[dict[str, Any]] = []
        for row in [] if table is None else table.to_pylist():
            site = by_site.get(str(row["site_id"]))
            if row["site_id"] not in sites or site is None:
                continue
            answer = cast("dict[str, Any]", json.loads(str(row["payload"])))
            docs = sorted(kept.get(str(row["site_id"]), []), key=lambda d: -float(d.get("score") or 0))
            sheet: dict[str, Any] = {
                "site": {"id": site["site_id"], "name": str(site.get("name") or "").title(),
                         "lon": site.get("lon"), "lat": site.get("lat")},
                "workings": {k: answer.get(k) for k in ("elements", "lode", "unplaced")},
                "sources": [{"record_id": str(d["document_id"]).rsplit("/", 1)[-1].upper(), "title": d.get("reason")}
                            for d in docs],
                "review_state": row.get("review_state"), "basis": row.get("basis"),
                "notice": str(how.get("notice") or ""),
            }  # fmt: skip
            data = json.dumps(sheet, sort_keys=True).encode()
            try:
                body = PlanSheetConverter().convert(data, SHEET_JSON)
            except MinetlError:
                continue  # nothing placed to draw
            result = ctx.artifacts.put(
                body, product=FIGURE_PRODUCT, media_type=SVG, ext="svg", destination=Destination.PUBLIC
            )
            results.append(result)
            rows.append({"site_id": row["site_id"], "figure_urn": str(result.urn), "sha256": result.sha256,
                         "store": result.store, "kind": "plan_sheets",
                         "sheets": json.dumps(sheet_index(body, fits, str(row["site_id"]))),
                         "caption": f"{sheet['site']['name']}: workings, plans and sections (A1 sheets)",
                         "document_urn": None, "file_urn": None, "page": None, "plan_ids": [], "scale": None,
                         "source_id": None, "licence": "CC-BY-4.0",
                         "attribution": "minetl, drawn from the cited company reports (GSQ, CC BY 4.0)",
                         "width": None, "height": None, "destination": Destination.PUBLIC.value})  # fmt: skip
        return rows

    def _imagery_figures(
        self, spec: RequestSpec, ctx: Context, how: Mapping[str, Any], sites: set[str], results: list[Result],
        point: Any, render: Any,
    ) -> list[dict[str, Any]]:  # fmt: skip
        """Open imagery chips with the ground marks drawn on: one per site and product named in `how.imagery`."""
        from minetl.facets.dossier.work_item import expand_paths

        spec_i = cast("Mapping[str, Any] | None", how.get("imagery"))
        if not spec_i:
            return []
        surface = self._read(str(spec_i["from"]), spec.targets)
        products = self._read_root(str(spec_i["products"]))
        registry = self._read_root("registry/sites")
        if surface is None or products is None or registry is None:
            return []
        reg = {r["site_id"]: r for r in registry.to_pylist() if r["site_id"] in sites}
        rows: list[dict[str, Any]] = []
        for row in surface.to_pylist():
            site = reg.get(row["site_id"])
            if site is None or site.get("lon") is None:
                continue
            payload = cast("dict[str, Any]", json.loads(str(row["payload"])))
            lon, lat = float(site["lon"]), float(site["lat"])
            notes = cast("list[dict[str, Any]]", payload.get("annotations") or [])
            match_col = str(spec_i.get("match") or "point")
            rows_p = expand_paths(products.to_pylist(), spec_i.get("paths"))
            chosen = [p for p in rows_p if str(p.get(match_col)) == str(site["site_key"]) and not p.get("fallback")
                      and p.get("product") in cast("list[str]", spec_i["kinds"])]  # fmt: skip
            for prod in sorted(chosen, key=lambda p: (str(p["product"]), str(p.get("item_name")))):
                data = self._read_file(str(prod["path"]))
                if data is None:
                    continue
                for chip in render(data, lon, lat, [float(spec_i.get("window_m") or 250)], []):  # clean: no marks
                    licence, attribution = self._licence_of(str(prod["source_id"]))
                    result, dest, sizes = self._store_figure(ctx, chip.png, str(prod["source_id"]))
                    results.append(result)
                    w, h = _size(chip.png)
                    markup = markup_of(notes, lon, lat, w, h, chip.metres_per_px, str(row.get("basis") or "model"))
                    caption = imagery_caption(prod, spec_i, self._title_of(str(prod["source_id"])), chip.window_m)
                    rows.append({"site_id": row["site_id"], "figure_urn": str(result.urn), "sha256": result.sha256,
                                 "store": result.store, "kind": "imagery", "caption": caption, "document_urn": None,
                                 "file_urn": None, "page": None, "plan_ids": [],
                                 "scale": f"{chip.metres_per_px:.2f} m a pixel",
                                 "source_id": prod["source_id"], "licence": licence, "attribution": attribution,
                                 "width": w, "height": h, "destination": dest, "markup": json.dumps(markup),
                                 **sizes})  # fmt: skip
        return rows


def markup_of(
    notes: Sequence[Mapping[str, Any]], lon: float, lat: float, w: int, h: int, mpp: float, basis: str
) -> dict[str, Any]:
    """The ground marks of a reading as data over a clean, north-up image centred on the site: each feature's
    geometry in image pixels (x right, y down, from the top left) and in lon/lat, with kind, short label, confidence,
    basis and a one-line note. A consumer draws it (a crisp overlay at any size); nothing is drawn into the image."""
    k = 111_320 * math.cos(math.radians(lat))

    def px(x: float, y: float) -> list[float]:
        return [round(w / 2 + x / mpp, 1), round(h / 2 - y / mpp, 1)]

    def ll(x: float, y: float) -> list[float]:
        return [round(lon + x / k, 7), round(lat + y / 110_540, 7)]

    feats: list[dict[str, Any]] = [{"id": "site", "kind": "recorded_position", "label": "Recorded position",
                                    "confidence": None, "basis": "recorded", "note": "the site's recorded position",
                                    "geometry_px": {"type": "Point", "coordinates": px(0, 0)},
                                    "geometry": {"type": "Point", "coordinates": ll(0, 0)}}]  # fmt: skip
    for a in notes:
        x, y = float(a["x_m"]), float(a["y_m"])
        outline = cast("list[list[float]]", a.get("outline") or [])
        ring: list[tuple[float, float]] = [(float(p[0]), float(p[1])) for p in outline]
        if not ring and a.get("length_m") and a.get("width_m"):
            b = math.radians(float(a.get("azimuth_deg") or 0))
            hl, hw = float(a["length_m"]) / 2, float(a["width_m"]) / 2
            ux, uy, vx, vy = math.sin(b), math.cos(b), math.cos(b), -math.sin(b)  # along the bearing, across it
            ring = [(x + su * hl * ux + sv * hw * vx, y + su * hl * uy + sv * hw * vy)
                    for su, sv in ((1, 1), (1, -1), (-1, -1), (-1, 1))]  # fmt: skip
        if ring:
            closed = [*ring, ring[0]]
            gpx = {"type": "Polygon", "coordinates": [[px(*q) for q in closed]]}
            gll = {"type": "Polygon", "coordinates": [[ll(*q) for q in closed]]}
        else:
            gpx, gll = {"type": "Point", "coordinates": px(x, y)}, {"type": "Point", "coordinates": ll(x, y)}
        kind = str(a.get("class") or "feature")
        reason = str(a.get("reason") or "")
        feats.append({"id": str(a["id"]), "kind": kind, "label": f"{a['id']} {kind.replace('_', ' ')}",
                      "confidence": a.get("confidence"), "basis": basis,
                      "note": reason.split(". ")[0].rstrip(".")[:160],
                      "geometry_px": gpx, "geometry": gll})  # fmt: skip
    return {"schema": "minetl.image_markup/1", "width_px": w, "height_px": h, "metres_per_px": round(mpp, 4),
            "centre": [lon, lat], "north_up": True, "features": feats}  # fmt: skip


VARIANTS = {"thumb": 480, "display": 1600}  # WebP widths beside each figure (never wider than the original)


def _webp(png: bytes, width: int) -> bytes:
    from PIL import Image

    with Image.open(io.BytesIO(png)) as im:
        rgb = im.convert("RGB")
        if rgb.width > width:
            rgb = rgb.resize((width, max(1, round(rgb.height * width / rgb.width))), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        rgb.save(out, format="WEBP", quality=82, method=6)
        return out.getvalue()


def _size(png: bytes) -> tuple[int, int]:
    from PIL import Image

    with Image.open(io.BytesIO(png)) as im:
        return im.width, im.height


def _crop(png: bytes, box: list[float] | None) -> bytes:
    """The figure cut from its page by fractions (left, top, right, bottom); the whole page when none is given."""
    if not box or len(box) != 4:
        return png
    from PIL import Image

    with Image.open(io.BytesIO(png)) as im:
        left, top, right, bottom = (max(0.0, min(1.0, float(v))) for v in box)
        if right - left < 0.05 or bottom - top < 0.05:
            return png
        cut = im.crop((int(left * im.width), int(top * im.height), int(right * im.width), int(bottom * im.height)))
        out = io.BytesIO()
        cut.save(out, format="PNG", optimize=True)
        return out.getvalue()
