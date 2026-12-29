# Quickstart

Collect the haunted houses of a made-up county, change one number, and watch only that change come through. It takes five minutes.

You need [Git](https://git-scm.com) and [uv](https://docs.astral.sh/uv/), which fetches Python and the rest. There is no account and no
key, and nothing leaves your computer.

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

```text title="Output"
town_hall: not changed, 1 kept
tourist_board: not changed, 1 kept
ghost_society: not changed, 1 kept
```

The three tables follow each line as before; they are left out here.

## Change

Open `examples/acme/town_hall.csv` and give Gloom Cottage 1,300 ghosts instead of 13. Save it, and run the program once more:

```text title="Output"
town_hall: downloaded, 2 kept
    1 | RAVEN HALL | 3 | 30 | HAUNTED | 0.00100 | 0.00200
    2 | GLOOM COTTAGE | 1300 | 18 | HAUNTED | 0.00900 | 0.00400
    3 | OLD MILL | - | 41 | HAUNTED | 0.00500 | 0.01200
tourist_board: not changed, 1 kept
ghost_society: not changed, 1 kept
```

One list was downloaded, and both versions of it are kept. To start over, delete the folder `examples/acme/out`.

## Next

- **What happens to 1,300 ghosts?** Follow the [typo](examples/typo.md) to the answer an application gets.
- **How does the program work?** It is short, and [explained](examples/acme.md) a piece at a time.
- **Use a real publisher.** Write an [entry](catalogue.md) with its address. That is all most of them need.
