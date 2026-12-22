"""The prints recipe (catalog/minetl/prints/): which variants a sheet gets, their colours, the style cards and how the
style variants are grouped into model calls. All of it is data; no variant or style is named in Python."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from minetl.core.errors import FacetFailedError


class Variant(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(pattern=r"^[a-z0-9-]+$")
    label: str
    kind: str = Field(pattern=r"^(colour|style)$")
    order: int = Field(ge=0)
    style: str | None = None  # a style card, styles/<style>.yaml
    colours: dict[str, str] | None = None  # paper, ink, accent, grid
    weights: dict[str, float] = Field(default_factory=lambda: {})  # layer -> stroke added, in canvas units
    heat: int | None = None
    model: str | None = None
    call: str | None = None  # the model call this style variant is asked in


class PrintSize(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    dpi: int
    long_px: int
    short_px: int


class Recipe(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    style_version: str
    print: PrintSize
    preview_width: int
    heat: dict[int, str]  # level -> the instruction it stands for
    variants: tuple[Variant, ...]
    styles: dict[str, Any] = Field(default_factory=lambda: {})  # style id -> card, as written

    def colour_variants(self) -> list[Variant]:
        return sorted((v for v in self.variants if v.kind == "colour"), key=lambda v: v.order)

    def style_variants(self) -> list[Variant]:
        return sorted((v for v in self.variants if v.kind == "style"), key=lambda v: v.order)

    def calls(self) -> dict[str, list[dict[str, Any]]]:
        """Each model call and the style cards asked in it."""
        out: dict[str, list[dict[str, Any]]] = {}
        for v in self.style_variants():
            out.setdefault(str(v.call), []).append(
                {
                    "variant": v.key,
                    "label": v.label,
                    "heat": v.heat,
                    "heat_instruction": self.heat.get(v.heat) if v.heat is not None else None,
                    "card": self.styles[str(v.style)],
                }
            )
        return out


def _texts(table: pa.Table) -> dict[str, str]:
    """A catalogue binding: file name (without suffix) -> text."""
    rows = cast("list[Mapping[str, str]]", table.to_pylist())
    return {r["file"].rsplit(".", 1)[0]: r["text"] for r in rows}


def load_recipe(recipe: pa.Table, styles: pa.Table) -> Recipe:
    texts = list(_texts(recipe).values())
    if len(texts) != 1:
        raise FacetFailedError(f"the recipe binding must be exactly one file, got {len(texts)}")
    cards = {name: yaml.safe_load(text) for name, text in _texts(styles).items()}
    try:
        out = Recipe.model_validate({**cast("dict[str, Any]", yaml.safe_load(texts[0])), "styles": cards})
    except ValidationError as exc:
        first = exc.errors()[0]
        raise FacetFailedError(f"the prints recipe: {'.'.join(map(str, first['loc']))}: {first['msg']}") from None
    keys = [v.key for v in out.variants]
    if len(set(keys)) != len(keys):
        raise FacetFailedError("the prints recipe repeats a variant key")
    for v in out.variants:
        if v.kind == "style" and (v.style not in out.styles or v.call is None):
            raise FacetFailedError(f"style variant {v.key!r} needs a style card and a call")
        if v.kind == "colour" and v.colours is None:
            raise FacetFailedError(f"colour variant {v.key!r} needs colours")
    return out
