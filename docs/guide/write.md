# Write

<!-- figure: at_write -->

How what arrived is stored, split into files, checked and made public. One rule holds everywhere: **the last good copy stays until a
better one has passed**, and a reader never sees half of a change.

## Layout

Three things are kept for each source, and each is made only from the one before it.

1. **Raw files:** each response body as served, known by its SHA-256. They are only ever added to.
2. **Snapshots:** one record for each fetch, naming every page or file, its hash and its size. They are only added to as well.
3. **Tables:** the rows in the publisher's own columns, in Parquet. A changed table is replaced whole, and can always be made again.

The paths are in [data](data.md#source).

## Partitions

A dataset is split into files (sharding), so that a change sends little and a query reads little. What a file is about decides the
split, and its path says it.

<!-- figure: partitions -->

- **Raw files are packed.** A body under 8 MiB shares a pack of up to 64 MiB, because a dataset of one file for each page would soon hold
  hundreds of thousands. A larger body is a file of its own.
- **A table that is fetched whole is one file**, whatever its size, and is replaced as one.
- **A backfill grows by parts.** Each batch of up to 256 MiB or 512 files adds a part, and a published part stays as it is until the entry or its reader changes. A file that
  changed is in a later part too, and the highest part has its newest rows.
- **Inside a file, rows are in groups** of 100,000 at most, so a query over the web reads only the groups and columns it needs.
- **The unified table of statements has one file for each source**, so a change to one register sends one file. Report text is split like
  the backfill it came from. The other unified tables are one file each.

> **Draft.** Three things are designed and not built: unified tables split by area with [H3](https://h3geo.org) cells, so a map reads
> only what is in view; a large table split by size; and a source that names its own column to split by.

## Checks

<!-- figure: checks -->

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

## Quarantine

A body that cannot be read is stored like any other, as served, and marked `quarantined`. The last readable body of the same page
stays beside it and is the one that is used. When the reader is mended, the stored body is read again with no request.

- When no page of a source can be read, the source fails.
- A file of a collection that cannot be read becomes a row that says so, and is not quarantined.
- A stored file of a collection that is damaged is left out of the tables, and `status` asks for a person.

Every page or file in a snapshot has one of these:

| Status | Means |
|---|---|
| `landed` | new, or different from last time |
| `unchanged` | the same bytes as last time |
| `quarantined` | stored, but cannot be read |
| `gone` | the publisher no longer has it (not used yet; a file that is gone is counted as a failed file) |

## Order

A finished source waits for others, to share a commit. Then its files go out in an order that is safe to stop at any point.

<!-- figure: order -->

A snapshot is never public before the files it names. (Where a source's terms keep its files private, the snapshot is public and the files stay here.) If a run stops anywhere in between, the next one compares what is here with what is
public, by hash, and sends the rest.

## Commits

Hugging Face limits how often a dataset is committed to, so finished sources wait for one another and go out together: when a commit is
full, when the first has waited long enough, and at the end of a pass. A source is split only when it does not fit in one commit.

When Hugging Face answers that it is too much, or does not answer, publishing pauses and fetching goes on. What waits is sent
later in the same run, or by the next one. A source that Hugging Face rejects does not hold up the others. When it gives an error or no
answer, that commit waits, and a second one in a row stops sending for a while.

## Exclusions

Some things are never sent:

- a source marked `redistribute: no`, because its publisher's terms forbid it. Only the record of the fetch goes out;
- a source that was [withdrawn](#withdrawal), and the unified tables are made without it;
- a source read on demand, because nothing of it is stored, and a sample, because it is not the whole source;
- unified tables made from a source that may not be passed on. The whole set is refused.

A source that is [held](runs.md#holds) keeps its last good data public.

## Trimming

Once the store here is over its limit, raw files that are public with the same hash are deleted here, oldest first. Snapshots and tables
stay, and so does everything that is not public.

## Withdrawal

When a publisher objects, or a licence requires it, everything of one source is taken out of both datasets.

1. In its [catalogue entry](catalogue.md), set `redistribute: no` and `not_filled: terms`. Until then the command refuses, because the next
   run would publish the source again. The entry itself stays, to say why nothing is read.
2. See what would go. Nothing is changed:

   ```sh
   python -m minetl.runner withdraw <source> --reason "the publisher asked us to"
   ```

3. Run it again with `--confirm`. The reason is public: it is the commit message.

4. Do a `run`. The tables made from several sources, the lists and the cards still hold the source's facts until it has made them without it.

The command deletes the files whose path is the source's, in one commit to each dataset, which also
takes it out of the list of tables in the README and out of the manifest. It writes nothing else. It reads the datasets and never the
store here, so it can be run from any machine. It ends by counting what is gone and what is left. If it stops in between, run it again: until it is
finished, `status` and `run` say "withdrawal not finished". A source that lists the files of another is taken down together with it, once both
are marked.

**Earlier commits on Hugging Face still hold all of it**, for anyone who has their id. Removing that history cannot be undone, and is a
separate and deliberate step, never part of a run. The store on the machine keeps its copy.

## Repository

> **Draft.** Designed, not built. Today the repository is Hugging Face.

The place both datasets are published to is called the **repository**, and it becomes one setting: `MINETL_REPOSITORY`, with an address that
starts `hf://`, `file://` or `s3://`. Leaving Hugging Face is then a setting and an upload, not a rewrite.

| Repository | A commit is | A reader |
|---|---|---|
| Hugging Face (`hf://`) | a commit to the dataset, as today | reads paths, as today |
| A folder (`file://`) | a new index, put in place by a rename under a lock | asks the index which file is at which path |
| An S3 bucket (`s3://`) | a new index, written only if nobody else wrote one first (a conditional write) | the same |

The three differ in what they can do at once. Hugging Face commits many files together. S3 can write one key atomically, and a
folder can rename one file. So in a folder and in a bucket each file is stored as an object named by its SHA-256, and one small
table, `index.parquet`, says which object is at which path. Replacing the index is the commit: a reader sees the old set of files
or the new one, never a mix.

- S3 is reached through [`obstore`](https://developmentseed.org/obstore/), and the working store stays a local folder.
- The index is the one part that is ours. The table formats that commit atomically (Iceberg, Delta Lake) commit one table, and hold
  no PDFs or cards.
- What a folder or a bucket does not give: a viewer, a history of commits, and paths that can be globbed. Only the newest commit
  can be read there.
- A run never deletes an object from a bucket.

The code is in [`runner/publish.py`](../../src/minetl/runner/publish.py),
[`runner/publish_facets.py`](../../src/minetl/runner/publish_facets.py) and [`runner/withdraw.py`](../../src/minetl/runner/withdraw.py).
