# Flood

Ghosts cannot cross running water. When Cold Creek rises, which of them can no longer leave home? Drag the rain to find out, or choose a house to see the land whose rain comes past it. The county is made up.
The calculation is real, and runs on your computer.

<!-- figure: flood -->

## Lesson

- **Nobody publishes the answer.** It is made from four things that different offices know: the ground, the creek, the rain and the houses.
- **A dry house can still be cut off.** Gloom Cottage never gets wet, but its only way to town is the ford, and that closes first. A list of flooded houses would miss it.
- **A rule picks the houses.** Raven Hall is 622 m from the creek, so it gets no answer. This program still works out the whole valley, because it is small. Over a country, the same rule would decide which valleys to fetch at all.
- **The answer has evidence.** Each number leads back to the lidar points, the line on the map and the reading of the gauge that it was made from.

## Run

```sh "examples/flood.py"
uv run examples/flood.py
```

<!-- output: flood -->

It fetches the three new sources, and asks the offices of [Acme](acme.md) whether their lists have changed. It all takes about ten seconds.

## Layers

Each layer is a [source](../source.md) like any other: an address, a format and a licence. Here they are small files. Public offices serve the same things as web
services, and minetl has a [connector](../connectors.md) for each:

| Layer | In the example | As offices serve it | Connector |
|---|---|---|---|
| Ground | 9,256 lidar points | elevation tiles (COG), image services | `cog_grid` with `cog_grid_files`, `arcgis_image` with `arcgis_image_windows` |
| Creek | a line in GeoJSON | WFS, OGC API Features, ArcGIS | `wfs`, `ogc_api`, `arcgis` |
| Rain | a gauge, in CSV | files, STAC catalogues | `file`, `stac` |
| Old maps and photos | none | WMS, WMTS | `wms`, `wmts` |

The ground takes a pair of connectors, because a country's elevation is too much to take whole: the first lists the tiles, and the second fetches those that a
place needs.

## Facets

A **facet** is a table about things that is worked out from other tables: one row for each house, and every column with its formula. These four are a
group, `hydrology`, and the first three each feed the next:

| Facet | Says | Worked out with |
|---|---|---|
| `runoff` | how much of the rain runs off, in mm | the curve number of the [SCS](https://www.nrcs.usda.gov/) |
| `stream_flow` | how much water the creek carries past, in m³/s | the unit hydrograph, on the land above the house, with Kirpich's formula for how long the water takes |
| `flood_depth` | how deep the water is at the door, in m | Manning's formula, and the height above the creek (HAND) |
| `sediment` | how easily the land above is washed away | the transport index of Moore and Burch |

A rule says which houses get them, as for any [polyfill](../polyfill.md#rules):

```yml "creek_m < 400"
hydrology_near_the_creek:
  scope: SELECT id FROM house WHERE creek_m < 400
  fields: [house.stream_flow, house.flood_depth, house.sediment]
  mode: background
```

*The program works today, and does all of it on every run. Facets as rules are a draft.* As facets, a new reading of the gauge would only touch the runoff, the flow and the depth: the ground has not changed, so the slow part would be kept ([ripple](../ripple.md)).

## Elsewhere

Swap the houses, and the same four facets answer other questions:

| Things | Question |
|---|---|
| mine sites | Which old tailings lie on land that drains to this creek, and how easily is that soil washed away? |
| orebodies | Which creeks drain this orebody, so that a sample of their mud could show it? |
| bridges | Which close first, and which villages does that cut off? |
| fields | Where does the soil go in the next storm? |

## Limits

This is a first screening, not a flood forecast, and it has not been compared with a real flood. It assumes that:

- the rain of a day falls in 3 hours, evenly, and everywhere the same;
- all the ground takes up water like a meadow (curve number 78), and grass slows it (Manning's *n* 0.05);
- the valley has one shape, taken from the whole length of the creek;
- a survey point every 15 m says no more than about 10 cm of depth, so less than 5 cm counts as dry;
- 15 cm of water closes the ford.

## Code

<!-- example: flood -->
