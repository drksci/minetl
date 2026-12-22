# Dossier runbook

How site dossiers are made: one workflow, `minetl dossier`, for any number of sites (PLATFORM 3.13). Run it where the
root lives (the owner's iMac, through `run-on` or its wrapper) with `--root <home> --catalog <catalog>` on every
command. One runner a root: a second `run` on the same root stops at once, naming the lock.

## 1. Run

```
minetl dossier run AMA-IYX7WQ5GYR AMA-OOASCNYN3M      # sites of the template's `sites` list
minetl dossier run --top 10                            # the first ten of the list (it is in rank order)
minetl dossier run --area dossier-deep-20              # every listed site in a study area
minetl dossier run --request urn:minetl:request:<id>   # adopt a request submitted some other way
minetl dossier run --top 26 --chunk 5                  # one request per 5 sites, in rank order
minetl dossier run                                     # resume the current run
```

It submits `dossier.build` (idempotent: the same sites and the same overrides are the same request), runs its stages
until one is held for model work or all are done, and prints the report (section 5). Running it again resumes from
where it stopped; every finished step is a cache hit. A site outside the template's list is refused.

The fetch stage goes site by site in the order the sites were named (rank order), a site's drawings first (the words
in `fetch.first` of the template, matched against the catalogue's file name), and writes its index as it goes, so an
interrupted run keeps what it has fetched.

### Chunks

`--chunk N` splits the sites, in their order, into one request per N sites. `run` drives each until it is held or done,
then the next, printing a line as each stops; `answer`, `status` and a `run` with no sites cover every one of them, and
each request is pushed as it succeeds. The first chunk's items can be exported and answered while later chunks fetch:
`items` as usual, and `answer` takes the answers in but says the run was not resumed; run `minetl dossier run` when
the running one ends. Without `--chunk` a run is one request, as before. Naming the same sites with another N makes
other requests (files already fetched and questions already answered are not asked again).

## 2. Export the held items

```
minetl dossier items --out ~/dossier-items [--kind plan_digitise] [--max 40] [--copy-pictures]
```

Writes the run's pending work items, and only those (not another run's stale items, not an old prompt
version's), as `<out>/<kind>/<site id>/<custom id>/` with `system.txt`, `input.json`, `schema.json`, `pictures.txt`
(one picture a line: its path and label, or `VIEW {...}` for a picture the answerer fetches itself) and `meta.json`,
plus `<out>/items.tsv`. Items of one kind and one site sit together, so one helper reads one prompt over one site.
`--copy-pictures` copies the pictures into each folder, for answering on another machine.

## 3. Answer

A Claude Code session (or several, one a kind and site group) reads each folder and writes `answer.json`: one JSON
object satisfying `schema.json`, which includes `reasoning_summary`. Optionally `model.txt` names the model that
answered (default: the session model). Model answering stays outside the CLI; once an API key exists the `batch`
adapter answers the same items.

## 4. Collect and resume

```
minetl dossier answer ~/dossier-items [--model claude-sonnet-5-5] [--no-resume]
```

Validates every `answer.json` against its item's full schema (strings over their `maxLength` trimmed), appends the
valid ones to `ai/responses.jsonl` once each, lists the invalid ones with the field at fault, and resumes the run (not while another `run` holds the root:
the answers are in, and the next `run` takes them up).
Fix an invalid answer and run `answer` again: what is already in is skipped.

## 5. Read the report

```
request urn:minetl:request:… held (awaiting_model) at plans
sites 26
held items 31:
  plan_digitise 31: AMA-… 4, AMA-… 2, …
qa:
  AMA-IYX7WQ5GYR warn
    warn plan_ties p3: 1 tie(s), placed by one_tie_and_north
      needs: plan p3: a second ground tie (a `ties:` hint or a `ground_marks:` entry in catalog/dossier/sites/AMA-IYX7WQ5GYR.yaml), or hold the plan there
    note note-1: the long section rests on one tie (mark a1); a second ground tie is needed
push: 120 figures to 25 sites; blobs pass (all answer 200)
manifests pass (one for every table pushed)
```

Each gate is `pass`, `warn` or `hold` by the thresholds in `qa:` of `catalog/minetl/dossier.yaml` (a site's file may
override them). A site with any gate at `hold` is not published: its dossier and scene rows are left out of the
request's results, and its `needs` lines say exactly what would clear it. `minetl dossier status` prints the same
report without running anything. The command exits non-zero when the request failed or the push did not verify.

## 6. Push

On success of a request `dossier run` pushes, once per request: the tables in `push:` of the template (the dossiers and the scene
enhancements, each with its own manifest) and the public figures and sheets of the sites not held, then checks that
every figure answers 200 through the data service and that every pushed table has a manifest of this request. A
failed check holds the push; `dossier run` again retries it. `HF_TOKEN` must be set.

## 7. Correct a site

Write what the reviewer found in `catalog/dossier/sites/<site id>.yaml` (schema
`catalog/minetl/schemas/site_overrides.schema.json`): documents to include or exclude, plans to hold, tie hints,
ground marks, notes, QA thresholds. Sync the catalogue, then `minetl dossier run <the same sites>`: the overrides are
part of the request's key, so this is a new request, and only the work items whose input the override changed are
asked again.

To read neighbouring records as one mine, list them under `members` in the lead's file, each with its site id and the
reason (Pluto, `AMA-HI345ZFFHR.yaml`, is the example). Run the lead only. Each member's links become the lead's
document candidates, and its registry record, description, comments and recorded openings reach every model stage
as a `members` list, tagged with the member's id, distance and bearing. A plan can tie to `site_point:<member>` or to
a member's opening. Whatever a model reads from a member carries `site_id` in the dossier and the scene, and the
dossier's `group` lists the lead and its members. Adding members to a site asks only that site's items again.
