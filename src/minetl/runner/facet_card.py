"""The facets dataset's card. Text from what is published: every count and share is measured from the files."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import pyarrow.parquet as pq
import yaml

from minetl.contracts import COMMON_COLUMNS, facet_path, facet_prefix
from minetl.core.sourceinfo import SourceInfo
from minetl.producers.spec import Output
from minetl.runner.run import ALL

ABOUT = {
    "site": "One row is one mine, prospect or occurrence, with the best-ranked value of each attribute",
    "statement": "One row is one value a source states about a site, with the record and column it came from",
    "site_member": "Which source records make up each site, and why they were joined",
    "site_conflict": "Attributes on which the sources of a site disagree, with every value",
    "site_alias": "Other ids that lead to a site: source records and retired site ids",
}

INTRO = """\
Records of mines, prospects and mineral occurrences from government registers, expressed through one set of names and
joined into one list of sites. Collected by minetl. The data as each publisher serves it is in
[drksci/minetl-source](https://huggingface.co/datasets/drksci/minetl-source).

**A record here is not a statement that a site is safe, open or enterable.** Records can be old, incomplete or wrong
about position. Old workings are dangerous, and access to land is a matter for its owner and the law.
"""


def _cell(text: str | None) -> str:
    return " ".join((text or "-").split()).replace("|", "\\|")


def _link(text: str, url: str | None) -> str:
    return f"[{text}]({url})" if url and url.startswith(("http://", "https://")) else text


def _filled(path: Path) -> list[tuple[str, str, str]]:
    """Each column of a file but the common ones: name, type and the share of rows that have a value."""
    footer: Any = cast("Any", pq).read_metadata(path)
    schema: Any = cast("Any", pq).read_schema(path)
    table: Any = cast("Any", pq).read_table(path)
    out: list[tuple[str, str, str]] = []
    for name in cast("list[str]", schema.names):
        if name in COMMON_COLUMNS[1:] or "__" in name:
            continue
        share = 1 - table[name].null_count / footer.num_rows if footer.num_rows else 0
        out.append((name, str(schema.field(name).type), f"{share:.0%}"))
    return out


def render(
    repo_id: str, edition: str, outputs: Sequence[Output], files: Mapping[str, Path], sources: Sequence[SourceInfo]
) -> str:
    front = {
        "pretty_name": "minetl facets",
        "license": "other",
        "license_name": "per-source",
        "license_link": f"https://huggingface.co/datasets/{repo_id}#sources-and-licences",
        "tags": ["mining", "geology", "geospatial", "open-government-data"],
        "configs": [
            {"config_name": o.name, "data_files": f"{facet_prefix(o.name, o.version)}*/part-*.parquet"}
            for o in sorted(outputs, key=lambda o: o.name != "site")
        ],
    }
    lines = [
        "---",
        yaml.safe_dump(front, sort_keys=False, width=200).rstrip(),
        "---",
        "",
        "# minetl facets",
        "",
        INTRO,
        f"## Tables in edition {edition}",
        "",
        "| Table | Rows | Key | What a row is |",
        "|---|---|---|---|",
    ]
    for o in sorted(outputs, key=lambda o: o.name != "site"):
        prefix = facet_prefix(o.name, o.version)
        rows = sum(
            int(cast("Any", pq).read_metadata(p).num_rows) for path, p in files.items() if path.startswith(prefix)
        )
        lines.append(f"| `{o.name}` | {rows:,} | `id` | {ABOUT[o.name]} |")
    site = next(o for o in outputs if o.name == "site")
    path = facet_path(site.name, site.version, ALL, 0)
    lines += [
        "",
        "Every row also has `row_hash`, `source`, `licence`, `origin`, `producer`, `producer_version`, `input_hash`",
        "and `row_status`. In `site`, each attribute has columns that say where its value came from:",
        "`<attribute>__source_id`, `__origin`, `__confidence`, `__statement_id` and `__n_values`.",
        "",
        "## Reading it",
        "",
        "```sql",
        f"SELECT id, name, status, lon, lat FROM 'hf://datasets/{repo_id}/{path}' LIMIT 10;",
        "```",
        "",
        "`current.json` names the current edition, and `editions/<edition>.json` lists its files with their SHA-256.",
        "An edition is one commit, so name the commit to read it as it was.",
        "",
        "## Columns of `site`",
        "",
        "| Column | Type | Filled |",
        "|---|---|---|",
        *(f"| `{name}` | {kind} | {share} |" for name, kind, share in _filled(files[path])),
        "",
        "## Sources and licences",
        "",
        "A row carries the licence of every source it draws on. Keep each publisher's attribution when you reuse its",
        "data.",
        "",
        "Names, codes and positions have been brought to one form, so these rows are changed from what was published.",
        "",
        "| Source | Publisher | Licence | Attribution |",
        "|---|---|---|---|",
    ]
    for s in sorted(sources, key=lambda s: s.source_id):
        cells = [
            f"{_link(_cell(s.title), s.url)}<br>`{s.source_id}`",
            _cell(s.publisher),
            _link(_cell(s.licence), s.licence_url),
            _cell(s.attribution),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return "\n".join(lines) + "\n"
