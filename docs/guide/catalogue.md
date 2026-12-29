# Catalogue

The catalogue is the list of every source, as files of settings. A new source that speaks a [known protocol](connectors.md) needs an entry in it and no code: 375 of the 533 sources in it
are read, by 14 connectors. The list itself is under [coverage](coverage.md).

## Entry

An entry is a few lines in `catalog/sources/<country>.yaml`. Its name starts with the country's two letters, then the publisher and what it
is. The least that can be read is this:

```yaml
xx_example_mines:
  country: XX
  url: https://maps.example/arcgis/rest/services/Mines/MapServer/0
  kind: arcgis
```

Most say more. This one has a line for each thing that is often needed:

```yaml
xx_example_mines:
  # whose it is, and on what terms: shown on its public card
  title: Mines and mineral occurrences
  publisher: Example Geological Survey
  country: XX
  licence: CC-BY-4.0
  licence_url: https://creativecommons.org/licenses/by/4.0/
  licence_evidence: confirmed      # the publisher's own statement was read; else `inferred`
  attribution: © Example Geological Survey 2026
  # where it is, and how it is read
  url: https://maps.example/arcgis/rest/services/Mines/MapServer/0
  kind: arcgis                     # the connector
  options:                         # that connector's own settings
    page_size: 1000
    where: STATUS <> 'DRAFT'
  crs: EPSG:4283                   # the coordinates are asked for and kept in this
  native_id: SITE_NO               # the publisher's key column
  # when, and what is kept
  cadence: weekly                  # how often it is worth asking
  storage: keep                    # keep, reference or never
  # only for a server that needs it
  backoff: {attempts: 3, timeout_s: 300}
  limits: {max_scratch_bytes: 4294967296}
```

Every setting, its type and its default are in [settings](settings.md). The options of each connector are on
[its part of the connectors page](connectors.md#reference), each with a real entry to copy.

Three more, for what comes up most:

```yaml
xx_example_leases:                 # one table of a zip that is downloaded whole
  country: XX
  url: https://data.example/leases.zip
  kind: file
  options: {format: csv, archive: zip, member: leases.csv, encoding: cp1252, delimiter: ";"}
  cadence: monthly
xx_example_shafts:                 # one layer of a WFS server
  country: XX
  url: https://maps.example/geoserver/ows
  kind: wfs
  options: {type_name: "mines:shafts", sort_by: id}
xx_example_old_register:           # known, and not read: it is listed with the reason
  country: XX
  url: https://old.example/register
  kind: arcgis
  not_filled: login
```

## Adding

```mermaid
flowchart TB
    url(["An address"]) --> add["<b>add</b> &lt;url&gt; --licence &lt;id&gt;<br/>recognises the connector,<br/>drafts the entry and tests it"]
    add --> known{"Recognised?"}
    known -->|yes| review["A person reads the draft<br/>and moves it into catalog/"]
    known -->|no| proto{"A protocol others<br/>use too?"}
    proto -->|yes| write["Write a connector"]
    proto -->|no| note["Record the source and<br/>why it is not read"]
    write --> review
    review --> pr["Pull request"]
    pr --> run(["The next run fetches it"])
```

1. **Draft it.** `add` works out the connector from the address, lists a server's layers until you name one, and runs `check` on
   the result. It writes to a work folder, never to the catalogue.

   ```sh
   python -m minetl.runner discover https://example.org/arcgis/rest/services     # what does this server have?
   python -m minetl.runner add https://example.org/arcgis/rest/services/Mines/MapServer/0 --licence CC-BY-4.0
   ```

2. **Read the draft.** `add` names what it could not find and never guesses in silence. Record where the publisher states the
   licence. If none is stated, say so: that is not a reason to leave a source out.
3. **Move it in.** Append the entry to `catalog/sources/<country>.yaml`, and copy the mapping, where one was drafted, to
   `catalog/mappings/<source>.yaml`.
4. **Open a pull request.**

`check` names a misspelt key and the one that may have been meant, and names an option that the connector does not have.

## Files

| File | Holds |
|---|---|
| `catalog/sources/<country>.yaml` | the entries, one file for each country |
| `catalog/countries.yaml` | the countries and regions an entry can name |
| [`catalog/minetl/fetch.yaml`](../../catalog/minetl/fetch.yaml) | how hosts are asked: pauses, headers, certificates |
| `catalog/certs/` | the public certificates that some servers leave out |
| `catalog/minetl/study_areas.yaml` | named places, for a source that is read only around them |
| `catalog/mappings/` | what a source's columns mean, for the unified tables |

What a whole host needs is said once for all of its sources, in `fetch.yaml`, and not in each entry:

```yaml
default_interval_s: 1.0            # the pause between two requests to one host
host_interval_s:
  data.example: 3.0                # this one is slower
hosts:
  maps.example:
    headers: {Accept-Language: en-AU}
host_ca:
  old.example: example-intermediate.pem   # a file in catalog/certs
```

A login, a password or a key is never put in any of them.

## Connectors

Write one only for a protocol that no connector reads: [writing a connector](plugins.md) has a whole one of each shape to copy.

## Reasons

A source that cannot be read stays in the catalogue, and `not_filled` says why in one of these words. So a gap is known, and nobody
looks into the same source twice.

<!-- generated by minetl.runner.guide: reasons -->

| Reason | Meaning |
|---|---|
| `no dataset` | nothing at the address is data |
| `down` | no answer, or a server error, on two separate days |
| `blocked` | refused to our client and to an ordinary browser |
| `covered` | another entry already reads it |
| `login` | an account, key, form or CAPTCHA stands before it |
| `terms` | the publisher's terms forbid passing it on |
| `undecided` | it could be read; whether to is not settled |

<!-- /generated: reasons -->

The sources that are published can be searched on the [live page](https://drksci.com/dossier/minetl), and every entry is in
[`catalog/sources`](../../catalog/sources).
