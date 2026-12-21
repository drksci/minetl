"""Site keys: the publisher's occurrence number, its normal form, and the registry id minted from it (SPEC-IDS).

Ported from AMA's `fetch._int_text` and `gold.ama_id` (D162: minetl imports nothing from `ama`). Registry ids keep
AMA's form, `AMA-` and ten base-32 characters, and are not re-minted (IDENTIFIERS.md section 2).
"""

from __future__ import annotations

import base64
import hashlib
import re

SITE_ID_RE = re.compile(r"^AMA-[A-Z2-7]{10}$")


def int_text(value: object) -> str | None:
    """`native_id_normalise: int_text`: "036271", 36271 and 36271.0 are one key; a non-number stays as trimmed text."""
    if value is None:
        return None
    text = str(value).strip()
    try:
        return str(int(float(text)))
    except ValueError:
        return text or None


def site_id(site_uid: str) -> str:
    """The registry id of the site whose anchor record is `site_uid`, e.g. `au_qld_minocc:37000`."""
    digest = hashlib.sha1(site_uid.encode()).digest()
    return "AMA-" + base64.b32encode(digest).decode()[:10]
