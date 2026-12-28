# Proposal

**Approved** by the architect, 2026-12-28, under the owner's approval of the five steps, with these conditions:

- It starts when `source-upkeep` is merged, because both change the commands of `runner/__main__.py`.
- `withdraw`, which that change adds, works on every lake (task 4.6 and the requirement "A takedown says what is left").
- S3 is built last, and against the local server only. A real bucket costs money and is a separate yes of the owner.

**The owner asked:** "suggest rearchitecting / refactoring so it could have any storage backend i.e. not just hf" and
"maybe we have filesystem, s3, out of the box -- use a library for this that already supports that abstraction?". The
owner approved five steps, a small index file of our own on S3 among them. They are the five points of "What Changes".

**Milestone:** M15: the datasets can be published to Hugging Face, a folder or an S3
bucket by changing one setting. **Implementer:** Sonnet. **Reviewer:** an Opus agent that did not write it.

**Names, by the owner, 2026-12-28:** the place the datasets are published to is the **lake**. Hugging Face is one
option, and the one the live instance uses. The layer above source is now **harmonised**. This change does not rename
that layer: the words of the published cards stay as they are here, and dataset names and paths do not change.

## Why

The `Publisher` port has two adapters, but only one can be chosen. `runner/__main__.py` builds a `HubPublisher` whatever
the settings say. `landing/raw.py` reads cleared raw files back from a Hugging Face address written in the code. The
cards write Hugging Face links and queries into their text. PLAN.md section 14 says that leaving Hugging Face is a
change of one setting. That is not true today.

## What Changes

1. **One setting, `MINETL_LAKE`** (`--lake`): `hf://datasets/<owner>`, `file:///<folder>` or `s3://<bucket>/<prefix>`.
   The default is `hf://datasets/drksci`. Both datasets go to the one lake.
2. **Each lake supplies its links and its sample query.** The cards ask for them and name no vendor.
3. **A folder can be the lake.** `FilePublisher` can be chosen for a real run, and not only for rehearsals and tests.
4. **A bucket can be the lake.** Files are stored under their hash. One conditional write of `index.parquet` then makes
   the change visible. The library is `obstore`.
5. **The same tests run on all three.** S3 is a local server inside the test process. Hugging Face is the existing
   double.

Two things follow from these, and are part of the change:

- The index of the folder publisher becomes a Parquet table, the same one S3 has, so that a reader can query it. Today
  it is a JSON file named `HEAD`, which no reader was meant to open.
- A snapshot is not sent to a lake that would then lack the raw files it names. This can happen when the lake changes
  after raw files were cleared from the store.

**Not in this change:** Google and Azure; publishing to two lakes in one run; moving a dataset between lakes; deleting
old objects from a bucket; a public web address for a bucket; a store that is not a local folder; the frozen pipeline;
the atlas, which goes on reading Hugging Face.

## What stays the same on Hugging Face

The paths, the files, the commits, their messages and the cards, byte for byte. One file differs: `docs.json` lists
every command option, so it gains the new one.

## Success

| Command | Expected | Limit |
|---|---|---|
| `uv run pytest -q tests/minetl/rebuild/test_publisher.py tests/minetl/rebuild/test_lake.py` | all pass for `hub`, `folder` and `s3`, with no network and no account | 15 s |
| `MINETL_LAKE=file:///tmp/x python -m minetl.runner run <pinned source>`, then `verify <source>`, in the test's pinned world | exit 0; `verify` says `bad=0 missing=0`; the query on the source's card returns its rows | 10 s |
| the same run again | no commit | 5 s |
| the cards of the test world, rendered on `main` and on the branch for Hugging Face | `diff -r` prints nothing | |

## Decisions this touches

| Decision | How |
|---|---|
| ADR 0004: the commit is the publish check and the version | kept. On S3 the conditional write of the index is the commit. ADR 0012 adds what a version is there |
| D11: fsspec for the store, `obstore` in reserve | fsspec stays for the store. `obstore` is taken out of reserve for S3 publishing. The lead amends the row at merge |
| No lock-in: narrow ports with one adapter each | the port gets its third adapter |
| Only `store` knows Hugging Face | the cards stop naming it. `runner/hub.py` stays where it is |
| No service that must stay up; mainstream libraries first | `obstore` is a client library. The test server lives inside the test |
| D174: no migrations | the folder's old `HEAD` is not read. Only rehearsals and tests have one |
| Anything that costs money goes to the owner | nothing here needs a bucket. Using a real one is a separate yes |

## Impact

- `src/minetl/store/{ports,publisher}.py`, new `src/minetl/store/{index,s3}.py`
- `src/minetl/runner/{__main__,hub,rehearse,cycle,publish,publish_facets,card,card_page,facet_card,docs_json}.py`, new
  `src/minetl/runner/lake.py`
- `src/minetl/landing/raw.py`, `src/minetl/contracts/metadata.py`
- `pyproject.toml`, `uv.lock`: `obstore`; `moto[server]` in the `dev` group
- `tests/minetl/rebuild/**`
- `docs/guide/{cli,publishing,settings}.md`, `docs/COSTS.md`, `docs/DECISIONS.md` (at merge),
  `docs/minetl/rebuild/{PLAN,NAMING,GLOSSARY,OPERATING,README}.md`, `docs/minetl/rebuild/adr/0012-lake.md`
