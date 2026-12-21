# Irvinebank and QLD exemplars: what each open source yields, and what a bulk harvest costs

Measured 2026-12-21 from a datacentre address (AS212238), by `scripts/experiments/` (experimental, not wired into the
pipeline). One request at a time per host, 1.5 to 8 s apart, every response cached, 592 requests plus 7 direct downloads
(about 120 MB from the GSQ catalogue API, 28 MB heritage XML, 13 MB of CSV). No file from the GSQ file store was requested,
no CAPTCHA met or attempted, no login, no stealth. Rows are never printed here, only counts and titles. Registry ids are
`data/gold/sites/AU/AU-QLD.parquet` at commit cb23172. Companion files:
[qld-exemplars.yaml](qld-exemplars.yaml), [irvinebank-candidates.yaml](irvinebank-candidates.yaml),
[qld-procedural-extraction.md](qld-procedural-extraction.md).

## 1. Test set

| Site | ama_id | MINOCC | Registry facts |
|---|---|---|---|
| Vulcan Tin | AMA-AV7MT7WMSC | 37000 | 2 members, depth 453 m, 7 working types, no dates |
| Governor Norman | AMA-CXS2XQ2XDJ | 36229 | 4 members, length 120 m, depth 80 m, worked 1903 to 1986 |
| Great Southern Tin | AMA-KDCNUEQVIU | 36233 | 4 members, 107 x 2 x 120 m, GPS fix |
| Neighbours within 1.5 km | | | 147 sites (74 named, 73 unnamed `UNNAMED nnnnnn`), all tin |
| Irvinebank field, bbox 145.15,-17.48,145.27,-17.39 | | | 376 sites |

## 2. Yield per source and test site

Counts are items found. "A" means the item is about that site (by my reading of the title); "field" means it covers or
describes the Irvinebank field.

| Routine (source) | Vulcan | Governor Norman | Great Southern | Irvinebank field (bbox) | Kinds | Licence | Files / text downloadable |
|---|---|---|---|---|---|---|---|
| gsq_report_search: title phrase | 1 (cr015690, A) | 1 (cr014454, A) | 1 (cr019584, A) | | report | CC BY | index yes; files see section 5 |
| gsq_report_search: name + area, full text | 1 | 3 (1 A, 2 field) | 1 (field) | | report | CC BY | same |
| gsq_report_search: footprint contains point (first 100 of about 190 per point) | 192 | 190 | 192 | 1,055 records intersect the bbox: 286 reports, 708 map collections, 61 boreholes and surveys | report, map, borehole, survey | CC BY (1,049 `cc-by`, 6 CC BY 4.0 URL) | |
| gsq_report_search: Irvinebank in title | 40 records (25 reports, 15 mine maps) apply to all three as field-level | | | | report, map | CC BY | |
| qdex_reference_follow (MINOCC `Biblio`, `Company reports`) | not measured | not measured | not measured | not measured | | | zip refuses this address (403) |
| qld_abandoned_mines_layers, within 1.5 km (layer: n) | 14:1, 63:151, 70:2, 75:3, 90:3, 95:4, 110:2 | 14:1, 63:80, 75:1, 85:1, 95:5 | 14:2, 63:34, 90:1, 95:1, 110:1 | 15 layers, 23,615 features statewide | point, polygon | CC BY (service) | no files |
| layer 45 by `minocc_id` | 14 | 0 | 9 | | point | | |
| layers 44, 60, 25, 62 | 0 | 0 | 0 | 0 | | | none of the three sites is near a vent, remediation shaft, urban area or outline |
| MiningResources layer 12 (MINOCC detail) | work_extent "~453 DEEP" | "120 LONG AND 80 DEEP" | "107 LONG, 2 WIDE AND 120 DEEP" | 287 of 376 have a work_extent; 0 have remarks | text | CC BY | the layer carries no references, no related-occurrence ids |
| heritage_register (QHR XML) | 1 (600681 Vulcan Mine and Headframe, 5,000+ chars of history) | 0 | 0 | 7 entries mention Irvinebank, 4 name it (State Treatment Works, School of Arts Hall, State School, a railway) | listing + history text | CC BY 4.0 | XML, 28 MB, text inline |
| tenement_history, current (MineralTenement layer 0) | EPM 27487 at point | EPM 27487 | EPM 27487 | | tenement | not stated on the layer | no historic leases |
| tenement_history, QSA mineral leases 1871-1940 (CSV) | 11 rows (Vulcan Tin Mining Co, Vulcan Hope Tin Mining Co; ML 469, 1188, 2419 ...) | 0 | 0 | 37 rows with Irvinebank in company/notes | index row + image link | CC BY 4.0 | images behind archivessearch (403 here) |
| state_library_search: SLQ mining accidents 1882-1945 (CSV) | 30 rows named Vulcan, all geocoded within 1.5 km | 9 rows by name, none geocoded (district Irvinebank or Herberton) | 0 | 25 rows with district Irvinebank | event rows | CC BY 4.0 | |
| ozmin_references (GA deposits, MineView, occurrences, from bronze) | occurrence only (337160); no deposit or MineView record | deposit + MineView + occurrence, synonym "Kelly Norman" | deposit + MineView + occurrence, company Monto Minerals NL | 936 QLD deposit rows, `LINKED_FILES` is "N" on all | record | CC BY | no references or links anywhere |
| wikipedia_wikidata | "Vulcan Mine" article (top hit); no Wikidata item | none specific (top hit is the Irvinebank State Treatment Works, field-level) | none specific (top hit "Irvinebank") | Irvinebank locality Q6074417 | article | CC BY-SA | text via API |
| thesis_search (OpenAlex, titles only) | 10 hits, top "John Moffat of Irvinebank: a biography" (field) | 5 | 23 | 112 | thesis, paper | metadata CC0 | |
| company_report_web_search, asx_announcements_search | 3 harness searches only, section 4 | | | | | | |
| state_archives_search, trove_api, mindat | blocked or unmeasured, section 7 | | | | | | |

Reading it: for these three mines the catalogue name search is nearly exact (3 of 3 reports are right) but small. The
larger yield is context: 40 Irvinebank-titled records, the heritage history of Vulcan, 30 accident rows for Vulcan, 11
lease-index rows, and the 150 workings per site from the openings layers.

## 3. Yield across the QLD exemplars (counts, not lists)

Fifteen sites, chosen in [qld-exemplars.yaml](qld-exemplars.yaml). Name matches are substring counts and include
homonyms; they are an upper bound.

| Exemplar | GSQ title phrase | GSQ name + area | GSQ footprint at point (first 100) <= 100 km2 | Heritage (mine-named entries in area) | Accident rows (name) | Lease-index rows (name) | Wikipedia top hit | Current tenements at point / 1.5 km |
|---|---|---|---|---|---|---|---|---|
| Vulcan Tin | 1 | 1 | 2 | 2 | 30 | 11 | Vulcan Mine (A) | 1 / 2 |
| Governor Norman | 1 | 3 | 2 | 2 | 9 | 0 | field | 1 / 1 |
| Great Southern Tin | 1 | 1 | 1 | 2 | 0 | 0 | field | 1 / 1 |
| Unnamed 084722 | n/a | n/a | 2 | 2 (field) | 0 | 0 | field | 1 / 2 |
| Palmer River | 113 | 160 | 0 | 1 | 1 | 0 | Palmer River (field) | 1 / 3 |
| Herberton Deep Lead | 6 | 6 | 10 | 1 | 1 | 0 | wrong | 1 / 4 |
| Ruddygore (Chillagoe) | 20 | 5 | 1 | 1 | 7 | 5 | Chillagoe smelters (field) | 1 / 1 |
| Charters Towers | 327 | 570 | 31 | 2 | 0 | 29 | town | 2 / 15 |
| Mount Wright (Ravenswood) | 27 | 14 | 3 | 2 | 0 | 0 | none | 2 / 3 |
| Gympie | 162 | 266 | 0 | 1 | 126 | 39 | wrong | 1 / 3 |
| Mount Morgan | 221 | 275 | 19 | 1 | 1,172 | 100 | Mount Morgan Mine (A) | 1 / 30 |
| Croydon | 206 | 331 | 0 | 0 | 15 | 40 | town | 1 / 4 |
| Kidston | 58 | 155 | 8 | 1 | 4 | 0 | Kidston Gold Mine (A, 2nd) | 2 / 2 |
| Jeebropilly | 8 | 41 | 9 | 0 | 0 | 0 | Jeebropilly Mine (A) | 1 / 4 |
| Unnamed 308897 (almost no records) | n/a | n/a | 0 | 0 | 0 | 0 | wrong | 0 / 0 |

Wikipedia top-1 relevance over the 15: 4 about the site (A), 7 about the town or field, 4 wrong or none. Wikidata had an
item for 5 of 15. The unnamed prospect gets only field-level material; the site with almost no records gets none, only
the 291 footprints that cover its point, none under 100 km2.

AbandonedMines layer counts within 1.5 km for all 15 are in the JSON the probe writes (`probe_am_layers.py`). Highlights:
layer 63 (underground workings) 151, 80, 34, 157, 63 at the Irvinebank/Herberton sites, 193 at Croydon; vent layer 44
only at Charters Towers (120) and Gympie (136); remediation shafts (60) only at Charters Towers (106); Mount Morgan has
tailings 7 and mineral-material polygons 16. Exemplars with none of the fifteen layers: Palmer River, Mount Wright,
Kidston, Jeebropilly, the almost-empty site.

## 4. Routines: yield, precision, cost per call, blockers

Cost per call is measured wall time at the polite gap, bytes returned.

| Routine | Yield on the exemplars | Link precision (section 6) | Cost per call | Blockers and limits |
|---|---|---|---|---|
| gsq_report_search | title phrase: 3/3 right on Irvinebank; 6 to 570 hits on the large exemplars | title phrase 100% (n=3); name + area text 40% strict, 80% field-or-better (n=5); footprint see section 6 | 1 request, 2.7 s per 1,000 slim rows (219 B/row), 5.7 s per 100 full rows (21.7 KB/row on old reports, 55 KB/row on the Irvinebank mix) | `fl=` gives only name, title, licence and file date; permit and owner need full records. Footprint polygons are coarse. |
| qdex_reference_follow | unmeasured. No CR number appears in the 1,797 heritage histories; 13 MINOCC remarks mention a report | n/a | one 44.6 MB zip | zip returns 403 (AWS load balancer) from this address with a plain GET or a range request. Playwright is not installed here; D83 step 3 not repeated. Needs the owner's connection or the pinned copy. |
| qld_abandoned_mines_layers | 23,615 features in 15 layers; 3 layers already landed (21,874 rows) | spatial join only | 1 request per layer count (1.5 s), 2,000 records per page | layer 45 spatial queries fail on the server (mixed SRID error 400); `where minocc_id = n` works and returned 14, 0, 9 for the three sites. Layer 62 has 275 outlines, none near the exemplars. |
| tenement_history | current only: 5,501 granted/applied tenements (2,717 EPM, 2,462 ML, 322 EPC); each exemplar sits in 1 or 2; QSA leases CSV 27,865 rows | lease numbers recur across districts: 1 of 10 report-title lease numbers found in the CSV, and that match is a 1926 Herberton lease, probably a different lease | 1 request for 11 MB (5.8 s) | no open historic lease polygons found; the 1:2.5M historic-lease capture (mr009482) is a map. |
| heritage_register | Vulcan, Mount Morgan, Chillagoe, Gympie, Great Northern, Kidston, Palmer dredge all have entries; Governor Norman and Great Southern none | name exact: right for Vulcan; no coordinates in the XML | 1 request, 28.3 MB, 7 s | boundaries (SHP/GPKG, 1 MiB) are behind a catalogue search page, not tried. Local heritage registers (council planning schemes) not measured. |
| state_archives_search | the CSV indexes on data.qld.gov.au (128 datasets) give lease and similar rows | see section 2 | 1 request per CSV | `archivessearch.qld.gov.au` answers 403 from this address, including `robots.txt`; images unreachable. |
| state_library_search | SLQ mining accidents CSV (35 SLQ datasets on data.qld.gov.au) | name + district: 30 of 30 Vulcan rows within 1.5 km | 1 request, 2.1 MB | `onesearch.slq.qld.gov.au` robots disallows `/discovery/search` and sets a crawl delay of 10 s, so catalogue search is not automated. |
| trove_api | not searched | n/a | n/a | `api.trove.nla.gov.au/robots.txt` is `Disallow: /` for all agents; a key route exists but the terms are on trove.nla.gov.au pages that disallow Claude agents (section 11.7 of SPEC-PIPELINE) and were not read. Owner action: key and terms. |
| ozmin_references | 0 references: `LINKED_FILES` is "N" for all 936 QLD deposit rows | n/a | local | GA's records carry synonyms (350 of 936), companies and a deposit group, no documents. |
| wikipedia_wikidata | 4/15 right article, 5/15 Wikidata item | 27% strict, 73% field-or-better | 3 requests per site at 8 s | search ranking favours towns. A SPARQL query for all QLD mines would be one request; not run. |
| mindat | not measured | n/a | n/a | `www.mindat.org` answers 403 to a plain request; its API needs a key. |
| thesis_search | OpenAlex counts only; JCU ResearchOnline `/cgi/` disallowed, the search page was not queried; CORE needs a key | titles only, unchecked | 1 request per site | titles of OpenAlex hits are mostly generic ("Abandoned mine clusters ..."). |
| company_report_web_search, asx_announcements_search | **unmeasured**: no search API key in the environment (`ANTHROPIC_API_KEY` absent). Three searches through the harness's own web search tool, indicative only: Vulcan 3 relevant of 17 results (Wikipedia, a qld.gov.au remediation page, a trade note); Kidston 0 ASX items of 17 (other companies); Governor Norman 1 relevant of 15 (the GA record) | n/a | n/a | `www.asx.com.au/robots.txt` disallows `/search*`; the announcement feed needs a ticker per company. |

Queries each web routine would run, for three exemplars (templates; `{n}` name, `{a}` area, `{c}` commodity, `{co}` company from GA):

- company_report_web_search: `"{n}" {a} mine report`; `"{n}" {a} {c} exploration report site:*.com.au`; `"{co}" "{n}" annual report`.
- asx_announcements_search: `"{co}" ASX announcement {n} {a}`; `site:announcements.asx.com.au "{n}" {a}`; needs the ticker from the owner column.
- thesis_search: `"{n}" {a} thesis`; `{a} {c} geology thesis site:researchonline.jcu.edu.au`; OpenAlex `search={n} {a}`.

| Exemplar | `{n}` | `{a}` | `{c}` | `{co}` (GA) |
|---|---|---|---|---|
| Kidston | Kidston | Einasleigh | gold | none in GA; later owners from a web result |
| Mount Wright | Mount Wright | Ravenswood | gold | EMR Capital Group |
| Vulcan Tin | Vulcan | Irvinebank | tin | none |

## 5. Full-harvest cost, per routine

| Routine | Records | Bytes | Requests | Time at a polite rate | Refresh |
|---|---|---|---|---|---|
| gsq_report_search, index only (`fl=`) | 193,482 packages (107,791 reports, 10,958 map collections, 63,656 boreholes); reports alone 108 requests | about 42 MB all, 24 MB reports | 194 (all), 108 (reports) at 1,000 rows | about 10 min at a 3 s gap | `metadata_modified` filter; reports changed through July 2026; daily incremental is a few requests |
| gsq_report_search, full package records (resource lists, permit, owner, footprint) | 107,791 reports | 2.3 GB (21.7 KB/row, old reports) to 5.9 GB (55 KB/row, Irvinebank mix) | 1,078 at 100 rows | about 2 to 3 h | same |
| GSQ files, report OCR text (`.docx`/`.txt`) | about 90% of reports (256 of 286 in the field) | median 0.56 MB, mean 2.0 MB per file: 54 to 194 GB statewide | about 97,000 | 54 h at one per 2 s | static after open-file date |
| GSQ files, PDFs and TIFF page scans | most pages | not sized (the API gives size only for 256 of 286 reports, all text files); the field's 286 reports have 139 with TIFFs | per page | not estimated | static |
| GSQ map collections, files | 10,958 | mean 35 MB (16.8 median): about 380 GB | 11,000+ | not worth it; link only | static |
| All GSQ files | | blocked from this address by the portal WAF (docs/qld-report-files.md); all 27 earlier probes challenged | | | needs the owner's connection (D83 step 5) |
| qdex_reference_follow (MINOCC database zip: `Biblio` 62,045, `Company reports` 29,956, `Text` 51,978) | 21,290 sites | 44.6 MB | 1 | seconds | the owner's pinned copy; revision date in the manifest |
| qld_abandoned_mines_layers | 23,615 features | about 15 to 30 MB with geometry (estimate) | about 21 pages | under 2 min | irregular; layer `rehab_yr` and `date_current` fields |
| MINOCC detail (layer 12) | 21,380 rows | landed | landed | landed | `date_current` |
| heritage_register | 1,797 places | 28.3 MB | 1 | 7 s | non-regular (resource modified 2026-06-11) |
| tenement_history, current layer | 5,501 | small | about 6 | under 1 min | continuous |
| tenement_history, QSA leases CSV | 27,865 | 11.0 MB | 1 | 6 s | static |
| state_library_search, SLQ accidents CSV | 8,903 | 2.1 MB | 1 | 4 s | static (updated July 2026) |
| ozmin_references | 936 QLD deposit rows | landed | landed | landed | GA release |
| wikipedia_wikidata, per site | 21,000 QLD registry sites | small | 2 per site = 42,000 (12 h at 1/s), or 1 SPARQL query plus a category listing | | live; weekly |
| trove_api, state_archives_search, mindat | not measurable | | | | |

## 6. Link precision

Candidates for the three test sites: every GSQ record from the title phrase, name + area, "Irvinebank" in title and
footprint searches, 132 unique records, 67 of which come from methods that returned a plausible set. I read titles and
the permit field only (no files) and labelled each against each site: **A** about the site; **F** about the field or a
permit or map covering it; **N** about a neighbouring site (Town Talk/Tornado, Valetta); **X** unrelated or not
decidable from the title. The three A items are cr015690 (Vulcan), cr014454 (Governor Norman) and cr019584 (Great
Southern). EPM 14741, 14016 and 16231 "Herberton-Irvinebank" annual reports and the 15 Irvinebank mine maps are F.

| Match method | n (site-item pairs) | A | F | N | X | Strict (A) | Lenient (A+F) |
|---|---|---|---|---|---|---|---|
| title phrase of the site name | 3 | 3 | 0 | 0 | 0 | 100% | 100% |
| name + area, full text | 5 | 2 | 2 | 0 | 1 | 40% | 80% |
| "Irvinebank" in title (NAME_PLACE, field) | 123 | 0 | 114 | 3 | 6 | 0% | 93% |
| footprint <= 1,000 km2 at the point | 105 | 1 | 66 | 1 | 37 | 1% | 64% |
| footprint 1,000 to 25,000 km2 | 193 | 0 | 10 | 0 | 183 | 0% | 5% |
| footprint > 25,000 km2 | 2 | 0 | 0 | 0 | 2 | 0% | 0% |

Footprint recall of the three A reports: 1 of 3. cr019584 is a point-sized footprint; cr015690 does not come back from
a bbox search at all; cr014454 has an extent of 184,000 km2 that does not contain any of the three sites. Only 1 to 2
reports per site have a footprint under 100 km2, and one of those is cr014477 (Town Talk and Tornado, ML 201816) which
is a neighbour. The median footprint of the 1,055 field records is 21,650 km2. The point query was limited to the first
100 of about 190 results per site, so the footprint rows are a sample.

Other precision measurements:

| Rule | Result |
|---|---|
| permit numbers parsed from the title vs the record's `resource_authority_permit` | 214 reports have both; equal on 189 (88%), title has extra numbers on 16, fewer on 5 |
| SLQ accident rows named "Vulcan" within 1.5 km of Vulcan | 30 of 30 |
| SLQ accident rows within 1.5 km of Vulcan, by position alone | 35, of which 5 are other mines (86%) |
| QSA lease numbers from report titles found in the lease CSV | 1 of 10, and that one a different era and district |
| Wikipedia top hit is about the site | 4/15 strict, 11/15 lenient |

A name alone is safe here only because the three names are rare in the catalogue (Vulcan 1 report, Governor Norman 1,
Great Southern Tin 1). "Vulcan" names 7 registry sites in Queensland and 5 near Irvinebank; "Great Southern" names 5.

## 7. Blockers

| Source | What happened |
|---|---|
| GSQ file store | portal WAF challenge from datacentre addresses, 27 of 27 earlier, raw S3 URLs 403 (docs/qld-report-files.md); nothing requested here |
| MINOCC database zip | 403 from the AWS load balancer to a plain GET and a 1 KB range request; no other official distribution found (data.qld.gov.au `ds000004` lists no resource) |
| ArcGIS layer 45 | spatial queries error (mixed SRID); attribute queries work |
| archivessearch.qld.gov.au | 403 on `robots.txt` and presumably the site |
| onesearch.slq.qld.gov.au | robots disallows search paths, crawl delay 10 s |
| api.trove.nla.gov.au | robots disallows everything; key required; terms unread |
| www.mindat.org | 403 from this address; API key required |
| asx.com.au | `/search*` disallowed; no undocumented endpoint used |
| JCU ResearchOnline | `/cgi/` disallowed; search not queried |
| Web search | no API key in the environment; harness search used three times, not a pipeline route |
| Wikipedia API | answered 429 to 10 of the first 45 requests at a 2.5 s gap; every site completed at 8 s |
| Heritage boundaries | only reachable through a catalogue search page; not tried |

## 8. Recommended bulk-harvest order, by yield per cost

1. **heritage_register**: 1 request, 28 MB, 1,797 places with full history text; the best narrative text per request
   measured (Vulcan's entry names 1888, the 9,000 tons of black tin, the 305 m depth).
2. **qld_abandoned_mines_layers** (remaining layers 44, 60, 62, 14, 25, 85 to 110): about 21 requests; 23,615 features,
   150 workings per site near Irvinebank; join on `minocc_id` for layer 45.
3. **SLQ accidents and QSA leases CSVs**: 2 requests, 13 MB; position-linked accident rows (Vulcan 30 of 30) and lease
   holders. Link by position or name plus district, not lease number.
4. **gsq_report_search, slim index** (108 requests, 24 MB for reports): the permit, title and date for every report;
   follow with full records only for reports whose title or permit matches a site (section 6).
5. **MINOCC database zip** from the owner's connection or the pinned copy (1 request, 44.6 MB): `Biblio` and `Company
   reports` are the only key-based links to reports; this should come before any text or footprint method.
6. **tenement_history, current layer** (about 6 requests): permit numbers join annual reports to ground; no historic
   polygons.
7. **wikipedia_wikidata** as one SPARQL query for all Queensland mines, not 42,000 searches.
8. **GSQ OCR text and PDFs** by interest tier from a non-cloud connection: 54 to 194 GB for the text alone; tier by
   site importance.
9. **Search-API routines** (trove_api, company_report_web_search, asx_announcements_search, thesis_search): wait for
   keys and the Trove terms; test with the templates above, 10 searches maximum.
10. **mindat, archivessearch, SLQ catalogue**: skip until terms are read.
