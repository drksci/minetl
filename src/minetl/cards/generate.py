"""Card generation: from an edition manifest, its history and the catalogue to bytes (ARCHITECTURE section 12).

`generate(inputs)` returns, per dataset, the generated files of that repository: `README.md` (YAML metadata
and the seven parts), `CHANGELOG.md`, and for the registry also `cards/<urn>.json` for every dataset, table,
source and edition, and `manifest/status.json` in the shape the Worker's `parseManifest` reads.

Visuals: the lineage diagram is Mermaid in the README and in the card data. TODO(S1.4/S1.5): sites by status,
the coverage map, provenance mix and the edition timeline as static SVG (they need the registry's rows and
more than one edition; the backlog's S1.3 acceptance asks for card bytes, not charts).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import quote
from xml.sax.saxutils import escape

import yaml

from minetl.cards.model import (
    COLLECTION_URL,
    SITE_URL,
    CardData,
    CardInputs,
    ChangeEntry,
    ColumnSummary,
    DatasetInfo,
    Fact,
    LicenceLine,
    Link,
    Status,
    StatusManifest,
    TableSummary,
)
from minetl.core.canon import canonical_json
from minetl.core.editions import EditionManifest, FileEntry, TableChange
from minetl.core.errors import EditionError
from minetl.core.ids import BASE_PATH, Kind, Urn, path_to_source_id, slug, to_urn
from minetl.core.paths import CHANGELOG, README, STATUS, card_path
from minetl.core.sourceinfo import SourceInfo

REGISTRY = "registry"
SITE_ORIGIN = "https://drksci.com"
LINEAGE_SVG = "assets/lineage.svg"
TAGS = ["mining", "geospatial", "australia", "open-government-data"]
LAYERS = ("source", "harmonised")
_KIND_LINE = {
    "raw": "Raw: as the publishers served it.",
    "materialised": "Materialised: expressed through the minetl ontology.",
}


# ---------------------------------------------------------------------------------------------------
# Small derivations
# ---------------------------------------------------------------------------------------------------


def _n(value: int | None) -> str:
    return "unknown" if value is None else f"{value:,}"


def _stamp(manifest: EditionManifest) -> str:
    return manifest.created_at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _day(manifest: EditionManifest) -> str:
    return manifest.created_at.strftime("%Y-%m-%d")


def dataset_of(table: Urn) -> str:
    return table.id.partition("/")[0]


def config_name(table: Urn) -> str:
    """The viewer config of a table: `sites` for registry/sites; `harmonised_au_qld_minocc` for a source layer."""
    dataset, _, rest = table.id.partition("/")
    if dataset == "sources":
        parts = rest.split("/")
        suffix = f"_{parts[4].replace('-', '_')}" if len(parts) > 4 else ""
        return f"{parts[3]}_{path_to_source_id('/'.join(parts[:3]))}{suffix}"
    return rest.replace("/", "_")


def table_source(table: Urn) -> str | None:
    """The machine id of the source a `sources/...` table belongs to."""
    dataset, _, rest = table.id.partition("/")
    if dataset != "sources":
        return None
    return path_to_source_id("/".join(rest.split("/")[:3]))


def _group(files: Iterable[FileEntry]) -> dict[str, list[FileEntry]]:
    out: dict[str, list[FileEntry]] = {}
    for f in files:
        out.setdefault(str(f.table), []).append(f)
    return {k: sorted(v, key=lambda f: f.path) for k, v in sorted(out.items())}


def _summaries(manifest: EditionManifest, repo: str | None = None) -> tuple[TableSummary, ...]:
    out: list[TableSummary] = []
    for key, group in _group(manifest.files).items():
        urn = Urn.parse(key)
        if repo is not None and group[0].repo != repo:
            continue
        rows = None if any(f.rows is None for f in group) else sum(f.rows or 0 for f in group)
        out.append(
            TableSummary(
                urn=key,
                config=config_name(urn),
                rows=rows,
                files=len(group),
                columns=len(group[0].columns),
                schema_version=group[0].schema_version,
            )
        )
    return tuple(out)


def _rows(manifest: EditionManifest, repo: str | None = None) -> int:
    return sum(t.rows or 0 for t in _summaries(manifest, repo))


def _last_changed(table: str, manifest: EditionManifest, history: tuple[EditionManifest, ...]) -> EditionManifest:
    """The newest edition that added or changed a table; the oldest one known if none says so."""
    chain = (manifest, *history)
    for m in chain:
        if any(str(c.table) == table and c.change != "removed" for c in m.changes.tables):
            return m
    return chain[-1]


def _source_status(info: SourceInfo, inputs: CardInputs) -> Status:
    override = inputs.source_status.get(info.source_id)
    if override is not None:
        return override
    has_data = any(table_source(f.table) == info.source_id for f in inputs.manifest.files)
    return "live" if has_data else "planned"


def _source_table(source_id: str, layer: str) -> str:
    return f"urn:minetl:table:sources/{to_urn(Kind.SOURCE, source_id).id}/{layer}"


def _is_layer_table(urn: str, source_id: str, layer: str) -> bool:
    """A table of the source's layer: the layer itself, or one of its tables (a database's tables)."""
    base = _source_table(source_id, layer)
    return urn == base or urn.startswith(f"{base}/")


def _source_rows(source_id: str, manifest: EditionManifest) -> int | None:
    """Rows of the source layer: for a database the largest of its tables is a poor count and the sum of unrelated
    tables is no count at all, so a source with tables of its own states its main table's rows only."""
    own = [t for t in _summaries(manifest) if _is_layer_table(t.urn, source_id, "source")]
    if not own:
        return None
    return own[0].rows if len(own) == 1 else None


def _source_changed(info: SourceInfo, inputs: CardInputs) -> EditionManifest | None:
    keys = {str(f.table) for f in inputs.manifest.files if _is_layer_table(str(f.table), info.source_id, "source")}
    if not keys:
        return None
    chain = [_last_changed(k, inputs.manifest, inputs.history) for k in sorted(keys)]
    return max(chain, key=lambda m: (m.created_at, m.edition))


def _licence_lines(infos: Iterable[SourceInfo]) -> tuple[LicenceLine, ...]:
    return tuple(
        LicenceLine(
            source=i.source_id,
            publisher=i.publisher,
            licence=i.licence or "not stated",
            evidence="confirmed" if i.licence_evidence == "confirmed" else "inferred, not confirmed",
            attribution=" ".join((i.attribution or "").split()),
        )
        for i in sorted(infos, key=lambda i: i.source_id)
    )


def _infos_in(inputs: CardInputs, dataset: DatasetInfo) -> list[SourceInfo]:
    """Whose terms a dataset is under: the sources with tables in it (the raw dataset); every published source for a
    share-alike dataset, whose tables are worked out from the registry too; else all but the share-alike sources."""
    manifest = inputs.manifest
    published = set(manifest.sources)
    if dataset.hub_licence is None:
        shared = {d.repo for d in inputs.datasets if d.hub_licence}
        published -= {s for f in manifest.files if f.repo in shared and (s := table_source(f.table))}
    if dataset.name == "sources":
        published &= {s for f in manifest.files if f.repo == dataset.repo and (s := table_source(f.table))}
    return [i for i in inputs.sources if i.source_id in published]


# ---------------------------------------------------------------------------------------------------
# Changelog
# ---------------------------------------------------------------------------------------------------


def _table_line(change: TableChange) -> str:
    name = f"`{change.table.id}`"
    if change.change == "added":
        return f"Table added: {name}, {_n(change.rows_after)} rows."
    if change.change == "removed":
        return f"Table removed: {name} (had {_n(change.rows_before)} rows)."
    before, after = change.rows_before, change.rows_after
    if before is not None and after is not None:
        delta = after - before
        rows = (
            f"{delta:+,} rows ({_n(before)} to {_n(after)})"
            if delta
            else f"same row count ({_n(after)}), content changed"
        )
    else:
        rows = "rows changed"
    return f"{name}: {rows}."


def change_lines(
    manifest: EditionManifest, repo: str | None = None, homes: Mapping[str, str] | None = None
) -> tuple[str, ...]:
    """The difference of an edition from the one before it, as lines. Deterministic and ordered."""
    diff = manifest.changes
    first = diff.previous is None
    lines: list[str] = []
    tables = [c for c in diff.tables if repo is None or (homes or {}).get(str(c.table)) == repo]
    if first:
        lines.append(
            f"First edition: {len(_summaries(manifest, repo))} tables, {_n(_rows(manifest, repo))} rows"
            f" from {len(manifest.sources)} sources."
        )
    else:
        lines += [_table_line(c) for c in tables]
        for c in tables:
            if c.columns_added:
                lines.append(f"Columns added to `{c.table.id}`: {', '.join(c.columns_added)}.")
            if c.columns_removed:
                lines.append(f"Columns removed from `{c.table.id}`: {', '.join(c.columns_removed)}.")
            if c.columns_retyped:
                lines.append(f"Columns whose type changed in `{c.table.id}`: {', '.join(c.columns_retyped)}.")
    if diff.sources_added and not first:
        lines.append(f"Sources added: {', '.join(diff.sources_added)}.")
    if diff.sources_removed:
        lines.append(f"Sources removed: {', '.join(diff.sources_removed)}.")
    if diff.sources_changed:
        lines.append(f"Catalogue entry changed for: {', '.join(diff.sources_changed)}.")
    if diff.catalogue_version:
        lines.append(f"Catalogue version {diff.catalogue_version[0]} to {diff.catalogue_version[1]}.")
    if diff.ontology_version:
        lines.append(f"Ontology version {diff.ontology_version[0]} to {diff.ontology_version[1]}.")
    if diff.policy_changed:
        lines.append("Licence policy changed.")
    if diff.withheld_added:
        lines.append(f"Withheld by the gate: {', '.join(u.id for u in diff.withheld_added)}.")
    if diff.withheld_removed:
        lines.append(f"No longer withheld: {', '.join(u.id for u in diff.withheld_removed)}.")
    if not lines:
        lines.append("No change to tables or sources.")
    return tuple(lines)


def changelog_entries(inputs: CardInputs, repo: str | None = None) -> tuple[ChangeEntry, ...]:
    """Newest first: this edition, then each earlier one on main."""
    homes: dict[str, str] = {}  # table -> the repository that holds it, or held it when it was last listed
    for m in (inputs.manifest, *inputs.history):
        for f in m.files:
            homes.setdefault(str(f.table), f.repo)
    return tuple(
        ChangeEntry(
            edition=m.edition,
            data_version=m.data_version,
            date=_day(m),
            held=m.held,
            lines=change_lines(m, repo, homes),
            notes=inputs.notes.get(m.edition),
        )
        for m in (inputs.manifest, *inputs.history)
    )


def render_changelog(entries: Iterable[ChangeEntry], title: str) -> str:
    out = [f"# Changelog: {title}", "", "Generated from the difference between edition manifests; newest first.", ""]
    for e in entries:
        out.append(f"## {e.data_version} · {e.edition} · {e.date}" + (" (held, not current)" if e.held else ""))
        out.append("")
        out += [f"- {line}" for line in e.lines]
        if e.notes:
            out += ["", e.notes.strip()]
        out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------------
# Lineage
# ---------------------------------------------------------------------------------------------------


def _lineage_nodes(inputs: CardInputs, datasets: Mapping[str, DatasetInfo]) -> list[tuple[str, str]]:
    """(letter, label) of the chain: sources, raw layer, harmonised layer, registry."""
    manifest = inputs.manifest
    counts = {layer: 0 for layer in LAYERS}
    registry_tables = derived_tables = 0
    for key in _group(manifest.files):
        urn = Urn.parse(key)
        if dataset_of(urn) == "sources":
            counts[urn.id.split("/")[4]] += 1
        elif dataset_of(urn) == "derived":
            derived_tables += 1
        else:
            registry_tables += 1

    def repo(name: str) -> str:
        info = datasets.get(name)
        return info.repo if info else name

    nodes = [("A", f"{len(manifest.sources)} sources")]
    for letter, layer in (("B", "source"), ("C", "harmonised")):
        if counts[layer]:
            nodes.append((letter, f"{layer}: {counts[layer]} tables, {repo('sources')}"))
    if registry_tables:
        nodes.append(("D", f"registry: {registry_tables} tables, {repo(REGISTRY)}"))
    if derived_tables:
        nodes.append(("E", f"derived: {derived_tables} tables, {repo('derived')}"))
    return nodes


def lineage(inputs: CardInputs, datasets: Mapping[str, DatasetInfo]) -> str:
    """Mermaid flowchart of what the edition holds (card data, for the Worker, which renders it)."""
    nodes = _lineage_nodes(inputs, datasets)
    lines = ["flowchart LR", f'  A["{nodes[0][1]}"]']
    prev = "A"
    for letter, label in nodes[1:]:
        lines.append(f'  {prev} --> {letter}["{label}"]')
        prev = letter
    return "\n".join(lines)


def lineage_svg(inputs: CardInputs, datasets: Mapping[str, DatasetInfo]) -> bytes:
    """The same chain as a static SVG for the Hub README: the Hub shows a Mermaid block as code, not a diagram."""
    nodes = _lineage_nodes(inputs, datasets)
    height, gap, box_w = 64, 36, 190
    total = len(nodes) * box_w + (len(nodes) - 1) * gap
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total + 2}" height="{height + 2}" '
        f'viewBox="0 0 {total + 2} {height + 2}" font-family="sans-serif" font-size="12">',
        '<defs><marker id="a" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        '<path d="M0,0 L8,4 L0,8 z" fill="#64748b"/></marker></defs>',
    ]
    for n, (_, label) in enumerate(nodes):
        x = 1 + n * (box_w + gap)
        head, _, tail = label.partition(", ")
        parts.append(
            f'<rect x="{x}" y="1" width="{box_w}" height="{height}" rx="8" fill="#f8fafc" stroke="#64748b"/>'
            f'<text x="{x + box_w // 2}" y="{height // 2 - 4}" text-anchor="middle" fill="#0f172a">'
            f"{escape(head)}</text>"
            f'<text x="{x + box_w // 2}" y="{height // 2 + 14}" text-anchor="middle" fill="#475569">'
            f"{escape(tail)}</text>"
        )
        if n:
            parts.append(
                f'<line x1="{x - gap + 2}" y1="{height // 2 + 1}" x2="{x - 2}" y2="{height // 2 + 1}" '
                'stroke="#64748b" marker-end="url(#a)"/>'
            )
    parts.append("</svg>")
    return ("\n".join(parts) + "\n").encode()


# ---------------------------------------------------------------------------------------------------
# Card data
# ---------------------------------------------------------------------------------------------------


def _build_facts(manifest: EditionManifest) -> list[Fact]:
    facts = [
        Fact(label="Edition", value=manifest.edition),
        Fact(label="Data version", value=manifest.data_version),
        Fact(label="Built", value=_stamp(manifest)),
        Fact(label="Code", value=manifest.code_version),
        Fact(label="Catalogue", value=manifest.catalogue_version),
        Fact(label="Ontology", value=manifest.ontology_version or "not stated"),
    ]
    facts += [Fact(label=name, value=version) for name, version in sorted(manifest.libraries.items())]
    if manifest.run is not None:
        facts.append(Fact(label="Run", value=str(manifest.run)))
    return facts


def _dataset_card(info: DatasetInfo, inputs: CardInputs, datasets: Mapping[str, DatasetInfo]) -> CardData:
    manifest = inputs.manifest
    tables = _summaries(manifest, info.repo)
    facts = [
        Fact(label="Kind", value=info.kind),
        Fact(label="Rows", value=_n(_rows(manifest, info.repo))),
        Fact(label="Tables", value=str(len(tables))),
        *_build_facts(manifest),
    ]
    return CardData(
        urn=str(to_urn_dataset(info.name)),
        kind="dataset",
        title=info.title,
        summary=info.about,
        facts=tuple(facts),
        edition=manifest.edition,
        data_version=manifest.data_version,
        built_at=_stamp(manifest),
        status="live" if tables else "planned",
        tables=tables,
        changelog=changelog_entries(inputs, info.repo),
        licences=_licence_lines(_infos_in(inputs, info)),
        lineage=lineage(inputs, datasets),
        links=(
            Link(label="Hugging Face", url=f"https://huggingface.co/datasets/{info.repo}"),
            Link(label="minetl", url=page_url(to_urn_dataset(info.name))),
            Link(label="Collection", url=COLLECTION_URL),
        ),
    )


def page_url(urn: Urn) -> str:
    """A page of the minetl site: `/dossier/minetl/<slug>` (IDENTIFIERS section 3). Datasets and runs only, which
    need no country name."""
    page = slug(urn)
    if page is None:
        raise EditionError(f"{urn} has no page")
    return f"{SITE_ORIGIN}{BASE_PATH}/{page}"


def to_urn_dataset(name: str) -> Urn:
    return Urn.parse(f"urn:minetl:dataset:{name}")


def _table_card(key: str, inputs: CardInputs, datasets: Mapping[str, DatasetInfo]) -> CardData:
    manifest = inputs.manifest
    urn = Urn.parse(key)
    files = _group(manifest.files)[key]
    summary = next(t for t in _summaries(manifest) if t.urn == key)
    info = inputs.tables.get(key)
    descriptions = info.column_descriptions if info else {}
    dataset = next((d for d in datasets.values() if d.repo == files[0].repo), None)
    changed = _last_changed(key, manifest, inputs.history)
    facts = [
        Fact(label="Dataset", value=files[0].repo),
        Fact(label="Rows", value=_n(summary.rows)),
        Fact(label="Files", value=str(summary.files)),
        Fact(label="Columns", value=str(summary.columns)),
        Fact(label="Schema version", value=summary.schema_version),
        Fact(label="Folder", value=files[0].path.rpartition("/")[0] + "/"),
        Fact(label="Last changed", value=changed.edition),
        Fact(label="Edition", value=manifest.edition),
    ]
    return CardData(
        urn=key,
        kind="table",
        title=urn.id,
        summary=(info.about if info and info.about else None),
        facts=tuple(facts),
        edition=manifest.edition,
        data_version=manifest.data_version,
        status="live",
        tables=(summary,),
        columns=tuple(
            ColumnSummary(name=c.name, type=c.type, description=descriptions.get(c.name, "")) for c in files[0].columns
        ),
        links=(Link(label="Hugging Face", url=f"https://huggingface.co/datasets/{dataset.repo}"),) if dataset else (),
    )


def _source_card(info: SourceInfo, inputs: CardInputs) -> CardData:
    manifest = inputs.manifest
    status = _source_status(info, inputs)
    changed = _source_changed(info, inputs)
    facts = [
        Fact(label="Publisher", value=info.publisher),
        Fact(label="Jurisdiction", value=info.admin1_name or info.country_name),
        Fact(label="Connector", value=info.kind),
        Fact(label="Licence", value=info.licence or "not stated"),
        Fact(
            label="Licence evidence",
            value="confirmed" if info.licence_evidence == "confirmed" else "inferred, not confirmed",
        ),
        Fact(label="Status", value=status),
        Fact(label="Rows", value=_n(_source_rows(info.source_id, manifest))),
        Fact(label="Last changed", value=changed.edition if changed else "never"),
    ]
    if info.attribution:
        facts.append(Fact(label="Attribution", value=" ".join(info.attribution.split())))
    links = [Link(label="Publisher's page", url=info.url)] if info.url else []
    if info.licence_url:
        links.append(Link(label="Licence", url=info.licence_url))
    return CardData(
        urn=str(to_urn(Kind.SOURCE, info.source_id)),
        kind="source",
        title=info.title,
        summary=f"{info.title}, published by {info.publisher}.",
        facts=tuple(facts),
        edition=changed.edition if changed else None,
        status=status,
        licences=_licence_lines([info]),
        links=tuple(links),
    )


def _edition_card(inputs: CardInputs) -> CardData:
    manifest = inputs.manifest
    return CardData(
        urn=str(manifest.urn),
        kind="edition",
        title=f"Edition {manifest.edition}",
        summary=f"Data version {manifest.data_version}, built {_stamp(manifest)}"
        + (f" (held: {manifest.held_reason or 'no reason given'})" if manifest.held else "."),
        facts=tuple(_build_facts(manifest)),
        edition=manifest.edition,
        data_version=manifest.data_version,
        built_at=_stamp(manifest),
        tables=_summaries(manifest),
        changelog=changelog_entries(inputs)[:1],
    )


def status_manifest(inputs: CardInputs) -> dict[str, Any]:
    """`manifest/status.json`: what the Worker's `parseManifest` reads (apps/minetl/src/lib/manifest.ts)."""
    manifest = inputs.manifest
    sources: list[dict[str, Any]] = []
    for info in sorted(inputs.sources, key=lambda i: i.source_id):
        changed = _source_changed(info, inputs)
        sources.append(
            {
                "id": info.source_id,
                "urn": str(to_urn(Kind.SOURCE, info.source_id)),
                "name": info.title,
                "country": info.country,
                "country_name": info.country_name,
                "admin1": info.admin1,
                "admin1_name": info.admin1_name,
                "publisher": info.publisher,
                "kind": info.kind,
                "licence": info.licence or "not stated",
                "status": _source_status(info, inputs),
                "edition": changed.edition if changed else None,
                "rows": _source_rows(info.source_id, manifest),
                "updated": _day(changed) if changed else None,
            }
        )
    datasets: list[dict[str, Any]] = []
    for d in sorted(inputs.datasets, key=lambda d: d.name):
        present = bool(_summaries(manifest, d.repo))
        datasets.append(
            {
                "repo": d.repo,
                "urn": str(to_urn_dataset(d.name)),
                "kind": d.kind,
                "status": "live" if present else "planned",
                "edition": manifest.edition if present else None,
                "updated": _day(manifest) if present else None,
            }
        )
    return StatusManifest.model_validate(
        {"product": "minetl", "generated_at": _stamp(manifest), "sources": sources, "datasets": datasets}
    ).model_dump(mode="json")


# ---------------------------------------------------------------------------------------------------
# README
# ---------------------------------------------------------------------------------------------------


def _viewer_configs(manifest: EditionManifest, repo: str) -> list[dict[str, Any]]:
    configs: list[dict[str, Any]] = []
    for key, group in _group(manifest.files).items():
        urn = Urn.parse(key)
        if group[0].repo == repo:
            folder = group[0].path.rpartition("/")[0]
            configs.append(
                {"config_name": config_name(urn), "data_files": [{"split": "train", "path": f"{folder}/*.parquet"}]}
            )
    return configs


def badge_files(info: DatasetInfo, manifest: EditionManifest) -> dict[str, bytes]:
    """Shields.io endpoint files (`schemaVersion` 1): the README shows them through `img.shields.io/endpoint`, so the
    Hub serves a badge without us rendering an image. Generated with the edition, so they never go stale."""
    rows = _rows(manifest, info.repo)
    held = manifest.held
    texts = {
        "edition": ("edition", manifest.edition + (" (held)" if held else ""), "orange" if held else "blue"),
        "rows": ("rows", _n(rows), "informational"),
        "version": ("data version", manifest.data_version, "informational"),
    }
    return {
        f"badge/{name}.json": canonical_json({"schemaVersion": 1, "label": label, "message": message, "color": color})
        for name, (label, message, color) in texts.items()
    }


def _badge_line(info: DatasetInfo) -> str:
    def one(name: str) -> str:
        url = f"https://huggingface.co/datasets/{info.repo}/resolve/main/badge/{name}.json"
        return f"![{name}](https://img.shields.io/endpoint?url={quote(url, safe='')})"

    return " ".join(one(n) for n in ("edition", "version", "rows"))


def render_readme(info: DatasetInfo, inputs: CardInputs, datasets: Mapping[str, DatasetInfo]) -> str:
    manifest = inputs.manifest
    tables = _summaries(manifest, info.repo)
    configs = _viewer_configs(manifest, info.repo)
    header = {
        "license": info.hub_licence or "other",
        "pretty_name": info.title,
        "language": ["en"],
        "tags": TAGS,
        "configs": configs,
    }
    entries = changelog_entries(inputs, info.repo)
    latest = entries[0]
    lines = [
        "---",
        yaml.safe_dump(header, sort_keys=False, allow_unicode=True, width=1000).rstrip(),
        "---",
        f"# {info.title}",
        "",
        _badge_line(info),
        "",
        info.about,
        "",
        f"**{_KIND_LINE[info.kind]}** "
        f"Edition `{manifest.edition}` · data version {manifest.data_version} · built {_day(manifest)} · "
        f"{_n(_rows(manifest, info.repo))} rows in {len(tables)} tables"
        + (f" · **held, not current** ({manifest.held_reason or 'no reason given'})" if manifest.held else "")
        + ".",
        "",
        "## Build",
        "",
        "| | |",
        "|---|---|",
        f"| Edition | `{manifest.edition}` · `{manifest.urn}` |",
        f"| Data version | {manifest.data_version} |",
        f"| Built | {_stamp(manifest)} |",
        f"| Code | `{manifest.code_version}` |",
        f"| Catalogue | `{manifest.catalogue_version}` · ontology `{manifest.ontology_version or 'not stated'}` |",
    ]
    if manifest.libraries:
        lines.append("| Libraries | " + " · ".join(f"{k} {v}" for k, v in sorted(manifest.libraries.items())) + " |")
    if manifest.run is not None:
        lines.append(f"| Run | [`{manifest.run}`]({page_url(manifest.run)}) |")
    lines += [
        "",
        "## What changed",
        "",
        f"**{latest.data_version}, {latest.edition}.**",
        "",
        *[f"- {line}" for line in latest.lines],
        "",
        "Full history: [CHANGELOG.md](CHANGELOG.md)",
        "",
        "## How it is made",
        "",
        f"![How the data flows]({LINEAGE_SVG})",
        "",
        "## What is in it",
        "",
        "| Table | Config | Rows | Columns |",
        "|---|---|---|---|",
        *[f"| `{Urn.parse(t.urn).id}` | `{t.config}` | {_n(t.rows)} | {t.columns} |" for t in tables],
        "",
        "## Use it",
        "",
    ]
    if configs:
        first = configs[0]
        folder_glob = first["data_files"][0]["path"]
        lines += [
            "```python",
            "from datasets import load_dataset",
            f'data = load_dataset("{info.repo}", "{first["config_name"]}")',
            "```",
            "```sql",
            f"SELECT count(*) FROM 'hf://datasets/{info.repo}/{folder_glob}';",
            "```",
            "",
            f"Pin a revision, not `main`: the tag `{manifest.edition}` names this edition in every repository.",
            "",
        ]
    lines += [
        "## Licence and attribution",
        "",
        "Each source's terms govern its rows, and every row carries its source id. This is a reading of "
        "published terms, not legal advice.",
        "",
        "| Source | Publisher | Licence | Evidence | Attribution |",
        "|---|---|---|---|---|",
        *[
            f"| `{line.source}` | {line.publisher} | {line.licence} | {line.evidence} | {line.attribution} |"
            for line in _licence_lines(_infos_in(inputs, info))
        ],
        "",
        "## More",
        "",
        f"[The minetl page]({SITE_URL}) · [collection]({COLLECTION_URL})"
        + "".join(
            f" · [{d.repo}](https://huggingface.co/datasets/{d.repo})"
            for d in sorted(datasets.values(), key=lambda d: d.name)
            if d.name != info.name
        ),
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------------------------------


def generate(inputs: CardInputs) -> dict[str, dict[str, bytes]]:
    """Every generated file of the edition, by dataset then repository path. Pure: same inputs, same bytes."""
    datasets = {d.name: d for d in inputs.datasets}
    if REGISTRY not in datasets:
        raise EditionError("the cards need the registry dataset")
    out: dict[str, dict[str, bytes]] = {}
    for name, info in sorted(datasets.items()):
        out[name] = {
            README: render_readme(info, inputs, datasets).encode(),
            CHANGELOG: render_changelog(changelog_entries(inputs, info.repo), info.title).encode(),
            LINEAGE_SVG: lineage_svg(inputs, datasets),
            **badge_files(info, inputs.manifest),
        }
    registry = out[REGISTRY]
    cards = [_dataset_card(d, inputs, datasets) for d in datasets.values()]
    cards += [_table_card(key, inputs, datasets) for key in _group(inputs.manifest.files)]
    cards += [_source_card(i, inputs) for i in inputs.sources]
    cards.append(_edition_card(inputs))
    for card in cards:
        registry[card_path(Urn.parse(card.urn))] = canonical_json(card)
    registry[STATUS] = canonical_json(status_manifest(inputs))
    return out
