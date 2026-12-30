# Pull

Pull decides what to ask each publisher for, and when. You set it with a few keys of the source's entry:

```yaml "cadence: weekly" "storage: keep"
xx_town_hall:
  country: XX
  url: https://townhall.acme.example/town_hall.csv
  kind: file
  options: {format: csv}
  cadence: weekly   # how often to ask
  storage: keep     # what to keep of the answer
```

A dry run says what would happen, without sending a request:

```sh
python -m minetl.runner run --dry-run
```

```text title="Output" "watermark first"
due 3
due         xx_town_hall  watermark first
due         xx_tourist_board  watermark first
due         xx_ghost_society  watermark first
```

`watermark first` means that a small question comes before any download: has this changed? The program only ever asks. Nothing is pushed to it, and no code names a source.

## Storage

How much is taken depends on what the source is like. A register is taken whole, an archive of a million scans a slice at a time, and a map of the whole country is not copied at all. One key says what is kept:

| `storage` | Kept | For |
|---|---|---|
| `keep` | every body, and the tables made from it | most sources: a table is taken whole, a long list of files in slices |
| `reference` | the address, size and version of each item, not the items | imagery, map tiles, very large files |
| `never` | nothing; it is read when somebody asks | what is only passed through (built, and used by no source yet) |

A source whose terms forbid passing it on stays on the machine that fetched it, and only the record of the fetch is published. Two more ways are for people: a **sample** reads the first few pages, to try a source out, and
is never published. A **supplied** file was obtained by hand, and its entry names it by its SHA-256.

## Sync

A sync takes a source whole, and only if it changed. Say that a county's list has 40,000 houses in 40 pages. Two small requests ask when it was last edited and how many rows it has. Only a newer date starts the fetch, and only
the pages that differ are stored:

<!-- figure: pages -->

Some publishers give no date that can be trusted. Then the pages are fetched each time, and the same bytes still make no new snapshot. [Changes](read.md#changes) says which markers are trusted.

## Backfill

A backfill takes a long list of files a slice at a time, the most useful first. This entry reads the archive's letters, nearest to a known house first, and leaves out those over 5 km away:

```yaml "select: {near: site, within_km: 5}"
xx_letter_files:
  title: The letters themselves
  publisher: Archive, Acme County
  country: XX
  url: https://archive.acme.example
  kind: ckan_files
  options:
    from: xx_acme_letters  # the source that lists them
    select: {near: site, within_km: 5}
  cadence: weekly
  licence: CC-BY-4.0
```

`site` is the program's own name for the table of known places. A letter about a whole district comes after one about a single house. Each run works out what is left:

<!-- figure: backfill -->

Nothing remembers a position in a queue. If the machine dies halfway, the next run works out the same difference and goes on, and a house that joins the list brings the letters near it with it. This source needs
two others, the list of letters and the houses, and is `waiting` until both are there.

## Order

A run takes the sources that were never fetched first, then those tried longest ago. It asks one server for one thing at a time, and four servers side by side. A backfill stops when its turn is up and goes on at the next, a
file that failed goes to the end, and a source that keeps failing is asked less and less often.

A source that is not due costs no request. One marked `one-off` or `frozen` is due again only when its entry asks for something else, or a person says so. A person starts each run today; a schedule is [a draft](runs.md#schedule).

## Preflight

For a backfill, the dry run also gives the files left and the size that the publisher declares for them, such as `files left=1200 declared_bytes=3400000000`. During a run each source has a time limit, each file a size limit, and the
disk a reserve ([limits](settings.md#limits)). Afterwards the requests, retries, bytes and time of each source are in the public table `run`.

## Examples

<!-- figure: at_pull -->
