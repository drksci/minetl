"""These repeat `contracts`' names only because the frozen pipeline imports `connectors`, and a change under
`contracts` starts no live build; at the cutover this module is deleted and `connectors` import `contracts`."""

from __future__ import annotations

from enum import StrEnum


class Storage(StrEnum):
    """`contracts.types.Storage`: whether a source's bytes are kept, only pointed to, or never stored."""

    KEEP = "keep"
    REFERENCE = "reference"
    NEVER = "never"


class Part(StrEnum):
    """`contracts.states.Part`: what a page holds of its table."""

    ROWS = "rows"
    GEOMETRY = "geometry"
