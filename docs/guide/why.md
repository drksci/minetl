# Why

The public records of one place are spread over many offices, and they do not fit together. minetl turns them into one dataset, and keeps the evidence
for every value.

## Problem

How many ghosts live in each house? Three offices of a made-up county each know a part of it:

<!-- figure: problem -->

Real records have the same problems: different names for the same column, a number hidden in a sentence, a fact found only in a scan, and answers
that disagree.

## Answer

<!-- figure: unify -->

## Work

A script can download a list. What takes the time is everything around it:

| The work | With a script for each office | With minetl |
|---|---|---|
| read a new office | write another script | add a few lines of settings |
| find what changed | download everything and compare | send a small request, where the office gives a date or a version |
| go on after a crash | start again | continue from the last page that arrived |
| notice half an answer | somebody sees it later | the count does not match, so the last good copy stays |
| say where a number came from | ask whoever wrote the script | look at the value: it names its source |

## Comparison

minetl is one program. It starts, does its work and exits, and what it leaves behind is open files that anyone can read.

<!-- figure: versus -->

Underlined facts link to each product's own documentation. The people are our estimate, for about ten sources in steady use. This compares
designs: the four have not been run on the same data.

## Choice

<!-- figure: choose -->

Next: the [quickstart](quickstart.md), or [three stories](examples.md) that show each step.
