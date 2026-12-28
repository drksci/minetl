# Adding a source

Most new sources need an entry in the catalogue and no code.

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
   python -m minetl.runner add https://example.org/arcgis/rest/services/Mines/MapServer/0 --licence CC-BY-4.0
   ```

2. **Read the draft.** `add` names what it could not find and never guesses in silence. Record where the publisher states the
   licence. If none is stated, say so: that is not a reason to leave a source out (D177).
3. **Open a pull request** with the entry, and update the [list of sources](sources.md) with `python -m minetl.runner.guide`.

An entry looks like this:

```yaml
au_qld_minocc:
  title: Queensland Mines and Mineral Occurrences (MINOCC)
  publisher: Queensland Department of Natural Resources and Mines, …
  country: AU
  kind: arcgis                 # the connector
  url: https://…/MiningResources/MapServer/12
  options: {page_size: 2000}   # that connector's options
  cadence: weekly              # how often it is worth asking
  licence: CC-BY-4.0
```

`check` names a misspelt key and the one that may have been meant, and names an option that the connector does not have.

## A new connector

Write one only for a protocol that several publishers use. It gives `units`, `fetch` and `parse`
([the framework](connectors.md#the-framework)), and is registered by name. Retries, pauses, resuming, storing and publishing come
with it. It is done when the contract suite runs it on a real publisher's recorded answers.
