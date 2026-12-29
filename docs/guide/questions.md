# Questions

What people ask before they use the data.

## Use

**May I use it, also commercially?** That is for each publisher to say, and minetl passes their terms on. Most of the joined sites are under
CC BY 4.0, which allows it with credit. Some sources of the first layer forbid commercial use, and for many no licence is stated. The licence is
listed for every source under [coverage](coverage.md).

**How do I give credit?** Run [cite](examples/cite.md) with the box you used. It prints the credit line of each publisher.

**Do I need Python?** No. The files are Parquet, which DuckDB, R, Spark and pandas read. For QGIS or a web map, [export](examples/export.md)
writes GeoJSON.

## Trust

**How accurate is it?** As accurate as the publishers' records, which vary a great deal. For 59% of the sites the publisher says how far the position may
be out, in `coord_accuracy_m`; half of those say 100 m or more. Plain slips are kept too, because they are what
the publisher says: look at the extremes of a column before you use it.

**Did an AI write any of this?** Not in the table of sites. Every value there was stated by a publisher, or worked out from the publisher's words by a
rule that can be read. A model's answer would say `inferred`, and none is published yet. [Unify](unify.md) says how that is to change.

**Two sources disagree. Which is shown?** One, by a fixed order. The others are kept beside it, with who said them. [Disagree](examples/disagree.md) lists some.

**Is anything corrected?** Never in the source layer. What minetl adds is in tables of its own.

## Coverage

**Which countries are there?** The source layer has 36 countries and regions. Only Australia is joined into one table of sites so far.

**Why is a source missing?** It may be listed with the [reason](catalogue.md#reasons) it is not read, such as a login or a dead address. If it is not listed
at all, [suggest it](https://github.com/drksci/minetl/issues/new?template=source.yml).

**Why do so many sites have no depth?** Most registers do not record one. [Registers](examples/registers.md) shows who gives what.

**How fresh is it?** As fresh as the last run, which a person starts today. The source layer was last read between 23 and 28 December 2026. The record of
each fetch has its date.

## Problems

**A record is wrong.** [Tell us](https://github.com/drksci/minetl/issues/new?template=record.yml), and tell the publisher, whose record it is. How a correction
is kept without changing theirs is under [errata](errata.md).

**This is my agency's data.** [Say what should change](https://github.com/drksci/minetl/issues/new?template=publisher.yml). A source is taken down when its publisher
objects.

**May I visit one of these sites?** The data cannot tell you. Old workings are dangerous, positions can be wrong, and a record says nothing about whether
a place may be entered.
