# Tasks

**After the cutover** (review of sprint 2, ruling 8, `docs/minetl/rebuild/SPRINTS.md`): no table the app reads comes
from this change, and its measurement wants the iMac to itself.

## 1. Selection and OCR

- [ ] 1.1 Add the layout selection rule to `catalog/rules.yaml` (the file and its reconciler are `unify-layer` 6.1) and a test. Verify: the rule selects the expected pinned pages and no others.
- [ ] 1.2 Implement `ocr_pages` behind the OCR port for pages that failed the usability check. Verify: those pieces of kind `page` gain text with `text_origin = ocr`; no other page changes.
- [ ] 1.3 Verify downstream reuse. Verify: after OCR, the passages and the readers over them run for the new text only, with no code change.

## 2. Layout

- [ ] 2.1 Add `Parser`, `Element`, `Parsed`; implement the chosen backend under `producers/backends/`. Verify: pyright strict; no parser import outside that directory.
- [ ] 2.2 Write `test_parser_contract.py`. Verify: passes for the chosen backend.
- [ ] 2.3 Implement `parse_layout`, writing pieces with ids per design section 8. Verify: pinned expectations.
- [ ] 2.4 Figure classes and table classes at parse time. Verify: pinned plans are classed as drawings or maps; no model call beyond the parser's own.

## 3. Measurement and close

- [ ] 3.1 Counters. Verify: each selected PDF is opened once; an unselected PDF is never opened; a second run opens none.
- [ ] 3.2 Run on the iMac in the container; write seconds per page for layout and OCR and peak memory to `measurements.md` of this change.
- [ ] 3.3 Stop Colima; prune only images tagged `minetl`. Verify: `colima status` stopped.
- [ ] 3.4 Update the change's design, the facet summaries and the specs. Verify: `openspec validate --all --strict`.
- [ ] 3.5 Run `uv run pytest -q` once and write the result in the pull request.
