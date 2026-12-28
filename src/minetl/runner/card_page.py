"""The one layout of every card, in both datasets. Pure text: the same facts always give the same card.

A page is, in this order: front matter in Hugging Face's dataset card names, the title, the id, what the data is, the
warning, `At a glance`, `Columns`, what is particular to the layer, `Reading it` and `Citation`. A card leaves out a
part it has nothing to say in, and never moves one."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import yaml

WARNING = """\
**A record here is not a statement that a site is safe, open or enterable.** Records can be old, incomplete or wrong
about position. Old workings are dangerous, and access to land is a matter for its owner and the law.
"""

TAGS = ("mining", "geology", "geospatial", "open-government-data")
SIZES = ("n<1K", "1K<n<10K", "10K<n<100K", "100K<n<1M", "1M<n<10M", "10M<n<100M", "100M<n<1B", "1B<n<10B")


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    filled: str  # the share of the rows that have a value; `-` when it was not measured
    meaning: str | None = None
    unit: str | None = None
    label: str | None = None  # the publisher's own words for it


def cell(text: object) -> str:
    return " ".join(str(text or "-").split()).replace("|", "\\|")


def credit(attribution: str | None, publisher: str) -> str:
    """The publisher's own words where the catalogue has them; else whom to name, which we do not put in their mouth."""
    return cell(attribution) if attribution else f"No wording is recorded: name the publisher, {cell(publisher)}"


def link(text: str, url: str | None) -> str:
    return f"[{text}]({url})" if url and url.startswith(("http://", "https://")) else text


def table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return [f"| {' | '.join(head)} |", "|---" * len(head) + "|", *(f"| {' | '.join(r)} |" for r in rows)]


def share(filled: int, total: int) -> str:
    """A share is 0% or 100% only when it is so: the few in between are said to be there."""
    if 0 < filled < total and (rounded := round(100 * filled / total)) in (0, 100):
        return ">99%" if rounded else "<1%"
    return f"{filled / total:.0%}" if total else "0%"


def columns(found: Sequence[Column]) -> list[str]:
    """The columns of one table. A publisher's own columns have no unit or meaning of ours, so neither is shown."""
    if any(c.label for c in found):
        labelled = [(f"`{cell(c.name)}`", cell(c.type), cell(c.label), c.filled) for c in found]
        return table(("Column", "Type", "Publisher's label", "Filled"), labelled)
    if not any(c.meaning or c.unit for c in found):
        return table(("Column", "Type", "Filled"), [(f"`{cell(c.name)}`", cell(c.type), c.filled) for c in found])
    rows = [(f"`{cell(c.name)}`", cell(c.type), cell(c.unit), cell(c.meaning), c.filled) for c in found]
    return table(("Column", "Type", "Unit", "Meaning", "Filled"), rows)


def size_category(rows: int) -> str:
    return next((name for n, name in enumerate(SIZES) if rows < 1000 * 10**n), "n>1T")


def front_matter(
    title: str,
    layer: str,
    *,
    licence: str,
    licence_url: str | None,
    row_count: int | None,
    configs: Sequence[Mapping[str, str]],
) -> list[str]:
    """In the names of Hugging Face's dataset card specification, so that a tool that reads one card reads them all."""
    said: dict[str, object] = {"pretty_name": title, "license": "other", "license_name": licence}
    if licence_url:
        said["license_link"] = licence_url
    said["tags"] = [*TAGS, layer]
    if row_count is not None:
        said["size_categories"] = [size_category(row_count)]
    if configs:
        said["configs"] = [dict(c) for c in configs]
    return ["---", yaml.safe_dump(said, sort_keys=False, width=200, allow_unicode=True).rstrip(), "---", ""]


def reading(repo_id: str, path: str, config: str, *, sql: str | None = None) -> list[str]:
    """One query and one call, both runnable as they stand. `sql` has `{path}` where the files go."""
    return [
        "## Reading it",
        "",
        "```sql",
        (sql or "SELECT * FROM {path} LIMIT 10;").format(path=f"'hf://datasets/{repo_id}/{path}'"),
        "```",
        "",
        "```python",
        "from datasets import load_dataset",
        "",
        f'load_dataset("{repo_id}", "{config}")',
        "```",
        "",
    ]


def citation(repo_id: str, what: str) -> list[str]:
    """A card cannot name the commit it is part of, so it says where the reader finds it."""
    return [
        "## Citation",
        "",
        f"`urn:minetl:{what}@<commit>`",
        "",
        "`<commit>` is the commit of this dataset that you read; they are listed in its "
        f"[commit history](https://huggingface.co/datasets/{repo_id}/commits/main).",
    ]


def page(
    front: Sequence[str],
    title: str,
    name: str,
    said: Sequence[str],
    facts: Sequence[tuple[str, str]],
    *parts: Sequence[str],
) -> str:
    """`said` is paragraphs; each of `parts` is a part of the page, already in lines."""
    lines = [*front, f"# {cell(title)}", "", f"`{name}`", ""]
    for text in said:
        lines += [text, ""]
    lines += [WARNING, "## At a glance", "", *table(("", ""), facts), ""]
    for part in parts:
        lines += part
    return "\n".join(lines).rstrip() + "\n"
