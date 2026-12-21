"""Portal download links for Queensland (GSQ Open Data Portal) report files. Standard library only.

The CKAN API lists report files as raw S3 URLs. Raw URLs are unsigned and answer 403.
The portal signs the request: its download link answers 302 to the same object with a
temporary signature. `portal_link` builds that link from the raw URL; the raw URL stays
as provenance, the portal link is the locator (`resource_links`).

Rule: take everything after ".amazonaws.com/" in the raw URL, put "/" in front, and URL-encode
it twice. For the common raw shape ("Report%2f8891%2fDocument%2f1%2fx.tif") this is exactly
"%252F" + the path with each %2f replaced by %25252f. The second shape (literal "/" in the
path, host "s3-ap-southeast-2") encodes to %252F; the API's own `download_url` agrees with
this rule on every resource sampled (docs/qld-report-files.md).

OCR .docx and map-collection resources already come from the API as portal links; those are
returned unchanged. scripts/qld_file_check.py carries a copy of `portal_link`; a test keeps
the two identical.
"""

from __future__ import annotations

from urllib.parse import quote, urlsplit

PORTAL_HOST = "geoscience.data.qld.gov.au"
_PORTAL = "https://" + PORTAL_HOST + "/data/dataset/{ds}/resource/{rs}/download/{path}"


def portal_link(dataset_id: str, resource_id: str, raw_url: str) -> str:
    """Portal download link for a report-file URL; a portal URL comes back unchanged."""
    parts = urlsplit(raw_url)
    if parts.scheme == "https" and parts.hostname == PORTAL_HOST:
        return raw_url
    host = parts.hostname or ""
    marker = ".amazonaws.com/"
    if parts.scheme != "https" or not host.endswith(".amazonaws.com") or marker not in raw_url:
        raise ValueError(f"not a portal or S3 URL: {raw_url[:80]!r}")
    for name, value in (("dataset_id", dataset_id), ("resource_id", resource_id)):
        if not value or any(c in value for c in "/?#% "):
            raise ValueError(f"bad {name}: {value!r}")
    path = raw_url.split(marker, 1)[1]
    if not path or "?" in path or "#" in path:
        raise ValueError(f"S3 URL has no plain object path: {raw_url[:80]!r}")
    return _PORTAL.format(ds=dataset_id, rs=resource_id, path=quote(quote("/" + path, safe=""), safe=""))


def resource_links(dataset_id: str, resource: dict) -> dict:
    """{'raw_url': provenance, 'portal_link': locator} for one CKAN resource dict.

    A resource whose API URL is already a portal link has no separate raw URL (None).
    """
    url = resource.get("url") or ""
    link = portal_link(dataset_id, resource["id"], url)
    return {"raw_url": None if link == url else url, "portal_link": link}
