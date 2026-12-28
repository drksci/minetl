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

**What accepting releases.** Only what the last hold found. The held row keeps, in its `watermark`, every new text whole and whether the fetch
was far smaller (`fill.Hold`); the message quotes each new text. `--accept` releases texts that are all among those kept, compared whole, not by
the 160 characters quoted. An attempt that was accepted and then failed, or was cut at the time cap, writes what was accepted in its own row, so it
holds good for the next pass and the next run, until a fetch succeeds or something else holds the source.

A licence found at the marker is held before any page is asked for, so a drop is not known yet. Once the licence is accepted the pages come, and a
drop then holds the source again with both reasons; the next `--accept` takes both. The older column hold follows the same rule, and names every
missing column. Rejected: a hash of the texts in the message, since the texts themselves say the same and a person can read them; and
fetching everything first so as to show all at once, since a held source would then be fetched whole at each try.

**Limits.** If the run history is lost, the next text is a first
sight. Two layers that swap their texts are not noticed. For `ckan`, one record under a licence new to the source holds it. A year of the terms in the same sentence as a copyright
sign is not seen to change, and a date in words of another language holds.

## 3. Taking a source down (`runner/withdraw.py`)

`catalogue.is_withdrawn(entry)`: `not_filled: terms` and `redistribute: no`.

The command works from the two datasets alone. For each, the facets first: read the head and the tree, pick the files whose path is of the source
(`files_of`, the whole id between slashes), delete them in one commit on that head. On `Stale`, read and pick again. The one thing it writes is
the published README without the `configs` that have no file left (`datasets` takes its reader from the first), and the published manifest without the
source, both read from that head and sent in the same commit. It sends no row, so it cannot put old data over new, and there is nothing for the store to be level with. The preview is the same function without the commit. At the end both
trees are read again and what is left is counted.

`run` does the rest, from the marks: it publishes nothing of a marked source and builds the shared tables without it. For that
- a site that only marked sources named does not count towards `MAX_GONE`, in the lost or in the whole;
- a site whose id came from a record that is gone is given a surviving record of it, from the earlier `native` aliases, before the registry runs, which
  then writes the redirect (`producers/site.py`; the registry is the frozen pipeline's too and is as it was);
- the marked sources are read from the catalogue again on every try, after the head, so a run that is sending does not bring one back;
- the public partitions of a marked source are no leftovers for `run` to delete: `withdraw` takes them;
- with no other source to make sites from, the site tables are built with no row; another shared table that can no longer be made is removed;
- `states` is given the paths of both datasets while any source is marked, and says "withdrawal not finished" for one that has files there.

| Rejected | Because |
|---|---|
| Making the shared tables again in the command (the first form of this change) | it wrote them from the local store: an older store put old rows over new, every check for that needed another, and a stop left it half done |
| The next `run` deleting the files by the mark alone | a deletion that cannot be undone is asked for by a person, with a reason |
| Deleting the Hub's history too | cannot be undone; the owner approves it each time |
| A field `withdrawn` in the entry | two fields that exist already say it |

**Limits.** Between the command and the next `run`, the shared tables, lists and cards still hold the source's facts; the command says so. The card among the facets is the catalogue's entry, which every entry has, so it stays and `run` renews it. A site
id that came from the source stays as a redirect where another source has the site. The frozen pipeline and the live site are not
touched. Copies that others made are out of reach.
