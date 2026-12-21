# QLD exemplars: procedural extraction before inference

Companion to [irvinebank-source-yield.md](irvinebank-source-yield.md). Code: `scripts/experiments/extract_rules.py`
(rules), `measure_work_extent.py`, `measure_heritage_text.py`, `measure_gsq_rules.py`, `measure_families.py`. All
experimental, none wired into the pipeline. Exemplar choice and reasons: [qld-exemplars.yaml](qld-exemplars.yaml)
(15 sites and the Irvinebank field).

## 1. Which text was available

The report text (GSQ OCR `.docx`) could not be fetched from this address, so the narrative trials ran on the text that
is open and reachable: the Queensland Heritage Register histories (1,797 entries, 55 of which have a mining word in
the name; 472 have one in the name or text), the MINOCC `work_extent` strings (21,380 rows, 11,694 non-empty), the GSQ
catalogue metadata (1,055 Irvinebank-field records) and the two CSV indexes. The results for narrative rules therefore
describe heritage-register prose, which is edited and consistent. Company-report OCR will be worse. Hand-labelled
samples are small (15 to 30 each), so a precision figure below is good to about plus or minus 15 points.

## 2. Procedural against inference, per target value

Coverage is the share of eligible items where the rule fires. Precision is from my hand check of a seeded sample of
what it returned.

| Target value | Procedural method | Coverage | Precision (n hand-checked) | What is left for a model, with examples |
|---|---|---|---|---|
| depth, length, width from MINOCC `work_extent` | regex on "n LONG, n WIDE AND n DEEP", "nM L X nM W X nM D", "~", ">", "46k" | 96.6% of 11,694 non-empty strings (11,297); 55% of all rows have the string at all | 25 of 25 sampled parses right; comparators `>` and `~` are dropped, so 3 to 5% of values are lower bounds written as exact | 397 strings: "BACKFILL", "NO 1 SHAFT TO 10 M, NO 2 SHAFT TO 18 M ..." (per-shaft depths), "2X2 METRES" and "200M X 5M" (unlabelled dimensions; order is a guess), "400M ALONG CREEK" |
| depth from narrative | regex number + unit (ft, fathom, chain, m) with a role word and a mining sentence gate; dual units deduplicated | 45 of 1,797 heritage entries give a gated depth (105 candidates); 4 of 6 hand-picked exemplar entries | 12 of 20 (60%) over all entries; 12 of 15 (80%) when the entry is a mine place | "the shaft ... 2,552ft" is right, but "Six shafts aggregating 440 feet" (footage, not depth), "a 20 feet depth of overburden", "water table at 70ft" pass the rule. Which of several depths is the site's current depth. Vulcan's heritage text says 305 m, MINOCC says ~453: a conflict a rule can flag but not settle. |
| length of drives and tunnels from narrative | same, role "driven/drive/long" | 545 role-tagged measures, not scored | not scored | what the length refers to |
| working type (shaft, adit, portal, decline, open cut, alluvial) | (a) layer feature codes crosswalk; (b) word lexicon with "incline" to DECLINE, "winze" to SHAFT, "tunnel" to ADIT | (a) all rows in the three openings layers; (b) 293 of 472 mining-related entries have a hit | (b) 8 of 9 (89%) against the registry's working types for the entries that match an exemplar | (b) recall about 38% (8 of 21 registry types): text says "shaft" and "adit" but not "portal", "mullock" or "pit". Mill, smelter, tramway are not working types. A "portal" versus an "adit" distinction when the text says "tunnel". |
| discovery or opening year | regex "discovered, first worked, taken up, pegged, opened, commenced" + year, mining-sentence gate | 15 of 55 mine-named entries give a discovery-type year, 24 give any year | 13 of 15 (87%) | Vulcan 1888 fills a null the registry has; Mount Morgan returned "established 1886" where the registry has 1882; "the year work stopped" is mostly not stated as a rule-friendly phrase |
| production figures | regex "n tons/oz/lb of commodity" with conversion to tonnes or troy ounces | 34 of 55 mine-named entries (62%), 149 figures | 12 of 16 (75%) | tonnes of ore versus tonnes of metal ("58 tons of tin ore"), money amounts, the period a figure covers, typos ("20.5 tones"), totals versus single years |
| commodities | MINOCC codes (source field) crosswalk; word lexicon for text | 100% where the source code exists; text lexicon built, not scored | source value | by-product versus main commodity from prose |
| working-type and size already in the registry | no extraction needed | | | |
| related sites / group membership | same normalised name, or same first word with a stoplist, within 1.5 km | 2 families (Chance, United; 4 sites) by full name among the 74 named sites near the test sites; the Vulcan family of 4 by first word | Vulcan family: right as a group (4 of 4 are Vulcan leases or near them); whether they are one mine is unknown, since the lease index lists "Vulcan Hope Tin Mining Co" separately from "Vulcan Tin Mining Co" | 75 of the 149 neighbours are `UNNAMED nnnnnn`: only position or lease can group them. "Little Vulcan" is dropped by the stoplist. |
| document-to-site links | in order: title phrase, permit parsed from the title/permit field, name + area text, footprint | title phrase 3 of 3 sites | 100% (n=3), then see yield doc section 6: area text 40%, footprint at point 1% strict | which of the 114 field-level reports concern a given site: needs the text (mentions of the site name or its leases) |
| document type / stream | CKAN `georesource_report_type` code; title rules for the rest | 286 of 286 reports carry the code; title rule fires on 160 and agrees with the code on 157 (98%); map-collection titles: 707 of 708 sorted by keyword (421 mine map, 255 soil/land, 30 geology) | code is source; title rule 98% | the 769 non-report records in the field with no report-type code; "any-other-report" (70 of 286) tells nothing |
| plan vs text page | resource name rule (map, plan, figure, plate, log, section against body, appendix, text) | 2,112 of 2,349 resources classified (90%), 255 are the publisher's OCR file | 24 of 30 (80%) | errors: well logs filed as appendix text, "SURVEY LOGS" text, a land-suitability report titled "survey"; unnamed or misnamed pages and the contents of TIFF scans need a classifier |
| references (leases, permits, report numbers) | regexes for ML, EPM, GML, CR numbers | permit field agrees with the title on 189 of 214 (88%); heritage text names a lease in 3 of 1,797 entries and a report number in none | the lease-number join is the weak step: 1 of 10 found in the QSA index and that one a different lease | resolving a lease number to a place needs district, year and the lease plan |

## 3. What to build first (coverage x precision)

1. MINOCC `work_extent` parser (96.6% x about 100%); already what the registry does for depth, length and width.
   Extend it for `L X W X D` abbreviations (done here, plus 2.6 points), keep comparator flags as bounds.
2. Document type: use the CKAN code, then the title rule (98%), then map-title keywords (99.9% coverage).
3. Permit-number extraction from titles and the permit field (88% agreement) as the tenure join key.
4. Position and district join of dated event rows (SLQ accidents: 30 of 30 for Vulcan).
5. Discovery-year phrases over heritage-style text (87%).
6. Working-type lexicon as a corroborating signal only (high precision, low recall).
7. Production figures with unit conversion, flagged "ore or metal unknown" (75%).
8. Narrative depth only when the entry is a confirmed mine place and the sentence has a working noun and a verb
   from the list (80% in that case, 60% otherwise).

## 4. What is left for inference, and its volume

Not measured on report OCR, so only shapes can be stated, not costs:

- Choosing among several depths, lengths or dates for one site and resolving conflicts (305 m against 453 m).
- Whether a report is about this site or only covers its ground (114 of 123 field-title links on Irvinebank).
- Plan page versus text page for TIFF scans without a name, and reading plans.
- Ore versus metal tonnes, period and units in production prose.
- Grouping the 73 unnamed neighbours into workings of the same mine.

Volume at Irvinebank: 286 reports and 708 map collections intersect the field; most field-level reports do not need a
model to be attached to the field, and only the 3 to 20 site-specific candidates per site do. A rough bound: 150
sites x about 10 candidate documents each. Cost per site cannot be given without the text; it is a measurement for the
first exemplar run.

## 5. Criteria before expanding beyond the exemplars

These must hold on the 15 exemplars, and are checked on a hand-labelled sample per value:

1. Every exemplar has the report-index, heritage, accident, lease and tenement lookups run, each with a recorded
   status (found, none, blocked).
2. Document-to-site link precision of at least 90% for links shown at confidence 0.6 or more, measured by hand on at
   least 100 links, with field-level links labelled as such and kept out of the "about" list.
3. Numeric extraction (depth, length, year, production) at least 90% precision on at least 50 hand-checked values
   per type, with conflicts between sources flagged rather than resolved.
4. The MINOCC database and the GSQ files obtained once from a non-cloud connection, so that key-based links
   (`Biblio`, `Company reports`) exist as ground truth for calibrating the name and footprint methods.
5. A rerun with no new requests (cache) reproduces the same tables, and a second run a week later changes only
   what the sources changed.
6. Blockers recorded per source with the access-ladder step reached (D83), and no source fetched outside its terms.
7. Then widen in this order: all QLD sites with a key link, then QLD unnamed sites by position only, then other
   states one source family at a time, each with its own exemplar check.
