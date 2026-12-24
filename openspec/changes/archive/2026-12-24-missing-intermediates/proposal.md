# Proposal

## Why

Four servers send their own certificate without the intermediate that signed it, so verification fails and their
sources cannot be read. D70 allowed for one such host. The owner has now allowed the missing public certificate for
these four (D179).

The mechanism also reached further than D70 said. The certificate stayed trusted when a listed host redirected to
another one, and Python 3.13 accepted it with no root above it.

## What Changes

- The trust of a connection is chosen by the host it goes to, redirects included, and the chain of a listed host must
  end at a public root, for which it has the roots of `certifi` beside the system store. This is merged first, alone.
- Peru's and Morocco's hosts are listed, with their intermediate certificate from Sectigo.
- `pe_ingemmet_geocatmin` is read. `ma_onhym_mining` is read, and `ma_onhym_promotion` beside it.

## Capabilities

### Modified Capabilities

- `landing`: what a listed intermediate certificate is trusted for.

## Impact

`services/http.py`, which the frozen pipeline shares: D172 allows the security fix, and no line of `jobs`, `sources` or
`facets` changes. `catalog/minetl/fetch.yaml`, `catalog/certs`, three catalogue entries.

## Approval

Approved by the architect on 2026-12-24, on the owner's answer in D179.
