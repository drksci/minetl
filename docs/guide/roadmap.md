# Roadmap

minetl is rebuilt one layer at a time. Parts of later layers were built early and are on hold; from here on, a layer
is specified, reviewed, built and proven before the next one starts.

```mermaid
flowchart LR
    one["<b>1. Source layer</b><br/>fetch, keep, decode"] --> two["<b>2. Intermediate layer</b><br/>one vocabulary, one site"]
    two --> three["<b>3. Documents</b><br/>and tables for the atlas"]
    three --> four["<b>4. Cutover</b><br/>the live site moves over"]
    classDef done stroke-width:3px
    class one done
```

| Step | State | Done when |
|---|---|---|
| 1. Source layer | **built** (25 December 2026) | every catalogued source is read, or says why not |
| Standard cards on both datasets | **under way** | each published source and table has a card in one layout |
| 2. Intermediate layer | **in design**: compared word for word with what was asked for, then reviewed | every shared value is made by the new design, and can be followed back |
| 3. Documents and atlas tables | on hold until 2 is done | the rebuild gives all the live site shows, in the same detail |
| 4. Cutover | not started | the live site reads the rebuild, and the current pipeline is deleted |

There are no dates: a step ends when its checks pass. Scheduled runs are not decided yet; until then a run is started by hand.

## How a change gets in

```mermaid
flowchart LR
    idea["Proposal<br/><i>why, and what</i>"] --> spec["Requirements<br/><i>with scenarios</i>"] --> review{"Approved?"}
    review -->|yes| build["Built, with tests"] --> audit["Checked by someone<br/>who did not build it"] --> archive["Requirements<br/>come into force"]
    review -->|no| idea
```

Proposals and their tasks are in [`openspec/changes`](../../openspec/changes), and the requirements in force are in
[`openspec/specs`](../../openspec/specs). That is the only list of work, so nothing has to be kept in step with it.
