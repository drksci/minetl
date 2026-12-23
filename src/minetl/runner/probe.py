"""`probe <url>`: one look at an address by hand, through the shared client, so a person's or an agent's curiosity is
as polite as a fill. One request, never retried. A host that has failed `STOP_AFTER` times in a day with no answer in
between is not asked again that day; the count is kept in the work folder, so it holds from one command to the next."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from minetl.connectors.ports import HttpClient
from minetl.core.http import HttpResponse

STOP_AFTER = 3
WINDOW = timedelta(days=1)
MAX_BYTES = 16 * 1024 * 1024
FILE = "probes.jsonl"


class HostRestingError(RuntimeError):
    """This host failed too often in the last day to be asked again."""


def _failures(log: Path, host: str, now: datetime) -> int:
    """Failures of a host in the window since it last answered."""
    count = 0
    for line in log.read_text().splitlines() if log.is_file() else []:
        row = json.loads(line)
        if row["host"] == host and now - datetime.fromisoformat(row["at"]) < WINDOW:
            count = 0 if row["ok"] else count + 1
    return count


def probe(
    url: str, http: HttpClient, work: Path, *, now: Callable[[], datetime] = lambda: datetime.now(UTC)
) -> HttpResponse:
    log, host, at = work / FILE, urllib.parse.urlsplit(url).netloc, now()
    if (failed := _failures(log, host, at)) >= STOP_AFTER:
        raise HostRestingError(f"{host} failed {failed} times in the last day; leave it alone")
    ok = False
    try:
        reply = http.get(url, retries=0, max_bytes=MAX_BYTES)
        ok = True
        return reply
    finally:
        work.mkdir(parents=True, exist_ok=True)
        with log.open("a") as f:
            f.write(json.dumps({"host": host, "at": at.isoformat(), "ok": ok}) + "\n")
