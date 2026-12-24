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
from minetl.runner.catalogue import licence_label

INTRO = """\
Records of mines, prospects and mineral occurrences from government registers, expressed through one set of names and
joined into one list of sites. Collected by minetl. The data as each publisher serves it is in
[drksci/minetl-source](https://huggingface.co/datasets/drksci/minetl-source).
"""

WARNING = """\
**A record here is not a statement that a site is safe, open or enterable.** Records can be old, incomplete or wrong
about position. Old workings are dangerous, and access to land is a matter for its owner and the law.
"""

CATALOG_ABOUT = {
    "catalog_source": "Every source of the catalogue: publisher, licence, attribution, state and health",
    "catalog_resource": "The tables each source's mapping names",
    "catalog_facet": "What each facet is and what builds it",
    "catalog_property": "Every column of every facet",
    "catalog_mapping": "Which column of a source becomes which attribute",
    "catalog_connector": "The connector kinds: what each reads, whether it is fetched and tested, and its options",
    "catalog_stat": "Counts measured from the facet files of the same commit",
}

ERRATA_ABOUT = f"""\
## Corrections

`{ERRATA}` is the list of errata: what we say is wrong with one record of a publisher, why, and on what evidence. A run
reads it and never writes it. The publishers' own tables are not changed by it. It is about what a record says, and is
no place for a judgement about access to a site.
"""

CITE = "`<commit>` is the commit of this dataset that you read; they are listed in its [commit history]({url})."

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
        found: dict[str, Any] | None = self._counts.get((subject, of, source))
        if found is None or not found["total_count"]:
            return "0%"
        return f"{found['filled_count'] / found['total_count']:.0%}"


def _cell(text: object) -> str:
    return " ".join(str(text or "-").split()).replace("|", "\\|")


def _link(text: str, url: str | None) -> str:
    return f"[{text}]({url})" if url and url.startswith(("http://", "https://")) else text


def _row(cells: Sequence[str]) -> str:
    return f"| {' | '.join(cells)} |"


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return [_row(head), "|---" * len(head) + "|", *(_row(r) for r in rows)]


def _query(sql: str) -> list[str]:
    return ["## Query (DuckDB)", "", "```sql", sql, "```"]


def _citation(repo_id: str, what: str) -> list[str]:
    """A card cannot name the commit it is part of, so it says where the reader finds it."""
    url = f"https://huggingface.co/datasets/{repo_id}/commits/main"
    return ["## Citation", "", f"`urn:minetl:{what}@<commit>`", "", CITE.format(url=url)]


def _history(found: _Catalogue, source: str) -> list[str]:
    """The fetch history, dated: it is as old as the last commit that changed something else."""
    said = found.fetch(source)
    if not said:
        return []

    def value(of: str) -> str:
        return _cell(said[of]["value"]) if of in said else "none recorded"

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
            *_table(("", ""), rows), ""]  # fmt: skip


def _state(source: Mapping[str, Any]) -> list[str]:
    """What `status` says of the source and what the run history measured of it (`catalog_source`)."""

    def at(name: str) -> str:
        return _cell(f"{source[name]:%Y-%m-%d %H:%M}Z" if source[name] else None)

    rate = source["success_rate_30d"]
    rows = [
        ("Source state", _cell(source["state"])),
        ("Reason", _cell(source["state_reason"])),
        ("Checked at", at("last_checked_at")),
        ("Succeeded at", at("last_ok_at")),
        ("Failing since", at("failing_since")),
        ("Error class", _cell(source["last_error_class"])),
        ("Error", _cell(source["last_error"])),
        ("Success rate, 30 days", "-" if rate is None else f"{rate:.0%}"),
    ]
    return ["## State", "", *_table(("", ""), rows), ""]


# what a source's page says when its bytes are not kept
KEPT = {
    Storage.REFERENCE: "By reference: the publisher's listing is kept, not the items",
    Storage.NEVER: "Not stored or published: read from the publisher when asked for",
}


def _licence(source: Mapping[str, Any]) -> str:
    licence = None if source["licence"] == NOT_STATED_LICENCE else source["licence"]
    return _link(_cell(licence_label(licence)), source["licence_url"])


def _said(row: Mapping[str, Any]) -> list[str]:
    """What the catalogue authored about a source or facet, each as a paragraph."""
    caveats = f"Caveats: {row['caveats']}" if row["caveats"] else None
    return [line for text in (row["summary"], caveats) if text for line in (str(text), "")]


def render_readme(repo_id: str, tables: Mapping[str, pa.Table]) -> str:
    found = _Catalogue(tables)
    front = {
        "pretty_name": "minetl facets",
        "license": "other",
        "license_name": "per-source",
        "license_link": f"https://huggingface.co/datasets/{repo_id}#sources-and-licences",
        "tags": ["mining", "geology", "geospatial", "open-government-data"],
        "configs": [
            {"config_name": name, "data_files": f"{facet_prefix(name)}*/part-*.parquet"}
            for name in [*(f["id"] for f in found.facets), *CATALOG_ABOUT]
        ]
        + [{"config_name": ERRATA.split("/")[0], "data_files": ERRATA}],
    }
    facets = [
        (f"[`{f['id']}`]({facet_card_path(f['id'])})", f"{found.total(f['id']):,}", "`id`", _cell(f["summary"]))
        for f in found.facets
    ]
    sources = [
        (
            f"{_link(_cell(s['title']), s['url'])}<br>[`{s['id']}`]({source_card_path(s['id'])})",
            _cell(s["publisher"]),
            _licence(s),
            _cell(s["attribution"]),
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
        *_table(("Table", "Rows", "Key", "What a row is"), facets),
        "",
        "The catalogue is published as tables too:",
        "",
        *_table(("Table", "What it holds"), [(f"`{n}`", about) for n, about in CATALOG_ABOUT.items()]),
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
        *_table(("Source", "Publisher", "Licence", "Attribution"), sources),
        "",
        *_citation(repo_id, f"dataset:{repo_id}"),
    ]
    return "\n".join(lines) + "\n"


def render_source_card(repo_id: str, tables: Mapping[str, pa.Table], source_id: str) -> str:
    found = _Catalogue(tables)
    s = next(s for s in found.sources if s["id"] == source_id)
    stated = sorted(
        (
            r
            for r in found.stats
            if r["subject"] == StatSubject.RECORD and r["source_id"] == source_id and r["property"]
        ),
        key=lambda r: r["property"],
    )
    facts = [
        ("Publisher", _link(_cell(s["publisher"]), s["url"])),
        ("Licence", _licence(s)),
        ("Attribution", _cell(s["attribution"])),
        ("Covers", _cell(", ".join(p for p in (s["region"], s["country"]) if p))),
        ("Refreshed", _cell(s["cadence"])),
        *([("Stored", KEPT[s["storage"]])] if s["storage"] in KEPT else []),
    ]
    head = [f"# {_cell(s['title'])}", "", f"`{source_id}`", "", *_said(s), WARNING]
    if not found.total("statement", source=source_id):  # a source of documents or files: it states no records
        lines = [*head, *_table(("", ""), facts), "", *_state(s), *_history(found, source_id)]
        return "\n".join([*lines, *_citation(repo_id, f"source:{source_id}")]) + "\n"
    facts += [
        ("Records", f"{found.total('record', source=source_id):,}"),
        ("Statements", f"{found.total('statement', source=source_id):,}"),
        ("Sites it is in", f"{found.total('site', source=source_id):,}"),
    ]
    columns = [
        (_cell(m["table_name"]), _cell(m["column_name"]), _cell(m["attribute"]))
        for m in found.mappings
        if m["source_id"] == source_id
    ]
    filled = [
        (r["property"], f"{r['filled_count']:,}", found.share("record", of=r["property"], source=source_id))
        for r in stated
    ]
    lines = [
        *head,
        *_table(("", ""), facts),
        "",
        *_state(s),
        *_history(found, source_id),
        "## Columns mapped",
        "",
        *_table(("Table", "Column", "Attribute"), columns),
        "",
        "## Filled",
        "",
        "The share of this source's records that state each attribute.",
        "",
        *_table(("Attribute", "Records", "Filled"), filled),
        "",
        *_query(
            "SELECT attribute, count(*) AS statements\n"
            f"FROM 'hf://datasets/{repo_id}/{facet_path('statement', source_id, 0)}'\n"
            "GROUP BY attribute ORDER BY statements DESC;"
        ),
        "",
        CHANGED,
        "",
        *_citation(repo_id, f"source:{source_id}"),
    ]
    return "\n".join(lines) + "\n"


def render_facet_card(repo_id: str, tables: Mapping[str, pa.Table], facet: str) -> str:
    found = _Catalogue(tables)
    f = next(f for f in found.facets if f["id"] == facet)
    properties = [
        (f"`{p['name']}`", p["type"], _cell(p["unit"]), _cell(p["summary"]), found.share(facet, of=p["name"]))
        for p in found.properties
        if p["facet"] == facet
    ]
    fed = [
        (f"[`{s['id']}`](../sources/{s['id']}.md)", _licence(s), f"{found.total(facet, source=s['id']):,}")
        for s in found.sources
        if found.total(facet, source=s["id"])
    ]
    lines = [
        f"# {_cell(f['title'] or facet)}",
        "",
        f"`{facet}`",
        "",
        *_said(f),
        WARNING,
        f"Rows: {found.total(facet):,}. Key: `id`. Built by `{f['built_by']}` version {f['built_by_version']}.",
        "",
        "## Properties",
        "",
        *_table(("Column", "Type", "Unit", "Meaning", "Filled"), properties),
        "",
    ]
    licences = [
        (_cell(licence_label(None if s["value"] == NOT_STATED_LICENCE else s["value"])), f"{s['total_count']:,}")
        for s in found.stats
        if s["subject"] == facet and s["property"] == "licence" and s["value"] is not None
    ]
    if fed:
        lines += ["## Sources", "", *_table(("Source", "Licence", "Rows from it"), fed), ""]
    elif licences:
        lines += ["## Sources", "", "The rows name no one source. The licences they carry:", ""]
        lines += [*_table(("Licence", "Rows"), licences), ""]
    lines += _query(f"SELECT * FROM 'hf://datasets/{repo_id}/{facet_prefix(facet)}*/part-*.parquet' LIMIT 10;")
    return "\n".join(lines) + "\n"
