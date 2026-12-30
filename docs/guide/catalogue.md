# Catalogue

The catalogue is the list of every source, as files of settings. A new source that speaks a [known protocol](connectors.md) needs an entry in it and no code. This is the Town Hall of [Acme County](examples.md):

```yaml
xx_town_hall:
  title: Haunted houses, by the Town Hall
  country: XX
  url: https://townhall.acme.example/town_hall.csv
  kind: file
  options: {format: csv}
  native_id: HOUSE_NO
  cadence: weekly
  licence: CC-BY-4.0
```

## Entry

An entry is a few lines in `catalog/sources/<country>.yaml`. Its name is the country's two letters, the publisher or region, and what it
is: three words or more, in lower case, joined by `_`. The least that can be read is this:

```yaml
xx_acme_houses:
  country: XX
  url: https://maps.acme.example/arcgis/rest/services/Houses/MapServer/0
  kind: arcgis
```

Most say more. This one has a line for each thing that is often needed:

```yaml
xx_acme_houses:
  # whose it is, and on what terms: shown on its public card
  title: Haunted houses
  publisher: Town Hall, Acme County
  country: XX
  licence: CC-BY-4.0
  licence_url: https://creativecommons.org/licenses/by/4.0/
  licence_evidence: confirmed      # the publisher's own statement was read; else `inferred`
  attribution: © Acme County 2026
  # where it is, and how it is read
  url: https://maps.acme.example/arcgis/rest/services/Houses/MapServer/0
  kind: arcgis                     # the connector
  options:                         # that connector's own settings
    page_size: 1000
  crs: EPSG:4326                   # the coordinates are asked for and kept in this
  native_id: HOUSE_NO              # the publisher's key column
  # when, and what is kept
  cadence: weekly                  # how often it is worth asking
  storage: keep                    # keep, reference or never
  # only for a server that needs it
  backoff: {attempts: 3, timeout_s: 300}
  limits: {max_scratch_bytes: 4294967296}
```

Every setting, its type and its default are in [settings](settings.md). The options of each connector are on
[its part of the connectors page](connectors.md#reference), each with an entry to copy. These three cover what comes up most:

```yaml
xx_letters_1987:                   # one table of a zip that is downloaded whole
  country: XX
  url: https://archive.acme.example/1987.zip
  kind: file
  options: {format: csv, archive: zip, member: letters.csv, encoding: cp1252, delimiter: ";"}
  cadence: monthly
xx_acme_graveyards:                     # one layer of a WFS server
  country: XX
  url: https://maps.acme.example/geoserver/ows
  kind: wfs
  options: {type_name: "county:graveyards", sort_by: id}
xx_old_register:                   # known, and not read: it is listed with the reason
  country: XX
  url: https://old.acme.example/register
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
   python -m minetl.runner add https://example.org/arcgis/rest/services/Houses/MapServer/0 --licence CC-BY-4.0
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
| `catalog/key_spaces.yaml` | the key spaces in their order, each with its own source; a new one goes at the end |
| `catalog/mappings/` | what a source's columns mean, for the unified tables |

What a whole host needs is said once for all of its sources, in `fetch.yaml`, and not in each entry. A login, a password or a key is never put in any of these files.

```yaml
default_interval_s: 1.0            # the pause between two requests to one host
host_interval_s:
  archive.acme.example: 3.0        # this one is slower
hosts:
  maps.acme.example:
    headers: {Accept-Language: en-AU}
host_ca:
  old.acme.example: example-intermediate.pem   # a file in catalog/certs
```

## Connectors

Most new sources need no new connector, because their server speaks a protocol that one already reads. Write one only when none does: [writing a
connector](plugins.md) has a whole one of each shape to copy.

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
