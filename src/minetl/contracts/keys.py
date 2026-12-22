"""Identity and hashes (NAMING.md section 3): SHA-256 over RFC 8785 canonical JSON, hex or unpadded base32.

Only what Web Crypto has is used, so a Worker or a browser can compute the same values. No key holds a time, a run,
a machine path, a version or a scope.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from minetl.contracts.errors import ContractError
from minetl.contracts.names import check_name, check_sha256, check_source_id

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
        return r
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
        keys = list(value)
        if not all(isinstance(k, str) for k in keys):
            raise ContractError("canonical JSON object keys are strings")
        for i, k in enumerate(sorted(keys, key=lambda s: s.encode("utf-16-be"))):  # RFC 8785: UTF-16 code units
            if i:
                out.append(",")
            out.append(json.dumps(k, ensure_ascii=False))
            out.append(":")
            _write(value[k], out)
        out.append("}")
    elif isinstance(value, (list, tuple)):
        out.append("[")
        for i, v in enumerate(value):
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
    return "".join(out).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def base32(data: bytes) -> str:
    """RFC 4648 base32, lower case, unpadded."""
    return base64.b32encode(data).decode("ascii").rstrip("=").lower()


def unit_id(source: str, resource: str, kind: str, ident: str) -> str:
    """`<source>/<resource>/<kind>:<range or name>`: what a unit covers, never its position in a listing."""
    if not ident or any(c in ident for c in "\n\r\t ") or "/" in ident:
        raise ContractError(f"unit identifier {ident!r} is empty or holds whitespace or '/'")
    return f"{check_source_id(source)}/{check_name(resource, 'resource')}/{check_name(kind, 'unit kind')}:{ident}"


def row_hash(row: Mapping[str, Any]) -> str:
    """SHA-256 of a row as canonical JSON. Bytes (geometry as WKB) are passed as lower-case hex text by the caller."""
    return sha256_hex(jcs(row))


def cell_id(facet: str, id: str, property: str) -> str:  # noqa: A002 - the contract's own words
    """`<facet>/<id>/<property>`."""
    if not id:
        raise ContractError("a cell id needs a row id")
    return f"{check_name(facet, 'facet')}/{id}/{check_name(property, 'property')}"


def input_hash(inputs: Iterable[str], params: Any = None) -> str:
    """What a producer read: SHA-256 of `{inputs, params}` with the input hashes sorted, so order is never an input."""
    hashes = sorted(inputs)
    for h in hashes:
        check_sha256(h)
    return sha256_hex(jcs({"inputs": hashes, "params": params}))


def params_hash(params: Any) -> str:
    return sha256_hex(jcs(params))


def snapshot_id(source: str, units: Iterable[tuple[str, str]], params: Any = None) -> str:
    """First 26 base32 characters of SHA-256 of `{source, units, params}`, the units sorted by id."""
    pairs = sorted([u, check_sha256(h)] for u, h in units)
    digest = hashlib.sha256(jcs({"source": check_source_id(source), "units": pairs, "params": params})).digest()
    return base32(digest)[:26]
