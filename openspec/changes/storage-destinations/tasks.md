# Tasks

Groups are in order, and each is one pull request. After group 3 the change is whole without S3. Tests are in
`tests/minetl/rebuild/`. Development and test runs are on the iMac.

## 1. The cards name no vendor

- [ ] 1.1 `Links` in `store/ports.py`, `HubLinks` in `runner/hub.py`, and `links` on `Publisher`, both adapters and `ReadOnce`. Verify: `uv run pyright`; `test_publisher.py` passes unedited but for the constructor.
- [ ] 1.2 `card.py`, `card_page.py`, `facet_card.py` and `docs_json.py` take their addresses, queries and version text from `links`. The facets `README.md` names the errata only when the dataset holds the list. Verify: the two datasets of the test world, with a list of errata, are rendered on `main` and on the branch; `diff -r` prints nothing, and the pull request says so. `grep -nE "huggingface.co|hf://" ` over the four files finds nothing.
- [ ] 1.3 The messages of `cycle.py` say `links.host`. Verify: `test_cycle.py` passes unedited.

## 2. The lake is a setting

- [ ] 2.1 `runner/lake.py`: `LakeKind`, `Lake`, `lake_at()`. Verify: new `test_lake.py`: the default gives today's two repositories; an unknown scheme, an address with a user part or a query, and a folder inside the store or around it are refused; the refusal does not repeat the address.
- [ ] 2.2 `run`, `land`, `status`, `verify` and `withdraw` take `--lake` (`MINETL_LAKE`); `_hub` goes. Verify: with no setting and no token, `run` prints `HF_TOKEN is not set` and exits 2, as now; `docs.json` differs from `main` only by the option.
- [ ] 2.3 `StoreRaw` reads a cleared file from the `Publisher` it is given; the address in `raw.py` goes. Every place that builds a `StoreRaw` passes one or is shown not to need it. Verify: a cleared pack and a cleared large body are read back through the Hub's double; altered published bytes are refused; with no publisher the error says the file is not here; `grep -rn "hf://" src/minetl/landing src/minetl/store` finds nothing.
- [ ] 2.4 A source is not sent when a snapshot to be sent names a raw file that neither the store nor the dataset has. Verify: a test clears the store, changes the lake, and finds the source failed with the count and nothing of it published; with the files put back it is published.

## 3. A folder can be the lake

- [ ] 3.1 `store/index.py`: `Index`, its Parquet form, and `META_COMMIT` in `contracts/metadata.py`. Verify: a round trip gives the same index; the same files in another order give the same bytes; an index of no files keeps its commit.
- [ ] 3.2 `FilePublisher` keeps `index.parquet` in place of `HEAD`, reads the commit it last read, flushes to disk, and writes the top `README.md`. Verify: the contract test, extended with "reads are of one commit"; `test_publisher.py`'s tests of clones, of a cut commit and of rehearsals pass.
- [ ] 3.3 `IndexLinks` for a folder. Verify: the query of a source's card, a facet's card, the facets `README.md` and the top `README.md` are each run as printed, in the folder, and return the rows; no card holds the folder's path.
- [ ] 3.4 End to end on a folder, through the command line: `run`, `verify`, `status`, clear, decode again, `run`. Verify: `test_lake.py`; the last run makes no commit.
- [ ] 3.5 A rehearsal has the links of the lake and needs no credential. Verify: a rehearsal with an `s3://` address and no key passes, and its cards hold that address.
- [ ] 3.6 The documents: `guide/cli.md`, `guide/publishing.md`, the generated `guide/settings.md`, `PLAN.md` sections 7 and 14, `NAMING.md`, `GLOSSARY.md` (*lake*), and `README.md`'s line on the ADRs. Verify: `test_guide.py`; `npm run build` in `site/`.

## 4. A bucket can be the lake

- [ ] 4.1 `obstore` and, in `dev`, `moto[server]>=5.1.5`. A session fixture starts the server on a free port, with a bucket for each test. A first test settles U1, U2, U3 and U6: both conditions, a multipart put, the e-tag of a get, and a Parquet footer read by range. Verify: it passes on the iMac. If a claim fails, `design.md` is corrected before 4.2.
- [ ] 4.2 `store/s3.py`: `S3Publisher`. Verify: the contract test runs on `hub`, `folder` and `s3`.
- [ ] 4.3 Its failures. Verify, one test each: a second writer gets `Stale` and the first commit stays whole; an index write whose answer is lost is a success; a commit cut before the index shows nothing, and the next sends only what is missing; a refused key stops publishing with a message; a server that is down pauses it; an object that no index names is left; a write under pytest to an address that is not loopback is refused.
- [ ] 4.4 The `s3` scheme in `lake_at()`, with the endpoint and keys from the environment. Verify: the end-to-end test of 3.4 on S3; `run` without a key names the variable and exits 2; `verify` without a key is unsigned and says so.
- [ ] 4.5 No secret leaves the environment. Verify: with marked values as keys, the marks are in no output, log, run history, index, card or object, in a run that succeeds and in one that is refused.
- [ ] 4.6 `withdraw` on each lake. Verify, on `hub`, `folder` and `s3`: no path of the source is left in the dataset; without confirmation nothing changes, and the command says what will be left where; on S3 it lists the objects that no path names any more, and deletes none.

## 5. Closing

- [ ] 5.1 The time the new tests add to the fast tier is written in `MEASUREMENTS.md`. Verify: 3 seconds or less, or the S3 end-to-end case is marked `slow`.
- [ ] 5.2 `COSTS.md`: a row for S3 and R2: what is metered, that old objects stay, the bucket rule for unfinished uploads, "not used; needs the owner's approval". `guide/publishing.md`: what each lake needs, and what `verify` shows with and without a key. Verify: `test_guide.py`; the reviewer reads the row.
- [ ] 5.3 The S3 query of a card is run by DuckDB against moto, in a test marked `live`. Verify: `uv run pytest -q -m live -k card_query` on the iMac.
- [ ] 5.4 (lead) Row D11 and ADR 0012 are settled at merge, and the milestone is in `OPERATING.md`. Verify: the ADR's status names this change.
- [ ] 5.5 Review by an agent that did not write it, then the gate. Verify: no finding that blocks is open; `uv run pytest -q`, `ruff`, `pyright` and `openspec validate --all --strict` pass.
