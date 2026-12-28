# Design: source-upkeep

## 1. Hearing a licence

One optional member of `Kind`, which by default gives nothing:

```python
def licences(self, get: Get, page: Body | None) -> Iterable[str]: ...
```

Without a page it gives the texts in the answers that `get` holds; with one, those of that page. It reads through
`get.held`, which never asks for anything. Only `ckan` uses the page: its licence is on each record, and pages are
read once more anyway to count their records.

`FetchMark` gets `licences: Sequence[str] = ()`, so the texts are in the row's `watermark` in `runs.jsonl`, where the change
marker is. That column is not published. The texts to compare with are those of the source's latest row that has any,
so a text that vanished for a while is not forgotten.

`land` looks twice: after the marker and before any page, and again when every page has come. Only whole fetches of tables and
files are looked at, not samples or collections.

| Rejected | Because |
|---|---|
| A field of the snapshot | every source would get a new snapshot and a commit at first sight, and a fetch that was skipped writes none |
| A file of its own | a second record of what the run history already is |
| Asking for the capabilities or the landing page where they are not asked for today | the architect's ruling: no new request |
| Comparing licence web pages | the same: their layout changes |

## 2. What counts as a change (`landing/licence.py`)

A hold is wanted when the terms change, not each January or at each update. Left out of the comparison, besides white space
and capitals:

- a date or a time wherever it stands: `2026-12-28`, `28/12/2026`, `28.12.2026`, `3 March`, `March 2026`, a timestamp;
- a year, or a range of them, only in a sentence with `©`, `(c)` or `copyright`.

**The rule for a bare year:** elsewhere it counts. `Terms 2019` to `Terms 2024` holds, `© State 2023` to `© State 2024` does not.
A false hold costs one look a year; a missed one publishes under terms nobody read. `CC BY 4.0` to `CC BY 3.0` holds, and so does a
new text among several. A text that went, or became `NONE`, does not (D177: not stated is no reason to hold).

A first text has nothing to be compared with, so it holds nothing. When it has words of a restriction ("all rights reserved",
"non-commercial", "not … redistributed"), `status` quotes it for 30 days, as a line that needs no action. The words only
choose what is shown; they decide nothing. It is read from the run history, so nothing more is recorded.

The message quotes at most 160 characters of each text from just before they differ, with unprintable characters left out.
It is the one message of the run history that has a publisher's words in it. The published `run` table has fixed words for a
message, and the catalogue tables have a hold's general words, so they stay on this machine; a test looks for them.

`HeldError` is the new base of `SuspiciousDropError` and `LicenceChangedError`, and is what `fill` turns into `held`. Pages
that came before a licence hold wait, as after any stopped fetch, so accepting soon asks for nothing twice.

**What accepting releases.** Only what the last hold said (`fill.last_hold`). A licence found at the marker is held before any page
is asked for, so a drop is not known yet. Once the licence is accepted the pages come, and a drop then holds the source
again with both reasons in the message; the next `--accept` takes both. A text that changed again since is held again. The
same rule now covers the older column hold, which `--accept` of a drop used to release unseen, and which named only
the first missing column. Rejected: fetching everything first so as to show all at once, since a held source would then
be fetched whole at each try.

**Limits.** If the run history is lost, the next text is a first
sight. Two layers that swap their texts are not noticed. For `ckan`, one record under a licence new to the source holds it. A year of the terms in the same sentence as a copyright
sign is not seen to change, and a date in words of another language holds.

## 3. Taking a source down (`runner/withdraw.py`)

`catalogue.is_withdrawn(entry)`: `not_filled: terms` and `redistribute: no`. Publishing, the column hold, the site step, the
readers of the declared producers and `publish_facets` all leave such a source out.

With `--confirm`, under the store's lock:

1. Refuse a store that is not level with the datasets: every published snapshot of another source has to be here, and every
   published facet partition of another source has to be here with the same bytes. The datasets are written from the store, so an
   older or partial one would take other sources away. An ordinary `run` first makes it level; it leaves the marked source out.
   Then compute the card of the source dataset as it will be.
2. Build the derived stage again without the source. A step that fails, or a shared table that can no longer be made and
   would stay as it was, refuses the whole command.
3. Commit the facets dataset: the shared tables, cards and manifest changed, the source's partitions deleted. `publish_facets(leaving=source)` refuses a
   deletion that is neither the source's own partition nor the card of a facet only it had, and the loss of a site whose published
   row does not name the source.
4. Commit the source dataset: the source's raw files, tables, snapshots and card deleted, the dataset's card changed.

Each commit is atomic on the Hub (`Publisher.commit`), and the facets, which name the source's files, go first. So a stop
between the two leaves nothing that names a missing file, and running it again does the second. A dataset that moved
meanwhile is read again once.

What stays public is our own record: the catalogue entry with its card among the facets, and its rows in the run history. The
local store keeps the source's files; only its shared tables are made again.

Without `--confirm` the same refusals are printed, after what would go: files, bytes and folders, the cards of facets that end, and
how many sites no other source names.

| Rejected | Because |
|---|---|
| `accept_gone`, as `run --accept site` has it | it takes any loss of sites, whoever's they are |
| One commit for both | they are two repositories; the Hub has no commit across them |
| The source dataset first | sites and statements would point at files that are gone until the second commit |
| Letting the next `run` do it from the mark alone | a deletion that cannot be undone must be asked for by a person, with a reason |
| Deleting the Hub's history too | cannot be undone; the owner approves it each time |
| A field `withdrawn` in the entry | two fields that exist already say it |

**Limits.** The last source with a mapping cannot be withdrawn, since no shared table can be made without one. The frozen
pipeline, its data and the live site are not touched. Copies that others made are out of reach.
