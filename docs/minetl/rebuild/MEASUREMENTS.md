# Measurements

Every measured number of the rebuild, with the machine and the command.

## S3 part A: publisher's report text (2026-12-23)

Machine: the iMac (i5-7500, 4 cores, macOS 13.7.8), load 2.2 to 5.4 while other work ran. Source
`au_qld_gsq_reports`, tables as decoded in the source store.

```sh
MINETL_RUNTIME=home-imac-01 PYTHONPATH=src python scripts/reader_proof.py \
    --store file://$HOME/minetl-runs/source/store \
    --near $HOME/minetl-runs/home-edition/registry/sites.parquet --reports 20 --pdfs 8
```

The store must be in the current table layout; the iMac's was still in the `v1/` one, so the two report tables
were linked into a scratch store. The script keeps what it fetched under `out/s3a/` and fetches nothing twice. It made 35 requests to the host,
one of which timed out and was retried. None was refused.

### The set that comes first

3,212 OCR Word files of 3,204 reports lie within 5 km of a site with a recorded depth (the order
`runner reports --near` uses). The figure of 3,397 quoted earlier was not reproduced with this sites file.
The files declare 7.1 GB: median 0.37 MB, 90th centile 5.8 MB, largest 114 MB. All 84,088 declare 272 GB.

### 20 reports, evenly spaced through that order

| Measure | Value |
|---|---|
| Bytes fetched | 86.3 MB, 4.3 MB a file (the whole set averages 2.2 MB). All 20 match the declared size |
| Fetch | 11.1 s a file: 2.6 s of the client's pause, 8.5 s of transfer. Median transfer 0.5 s |
| Slowest file | 63 MB, 157 s including the timeout. The other 19 took 13 s for 23 MB |
| Read (parse to rows) | 0.4 s a file |
| Write (Parquet) | 0.01 s a file |
| Pages with text | 494. 19 files give page numbers, one has no page breaks |
| Usable pages (D102) | 433 of 494, 88%. 58 of the 61 failures are under 200 characters |
| Text kept | 1.50 MB, 75 KB a report; 30 KB a report as one Parquet file each |
| Pictures | 84.2 MB of the 86.3 MB |
| Tables, headings | 309 tables in 13 files; Word heading styles in 11 |

### Against the scan

Four pages from four reports, read by eye. Three typed pages match the page nearly word for word. Tables
come out one cell a line, text inside figures and maps is absent, and one apostrophe came out as a low
quotation mark. The fourth page matches its scan too, but carries the wrong page number (below). A cover
logo and a map page in that report came out as noise. No handwritten or typewritten page was in the four.

### PDFs

Eight of the 20 reports, each one's largest PDF:

- 7 of 8 have a usable text layer on at least one of their first five pages. The ten files examined
  earlier had none.
- In the five reports where both could be compared page by page, the median share of a Word page's words
  found in the layer of the same page number is 100%. It looks like one OCR pass, so the text-layer tier would add
  little where the Word file exists.
- **A Word section is not always a page.** One report has 12 PDF pages and 9 Word page numbers: the summary
  and some figure pages have no section of their own, so Word "page 3" is PDF page 4. Five other reports
  with one PDF kept their numbers. `docx_text` states these numbers as pages today.

### Report_Main JSON

Five read. Each is one `Open_Report` object of 35 fields, including `REPORT_IS_OF_SITE_MINE` (filled in 3 of
the 5): the publisher's own report-to-mine links. The first-priority set has 3,167 of these files, 4.4 MB.

### Ranged reads

The host serves them: the last 64 KB of the 63 MB file came back as 206, identical to the same bytes of the
whole file, in 2.4 s. The text part and zip directory of the 20 files are 1.8 MB, 2.1% of what was fetched.
Not adopted: a ranged read needs at least two requests where a whole file needs one, so each file pays
another 3 s pause (about 2.7 hours over 3,212 files), and the body would not be kept as served. It may pay
for large files only.

### Estimate for the 3,212

| | Estimate |
|---|---|
| Time | 4 to 7 hours, one request at a time: 2.3 hours of pauses, 1 to 4 hours of transfer, 0.35 hours of reading |
| Word files as served | 7.1 GB |
| Text extracted | about 240 MB; about 100 MB as Parquet |
| Report_Main JSON | 4.4 MB, and about 2.3 hours more of pauses for 3,167 requests |

The text and page figures scale from a sample with larger files than average, so they lean high.
`runner reports` today records each file's SHA-256 and URL but does not keep the file.
