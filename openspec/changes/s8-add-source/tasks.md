# Tasks

`discover` (#262) is merged first (sprint 1, task 1.4 of `docs/minetl/rebuild/SPRINTS.md`). Group A is sprint 2
(task 2.3), group B after the cutover; one worker and one pull request each.

## A. The command (sprint 2)

- [x] A.1 `runner/add.py` and the `add` command: recognise the kind from the URL and one `probe`; a server goes through `discover`. Verify: recorded responses for an ArcGIS layer, a WFS, an OGC API and a CKAN record each give the right kind; a kind with no connector exits 1 and names it.
- [x] A.2 Draft the entry: key, watermark, page size, CRS, licence as given, title and summary from the publisher's metadata. Verify: the draft loads through the catalogue's own loader; every inferred value is written in the file; a value not found is absent from the file and named in the output.
- [x] A.3 Draft the mapping: column-to-property suggestions from names and types against the ontology, every line marked as suggested. Verify: a fixture layer with `NAME`, `COMMODITY` and a geometry gets three suggestions; a column with no match gets none and is listed.
- [x] A.4 Run `check` on the draft against a temporary copy of the catalogue, as `discover` does; print the next step. Verify: `catalog/` is unchanged after the command; a failing `check` prints its error class and exits 1.
- [ ] A.5 `README.md` (the command table) and `PLAN.md` section 1a say what is built. Verify: `openspec validate --all --strict`; the fast tier once, with the result in the pull request.
- [ ] A.6 (lead) The demonstration on the iMac, on one source from `status`'s `no reader` lines. Verify: `status <source>` says `live`.

## B. Storage, completion, extent, companions (after the cutover; review of sprint 2, ruling 8)

- [ ] B.1 `storage` (`keep`, `reference`, `never`) and `completion` (`all`, `metadata`, `sample`) as keys of an entry, read by landing. Verify: with `reference` the record of the fetch is kept and no body is; with `metadata` a collection's files are not fetched; an entry without the keys behaves as today.
- [ ] B.2 `add` proposes both from what it measures (licence, declared size, range support) and writes the reason beside the value. Verify: a fixture of 200 GB declared proposes `reference` with its reason; unsure proposes `keep`.
- [ ] B.3 `add` records the extent a server or file states for a resource. Verify: a WFS capabilities fixture and an ArcGIS layer fixture each give a bbox in the draft; none is used as a record's position.
- [ ] B.4 `add` detects a text file beside a document by name or type and says so in the draft. Verify: a CKAN record fixture with a PDF and an "OCR extract" names the pair.
- [ ] B.5 `NAMING.md` and `PLAN.md` section 1b say what is built. Verify: `openspec validate --all --strict`; the fast tier once, with the result in the pull request.
