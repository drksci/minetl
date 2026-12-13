# Queensland report files: portal links (finding and plan)

Status: **in progress** (DECISIONS D65), not blocked. Nothing here is proven beyond one
record; the script in `scripts/qld_file_check.py` is how that gets tested from a connection
that is not a cloud host. Outreach draft: `docs/outreach/gsq-report-files.md` (unsent; the
owner decides).

## Finding

- The CKAN catalogue API (`package_show`, `package_search`) lists report files as raw S3
  URLs (`gsq-prod-ckan-horizon-public.s3[.-]ap-southeast-2.amazonaws.com/...`). Raw URLs are
  unsigned and answer 403 from everywhere (21 of 21 probes from this environment too).
- The portal signs the request: a portal download link answers 302 to the same object with a
  temporary signature, then 206 for a range. Measured by the owner on one record (cr008891,
  1 KB ranges, home/mobile connection).
- From cloud origins the portal answers a WAF challenge (202, `x-amzn-waf-action: challenge`):
  27 of 27 portal probes from this session's environment, 2026-12-13. So the route only works
  from a non-cloud connection. The browser's own Download button showed a reCAPTCHA error;
  that was not bypassed and must never be.
- Map-collection items (`mr...`) and OCR `.docx` resources come from the API as portal links
  already (no raw URL); `qld_links` returns those unchanged.
- The API also returns a `download_url` for each raw-URL resource. It is the same portal
  link, and is used here only as a test oracle (see below), not as a separate source.

## The link rule

`src/ama/qld_links.py` (standard library only):

    https://geoscience.data.qld.gov.au/data/dataset/{dataset_id}/resource/{resource_id}/download/{p}

where `p` is `"/" + (everything after ".amazonaws.com/" in the raw URL)` URL-encoded twice.
For the usual raw shape (`Report%2f8891%2fDocument%2f953310%2fcr_8891_1.tif`) that is exactly
the brief's rule: `%252F` + the path with each `%2f` (any case) replaced by `%25252f`.
Raw URLs with a literal `/` (host `s3-ap-southeast-2`, e.g. cr067749's zip) encode to
`%252F`; the brief's literal wording does not cover them, the double encoding does, and the
two agree wherever the brief's rule applies.

Checked against the API's own `download_url` on 1,044 raw-URL resources from 120 reports
(gold/coal/tin/copper searches): the double-encoding rule reproduced all 1,044; the brief's
literal `%2f` replacement alone reproduced 918 (the rest have literal slashes). Not proven for
every resource: re-run the comparison when the catalogue changes.

`portal_link(dataset_id, resource_id, raw_url)`: a portal-host URL is returned unchanged;
anything that is neither portal nor https `*.amazonaws.com/` (or has a query string, or a bad
id) raises `ValueError`. `resource_links(dataset_id, resource)` returns
`{"raw_url": provenance, "portal_link": locator}` (`raw_url` is `None` when the API already
gave a portal link). The script carries a copy of `portal_link`; a test asserts identical output.

## Verified, and what the script will show

Verified: one record (cr008891), by the owner, from a home/mobile connection: raw 403,
portal 302 then 206 for a 1 KB range. Everything else is untested from a non-cloud origin.

`python3 scripts/qld_file_check.py` (one file, no repo imports) probes 27 files from 11
records (9 company reports `cr...`, 2 map collections `mr...`; TIFF, JPEG, PDF, ZIP, XLSX,
JSON): raw URL once (status only), then the portal link with a 1 KB Range request, redirect
followed by hand. At most 1 request/s, honest User-Agent, two attempts for a network error
only, never more than 1 KB read per file, TLS always verified, the signed query string never
printed or stored. It prints an aggregate table (type x extension x outcome; raw, portal and
final statuses; WAF header; magic-bytes match) and writes a per-file JSON report. A challenge
or CAPTCHA is recorded and the script moves on.

Cloud baseline (this environment, 2026-12-13): raw 403 x21 (6 files were already portal
links); portal 202 x27, WAF `challenge` x27; 0 of 27 files; 0 bytes read.

What a good run from home looks like: portal 302, final 206, 1,024 bytes, magic bytes match
the extension, for most files. Anything else (challenge, 403, a non-matching magic number)
is the finding, to be written up as such.

## Plan (stated, not built)

1. The owner runs the script from home and shares the aggregate (the JSON holds no signed URL).
2. If it works for the sampled types: fetch from a non-cloud origin, i.e. the owner's
   machine as a self-hosted runner, honest User-Agent, polite rate (the draft email offers
   one request per two seconds, at night, cached), no challenge handling of any kind.
3. Or access granted by the survey (the email draft, unsent unless the owner decides): a
   sanctioned bulk route or bucket read access would replace all of the above.
4. No adapter, no scheduled fetch and no site change is part of this step.
