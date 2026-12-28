# Measurements

Every measured number of the rebuild, with the machine and the command.

## Layer 1 on the real store, at its closing (2026-12-25)

On the iMac with `98217d28`, publishing nothing.

| Command | What it printed |
|---|---|
| `status --offline` | 343 stored, 24 due, 4 waiting, 4 failing, 158 not filled, in 3.8 s; exit 1, since something needs a person |
| `run --dry-run` | 536 lines, exit 0 |
| `run not_a_source --no-publish` | refused: not in the catalogue |
| `run gb_mra_coal_mine_entry --no-publish --accept gb_mra_coal_mine_entry` | 1 request, `unchanged`, 4 rows |
| the same without `--accept` | no request and no new row in the history |
| `run --no-publish --accept` on the five sources with pinned layers | no request; 13,176 rows with the same content hashes; the description of each layer stored beside them |

## Raster windows (2026-12-24)

One attempt a host, through the project's client, into a scratch store that is deleted.

| Source | Asked | Result |
|---|---|---|
| `au_qld_dem_latest` | 1 request for the description | landed and decoded: 1 row, the service, 24,036 bytes stored |
| `au_qld_dem_timeseries` | the description, the ids and 2 pages of 100 items | 536 items. Page 1 is 39,018,989 bytes, nearly all of it footprints of up to 14,342 points. Page 2 timed out, so nothing landed and the host was not asked again |
| `au_qld_aerial_latest`, and any window | nothing | the same host |
| `xx_copernicus_dem_glo30` | 1 request | 26,450 files listed, 1,110,900 bytes, 3.1 s |
| `xx_copernicus_dem_glo30_files` | 1 request, and none the second time | 1 file of 37,644,445 bytes in 9.5 s; 3,600 by 3,600, one band, float32, EPSG:4326, no no-data value stated |

The first 100 items of the time series: none lacks a resolution (`res_value`) or a capture date (`capturestart`,
`captureend`). 86 are 1 m, 6 are 0.5 m, and 8 are 10 to 250 m.

**What a first load would cost**, for the 15 exemplar points. The image host's pause is 1 s, the grid's 0.05 s. Only the
Copernicus row is measured. Bytes of the others are pixels times sample size, before any compression by the server.

| Entry | Units | Pauses | Bytes |
|---|---|---|---|
| `au_qld_dem_latest_scene` | 27 | 28 s | 16 MB |
| `au_qld_dem_latest_windows` | 15 | 16 s | 222 MB |
| `au_qld_dem_timeseries_windows` | about 23 | about 24 s | 90 MB if all are 1 m, 340 MB if all are 0.5 m |
| `au_qld_aerial_latest_windows` | at most 375 | at most 6.3 min | at most 3.3 GB |
| `xx_copernicus_dem_glo30_files` | 1 | 0.05 s | 37.6 MB |

The 23 is an estimate from edition 13: 43 captured sites have 108 surfaces, one each being the mosaic, so at most 1.5 a
site are of the time series.

**The Queensland services read live, 2026-12-25, 05:31 to 05:40 AEST.** The real store, code `ac3dac65`.

| Listing | Requests | Bytes | Items | No resolution | No capture date |
|---|---|---|---|---|---|
| `au_qld_dem_latest` | 1 | 24,036 | the service | | |
| `au_qld_dem_timeseries` | 9, one of them after a timeout; 4 minutes | 208,879,928 | 536 | 0 | 0 |
| `au_qld_aerial_latest` | 7; 15 seconds | 14,214,517 | 426 | 0 | 0 |

The columns are `res_value`, `capturestart` and `captureend`. These counts replace the estimates above:

| Entry | Exports | Pixels | Bands and type | Bytes before compression | The one read |
|---|---|---|---|---|---|
| `au_qld_dem_latest_windows` | 15 | 55.4 million | 1, float32 | 222 MB | 1,887 a side, 14,748,546 bytes |
| `au_qld_dem_latest_scene` | 27 | 4.0 million | 1, float32 | 16 MB | 384 a side, 591,042 bytes |
| `au_qld_dem_timeseries_windows` | 40, of 22 items | 18.5 million | 1, float32 | 74 MB | 31 a side, 66,700 bytes |
| `au_qld_aerial_latest_windows` | 163, of 6 items | 427.5 million | 3, uint8 | 1.28 GB | 1,398 a side, 5,949,600 bytes |

Asked for a second time, each of the four fetched nothing.

**One window beside the frozen capture**, site 36229 of `au_qld_dem_latest`: 1,887 by 1,887 in both, 14,748,546 bytes in
both, the extents within 0.00006 units. 27 of 3,560,769 pixels are unlike, by up to 0.65 m, and each holds the value of a
pixel beside it: the two boxes are less than 0.1 mm apart, and the server takes the nearest cell. The frozen function,
asked for the box of the rebuild, gave the same bytes.

## The guardrails of S2 (2026-12-24)

Machine: the iMac. Fakes only: ArcGIS layers of 5,000 rows, each on a host of its own; no publisher asked. Peak
resident memory of one process that fetches and decodes (`fill`):

| Sources | Four hosts at once (as a run does) | One at a time |
|---|---|---|
| 1 | 187 MB | 187 MB |
| 4 | 238 MB | |
| 10 | 263 and 266 MB | 214 MB |
| 20 | 279 MB | |
| 40 | 287 MB | 214 MB |
| 80 | 301 MB | |

Decoding alone, one source at a time: 175 MB for one source, 195 MB for ten and for twenty.
`pytest -m slow tests/minetl/rebuild/test_cycle.py` repeats one against ten in 13 s.

**Fetched through CocoIndex, with bodies read by one source at a time (2026-12-24, `cocoindex-sources` 4.2).** The same
fakes and machine, four hosts at once, each figure a process of its own:

| Sources | Runs | Peak |
|---|---|---|
| 1 | 8 | 190 to 195 MB, median 192 |
| 10 | 8 | 224 to 230 MB, median 228 |
| 20 | 2 | 225 and 229 MB |
| 40 | 2 | 238 and 245 MB |

So ten sources take about 19% more than one, against a limit of 20%: it is met, with almost nothing to spare. Three
hosts at once are hardly better (211 to 228 MB). Fetching alone, without the decoding beside it, takes 199 to 201 MB for
ten sources and 182 to 186 MB for one. Before the lock also went round the packing of a snapshot it took 239 to 245 MB.

The work folder after the fake run of `test_a_lost_work_folder_costs_no_fetch_and_no_commit` (one layer, the report
listing, two files): 35 files, 0.65 MB.

## What CocoIndex adds to a file (2026-12-24)

Machine: the iMac. A collection of 40 small files from a fake publisher through the real client, landed whole; beside
it, the client alone asking for the same files. Seconds a file:

| Work folder on | The host's pause | Client alone | Landed | Added |
|---|---|---|---|---|
| the iMac's disk, which spins | none | 0.000 | 0.427 | 0.427 |
| the iMac's disk, which spins | 1 s, the default | 0.976 | 1.002 | 0.025 |
| a solid-state volume | none | 0.000 | 0.005 | 0.005 |
| a solid-state volume | 1 s, the default | 0.977 | 0.979 | 0.002 |

The pause runs from the end of an answer, so CocoIndex's commit falls inside it.

## A live fetch killed and started again (2026-12-24)

`cocoindex-sources` 5.3, one attempt, into a scratch store, with folders in place of both datasets. Each request was
noted. `check` of `us_ut_sgid_mineral_locations_crib` (ArcGIS, 7,155 rows, four pages) and of
`ch_swisstopo_salt_extraction` (one file, 26 rows): both ok. Then `run` of both, killed with `kill -9` as the record of
the second page appeared, and the same `run` again:

| Run | ArcGIS pages asked for | File asked for | End |
|---|---|---|---|
| first | 0, 2000 | yes | killed; the file's source was stored and decoded |
| second | 0, 2000, 4000, 6000 | no | both sources live, 7,155 and 26 rows, no retries |

**Not what was wanted: page 0 was finished and was asked for again.** The publisher's change marker was the same in both
runs. The likely cause is a record left empty by the kill, which made the next run discard all of them. That the kill can
do this, and what follows from it, was shown with fakes; the live folder itself was not looked at in time. It is mended,
and `test_a_record_that_a_kill_left_half_written_costs_its_own_unit_only` holds it.

**Second attempt, the same day, after the mend: passed.** The same two sources and commands. Both checks ok. This time the
work folder was looked at between the kill and the second run.

| | |
|---|---|
| Asked before the kill | ArcGIS pages 0 and 2000; the file, whose source was stored |
| Left by the kill | 2 records of 189 bytes, both readable, none empty; 2 bodies, 297,844 and 299,165 bytes; no download under way |
| Asked by the second run | ArcGIS pages 2000, 4000 and 6000; not page 0, and not the file |
| End | both sources live, 7,155 and 26 rows, no retries |

Page 2000 was asked for again although its record and body were whole: the kill came within about 50 ms of the record,
before CocoIndex had saved the unit, so it still counted as in flight. This kill left no unreadable record, so the reason
for the first attempt's failure remains the likely one and was not observed.

## S7 on the real store (2026-12-23)

Machine: the iMac. Code: #271 before its rebase, `63dbbd4d`; the first offline run used `1ff4b487`. Store
`~/minetl-runs/source/store` (3.6 GB, 98 sources), work folder `~/minetl-runs/source/work`. Commands as in
[README.md](README.md#running-it).

**The history was in two folders.** `source/work/runs.jsonl` had 102 rows. 43 more, of the last fill, were in
`rebuild-trial/out/work/runs.jsonl`, because that fill was started without `--work`. Until they were joined, `status`
showed 282 sources as due, 42 of them already stored. Two still are: `au_qld_gsq_reports` and its files, landed by hand
with no run row, so the listing will be fetched whole once more.

| Command | Result |
|---|---|
| `status` | live 95, stored 1, due 242, failing 7, not filled 97, no reader 83; exit 0; 5 s |
| `run --dry-run` | 241 whole fetches, and 5,219 report files left (5.86 GB declared); 8 s |
| first `run --offline` (`1ff4b487`) | exit 1, two mappings could not be read; 10 min 1 s, 3.79 GB peak memory |
| second `run --offline`, mappings mended | exit 0; 3 min 26 s, 150 s of processor time, 4.20 GB peak memory |
| `run --rehearse` | exit 0; 98 sources and every facet read back, no folder left; 5 min 38 s, 0.55 GB peak memory |
| `run`, killed after ten minutes | was sending the 47 changed files (1.21 GB) of `au_qld_gsq_report_files`; 28 were up, nothing committed; 0.16 GB peak memory |
| `run`, started again | sent none of the 28 again and committed all 47 five minutes after its start, `5468b373` of `drksci/minetl-source` |

**From the start of a whole `run` to its first source** (task E.7 of S7), read on 2026-12-25 from the run history: the
time in the run's name against the earliest `started_at` of its rows.

| Run (UTC) | Code | Time | What it sent first |
|---|---|---|---|
| 2026-12-23 10:54 | `63dbbd4d`, before E.2 | 702 s | 47 files, 1.21 GB |
| 2026-12-23 13:56 | `a44fc8d7`, with E.2 | 310 s | small files of several sources |

Both had files to send, and not the same ones, so the difference is not what E.2 saved.

`run` was then left alone, checked once at 8 min 22 s: still working through the stored sources, 0.15 GB, no error. At
that check it had not reached the 241 whole fetches or the facets, so neither is measured here.

**The facets after the first offline run, against the public ones (commit `6e0088e9`)**

| Files | Result |
|---|---|
| 22 `statement` files, 968 columns | equal but for `input_hash` |
| `site` (141,656 rows), `site_alias` (49,812), `site_member` (191,437), `site_conflict` (25,643) | equal but for `input_hash`; no site id gone or new |
| `statement` files not in the public dataset | 14, each with 0 rows; accepted |

The 14 are reference layers (streams, basins, map sheets, gauges) whose mapping says nothing about a site, and they are
the whole of that difference: over the 22 public sources alone the same code gave the four site files byte for byte. The
cycle builds every stored source that has a mapping, where the earlier facets came from a list of 22.

**What mending `au_qld_coal` and `au_qld_miningresources` added.** Coal's entry named a format 1 mapping, which has no
tables; the statement step did not skip the `staged_only` tables of the other. After the second offline run:

| Facet | Rows | Difference from the public files, `input_hash` aside |
|---|---|---|
| `site` | 142,061 | no id gone; 405 new, all of `au_qld_coal` alone; 1 kept site gained its coal record |
| `site_member` | 191,843 | none lost, 406 new, all coal |
| `site_alias` | 49,813 | none lost, 1 new |
| `site_conflict` | 25,647 | 4 more; 3 changed |
| `statement` | 2,484,972 | the 22 public files equal; coal 5,757 rows, `au_qld_miningresources` 0 |

Up to 34 of the new coal sites lie near 47 sites of the national layers and are not joined to them, so some may be the
same mine twice.

**A hard restart as a kill test.** The iMac locked up under load and was restarted on 2026-12-23. Afterwards 331 Parquet files opened, 62 raw bodies matched their hashes, and the 3,957 bodies named by 102
snapshots were all there. `status` gave the counts it gave before, and the next `run --offline` needed no repair.

**Kill tests:** eight points and the two-starts test take 20 s together on the memory disk.

## Sprint 2 on the real store (2026-12-23)

Machine: the iMac. Code `a44fc8d7`, store `~/minetl-runs/source/store`. The offline build ran before the real `run`
that published its facets (`e46ee287` of `drksci/minetl-facets`).

| Command | Result |
|---|---|
| `run --offline` | 12 min 3 s, 554 s of processor time, 3.4 GB peak memory; it decoded sources as well as building the facets |
| the next `run`, facets | `calls=0` on every producer; 21 files published |
| `check us_usgs_usmin` | 159 MB peak memory; 1.31 GB before #283 |

| Facet | Rows |
|---|---|
| `site_document` | 106,542 |
| `document_extent` | 112,676 |
| `document` | 1,310, in 6 parts |
| `chunk` | 25,798, in 6 parts |
| `run` | 490 |

**Several sources in a commit (#285).** The start of that `run` sent 44 waiting sources, 133 files, in 2 commits of
`drksci/minetl-source` (`01fa2873` with 32, `baa9da37` with 12), seven seconds apart, with no 429. Before, 44 sources
were 44 commits.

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

## The catalogue parsed once (2026-12-23)

`status --offline` on the real catalogue and store (525 sources), iMac, beside a live `run`, load average about 3.
Old and new code run in turn, five times each.

| | Seconds |
|---|---|
| Before | 2.5 to 3.2 (5.2 on the first run of a new checkout) |
| After | 1.2 to 1.3 |

- **Where the time went.** `Catalogue.source` called `load_entry`, which parses the source files in order with the
  Python loader until it finds the id. In a profile of 5.6 s, five such calls took 3.7 s (88 parses). Imports took
  1.3 s; they are now most of what is left.
- **Same answer.** With `--all`, old and new print the same 526 lines.
- The 40 to 90 s seen earlier was on a busy machine and was not measured again.
- **Still parsed again:** `publish` and `publish_facets` call `load_source_infos`, which reads every source file at
  each call (0.7 s a call).

## S5 group A: links from what the publisher states (2026-12-23)

`extent` and `resolve_mentions` on a copy of the real store's inputs (309 MB: the three `documents` tables present,
`document_files`, `report_main`, `statement`, `site`, `site_member`), iMac.

| | |
|---|---|
| Time, both producers | 75 s; a second pass calls nothing |
| Peak memory | 1.92 GB |
| `document_extent` | 112,676 rows, 102 MB; 11,714 with no reference system named |
| `site_document` | 357,038 rows, 18 MB; 50,648 documents have a link |

| Method | Links | Documents |
|---|---|---|
| `stated`, site found | 28,758 (28,502 from MINOCC company reports, 256 from `report_main`) | 8,205 |
| `stated`, unresolved | 1,353 | 903 |
| `tenement_name` | 2,652 | 2,602 |
| `name` | 12,878 | 9,069 |
| `tenement` | 59,566 | 13,825 |
| `extent` | 251,831 | 39,034 |

Unresolved: 809 where no site holds the MINOCC record that names the report, 534 names of `report_main` with no site of
that name in the report's extent, 10 with several.

**Not linked.** MINOCC's `Biblio` references (62,045 statements, 7,013 documents) name `minocc-br` documents, which no
report source lists, so there is no report to link. Of 8,366 company report numbers it names, 157 are not in the GSQ
report table. Both stay as statements.

`REPORT_IS_OF_SITE_MINE`, counted before the code was written: 1,080 rows of `report_main`, 678 `[]`, 402 text. Each
text is a mine name or several separated by `;` (144 rows), never a key.

**Precision.** 30 links of each method, ordered by a hash of the link id and `seed-1`, read by hand against the titles
(2026-12-23, one reader). A title cannot say whether a link is right, only whether it agrees.

| Method | What the titles show |
|---|---|
| `stated` (`report_main`) | 30 of 30 agree; none contradicts |
| `stated` (company reports, in the draw of all `stated`) | the publisher's records; 1 title names the site, none contradicts |
| `tenement_name` | 30 of 30 name the site |
| `name` | 23 plausible, 6 a town or district of the same name (Charters Towers, Ravenswood, Atherton, Gympie, Clermont), 1 wrong (a soil atlas of Australia linked to "AUSTRALIAN") |
| `tenement` | 30 of 30 titles list the tenement; which of its sites is meant cannot be told |
| `extent` | only says the site lies in the report's area; 3 titles name the site. Petroleum reports link to coal and mineral sites |

The first draw of `name` had 6 map sheets written `1:100000`, which the area rule missed; fixed with a test, and `name`
drawn again. Rules tuned on a sample are not measured by it: the other counts above are one draw of the final rules.
`extent` is 71% of all links and the weakest.

## The cards of the source dataset, rendered from the real store (2026-12-28)

On the iMac, from the footers alone, with every stored table taken as published: 4.2 s for 352 sources, 340 of them with
tables, 489 tables and 9,982 columns, of which 62 are not measured (nested columns, or no count of nulls in the file).
The cards are 1.1 MB in all, the largest 39 kB; the README is 202 kB and names 497 tables. Of the 352, 8 publish only their
record, and 227 have no attribution wording in the catalogue: their cards name the publisher instead.
