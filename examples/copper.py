# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb"]
# ///
"""One metal in the official registers of six countries, each in its own words."""

import duckdb

SOURCE = "hf://datasets/drksci/minetl-source/tables"

# %% Look
# Every register is kept as its publisher made it, so each has a column of its own for
# the metal, and a word of its own for copper. This list was made by opening the
# tables. For six it is easy to do by hand. For hundreds it is not, which is why there
# is a unify layer.
REGISTERS = [
    ("Brazil", "br_sgb_mineral_occurrences/data", "SUBSTANCIAS", "cobre"),
    ("Chile", "cl_sernageomin_tailings/data", "RECURSO", "cobre"),
    ("Greenland", "gl_mineral_occurrences/data", "main_commodity", "copper"),
    (
        "Norway",
        "no_ngu_mineral_resources/malmregistrering",
        "ressursUndertype",
        "kobber",
    ),
    ("Spain", "es_igme_mineral_indications/data", "Sustancia", "cobre"),
    ("Australia", "au_nat_occurrences/data", "commodity", "copper"),
]

# %% Count
# One question, put six times. Only the names change: the table, the column and the
# word.
print(f"{'country':10} {'column':18} {'word':7} {'records':>8} {'of':>7}")
for country, table, column, word in REGISTERS:
    found, rows = duckdb.execute(
        f"""SELECT count(*) FILTER (contains(lower("{column}"), ?)), count(*)
            FROM '{SOURCE}/{table}/*.parquet'""",
        [word],
    ).fetchall()[0]
    print(f"{country:10} {column:18} {word:7} {found:8,} {rows:7,}")
