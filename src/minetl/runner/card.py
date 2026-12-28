"""The source dataset's cards: its `README.md` and one card a source. Pure text: the same sources and paths always
give the same cards."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import yaml

from minetl.contracts import raw_prefix, source_card_path, table_resource, tables_prefix
from minetl.contracts.paths import SNAPSHOTS, TABLES
from minetl.contracts.states import KeyFrom
from minetl.runner import card_page
from minetl.runner.catalogue import licence_label, names_licence

LAYER = "source-data"
FACETS_REPO = "https://huggingface.co/datasets/drksci/minetl-facets"

INTRO = """\
Open government data about mines and mining, kept as each publisher serves it, with the tables decoded from it in
the publisher's own columns. It is collected by minetl. Nothing here is
harmonised or corrected. Each source has its own licence, listed below; keep the publisher's attribution when you
reuse its data.
"""

LAYOUT = """\
| Path | Holds |
|---|---|
| `raw/<source>/` | what the publisher served: large bodies as files, small ones packed in Parquet (`body` column) |
| `tables/<source>/<resource>/` | the decoded tables, in the publisher's columns, geometry as WKB |
| `snapshots/<source>/<snapshot_id>.json` | the record of one fetch: each unit's SHA-256, size and place |
| `cards/sources/<source>.md` | the card of each source: its tables, their columns and how full each is |
"""


@dataclass(frozen=True)
class Table:
    """One decoded table, as the footers of its files describe it."""

    resource: str
    row_count: int
    file_count: int
    columns: tuple[card_page.Column, ...]
    ours: tuple[card_page.Column, ...] = ()  # the columns minetl added
    key_from: str = ""  # `KeyFrom`; empty: decoded before tables said it
    key_column: str = ""
    crs: str = ""  # empty: not known
    has_geometry: bool = False

    @property
    def said(self) -> list[str]:
        """How to tell one row from another, and where its shapes are."""
        out: list[str] = []
        if self.key_from == KeyFrom.STATED:
            out.append(f"Key: `{card_page.cell(self.key_column)}`, stated by the publisher's service.")
        elif self.key_from == KeyFrom.FOUND:
            out.append(
                f"Key: `{card_page.cell(self.key_column)}`. The publisher does not state one; minetl found this column "
                "filled and distinct on every row."
            )
        elif self.key_from == KeyFrom.NONE:
            out.append("Key: none is known.")
        if self.key_from and self.has_geometry:
            out.append(f"CRS: `{self.crs}`." if self.crs else "CRS: not known.")
        return out


@dataclass(frozen=True)
class Source:
    source_id: str
    title: str
    publisher: str
    licence: str | None
    licence_url: str | None
    attribution: str | None
    url: str | None
    fetched_on: str
    row_count: int | None  # None: not measured, or no tables published
    byte_count: int
    state: str
    is_delta: bool = False  # a collection: its tables are in parts, one a batch of files
    covers: str = ""
    kind: str = ""
    summary: str | None = None
    caveats: str | None = None
    tables: tuple[Table, ...] = ()  # none: not measured, or no tables published
    is_record_only: bool = False  # the publisher's terms rule out passing the data on
    has_raw: bool = False  # what the dataset holds of it, whether or not it was measured
    has_tables: bool = False

    @property
    def absence(self) -> str:
        """Why no table is described, and where what is published of it is."""
        held = f"What is published of it is under {'`' + raw_prefix(self.source_id) + '` and ' if self.has_raw else ''}"
        held += f"`{SNAPSHOTS}{self.source_id}/`."
        tables = f"`{tables_prefix(self.source_id)}`"
        if self.is_record_only:
            said = (
                "The publisher's terms rule out passing the data on, so only the record of each fetch is published now."
            )
            return f"{said} Tables published before that are under {tables}." if self.has_tables else f"{said} {held}"
        if self.has_tables:
            return f"Its tables are under {tables}. They are not measured here."
        return f"No table is published of it. {held}"


PARTS = (
    "`{source}`: a file that changed is in more than one table part; for each `file_id`, take the rows of the "
    "highest-numbered part that holds it."
)


VERSIONS = """\
A version of this dataset is a commit. `raw/` and `snapshots/` only ever gain files; a table is replaced at its
own path, so name the commit to read it as it was:

```python
load_dataset("{repo}", "<config>", revision="<sha>")
hf_hub_download("{repo}", "<path>", repo_type="dataset", revision="<sha>")
```

A single file: `https://huggingface.co/datasets/{repo}/resolve/<sha>/<path>`

The message of the commit that added a snapshot holds its `snapshot_id`: search the
[commit list](https://huggingface.co/datasets/{repo}/commits/main) for it.
"""


def configs(paths: Sequence[str]) -> list[dict[str, str]]:
    """One named table for each published table, so that the viewer shows it and `load_dataset` finds it."""
    tables = [p for p in paths if p.split("/")[0] == TABLES and p.endswith(".parquet")]
    found = {(p.split("/")[1], table_resource(p)) for p in tables}
    return [
        {"config_name": f"{source}.{resource}", "data_files": f"{tables_prefix(source)}{resource}/part-*.parquet"}
        for source, resource in sorted(found)
    ]


def _licence(s: Source) -> str:
    return card_page.link(card_page.cell(licence_label(s.licence)), s.licence_url if names_licence(s.licence) else None)


def render_source(repo_id: str, s: Source) -> str:
    """The card of one source: what its publisher serves, table by table, in the publisher's own columns."""
    config = [f"{s.source_id}.{t.resource}" for t in s.tables]
    files = [f"{tables_prefix(s.source_id)}{t.resource}/part-*.parquet" for t in s.tables]
    front = card_page.front_matter(
        s.title,
        LAYER,
        licence=licence_label(s.licence),
        licence_url=s.licence_url if names_licence(s.licence) else None,
        row_count=s.row_count,
        configs=[{"config_name": c, "data_files": f} for c, f in zip(config, files, strict=True)],
    )
    facts = [
        ("Layer", "Source data: as the publisher serves it, not corrected or harmonised"),
        ("Publisher", card_page.link(card_page.cell(s.publisher), s.url)),
        ("Licence", _licence(s)),
        ("Attribution", card_page.credit(s.attribution, s.publisher)),
        ("Covers", card_page.cell(s.covers)),
        ("Read by", card_page.cell(f"`{s.kind}`" if s.kind else None)),
        ("Last fetched", s.fetched_on),
        ("Tables", str(len(s.tables)) if s.tables else "-"),
        ("Rows", "-" if s.row_count is None else f"{s.row_count:,}"),
        ("Bytes as served", f"{s.byte_count:,}"),
        ("State", card_page.cell(s.state)),
        ("Shared tables", f"What minetl makes from its sources is in [drksci/minetl-facets]({FACETS_REPO})"),
    ]
    said = [text for text in (s.summary, f"Caveats: {s.caveats}" if s.caveats else None) if text]
    if s.is_delta and s.tables:
        said.append(PARTS.format(source=s.source_id))
    if not s.tables:
        said.append(s.absence)
    columns: list[str] = []
    if s.tables:
        columns = [
            "## Columns",
            "",
            "In the publisher's own names, beside those that reading adds, such as `geometry_wkb`. `Filled` is the",
            "share of the rows that hold a value, an empty text included.",
            "",
        ]
        for t in s.tables:
            parts = "1 file" if t.file_count == 1 else f"{t.file_count:,} files"
            columns += [f"### `{t.resource}`", "", f"{t.row_count:,} rows in {parts}.", "",
                        *(line for said in t.said for line in (said, "")),
                        *card_page.columns(t.columns), ""]  # fmt: skip
            if t.ours:
                columns += ["Added by minetl:", "", *card_page.columns(t.ours), ""]
    reading = card_page.reading(repo_id, files[0], config[0]) if s.tables else []
    cited = card_page.citation(repo_id, f"source:{s.source_id}")
    return card_page.page(front, s.title, s.source_id, said, facts, columns, reading, cited)


def render(repo_id: str, sources: Sequence[Source], paths: Sequence[str]) -> str:
    front: dict[str, object] = {
        "pretty_name": "minetl source data",
        "license": "other",
        "license_name": "per-source",
        "license_link": f"https://huggingface.co/datasets/{repo_id}#sources",
        "tags": [*card_page.TAGS, LAYER],
        "size_categories": [card_page.size_category(sum(s.row_count or 0 for s in sources))],
    }
    if found := configs(paths):
        front["configs"] = found
    lines = [
        "---",
        yaml.safe_dump(front, sort_keys=False, width=200).rstrip(),
        "---",
        "",
        "# minetl source data",
        "",
        INTRO,
        card_page.WARNING,
        "## Layout",
        "",
        LAYOUT,
        "## Loading a table at a given commit",
        "",
        VERSIONS.format(repo=repo_id),
        *card_page.citation(repo_id, f"dataset:{repo_id}"),
        "",
        "A source in it is cited as `urn:minetl:source:<source>@<commit>`.",
        "",
        "## Sources",
        "",
        "Each source has a card, which lists its tables, their columns and how full each is. Rows are those of the",
        "published tables; bytes are those of the last fetch as served. `record only` says why no more than the",
        "record of a fetch is published now.",
        "",
        "| Source | Publisher | Licence | Attribution | Last fetched | Rows | Bytes | State |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in sorted(sources, key=lambda s: s.source_id):
        cells = [
            f"[{card_page.cell(s.title)}]({source_card_path(s.source_id)})<br>`{s.source_id}`",
            card_page.link(card_page.cell(s.publisher), s.url),
            _licence(s),
            card_page.cell(s.attribution),
            s.fetched_on,
            "-" if s.row_count is None else str(s.row_count),
            str(s.byte_count),
            card_page.cell(s.state),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    for s in sorted(sources, key=lambda s: s.source_id):
        if s.is_delta and s.row_count is not None:
            lines += ["", PARTS.format(source=s.source_id)]
    return "\n".join(lines) + "\n"
