# Quickstart

Collect the haunted houses of a made-up county, change one number, break one list, and see what minetl does each time. It takes five minutes.

You need [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/), which fetches Python and the rest, and 16 GB of free disk. The example itself uses
about 5 MB, but minetl checks for room before every run. There is no account and no key, and nothing leaves your computer.

## Run

```sh
git clone --depth 1 https://github.com/drksci/minetl
cd minetl
uv run examples/acme.py
```

<!-- output: acme -->

Three offices, three tables. Each table keeps its office's own words: nothing is renamed, corrected or joined.

## Repeat

Run it again. Every office is asked, and none has anything new, so nothing is downloaded:

```text title="Output" "not changed"
town_hall: not changed, 1 kept
tourist_board: not changed, 1 kept
ghost_society: not changed, 1 kept
```

Below each line it prints that office's table again. They are left out here.

## Change

Open `examples/acme/town_hall.csv` and give Gloom Cottage 1,300 ghosts instead of 13. Save it, and run the program once more:

```text title="Output" "downloaded, 2 kept" "1300"
town_hall: downloaded, 2 kept
    HOUSE_NO | HOUSE_NM | GHOST_CT | HT_FT | STATUS | LON | LAT
    1 | RAVEN HALL | 3 | 30 | HAUNTED | 0.00100 | 0.00200
    2 | GLOOM COTTAGE | 1300 | 18 | HAUNTED | 0.00900 | 0.00400
    3 | OLD MILL | - | 41 | HAUNTED | 0.00500 | 0.01200
tourist_board: not changed, 1 kept
ghost_society: not changed, 1 kept
```

One list was downloaded, and both versions of it are kept. Other changes work the same way:

| In the list | In the table |
|---|---|
| add a house | one more row |
| add a column | one more column, with no schema to change first |
| remove a house | one row fewer; the earlier version still has it |

## Break

Public servers go down, and often answer with a web page in place of the data. Replace everything in `town_hall.csv` with `<html>Back soon!</html>`, and
run the program again. This time the message has:

```text title="Output" "the last snapshot stays"
held: the fetch was far smaller than the last one; the last snapshot stays
```

The bad answer was not taken. Both good versions are still there, and the other two offices were read as usual.

To put everything back, delete the folder `examples/acme/out` and run `git checkout examples/acme`.

## Next

- **What happens to 1,300 ghosts?** Follow the [typo](examples/typo.md) to the answer an application gets.
- **How does the program work?** It is short, and [explained](examples/acme.md) a piece at a time.
- **Use a real publisher.** Write an [entry](catalogue.md) with its address. That is all most of them need.
