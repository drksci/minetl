# Store

> **Draft.** Designed, not built. Today the public store is Hugging Face.

The store is where the data is published. It becomes one setting, so leaving Hugging Face is a setting and an upload, not a rewrite:

```sh
MINETL_PUBLIC_STORE=s3://bucket/minetl   # or file:///srv/minetl, or an hf:// address
```

minetl works in one store and publishes to another. The **working store** is a folder on the machine that runs it, and the **public store** is where everyone reads the data.

| Public store | A commit is | A reader |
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

## Examples

On Hugging Face, as it works today:

<!-- figure: at_store -->
