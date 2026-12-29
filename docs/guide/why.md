# Why

The public records of one place are spread over many offices, and they do not fit together. minetl turns them into one dataset, and keeps the evidence for every value. For ten sources it costs **about $200 a year to operate**. The usual tools cost [$2,300 to $7,300](#comparison), and more people.

## Problem

How many ghosts live in each house? Three offices of a made-up county each know a part of it. Real records have the same problems as these: different names for the same column, a number hidden in a sentence, a fact found
only in a scan, and answers that disagree.

<!-- figure: problem -->

## Answer

minetl joins the records into one. Each value names the office it came from, and an answer that was not chosen is kept beside the one that was.

<!-- figure: unify -->

## Work

Downloading a list takes an afternoon. Keeping ten of them right for years is the real work:

| The work | With a script for each office | With minetl |
|---|---|---|
| read a new office | write another script | add a few lines of settings |
| find what changed | download everything and compare | send a small request, where the office gives a date or a version |
| go on after a crash | start again | continue from the last page that arrived |
| notice half an answer | somebody sees it later | the count does not match, so the last good copy stays |
| say where a number came from | ask whoever wrote the script | look at the value: it names its source |

## Comparison

Whichever tool you take, **most of the money is people, not machines**. So the tool to look for is the one that needs the least care:

<!-- figure: versus -->

Estimated for ten sources with a million changed rows a month, at US list prices of December 2026. Setting up is not counted, and the four have not been
run on the same data.

<details>
<summary>The prices used</summary>

| Price | Used for |
|---|---|
| [$0.17 an hour](https://aws.amazon.com/ec2/instance-types/t3/), and $8 a month for a disk | a machine with 4 processors and 16 GB: minetl for two hours a day, Airbyte always |
| [$449 a month](https://aws.amazon.com/managed-workflows-for-apache-airflow/pricing/) | Airflow run by Amazon, its smallest worked example |
| [$5 and $495 for each million rows](https://www.fivetran.com/legal/service-consumption-table), for each source | Fivetran; below half a million rows a month it is free |
| [$2 an hour](https://www.snowflake.com/en/pricing/) | the smallest Snowflake warehouse, one hour a day, for all but minetl |
| [$136,000 a year](https://www.bls.gov/ooh/computer-and-information-technology/software-developers.htm) | a person: the median wage of a US developer |

</details>

## Choice

minetl gives up reach for portability and simplicity. It runs anywhere and leaves open files, and it reads far fewer kinds of system. Choose one of the others for private databases, live data, or support and access control that you can buy.

<!-- figure: choose -->
