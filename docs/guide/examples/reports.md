# Reports

Much of what is known about old mines is in scanned reports, and in no table. minetl has published the text of 1,289 reports of the Geological Survey of Queensland, in 32,894 passages. This example finds the ones that write about cobalt. It needs only [DuckDB](https://duckdb.org), and takes five minutes.

```sql "ILIKE '%cobalt%'"
SELECT d.report_number, d.title, count(*) AS passages
FROM 'hf://datasets/drksci/minetl-facets/facets/chunk/**/*.parquet' AS c
JOIN 'hf://datasets/drksci/minetl-facets/facets/document/**/*.parquet' AS d
  ON d.id = c.document_id
WHERE c.text ILIKE '%cobalt%'
GROUP BY ALL
ORDER BY passages DESC, report_number
LIMIT 5;
```

```text title="Output" "DECEMBER 1970"
cr095705 | MDL 515, BELL CREEK, NORNICO PROJECT, ANNUAL REPORT FOR PERIOD ENDING 31/10/2015 | 17
cr099135 | MDL 515, BELL CREEK, ANNUAL REPORT FOR PERIOD ENDING 31/10/2016 | 17
cr127013 | COBALT AND OTHER CRITICAL METALS IN TAILINGS OF MAJOR MINERAL DEPOSITS IN NORTH QUEENSLAND - SELWYN MINE | 12
cr065863 | MDL 387, SIX MONTHLY REPORT FOR PERIOD 1/7/2008 TO 30/6/2010 | 11
cr003498 | EPM 698, SELWYN, PROGRESS REPORT FOR PERIOD ENDING DECEMBER 1970 | 10
```

It takes about half a minute, because it reads every passage over the web. 102 reports mention the metal at all.

## Passage

Each passage knows its place, so it can be checked against the scan. Add the page and the address to the query:

```sql "word_page" "source_url"
SELECT c.word_page, c.text, d.source_url
FROM 'hf://datasets/drksci/minetl-facets/facets/chunk/**/*.parquet' AS c
JOIN 'hf://datasets/drksci/minetl-facets/facets/document/**/*.parquet' AS d
  ON d.id = c.document_id
WHERE d.report_number = 'cr003498' AND c.text ILIKE '%cobalt%';
```

The text was read by machine from scans of old typescripts, so some words are misread, and a search can miss them. Nothing has been corrected. The text is published under the Survey's licence, CC BY: credit it first.

## Next

A passage is not yet a value. Reading "7 ghosts" out of a letter and giving it to the right house, with its page and its words, is what a [polyfill](../polyfill.md#documents) will do. That is a draft. The answers here are from 29 December 2026.
