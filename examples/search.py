# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb"]
# ///
"""Search the text of exploration reports, and learn which page to open."""

import re
import sys

import duckdb

FACETS = "hf://datasets/drksci/minetl-facets/facets"
# %% Choose
# A few words, as they would stand in a report.
words = sys.argv[1] if len(sys.argv) > 1 else "Mary Kathleen open cut"

# %% Ask
# `document` has one row for each report, and `chunk` one for each passage, with the
# page it is on. Every passage is read, which takes most of the time.
rows = duckdb.execute(
    f"""
    SELECT d.report_number, c.word_page, d.title, c.text
    FROM '{FACETS}/chunk/*/*.parquet' AS c
    JOIN '{FACETS}/document/*/*.parquet' AS d ON d.id = c.document_id
    WHERE contains(lower(c.text), lower(?))
    ORDER BY d.report_number, c.span_start
    LIMIT 3
    """,
    [words],
).fetchall()

# %% Print
# The words around the match, and the page to open.
for report, page, title, text in rows:
    text = " ".join(text.split())
    at = re.search(re.escape(words), text, re.IGNORECASE)
    start = max(0, at.start() - 80) if at else 0
    print(f"{report}, page {page}\n  {title}\n  …{text[start : start + 190]}…\n")
