"""The source dataset's card. Pure text: the same sources and paths always give the same card."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import yaml

from minetl.contracts import table_resource, tables_prefix

MAX_CONFIGS = 20  # the viewer shows a few tables; a list of hundreds would help nobody

INTRO = """\
Open government data about mines and mining, kept as each publisher serves it, with the tables decoded from it in
the publisher's own columns. It is collected by minetl. Nothing here is
harmonised or corrected. Each source has its own licence, listed below; keep the publisher's attribution when you
reuse its data.

**Historic mine data is not a statement that a site is safe, open or enterable.** Records can be old, incomplete or
wrong about position. Old workings are dangerous, and access to land is a matter for its owner and the law.
"""

LAYOUT = """\
| Path | Holds |
|---|---|
| `raw/<source>/` | what the publisher served: large bodies as files, small ones packed in Parquet (`body` column) |
| `tables/<source>/<resource>/v<N>/` | the decoded tables, in the publisher's columns, geometry as WKB |
| `snapshots/<source>/<snapshot_id>.json` | the record of one fetch: each unit's SHA-256, size and place |
"""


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


def _cell(text: str | None) -> str:
    return " ".join((text or "-").split()).replace("|", "\\|")


def _link(text: str, url: str | None) -> str:
    return f"[{text}]({url})" if url and url.startswith(("http://", "https://")) else text


def configs(paths: Sequence[str]) -> list[dict[str, str]]:
    """One viewer config per published table resource (its newest version), at most `MAX_CONFIGS`."""
    newest: dict[tuple[str, str], int] = {}
    for path in paths:
        parts = path.split("/")
        if parts[0] == "tables" and path.endswith(".parquet"):
            key = (parts[1], table_resource(path))
            newest[key] = max(newest.get(key, 0), int(parts[3].removeprefix("v")))
    return [
        {"config_name": f"{source}.{resource}", "data_files": f"{tables_prefix(source)}{resource}/v{v}/part-*.parquet"}
        for (source, resource), v in sorted(newest.items())[:MAX_CONFIGS]
    ]


def render(repo_id: str, sources: Sequence[Source], paths: Sequence[str]) -> str:
    front: dict[str, object] = {
        "pretty_name": "minetl source data",
        "license": "other",
        "license_name": "per-source",
        "license_link": f"https://huggingface.co/datasets/{repo_id}#sources",
        "tags": ["mining", "geology", "geospatial", "open-government-data"],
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
        "## Layout",
        "",
        LAYOUT,
        "## Loading a table at a given commit",
        "",
        VERSIONS.format(repo=repo_id),
        "## Sources",
        "",
        "Rows are those of the published tables; bytes are those of the last fetch as served. `record only` means",
        "the licence does not clearly allow republication: only the record of the fetch is here.",
        "",
        "| Source | Publisher | Licence | Attribution | Last fetched | Rows | Bytes | State |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in sorted(sources, key=lambda s: s.source_id):
        cells = [
            f"{_link(_cell(s.title), s.url)}<br>`{s.source_id}`",
            _cell(s.publisher),
            _link(_cell(s.licence), s.licence_url),
            _cell(s.attribution),
            s.fetched_on,
            "-" if s.row_count is None else str(s.row_count),
            str(s.byte_count),
            _cell(s.state),
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return "\n".join(lines) + "\n"
