# Handoff: Queensland portal links (Track A, D72)

Written 2026-12-13. PR: drksci/ama#38 (draft, branch `claude/qld-portal-links`). Status of Queensland report files: **in progress** (D65), not blocked.

## What was done
- `src/ama/qld_links.py` (stdlib only): `portal_link(dataset_id, resource_id, raw_url)` and `resource_links(dataset_id, resource)` -> `{raw_url (provenance), portal_link (locator)}`. Portal-host URLs come back unchanged; anything else that is not https `*.amazonaws.com/` raises `ValueError`.
- `scripts/qld_file_check.py`: single file, stdlib only, carries a copy of `portal_link`. 11 listed records (9 `cr`, 2 `mr`), up to 3 formats each (27 files). Raw URL once (status only), portal link with a 1 KB Range request, redirect followed by hand; 1 request/s, honest UA, two attempts for network errors only, signed query never printed or stored, challenge recorded and skipped. Prints an aggregate table, writes a per-file JSON.
- `tests/test_qld_links.py`: offline, real-shaped fixtures (cr008891, cr067749); asserts script copy == module; mocked signed redirect proves only the host is kept.
- `docs/qld-report-files.md`: finding, rule, what is verified, plan.

## Decisions / spec deviation (needs the lead)
The brief's rule (`%2f` -> `%25252f`) does not cover raw URLs with literal `/` (host `s3-ap-southeast-2`). I implemented the double URL-encoding of `"/" + path`, which equals the brief's rule where it applies. Evidence: the API's own `download_url` was reproduced for 1,044 of 1,044 sampled resources (120 reports); the literal rule reproduced 918. If the lead prefers the literal rule, the two copies of `portal_link` change together (a test enforces it).

## Numbers
Cloud baseline (this environment): 27 files / 11 records; raw 403 x21 (6 were already portal links); portal 202 x27 with `x-amzn-waf-action: challenge` x27; 0 bytes read. Verified from a non-cloud connection: one record (cr008891, by the owner) only.

## Open items
1. Owner runs the script from home and shares the aggregate (the JSON holds no signed URL).
2. If it works: fetch from a non-cloud origin (owner's machine as a self-hosted runner, honest UA, polite rate). Not built.
3. The email draft (`docs/outreach/gsq-report-files.md`) stays unsent unless the owner decides.
4. No adapter, scheduled fetch or DECISIONS entry was added.

## Next step
Owner's run result -> a fresh session decides on the non-cloud fetch route. Read first: `docs/qld-report-files.md`.
