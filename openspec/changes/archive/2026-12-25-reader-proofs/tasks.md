# Tasks

## 1. The proofs

- [x] 1.1 `file_xml` and `file_sparql` in the table of cases. Files: `tests/minetl/rebuild/serving.py`. Verify: `test_the_file_connector_passes_the_adapter_contract` and `test_stored_bodies_decode_to_what_the_connector_decodes` run both.
- [x] 1.2 Pinned copies through the contract suite, with a client that fails every request. Files: `tests/minetl/rebuild/test_landing.py`. Verify: `test_pinned_copies_pass_the_adapter_contract_without_a_request`; it reads the stored bodies with an empty staging store.
- [x] 1.4 The description of a pinned layer is a stored body. Files: `src/minetl/connectors/{arcgis,arcgis_staged,drive,kind}.py`. Verify: 1.2, which failed before with `NotStagedError`; `test_minetl_arcgis_staged.py` and `test_live_entries.py` unedited.
- [x] 1.5 (lead) The 5 sources read again: `run <the 5> --no-publish --accept` each. Verify: no request; the same rows as before; each snapshot holds a body of part `aux` for each layer. Done 2026-12-25: no request, 13,176 rows with the same content hashes, a body for each layer.
- [x] 1.3 Rows S2, S7, S8, H10 and R7 of `PARITY.md` name their proof, and the counts follow. Verify: the counts are those of the rows; `openspec validate --all --strict`; the gate.
- [x] 1.6 A host that answers only one machine is not asked from another, through the client the commands build. Files: `tests/minetl/rebuild/test_browser_step.py`. Verify: `test_a_host_that_answers_one_machine_is_asked_from_it_alone`.
