"""What a FGDC metadata record (CSDGM, the XML that goes beside a shapefile or in a data zip) says of the columns of a
table: its label where it has one, its definition and its coded values, as served."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Sequence

from minetl.connectors.ports import FIELD_ALIAS, FIELD_CODES, FIELD_DESCRIPTION

Columns = dict[str, dict[str, str]]  # column -> what is said of it (`ports.FIELD_*`)


def entities(xml: bytes) -> list[tuple[str, Columns]]:
    """Each table a record describes, by its label, with its columns; none for an XML file that is no such record."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    out: list[tuple[str, Columns]] = []
    for table in root.iter("detailed"):
        columns: Columns = {}
        for column in table.findall("attr"):
            name = (column.findtext("attrlabl") or "").strip()
            alias = (column.findtext("attalias") or "").strip()
            codes = [
                {"code": (c.findtext("edomv") or "").strip(), "name": (c.findtext("edomvd") or "").strip()}
                for c in column.findall("attrdomv/edom")
            ]
            found = {
                FIELD_ALIAS: alias if alias != name else "",
                FIELD_DESCRIPTION: (column.findtext("attrdef") or "").strip(),
                FIELD_CODES: json.dumps(codes, ensure_ascii=False) if codes else "",
            }
            if name and (kept := {k: v for k, v in found.items() if v}):
                columns[name] = kept
        if columns:
            out.append(((table.findtext("enttyp/enttypl") or "").strip(), columns))
    return out


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower())


def of_table(found: Sequence[tuple[str, Columns]], table: str) -> Columns:
    """What is said of the columns of the table of this name: by the entity of that label, which may follow a prefix
    (`<product>_<label>`), however either is punctuated, else by the only entity there is."""
    name = _plain(table)
    named = [columns for label, columns in found if label and f"_{name}".endswith(f"_{_plain(label)}")]
    if not named and len(found) == 1:
        named = [found[0][1]]
    return named[0] if named else {}
