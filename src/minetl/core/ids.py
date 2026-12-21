"""URNs (`urn:minetl:<kind>:<id>[@<edition>]`) and the machine-id rules that map onto them.

Machine ids (`au_qld_minocc`) stay the values in data columns and catalogue file names; the URN
form is derived by a total, reversible rule. See docs/minetl/IDENTIFIERS.md.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from enum import StrEnum
from typing import Any, NamedTuple

from pydantic import BaseModel, ConfigDict, model_serializer, model_validator

from minetl.core.errors import IdError

PREFIX = "urn:minetl:"
EDITION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.[1-9]\d*$")
_SEGMENT_RE = re.compile(r"^[a-z0-9-]+$")
# Edition and run ids carry a `.` (`2026-12-21.1`), which the general segment grammar forbids.
_DOTTED_SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9.-]*$")
_SOURCE_MACHINE_RE = re.compile(r"^[a-z0-9]+_[a-z0-9]+_[a-z0-9]+(_[a-z0-9]+)*$")
_NAME_MACHINE_RE = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")


class Kind(StrEnum):
    DATASET = "dataset"
    SOURCE = "source"
    TABLE = "table"
    EDITION = "edition"
    FACET = "facet"
    VOCABULARY = "vocabulary"
    TERM = "term"
    RUN = "run"
    JOB = "job"
    SITE = "site"
    ORIGINAL = "original"
    REPORT = "report"
    CHECK = "check"
    DOCUMENT = "document"
    REQUEST = "request"


SITE_PREFIX = "AMA-"
_DOTTED_KINDS = frozenset({Kind.EDITION, Kind.RUN})


def _check_id(kind: Kind, ident: str) -> None:
    if kind is Kind.EDITION:
        if not EDITION_RE.match(ident):
            raise IdError(f"edition id must be <yyyy-mm-dd>.<n>, got {ident!r}")
        return
    pattern = _DOTTED_SEGMENT_RE if kind in _DOTTED_KINDS else _SEGMENT_RE
    segments = ident.split("/")
    if not all(pattern.match(s) for s in segments):
        raise IdError(f"{kind.value} id must be '/'-joined segments of [a-z0-9-], got {ident!r}")


def _split(text: str) -> tuple[Kind, str, str | None]:
    if not text.startswith(PREFIX):
        raise IdError(f"a URN starts with {PREFIX!r}, got {text!r}")
    kind_text, sep, rest = text[len(PREFIX) :].partition(":")
    if not sep:
        raise IdError(f"URN has no id: {text!r}")
    try:
        kind = Kind(kind_text)
    except ValueError:
        raise IdError(f"unknown URN kind {kind_text!r}") from None
    ident, at, edition = rest.partition("@")
    return kind, ident, (edition if at else None)


class Urn(BaseModel):
    """A validated name. Without `edition` it means "the current one"; with it, an immutable thing."""

    model_config = ConfigDict(frozen=True)

    kind: Kind
    id: str
    edition: str | None = None

    def __hash__(self) -> int:  # explicit: a frozen model is hashable at runtime, but the type checkers do not see it
        return hash((self.kind, self.id, self.edition))

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data: Any) -> Any:
        if isinstance(data, str):
            kind, ident, edition = _split(data)
            return {"kind": kind, "id": ident, "edition": edition}
        return data

    @model_validator(mode="after")
    def _check(self) -> Urn:
        _check_id(self.kind, self.id)
        if self.edition is not None:
            if self.kind is Kind.EDITION:
                raise IdError("an edition URN is already pinned; it takes no @edition")
            if not EDITION_RE.match(self.edition):
                raise IdError(f"@edition must be <yyyy-mm-dd>.<n>, got {self.edition!r}")
        return self

    @classmethod
    def parse(cls, text: str) -> Urn:
        kind, ident, edition = _split(text)
        return cls(kind=kind, id=ident, edition=edition)

    def pinned(self, edition: str) -> Urn:
        return Urn(kind=self.kind, id=self.id, edition=edition)

    def __str__(self) -> str:
        suffix = f"@{self.edition}" if self.edition else ""
        return f"{PREFIX}{self.kind.value}:{self.id}{suffix}"

    @model_serializer
    def _as_text(self) -> str:
        return str(self)


class MachineRef(NamedTuple):
    """What a URN stands for in data: the machine id, plus the group for a facet."""

    kind: Kind
    machine_id: str
    group: str | None = None


def source_id_to_path(source_id: str) -> str:
    """`au_qld_minocc_db` -> `au/qld/minocc-db`: the first two `_` become `/`, later ones `-`."""
    if not _SOURCE_MACHINE_RE.match(source_id):
        raise IdError(f"source id must be country_region_dataset in [a-z0-9_], got {source_id!r}")
    country, region, dataset = source_id.split("_", 2)
    return f"{country}/{region}/{dataset.replace('_', '-')}"


def path_to_source_id(path: str) -> str:
    """Inverse of `source_id_to_path`. Total because machine ids never contain `-`."""
    parts = path.split("/")
    if len(parts) != 3 or not all(_SEGMENT_RE.match(p) for p in parts):
        raise IdError(f"source path must be country/region/dataset, got {path!r}")
    country, region, dataset = parts
    return f"{country}_{region}_{dataset.replace('-', '_')}"


def to_urn(kind: Kind, machine_id: str, *, group: str | None = None, edition: str | None = None) -> Urn:
    """Mint the URN of a machine id. `group` is required for a facet and forbidden otherwise."""
    if (kind is Kind.FACET) != (group is not None):
        raise IdError("a facet needs its group, and only a facet takes one")
    if kind is Kind.SOURCE:
        ident = source_id_to_path(machine_id)
    elif kind in (Kind.VOCABULARY, Kind.FACET):
        if not _NAME_MACHINE_RE.match(machine_id) or (group is not None and not _NAME_MACHINE_RE.match(group)):
            raise IdError(f"machine id must be [a-z0-9_], got {machine_id!r}")
        name = machine_id.replace("_", "-")
        ident = f"{group.replace('_', '-')}/{name}" if group is not None else name
    elif kind is Kind.SITE:
        if not machine_id.startswith(SITE_PREFIX):
            raise IdError(f"a site id starts with {SITE_PREFIX!r}, got {machine_id!r}")
        ident = machine_id.removeprefix(SITE_PREFIX).lower()
    else:
        raise IdError(f"no machine-id rule for kind {kind.value!r} yet; add it with its first user")
    return Urn(kind=kind, id=ident, edition=edition)


def from_urn(urn: Urn) -> MachineRef:
    """Inverse of `to_urn`, ignoring any pinned edition."""
    if urn.kind is Kind.SOURCE:
        return MachineRef(urn.kind, path_to_source_id(urn.id))
    if urn.kind is Kind.VOCABULARY:
        return MachineRef(urn.kind, urn.id.replace("-", "_"))
    if urn.kind is Kind.FACET:
        group, _, name = urn.id.partition("/")
        if not name or "/" in name:
            raise IdError(f"facet id must be <group>/<facet>, got {urn.id!r}")
        return MachineRef(urn.kind, name.replace("-", "_"), group.replace("-", "_"))
    if urn.kind is Kind.SITE:
        return MachineRef(urn.kind, f"{SITE_PREFIX}{urn.id.upper()}")
    raise IdError(f"no machine-id rule for kind {urn.kind.value!r} yet")


BASE_PATH = "/dossier/minetl"

# Page slugs (IDENTIFIERS.md section 3, D164). The site's src/lib/ids.ts `slug` is the same function; both are tested
# against tests/fixtures/slugs.json. Country names come from catalog/countries.yaml (the caller passes them).
SLUG_KIND_WORDS = ("dataset", "table", "ontology", "edition", "site", "facet", "check")
RESERVED_SLUGS = ("ontology", "urn", "data", "hooks")
_NOT_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    """Lower case, `[a-z0-9-]`: `/`, `_`, `.` and anything else become single hyphens; accents are dropped."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return _NOT_SLUG_RE.sub("-", ascii_text.lower()).strip("-")


def slug(urn: Urn, country_names: Mapping[str, str] | None = None) -> str | None:
    """The flat page slug of a URN; None for an original, which has no page. An edition pin is not part of it.

    A source's country is written as its English short name from `country_names` (ISO code -> name)."""
    path = urn.id

    def source(p: str) -> str:
        country, _, rest = p.partition("/")
        names = country_names or {}
        if country.upper() not in names:
            raise IdError(f"no English name for country {country!r} (catalog/countries.yaml)")
        return slugify(f"{names[country.upper()]}-{rest}")

    match urn.kind:
        case Kind.SOURCE:
            return source(path)
        case Kind.DATASET:
            return "dataset-minetl" if path == "registry" else f"dataset-minetl-{slugify(path)}"
        case Kind.TABLE:
            dataset, _, rest = path.partition("/")
            parts = rest.split("/")
            if dataset == "sources" and len(parts) >= 4:
                return f"table-{source('/'.join(parts[:3]))}-{slugify('-'.join(parts[3:]))}"
            return f"table-{slugify(path)}"
        case Kind.VOCABULARY | Kind.TERM:
            return f"ontology-{slugify(path)}"
        case Kind.ORIGINAL:
            return None
        case _:
            return f"{urn.kind.value}-{slugify(path)}"


def document_urn(source_id: str, native_id: str, file_id: str | None = None) -> Urn:
    """`urn:minetl:document:<country>/<scope>/<dataset>/<native-id>[/<file-id>]`: a catalogue record, or one of its
    files."""
    tail = slugify(native_id) + (f"/{slugify(file_id)}" if file_id else "")
    return Urn(kind=Kind.DOCUMENT, id=f"{source_id_to_path(source_id)}/{tail}")


def source_of_document(urn: Urn) -> str:
    """The machine id of the source whose catalogue lists a document."""
    if urn.kind is not Kind.DOCUMENT:
        raise IdError(f"{urn} is not a document")
    return path_to_source_id("/".join(urn.id.split("/")[:3]))
