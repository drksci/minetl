# Design

## Context

`fill` builds a client for each source (`http(backoff)`), and `services/http.Client` keeps the lock, the time of the last
request and the counts of each host inside itself. `source-coverage` 1.2 moves `backoff` and `limits` out of `options`
into one declaration (`SourceSettings`) that refuses an unknown key.

## Goals / Non-Goals

**Goals:** each setting that is accepted does something; each count that is published is a count.

**Non-Goals:** automatic tuning of requests, more than one request at a time to a host, a new HTTP client.

## Decisions

### 1. Unused settings are deleted, not wired

| Setting | Today | Proposed |
|---|---|---|
| `backoff.pause_s` | the client uses `fetch.yaml` whenever it is loaded, which the runner always does | delete: a pause belongs to a host, not to one of its sources |
| `limits.requests_per_host`, and the constants `DEFAULT_REQUESTS_PER_HOST` and `MAX_REQUESTS_PER_HOST` | read by nothing; a host gets one request at a time | delete: one at a time is the polite default and nothing needs more |
| `limits.page_rows` | read by nothing | delete: `page_size` is the option that does this |
| `limits.cpu_workers` | read by nothing | delete |
| `limits.buffer_units`, `limits.max_scratch_bytes` | used by `run`; ignored by `check` and `land` | keep, and pass them in all three |

Wiring them would add behaviour no source has asked for. With `SourceSettings`, a deleted key is refused by name.

### 2. The pause of a host is shared; the client is not

A client for each source stays, because `backoff` is a source's. The lock and the time of the last request move into one
small object that `fill` makes once and gives to every client:

```python
class Pace:                       # services/http.py: the lock and the last request of each host
    def lock(self, host: str) -> threading.Lock: ...
    last: dict[str, float]

Client(..., pace: Pace | None = None)   # None: its own, as today
```

*Alternative:* one client for the whole run, with `backoff` given to each request. It changes the port every connector
uses, so it is not the simplest.

### 3. The counts come from the client

`Client.stats()` already counts requests and retries by host, retries and refusals included. With a client for each
source, their sum when the attempt ends is that attempt's count. `Recording.request_count` counts only calls that
succeeded, so it is not used, and is deleted if nothing else reads it.

### 4. `attempts`

`client_arguments()` gives `retries = attempts - 1`. Where a connector asks for fewer retries (the ArcGIS pages ask
for two, because a failed page is halved), the smaller of the two holds, so `attempts: 1` is one request everywhere.

## Risks / Trade-offs

- **One request fewer to a publisher that is failing.** It is what the setting says, and the next run tries again.
- **Two workers in the same files.** The tasks that touch what `source-coverage` changes wait for its merge.
