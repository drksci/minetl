"""The parts of `docs/guide` that the code and the catalogue already know, written between marks in its pages.

`python -m minetl.runner.guide` writes them; `test_guide.py` fails when a page says something else. Everything here is
read from the code's own models and constants and from `catalog`: no store, no network and no count of what was
fetched."""

from __future__ import annotations

import inspect
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import typer
import yaml

import minetl.runner.report_files  # noqa: F401  # pyright: ignore[reportUnusedImport]  registers `ckan_files`
from minetl.connectors import registry
from minetl.connectors.kind import Collection, CollectionOptions, Kind, Paged
from minetl.connectors.ports import ALWAYS, CADENCE, ONCE, UNFINISHED_FOR_S, Backoff, Limits
from minetl.core.http import FetchConfig
from minetl.core.sourceinfo import SourceInfo
from minetl.engine import fetch as engine
from minetl.landing import land
from minetl.runner import cycle, fill, probe, publish, publish_facets
from minetl.runner.__main__ import app
from minetl.runner.catalogue import Catalogue, licence_label, names_licence, waits_for
from minetl.sources.catalogue import SourceEntry, load_source_infos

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
    said = [(f"`{word}`", REASONS[word], n) for word, n in sorted(reasons.items(), key=lambda r: (-r[1], r[0]))]
    lines += [*_table(("Reason", "Meaning", "Sources"), *said), ""]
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


# The keys of a catalogue entry, by what they are for. A key without words says it in its own model.
SETTINGS: dict[str, dict[str, str]] = {
    "Where it is, and how it is read": {
        "url": "",
        "kind": "",
        "options": "",
        "crs": "",
        "row_schema": "The record that each row of its tables has to be; for a source that is ours, such as the errata",
    },
    "When, and what is kept": {
        "cadence": "",
        "storage": "",
        "waits_for": "What has to be there before it can be read; until then its state is `waiting`",
        "not_filled": "Why it is not read, in one of [seven words](sources.md)",
        "covered_by": "The entry that already reads the same data",
    },
    "Whose it is, and on what terms": {
        "title": "The publisher's name for it",
        "publisher": "Who publishes it, credited on its card",
        "country": "The country's two-letter code",
        "landing_url": "The publisher's page about it",
        "licence": "The licence, or that none is stated",
        "licence_url": "Where the licence can be read",
        "licence_evidence": "Whether the publisher's own statement was read, or the licence was inferred",
        "attribution": "The credit in the publisher's own words",
        "redistribute": "`no` keeps it on our machine, because the publisher's terms forbid passing it on",
    },
    "What the shared tables take from it": {
        "native_id": "The publisher's key column",
        "mapping": "The file in `catalog/mappings` that says what its columns mean",
        "priority": "Which source is believed first when two state the same site; the lower number wins",
        "identity": "How its records find the site that they are another record of",
    },
    "Read by the current pipeline alone": {"admission": "Its limits for a sudden loss of rows or a point out of place"},
}
TRYING: dict[str, str] = {
    "backoff.attempts": "The most times one request is sent",
    "backoff.first_delay_s": "The wait before the second try; each one after it is about twice as long",
    "backoff.max_delay_s": "The longest of those waits",
    "backoff.retry_after_cap_s": "The longest wait a server can ask for",
    "backoff.timeout_s": "How long to wait for an answer",
    "backoff.breaker_after": "Failed runs in a row before the source is asked less often",
    "backoff.breaker_max_wait_s": "The longest it is then left alone",
    "limits.max_scratch_bytes": "How much of it may wait on disk to be stored",
}


def _size(count: int) -> str:
    """Bytes as the code counts them: in thousands where it does, else in 1024s."""
    base, units = (1000, ("kB", "MB", "GB")) if count % 1000 == 0 else (1024, ("KiB", "MiB", "GiB"))
    power = next(p for p in (3, 2, 1) if count >= base**p)
    return f"{count / base**power:g} {units[power - 1]}"


def _time(length: timedelta | float) -> str:
    seconds = length.total_seconds() if isinstance(length, timedelta) else length
    for size, unit in ((86_400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size and seconds % size == 0:
            return f"{seconds / size:g} {unit}{'' if seconds == size else 's'}"
    return f"{seconds:g} second{'' if seconds == 1 else 's'}"


def settings(catalog: Path) -> str:
    """Every key an entry may have that changes what is done with it or said of it, and the periods of `cadence`."""
    schema = SourceEntry.model_json_schema()
    lines: list[str] = []
    for group, keys in SETTINGS.items():
        rows: list[tuple[object, ...]] = [("Setting", "Type", "Default", "Meaning")]
        for key, words in keys.items():
            field: dict[str, Any] = schema["properties"].get(
                key, {"type": "yes or no" if key == "redistribute" else "string"}
            )
            named = [o["$ref"].rsplit("/", 1)[-1] for o in field.get("anyOf", ()) if "$ref" in o]
            kind = _type(next((d for n in named if "enum" in (d := schema["$defs"][n])), field))
            default = field.get("default")
            shown = "required" if key in schema["required"] else "-"
            shown = shown if default in (None, "", [], {}) or isinstance(default, dict) else f"`{_cell(default)}`"
            rows.append((f"`{key}`", _cell(kind), shown, _cell(words or field.get("description"))))
        lines += [f"### {group}", "", *_table(*rows), ""]
    of: dict[str, Any] = {"backoff": Backoff(), "limits": Limits()}
    rows = [("Setting", "Default", "Which is", "Meaning")]
    for key, words in TRYING.items():
        part, _, name = key.partition(".")
        value = getattr(of[part], name)
        said = _time(value) if name.endswith("_s") else _size(value) if name.endswith("_bytes") else "-"
        rows.append((f"`{key}`", f"`{value:.15g}`", said, words))
    lines += ["### How hard to try", "", *_table(*rows), "", "### How often it is asked", ""]
    periods: dict[str, list[str]] = {}
    for word, period in CADENCE.items():
        said = {ALWAYS: "on every run", ONCE: "once, and again when its entry asks for something else"}
        periods.setdefault(said.get(period, "every day" if period.days == 1 else f"every {_time(period)}"), []).append(
            f"`{word}`"
        )
    words_of = [(", ".join(words), said) for said, words in periods.items()]
    return "\n".join([*lines, *_table(("`cadence`", "Asked"), *words_of, ("any other first word", "as `weekly`"))])


def limits(catalog: Path) -> str:
    """The numbers a run keeps to, each from the constant that sets it."""
    config = FetchConfig.model_validate(yaml.safe_load((catalog / "minetl" / "fetch.yaml").read_text()))
    file_cap: int = CollectionOptions.model_fields["max_bytes"].default
    groups: dict[str, tuple[tuple[str, str], ...]] = {
        "Asking a publisher": (
            ("Requests to one host at a time", "1"),
            ("Pause between two requests to one host", _time(config.default_interval_s)),
            ("Hosts with a pause of their own", str(len(config.host_interval_s))),
            ("Hosts asked side by side", str(fill.PARALLEL)),
            ("Fetching one source, before it gives up its turn", _time(fill.SOURCE_CAP)),
            ("Refusals in a row that end a pass over many files", str(land.STOP_REFUSED)),
            ("Failures in a row that end such a pass", str(land.STOP_TRANSIENT)),
            ("Failures in a day after which a host is left alone by a command run by hand", str(probe.STOP_AFTER)),
        ),
        "Believing what is held": (
            ("Age at which a source is fetched whatever its change marker says", _time(land.MAX_UNCHANGED)),
            ("How long an unfinished fetch can be left and still be gone on with, where no strong marker shows that "
             "the data is the same", _time(UNFINISHED_FOR_S)),
            ("Loss of bytes against the last whole fetch that holds a source", f"over {land.MAX_DROP:.0%}"),
            ("Published site ids that may go at once", f"{publish_facets.MAX_GONE:.0%}"),
        ),
        "Memory and disk": (
            ("Of one source, waiting to be stored", _size(Limits().max_scratch_bytes)),
            ("Free on the disk before a run starts", _size(cycle.FLOOR_BYTES)),
            ("One file of a collection, unless its entry says otherwise", _size(file_cap)),
            ("Files of a collection stored together", f"{_size(land.BATCH_BYTES)} or {engine.BATCH_FILES} files"),
            ("The store here, above which raw files that are public are deleted", _size(publish.BUFFER_BYTES)),
        ),
        "Publishing": (
            ("One commit", f"{publish.MAX_FILES} files or {_size(publish.MAX_BYTES)}"),
            ("A finished source waits for others", f"at most {_time(cycle.SEND_AFTER)}"),
            ("Pause when Hugging Face says slow down and names no time", _time(cycle.PAUSE)),
            ("A finished run waits out such a pause", f"at most {_time(cycle.MAX_WAIT)}"),
        ),
    }  # fmt: skip
    lines: list[str] = []
    for group, rows in groups.items():
        lines += [f"### {group}", "", *_table(("What", "Limit"), *rows), ""]
    return "\n".join(lines)


def _command(name: str, command: Any) -> list[str]:
    """One command as its own help says it."""
    arguments = [p for p in command.params if p.param_type_name == "argument"]
    options = [p for p in command.params if p.param_type_name == "option"]
    usage = [f"<{p.name}>" if p.required else f"[{p.name}]" for p in arguments]
    usage += [f"{p.opts[0]} <{p.name}>" for p in options if p.required]
    call = " ".join(["python -m minetl.runner", name, *usage])
    about = " ".join(inspect.cleandoc(command.help or "").split())
    lines = [f"### `{name}`", "", about, "", "```sh", call, "```", ""]
    rows: list[tuple[object, ...]] = [("Option", "Default", "Meaning")]
    for option in options:
        if "--help" in option.opts:
            continue
        default = option.default if not callable(option.default) else None
        shown = "required" if option.required else "-"
        shown = shown if default in (None, False, "") else f"`{str(default).replace(str(Path.cwd()), '<here>')}`"
        rows.append((f"`{option.opts[0]}`", shown, _cell(option.help)))
    return [*lines, *_table(*rows), ""] if len(rows) > 1 else lines


def commands(catalog: Path) -> str:
    """Every command, from the program itself."""
    lines: list[str] = []
    group = cast("Any", typer.main.get_command(app))
    for name, command in sorted(group.commands.items()):
        lines += _command(name, command)
        for inner, sub in sorted(getattr(command, "commands", {}).items()):
            lines += _command(f"{name} {inner}", sub)
    return "\n".join(lines)


Make = Callable[[Path], str]
PARTS: dict[str, dict[str, Make]] = {
    "connectors.md": {"connectors": kinds},
    "sources.md": {"sources": sources},
    "settings.md": {"settings": settings, "limits": limits},
    "commands.md": {"commands": commands},
}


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


def made(page: str, parts: Mapping[str, Make], catalog: Path) -> str:
    """The page with each of its generated parts as the code and the catalogue say now."""
    for name, make in parts.items():
        page = written(page, name, make(catalog))
    return page


def main(guide: Path = GUIDE, catalog: Path = Path("catalog")) -> None:
    for file, parts in PARTS.items():
        page = guide / file
        page.write_text(made(page.read_text(), parts, catalog))


if __name__ == "__main__":
    main()
