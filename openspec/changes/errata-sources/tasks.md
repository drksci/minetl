# Tasks: errata-sources

In this order; 4 can be built beside 2. Built after `unify-inputs` is merged, which changes `runner/catalogue.py` too.
`unify-layer` task 3.2a waits for 3. Tests: `tests/minetl/rebuild/test_errata.py`, with no network.

- [ ] 1. Name a shadow and find its parent, in `contracts`; the catalogue gives a shadow the country and terms of its parent, with no entry written by hand. Files: `contracts/paths.py`, `runner/catalogue.py`. Check: a conformance vector for the name; a shadow of a source that is not in the catalogue is refused; a source whose own name ends in `_errata` is not taken for a shadow.
- [ ] 2. `errata add`: every row is checked, then one snapshot of the shadow is landed with the rows before and the new ones, through landing's commit. Files: `runner/errata.py`, `runner/__main__.py`. Check: "The first correction" (the parent's snapshots and tables are byte for byte the same); "A row without a reason" (nothing is stored); a `link` of two sources is kept with the source it names first; the same rows added twice land nothing the second time.
- [ ] 3. `run`, `status` and `errata` read shadows; `xx_minetl_errata`, its entry and its path go, with no alias. **Taking its files out of the public store waits for the owner's yes** (`unify-layer/plan.md`, section 6): until then they stay there, and nothing reads them. Files: `runner/{errata,cycle,status}.py`, `contracts/paths.py`, `catalog/sources/xx.yaml`. Check: "One source's corrections change"; `status` shows a shadow as a source; nothing in `src/` or `catalog/` names `xx_minetl_errata`.
- [ ] 4. `withdraw` takes a shadow with its parent. Files: `runner/withdraw.py`. Check: "The source is withdrawn"; a shadow cannot be withdrawn alone while its parent stays.
- [ ] 5. The page Errata and ADR 0010 say what is built; the spec is in line. Files: `docs/guide/errata.md`, `docs/minetl/rebuild/adr/0010-errata.md`. Check: `test_guide.py`; `openspec validate --all --strict`.
