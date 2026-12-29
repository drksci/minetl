# Extend

Most new publishers need no code: a few lines of settings name the address and the protocol. A protocol that is not read yet
needs a connector, which is one Python class on minetl's own base classes. This is a whole new publisher:

```yaml title="catalog/sources/xx.yaml"
xx_acme_houses:
  country: XX
  url: https://maps.acme.example/arcgis/rest/services/Houses/MapServer/0
  kind: arcgis
```

One command says whether it works. It asks the server for one record, and stores nothing:

```sh
python -m minetl.runner check xx_acme_houses
```

[Publisher](examples/publisher.md) does the same with a real server, step by step.

| You have | Go to |
|---|---|
| a publisher whose protocol is read already | [Catalogue](catalogue.md) |
| a protocol, and want to know if it is | [Connectors](connectors.md) |
| a protocol that is not | [Plugins](plugins.md), with three complete examples |
| a connector, and need one method or type | [Interface](interface.md) |
