"""Every variant of one sheet as SVG, print PNG and WebP preview (docs/minetl/PRINTS.md). Pure: the same drawing,
sheet, tuning answer, recipe and `RENDERER_VERSION` give the same bytes. Storing them is the caller's."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from minetl.facets.dossier.print_assemble import Fonts, assemble
from minetl.facets.dossier.print_compose import Sheet, compose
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
class Poster:
    variant: Variant
    svg: bytes
    png: bytes
    webp: bytes
    row: dict[str, Any]  # the `dossier_prints` columns that this rendering decides


def render_key(layers: str, sheet: Sheet, recipe: Recipe, variant: Variant, tuning: Mapping[str, Any] | None) -> str:
    """What one poster is memoised by: everything it is made from."""
    body = json.dumps(
        [hashlib.sha256(layers.encode()).hexdigest(), sheet.__dict__, variant.key, tuning, recipe.style_version,
         RENDERER_VERSION],  # fmt: skip
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(body.encode()).hexdigest()


def rasterise(svg: str, width: int) -> bytes:
    """A PNG `width` pixels wide, by resvg; the poster's text is outlines, so no system font is read."""
    import resvg_py

    return bytes(resvg_py.svg_to_bytes(svg_string=svg, width=width, skip_system_fonts=True))


def preview(png: bytes, width: int, quality: int = 86) -> tuple[bytes, int, int]:
    """The WebP preview `width` pixels wide."""
    Image.MAX_IMAGE_PIXELS = 400_000_000
    with Image.open(io.BytesIO(png)) as im:
        height = round(im.height * width / im.width)
        small = im.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    small.save(out, format="WEBP", quality=quality, method=5)
    return out.getvalue(), width, height


def render(
    layers: str, sheet: Sheet, recipe: Recipe, variant: Variant, tuning: Mapping[str, Any] | None,
    model: str | None, assets: Assets,
) -> Poster:  # fmt: skip
    """One variant. `tuning` is the sheet's answer and `model` the model that gave it, or both None."""
    made = compose(layers, sheet, recipe, variant, tuning)
    style = recipe.styles[variant.style]
    svg = assemble(made.svg, made.canvas, sheet.credit, assets.mark_svg, assets.fonts, style.credit_font,
                   recipe.footer.height, recipe.footer.margin)  # fmt: skip
    width, height = recipe.print.pixels(made.orientation)
    png = rasterise(svg, width)
    with Image.open(io.BytesIO(png)) as im:
        width, height = im.size
    webp, preview_w, preview_h = preview(png, recipe.preview.width)
    body = svg.encode()
    row: dict[str, Any] = {
        "variant": variant.key, "label": variant.label, "variant_kind": variant.kind, "order": variant.order,
        "svg_sha256": hashlib.sha256(body).hexdigest(),
        "print_sha256": hashlib.sha256(png).hexdigest(), "print_w": width, "print_h": height,
        "preview_sha256": hashlib.sha256(webp).hexdigest(), "preview_w": preview_w, "preview_h": preview_h,
        "style_version": recipe.style_version, "renderer_version": RENDERER_VERSION,
        "tuning_basis": f"model:{model}" if made.tuned and model else "rule:defaults",
        "print_size": recipe.print.size, "print_dpi": recipe.print.dpi, "orientation": made.orientation,
        "heat": variant.heat, "palette": json.dumps(made.palette, sort_keys=True),
    }  # fmt: skip
    return Poster(variant, body, png, webp, row)


def render_sheet(
    layers: str, sheet: Sheet, recipe: Recipe, tuning: Mapping[str, Any] | None, model: str | None, assets: Assets
) -> Iterator[Poster]:
    """Every variant of the recipe, in display order, one at a time (a print is large)."""
    for variant in recipe.ordered():
        yield render(layers, sheet, recipe, variant, tuning, model, assets)
