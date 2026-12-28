"""The facets dataset's cards: its `README.md`, one card a source and one a facet. Pure text, rendered from the
`catalog_*` tables only, so no count or share is ever typed by hand."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pyarrow as pa
import yaml

from minetl.contracts import Storage, facet_card_path, facet_path, facet_prefix, source_card_path
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.paths import ERRATA
from minetl.contracts.states import StatSubject
from minetl.runner import card_page
from minetl.runner.card_page import WARNING, Column, cell, citation, link, table
from minetl.runner.catalogue import licence_label

INTRO = """\
Records of mines, prospects and mineral occurrences from government registers, expressed through one set of names and
joined into one list of sites. Collected by minetl. The design of these tables is under review, so they may change. The
data as each publisher serves it is in
[drksci/minetl-source](https://huggingface.co/datasets/drksci/minetl-source).
"""

LAYER = "shared-tables"
OF_CATALOGUE = "Catalogue: what minetl says of its sources, tables and connectors"
MADE = "Shared table: made by minetl from the source data. The design of this layer is under review and may change"
SOURCE_REPO = "https://huggingface.co/datasets/drksci/minetl-source"

CATALOG_ABOUT = {
    "catalog_source": "Every source of the catalogue: publisher, licence, attribution, state and health",
    "catalog_resource": "The tables each source's mapping names",
    "catalog_facet": "What each facet is and what builds it",
    "catalog_property": "Every column of every facet",
    "catalog_mapping": "Which column of a source becomes which attribute",
    "catalog_connector": "The connector kinds: what each reads, how it may be stored, and its options",
    "catalog_stat": "Counts measured from the facet files of the same commit",
}

ERRATA_ABOUT = f"""\
## Corrections

`{ERRATA}` is the list of errata: what we say is wrong with one record of a publisher, why, and on what evidence. A run
reads it and never writes it. The publishers' own tables are not changed by it. It is about what a record says, and is
no place for a judgement about access to a site.
"""

CHANGED = "Names, codes and positions have been brought to one form, so these rows are changed from what was published."


class _Catalogue:
    def __init__(self, tables: Mapping[str, pa.Table]) -> None:
        self.sources = sorted(tables["catalog_source"].to_pylist(), key=lambda s: s["id"])
        self.facets = sorted(tables["catalog_facet"].to_pylist(), key=lambda f: (f["id"] != "site", f["id"]))
        self.properties = tables["catalog_property"].to_pylist()
        self.mappings = tables["catalog_mapping"].to_pylist()
        self.stats = tables["catalog_stat"].to_pylist()
        self._counts = {(s["subject"], s["property"], s["source_id"]): s for s in self.stats}

    def fetch(self, source: str) -> dict[str, dict[str, Any]]:
        """What the run history published with these facets says of a source, by measure."""
        return {s["property"]: s for s in self.stats if s["subject"] == StatSubject.FETCH and s["source_id"] == source}

    def total(self, subject: str, *, source: str | None = None) -> int:
        found = self._counts.get((subject, None, source))
        return 0 if found is None else int(found["total_count"])

    def share(self, subject: str, *, of: str, source: str | None = None) -> str:
        found: dict[str, Any] = self._counts.get((subject, of, source)) or {"filled_count": 0, "total_count": 0}
        return card_page.share(found["filled_count"], found["total_count"])


def _history(found: _Catalogue, source: str) -> list[str]:
    """The fetch history, dated: it is as old as the last commit that changed something else."""
    said = found.fetch(source)
    if not said:
        return []

    def value(of: str) -> str:
        return cell(said[of]["value"]) if of in said else "none recorded"

    error = f"{value('error')} ({value('error_on')})" if "error" in said else "none recorded"
    recent, as_of = said["recent"], value("as_of")
    rows = [
        ("Last checked", value("checked")),
        ("Last successful update", value("updated")),
        ("State", value("state")),
        ("Latest error", error),
        (f"Succeeded in the 30 days to {as_of}", f"{recent['filled_count']} of {recent['total_count']}"),
    ]
    return [f"## Fetch history, as of {as_of}", "", "What happened after that date is not shown here.", "",
            *table(("", ""), rows), ""]  # fmt: skip


def _state(source: Mapping[str, Any]) -> list[str]:
    """What `status` says of the source and what the run history measured of it (`catalog_source`)."""

    def at(name: str) -> str:
        return cell(f"{source[name]:%Y-%m-%d %H:%M}Z" if source[name] else None)

    rate = source["success_rate_30d"]
    rows = [
        ("Source state", cell(source["state"])),
        ("Reason", cell(source["state_reason"])),
        ("Checked at", at("last_checked_at")),
        ("Succeeded at", at("last_ok_at")),
        ("Failing since", at("failing_since")),
        ("Error class", cell(source["last_error_class"])),
        ("Error", cell(source["last_error"])),
        ("Success rate, 30 days", "-" if rate is None else f"{rate:.0%}"),
    ]
    return ["## State", "", *table(("", ""), rows), ""]


# what a source's page says when its bytes are not kept
KEPT = {
    Storage.REFERENCE: "By reference: the publisher's listing is kept, not the items",
    Storage.NEVER: "Not stored or published: read from the publisher when asked for",
}


def _licence(source: Mapping[str, Any]) -> str:
    licence = None if source["licence"] == NOT_STATED_LICENCE else source["licence"]
    return link(cell(licence_label(licence)), source["licence_url"])


def _said(row: Mapping[str, Any]) -> list[str]:
    """What the catalogue authored about a source or facet, each as a paragraph."""
    caveats = f"Caveats: {row['caveats']}" if row["caveats"] else None
    return [str(text) for text in (row["summary"], caveats) if text]


def render_readme(repo_id: str, tables: Mapping[str, pa.Table]) -> str:
    found = _Catalogue(tables)
    front = {
        "pretty_name": "minetl facets",
        "license": "other",
        "license_name": "per-source",
        "license_link": f"https://huggingface.co/datasets/{repo_id}#sources-and-licences",
        "tags": [*card_page.TAGS, LAYER],
        "size_categories": [card_page.size_category(sum(found.total(f["id"]) for f in found.facets))],
        "configs": [
            {"config_name": name, "data_files": f"{facet_prefix(name)}*/part-*.parquet"}
            for name in [*(f["id"] for f in found.facets), *CATALOG_ABOUT]
        ]
        + [{"config_name": ERRATA.split("/")[0], "data_files": ERRATA}],
    }
    facets = [
        (f"[`{f['id']}`]({facet_card_path(f['id'])})", f"{found.total(f['id']):,}", "`id`", cell(f["summary"]))
        for f in found.facets
    ]
    sources = [
        (
            f"{link(cell(s['title']), s['url'])}<br>[`{s['id']}`]({source_card_path(s['id'])})",
            cell(s["publisher"]),
            _licence(s),
            cell(s["attribution"]),
        )
        for s in found.sources
        # an entry with no row here has no data to credit
        if any(r["source_id"] == s["id"] and r["subject"] != StatSubject.FETCH for r in found.stats)
    ]
    lines = [
        "---",
        yaml.safe_dump(front, sort_keys=False, width=200).rstrip(),
        "---",
        "",
        "# minetl facets",
        "",
        INTRO,
        WARNING,
        "## Tables",
        "",
        *table(("Table", "Rows", "Key", "What a row is"), facets),
        "",
        "The catalogue is published as tables too:",
        "",
        *table(
            ("Table", "What it holds"),
            [(f"[`{n}`]({facet_card_path(n)})", about) for n, about in CATALOG_ABOUT.items()],
        ),
        "",
        "Every row also has `row_hash`, `source`, `licence`, `origin`, `producer`, `producer_version` and",
        "`input_hash`. In `site`, each attribute has columns that say where its value came from:",
        "`<attribute>__source_id`, `__origin`, `__confidence`, `__statement_id` and `__n_values`.",
        "",
        ERRATA_ABOUT,
        "## Reading it",
        "",
        "```sql",
        f"SELECT id, name, status, lon, lat FROM 'hf://datasets/{repo_id}/{facet_path('site', 'all', 0)}' LIMIT 10;",
        "```",
        "",
        "`manifest.json` lists the files with their SHA-256. A version of this dataset is a commit, so name the commit",
        "to read it as it was.",
        "",
        "## Sources and licences",
        "",
        "A row carries the licence of every source it draws on. Keep each publisher's attribution when you reuse its",
        "data.",
        "",
        CHANGED,
        "",
        *table(("Source", "Publisher", "Licence", "Attribution"), sources),
        "",
        *citation(repo_id, f"dataset:{repo_id}"),
    ]
    return "\n".join(lines) + "\n"


def render_source_card(
    repo_id: str, tables: Mapping[str, pa.Table], source_id: str, *, is_in_source_data: bool = False
) -> str:
    """What the shared tables hold of a source, and the state of every entry of the catalogue. `is_in_source_data`: the
    source dataset holds it, and so has a card of it."""
    found = _Catalogue(tables)
    s = next(s for s in found.sources if s["id"] == source_id)
    records = found.total("record", source=source_id)
    facts = [
        ("Layer", MADE),
        ("Publisher", link(cell(s["publisher"]), s["url"])),
        ("Licence", _licence(s)),
        ("Attribution", card_page.credit(s["attribution"], s["publisher"])),
        ("Covers", cell(", ".join(p for p in (s["region"], s["country"]) if p))),
        ("Refreshed", cell(s["cadence"])),
        *([("Stored", KEPT[s["storage"]])] if s["storage"] in KEPT else []),
    ]
    if is_in_source_data:
        path = f"{SOURCE_REPO}/blob/main/{source_card_path(source_id)}"
        facts.append(("Source data", f"[Its card in the source dataset]({path})"))
    front = card_page.front_matter(
        s["title"],
        LAYER,
        licence=licence_label(None if s["licence"] == NOT_STATED_LICENCE else s["licence"]),
        licence_url=s["licence_url"],
        row_count=None,
        configs=[],
    )
    state = [*_state(s), *_history(found, source_id)]
    cited = citation(repo_id, f"source:{source_id}")
    if not found.total("statement", source=source_id):  # it states no records, or is not in this commit
        return card_page.page(front, s["title"], source_id, _said(s), facts, state, cited)
    facts += [
        ("Records", f"{records:,}"),
        ("Statements", f"{found.total('statement', source=source_id):,}"),
        ("Sites it is in", f"{found.total('site', source=source_id):,}"),
    ]
    stated = [r for r in found.stats if r["subject"] == StatSubject.RECORD and r["source_id"] == source_id]
    filled = [
        (r["property"], f"{r['filled_count']:,}", found.share("record", of=r["property"], source=source_id))
        for r in sorted((r for r in stated if r["property"]), key=lambda r: r["property"])
    ]
    columns = [
        (cell(m["table_name"]), cell(m["column_name"]), cell(m["attribute"]))
        for m in found.mappings
        if m["source_id"] == source_id
    ]
    mapped = ["## Columns mapped", "", *table(("Table", "Column", "Attribute"), columns), "", CHANGED, ""]
    fills = ["## Filled", "", "The share of this source's records that state each attribute.", "",
             *table(("Attribute", "Records", "Filled"), filled), ""]  # fmt: skip
    counts = "SELECT attribute, count(*) AS statements\nFROM {path}\nGROUP BY attribute ORDER BY statements DESC;"
    reading = card_page.reading(repo_id, facet_path("statement", source_id, 0), "statement", sql=counts)
    return card_page.page(front, s["title"], source_id, _said(s), facts, mapped, fills, state, reading, cited)


def _facet_page(
    repo_id: str,
    name: str,
    title: str,
    said: Sequence[str],
    built_by: str,
    row_count: int,
    columns: Sequence[Column],
    sources: Sequence[str] = (),
    *,
    made: str = MADE,
    licence: str = "Each row carries the licence of every source it draws on",
) -> str:
    files = f"{facet_prefix(name)}*/part-*.parquet"
    front = card_page.front_matter(
        title,
        LAYER,
        licence="per-source",
        licence_url=f"https://huggingface.co/datasets/{repo_id}#sources-and-licences",
        row_count=row_count,
        configs=[{"config_name": name, "data_files": files}],
    )
    facts = [
        ("Layer", made),
        ("Rows", f"{row_count:,}"),
        ("Key", "`id`"),
        ("Built by", built_by),
        ("Licence", licence),
    ]
    described = ["## Columns", "", *card_page.columns(columns), ""]
    reading = card_page.reading(repo_id, files, name)
    cited = citation(repo_id, f"dataset:{repo_id}")
    return card_page.page(front, title, name, said, facts, described, sources, reading, cited)


def render_facet_card(repo_id: str, tables: Mapping[str, pa.Table], facet: str) -> str:
    found = _Catalogue(tables)
    f = next(f for f in found.facets if f["id"] == facet)
    columns = [
        Column(p["name"], p["type"], found.share(facet, of=p["name"]), p["summary"], p["unit"])
        for p in found.properties
        if p["facet"] == facet
    ]
    fed = [
        (f"[`{s['id']}`](../sources/{s['id']}.md)", _licence(s), f"{found.total(facet, source=s['id']):,}")
        for s in found.sources
        if found.total(facet, source=s["id"])
    ]
    licences = [
        (cell(licence_label(None if s["value"] == NOT_STATED_LICENCE else s["value"])), f"{s['total_count']:,}")
        for s in found.stats
        if s["subject"] == facet and s["property"] == "licence" and s["value"] is not None
    ]
    sources: list[str] = []
    if fed:
        sources = ["## Sources", "", *table(("Source", "Licence", "Rows from it"), fed), ""]
    elif licences:
        sources = ["## Sources", "", "The rows name no one source. The licences they carry:", ""]
        sources += [*table(("Licence", "Rows"), licences), ""]
    built_by = f"`{f['built_by']}` version {f['built_by_version']}"
    return _facet_page(repo_id, facet, f["title"] or facet, _said(f), built_by, found.total(facet), columns, sources)


def render_catalog_card(repo_id: str, name: str, rows: pa.Table) -> str:
    """The card of a table of the catalogue, whose columns are measured from the table itself."""
    columns = [
        Column(c, str(rows.schema.field(c).type), card_page.share(rows.num_rows - rows[c].null_count, rows.num_rows))
        for c in rows.column_names
    ]
    title = f"Catalogue: {name.removeprefix('catalog_')}"
    built_by = "minetl, from its catalogue and what it measured"
    licence = "A row about one source carries that source's licence; the others state none"
    return _facet_page(
        repo_id,
        name,
        title,
        [CATALOG_ABOUT[name]],
        built_by,
        rows.num_rows,
        columns,
        made=OF_CATALOGUE,
        licence=licence,
    )
