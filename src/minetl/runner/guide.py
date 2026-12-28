"""The parts of `docs/guide` that the code and the catalogue already know, written between marks in its pages.

`python -m minetl.runner.guide` writes them; `test_guide.py` fails when a page says something else. Everything here is
read from the connector registry and `catalog/sources`: no store, no network and no count of what was fetched."""

from __future__ import annotations

import inspect
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import minetl.runner.report_files  # noqa: F401  # pyright: ignore[reportUnusedImport]  registers `ckan_files`
from minetl.connectors import registry
from minetl.connectors.kind import Collection, Kind, Paged
from minetl.core.sourceinfo import SourceInfo
from minetl.runner.catalogue import Catalogue, licence_label, names_licence, waits_for
from minetl.sources.catalogue import load_source_infos

GUIDE = Path("docs/guide")
REASONS = {
    "no dataset": "nothing at the address is data",
    "down": "no answer, or a server error, on two separate days",
    "blocked": "refused to our client and to an ordinary browser",
    "covered": "another entry already reads it",
    "login": "an account, key, form or CAPTCHA stands before it",
    "terms": "the publisher's terms forbid passing it on",
    "undecided": "it could be read; whether to is not settled",
}


def _cell(text: object) -> str:
    return " ".join(str(text or "-").split()).replace("|", "\\|")


def _table(*rows: tuple[object, ...]) -> list[str]:
    lines = [f"| {' | '.join(str(c) for c in row)} |" for row in rows]
    return [lines[0], "|---" * len(rows[0]) + "|", *lines[1:]]


def _pie(title: str, counts: Mapping[str, int]) -> list[str]:
    slices = [f'    "{name}" : {n}' for name, n in sorted(counts.items(), key=lambda c: (-c[1], c[0])) if n]
    return ["```mermaid", "pie showData", f"    title {title}", *slices, "```"]


def _shape(cls: type[Kind]) -> str:
    if issubclass(cls, Paged):
        return "[pages](#a-table-in-pages)"
    if issubclass(cls, Collection):
        return "[many files](#many-files)"
    return "[one document](#one-document)"


def _type(option: Mapping[str, Any]) -> str:
    """An option's type as a person reads it; what is itself a model is named by its title."""
    if "enum" in option:
        return " or ".join(f"`{v}`" for v in option["enum"])
    if "anyOf" in option:
        types: list[str] = [_type(o) for o in option["anyOf"]]
        return " or ".join(t for t in dict.fromkeys(types) if t != "null")
    if "$ref" in option:
        return str(option["$ref"]).rsplit("/", 1)[-1]
    if option.get("type") == "array":
        return f"list of {_type(option.get('items', {}))}"
    return str(option.get("type", "any"))


def _entries(catalog: Path) -> tuple[dict[str, SourceInfo], dict[str, dict[str, Any]]]:
    infos, catalogue = load_source_infos(catalog), Catalogue(catalog)
    return infos, {source: catalogue.raw_entry(source) for source in sorted(infos)}


def kinds(catalog: Path) -> str:
    """Every connector: what it reads, how, what is kept and how many entries use it, then its options."""
    _, entries = _entries(catalog)
    used = Counter(e.get("kind") for e in entries.values() if not e.get("not_filled"))
    found = sorted(registry.registered().items())
    rows: list[tuple[object, ...]] = [("Connector", "Reads", "Shape", "Kept", "Sources")]
    for kind, cls in found:
        about = (inspect.getdoc(cls) or "").split("\n\n")[0]
        kept = " or ".join(f"`{mode}`" for mode in cls.traits.storage)
        rows.append((f"[`{kind}`](#{kind})", _cell(about), _shape(cls), kept, used[kind]))
    lines = [*_table(*rows), ""]
    for kind, cls in found:
        options = cls.Options.model_json_schema().get("properties", {})
        file = Path(inspect.getfile(cls)).name
        folder = cls.__module__.rsplit(".", 1)[0].replace(".", "/")
        lines += [f"### `{kind}`", "", " ".join((inspect.getdoc(cls) or "").split("\n\n")[0].split()), ""]
        lines += [f"Code: [`src/{folder}/{file}`](../../src/{folder}/{file})", ""]
        listed: list[tuple[object, ...]] = [("Option", "Type", "Default", "Meaning")]
        for name, option in options.items():
            default = option.get("default")
            shown = "-" if default in (None, "", [], {}) else f"`{_cell(default)}`"
            listed.append((f"`{name}`", _cell(_type(option)), shown, _cell(option.get("description"))))
        lines += ["<details><summary>Options</summary>", "", *_table(*listed), "", "</details>", ""]
    return "\n".join(lines)


def _state(entry: Mapping[str, Any]) -> str:
    if word := entry.get("not_filled"):
        return f"not read: {word}"
    if waits_for(entry):
        return "waits"
    return "read"


def sources(catalog: Path) -> str:
    """Every entry of the catalogue, by country, those that are not read among them."""
    infos, entries = _entries(catalog)
    reasons = Counter(str(e["not_filled"]) for e in entries.values() if e.get("not_filled"))
    read = len(entries) - reasons.total()
    lines = [f"**{len(entries)} sources** are catalogued in {len({i.country for i in infos.values()})} countries and"
             f" regions: **{read}** have a connector that reads them, and **{reasons.total()}** are not read, each with"
             " its reason.", ""]  # fmt: skip
    lines += _pie("Catalogued sources", {"read": read, **{f"not read: {w}": n for w, n in reasons.items()}})
    said = [(f"`{word}`", REASONS[word], n) for word, n in sorted(reasons.items(), key=lambda r: (-r[1], r[0]))]
    lines += ["", *_table(("Reason", "Meaning", "Sources"), *said), ""]
    places: dict[str, list[str]] = {}
    for source, info in infos.items():
        places.setdefault(info.country_name, []).append(source)
    for place, found in sorted(places.items()):
        of_these = sum(not entries[s].get("not_filled") for s in found)
        lines += [f"<details><summary><b>{place}</b>: {of_these} read of {len(found)}</summary>", ""]
        rows: list[tuple[object, ...]] = [("Source", "Publisher", "Connector", "State", "Licence")]
        for source in sorted(found):
            info, entry = infos[source], entries[source]
            title = _cell(info.title).replace("[", "(").replace("]", ")")
            is_kind = info.kind in registry.kinds()
            rows.append((
                f"{title}<br>`{source}`",
                _cell(info.publisher),
                f"[`{info.kind}`](connectors.md#{info.kind})" if is_kind else "-",
                _state(entry),
                _cell(licence_label(info.licence)) if names_licence(info.licence) else "not stated",
            ))  # fmt: skip
        lines += [*_table(*rows), "", "</details>", ""]
    return "\n".join(lines)


PARTS = {"connectors.md": ("connectors", kinds), "sources.md": ("sources", sources)}


def marks(name: str) -> tuple[str, str]:
    return f"<!-- generated by minetl.runner.guide: {name} -->\n", f"<!-- /generated: {name} -->"


def written(page: str, name: str, text: str) -> str:
    """The page with this text between its marks."""
    start, end = marks(name)
    before, found, rest = page.partition(start)
    _, closed, after = rest.partition(end)
    if not found or not closed:
        raise ValueError(f"the page has no marks for {name!r}: {start.strip()} … {end}")
    return f"{before}{start}\n{text.strip()}\n\n{end}{after}"


def main(guide: Path = GUIDE, catalog: Path = Path("catalog")) -> None:
    for file, (name, make) in PARTS.items():
        page = guide / file
        page.write_text(written(page.read_text(), name, make(catalog)))


if __name__ == "__main__":
    main()
