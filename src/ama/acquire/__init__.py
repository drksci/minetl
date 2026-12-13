"""Acquire (SPEC-INGEST section 4): products, adapters, the access ladder, evidence and manifests.

    catalog   load and validate catalog/products/<cc>.yaml
    ladder    HTTP with the access ladder (D83): throttle, retries, budget, step record
    adapters  discover(product) and fetch(product, table) for each kind of product
    evidence  content-addressed objects through the Store port, layer `evidence`
    manifest  data/manifests/products/<product>.json
"""
UA = "ama-mirror/0.1 (+https://github.com/drksci/ama)"
