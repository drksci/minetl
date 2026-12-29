# Search

Decades of exploration reports are scanned PDFs that no search engine reads. Their text is a table here, so a phrase leads to a report and a page.

<!-- figure: search -->

## Run

<!-- example: search -->

## Method

`document` has one row for each report, and `chunk` one for each passage, with the page it is on. The query reads every passage, which takes
most of the time. The text comes from the publisher or from OCR, and keeps its mistakes: "lOOOcps" in the second result was 1000 on paper.

## Next

- Pass your own words: `search.py "copper sulphide"`.
- `site_document` says which sites a report concerns. Reading values out of reports is [designed](../polyfill.md#documents).
