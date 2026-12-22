"""The prints facets on a small synthetic scan: cleaning and tracing, memoising, the recipe and colour variants."""

from __future__ import annotations

import io
import shutil
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest
from PIL import Image, ImageDraw

from minetl.core.errors import FacetFailedError
from minetl.facets.dossier import print_render, print_vectorise, prints
from minetl.facets.dossier.print_recipe import Recipe, load_recipe
from minetl.facets.executors import load_builtin
from minetl.facets.ports import RunContext
from minetl.facets.runner import check_spec
from minetl.facets.spec import load_facets

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
PRINTS = CATALOG / "minetl" / "prints"
TINY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60" width="100" height="60">'
    '<g id="fine" transform="translate(0,60) scale(0.1,-0.1)"><path d="M100 100 L900 100 L900 500z"/></g></svg>'
)
TEXT = print_render.Lettering("A Mine", "Long section", "1966", "Source: a report")


def scan() -> bytes:
    im = Image.new("L", (1600, 1000), 235)
    d = ImageDraw.Draw(im)
    for k in range(3):  # wavy workings: straight runs alone read as broken grid, not as the subject
        wave = [(x, 420 + 90 * k + 60 * np.sin(x / 22)) for x in range(500, 1100, 4)]
        d.line([(float(x), float(y)) for x, y in wave], fill=20, width=7, joint="curve")
    d.ellipse([740, 430, 830, 500], fill=15)
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


def recipe() -> Recipe:
    def table(files: list[Path]) -> pa.Table:
        return pa.Table.from_pydict({"file": [f.name for f in files], "text": [f.read_text() for f in files]})

    return load_recipe(table([PRINTS / "recipe.yaml"]), table(sorted((PRINTS / "styles").glob("*.yaml"))))


def test_cleaning_keeps_the_drawing() -> None:
    layers = print_vectorise.clean_layers(print_vectorise.grey_page(scan(), 1, 5200))
    assert tuple(layers) == print_vectorise.LAYERS
    assert layers["fine"].sum() + layers["heavy"].sum() > 1000


def test_a_blank_sheet_is_refused() -> None:
    with pytest.raises(FacetFailedError):
        print_vectorise.clean_layers(np.ones((400, 400), dtype=np.float32))


def test_a_missing_tracer_is_named() -> None:
    with pytest.raises(FacetFailedError, match="no-such-potrace"):
        print_vectorise.find_potrace("no-such-potrace")


@pytest.mark.skipif(shutil.which("potrace") is None, reason="the Potrace command line is not installed")
def test_vectorise_is_deterministic_and_layered() -> None:
    a, b = print_vectorise.vectorise(scan()), print_vectorise.vectorise(scan())
    assert a == b
    assert [f'<g id="{n}"' in a.svg for n in print_vectorise.LAYERS] == [True] * 4


class Objects:
    def get(self, path: str) -> bytes:
        return b"original"


def test_vectors_are_traced_once(monkeypatch: pytest.MonkeyPatch) -> None:
    traced: list[int] = []

    def fake(data: bytes, page: int, *, potrace: str) -> print_vectorise.Vector:
        traced.append(page)
        return print_vectorise.Vector(TINY, 100, 60)

    monkeypatch.setattr(print_vectorise, "vectorise", fake)
    monkeypatch.setattr(print_vectorise, "find_potrace", str)
    sheets = pa.Table.from_pylist(
        [
            {"source_sha256": "a" * 64, "page": 1, "eligible": True},
            {"source_sha256": "b" * 64, "page": 1, "eligible": False},
        ]
    )
    ctx = RunContext("dossier/print_vectors", CATALOG, datetime.now(UTC), objects=Objects())  # type: ignore[arg-type]
    first = prints.print_vectors(ctx, {"sites": sheets})
    again = prints.print_vectors(
        RunContext("dossier/print_vectors", CATALOG, ctx.now, objects=Objects(), prior=first),  # type: ignore[arg-type]
        {"sites": sheets},
    )
    assert (first.num_rows, again.num_rows, traced) == (1, 0, [1])


def test_each_style_variant_is_asked_in_one_call() -> None:
    r = recipe()
    asked = [card["variant"] for cards in r.calls().values() for card in cards]
    assert sorted(asked) == sorted(v.key for v in r.style_variants())


def test_colour_variants_render_to_print_and_preview() -> None:
    r = recipe()
    assets = print_render.Assets.load(CATALOG)
    svg = ""
    for variant in r.colour_variants():
        svg = print_render.compose_colour(TINY, variant, TEXT, assets)
        assert "<text" not in svg and variant.colours is not None and variant.colours["accent"] in svg
        assert print_render.print_size(svg, r.print) == (r.print.long_px, r.print.short_px)
    png = print_render.rasterise(svg, 707, 500)
    with Image.open(io.BytesIO(png)) as im:
        assert im.size == (707, 500)
    assert print_render.preview(png, 300)[1:] == (300, 212)


def test_print_facets_are_wired_and_jobs_fill_their_columns() -> None:
    load_builtin()
    specs = load_facets(CATALOG / "minetl" / "facets")
    for name in ("print_candidates", "print_vectors", "print_jobs", "print_tuning"):
        check_spec(specs[f"dossier/{name}"])

    def files(paths: list[Path]) -> pa.Table:
        return pa.Table.from_pydict({"file": [f.name for f in paths], "text": [f.read_text() for f in paths]})

    sheet = {"site_id": "AMA-X", "sheet_id": "urn:x", "source_sha256": "a" * 64, "page": 1, "eligible": True}
    vector = {"source_sha256": "a" * 64, "page": 1, "vectoriser_version": print_vectorise.VECTORISER_VERSION,
              "vector_sha256": "b" * 64, "vector_svg": TINY.encode(), "width": 60, "height": 100}  # fmt: skip
    params = {"sheets": "sites", "vectors": "vectors", "recipe": "recipe", "styles": "styles"}
    jobs = prints.print_jobs(
        RunContext("dossier/print_jobs", CATALOG, datetime.now(UTC), params=params),
        {
            "sites": pa.Table.from_pylist([sheet]),
            "vectors": pa.Table.from_pylist([vector]),
            "recipe": files([PRINTS / "recipe.yaml"]),
            "styles": files(sorted((PRINTS / "styles").glob("*.yaml"))),
        },
    )
    assert jobs.column_names == list(specs["dossier/print_jobs"].outputs.columns)
    assert jobs.num_rows == len(recipe().calls())
    assert jobs["orientation"].to_pylist()[0] == "portrait"
