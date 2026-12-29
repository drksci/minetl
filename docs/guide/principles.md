# Principles

The promises minetl keeps to publishers and to readers: what is published, how publishers' servers are treated, and what is never
said. Where something in the code makes it hold, it is named.

## Publication

Government data that is offered to the public is published here, with credit, unless the publisher's own terms rule out passing it
on. A licence that is not stated is recorded as not stated, never as an open one.

<!-- figure: publication -->

**Data is published as the publisher served it.** Nothing is removed, hidden or corrected. The files are kept by their SHA-256,
and the tables keep the publisher's own columns.

**What minetl adds is kept apart.** It goes in tables of its own that point back to the source. A wrong record is reported in a
public [list of errata](errata.md), not changed.

**Credit and licence travel with the data.** Each source has a card that names its publisher and licence, and a row that comes
from one source carries that licence.

**Terms can change, and publishers can object.** Where a publisher's answers state its terms, new wording
[holds the source](read.md#licences) until a person has read it. Taking a source down is [one command](write.md#withdrawal).

## Access

Publishers' servers are slow, shared and not ours. The rules are built into the one
[HTTP client](../../src/minetl/services/http.py) that every request goes through.

- **One request at a time** to each host, with a pause between.
- **No more is asked for than needed.** [Change markers](read.md#changes) show what is new, and what has arrived is kept. A server that gives no
  marker to trust is asked for the whole again: of 273 sources, 191 are like that.
- **It says who it is.** A request names minetl and links to this project. One server answers only an ordinary browser's
  headers, and is sent those.
- **It takes no for an answer.** It never solves a CAPTCHA, logs in, or uses credentials found in a site's code. A refusal is
  met with the [same steps](read.md#refusals) each time.
- **A block is tested, then respected.** A source is called blocked only after a [test beside a browser](runs.md#diagnosis).
  Reading it another way is decided by a person, for that source alone, on its licence and terms.
- **TLS certificates are always verified.** Where a listed server leaves out a public intermediate certificate, minetl supplies
  it, for that host alone.

## Safety

Old mine workings are dangerous. The data describes records, not places as they are today.

- **minetl never says or implies that a mine is open, safe or accessible.** This is a rule for writers and reviewers; no program checks it. A publisher's own words are kept as they are.
- **A model never adds a term about access or safety by itself.** A person [decides](ontology.md#adaptation) *(draft)*.
- **No secrets in code, logs, output or commits.** Errors are printed without local values, and a fetch record that looks like
  it holds a key is not sent.
- **Checks print counts, not rows.** Two commands show a value because that is their purpose: `probe` and `errata draft`.

## Change

The published data can change at any time, and is never patched forward.

- **Everything can be made again.** When a schema or an id changes, the tables are rebuilt from the stored originals and
  [replaced whole](write.md). There are no migrations and no old forms to support.
- **Requirements come first.** Each change states its scenarios before it is built: [contributing](../../CONTRIBUTING.md).
- **A framework's own way comes before one of ours.** What is ours is small, and named as such where it appears.
