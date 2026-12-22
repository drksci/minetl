"""The mechanical naming rules of NAMING.md section 1, as checks the catalogue loader and the path builders share."""

from __future__ import annotations

import re

from minetl.contracts.errors import ContractError

_SNAKE = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")
_SOURCE = re.compile(r"[a-z]{2}(_[a-z0-9]+){2,}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_PARTITION = re.compile(r"all|h3r\d{1,2}-[0-9a-f]{15}|t\d{4}(-\d{2}){0,2}|[a-z]{2}(_[a-z0-9]+){2,}")
_EXT = re.compile(r"[a-z0-9]{1,8}")
_EDITION = re.compile(r"\d{4}-\d{2}-\d{2}\.\d+")


def check_name(value: str, what: str = "name") -> str:
    """A facet, property, resource or producer name: lower-case snake case, starting with a letter."""
    if not _SNAKE.fullmatch(value):
        raise ContractError(f"{what} {value!r} is not lower-case snake case (NAMING.md section 1)")
    return value


def check_source_id(value: str) -> str:
    """`<country>_<region>_<name>`, e.g. `au_qld_minocc`."""
    if not _SOURCE.fullmatch(value):
        raise ContractError(f"source id {value!r} is not <country>_<region>_<name> (NAMING.md section 1)")
    return value


def check_sha256(value: str) -> str:
    if not _HEX64.fullmatch(value):
        raise ContractError(f"{value!r} is not 64 lower-case hex digits")
    return value


def check_partition(value: str) -> str:
    """A source id, `h3r<res>-<cell>`, `all`, or the reserved `t<period>`; never `key=value`."""
    if not _PARTITION.fullmatch(value):
        raise ContractError(f"partition {value!r} is not a source id, h3r<res>-<cell>, all or t<period>")
    return value


def check_ext(value: str) -> str:
    if not _EXT.fullmatch(value):
        raise ContractError(f"file extension {value!r} is not 1 to 8 lower-case letters or digits")
    return value


def check_edition(value: str) -> str:
    if not _EDITION.fullmatch(value):
        raise ContractError(f"edition {value!r} is not <UTC date>.<n>")
    return value


def check_version(value: int) -> int:
    if value < 1:
        raise ContractError(f"version {value} is not a positive integer")
    return value
