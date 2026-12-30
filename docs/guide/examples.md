# Examples

Twelve examples, each short enough to finish in one sitting. The first group runs on your own computer, in the made-up county of Acme, where three offices keep records of a few haunted houses. The second asks questions of the real, published records of mine sites.

```sh "examples/twins.py"
git clone --depth 1 https://github.com/drksci/minetl
cd minetl
uv run examples/twins.py
```

## Acme

You need [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/) and 16 GB of free disk. No account, and no key.

| Example | You will | Minutes | Level |
|---|---|---:|---|
| [Twins](examples/twins.md) | join two lists into one table, in which every number says who said it | 2 | first |
| [Versions](examples/versions.md) | find out what an office changed in its list | 1 | first |
| [Newcomer](examples/newcomer.md) | add an office, and ask a question that takes two of them | 5 | first |
| [Flood](examples/flood.md) | work out which house the creek cuts off when it rains | 5 | further |
| [Acme](examples/acme.md) | read the program that runs the county | 5 | further |

## Mines

Most of these need only [DuckDB](https://duckdb.org), which reads the files over the web.

| Example | You will | Minutes | Level |
|---|---|---:|---|
| [Mine](examples/mine.md) | follow one real mine through five lists that disagree | 5 | first |
| [Slip](examples/slip.md) | trace a depth that cannot be right to the words it came from | 5 | first |
| [Reports](examples/reports.md) | search the text of 1,289 old reports | 5 | first |
| [Basins](examples/basins.md) | join 15,317 mines to the rivers they drain to | 1 | further |
| [Publisher](examples/publisher.md) | read a real public server into a table of your own | 5 | further |

## Drafts

Two stories show parts that are designed and not built yet: [Gap](examples/gap.md), a number that is found in a scanned letter, and [Typo](examples/typo.md), a correction that is laid over a list without changing it. Every stage of the guide follows the same houses:

<!-- figure: stories -->
