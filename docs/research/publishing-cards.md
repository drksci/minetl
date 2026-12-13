# Publishing (books, EPUB) and cards — research memo

Checked 2026-12-13. **[T]** tested here (Python 3.13 venv, Linux), **[D]** read in current docs or registry, **[U]** unverified. github.com was blocked (403); versions come from PyPI, crates.io, npm, Hackage, Maven Central and vendor docs.

## Recommendation

- **PDF: Typst, driven from Python through the `typst` PyPI package.** Only route tested that embeds the map-sheet PDF as a vector plate, is byte-reproducible with one argument, and needs no system packages.
- **EPUB: hand-assembled EPUB 3** (Jinja XHTML + `zipfile`), reflowable chapters with `rendition:layout-pre-paginated` plate pages, gated by EPUBCheck.
- **Cut:** WeasyPrint, Paged.js, Vivliostyle, Tectonic, Pandoc as EPUB writer, ebooklib, PDF/X, crop marks, PDF/A for books with PDF plates.

## Part A — PDF tooling

| Tool | Version (date) | Licence | CI weight | Embed PDF plate | Bleed / marks / PDF/X |
|---|---|---|---|---|---|
| Typst (`typst` PyPI) | 0.15.2 (2026-11-05), bundles compiler 0.15.1; CLI 0.15.1 (2026-07-17) | Apache-2.0 | one wheel, 81 MB installed, no system deps [T] | yes, `image("x.pdf", page: n)` [T] | `page(bleed:)` writes TrimBox [T]; no crop marks, no PDF/X [D] |
| WeasyPrint | 70.0 (2026-09-08) | BSD | pure Python + system Pango >= 1.44 and `libharfbuzz-subset0` [D] | no: "Failed to load image" [T] | `bleed`, `marks: crop cross` give TrimBox/BleedBox [T]; `pdf/x-1a, x-3, x-4, x-5g` variants accepted [T], docs say "not guaranteed to be valid" [D] |
| Vivliostyle CLI | 11.6.1 (2026-12-10) | AGPL-3.0 | Node >= 22.12 + Chrome [D] | not checked | `--crop-marks`, `--bleed` [D]; PDF/X [U] |
| pagedjs-cli | 0.4.3 (2023-07), stale | MIT | Chromium [D] | not checked | [U] |
| Tectonic | 0.17.0 (2026-07-27) | MIT | [U] | [U] | [U] |

### What ran

A 4-page A4 test (contents, footnote, running head, page numbers, cross-references, PNG plate, full-page plate, Inter + JetBrains Mono), compiled twice.

**Typst** [T]
- `date: auto`, no timestamp: bytes differ.
- `typst.compile(..., timestamp=<epoch>)`: identical. Same with `date: none` or a fixed `datetime`.
- The Python binding ignores the `SOURCE_DATE_EPOCH` variable; pass `timestamp=int(os.environ["SOURCE_DATE_EPOCH"])`. The CLI reads it as the default of `--creation-timestamp` (source on docs.rs [D]).
- The PDF plate is embedded as a vector Form XObject. Fonts are embedded subsets. Same bytes with `ignore_system_fonts=True` plus `font_paths`: vendor the fonts.
- `pdf_standards="a-2b"` with a PDF plate fails ("embedding PDFs is currently not supported in this export mode"). Standards offered: PDF/A-1 to A-4, PDF/UA-1; no PDF/X.
- `set page(bleed: 3mm)` gives MediaBox 612x859 pt with a TrimBox. No BleedBox key is written.

**WeasyPrint** [T]
- Ran; Pango 1.52 was present here. It warns that it fell back to fontTools because HarfBuzz-Subset is missing, which "will be unsupported in future versions". On a runner: `apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0` [D].
- Default run: bytes differ even with fixed `dcterms` date meta tags (timestamp inside the subsetted fonts). With `SOURCE_DATE_EPOCH` set: identical.
- Running heads (`string-set`), `float: footnote`, `target-counter()`, `leader()`, bleed and crop marks all rendered.
- `<img src="plate.pdf">` fails. Swapping the page in with pikepdf (`deterministic_id=True`) works and is reproducible, but that page gets no running head or folio.

### Why Typst

1. It places the sheet PDF as vector content inside a normal page, so captions, folios and bleed still work; WeasyPrint needs a post-merge step.
2. Reproducibility is one argument, with no font subsetter or browser in the chain.
3. One pinned wheel in the existing Python job; no apt, Node or Chromium.
4. Templates are short (the test book was 16 lines). Risk for juniors: a new language, still 0.x; pin it.

Costs: no PDF/X or crop marks (ask the printer whether PDF 1.7 with TrimBox is enough); no PDF/A for books with PDF plates. Whether an embedded plate keeps its georeferencing is [U]; keep publishing the map sheets separately.

### EPUB

- Typst: outputs are pdf, svg, png, html; no EPUB [T]. WeasyPrint: PDF only. Vivliostyle builds EPUB [D] but is AGPL and needs Chromium.
- **Pandoc** 3.14 (2026-11-12): `epub` is EPUB 3, honours `SOURCE_DATE_EPOCH`, has `--epub-embed-font`; the manual never mentions pre-paginated or `rendition` [D], so no fixed-layout plates.
- **ebooklib** 0.21 (2026-11-01) is AGPL-3.0-or-later [D]: cut on licence.
- **Hand-assembled:** EPUB 3.3 is a W3C Recommendation (page dated 13 January 2026); 3.4 is a Candidate Recommendation Draft [D]. Confirmed in the spec: `mimetype` first in the zip, `dcterms:modified` required, `rendition:layout-pre-paginated` as a spine `itemref` property, viewport meta on fixed-layout pages. A zip with fixed `ZipInfo.date_time` was byte-identical across runs [T]. Plates go in as PNG rendered by `typst`.
- **EPUBCheck** 5.4.0 (Maven Central, 2026-09-15), MIT, checks against EPUB 3.4 [D]. `java -jar epubcheck.jar book.epub`. Docs say "Java 7 or later", probably stale [U]. Not run: the release zip is on GitHub.

Both outputs render from the same chapter data through two template sets (Typst, XHTML).

### PDF checks in CI

pypdf 7.3.1: fonts embedded, page boxes, metadata [T]. pikepdf 10.18.4: boxes, XMP, attachments, deterministic save [T]. qpdf 12.4.3 `--check` [D, not run]. veraPDF validates only PDF/A and PDF/UA, which this route cannot emit.

## Part B — card vocabularies

- **schema.org 30.1 (2026-09-16)** [D, parsed from the current JSON-LD]. Dataset, Map, Book, SoftwareSourceCode, SoftwareApplication are subclasses of CreativeWork, which carries `version`, `datePublished`, `license`, `isBasedOn`, `spatialCoverage`, `creator`, `citation`, `sdPublisher`, `encoding` (MediaObject with `sha256`). `identifier` is on Thing. `creativeWorkStatus` is still in pending. `distribution` is Dataset-only; `mapType` Map; `isbn`, `bookEdition` Book; `codeRepository` SoftwareSourceCode. `sd*` properties describe the card, not the thing.
- **PROV-O**: W3C Recommendation 30 April 2013; `wasDerivedFrom` Entity→Entity, `wasGeneratedBy` Entity→Activity, `used` Activity→Entity [D]. `https://www.w3.org/ns/prov.jsonld` returned 300 here: define the terms in our own context.
- **DCAT 3**: W3C Recommendation 22 August 2024; adds `dcat:version`, `previousVersion`, DatasetSeries, `spdx:checksum` [D]. Borrow `previousVersion` only.
- **Croissant**: spec 1.0 (2024-03-01); mlcroissant 1.1.1 [D]. For ML loaders; not needed.
- **Hugging Face model card**: YAML keys `language, license, library_name, tags, datasets, metrics, base_model, model-index`; template headings Model Details; Uses; Bias, Risks, and Limitations; Training Details; Evaluation; Environmental Impact; Technical Specifications; Citation [D]. Reuse the headings as `model` keys.
- **Datasheets for Datasets** headings (Motivation, Composition, Collection, Preprocessing, Uses, Distribution, Maintenance): [U], from memory.
- **CITATION.cff 1.2.0**: current; required `authors, cff-version, message, title` [D].
- **jsonschema 4.26.0** (2026-01-07, MIT): `Draft202012Validator` with `FORMAT_CHECKER` validated a test schema [T].
- **Embedding** [T]: PDF XMP `dc:identifier` plus the card as an attached file (pikepdf writes, pypdf reads); Parquet key-value metadata (pyarrow 26.0.1); GeoTIFF tags (rasterio 1.5.2 `update_tags`). EPUB: `dc:identifier` plus `card.json` in the manifest.

### Card shape

```json
{
  "@context": "https://example.org/card/v1/context.jsonld",
  "$schema": "https://example.org/card/v1/card.schema.json",
  "id": "urn:…:map:<slug>:<edition>",
  "type": "map",
  "name": "", "description": "",
  "version": "1.2.0", "status": "published",
  "published": "2026-12-01", "modified": "2026-12-01",
  "license": "https://spdx.org/licenses/CC-BY-4.0",
  "creators": [{"name": ""}],
  "spatial": {"bbox": [w, s, e, n], "crs": "EPSG:4326"},
  "derivedFrom": ["<card id>"],
  "generatedBy": {"commit": "", "run": "", "started": "", "used": ["<card id>"]},
  "files": [{"path": "", "mediaType": "", "bytes": 0, "sha256": ""}],
  "citation": "", "limitations": [""],
  "changelog": [{"version": "1.2.0", "date": "2026-12-01", "kind": "data|method|fix|editorial", "summary": "", "supersedes": "<card id>"}],
  "map": {"scale": 25000, "sheet": "A3", "projection": "", "layers": [""]}
}
```

Exactly one per-type section, selected by `type` with `if/then` in the schema:
- `site`: location, commodity, evidence, confidence, score reference.
- `map`: as above.
- `book`: parts (card ids), pages, formats, edition, isbn.
- `model`: intended use, inputs, method, evaluation, limitations, code repository.
- `dataset`: source, collected, coverage, processing, variables, access, maintenance.

### Context for common fields

| Field | Maps to |
|---|---|
| `id`, `type` | `@id`, `@type` (site → `schema:Place`; map → `schema:Map`; book → `schema:Book`; model → `schema:SoftwareSourceCode`; dataset → `schema:Dataset`; all also `prov:Entity`) |
| `name`, `description`, `version` | `schema:name`, `schema:description`, `schema:version` |
| `status` | `schema:creativeWorkStatus` |
| `published`, `modified` | `schema:datePublished`, `schema:dateModified` |
| `license`, `creators`, `citation` | `schema:license` (`@id`), `schema:creator`, `schema:citation` |
| `spatial` | `schema:spatialCoverage` (emit Place/GeoShape `box` at export) |
| `derivedFrom` | `prov:wasDerivedFrom` (`@id`) |
| `generatedBy`, `.used`, `.started` | `prov:wasGeneratedBy` (a `prov:Activity`), `prov:used`, `prov:startedAtTime` |
| `files`, `.sha256`, `.bytes` | `schema:encoding`, `schema:sha256`, `schema:contentSize` |
| `changelog[].supersedes` | `dcat:previousVersion` |

`schema:Place` is not a CreativeWork, so version and licence on a site card are loose typing.

## Not verified

- Anything on GitHub: release notes and dates for Typst, WeasyPrint, EPUBCheck, veraPDF.
- Not executed: Typst CLI, Paged.js, Vivliostyle, Tectonic, Pandoc EPUB, EPUBCheck, veraPDF, qpdf CLI. No complete EPUB was validated, only the deterministic container.
- EPUBCheck's real Java requirement.
- WeasyPrint determinism with HarfBuzz-Subset; validity of its PDF/X output.
- Georeferencing after embedding in Typst; CMYK/ICC behaviour of any route.
- Datasheets headings; Croissant 1.1 contents; Vivliostyle, Paged.js and Tectonic feature claims.
