# Proposal: guide-sample

**Status: approved by the architect on 2026-12-29.** The owner asked for the guide to be cut back to three simple examples, each drawn stage by stage from input to
API response and used again on the page of each stage, and to be designed around a sample rather than real datasets.

## Why

The guide explained itself with real mines and counts of real tables. A reader had to know what a tenement or a register is before the point was clear, the figures went out
of date with each run, and every page used another example. An independent reader named one running example, which the reader can change, as what the guide lacked most.

## What Changes

1. **One sample:** three made-up offices and three haunted houses, as plain files in `examples/acme`.
2. **Three stories:** Twins (two records, one house), Gap (a number found in a letter) and Typo (a wrong number corrected). Each is drawn through its stages.
3. **Stages:** the page of a stage shows that stage of each story it is in, and where it stands among the others. The stages are one slim bar over the full width, to go back and
   forward in (owner, 2026-12-29).
4. **One program:** `examples/acme.py` runs the built stages on the reader's computer. It replaces ten programs that read published data. The quickstart runs it, changes a
   number, and runs it again.
5. **The reference** of the connectors shows made-up entries. The pages of columns, coverage, questions and problems go. What is published is on the live page.
6. **Scenes:** two drawings that change step by step: how the gaps of a house are filled, and how a table is read out of documents. A value opens to show
   how it was made.
7. **Trust:** each page says when it was last changed, and `llms.txt` lists every page.

No behaviour of the pipeline changes. The generator `minetl.runner.guide` loses the two parts that listed columns and sources.

## Capabilities

### Modified Capabilities

- `documentation`: the sample, the stories, and no list of sources in the guide.
