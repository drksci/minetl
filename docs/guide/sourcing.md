# Sourcing

What is taken from publishers, when, how much and in what order. All of it is decided by data in the
[catalogue](catalogue.md): no code names a source, and nobody picks by hand what a run takes.

## Ways

Taking everything would mostly fetch what nobody needs: one report portal alone lists 107,791 files, about 2.4 TB. Taking nothing
until someone asks would make each reader wait on a slow public server. So each kind of data is taken in the way that suits it.

- **Sync** asks on a schedule and takes only what changed. It suits registers and map layers.
- **Backfill** works through a long list, a slice each run. It suits report files, elevation and images.
- **Listing** keeps the address and size of each item, not the item. It suits map tiles and very large files.
- **On demand** keeps nothing: the data is read from the publisher when it is asked for. It is built, and no source uses it yet.

A value that no source states is a different problem, and has [its own page](filling.md).

## Modes

Two settings of a source's entry choose among them.

<!-- figure: modes -->

Two more ways are for people. A **sample** is the first few pages, for trying a source out, and is never published. A **supplied**
file was obtained by hand, and its entry names it by its SHA-256.

### Storage

The setting `storage` says what is kept. An entry can choose among the modes its connector supports.

| `storage` | Kept | For |
|---|---|---|
| `keep` | every body, and the tables made from it | most sources |
| `reference` | the publisher's listing: address, size and version of each item, not the items | imagery, map tiles, very large files |
| `never` | nothing; it is read when asked for | what is only passed through |

A source whose terms rule out passing it on stays on the machine that fetched it, and only the record of the fetch is published.

## Sync

A state's register is asked once a week. It has 40,000 rows in 40 pages. One small request asks when it was last edited, and
only a newer date starts the fetch. (The figures are made up.)

<!-- figure: sync -->

Not every publisher gives a date that can be trusted. Without one the pages are fetched, and identical bytes still make no new
snapshot ([changes](read.md#changes)).

## Backfill

Queensland's report portal lists far more files than are worth taking at once. The question worth answering first is "what
do the reports near known underground mines say?", so its entry says `select: {near: site, has: depth_m, within_km: 5}`.

<!-- figure: backfill -->

Nothing remembers a position in a queue. If the machine dies halfway, the next run works out the same difference and goes on. If
another mine gains a depth, its reports are in the next difference.

## Policy

A policy is a few keys of the entry. Every one has a default, so most entries set two or three.

| To decide | Set | Without it |
|---|---|---|
| how often to ask | `cadence`: `always`, `daily`, `weekly`, `monthly`, `semi-annual`, `annual`, `one-off`, `frozen` | weekly |
| what is kept | `storage`: `keep`, `reference`, `never` | what its connector does by default |
| which files, and in what order | `options.select`: `near`, `has`, `within_km` | every file, by its id |
| the largest file to take | `options.max_bytes` | 256 MiB |
| how hard to try | `backoff` | the [usual waits](settings.md#retries) |
| what must be there first | `waits_for`, or the source in `options.from` | nothing |
| never to read it | `not_filled`, with the reason | it is read |
| never to publish it | `redistribute: no` | it is published |

This entry backfills the report files of a portal, nearest first to mines whose depth is known, and leaves out those over 5 km away:

```yaml
xx_example_report_files:
  title: Report files of the example portal
  publisher: Example Geological Survey
  country: XX
  url: https://data.example
  kind: ckan_files
  options:
    from: xx_example_reports  # the source that lists the files
    select: {near: site, has: depth_m, within_km: 5}
  cadence: weekly
  licence: CC-BY-4.0
```

Every setting is in [settings](settings.md#sources).

## Order

A run takes the work in an order that is fair to sources and gentle on publishers.

1. Sources that were never fetched, then those fetched longest ago.
2. One source at a time from each publisher, and four publishers side by side.
3. A backfill stops when its turn is up, and goes on at the next. A file that failed goes to the end.
4. A source that keeps failing is asked less and less often.
5. A source that is not due costs no request. `one-off` and `frozen` are due again only when their entry asks for something else, or
   a person says so.

## Deduplication

The same work can turn up again at every step, and each step has its own way to notice.

- **Nothing changed at the publisher:** its change marker says so, and nothing is fetched.
- **A page had arrived before a run was killed:** it is remembered by what was asked, and not asked for again.
- **The same bytes came again:** their SHA-256 is known, and nothing is stored.
- **A table's inputs are the same:** a hash of them and of the code's version says so, and nothing is decoded.
- **A file is already public:** its hash matches, and nothing is sent.

## Dependencies

Each step names what it reads, so a change flows up only as far as it matters.

<!-- figure: ripple -->

It works the other way too. A source that needs another one first is `waiting` until it is there. The backfill above needs two: the
list of reports, and the sites that have a depth.

## Preflight

Before anything runs, a dry run says what it would do. It reads the store and the run history, sends no request and writes nothing.

```sh
python -m minetl.runner run --dry-run <source>
```

For a backfill it gives the files left and the size the publisher declares for them, such as
`files left=1200 declared_bytes=3400000000`. For any other source that is due, it says whether the fetch starts with the small
question or takes everything.

During the run, each source has a time limit, each file a size limit, and the disk a reserve. Afterwards the requests, retries,
bytes and time of each source are in the public table `run`.

Next: how a source is [read](read.md).
