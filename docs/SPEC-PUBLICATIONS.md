# Cartergraph publications: goldfield guides and regional volumes

**Status:** design only. Mockups (cover, three sample pages):
[cartergraph/mockups/books-and-cards.html](cartergraph/mockups/books-and-cards.html).
Tool evaluation, what was run and what was not:
[research/publishing-cards.md](research/publishing-cards.md).

Map sheets (SPEC-CARTERGRAPH) are compiled into books: a guide per goldfield, and
regional volumes assembled from goldfield chapters. Books are generated from map
editions and site records, never laid out by hand.

## 1. Who reads what

| Reader | Situation | Format that serves them |
|---|---|---|
| Weekend prospector | on a phone or tablet in the field, often offline | EPUB with the map plates as fixed pages; the sheets themselves go to their map app through "Send to..." |
| Prospector or club | printing at home or at a copy shop | A4 print PDF |
| Professional | a briefing pack to attach or hand over | the same A4 PDF; the evidence report per sheet (SPEC-EXPORT) for detail |
| Anyone browsing | reading on the web, sharing a chapter | the web pages under `/dossier-cartergraph`, built from the same content |

**Chosen set for v1:** A4 print PDF, EPUB 3, and the web pages. **Not now:** an A3
atlas layout (the A3 sheets already exist as single maps), a coffee-table edition, and a
separate georeferenced atlas (the individual sheets are the georeferenced product).

## 2. Structure of a volume

1. Cover in the Cartergraph identity; imprint and edition page with the book's card.
2. How to use this guide; the legend; the notice.
3. Overview map and an index map of sheets.
4. Per goldfield (a chapter): history and context; geology and deposit model in brief;
   the map sheets, each with its "why here" notes; notable historic workings; access
   and land tenure; the fossicking rules and licences for that state; heritage; safety
   around old workings; nearby facilities where data allows.
5. Methods, confidence and the model's test results.
6. Sources and licences with full attributions; glossary.

A regional volume is the same shell around several goldfield chapters; a chapter is
built once and reused.

**Text.** Three kinds, kept apart in the source and in the card:

| Kind | Where it comes from | Rule |
|---|---|---|
| Generated | tables, counts, source lists, "why here" lines, from data by template | no review needed beyond the template |
| Authored | the how-to, legend, notices, method description | written once by a person, versioned in the repository |
| Drafted | history and context paragraphs | may be drafted by a language model **only from cited records and licensed sources passed to it**; every paragraph carries its citations; marked in print with a rule and a line saying so; listed on the book's card with its reviewer; not publishable until a person has checked it against the sources. No invented history: a paragraph with no citation is dropped by the build |

State rules on fossicking and access are quoted with a link and a date, never
paraphrased as advice.

## 3. Pipeline

```yaml
# catalog/books/cgb-au-001.yaml
id: CGB-AU-001
series: Cartergraph Goldfield Guides
title: Palmer River
kind: goldfield            # goldfield | region
sheets: [CG-AU-001]
chapters: [palmer-river]
template: guide-a4
formats: [pdf, epub, web]
status: draft
```

A book edition is built from specific map editions and recorded in its manifest. The
CocoIndex component for a chapter is memoised on the editions it uses and its text
files; the component for a volume on its chapters. A volume rebuilds, and gets a new
edition, only when a constituent edition or text changes. Outputs go through the
storage port to `ama://cartergraph/books/<id>/<edition>/`.

**Typesetting: Typst**, through its Python package, with no system dependencies. In the
evaluation it produced a book with running heads, page numbers, footnotes,
cross-references and an embedded map sheet kept as vector, and the output was
byte-identical between runs when a fixed timestamp was passed. Templates are short and
readable, which matters for maintenance by cheaper models. The timestamp passed is the
date of the newest input, so editions are reproducible.

**EPUB: assembled by our own writer** as EPUB 3: reflowable chapters, with map plates as
fixed-layout pages, built with the standard library (a zip with a defined file order
and fixed timestamps). No existing library fitted: the usual Python one is AGPL, and
the general converter evaluated documents no fixed-layout support.

Cut: HTML-and-CSS paged-media routes (one cannot embed a PDF plate and needs system
libraries; the others need a headless browser, and one is AGPL), LaTeX, PDF/X and crop
marks (home and copy-shop printing does not need them; a trim box is written).

Known open points, to settle in task B1 before templates are written: whether the
georeferencing of a sheet survives embedding in a Typst page (it does not need to: the
book is for reading, the sheet files are the georeferenced product, but the book must
not claim otherwise); archival PDF export failed in the evaluation when a PDF was
embedded.

## 4. Checks

| Output | Automated check |
|---|---|
| PDF | all fonts embedded; page size and trim box as specified; every plate present; the card attached and its id in the metadata; rebuild is byte-identical |
| EPUB | passes EPUBCheck (not run in the evaluation; needs Java in CI); file order and timestamps fixed; the card in the package; rebuild is byte-identical |
| Text | every drafted paragraph has at least one citation that resolves to a source record; every drafted section has a reviewer before `status: published` |
| Licence | every included layer and text source is redistributable in this form, computed from the catalogue; anything else is excluded or linked |
| Notices | the not-advice, access, tenure, fossicking, heritage and safety text is present in every format |

## 5. Publishing

Each volume has a page under `/dossier-cartergraph`: cover, contents, sample pages,
editions, downloads, citation, and its card. New editions appear in the feed.

## 6. Pilot and plan

Pilot: the Palmer River goldfield guide (`CGB-AU-001`) as PDF and EPUB, built from
sheet `CG-AU-001`. Then a Queensland volume from the Queensland goldfield chapters, and
the same template for the other states. A volume is not started until its sheets have
passed their own gates.

## 7. Tasks

In DELEGATION.md as B1 to B4: editorial templates and review stay with the lead or
Opus; build plumbing is Sonnet; chores are Haiku.
