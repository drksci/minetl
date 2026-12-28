# Design

## Context

`Publisher` (`store/ports.py`) is already the right seam. A commit names its parent, is all or nothing, and raises
`Stale` when the parent has moved. `publish`, `publish_facets`, `verify` and `published_paths` use only the port. This
design adds one adapter, makes the choice a setting, and moves what the cards say about Hugging Face behind the same
choice.

**How claims are marked.** **[ref]** is a page read on 2026-12-28. **[ran]** was run that day on the versions of
`uv.lock` (duckdb 2.0.1, pyarrow 26.0.1). **[U1]** and so on are unconfirmed, and section 11 names the test that settles
each. `obstore` and `moto` were not installed or run.

| Ref | Page |
|---|---|
| [put] | <https://developmentseed.org/obstore/latest/api/put/> |
| [get] | <https://developmentseed.org/obstore/latest/api/get/> |
| [file] | <https://developmentseed.org/obstore/latest/api/file/> |
| [store] | <https://developmentseed.org/obstore/latest/api/store/aws/> |
| [auth] | <https://developmentseed.org/obstore/latest/authentication/> |
| [errors] | <https://developmentseed.org/obstore/latest/api/exceptions/> |
| [rust-s3] | <https://github.com/apache/arrow-rs-object-store/blob/main/src/aws/mod.rs>, the library under obstore |
| [rust-local] | <https://github.com/apache/arrow-rs-object-store/blob/main/src/local.rs> |
| [rust-env] | <https://github.com/apache/arrow-rs-object-store/blob/main/src/aws/builder.rs> |
| [s3fs] | <https://s3fs.readthedocs.io/en/latest/api.html> |
| [aws-cond] | <https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html> |
| [aws] | <https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html> |
| [r2] | <https://developers.cloudflare.com/r2/api/s3/api/> |
| [duck-var] | <https://duckdb.org/docs/2.0/sql/statements/set_variable.html> |
| [duck-s3] | <https://duckdb.org/docs/2.0/core_extensions/httpfs/s3api.html> |
| [moto] | <https://docs.getmoto.org/en/latest/docs/server_mode.html> |
| [moto-log] | <https://github.com/getmoto/moto/blob/master/CHANGELOG.md> |
| [moto-src] | <https://github.com/getmoto/moto/blob/master/moto/s3/responses.py> |

## Goals / Non-Goals

**Goals:** one setting; the same promises on each lake; a reader never gets a mix of two commits; nothing published on
Hugging Face changes but the new option in `docs.json`; no cost.

**Non-Goals:** those the proposal lists.

**The port keeps its name.** `Publisher` commits to one dataset, and a lake holds two. `Lake` is the thing that is
chosen, and hands out a `Publisher` for each dataset. Renaming the port would touch some 20 test files and make it less
exact.

## 1. The setting

```python
# runner/lake.py
class LakeKind(StrEnum):
    """Where a lake is, by the scheme of its address."""

    HUB = "hf"
    FOLDER = "file"
    S3 = "s3"

DEFAULT = "hf://datasets/drksci"

@dataclass(frozen=True)
class Lake:
    links: Links
    unset: tuple[str, ...]                             # variables that publishing needs and that are not set
    publisher: Callable[[str], Publisher]              # by dataset: SOURCE_REPO or FACETS_REPO; for a run
    reader: Callable[[str], Publisher]                 # the same, for `verify` and `status`

def lake_at(url: str, environ: Mapping[str, str], store: Path) -> Lake: ...
```

The **lake** is the place both datasets are published to (the owner's word, 2026-12-28). One address holds both.
`<address>/minetl-source` and `<address>/minetl-facets` are theirs, as they are in a rehearsal's folder today. On
Hugging Face the address ends in the owner, so the two are the repositories they are now.

`lake_at()` refuses, before any request:

- a scheme that is not a `LakeKind`;
- an address with a user part, a query or a fragment. It could hold a credential, so the message does not repeat it;
- a folder that is inside the store, or that the store is inside. The store's size and clearing would count it.

A dataset's name (`repo_id`) stays `drksci/minetl-source` or `drksci/minetl-facets` in a folder or bucket. A citation
names the dataset, not where a copy is. With another Hugging Face owner the name has that owner.

`run`, `land`, `status`, `verify` and `withdraw` take the option. A run publishes to one lake.

## 2. The layout in a folder and in a bucket

```
<address>/minetl-facets/
  README.md              how to read this folder; the same text always
  index.parquet          the commit: which file is which object
  objects/<sha256>       the bytes of every file, named by their hash
```

`index.parquet` has a row for each file of the dataset, ordered by `path`:

| Column | Holds |
|---|---|
| `path` | the path in the dataset, the same as on Hugging Face |
| `object` | `objects/<sha256>` |
| `byte_count` | the size |
| `sha256` | the hash |

The commit id is in the file's own metadata, as `minetl.commit`. It is the hash of the parent, the message and the
files, as it is in the folder publisher now.

**Why Parquet and not JSON.** A reader has to query the index before anything else, and every tool that reads our tables
reads Parquet. A JSON object keyed by path needs its types spelled out in the query. An index of 10,000 files with paths
like ours is 1.5 MB [ran].

`store/index.py` holds the index, for both adapters:

```python
INDEX = "index.parquet"
OBJECTS = "objects/"

@dataclass(frozen=True)
class Index:
    commit: str | None                                  # None: nothing was ever committed
    files: Mapping[str, RemoteFile]

    def after(self, add: Mapping[str, RemoteFile], delete: Sequence[str], message: str) -> Index: ...
    def to_bytes(self) -> bytes: ...
    @classmethod
    def from_bytes(cls, data: bytes) -> Index: ...
```

## 3. How a reader finds a table

An object named by its hash is not a path that DuckDB can glob. The reader asks the index first. This is the query on a
card in a bucket:

```sql
SET VARIABLE files = (
  SELECT list('s3://bucket/minetl-facets/' || object)
  FROM 's3://bucket/minetl-facets/index.parquet'
  WHERE path GLOB 'facets/site/*/part-*.parquet'
);
SELECT * FROM read_parquet(getvariable('files')) LIMIT 10;
```

DuckDB documents a variable set from a query and handed to `read_csv` [duck-var]. The same with `read_parquet`, over an
index and objects laid out as above, returned the right rows and left out a facet whose name only begins the same [ran].
It takes two statements: DuckDB refuses a subquery inside `read_parquet` [ran]. In a folder the paths are relative, and
the card says to run the query in the dataset's folder. So the card holds no path of this machine, and the folder can be
moved.

**Would a plain layout serve readers better?** For one table, yes: `s3://bucket/facets/site/*/*.parquet` is one line,
and a person can browse it. But S3 cannot change two keys together: "There is no way to make atomic updates across keys"
[aws]. A table of several parts, or `site` joined to `statement`, would be a mix of two commits while a commit is
written, and for good if the run was killed there. Nothing would tell the reader. The index costs a reader one more
statement and rules this out. So the index stays. A plain copy beside it would double the storage and bring the mix
back.

`README.md` at the top is for a person who opens the folder or bucket and sees only hashes. It is constant text: what
the index is, and the query. `ensure()` writes it when it is missing or differs. It holds no fact about the data. The
dataset's own `README.md` and cards are files of the dataset, in the index like the rest.

## 4. The S3 adapter

```python
# store/s3.py
class S3Publisher:
    def __init__(self, store: S3Store, repo_id: str, links: Links) -> None: ...

    def head(self):
        try:    got = self._store.get(INDEX); self._etag = got.meta["e_tag"]; self._at = Index.from_bytes(bytes(got.bytes()))
        except NotFoundError: self._etag, self._at = None, EMPTY
        return self._at.commit

    def tree(self):  return self._at.files              # reads the head first if nobody has
    def read(self, path): ...                           # get, whole
    def open(self, path): ...                           # by range
    def fetch(self, path, folder): ...                  # streamed to a temporary name, then renamed

    def commit(self, parent, add, delete, message):
        if self._at.commit != parent: raise Stale
        for each new hash among `add`:
            if it is not in the index and the bucket has no such object: put(object, Path)      # multipart when large
        after = self._at.after(...)
        mode = "create" if self._etag is None else {"e_tag": self._etag, "version": None}
        try:    self._etag = put(INDEX, after.to_bytes(), mode=mode)["e_tag"]
        except (AlreadyExistsError, PreconditionError):
            if self.head() != after.commit: raise Stale
        self._at = after
        return after.commit
```

What this rests on:

- `mode="create"` raises `AlreadyExistsError`, and an e-tag raises `PreconditionError` when it does not match [put].
  They are sent as `If-None-Match: *` and `If-Match` [rust-s3]. AWS and R2 both take them on `PutObject` [aws-cond]
  [r2]. R2 says they are "evaluated atomically against the committed bucket state" [r2].
- A 409 from AWS means that two conditional writes met. The library tries again by itself [rust-s3].
- A write is whole or fails; nobody sees part of an object [put]. A read after a write sees the write [aws].
- A conditional write is never multipart [put]. That is right for the index. Objects are written without a condition, so
  a large one goes up in parts from disk. To write an object twice is harmless: the name is the hash of the bytes.
- The bucket must exist. We do not create one.

**Reads are of one commit.** `tree`, `read`, `open` and `fetch` use the index that `head` last read or `commit` last
made, as the port says. The folder publisher does not keep this today: it reads `HEAD` again for each file. Moving it to
`Index` puts that right.

**The folder keeps its own adapter.** One adapter over obstore for both would be less code, but its local store rejects
a write conditional on an e-tag [rust-local]. The folder needs its lock, and its clones, which make a rehearsal of
gigabytes free. The two share `Index`. As a folder may now hold the only copy of a cleared raw file, `commit` flushes
objects and the index to disk before it returns.

**A test writes only to a server on this machine.** `S3Publisher` refuses to write under pytest unless the endpoint is a
loopback address, as `HubPublisher` refuses a live client.

## 5. Failures

| What happens | What is there afterwards | What the run does |
|---|---|---|
| Another writer committed first | their commit, whole; our objects, which no index names | `Stale`. `publish` reads the head and plans again, once, as it does now. Our objects are found and not sent again |
| Our index was written and the answer was lost | our commit | the retry is refused. The head has our commit id, so it is a success and not `Stale` |
| A run is killed while it sends objects | the old commit, whole | the next run finds the objects that arrived and sends the rest |
| A run is killed in a multipart upload | the old commit; hidden parts, which AWS bills | nothing. The guide gives the bucket rule that removes unfinished uploads [aws-cond] |
| The bucket refuses the key | the old commit | the run stops publishing and says so, as for a 401 or 403 of the Hub |
| No answer, or a server error | the old commit | publishing pauses and goes on later, as for the Hub |
| `index.parquet` was deleted by hand | objects that nothing names | the dataset reads as empty. A run publishes what the store has. A source whose raw files were cleared fails by name (section 7) |

`obstore` raises types of its own, not HTTP statuses [errors]. `S3Publisher` turns them into ours:
`PermissionDeniedError` and `UnauthenticatedError` become `UpstreamError` with status 403 or 401; `NotFoundError` of a
file becomes `FileNotFoundError`; the rest of `BaseError` becomes `TransientError`. `_refused_credential` in `cycle.py`
then asks `answered(exc)`, which knows both kinds. The cycle's messages say `links.host`, which is "the Hub" for Hugging
Face, so those messages do not change.

**Objects that no index names.**

- In a folder they are deleted at the next commit, under the lock, as now. A reader who is halfway gets an error for a
  missing file, never other rows, and asks the index again.
- In a bucket a run never deletes an object. Without a lock, one writer's clean-up can remove an object that another has
  just found and is about to name, and the port has no safe way round it. So old versions stay and are billed. Nothing
  is spent until the owner approves a bucket. The clean-up is a change of its own then: it deletes published history,
  which needs the owner's yes in any case.

## 6. Links and queries

```python
# store/ports.py
class Links(Protocol):
    host: str                                                                  # "the Hub", "the folder", "the bucket"
    def address(self, repo_id: str) -> str: ...                                # for `docs.json`
    def page(self, repo_id: str, path: str = "", anchor: str = "") -> str | None: ...   # a web page, if it has one
    def reading(self, repo_id: str, path: str, config: str | None, sql: str | None) -> list[str]: ...
    def versions(self, repo_id: str) -> str: ...                               # the README's part on reading one commit
    def history(self, repo_id: str) -> str: ...                                # where a reader finds the commit to cite
```

`HubLinks` (`runner/hub.py`) holds today's text, moved and not reworded. `IndexLinks(root)` (`store/index.py`) serves
the folder and the bucket: `root` is empty or `s3://…`. A `Publisher` carries its `links`, so no function of `publish`
or `publish_facets` gets a new parameter. The card functions take `links` in place of the addresses written in them.

| In the text | Hugging Face | Folder or bucket |
|---|---|---|
| Link to the other dataset, or to a source's card there | as now | its name, with no link |
| `license_link` that points to the README | as now | left out |
| `Reading it` | SQL and `load_dataset`, as now | the SQL of section 3 |
| Versions and citation | the commit list, as now | the `minetl.commit` of `index.parquet`, with the query that prints it. Only the newest commit can be read |
| `docs.json`, `datasets[].url` | as now | `s3://…/minetl-facets`, or `minetl-facets` in a folder |

Two limits. Links between the cards of one dataset are paths of the dataset. They work on Hugging Face and not in a
folder or bucket, where a card is an object. And a bucket's card gives the `s3://` address: a reader of a bucket that is
not on AWS sets the endpoint in their own tool [duck-s3].

The list of errata is written by people in the Hugging Face dataset, and is read as a source from there whatever the
lake. The facets `README.md` names it only when the dataset holds the file.

## 7. Raw files that were cleared from the store

`StoreRaw` is given the `Publisher` of the source dataset, in place of the address in `raw.py`:

```python
class StoreRaw:
    def __init__(self, files: Files, scratch: Path | None = None, public: Publisher | None = None, ...) -> None: ...
```

A file that is not in the store is read from `public`: `read` for a pack, `fetch` into scratch for a large body, under
the same scratch cap. The hash is checked as it is now. With no `public`, a missing file is a `FileNotFoundError` that
says so. Today it is a silent request to Hugging Face. Every command that may need a cleared file passes the lake's
publisher. This removes the last use of `FsFiles` on a remote address, so `s3fs` is not needed.

**Changing the lake.** Raw files are cleared when the lake holds them. A new lake does not. Today `changes()` plans only
from the files that are here, so it would publish a snapshot that names packs the new lake never gets. The guide already
promises the opposite. So `_plan` fails a source when a snapshot it is about to send names a raw file that is neither in
the store nor in the dataset. The message gives the count and the way out: put the files back at the same paths of the
store, for example with `hf download drksci/minetl-source --repo-type dataset --include "raw/<source>/*" --local-dir
<store>`. We build no copy command.

## 8. Commands on each lake

| | Hugging Face | Folder | S3 |
|---|---|---|---|
| `run` needs | `HF_TOKEN` | nothing | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` |
| Publish check | parent of the commit | lock, then parent | e-tag of the index |
| `verify` | no token, as now | reads the folder | signed if a key is set, else unsigned; it says which |
| `status` | paths of the head, no token | paths of the index | paths of the index, as `verify` reads them |
| `run --rehearse` | temporary folder, with the lake's links; no credential | the same | the same |

`verify` with a key shows that the bytes are right. Only `verify` without one shows that the public can read them. The
guide says so.

A rehearsal checks what would be published. It never writes to the lake. `status` counts a source as due to publish when
the chosen lake lacks it, so a new lake shows every source as due.

**`withdraw`** makes the same commit on every lake: the source's paths leave the dataset. What is left differs, and the
command says so before it asks to be confirmed. On Hugging Face the earlier commits still hold the files. In a folder
the objects go at the next commit. In a bucket they stay, and anyone who has an object's address can still read it, so
the command prints the addresses of the objects to delete and leaves that to a person.

The commit limits (`MAX_FILES`, `MAX_BYTES`) are Hugging Face's. They stay for all three: smaller commits do no harm
elsewhere.

## 9. Credentials

- They come from the environment only, under the names AWS uses. `obstore` reads them itself [store] [auth], so our code
  holds no value. `AWS_SESSION_TOKEN`, `AWS_REGION` and `AWS_ENDPOINT_URL` work the same way [rust-env].
- We look only at whether a name is set. `run` stops with `<name> is not set`, exit 2, before any request, as it does
  now.
- With no key set, requests are unsigned (`skip_signature`), so a machine's own role is not looked for.
- Plain HTTP is allowed only to a loopback address.
- No message prints a store object or the text of an `obstore` error. The builder underneath prints its secret in its
  debug form [rust-env]. Rows of the run history already hold the class of an error and not its text.

## 10. Tests

**The local S3 server is moto's `ThreadedMotoServer`.** It runs in the test process, takes a free port and needs no
account [moto]. It supports `If-None-Match` since 5.0.15 and `If-Match` since 5.1.5 [moto-log] [moto-src]. MinIO,
SeaweedFS and LocalStack are a program or a container to install and keep running. moto checks a condition and then
writes, with no lock [moto-src], so a test sets up two writers in a fixed order and not in a race. That a real service
is atomic is its own promise (section 4).

- **The contract** (`test_publisher.py`): the parametrised test there gains `_s3`, and grows to cover the port: stale
  parent, first commit, reads of one commit, replace and delete, a missing file, a read by range.
- **End to end** (`test_lake.py`): the pinned world is run, verified, given a status, cleared, decoded again from the
  published copy and run once more, through the command line, on a folder and on S3. Hugging Face runs the same with its
  double.
- **Only on S3**: a lost answer; a kill before the index; a refused key; secrets in no output, history or object.
- **The query of a card** is run as printed on the folder. For S3 its text is checked in the fast tier, and it is run
  against moto in a `live` test, because DuckDB downloads its S3 extension.

**Tier.** All but that one are in the fast tier. One server serves the session, and each test has its own bucket. If
they add more than 3 seconds to the tier, the end-to-end S3 case moves to `slow` and the contract stays. No time was
measured.

## 11. Unconfirmed, and what settles it

| | Claim | Settled by |
|---|---|---|
| U1 | `pyarrow` reads a footer through `obstore.open_reader`. The page lists `read`, `seek` and `tell`, but not `closed` or use in a `with` [file] | task 4.1. If not: `obstore.fsspec`; then a `fetch` |
| U2 | `obstore` works with moto: signing, path-style addresses, both conditions, multipart | task 4.1 |
| U3 | The e-tag is in `GetResult.meta["e_tag"]`; the page does not name the field [get] | task 4.1. If not: `head` |
| U4 | `obstore` passes on `AWS_ENDPOINT_URL`. The library under it reads it [rust-env] | task 4.4, through the command line |
| U5 | The exception for a refused key is one of the two in section 5 | task 4.3 |
| U6 | `obstore` 0.12.1 installs on the iMac. PyPI has a wheel for Intel macOS 10.12 and later | task 4.1 |
| U7 | DuckDB runs the card's query on `s3://` as it does on a folder | task 5.3 |

## 12. The five steps, judged

None is wrong. Two remarks for the architect:

- **Step 4 has no user today.** Steps 1 to 3 give the freedom to leave Hugging Face and an exit that costs nothing. S3
  adds a dependency, about 150 lines and an index that readers must learn. The tasks put it last, so the change can stop
  after group 3 and be whole.
- **Step 4 is not quite "as the folder publisher does".** A bucket keeps old objects, for the reason in section 5.

## 13. Alternatives

| Alternative | Why not |
|---|---|
| Plain paths in the bucket | a reader can get a mix of two commits (section 3) |
| A folder for each commit, and a pointer to it | plain paths and no mix, but every commit copies every file or repeats every key, and the reader still reads the pointer first |
| `s3fs` through fsspec, which D11 has | its documentation describes no conditional write [s3fs] |
| `boto3` | has the conditions, and would work. `obstore` has them behind one interface that covers Google and Azure later, and brings no other package on Python 3.13 |
| Iceberg or Delta Lake | a commit is of one table. Ours covers about 500 tables, PDFs, packs and cards together |
| DuckLake | needs a catalogue database, and holds tables only |
| Conditional writes on a Hugging Face bucket | not a dataset: no cards, viewer or history (ADR 0004) |
| Two settings, one for each dataset | nobody needs the datasets apart |
| The folder's `HEAD` kept as JSON beside a Parquet index on S3 | two forms of one thing |
