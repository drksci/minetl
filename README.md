# AMA: Abandoned Mines Atlas

A harmonised open dataset of legacy mine sites in Australia (closed, abandoned or
rehabilitated), built from state and federal open data. The data lives in this
repository as Parquet; there is no database or server.

```
uv sync
uv run python -m ama.fetch && uv run python -m ama.pipeline && uv run python -m ama.gold
uv run python -c "import duckdb; print(duckdb.sql(\"select status, count(*) from 'data/gold/sites.parquet' group by all\"))"
python3 -m http.server -d site 8000   # explorer at http://localhost:8000/
```

- [docs/SPEC.md](docs/SPEC.md): architecture, schemas, UX, rules. Start here.
- [docs/SOURCES.md](docs/SOURCES.md): sources and licences.
- [docs/OPTIONS.md](docs/OPTIONS.md): the options considered.
- [docs/DELEGATION.md](docs/DELEGATION.md): task breakdown.

One source (South Australia) is built so far. Source data is CC BY 4.0; see SOURCES.md
for attribution. Old mine workings are dangerous and recorded positions can be wrong:
this dataset is not for navigation or safety decisions.
