# Design: unattended-runs

## Context

See `proposal.md` for why. A run is `runner/cycle.py` (`_Cycle.go`) over passes of `runner/fill.py`. Two records outlive it: the run
history in the store, and the host record `probes.jsonl` in the work folder.

Checked against documentation or installed code:

| Claim | State |
|---|---|
| CocoIndex sends an `init` event when it is imported, and others on `App` and `update`; the variable has to be set before | its telemetry page |
| `huggingface_hub` 2.7.0 raises `RuntimeError(...) from exc` for an LFS upload that failed | read in `_commit_api.py`, `_wrapped_lfs_upload` |
| `urllib` wraps what fails before the answer is waited for in `URLError`; a timeout while waiting for it is raised as it is | Python 3.13 source; task 1.2 settles it with a local server |
| What an upload by `hf_xet` raises | unconfirmed. The run script turns it off (`HF_HUB_DISABLE_XET=1`) |
| CocoIndex has a circuit breaker for a host, or a retry with `Retry-After` | it has neither (review, section 4) |

## Goals / Non-Goals

**Goals:** a fault costs what it is a fault of; every run ends; `status` is enough to know what happened.
**Non-Goals:** to mend the state carried in messages (A1), to trim the history, `fsync` (C5), memory (U9), hashing again (U7).

## Decisions

### 1. One record of hosts (P1, P3)

```python
class HostAwayError(TransientError):      # core/errors.py: no smaller or other request will help now
    host: str                             # which can be another than the source's own
    retry_after: float | None             # seconds, when the host named them

# runner/probe.py, beside refuse_resting and note_check
def note_attempt(url, work, at, error: Exception | None) -> None   # `until` when the error names a wait
def resting(work, at) -> dict[str, datetime]                       # host -> when it may be asked again
```

The client raises `HostAwayError` for a 429 and for a `URLError`, which is a request that could not be sent. When `Retry-After` is over
`retry_after_cap_s` it raises at once: waiting less than was asked and sending again is what we must not do. A wait under the cap is put
in `Pace`, so that no other source's request goes to the host meanwhile. `Pace` keeps the long one too, and a client that is waiting for its turn is then
refused it. A 5xx with a short `Retry-After` is still a server error, whose page is asked for in halves.

`fill.attempt`, once it has the host's lock, asks `refuse_resting` and leaves the source without a row: nothing was tried. An attempt that sent no
request says nothing of the host. A failure is written for the host that failed, which `HostAwayError` names. Only the host of an entry's own address is
looked up before a fetch, so a collection whose files are on another host asks that host once more, and stops there. After the fetch
it records the outcome by the rule of `check`: only a silence or a refusal is the host's failure, and a turn that ended at the cap with pages received
is an answer. An answer is written only after a failure, so the file stays small. `run` and `status` (new option `--work`) end with one line
for the hosts left alone, until when, and how many sources that is.

Three failures in a day is the rule the other commands have, so at most three sources of a dead host are tried and the other 22 are not.

| Rejected | Because |
|---|---|
| Counting failed requests in the client | a page that is asked for in halves fails several times on a host that is well |
| A row in the history for each source left alone | it would count as a failure of the source, which was not asked |
| Resting at the first failure | one blocked layer would stop a host that serves 24 others |

### 2. Halving (P3)

`Paged.fetch` lets `HostAwayError` through before it asks `smaller`. A timeout, a cut body, a 5xx and an answer that does not parse are
halved as before. One place serves `arcgis`, `arcgis_image` and `wfs`.

### 3. One request at a time (P2)

`Pace.turn` already holds a host for a whole request, body included, for every client of the run, and waits the pause after it. So two sources never
ask one host at once, wherever their files are. What is not so is "one *source* at a time" when a collection's files are on another host
than its entry. Only a collection can do that. There are seven, and in the stored listing of the one that
mixes hosts (`au_qld_gsq_report_files`) 885,456 of 886,196 files are on its entry's host; no other entry names the rest. The requirement
is made to say what protects the publisher, and a test holds it. No code changes.

Rejected: locking every host of a collection's files. Taken together they hold idle hosts for 45 minutes; taken as they are met, two
collections can wait for each other for ever.

### 4. The wait after a failure (U6)

```python
FIRST_WAIT, LONGEST_WAIT = timedelta(days=1), timedelta(days=7)
EARLY = timedelta(hours=12)                    # a period is over this much before its end

period = min(FIRST_WAIT * 2 ** (failures - 1), LONGEST_WAIT)      # failed or held; else the cadence
next_try = ended + period - min(EARLY, period / 2)
```

One rule for every class and for a hold. `order` and `status` both read `next_try`, so what `status` says is the time from which a run asks.
`--accept` still asks at once. A source that was mended is due at the next run: a failed or held row keeps a hash of the entry and of the connector's module
(`ASKED_BY`, in `watermark`), and when the hash is another one now, the wait is over. That sees a corrected entry and a corrected connector, not a mend
in the code they share; for that, and for a mend at the publisher, there are the wait and `--accept`. It also asks once more after an edit that mends nothing.
A row from before this change has no hash and waits. A week is the longest,
so that a source whose reader was mended is not left for a month. `EARLY` is not in the review: without it a source that ended at 02:40 is not
due at 02:00 the next day, and a daily timer asks a daily source every second day.

### 5. What cannot be read (U1, U2, U5)

- **A table file.** `run._decoded_rows` reads each footer before it decides to decode. One that cannot be read counts as absent, so the table is made
  from the raw files, and `compact._same` takes the unreadable file for a different one and replaces it, which mends a facet too. Nothing is deleted first:
  should the decode fail, no more is lost. Only what Arrow says of a file's content counts, not an error of the disk. `site` itself is the exception: the next one is made from it, because it holds the ids. It fails and says so.
- **A statement file** also holds the columns that the column hold compares with. While it is unreadable there is nothing to compare, so it is made again.
- **An entry.** `_plan_of`, which turned an unreadable entry into "no hold", is deleted, here and in `holds.column_held`. The error is the
  source's: it is recorded, and nothing of the source is sent. A stored source with no entry at all stays as it is.
- **A country file.** `Catalogue.unreadable` names the files. Their sources are passed over, the shared tables are not built (they would lose the
  country), and one line says which file and line to mend. `load_source_infos` gets an `on_bad` callback; without one it raises, as the frozen gate needs.
- **The cards.** A source whose card cannot be made keeps the one it has, and then the dataset's README, which lists all of them, is left too.
  `clear` passes over a source whose snapshots cannot be read.

### 6. The token, uploads and the end (U3, U4, U8, U10, U11)

- **Token.** The first call, `ensure`, gets the treatment that later ones have. `broken` ends publishing only: the condition on it in `passes` goes.
  Sources that could not be sent wait, with one `publish` row that needs a person at once, in place of a failed row each. A run with
  no `HF_TOKEN` at all still stops at once with exit 2: that is a mistake in the timer, not an expiry.
- **Uploads.** `hub._asking` turns the `RuntimeError` of a failed upload into `TransientError`, or `RateLimited` for a 429. A 401 or 403 there is of a storage
  address that expired, not of our token. What is really one source's fault is found by the rule that exists: a later commit gets through.
- **Disk.** `fill` takes `has_room: Callable[[], bool]` and asks it before each fetch: free space on the work folder's and the store's disk, against
  what the fetches side by side may hold: `RESERVE_BYTES = PARALLEL * Limits().max_scratch_bytes`, 8 GiB, because each of the four may fill its
  scratch before it is stored. The floor for starting a run stays twice that. Without room nothing new starts and the run ends with 2. The history is still written, from that reserve.
- **Rows of the run's own.** A run that stopped, for a full disk or a crash, is the row `run` in the history, beside `site` and `publish`.
- **Turns.** `passes` counts the turns of a source that ended at the cap: at `MAX_TURNS = 4` it is left for the next run. `status` lists a source of tables
  that has been cut for a week with no whole fetch: it starts again each time, and needs a person.
- **A crash.** `go` catches what is no source's failure, notes it in a row `run` and goes on to the summary. What is said is the class and
  the file and line in our code, never the text, which may quote data.
- **The lock.** Its holder writes the time into it. `run` and `land` say "another run has been working since …" and exit 1; `status` says the same.

### 7. Usage data

`os.environ["COCOINDEX_DISABLE_USAGE_TRACKING"] = "1"` moves to `minetl/__init__.py`, which Python runs before any module of ours. Today
`engine/app.py` and `engine/readable.py` set it. That is in time for the runner only because `__main__` happens to import the engine
before a connector. Tried in a new process: by way of `connectors/access.py` alone, CocoIndex is loaded without the setting.

## What is deleted

`_plan_of`; `Backoff.breaker_after` and `breaker_max_wait_s`, with their lines in the guide; the failed row for each source under a refused
token; the condition that ended the passes; two assignments of the usage setting and the import-order comments that went with them.

## Risks / Trade-offs

- [A host that recovers within the hour is still left until the next day] → that is the rule in `AGENTS.md`; `status` says until when.
- [After three failures at 02:00 the next daily run may find the host still resting by minutes, and ask it a day later] → accepted.
- [A daily source that failed three times waits four days] → `status` gives the date, and `--accept` asks now. Four entries are daily.
- [The errata list is mended on the Hub, where its mend is not seen without asking] → a list that was refused waits as any source does; `run --accept` with
  its name asks at once.
- [A statement file is spoiled in the same days as a column it used goes missing] → the hold is not seen, and the statements are made without the column.
- [A file whose footer is whole and whose pages are damaged is not found by reading footers] → what reads it fails by name; hashing again is U7.
- [The host record is in the work folder] → losing it costs three requests to a dead host.
