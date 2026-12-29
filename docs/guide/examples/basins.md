# Basins

When it rains on an abandoned mine, where does the water go? Queensland's register has 15,317 sites that it calls abandoned mines, and the state's water map has the outlines of 78 river basins. Neither list mentions the other. This example joins them by place, in one program. It takes a minute, and needs a copy of the repository.

```sh "examples/basins.py"
git clone --depth 1 https://github.com/drksci/minetl
cd minetl
uv run examples/basins.py
```

<!-- output: basins -->

One in five of them lies in the basin of the Mitchell, which runs to the Gulf of Carpentaria:

<!-- figure: basins -->

The first version of this program counted 261 mines twice. The state's map has the Border Rivers basin two times: its own part, and the whole of it across the border with New South Wales. The number that gave it away was the last line, which came out below zero. So count what is left over, in every join.

## Program

<!-- example: basins -->

## Changes

- **Ask about other sites.** Leave out the `status_raw` line, and every site of the joined table is placed, with those outside Queensland in no basin.
- **Use another map.** Any published table with outlines works the same way, such as `au_nat_lga` for the council areas of Australia. Change the address and the name of the column.

## Meaning

A mine in a basin is a fact about two maps. It does not say that a mine pollutes a river: that takes the slope, the rain and what is in the ground, which [Flood](flood.md) works out for a made-up county. The answers here are from 29 December 2026. The basins and the mines are © State of Queensland, under CC BY 4.0.
