# Twins

Two offices list the same house, under two names and with two numbers of ghosts. This example makes one table of houses from both lists, in which every number says who said it. It takes two minutes, after the [first run](https://drksci.github.io/minetl/#run).

```sh "examples/twins.py"
uv run examples/twins.py
```

<!-- output: twins -->

Raven Hall has two records, 11 metres apart and with the same name, so they are one house. The Town Hall's 3 is shown, and the Tourist Board's 13 is kept beside it. Nobody's list is changed: this is a third table, made from the other two.

## Program

<!-- example: twins -->

## Changes

- **Move Raven Hall.** Give it the longitude `0.00200` in `town_hall.csv` and run it again. The records are then 100 metres apart, so they are two houses, and the 13 is gone from the row.
- **Take away the number.** Empty the `GHOST_CT` of Raven Hall, and the Tourist Board's 13 is shown, with its name.

## Stages

The program above does by hand what minetl will do from settings. The same two records, stage by stage; pull, read, write and store are built, and the rest is a [draft](../unify.md):

<!-- figure: twins -->

An application will ask for the house, and get both answers with their sources:

```graphql "how by from said"
query RavenHall {
  node(id: "1") {
    ... on House {
      name
      ghosts
      cells { ghosts { value how by from said } }
    }
  }
}
```
