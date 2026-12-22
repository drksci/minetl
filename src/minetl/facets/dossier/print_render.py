"""The two narrow steps from a sheet's drawing to its posters (docs/minetl/PRINTS.md): `artwork` composes one variant
as a finished SVG, `pictures` rasters it. Pure: the same drawing, sheet, tuning answer, recipe and `RENDERER_VERSION`
give the same bytes. Storing them is the caller's."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from minetl.facets.dossier.print_assemble import Fonts, assemble
from minetl.facets.dossier.print_compose import Composed, Sheet, compose
from minetl.facets.dossier.print_recipe import Recipe, Variant

RENDERER_VERSION = "1"


@dataclass(frozen=True)
class Assets:
    """The vendored fonts and mark (catalog/minetl/prints/)."""

    fonts: Fonts
    mark_svg: str

    @classmethod
    def load(cls, catalog_dir: Path) -> Assets:
        base = catalog_dir / "minetl" / "prints"
        return cls(Fonts(base / "fonts"), (base / "drksci-mark.svg").read_text())


@dataclass(frozen=True)
class Pictures:
    png: bytes
    print_w: int
    print_h: int
    webp: bytes
    preview_w: int
    preview_h: int


def artwork(
    layers: str, labels: Sequence[Any], sheet: Sheet, recipe: Recipe, variant: Variant,
    tuning: Mapping[str, Any] | None, assets: Assets,
) -> Composed:  # fmt: skip
    """One variant as a finished, self-contained SVG (`Composed.svg`). `labels` are the sheet's numbered lettering
    boxes, which the plan's own lettering layers stand in for until the renderer resets them."""
    made = compose(layers, sheet, recipe, variant, tuning)
    style = recipe.styles[variant.style]
    svg = assemble(made.svg, made.canvas, sheet.credit, assets.mark_svg, assets.fonts, style.credit_font,
                   recipe.footer.height, recipe.footer.margin)  # fmt: skip
    return Composed(**{**asdict(made), "svg": svg})


def pictures(svg: str, recipe: Recipe, orientation: str, quality: int = 86) -> Pictures:
    """The print PNG at the recipe's paper size and the WebP preview, by resvg; the poster's text is outlines, so no
    system font is read."""
    import resvg_py

    width, _ = recipe.print.pixels(orientation)
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=width, skip_system_fonts=True))
    Image.MAX_IMAGE_PIXELS = 400_000_000
    with Image.open(io.BytesIO(png)) as im:
        print_w, print_h = im.size
        preview_w = recipe.preview.width
        preview_h = round(print_h * preview_w / print_w)
        small = im.convert("RGB").resize((preview_w, preview_h), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    small.save(out, format="WEBP", quality=quality, method=5)
    return Pictures(png, print_w, print_h, out.getvalue(), preview_w, preview_h)


def render_key(
    layers: str, labels: Sequence[Any], sheet: Sheet, recipe: Recipe, variant: Variant, tuning: Mapping[str, Any] | None
) -> str:
    """What one poster is memoised by: everything it is made from, the whole recipe and its style card included."""
    body = json.dumps(
        [hashlib.sha256(layers.encode()).hexdigest(), labels, asdict(sheet), recipe.model_dump(mode="json"),
         variant.key, tuning, RENDERER_VERSION],  # fmt: skip
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(body.encode()).hexdigest()
