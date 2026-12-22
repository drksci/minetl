"""The prints recipe and its style cards (catalog/minetl/prints/): which variants a sheet gets, their colours, type,
layout and title fragments. All of it is data; no variant or style is named in Python."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, cast

import pyarrow as pa
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from minetl.core.errors import FacetFailedError

ROLES = ("paper", "line", "line2", "accent", "grid")
PAINTED = ("grid", "fine", "heavy", "dash", "text")
PAPER_MM = {"A4": (210, 297), "A3": (297, 420), "A2": (420, 594), "A1": (594, 841)}  # ISO 216, short and long


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Canvas(_Data):
    landscape: tuple[int, int]
    portrait: tuple[int, int]


class PrintSize(_Data):
    size: str
    dpi: int
    sizes: tuple[str, ...] = ()  # the sizes the print is good for

    def pixels(self, orientation: str) -> tuple[int, int]:
        short, long = (round(mm / 25.4 * self.dpi) for mm in PAPER_MM[self.size])
        return (long, short) if orientation == "landscape" else (short, long)


class Preview(_Data):
    width: int


class Footer(_Data):
    height: float
    margin: float


class Achromatic(_Data):
    dark: str
    light: str


class Heat(_Data):
    name: str
    means: str


class Variant(_Data):
    key: str = Field(pattern=r"^[a-z0-9-]+$")
    label: str
    kind: Literal["colour", "style"]
    order: int = Field(ge=0)
    style: str  # a style card, styles/<style>.yaml
    colours: dict[str, str] | Literal["style"]  # its own, or the style's (tuned within its palette)
    heat: int


class Fragment(_Data):
    heat: tuple[int, ...]
    svg: str


class Block(_Data):
    w: float
    h: float


class Style(_Data):
    id: str
    label: str
    design_file: str | None = None
    about: str = ""
    accent: str = ""
    fonts: tuple[str, ...]
    credit_font: str
    margin: float
    join: str
    stroke: dict[str, float]  # layer -> width added to the traced line, source pixels
    palette: dict[str, list[str]] = Field(default_factory=lambda: {})
    defaults: dict[str, str]
    title: Block
    fragments: tuple[Fragment, ...]

    @model_validator(mode="after")
    def _complete(self) -> Style:
        missing = [r for r in ROLES if r not in self.defaults] + [x for x in PAINTED if x not in self.stroke]
        if missing:
            raise ValueError(f"style {self.id!r} lacks {missing}")
        return self


class Recipe(_Data):
    style_version: str
    canvas: Canvas
    print: PrintSize
    preview: Preview
    footer: Footer
    text: Achromatic
    model: str
    heat: dict[int, Heat]
    variants: tuple[Variant, ...]
    styles: dict[str, Style]

    @model_validator(mode="after")
    def _whole(self) -> Recipe:
        keys = [v.key for v in self.variants]
        if len(set(keys)) != len(keys):
            raise ValueError("a variant key is repeated")
        unknown = sorted({v.style for v in self.variants} - set(self.styles))
        if unknown:
            raise ValueError(f"no style card for {unknown}")
        if self.print.size not in PAPER_MM:
            raise ValueError(f"unknown paper size {self.print.size!r}")
        return self

    def ordered(self) -> list[Variant]:
        return sorted(self.variants, key=lambda v: v.order)

    def asked(self) -> list[dict[str, Any]]:
        """What the model is told of each style variant."""
        out: list[dict[str, Any]] = []
        for v in self.ordered():
            if v.kind == "style":
                s = self.styles[v.style]
                out.append({"variant": v.key, "label": s.label, "about": s.about, "heat": v.heat,
                            "accent": s.accent, "palette": s.palette})  # fmt: skip
        return out


def _texts(table: pa.Table) -> list[str]:
    return [r["text"] for r in cast("list[Mapping[str, str]]", table.to_pylist())]


def read_recipe(catalog_dir: Path) -> Recipe:
    """The recipe and its style cards as they are in the catalogue."""
    base = catalog_dir / "minetl" / "prints"

    def table(paths: list[Path]) -> pa.Table:
        return pa.Table.from_pydict({"text": [p.read_text() for p in paths]})

    return load_recipe(table([base / "recipe.yaml"]), table(sorted((base / "styles").glob("*.yaml"))))


def load_recipe(recipe: pa.Table, styles: pa.Table) -> Recipe:
    """From two catalogue bindings: the recipe file and every style card."""
    texts = _texts(recipe)
    if len(texts) != 1:
        raise FacetFailedError(f"the recipe binding must be exactly one file, got {len(texts)}")
    try:
        cards = [Style.model_validate(yaml.safe_load(t)) for t in _texts(styles)]
        body = cast("dict[str, Any]", yaml.safe_load(texts[0]))
        return Recipe.model_validate({**body, "styles": {c.id: c for c in cards}})
    except ValidationError as exc:
        first = exc.errors()[0]
        raise FacetFailedError(f"the prints recipe: {'.'.join(map(str, first['loc']))}: {first['msg']}") from None
