# Write

Write stores what arrived, makes a table from it, checks it and publishes it. After one fetch of the Town Hall's list the store holds:

```text title="The store"
raw/xx_town_hall/77jb66aw3zpqdiix74flvj44zg-00000.parquet    the bytes, as served
snapshots/xx_town_hall/77jb66aw3zpqdiix74flvj44zg.json       the record of the fetch
tables/xx_town_hall/data/part-00000.parquet                  the rows
```

The snapshot names every file that came, with its hash. This is the one above, shortened:

```json '"sha256": "4cef3028…"'
{
  "source": "xx_town_hall",
  "fetched_at": "2026-12-29T10:37:11+00:00",
  "parent": null,
  "is_complete": true,
  "units": [
    {
      "unit_id": "xx_town_hall/data/page:rows-000000",
      "byte_count": 175,
      "sha256": "4cef3028…",
      "status": "landed"
    }
  ]
}
```

One rule holds everywhere: **the last good copy stays until a better one has passed**. Raw files and snapshots are only ever added to, and `parent` names the snapshot before. A changed table is replaced whole, and can always be made again from the raw files. All paths are in
[data](data.md#source).

## Partitions

A dataset is split into files (sharding), so that a change sends little and a query reads little. What a file is about decides the split, and its path says it:

<!-- figure: partitions -->

A body under 8 MiB shares a pack of up to 64 MiB, because one file for each page would soon make hundreds of thousands. A backfill adds a part for each batch of up to 256 MiB or 512 files, and a published part stays as it is
until the entry or its reader changes; a file that changed is in a later part too, and the highest part has its newest rows. Inside a file, rows are in groups of 100,000 at most, so a query over the web reads only the groups and columns it needs.

> **Draft.** Three things are designed and not built: unified tables split by area with [H3](https://h3geo.org) cells, so a map reads
> only what is in view; a large table split by size; and a source that names its own column to split by.

## Checks

Nothing replaces a good copy without passing these:

<!-- figure: checks -->

<details>
<summary>All eleven checks, in order</summary>

1. **The entry is valid.** A key or option that does not exist fails the source, and `check` suggests the one that may have been meant.
2. **There is room on the disk.** The run first removes what it can make again. If that is still too little, it does not start.
3. **Every record the publisher counts has come.** If not, the fetch is refused.
4. **The fetch is not far smaller than the last one.** If it is, the source is [held](runs.md#holds) for a person.
5. **The licence text is the one last heard.** If not, it is [held](read.md#licences).
6. **Each body can be read.** One that cannot is [quarantined](#quarantine).
7. **Each row has the shape that the entry states** (its data contract), where it states one. If not, the body is refused whole.
8. **The columns that the unified tables use are there, with the same type** (no schema drift). If not, the source is held.
9. **Nothing in the record looks like a password or a key.** If something does, nothing of that source is sent.
10. **No public raw file or snapshot would be overwritten with other bytes.** If one would, nothing of that source is sent.
11. **Only a few published site ids would disappear.** If more would, the unified tables are held.

</details>

## Quarantine

A body that cannot be read is stored like any other, as served, and marked `quarantined`. The last readable body of the same page stays beside it and is the one that is used. When the reader is mended, the stored body is read again with no request. When no page of a source can be read, the source fails.

Every page or file in a snapshot has one of these:

| Status | Means |
|---|---|
| `landed` | new, or different from last time |
| `unchanged` | the same bytes as last time |
| `quarantined` | stored, but cannot be read |
| `gone` | the publisher no longer has it (not used yet; a file that is gone is counted as a failed file) |

A collection of files, such as an archive's scans, does it another way. A file that cannot be read becomes a row that says so. A stored file that is damaged is left out of the tables, and `status` asks for a person.

## Publishing

A finished source goes out in an order that is safe to stop at any point, so a snapshot is never public before the files it names. (Where a source's terms keep its files private, the snapshot is public and the files stay here.)

<!-- figure: order -->

If a run stops in between, the next one compares what is here with what is public, by hash, and sends the rest. If somebody else committed in the meantime, the commit is refused, and planned again from the new state.

Hugging Face limits how often a dataset is committed to, so finished sources wait for one another and share a commit. It goes out when it is full, when the first has waited long enough, and at the end of a pass. When Hugging Face answers that it is too much, or
does not answer, publishing pauses and fetching goes on. A source that it rejects does not hold up the others.

## Exclusions

A source that is [held](runs.md#holds) keeps its last good data public. Some things are never sent at all:

- a source marked `redistribute: no`, because its publisher's terms forbid it. Only the record of the fetch goes out, and the whole set of unified tables is refused if one was made from it;
- a source that was [withdrawn](withdrawal.md), and the unified tables are made without it;
- a source read on demand, because nothing of it is stored, and a sample, because it is not the whole source.

## Trimming

Once the store here is over its limit, raw files that are public with the same hash are deleted here, oldest first. Snapshots and tables stay, and so does everything that is not public. The code is in [`runner/publish.py`](../../src/minetl/runner/publish.py) and
[`runner/publish_facets.py`](../../src/minetl/runner/publish_facets.py).

## Examples

<!-- figure: at_write -->
