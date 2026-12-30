"""Identity and hashes (NAMING.md section 3): SHA-256 over RFC 8785 canonical JSON, hex or unpadded base32.

Only what Web Crypto has is used, so a Worker or a browser can compute the same values. No key holds a time, a run,
a machine path, a version or a scope.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast

from minetl.contracts.errors import ContractError
from minetl.contracts.names import check_name, check_sha256, check_source_id
from minetl.contracts.types import UnifyTable

JSON = None | bool | int | float | str | Sequence[Any] | Mapping[str, Any]


def _number(x: float) -> str:
    """A float as ECMAScript `Number.prototype.toString` writes it, which is what RFC 8785 requires."""
    if math.isnan(x) or math.isinf(x):
        raise ContractError("NaN and infinity have no canonical JSON form")
    if x == 0:
        return "0"
    if x == int(x) and abs(x) < 2**53:  # exact; larger values keep the shortest round-trip digits below
        return str(int(x))
    r = repr(x)
    if "e" not in r and "E" not in r:
        return r.removesuffix(".0")  # an integral float at or above 2^53: ECMAScript writes no fraction
    mantissa, _, exp = r.partition("e")
    e = int(exp)
    digits = mantissa.replace("-", "").replace(".", "")
    sign = "-" if x < 0 else ""
    point = len(mantissa.replace("-", "").split(".")[0]) + e  # position of the decimal point in `digits`
    if -6 < point <= 21:  # ECMAScript writes these without an exponent
        if point <= 0:
            return f"{sign}0.{'0' * -point}{digits}"
        if point >= len(digits):
            return f"{sign}{digits}{'0' * (point - len(digits))}"
        return f"{sign}{digits[:point]}.{digits[point:]}"
    lead, rest = digits[0], digits[1:]
    e10 = point - 1
    return f"{sign}{lead}{'.' + rest if rest else ''}e{'+' if e10 > 0 else '-'}{abs(e10)}"


def _write(value: Any, out: list[str]) -> None:
    if value is None:
        out.append("null")
    elif value is True:
        out.append("true")
    elif value is False:
        out.append("false")
    elif isinstance(value, int):
        if abs(value) > 2**53:
            raise ContractError(f"integer {value} is beyond 2^53 and has no exact canonical JSON form; pass it as text")
        out.append(str(value))
    elif isinstance(value, float):
        out.append(_number(value))
    elif isinstance(value, str):
        out.append(json.dumps(value, ensure_ascii=False))
    elif isinstance(value, Mapping):
        out.append("{")
        mapping = cast("Mapping[object, Any]", value)
        keys = list(mapping)
        if not all(isinstance(k, str) for k in keys):
            raise ContractError("canonical JSON object keys are strings")
        ordered = sorted(
            cast("list[str]", keys), key=lambda s: s.encode("utf-16-be", "surrogatepass")
        )  # RFC 8785: code units
        for i, k in enumerate(ordered):
            if i:
                out.append(",")
            out.append(json.dumps(k, ensure_ascii=False))
            out.append(":")
            _write(mapping[k], out)
        out.append("}")
    elif isinstance(value, (list, tuple)):
        out.append("[")
        for i, v in enumerate(cast("Sequence[Any]", value)):
            if i:
                out.append(",")
            _write(v, out)
        out.append("]")
    else:
        raise ContractError(f"{type(value).__name__} has no canonical JSON form")


def jcs(value: Any) -> bytes:
    """RFC 8785 canonical JSON, UTF-8."""
    out: list[str] = []
    _write(value, out)
    try:
        return "".join(out).encode("utf-8")
    except UnicodeEncodeError:
        raise ContractError("a lone surrogate has no canonical JSON form") from None


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def base32(data: bytes) -> str:
    """RFC 4648 base32, lower case, unpadded."""
    return base64.b32encode(data).decode("ascii").rstrip("=").lower()


def unit_id(source: str, resource: str, kind: str, ident: str) -> str:
    """`<source>/<resource>/<kind>:<range or name>`: what a unit covers. A file is
    named by the publisher's id. A page is named by its place in the listing, so its id names no record."""
    if not ident or any(c in ident for c in "\n\r\t ") or "/" in ident:
        raise ContractError(f"unit identifier {ident!r} is empty or holds whitespace or '/'")
    return f"{check_source_id(source)}/{check_name(resource, 'resource')}/{check_name(kind, 'unit kind')}:{ident}"


def plain(value: Any) -> Any:
    """A cell as the JSON value that is hashed: a time or date as ISO 8601 text, bytes (geometry as WKB) as lower-case
    hex text, an integer beyond 2^53 or a decimal as decimal text (a
    decimal keeps the scale it is stored with). Everything else is itself. One rule for every row hash."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(cast("bytes | bytearray | memoryview[int]", value)).hex()
    if isinstance(value, int) and not isinstance(value, bool) and abs(value) > 2**53:
        return str(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, Mapping):
        return {k: plain(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def row_hash(row: Mapping[str, Any]) -> str:
    """SHA-256 of a row as canonical JSON, each cell through `plain`."""
    return sha256_hex(jcs(plain(row)))


# what a record id percent-encodes: a fixed set, so that no version of Unicode changes an id. In a key: the controls,
# every space and invisible mark, and what would end a part, a key or the URN
_ENCODED = re.compile(r"[\x00-\x20#%/?@|\x7f-\xa0\u1680\u2000-\u200f\u2028-\u202f\u205f-\u206f\u3000\ufeff]")
_NOT_IN_KEY_SPACE = re.compile(r"[\x00-\x20@\x7f-\xa0\u1680\u2000-\u200f\u2028-\u202f\u205f-\u206f\u3000\ufeff]")
_SURROGATE = re.compile(r"[\ud800-\udfff]")

# the columns that say which row of a unify table this is: its `id` is their hash
UNIFY_KEYS: Mapping[UnifyTable, tuple[str, ...]] = {
    UnifyTable.LINK: ("from_id", "relation", "of", "to_id", "reference", "method"),
    UnifyTable.CELL: ("thing_id", "property", "of", "statement_id"),
    UnifyTable.MAPPING: ("subject_id", "block", "predicate_id", "object_id", "of", "part"),
    UnifyTable.CHECK: ("name", "subject"),
}


def _key_part(part: str) -> str:
    """A publisher's key as one part of a URN, what `_ENCODED` names percent-encoded as UTF-8."""
    if not part:
        raise ContractError("a record id needs a key with no empty part")
    return _ENCODED.sub(lambda c: "".join(f"%{b:02X}" for b in c[0].encode()), part)


def record_id(kind: str, key_space: str, *key: str) -> str:
    """`urn:minetl:<kind>:<key space>/<key>`: one publisher's row about one thing. A key of several columns is its
    parts joined by `|`. A key space may hold `/` (a document is one), so the key never does."""
    if not key:
        raise ContractError("a record id needs a key")
    if any(_SURROGATE.search(text) for text in (key_space, *key)):
        raise ContractError("a lone surrogate is not text and has no record id")
    if not key_space or key_space.strip("/") != key_space or _NOT_IN_KEY_SPACE.search(key_space):
        raise ContractError(f"key space {key_space!r} is empty, holds a space or '@', or starts or ends with '/'")
    return f"urn:minetl:{check_name(kind, 'kind')}:{key_space}/{'|'.join(map(_key_part, key))}"


def unify_id(table: str, row: Mapping[str, Any]) -> str:
    """The `id` of a row of `link`, `cell`, `mapping` or `check`: SHA-256 of its key columns as canonical JSON, a
    column with no value as null."""
    columns = UNIFY_KEYS.get(cast("UnifyTable", table))
    if columns is None:
        raise ContractError(f"the id of a row of {table!r} is not the hash of its columns")
    return row_hash({c: row.get(c) for c in columns})


def cell_id(facet: str, id: str, property: str) -> str:
    """`<facet>/<id>/<property>`."""
    if not id:
        raise ContractError("a cell id needs a row id")
    return f"{check_name(facet, 'facet')}/{id}/{check_name(property, 'property')}"


def input_hash(inputs: Mapping[str, str], params: Any = None) -> str:
    """What a producer read: SHA-256 of `{inputs, params}`, the inputs as name -> content hash. Canonical JSON sorts
    the names, so order is never an input, and two inputs that swap contents give a different hash."""
    for h in inputs.values():
        check_sha256(h)
    return sha256_hex(jcs({"inputs": dict(inputs), "params": params}))


def params_hash(params: Any) -> str:
    return sha256_hex(jcs(params))


def snapshot_id(source: str, units: Iterable[tuple[str, str]], params: Any = None, parent: str | None = None) -> str:
    """First 26 base32 characters of SHA-256 of `{source, parent, units, params}`, the units sorted by id. The parent
    is part of it, so content that returns after a change is a new snapshot and the chain has one newest end."""
    pairs = sorted([u, check_sha256(h)] for u, h in units)
    record = {"source": check_source_id(source), "parent": parent, "units": pairs, "params": params}
    return base32(hashlib.sha256(jcs(record)).digest())[:26]
