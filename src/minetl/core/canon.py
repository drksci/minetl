"""Canonical bytes: one way to write JSON, so identical inputs give identical files (ARCHITECTURE section 12)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel


def to_jsonable(value: BaseModel | dict[str, Any] | list[Any]) -> Any:
    return value.model_dump(mode="json") if isinstance(value, BaseModel) else value


def canonical_json(value: BaseModel | dict[str, Any] | list[Any]) -> bytes:
    """Sorted keys, two-space indent, UTF-8, one trailing newline. No timestamps are added here."""
    return (json.dumps(to_jsonable(value), sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(value: BaseModel | dict[str, Any] | list[Any]) -> str:
    """SHA-256 of the canonical JSON of a value."""
    return sha256_hex(canonical_json(value))
