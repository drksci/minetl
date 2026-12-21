"""Logical identifiers (docs/SPEC-IDS.md): one grammar, a parser, and the mappings to the
keys already in the tables. Pure functions; no I/O."""

from __future__ import annotations

import base64
import hashlib
import re
from typing import NamedTuple

# kind -> (min segments, max segments) after the kind
KINDS: dict[str, tuple[int, int]] = {
    "site": (1, 1),  # ama://site/2t645rto4x
    "source": (2, 2),  # ama://source/au-qld/minocc
    "record": (
        3,
        4,
    ),  # ama://record/au-qld/minocc/<native id> (3: a site record alias) or .../<product>/<table>/<_row> (4)
    "feature": (3, 3),
    "tenement": (3, 3),
    "activity": (4, 5),  # ama://activity/au-qld/<product>/<table>/<_row>[/<emit key>] (SPEC-MODEL 2.1)
    "measure": (4, 5),  # likewise
    "party": (2, 2),  # ama://party/au-qld/<name key>
    "place": (3, 3),  # ama://place/au-qld/<place kind>/<key>
    "resource": (3, 5),  # ama://resource/au/ga/magnetics-tmi[/layer...]
    "doc": (3, 6),  # ama://doc/au-qld/qdex/cr12345[/p17[/fig2]]
    "artifact": (2, 2),  # ama://artifact/sha256/<64 hex>
    "analysis": (2, 8),  # ama://analysis/<component>/<subject path>@<version>
    "card": (2, 8),  # ama://card/<subject kind>/<subject path>@<n>
    "map": (2, 2),  # ama://map/au/001
    "book": (2, 2),
    "dataset": (1, 3),  # ama://dataset/ama/sites@<edition>
    "term": (2, 2),  # ama://term/commodity/au
    "model": (1, 3),
}
# First segments used by storage locations (SPEC section 8). Disjoint from KINDS by test.
STORAGE_LAYERS = frozenset(
    {"raw", "bronze", "silver", "gold", "manifests", "derived", "documents", "rasters", "publications", "work"}
)

SEGMENT = r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?"
VERSION = r"[a-z0-9][a-z0-9.+_-]{0,63}"
_ID = re.compile(rf"^ama://(?P<kind>[a-z]+)/(?P<path>{SEGMENT}(?:/{SEGMENT})*)(?:@(?P<version>{VERSION}))?$")
MAX_LENGTH = 255
JURISDICTION = re.compile(r"^[a-z]{2}(?:-[a-z0-9]{1,3})?$")  # ISO 3166-1 alpha-2, optional 3166-2 part


class Id(NamedTuple):
    kind: str
    segments: tuple[str, ...]
    version: str | None

    def __str__(self) -> str:
        return f"ama://{self.kind}/{'/'.join(self.segments)}" + (f"@{self.version}" if self.version else "")

    @property
    def logical(self) -> "Id":
        """The id without its version: the thing, not a release of it."""
        return Id(self.kind, self.segments, None)


def parse(text: str) -> Id:
    if len(text) > MAX_LENGTH:
        raise ValueError(f"id longer than {MAX_LENGTH} characters")
    m = _ID.match(text)
    if not m:
        raise ValueError(f"not a valid ama id: {text!r}")
    kind, segments = m["kind"], tuple(m["path"].split("/"))
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    lo, hi = KINDS[kind]
    if not lo <= len(segments) <= hi:
        raise ValueError(f"{kind} takes {lo} to {hi} segments, got {len(segments)}")
    if kind in {
        "source",
        "record",
        "feature",
        "tenement",
        "resource",
        "doc",
        "map",
        "book",
        "activity",
        "measure",
        "party",
        "place",
    } and not JURISDICTION.match(segments[0]):
        raise ValueError(f"first segment of a {kind} id must be a jurisdiction such as 'au' or 'au-qld'")
    if kind == "artifact" and not (segments[0] == "sha256" and re.fullmatch(r"[0-9a-f]{64}", segments[1])):
        raise ValueError("artifact ids are ama://artifact/sha256/<64 hex characters>")
    return Id(kind, segments, m["version"])


def is_valid(text: str) -> bool:
    try:
        parse(text)
        return True
    except ValueError:
        return False


def slug(native: str) -> str:
    """Normalise an upstream id into one segment: lower case, runs of other characters to '-'.
    The original is always kept beside it in a `native_id` column, so this may lose detail."""
    s = re.sub(r"[^a-z0-9._]+", "-", native.strip().lower()).strip("-._")
    if not s:
        raise ValueError("empty id")
    return s if len(s) <= 64 else s[:51].rstrip("-._") + "-" + mint(native, length=12)


def table_segment(name: str) -> str:
    """A staged table id as one id segment (SPEC-MODEL 2.1): the last path segment of the table id (an Access table
    is `<file>/<table>`), lower-cased, every character outside [a-z0-9._-] replaced by '-' (`Company reports` ->
    `company-reports`). Not shortened: a table id is short."""
    last = name.rsplit("/", 1)[-1]
    s = re.sub(r"[^a-z0-9._-]", "-", last.lower()).strip("-._")
    if not s:
        raise ValueError("empty table id")
    return s


def row_segment(row: str) -> str:
    """A staged `_row` value as one id segment: lower-cased, other characters to '-'. A value that had to change gets
    a short hash of the original, so two different rows never share a segment."""
    s = re.sub(r"[^a-z0-9._-]", "-", row.lower()).strip("-._")
    if s != row or not s or len(s) > 63:
        h = hashlib.sha256(row.encode()).hexdigest()[:8]
        s = (s[:50].strip("-._") + "-" + h) if s else h
    return s


def mint(*parts: str, length: int = 10) -> str:
    """Deterministic id for a thing with no stable upstream id: base32 of sha1 of its
    normalised defining parts. Same inputs, same id, on any machine."""
    digest = hashlib.sha1("\x1f".join(p.strip() for p in parts).encode()).digest()
    return base64.b32encode(digest).decode().lower()[:length]


# ---- mappings to keys already in the data ---------------------------------------------


def site(ama_id: str) -> Id:
    """'AMA-2T645RTO4X' <-> ama://site/2t645rto4x"""
    if not re.fullmatch(r"AMA-[A-Z2-7]{10}", ama_id):
        raise ValueError(f"not an ama_id: {ama_id!r}")
    return Id("site", (ama_id[4:].lower(),), None)


def ama_id(i: Id) -> str:
    assert i.kind == "site"
    return "AMA-" + i.segments[0].upper()


def source(source_id: str) -> Id:
    """'au_qld_minocc' <-> ama://source/au-qld/minocc ; 'au_nat_mineview' <-> ama://source/au/mineview"""
    country, region, *rest = source_id.split("_")
    if not rest:
        raise ValueError(f"not a source_id: {source_id!r}")
    return Id("source", (country if region == "nat" else f"{country}-{region}", "-".join(rest)), None)


def source_id(i: Id) -> str:
    assert i.kind == "source"
    j = i.segments[0].split("-")
    return "_".join([j[0], j[1] if len(j) > 1 else "nat", i.segments[1].replace("-", "_")])


def artifact(data: bytes) -> Id:
    return Id("artifact", ("sha256", hashlib.sha256(data).hexdigest()), None)


MAX_SITE_SLUG = 90  # characters of description before the id


def site_slug(region: str = "", name: str = "", features: tuple[str, ...] | list[str] = ()) -> str:
    """The descriptive part of a site URL: region, site name, then up to three notable
    features (commodity, working or feature types), each slugged, de-duplicated, and cut
    whole-word to fit. Decoration only: the router reads the trailing id and nothing else."""
    words: list[str] = []
    for part in [region, name, *list(features)[:3]]:
        for w in re.sub(r"[^a-z0-9]+", "-", (part or "").lower()).strip("-").split("-"):
            if w and w not in words:
                words.append(w)
    out = ""
    for w in words:
        if len(out) + len(w) + (1 if out else 0) > MAX_SITE_SLUG:
            break
        out += ("-" if out else "") + w
    return out


def site_permalink(i: Id, description: str = "") -> str:
    """The canonical page URL (SPEC-PERMALINKS): one hyphenated segment at the site root,
    `/dossier-ama-<region>-<site name>-<features>-<id>`, the id last (or before `-v<n>`).
    `description` is `site_slug(...)` built from current data; any other description, or
    none, is a valid request that redirects to this form."""
    assert i.kind == "site"
    return f"/dossier-ama-{description + '-' if description else ''}{i.segments[0]}" + (
        f"-v{i.version}" if i.version else ""
    )


def from_site_permalink(path: str) -> Id:
    """Read the id back from a flat URL; the slug is decoration. Older forms
    (`/dossier-ama/<slug>-<id>`, `/dossier-ama/site/<slug>-<id>`) are accepted too, so their redirects can be built."""
    last = path.rstrip("/").rsplit("/", 1)[-1]
    m = re.fullmatch(r"(?:.*-)?([a-z2-7]{10})(?:-v(\d+))?", last)
    if not m:
        raise ValueError(f"not a site page URL: {path!r}")
    return Id("site", (m[1],), m[2])
