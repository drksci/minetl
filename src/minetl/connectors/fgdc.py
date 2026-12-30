"""What a FGDC metadata record (CSDGM, the XML that goes beside a shapefile or in a data zip) says of the columns of a
table: its label where it has one, its definition and its coded values, as served."""

from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Collection, Sequence

from minetl.connectors.ports import FIELD_ALIAS, FIELD_CODES, FIELD_DESCRIPTION

Columns = dict[str, dict[str, str]]  # column -> what is said of it (`ports.FIELD_*`)
_log = logging.getLogger(__name__)


def entities(xml: bytes) -> list[tuple[str, Columns]]:
    """Each table a record describes, by its label, with its columns; none for an XML file that is no such record, nor
    for one in an encoding that cannot be read, which is logged."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    except (ValueError, LookupError) as e:  # a multi-byte or an unknown encoding
        _log.warning("an XML record beside the data cannot be read, so its words are left out: %s", e)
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


def _names(label: str, table: str) -> bool:
    """Whether a label is the table's name, or its end, however either is punctuated."""
    return f"_{_plain(table)}".endswith(f"_{_plain(label)}")


def of_table(found: Sequence[tuple[str, Columns]], table: str, others: Collection[str]) -> Columns:
    """What is said of the columns of the table of this name, `others` being the other tables of the zip: by the entity
    of that label; else by the one of the longest label that ends the name (`<product>_<label>`) and is not another
    table's name; else by the only entity there is, when its label names none of the others."""
    named = [columns for label, columns in found if _plain(label) == _plain(table)]
    if not named:
        taken = {_plain(o) for o in others}
        ends = [e for e in found if e[0] and _names(e[0], table) and _plain(e[0]) not in taken]
        named = [columns for _, columns in sorted(ends, key=lambda e: -len(_plain(e[0])))]
    if not named and len(found) == 1 and not (found[0][0] and any(_names(found[0][0], o) for o in others)):
        named = [found[0][1]]
    return named[0] if named else {}
