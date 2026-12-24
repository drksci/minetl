# Tasks

- [x] 1.1 Settle the design from the documents: the number of links and their depth. Verify: written in `design.md`, with
  the request count a full read costs
- [x] 1.2 Read the linked files as a collection. Verify: `test_adapter_kml_links.py` over a written tree, with a kill
  halfway and a cap that ask for no finished file again, a bad file that costs itself only, and a link to another host
- [x] 1.3 Ask again with the server's ETag, and repeat no row. Verify: the two refetch tests there, which fail without
  the change to `land.py` or `run.py`
- [x] 1.4 `ca_on_mineral_inventory` loses `waits_for`. Verify: on 2026-12-24 the listing gave 1,379 files, and one `check`
  of five was `ok` with 16 rows
