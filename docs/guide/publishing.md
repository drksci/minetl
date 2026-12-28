# Publishing

How what is stored here becomes the two public datasets on Hugging Face, and why a reader never sees half of a change. Every number
is in [settings](settings.md#publishing).

## Order

```mermaid
flowchart TB
    ready["A source is fetched,<br/>decoded and checked"] --> wait["Waits for others,<br/>to share a commit"]
    wait --> raw["<b>1. Raw files</b><br/>added, never replaced"]
    raw --> tables["<b>2. Tables</b><br/>a changed one is replaced whole"]
    tables --> snapshots["<b>3. Snapshots</b><br/>name what is now there"]
    snapshots --> cards["<b>4. Cards</b><br/>one for each source"]
    cards --> shared["<b>5. Shared tables</b><br/>in one commit"]
```

A snapshot is never public before the files it names. If a run stops anywhere in between, the next one compares what is here with what is
public, by hash, and sends the rest. A file that is already there is not sent again.

| | Raw files | Tables | Snapshots | Shared tables |
|---|---|---|---|---|
| Dataset | `minetl-source` | `minetl-source` | `minetl-source` | `minetl-facets` |
| Changed by | adding only | replacing the whole table | adding only | replacing what changed |
| Made again from | the publisher | raw files | | source tables |

There are no version numbers and no old forms to support: the version of the data is the commit on Hugging Face, and an earlier one can be
read by its id ([D174](../DECISIONS.md)).

## Exclusions

| | Because |
|---|---|
| a source marked `redistribute: no` | its publisher's terms forbid it; only the record of the fetch goes out |
| a source marked `redistribute: no` and `not_filled: terms` | it is [withdrawn](#withdrawal): nothing more of it goes out, and the shared tables are made without it |
| a source read on demand | nothing of it is stored |
| a sample | it is not the whole source, and never replaces it |
| a source with what looks like a key or password in its record | the whole source waits for a person |
| shared tables made from a source that may not be passed on | the whole set is refused |
| a source that is [held](checks.md#holds) | its last good data stays public |

## Commits

Hugging Face limits how often a dataset is committed to, so finished sources wait for one another and go out together: when a commit is
full, when the first has waited long enough, and at the end of a pass. A source is split only when it does not fit in one commit.

When Hugging Face answers that it is too much, or does not answer, publishing pauses and fetching goes on. What waits is sent
later in the same run, or by the next one. A source that Hugging Face rejects does not hold up the others. When it gives an error or no
answer, that commit waits, and a second one in a row stops sending for a while. A file that cannot be uploaded counts as no answer: the storage behind
Hugging Face is another server.

When Hugging Face refuses the token, nothing more is sent in that run and no source is said to have failed. Fetching goes on, `status` asks for a
person at once, and the next run with a good token sends what is stored.

## Cards

Each source has a card with the same parts: what it is, whose it is and on what terms, its state, its tables with their
columns and how full each is, and how to read it. Cards are written from the catalogue and from the files
themselves, so they are never edited by hand ([D180](../DECISIONS.md)). A source whose files here or whose catalogue file cannot be read keeps the card
it has, and then the README, which lists every source, stays too.

## Withdrawal

When a publisher objects, or a licence requires it, everything of one source is taken out of both datasets.

1. In its [catalogue entry](catalogue.md), set `redistribute: no` and `not_filled: terms`. Until then the command refuses, because the next
   run would publish the source again. The entry itself stays, to say why nothing is read.
2. See what would go. Nothing is changed:

   ```sh
   python -m minetl.runner withdraw au_act_minocc --reason "the publisher asked us to"
   ```

3. Run it again with `--confirm`. The reason is public: it is the commit message.

4. Do a `run`. The tables made from several sources, the lists and the cards still hold the source's facts until it has made them without it.

The command deletes the files whose path is the source's, in one commit to each dataset, which also
takes it out of the list of tables in the README and out of the manifest. It writes nothing else. It reads the datasets and never the
store here, so it can be run from any machine. It ends by counting what is gone and what is left. If it stops in between, run it again: until it is
finished, `status` and `run` say "withdrawal not finished". A source that lists the files of another is taken down together with it, once both
are marked.

**Earlier commits on Hugging Face still hold all of it**, for anyone who has their id. Removing that history cannot be undone, and is a
separate step that only the owner approves. The store on this machine keeps its copy, and the live site, which another pipeline feeds, is not
changed.

## Rehearsal

| Command | Does |
|---|---|
| `run --dry-run` | says what would be done; asks and writes nothing |
| `run --no-publish` | fetches, stores and decodes; the next run publishes |
| `run --offline` | decodes and builds from what is stored; no request at all |
| `run --rehearse` | publishes into a temporary folder, reads it back as a reader would, and removes it |
| `verify <source>` | reads a published source back without an account, and compares it with what is here |

The run history is public too, as the table `run`, without messages that are only for us.

Publishing needs a Hugging Face token in `HF_TOKEN`; without one `run` stops before it does anything.

Once the store here is over its limit, raw files that are public with the same hash are deleted here, oldest first. Snapshots and tables stay, and so
does everything that is not public.

The code is in [`runner/publish.py`](../../src/minetl/runner/publish.py),
[`runner/publish_facets.py`](../../src/minetl/runner/publish_facets.py) and [`runner/withdraw.py`](../../src/minetl/runner/withdraw.py).
