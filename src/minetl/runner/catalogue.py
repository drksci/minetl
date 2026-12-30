"""What a run reads from the catalogue, loaded once per run.

A YAML file is read once and parsed once while it is unchanged, however many `Catalogue`s a command builds. What is
handed out is shared: a caller reads it and does not alter it."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from difflib import get_close_matches
from functools import cache, cached_property
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import ValidationError

from minetl.connectors import registry
from minetl.contracts import Storage
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.states import NotFilled
from minetl.core.errors import ChangedShapeError
from minetl.core.ids import source_id_to_path
from minetl.sources.catalogue import SourceEntry, entry_hash
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.study import load_study_area
from minetl.unify.mapping import FILE as MAPPING_FILE
from minetl.unify.mapping import read_tables

KEY_SPACES = "key_spaces.yaml"  # a line a key space, in the order they joined: its number is its line
_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_UNNAMED = re.compile(r"unknown|unclear|confirm|per[ -](item|dataset)", re.I)


# What an entry may say beside the fields of `SourceEntry`: for a card, for `status`, for a person who keeps the
# catalogue, or for the current pipeline.
_DESCRIBED = frozenset({
    "title", "title_en", "publisher", "admin1", "language", "role",
    "summary", "caveats", "note", "notes", "status", "verified",
    "verified_on", "verify_note",
    "licence", "licence_url", "licence_checked", "licence_evidence", "licence_statement", "licence_statement_url",
    "licence_conditions",
    "attribution", "redistribute", "link_only", "attach_only",
    "not_filled", "covered_by", "waits_for",
    "landing_url", "sciencebase_item", "alternate_distributions", "edition", "records", "size",
    "bytes", "feature_types", "tables", "access",
    "entity", "stream", "slice", "buckets", "derived_from", "exclude_keys_in",
    "native_id_normalise", "site_ref_source", "status_available",
})  # fmt: skip
_KEYS = (SourceEntry.model_fields.keys() - {"source_id", "entry_sha256"}) | _DESCRIBED


def unknown_keys(entry: Mapping[str, Any]) -> list[str]:
    """The keys of an entry that are none, each with the one that may have been meant: a setting that is misspelt
    would else be left at its default and nobody told."""
    found: list[str] = []
    for key in sorted(str(k) for k in entry.keys() - _KEYS):
        meant = get_close_matches(key, _KEYS, 1)
        found.append(f"`{key}` (`{meant[0]}`?)" if meant else f"`{key}`")
    return found


def names_licence(licence: str | None) -> bool:
    """Whether an entry's licence is one named licence, not a blank or a note that it is still to be found."""
    return bool(licence) and not _UNNAMED.search(licence or "")


def licence_id(licence: str | None) -> str:
    """The licence a row or file carries: the recorded one, else the token for none stated."""
    return str(licence) if names_licence(licence) else NOT_STATED_LICENCE


def licence_label(licence: str | None) -> str:
    """The licence as a card shows it."""
    return str(licence) if names_licence(licence) else "not stated"


@cache
def _read(path: Path, mtime_ns: int, size: int) -> bytes:
    return path.read_bytes()


@cache
def _parse(path: Path, mtime_ns: int, size: int) -> tuple[Any, yaml.YAMLError | None]:
    text = _read(path, mtime_ns, size).decode()
    try:
        return yaml.load(text, Loader=_LOADER), None
    except yaml.YAMLError:
        try:
            return yaml.safe_load(text), None
        except yaml.YAMLError as exc:  # the Python loader's words: they quote the line that is wrong
            return None, exc


def _bytes(path: Path) -> bytes:
    found = path.stat()
    return _read(path, found.st_mtime_ns, found.st_size)


def document(path: Path) -> Any:
    """The YAML file, parsed. A broken file raises each time it is asked for, and is not parsed again."""
    found = path.stat()
    data, error = _parse(path, found.st_mtime_ns, found.st_size)
    if error is not None:
        raise error.with_traceback(None)
    return data


def _sha(path: Path) -> str:
    return hashlib.sha256(_bytes(path)).hexdigest()


@dataclass(frozen=True)
class KeySpace:
    """One publisher's numbering of its records, and the one source that is its own."""

    name: str
    source: str


def key_spaces_of(mapping: Mapping[str, Any], source_id: str) -> set[str]:
    """The key spaces a mapping names: those it declares, those a row or a relation says, and the source's own for
    rows that name none. A mapping with no `tables` reads one table of its source."""
    found = set(cast("Mapping[str, Any]", mapping.get("namespaces") or {}))
    tables = cast("Mapping[str, Mapping[str, Any]] | None", mapping.get("tables"))
    if tables is None:
        found.add(source_id)
    for spec in (tables or {}).values():
        row = cast("Mapping[str, Any] | None", spec.get("row"))
        if row and "subject" not in row and not row.get("namespace"):  # a row with a subject is about another record
            found.add(source_id)
    todo: list[Any] = [mapping]
    while todo:
        at = todo.pop()
        if isinstance(at, list):
            todo += cast("list[Any]", at)
            continue
        if not isinstance(at, Mapping):
            continue
        for key, value in cast("Mapping[object, Any]", at).items():
            if key == "namespace" and isinstance(value, str):
                found.add(value)
            elif key == "namespaces" and isinstance(value, list):
                found.update(str(v) for v in cast("list[Any]", value))
            else:
                todo.append(value)
    return found


@dataclass(frozen=True)
class SourcePlan:
    entry: SourceEntry
    licence: str
    mapping_file: Path | None

    @cached_property
    def mapping(self) -> dict[str, Any]:
        if self.mapping_file is None:
            raise ValueError(f"{self.entry.source_id} has no mapping")
        return cast("dict[str, Any]", document(self.mapping_file))

    @cached_property
    def mapping_sha256(self) -> str:
        if self.mapping_file is None:
            raise ValueError(f"{self.entry.source_id} has no mapping")
        return _sha(self.mapping_file)


def is_on_demand(entry: Mapping[str, Any]) -> bool:
    """`storage: never`, which is no kind's default: the source is read when asked for, never fetched by `run`, stored
    or published."""
    return entry.get("storage") == Storage.NEVER


def is_withdrawn(entry: Mapping[str, Any]) -> bool:
    """`not_filled: terms` with `redistribute: no`: the source is neither fetched nor passed on, so no run publishes
    anything of it or makes a shared table from what is stored of it. What `withdraw` asks for first."""
    return entry.get("not_filled") == NotFilled.TERMS and entry.get("redistribute") is False


def waits_for(entry: Mapping[str, Any]) -> str | None:
    """Why an entry cannot be listed yet: it says so itself (`waits_for`), or an option its kind cannot do without is
    not set. None: nothing is missing."""
    if said := entry.get("waits_for"):
        return str(said)
    kind = str(entry.get("kind"))
    needed = registry.traits(kind).needs_option
    if not needed or (entry.get("options") or {}).get(needed):
        return None
    asked = " ".join((registry.options_model(kind).model_fields[needed].description or "").split()).rstrip(".")
    return f"its entry does not yet set `{needed}`: {asked[:1].lower()}{asked[1:]}"


class Catalogue:
    """The parsed catalogue of one run. Everything is read at most once."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._sources: dict[str, SourcePlan] = {}
        self._files: dict[Path, dict[str, Any]] = {}

    def _file(self, path: Path) -> dict[str, Any]:
        """A file of named things, read at most once in this catalogue's life; empty when there is none."""
        if path not in self._files:
            data: Any = document(path) if path.is_file() else None
            self._files[path] = cast("dict[str, Any]", data) if isinstance(data, dict) else {}
        return self._files[path]

    @cached_property
    def vocabs(self) -> Vocabularies:
        return Vocabularies(self.root)

    def raw_entry(self, source_id: str) -> dict[str, Any]:
        """The entry as written, unvalidated; empty when there is none. The id's first part names the country file."""
        found = self._file(self._country_file(source_id)).get(source_id)
        return cast("dict[str, Any]", found) if isinstance(found, dict) else {}

    @cached_property
    def entries(self) -> dict[str, dict[str, Any]]:
        """Every entry as written, by its id. A country file that is not YAML has none."""
        out: dict[str, dict[str, Any]] = {}
        for path in sorted((self.root / "sources").glob("*.yaml")):
            try:
                found = self._file(path)
            except yaml.YAMLError:
                continue
            out |= {s: cast("dict[str, Any]", entry) for s, entry in found.items() if isinstance(entry, dict)}
        return out

    @cached_property
    def withdrawn(self) -> frozenset[str]:
        """The sources that are marked to be taken down (`is_withdrawn`)."""
        return frozenset(s for s, entry in self.entries.items() if is_withdrawn(entry))

    @cached_property
    def key_spaces(self) -> tuple[KeySpace, ...]:
        """The key spaces in their order (`key_spaces.yaml`). Refused: two lines for one, an own source that the
        catalogue has no entry of, and a key space that a mapping names and no line lists."""
        out: dict[str, KeySpace] = {}
        for line in cast("list[dict[str, str]]", document(self.root / KEY_SPACES) or []):
            space = KeySpace(str(line["key_space"]), str(line["source"]))
            if space.name in out:
                raise ChangedShapeError(f"{KEY_SPACES}: two lines for the key space {space.name}")
            if space.source not in self.entries:
                raise ChangedShapeError(f"{KEY_SPACES}: {space.name}: no catalogue entry for {space.source}")
            out[space.name] = space
        for path in sorted((self.root / "mappings").glob("*.yaml")):
            if unlisted := key_spaces_of(cast("dict[str, Any]", document(path)), path.stem) - out.keys():
                raise ChangedShapeError(
                    f"mapping {path.name}: the key space {', '.join(sorted(unlisted))} has no line in {KEY_SPACES};"
                    " add it at the end"
                )
        # of a mapping folder, the key spaces of records: what `join` numbers. A relation's `to` names no record here.
        for path in sorted((self.root / "mappings").glob(f"*/{MAPPING_FILE}")):
            said = {b.record.key_space for t in read_tables(path).values() for b in t.blocks}
            if unlisted := said - out.keys():
                raise ChangedShapeError(
                    f"mapping {path.parent.name}: the key space {', '.join(sorted(unlisted))} has no line in"
                    f" {KEY_SPACES}; add it at the end"
                )
        return tuple(out.values())

    def _country_file(self, source_id: str) -> Path:
        return self.root / "sources" / f"{source_id.split('_', 1)[0]}.yaml"

    def _with_envelopes(self, body: dict[str, Any]) -> dict[str, Any]:
        """`sources.catalogue.load_entry`'s rule: an entry that names a study area reads the area's boxes, when its
        kind reads one."""
        options = cast("dict[str, Any]", body.get("options") or {})
        if not registry.traits(str(body.get("kind"))).reads_study_area or "study_area" not in options:
            return body
        boxes = load_study_area(self.root, str(options["study_area"])).boxes()
        rest = {k: v for k, v in options.items() if k != "study_area"}
        return {**body, "options": {**rest, "envelopes": [list(box) for box in boxes]}}

    def _entry(self, source_id: str) -> SourceEntry:
        """What `load_entry` returns, from the parsed country file. It lets a key that is none pass; this refuses it."""
        source_id_to_path(source_id)  # raises IdError outside the grammar
        path, raw = self._country_file(source_id), self.raw_entry(source_id)
        if not raw:
            raise ChangedShapeError(f"no catalogue entry for {source_id} in {self.root / 'sources'}")
        if unknown := unknown_keys(raw):
            raise ChangedShapeError(f"catalogue entry {source_id} in {path.name}: no such key: {', '.join(unknown)}")
        body = self._with_envelopes(raw)
        try:
            return SourceEntry.model_validate({**body, "source_id": source_id, "entry_sha256": entry_hash(body)})
        except ValidationError as exc:
            first = exc.errors()[0]
            raise ChangedShapeError(
                f"catalogue entry {source_id} in {path.name}: {first['loc']}: {first['msg']}"
            ) from None

    def _licence(self, source_id: str) -> str:
        """The entry's SPDX id, or the none-stated token."""
        licence = self.raw_entry(source_id).get("licence")
        return licence_id(str(licence) if licence else None)

    @cached_property
    def shared_sha256(self) -> str:
        """The ontology and every crosswalk: what any statement's terms and values depend on."""
        files = sorted((self.root / "ontology").glob("*.yaml")) + sorted((self.root / "crosswalks").glob("*.sssom.tsv"))
        text = "".join(f"{f.relative_to(self.root)}={_sha(f)}\n" for f in files)
        return hashlib.sha256(text.encode()).hexdigest()

    def source(self, source_id: str) -> SourcePlan:
        if source_id not in self._sources:
            entry = self._entry(source_id)
            stem = entry.mapping or source_id
            mfile = self.root / "mappings" / (stem if stem.endswith(".yaml") else f"{stem}.yaml")
            self._sources[source_id] = SourcePlan(entry, self._licence(source_id), mfile if mfile.is_file() else None)
        return self._sources[source_id]
