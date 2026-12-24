# Design

## 1. `land` on a collection

A collection is landed with `land_collection`, the function `run` uses, and not with `land`. `land` would write a sample: a
snapshot that is not a delta. `StoreRaw.units(complete=False)`, which tells `run` what is held, reads back only to the last
snapshot that is not a delta, so one sample would make the next `run` forget every file and ask for all of them again (D79).

```python
collection = collection_of(spec, http, staging, files, limit=units)
if collection is not None:
    done = asyncio.run(land_collection(collection, raw))
```

So a file landed by hand is an ordinary file of its source: held, not asked for again, and published by the next `run`. A
sample of a table source is still never published.

## 2. The pause inside a comparison

`compare` waits before the browser's request for the longest pause of the hosts it is about to ask. The browser opens
all the addresses at once, one to a host, so one wait is enough. The pause is the shared client's `interval`, from
`fetch.yaml`.

## 3. Held rows

A thing kept only for the frozen pipeline is a row of "Held, and waiting" with the test that holds it. No new mechanism.
