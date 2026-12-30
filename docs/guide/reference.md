# Reference

The published data, the promises behind it, and what each word means. The data needs nothing installed but a program that reads Parquet, such as [DuckDB](https://duckdb.org):

```sql
SELECT name, status_raw, lon, lat
FROM 'hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet'
WHERE id = 'AMA-H4RX4557EW';
```

```text title="Output"
MOUNT MORGAN | ABANDONED MINE | 150.369186 | -23.637039
```

| Page | Answers |
|---|---|
| [Data](data.md) | What is published for mine sites, and how is it read? |
| [Principles](principles.md) | What does minetl promise on access, licences and safety? |
| [Roadmap](roadmap.md) | What is built, and what comes next? |
| [Glossary](glossary.md) | What does a word mean? |
| [Contributing](../../CONTRIBUTING.md) | How is the code set up, checked and changed? |

For lookups, see also the [settings](settings.md), the [commands](cli.md) and the options of each
[connector](connectors.md).
