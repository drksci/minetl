"""HTTP and the access ladder (SPEC-INGEST 4.3, D83).

Steps, tried in order, each attempt recorded with what the host answered:
  1 a plain request with an honest User-Agent        3 a headless Chromium with a desktop User-Agent
  2 another declared distribution of the product     4 a named tool for the host (none built yet)
  5 the owner-supplied pinned copy (the caller verifies it; see adapters/pinned.py)
One request at a time per host with a pause; retries with backoff on 429, 5xx and transport errors; a download
resumes with a Range request. No CAPTCHA solving, no logins, no credentials taken from a site's code, and TLS is
always verified (`config.tls_context` adds one pinned intermediate for the one host of D70).
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import config
from . import UA

SCRIPT = config.ROOT / "scripts" / "browser_fetch.mjs"
STEP_NAMES = {1: "plain", 2: "alternative", 3: "browser", 4: "tool", 5: "pin"}


class HttpError(Exception):
    def __init__(self, status: int | None, message: str, headers: dict | None = None):
        super().__init__(f"HTTP {status}: {message}" if status else message)
        self.status, self.headers = status, headers or {}


class PinNeeded(HttpError):
    """Steps 1 to 4 delivered nothing and no stored object matches the pin: an owner-supplied copy is needed (D83 step 5)."""


class BudgetReached(Exception):
    """The product's budget (requests, bytes, minutes) is used up (SPEC-INGEST 4.5)."""


class Budget:
    def __init__(self, requests: int, bytes: int, minutes: int, clock=time.monotonic):
        self.limit = {"requests": requests, "bytes": bytes, "minutes": minutes}
        self.used = {"requests": 0, "bytes": 0}
        self._clock, self._t0 = clock, clock()

    def check(self) -> None:
        for k in ("requests", "bytes"):
            if self.used[k] >= self.limit[k]:
                raise BudgetReached(f"{k} budget of {self.limit[k]:,} reached")
        if (self._clock() - self._t0) / 60 >= self.limit["minutes"]:
            raise BudgetReached(f"time budget of {self.limit['minutes']} minutes reached")

    def minutes(self) -> float:
        return (self._clock() - self._t0) / 60


def is_challenge(status: int | None, headers: dict) -> bool:
    """A bot challenge, not an answer: an AWS WAF challenge header, or a refusal of an ordinary request."""
    h = {k.lower(): v for k, v in (headers or {}).items()}
    return bool(h.get("x-amzn-waf-action"))


class Http:
    """Plain requests: one at a time per host, a pause between them, retries, a budget."""

    def __init__(
        self,
        budget: Budget | None = None,
        pause: float = 0.5,
        retries: int = 5,
        backoff: float = 5.0,
        timeout: int = 300,
        sleep=time.sleep,
        clock=time.monotonic,
    ):
        self.budget, self.pause, self.retries, self.backoff = budget, pause, retries, backoff
        self.timeout, self._sleep, self._clock = timeout, sleep, clock
        self._last: dict[str, float] = {}

    def _throttle(self, host: str) -> None:
        wait = self._last.get(host, 0) + self.pause - self._clock()
        if wait > 0:
            self._sleep(wait)
        self._last[host] = self._clock()

    def _open(self, url: str, headers: dict):
        req = urllib.request.Request(url, headers={"User-Agent": UA, **headers})
        return urllib.request.urlopen(req, timeout=self.timeout, context=config.tls_context(url))

    def request(self, url: str, headers: dict | None = None) -> tuple[int, dict, bytes]:
        """(status, headers, body) of a 200 or 206. Any other final status raises `HttpError`."""
        host = urllib.parse.urlsplit(url).netloc
        for attempt in range(self.retries + 1):
            if self.budget:
                self.budget.check()
            self._throttle(host)
            try:
                with self._open(url, headers or {}) as r:
                    body = r.read()
                    status, hdrs = r.status, dict(r.headers)
                if self.budget:
                    self.budget.used["requests"] += 1
                    self.budget.used["bytes"] += len(body)
                if status == 202 or is_challenge(status, hdrs):
                    raise HttpError(status, "bot challenge", hdrs)
                return status, hdrs, body
            except urllib.error.HTTPError as e:
                if self.budget:
                    self.budget.used["requests"] += 1
                if e.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    self._backoff(attempt, f"HTTP {e.code}")
                    continue
                raise HttpError(e.code, e.reason, dict(e.headers)) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                if attempt < self.retries:
                    self._backoff(attempt, type(e).__name__)
                    continue
                raise HttpError(None, f"{type(e).__name__}: {e}") from None
        raise AssertionError

    def _backoff(self, attempt: int, why: str) -> None:
        delay = self.backoff * 2**attempt
        print(f"  retry {attempt + 1} after {why}, in {delay:g}s", file=sys.stderr)
        self._sleep(delay)

    def get_bytes(self, url: str, params: dict | None = None) -> bytes:
        if params:
            url = f"{url}{'&' if '?' in url else '?'}{urllib.parse.urlencode(params)}"
        return self.request(url)[2]

    def get_json(self, url: str, params: dict | None = None) -> dict:
        return json.loads(self.get_bytes(url, params))

    def download(self, url: str, dest: pathlib.Path) -> int:
        """Stream a file to `dest`, resuming a partial `dest.part` with a Range request. Returns the size."""
        part = dest.with_name(dest.name + ".part")
        host = urllib.parse.urlsplit(url).netloc
        for attempt in range(self.retries + 1):
            if self.budget:
                self.budget.check()
            self._throttle(host)
            have = part.stat().st_size if part.exists() else 0
            try:
                with self._open(url, {"Range": f"bytes={have}-"} if have else {}) as r:
                    if r.status == 202 or is_challenge(r.status, dict(r.headers)):
                        raise HttpError(r.status, "bot challenge", dict(r.headers))
                    resumed = r.status == 206 and have
                    with open(part, "ab" if resumed else "wb") as f:
                        shutil.copyfileobj(r, f, 1 << 20)
                size = part.stat().st_size
                if self.budget:
                    self.budget.used["requests"] += 1
                    self.budget.used["bytes"] += size
                part.replace(dest)
                return size
            except urllib.error.HTTPError as e:
                if e.code == 416 and part.exists():  # the partial file is already whole
                    part.replace(dest)
                    return dest.stat().st_size
                if e.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    self._backoff(attempt, f"HTTP {e.code}")
                    continue
                raise HttpError(e.code, e.reason, dict(e.headers)) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                if attempt < self.retries:
                    self._backoff(attempt, type(e).__name__)
                    continue
                raise HttpError(None, f"{type(e).__name__}: {e}") from None
        raise AssertionError


def browser_fetch(url: str, dest: pathlib.Path, timeout: int = 400) -> None:
    """Step 3, behind one function: scripts/browser_fetch.mjs. Raises HttpError when the browser gets nothing.
    Exercised only in the workflow and by hand, never in unit tests (they replace this function)."""
    if shutil.which("node") is None:
        raise HttpError(None, "node is not installed")
    try:
        r = subprocess.run(["node", str(SCRIPT), url, str(dest)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise HttpError(None, f"browser step timed out after {timeout}s") from None
    if r.returncode != 0 or not dest.exists():
        last = (r.stderr.strip().splitlines() or ["no output"])[-1][:200]
        raise HttpError(None, f"browser step failed: {last}")


class Ladder:
    """Fetch one file through the steps. `attempts` is the record that goes into the manifest."""

    def __init__(self, http: Http, browser=browser_fetch):
        self.http, self.browser = http, browser
        self.attempts: list[dict] = []

    def _note(self, step: int, url: str, ok: bool, status: int | None = None, note: str = "") -> None:
        self.attempts.append(
            {
                "step": step,
                "how": STEP_NAMES[step],
                "host": urllib.parse.urlsplit(url).netloc,
                "ok": ok,
                "status": status,
                "note": note,
            }
        )

    def fetch_file(
        self, url: str, *, alternatives: tuple[str, ...] = (), start: int = 1, tool: str | None = None
    ) -> tuple[bytes, int]:
        """(bytes, step used). Raises HttpError when steps 1 to 4 all fail; the caller then tries step 5, the pin."""
        with tempfile.TemporaryDirectory(prefix="ama-acquire-") as tmp:
            dest = pathlib.Path(tmp) / "download"
            if start <= 1:
                try:
                    return self._plain(url, dest, 1), 1
                except HttpError as e:
                    self._note(1, url, False, e.status, str(e)[:120])
            if start <= 2:
                for alt in alternatives:
                    try:
                        return self._plain(alt, dest, 2), 2
                    except HttpError as e:
                        self._note(2, alt, False, e.status, str(e)[:120])
            if start <= 3:
                try:
                    self.browser(url, dest)
                    data = dest.read_bytes()
                    self._note(3, url, True, 200, f"{len(data)} bytes")
                    return data, 3
                except HttpError as e:
                    self._note(3, url, False, e.status, str(e)[:120])
            if start <= 4 and tool:
                self._note(4, url, False, None, f"named tool {tool!r} is not built")
        raise HttpError(None, "steps 1 to 4 failed")

    def _plain(self, url: str, dest: pathlib.Path, step: int) -> bytes:
        self.http.download(url, dest)
        data = dest.read_bytes()
        self._note(step, url, True, 200, f"{len(data)} bytes")
        return data
