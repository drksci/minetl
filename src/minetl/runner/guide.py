"""The parts of `docs/guide` that the code and the catalogue already know, written between marks in its pages.

`python -m minetl.runner.guide` writes them; `test_guide.py` fails when a page says something else. Everything here is
read from the code's own models and constants and from `catalog`: no store, no network and no count of what was
fetched."""

from __future__ import annotations

import inspect
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import MISSING, Field, fields
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import typer
import yaml

import minetl.runner.report_files  # noqa: F401  # pyright: ignore[reportUnusedImport]  registers `ckan_files`
from minetl.connectors import registry
from minetl.connectors.drive import Ask, Body, Fetched, Unit
from minetl.connectors.kind import Collection, CollectionOptions, Kind, Paged, Traits
from minetl.connectors.ports import ALWAYS, CADENCE, ONCE, UNFINISHED_FOR_S, Backoff, Limits, Options
from minetl.core.http import FetchConfig
from minetl.core.sourceinfo import SourceInfo
from minetl.engine import fetch as engine
from minetl.landing import land
from minetl.registry.sites import SITE_SCHEMA
from minetl.runner import cycle, fill, probe, publish, publish_facets
from minetl.runner.__main__ import app
from minetl.runner.catalogue import Catalogue, licence_label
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
        return "[pages](#pages)"
    if issubclass(cls, Collection):
        return "[many files](#files)"
    return "[one document](#document)"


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


# The keys of an entry that its example shows, in this order.
SHOWN = ("title", "country", "url", "kind", "options", "native_id", "crs", "cadence", "storage", "licence")
LONGEST = 900  # characters of an example; a longer entry is shown only where the kind has no other


def _yaml(key: str, value: object) -> list[str]:
    """One setting as YAML: on its own line where it fits there."""
    line = yaml.safe_dump({key: value}, default_flow_style=True, allow_unicode=True, width=10_000).strip()[1:-1]
    if len(line) <= 120:
        return [line]
    return yaml.safe_dump({key: value}, sort_keys=False, allow_unicode=True, width=110).strip().splitlines()


def _example(kind: str, entries: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """A real entry of this kind, for its options: of those that are read, the one that sets the most of them."""
    found: list[tuple[bool, bool, int, str, str]] = []
    for source, entry in entries.items():
        if entry.get("kind") != kind:
            continue
        shown = [line for key in SHOWN if entry.get(key) not in (None, "", {}, []) for line in _yaml(key, entry[key])]
        text = "\n".join([f"{source}:", *(f"  {line}" for line in shown)])
        is_unread, n_options = bool(entry.get("not_filled")), len(entry.get("options") or {})
        found.append((is_unread, len(text) > LONGEST, -n_options, source, text))
    if not found:
        return ["No entry uses it yet.", ""]
    is_unread, _, _, source, text = min(found)
    note = "An entry that uses it, which is not read today" if is_unread else "An entry that uses it"
    file = f"catalog/sources/{source.split('_', 1)[0]}.yaml"
    return [f"{note}, from [`{file}`](../../{file}):", "", "```yaml", text.strip(), "```", ""]


def kinds(catalog: Path) -> str:
    """Every connector: what it reads, how, what is kept and how many entries use it, then its options and an entry."""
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
        lines += _example(kind, entries)
    return "\n".join(lines)


def reasons(catalog: Path) -> str:
    """Why a source is not read, in each of the words an entry can use."""
    return "\n".join(_table(("Reason", "Meaning"), *((f"`{word}`", said) for word, said in REASONS.items())))


# The columns of the published table `site`, by what they are for, without the companions of a value (`__origin` …).
COLUMNS: dict[str, dict[str, str]] = {
    "Identity": {
        "id": "Its id in minetl, such as `AMA-DOKIVZNV3V`",
        "site_namespace": "The numbering that its first record belongs to",
        "site_key": "The number of that record, as the publisher gives it",
        "anchor_uid": "The two together",
        "sources": "The registers it was joined from",
        "n_members": "How many records were joined",
    },
    "Description": {
        "name": "Its name. Other names are in `statement`",
        "site_kind": "Mine, prospect, occurrence and so on: a [term](#terms)",
        "status": "Whether it operates: a [term](#terms)",
        "status_raw": "The status in the publisher's own words",
        "exploration_status": "`ACTIVE`, `INACTIVE` or `ABANDONED`, where a register follows exploration",
        "commodity_codes": "Every commodity that any register names: [codes](#commodities)",
        "primary_commodity_code": "The main one, which few registers give",
        "size_class": "The publisher's own class of size, from `1` for the smallest",
        "description": "A description in the publisher's words",
        "locality": "Where it is, in the publisher's words",
        "work_extent": "The size of the workings, in the publisher's words",
        "record_updated": "When the publisher last changed the record",
    },
    "Position": {
        "lon": "Longitude, in degrees",
        "lat": "Latitude, in degrees",
        "coord_accuracy_m": "How far the position may be out, in metres, by the publisher",
    },
    "Size": {
        "depth_m": "The greatest depth of the workings, in metres",
        "depth_m_qualifier": "`at_least`, `at_most`, `approx` or `range`; empty for a plain number",
        "length_m": "Their length, in metres",
        "length_m_qualifier": "The same for the length",
        "width_m": "Their width, in metres",
        "width_m_qualifier": "The same for the width",
    },
    "Evidence": {
        "n_statements": "How many statements there are about it",
        "n_conflicts": "How many properties have more than one answer",
        "conflict_attributes": "Which ones",
        "n_documents": "How many reports concern it",
        "n_narratives": "How many passages of a publisher's own notes concern it",
        "licence": "The licence of the records it was joined from",
    },
}


def columns(catalog: Path) -> str:
    """The columns of `site`, and the codes in them."""
    given = {name for name in SITE_SCHEMA.names if "__" not in name} - {"site_id"}
    if missing := given - {name for group in COLUMNS.values() for name in group}:
        raise ValueError(f"COLUMNS has no words for {sorted(missing)}")
    lines: list[str] = []
    for title, words in COLUMNS.items():
        lines += [f"## {title}", "", *_table(("Column", "Says"), *((f"`{c}`", said) for c, said in words.items())), ""]
    lines += ["## Terms", "", "Codes that mean the same in every register."]
    for file in ("site_kind", "site_status"):
        vocabulary = yaml.safe_load((catalog / "ontology" / f"{file}.yaml").read_text())
        rows = [(f"`{code}`", _cell(term["description"])) for code, term in vocabulary["terms"].items()]
        lines += ["", *_table((vocabulary["label"], "Meaning"), *rows)]
    groups_of = yaml.safe_load((catalog / "ontology" / "commodity_group.yaml").read_text())["terms"]
    terms = yaml.safe_load((catalog / "ontology" / "commodity.yaml").read_text())["terms"]
    lines += ["", "## Commodities", "", "Metals have their chemical symbol, in capitals. The rest have a short name."]
    rows = []
    for group, about in sorted(groups_of.items(), key=lambda g: g[1]["order"]):
        named = [f"`{code}` {_cell(term['name'])}" for code, term in terms.items() if term["group"] == group]
        rows.append((about["label"], ", ".join(named) or "-"))
    return "\n".join([*lines, "", *_table(("Group", "Codes"), *rows)])


def coverage(catalog: Path) -> str:
    """Every source of the catalogue by country, and whether a connector reads it."""
    infos, entries = _entries(catalog)
    lands: dict[str, list[tuple[object, ...]]] = {}
    for source, info in sorted(infos.items(), key=lambda s: str(s[1].title)):
        reason = entries[source].get("not_filled")
        licence = licence_label(info.licence)
        lands.setdefault(str(info.country_name), []).append(
            (
                _cell(info.title),
                _cell(info.publisher),
                _cell(licence),
                f"`{source}`",
                f"no: {reason}" if reason else "yes",
            )
        )
    read = sum(not entry.get("not_filled") for entry in entries.values())
    lines = [
        f"The catalogue has **{len(infos)} sources** in {len(lands)} countries and regions. "
        f"A connector reads {read} of them.",
        "",
    ]
    for name, rows in sorted(lands.items()):
        done = sum(row[-1] == "yes" for row in rows)
        lines += [f"<details><summary><b>{name}</b> {done} of {len(rows)} read</summary>", ""]
        lines += [*_table(("Source", "Publisher", "Licence", "Id", "Read"), *rows), "", "</details>", ""]
    return "\n".join(lines)


# The keys of a catalogue entry, by what they are for. A key without words says it in its own model.
SETTINGS: dict[str, dict[str, str]] = {
    "Location": {
        "url": "",
        "kind": "",
        "options": "",
        "crs": "",
        "row_schema": "The record that each row of its tables has to be; for a source that is ours, such as the errata",
    },
    "Schedule": {
        "cadence": "",
        "storage": "",
        "waits_for": "What has to be there before it can be read; until then its state is `waiting`",
        "not_filled": "Why it is not read, in one of [seven words](catalogue.md#reasons)",
        "covered_by": "The entry that already reads the same data",
    },
    "Provenance": {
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
    "Mapping": {
        "native_id": "The publisher's key column",
        "mapping": "The file in `catalog/mappings` that says what its columns mean",
        "priority": "Which source is believed first when two state the same site; the lower number wins",
        "identity": "How its records find the site that they are another record of",
    },
    "Checks": {
        "admission": "Limits for a sudden loss of rows or a point out of place, read by the earlier pipeline only"
    },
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
    lines += ["### Retries", "", *_table(*rows), "", "### Cadence", ""]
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
        "Requests": (
            ("Requests to one host at a time", "1"),
            ("Pause between two requests to one host", _time(config.default_interval_s)),
            ("Hosts with a pause of their own", str(len(config.host_interval_s))),
            ("Hosts asked side by side", str(fill.PARALLEL)),
            ("Fetching one source, before it gives up its turn", _time(fill.SOURCE_CAP)),
            ("Refusals in a row that end a pass over many files", str(land.STOP_REFUSED)),
            ("Failures in a row that end such a pass", str(land.STOP_TRANSIENT)),
            ("Failures in a day after which a host is left alone by a command run by hand", str(probe.STOP_AFTER)),
        ),
        "Freshness": (
            ("Age at which a source is fetched whatever its change marker says", _time(land.MAX_UNCHANGED)),
            ("How long an unfinished fetch can be left and still be gone on with, where no strong marker shows that "
             "the data is the same", _time(UNFINISHED_FOR_S)),
            ("Loss of bytes against the last whole fetch that holds a source", f"over {land.MAX_DROP:.0%}"),
            ("Published site ids that may go at once", f"{publish_facets.MAX_GONE:.0%}"),
        ),
        "Resources": (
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


# What a connector is made of, in words. The names, types and defaults are read from the classes.
MEMBERS: dict[type[Kind], dict[str, str]] = {
    Kind: {
        "Options": "The model of its `options:`. A key it does not declare is refused",
        "traits": "What the rest of the program has to know of it ([below](#traits))",
        "units": "What there is to fetch, in a stable order. A paged table is named by its first page",
        "parse": "Stored answers into tables, with no request. A position is the one column `geometry_wkb`",
        "fetch": "One unit: its answer as served, and the next unit. Seldom written: the default asks for `unit.ask`",
        "mark": "Table -> its change marker, by one cheap request. Without it a source is fetched each time it is due",
        "total": "How many records the publisher says there are. A fetch with fewer is refused",
        "records": "How many of those a page holds, or their ids. Give it whenever `total` is given",
        "absent": "The ids that did not come, asked only after a fetch came short",
        "aux": "Requests whose answers `parse` reads beside the pages, such as a layer's description",
        "answer": "How one of those is fetched, where it takes more than the request",
        "key_column": "The column the publisher keeps unique. The table names it, and repeated rows are found by it",
        "crs": "The coordinate system of the geometry. By default the entry's; write it when the answers state one",
        "described": "Column -> the publisher's label, description and codes for it",
        "left_out_of": "The publisher's fields that the table will not have, so that they are reported",
        "remember": "What to be told at the next run, as `self.context.known`",
        "licences": "The licence texts that the answers already received state, whose change holds the source",
        "is_whole": "Whether every unit has to come before there is a snapshot",
        "spools": "Whether an answer can be a file on disk, for one too large for memory",
        "at_types": "The classes that `Unit.at` is made of, so that a next page can be kept over a stop",
    },
    Paged: {
        "after": "Check the page, raising for one that is no page, and name the next. None: it was the last",
        "smaller": "Another way to ask for a page that failed, often `self.halved(unit, \"limit\")`. None: give up",
        "answered": "What an answer gives, whether it just came or was kept. Seldom written",
        "halved": "To call, not to write: the same page at half the size, down to `min_page_size`",
        "retries_on": "The errors that `smaller` is asked about",
    },
    Collection: {
        "inputs": "The listing source's tables, and the columns of them that `units` reads",
        "parse_version": "Raise it when `parse` changes: the stored files are then decoded again, not fetched",
    },
}  # fmt: skip
FIELDS: dict[type, dict[str, str]] = {
    Ask: {
        "url": "The address",
        "params": "Its query, sent in this order",
        "alternates": "The publisher's other official addresses of the same file, tried after a refusal",
        "validators": "The `ETag` or date of the copy that is held, so that the server can say nothing changed",
        "retries": "Fewer tries than usual, for a request that can be asked another way",
        "max_bytes": "A larger answer is refused",
        "byte_range": "First and last byte, for a part of a file",
        "hold": "One answer serves the whole run: a count, a description, a whole document",
    },
    Unit: {
        "table": "The publisher's name for the table, or `data`",
        "key": "What it is within the table, the same at every run: a page's position, a file's id",
        "ask": "The request",
        "media_type": "What the answer is, which gives the stored file its extension",
        "part": "Rows, or the geometry that completes them",
        "version": "This unit's own change marker, such as a file's edit date",
        "size_bytes": "Its size, where the listing says it",
        "cached": "Kept as it comes, so that a stopped fetch goes on from here",
        "at": "What `after` has to know that is not in the answer: frozen data of the connector's own",
        "stored": "Set by the program: the copy that is held",
    },
    Fetched: {
        "bodies": "The answers as served. Empty: the server has nothing here",
        "next": "The unit that follows",
        "answer": "The answer to keep, for a stopped fetch to go on from",
        "etag": "Of a file, sent when it is asked for again",
    },
    Body: {
        "table": "The table it belongs to; for an `aux` answer, its name",
        "data": "Bytes or a file. Use `body.read()`",
        "part": "Rows, geometry or `aux`",
        "media_type": "As the unit said",
        "key": "Of a file of a collection: its unit's key",
        "sha256": "Of a file of a collection: the hash it is stored under",
    },
    Traits: {
        "storage": "Required. The [storage modes](pull.md#storage) it supports, its default first",
        "points_at": "What its address is, from which `add` drafts an entry: a server, a record, a file or a listing",
        "lists_layers": "How its server lists layers, so that `discover` can walk them",
        "layer_in_path": "A pattern that finds one layer in an address, with the group `layer`",
        "layer_in_query": "Or the query parameters that name the layer",
        "layers_option": "The option that names several layers",
        "layer_path": "The address each of those has under the entry's",
        "part_option": "The option that says which part of an address is read, to tell two entries apart",
        "standard_crs": "The coordinate system the protocol itself fixes",
        "keeps_validators": "Files are asked for with their `ETag`, so an unchanged one is not sent again",
        "gaps_option": "The option of an entry whose server gives no geometry for some rows",
        "reads_study_area": "An entry may name a study area in place of boxes",
        "is_listing": "What it fetches is the publisher's own list, kept even when the items are not",
        "needs_option": "An option without which an entry waits",
        "address": "A pattern that recognises its addresses, for `add`",
        "answers": "Or a function that recognises its answers",
    },
}


def members(cls: type[Kind]) -> set[str]:
    """What a connector may give or use of this class, and not of the one it is built on."""
    own = {name for name in vars(cls) if not name.startswith("_")} | set(cls.__annotations__)
    of_kind: set[str] = set() if cls is Kind else {n for n in dir(Kind)} | set(Kind.__annotations__)
    return own - of_kind - {"options"}


def field_names(cls: type) -> list[str]:
    return [f.name for f in fields(cls)]


def _said(annotation: object) -> str:
    """A type as it is written in the code, without the parts that say nothing to a reader."""
    return _cell(str(annotation).removeprefix("ClassVar[").removesuffix("]" * str(annotation).startswith("ClassVar[")))


def _signature(cls: type[Kind], name: str) -> tuple[str, str]:
    """(a member as it is written, what it gives)."""
    found = inspect.getattr_static(cls, name, None)
    if not inspect.isfunction(found):
        return f"`{name}`", f"`{_said(cls.__annotations__[name])}`"
    given = inspect.signature(found)
    return f"`{name}({', '.join(p for p in given.parameters if p != 'self')})`", f"`{_said(given.return_annotation)}`"


def _is_needed(cls: type[Kind], name: str) -> bool:
    return name in cls.__abstractmethods__ or name in ("Options", "traits") or not hasattr(cls, name)


def base(catalog: Path) -> str:
    """Every member of the classes a connector is built on."""
    titles = {
        Kind: "Kind",
        Paged: "Paged",
        Collection: "Collection",
    }
    lines: list[str] = []
    for cls, words in MEMBERS.items():
        rows: list[tuple[object, ...]] = [("Member", "Gives", "", "What it is for")]
        for name, about in sorted(words.items(), key=lambda w: not _is_needed(cls, w[0])):
            needed = "**required**" if _is_needed(cls, name) else "optional"
            rows.append((*_signature(cls, name), needed, about))
        lines += [f"### {titles[cls]}", "", *_table(*rows), ""]
    return "\n".join(lines)


def _default(field: Field[Any]) -> str:
    if field.default is MISSING:
        return "required"
    return "-" if field.default in (None, "", (), False) else f"`{field.default}`"


def data(catalog: Path) -> str:
    """The fields of the plain data a connector gives and is given."""
    lines: list[str] = []
    for cls, words in FIELDS.items():
        rows: list[tuple[object, ...]] = [("Field", "Type", "Default", "What it says")]
        rows += [(f"`{f.name}`", f"`{_said(f.type)}`", _default(f), words[f.name]) for f in fields(cls)]
        lines += [f"### {cls.__name__}", "", *_table(*rows), ""]
    return "\n".join(lines)


def groups(catalog: Path) -> str:
    """The groups of options that connectors share."""
    rows: list[tuple[object, ...]] = [("Build on", "Its options", "Meaning")]
    for cls in Options.__subclasses__():
        if cls.__module__ == Options.__module__:
            rows += _group(cls)
            rows += [row for sub in cls.__subclasses__() if sub.__module__ == Options.__module__ for row in _group(sub)]
    return "\n".join(_table(*rows))


def _group(cls: type[Options]) -> Sequence[tuple[object, ...]]:
    own = {name: field for name, field in cls.model_fields.items() if name in cls.__annotations__}
    return [(f"`{cls.__name__}`", f"`{name}`", _cell(field.description)) for name, field in own.items()]


EXAMPLES = "tests/minetl/rebuild/examples"


def example(name: str) -> Callable[[Path], str]:
    """One of the example connectors, whole. The tests run it."""

    def shown(catalog: Path) -> str:
        file = f"{EXAMPLES}/{name}.py"
        return f"[`{file}`](../../{file})\n\n```python\n{(catalog.parent / file).read_text().strip()}\n```"

    return shown


Make = Callable[[Path], str]
PARTS: dict[str, dict[str, Make]] = {
    "plugins.md": {
        "example pages": example("pages"),
        "example document": example("document"),
        "example files": example("files"),
        "base": base,
        "data": data,
        "groups": groups,
    },
    "connectors.md": {"connectors": kinds},
    "catalogue.md": {"reasons": reasons},
    "columns.md": {"columns": columns},
    "coverage.md": {"coverage": coverage},
    "settings.md": {"settings": settings, "limits": limits},
    "cli.md": {"commands": commands},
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
