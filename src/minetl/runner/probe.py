"""`probe <url>`: one look at an address by hand, through the shared client, so a person's or an agent's curiosity is
as polite as a fill. One request, never retried. A host that has failed `STOP_AFTER` times in a day with no answer in
between is not asked again that day; the count is kept in the work folder, so it holds from one command to the next.

`probe --compare <source|url>...` tells a blocked source from one that is down or that only our client cannot read
(AGENTS.md, D175): each host is asked once by the shared client and once by an ordinary headless Chrome, after a control
address that must answer both. The browser asks a host only after the shared client's pause for it. Every answer is a
line of the same file, with the verdict, and each publisher's line names the control that passed."""

from __future__ import annotations

import json
import re
import subprocess
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import AwareDatetime, TypeAdapter

from minetl.connectors.ports import HttpClient
from minetl.contracts import ErrorClass
from minetl.contracts.states import Named
from minetl.core.errors import MinetlError, RefusedError, TransientError
from minetl.core.http import HttpResponse
from minetl.core.lines import read_lines
from minetl.services.http import Client

STOP_AFTER = 3
WINDOW = timedelta(days=1)
MAX_BYTES = 16 * 1024 * 1024
FILE = "probes.jsonl"
CONTROL = "https://huggingface.co/robots.txt"  # steady, open to all, and no publisher's server
TIMEOUT_S = 20.0


class LookKind(Named):
    """What one arm of a comparison got."""

    OK = "ok"
    REFUSED = "refused"
    DOWN = "down"
    SILENT = "silent"
    OTHER = "other"


class Verdict(Named):
    """What a comparison of the two arms says of an address."""

    WORKS = "works"
    OUR_CLIENT = "our client"
    NO_ANSWER = "no answer"
    DOWN = "down"
    OTHER_ANSWER = "other answer"
    REFUSED = "refused"


class HostRestingError(RuntimeError):
    """This host failed too often in the last day to be asked again."""


@dataclass(frozen=True)
class _Outcome:
    """What a line of the log says of a host; it may say more."""

    host: str
    at: AwareDatetime
    ok: bool


_OUTCOME = TypeAdapter(_Outcome)


def _failures(log: Path, host: str, now: datetime) -> int:
    """Failures of a host in the window since it last answered."""
    count = 0
    for said in read_lines(log, _OUTCOME.validate_json)[0]:
        if said.host == host and now - said.at < WINDOW:
            count = 0 if said.ok else count + 1
    return count


def refuse_resting(url: str, work: Path, at: datetime) -> None:
    """Raise when the host of `url` has failed too often in the last day to be asked again."""
    host = urllib.parse.urlsplit(url).netloc
    if (failed := _failures(work / FILE, host, at)) >= STOP_AFTER:
        raise HostRestingError(f"{host} failed {failed} times in the last day; leave it alone")


def note_check(url: str, work: Path, error_class: str | None) -> None:
    """Record for `url`'s host how checking a source there went: only a silence or a refusal is the host's failure."""
    is_ok = error_class not in (ErrorClass.TRANSIENT, ErrorClass.REFUSED)
    note_outcome(url, work, datetime.now(UTC), is_ok=is_ok)


def note_outcome(url: str, work: Path, at: datetime, *, is_ok: bool) -> None:
    """Record whether the host of `url` answered."""
    work.mkdir(parents=True, exist_ok=True)
    with (work / FILE).open("a") as f:
        f.write(json.dumps({"host": urllib.parse.urlsplit(url).netloc, "at": at.isoformat(), "ok": is_ok}) + "\n")


def probe(
    url: str,
    http: HttpClient,
    work: Path,
    *,
    to: Path | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> HttpResponse:
    """One GET, not made to a resting host, and recorded. A download `to` a file has no size limit."""
    at = now()
    refuse_resting(url, work, at)
    ok = False
    try:
        reply = http.get(url, retries=0, max_bytes=None if to else MAX_BYTES, to=to)
        ok = True
        return reply
    finally:
        note_outcome(url, work, at, is_ok=ok)


@dataclass(frozen=True)
class Look:
    """What one arm got: `kind` is a `LookKind`; down is a server error, other a 404 or a certificate."""

    kind: str
    status: int | None = None
    content_type: str = ""
    server: str = ""
    detail: str = ""


@dataclass(frozen=True)
class Comparison:
    url: str
    verdict: str  # a `Verdict`
    client: Look
    browser: Look


Browser = Callable[[Sequence[str]], Mapping[str, Look]]
_SILENT = re.compile(r"Timeout|ERR_(TIMED_OUT|CONNECTION_|EMPTY_RESPONSE|NAME_NOT_RESOLVED|ADDRESS_UNREACHABLE)")
# Two arms that fail differently prove no more than the weaker of the two: the first of these that either arm gave.
_VERDICTS = {
    LookKind.SILENT: Verdict.NO_ANSWER,
    LookKind.DOWN: Verdict.DOWN,
    LookKind.OTHER: Verdict.OTHER_ANSWER,
    LookKind.REFUSED: Verdict.REFUSED,
}


def kind_of(status: int | None, headers: Mapping[str, str], error: str) -> LookKind:
    if status is None:
        return LookKind.SILENT if _SILENT.search(error) else LookKind.OTHER
    if status in (401, 403, 451) or "x-amzn-waf-action" in headers or headers.get("cf-mitigated") == "challenge":
        return LookKind.REFUSED
    if status in (408, 425, 429) or status >= 500:
        return LookKind.DOWN
    return LookKind.OK if status < 400 else LookKind.OTHER


def verdict(client: Look, browser: Look) -> str:
    if client.kind == LookKind.OK:
        return Verdict.WORKS
    if browser.kind == LookKind.OK:
        return Verdict.OUR_CLIENT
    return next(name for kind, name in _VERDICTS.items() if kind in (client.kind, browser.kind))


def client_look(url: str, http: HttpClient) -> Look:
    try:
        reply = http.get(url, retries=0, max_bytes=MAX_BYTES)
    except MinetlError as exc:
        text = str(exc)
        found = re.search(r"\bHTTP (\d{3})\b", text)
        status = int(found[1]) if found else getattr(exc, "status", None)
        if status == 413 and not found:  # it answered, with more than a look needs
            return Look(LookKind.OK, detail=text)
        if isinstance(exc, RefusedError):
            return Look(LookKind.REFUSED, status, detail=text)
        return Look(kind_of(status, {}, "Timeout" if isinstance(exc, TransientError) else text), status, detail=text)
    return Look(LookKind.OK, reply.status, reply.headers.get("content-type", ""), reply.headers.get("server", ""))


def chrome(script: Path, *, timeout_s: float = TIMEOUT_S) -> Browser:
    """`scripts/browser_look.mjs` for a list of addresses. Needs `node`, and `playwright-core` on NODE_PATH."""

    def look(urls: Sequence[str]) -> Mapping[str, Look]:
        command = ["node", str(script), str(int(timeout_s * 1000)), *urls]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=timeout_s + 20, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {url: Look(LookKind.OTHER, detail=f"the browser did not run: {type(exc).__name__}") for url in urls}
        out: dict[str, Look] = {}
        for row in map(json.loads, done.stdout.splitlines()):
            headers, status, error = row["headers"], row["status"], row["error"]
            kind = kind_of(status, headers, error)
            out[row["url"]] = Look(
                kind, status, headers.get("content-type", ""), headers.get("server", ""), "" if status else error
            )
        error = (done.stderr.strip().splitlines() or ["no output"])[0]
        return {url: out.get(url, Look(LookKind.OTHER, detail=f"the browser did not run: {error}")) for url in urls}

    return look


def compare(
    urls: Sequence[str],
    http: Client,
    browser: Browser,
    work: Path,
    *,
    control: str = CONTROL,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> list[Comparison]:
    """The control first, alone, so a fault on our side asks nothing of a publisher; then every host at once."""
    log, at = work / FILE, now()
    hosts = [urllib.parse.urlsplit(url).netloc for url in (control, *urls)]
    if twice := sorted({h for h in hosts if hosts.count(h) > 1}):
        raise ValueError(f"one address a host: {', '.join(twice)}")
    # a comparison is two requests, and both may fail
    if resting := [h for h in hosts if _failures(log, h, at) + 2 > STOP_AFTER]:
        raise HostRestingError(f"failed too often in the last day for two more requests: {', '.join(resting)}")

    def both(some: Sequence[str], passed: Mapping[str, str]) -> list[Comparison]:
        with ThreadPoolExecutor(len(some)) as pool:
            asked = {url: pool.submit(client_look, url, http) for url in some}
            ours = {url: look.result() for url, look in asked.items()}
        with ExitStack() as turns:  # the browser's requests are turns of each host, like any other of the command
            for host in (urllib.parse.urlsplit(url).netloc for url in some):
                turns.enter_context(http.turn(host))
            theirs = browser(some)
        out = [Comparison(url, verdict(ours[url], theirs[url]), ours[url], theirs[url]) for url in some]
        work.mkdir(parents=True, exist_ok=True)
        with log.open("a") as f:
            for c in out:
                for arm, look in (("client", c.client), ("browser", c.browser)):
                    row = {
                        "host": urllib.parse.urlsplit(c.url).netloc,
                        "at": at.isoformat(),
                        "ok": look.kind == LookKind.OK,
                    }
                    row |= {"url": c.url, "arm": arm, "verdict": c.verdict, **passed, **asdict(look)}
                    f.write(json.dumps(row) + "\n")
        return out

    [first] = both([control], {})
    if (first.client.kind, first.browser.kind) != (LookKind.OK, LookKind.OK):
        raise MinetlError(
            f"the control did not pass, so nothing else was asked: client {first.client}, browser {first.browser}"
        )
    return [first, *(both(urls, {"control_passed": control}) if urls else [])]
