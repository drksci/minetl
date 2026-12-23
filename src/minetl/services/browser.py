"""Ladder rung 3 as adapters over a real headless browser, which lets the site's own check run. `ScriptBrowser`
(`scripts/browser_fetch.mjs`) starts one browser for one download. `SessionBrowser` (`scripts/browser_session.mjs`)
keeps one for a whole run, with a session for each host, so the check runs once and the cookies stay inside the browser.

Never solves a CAPTCHA, logs in or takes credentials (AGENTS.md). A challenge page or a missing download is a
refusal."""

from __future__ import annotations

import itertools
import json
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from minetl.core.errors import RefusedError, TransientError, UpstreamError

ANSWER_CAP_S = 1800.0  # past any answer the script gives by itself: it ends a stalled transfer long before


class ScriptBrowser:
    def __init__(self, script: Path, *, timeout_s: float = 240.0) -> None:
        self._script, self._timeout = script, timeout_s

    def fetch(self, url: str, *, max_bytes: int) -> bytes:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "download"
            try:
                done = subprocess.run(
                    ["node", str(self._script), url, str(out)],
                    capture_output=True,
                    text=True,
                    timeout=self._timeout,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise RefusedError(f"the browser step did not run: {type(exc).__name__}") from None
            if done.returncode != 0 or not out.is_file():
                raise RefusedError(
                    f"the browser step got no download ({(done.stderr or '').strip().splitlines()[-1:]!r})"
                )
            if out.stat().st_size > max_bytes:
                raise RefusedError(f"the browser download is over {max_bytes} bytes")
            return out.read_bytes()


class SessionBrowser:
    """One long-lived browser process, started when first needed and ended by `close` (use it as a context manager).

    Requests to one host are one at a time, `pause_s` apart; hosts do not wait for one another. A body passes through
    a temporary file, never through the pipe. An HTML page is never taken for the file that was asked for. Errors are
    the client's own: `RefusedError` (refused, a challenge not passed, a web page, no browser here), `TransientError`
    (silence, a server error) and `UpstreamError` (any other status, 413 over `max_bytes`)."""

    def __init__(
        self,
        script: Path,
        *,
        timeout_s: float = 120.0,
        settle_s: float = 20.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """`timeout_s`: silence before a request is given up; `settle_s`: how long a web page has to become the file."""
        self._script, self._timeout, self._settle = script, timeout_s, settle_s
        self._sleep, self._clock = sleep, clock
        self._guard = threading.Lock()  # the process, its pipe and what waits on it
        self._process: subprocess.Popen[str] | None = None
        self._folder: tempfile.TemporaryDirectory[str] | None = None
        self._waiting: dict[int, tuple[threading.Event, dict[str, Any]]] = {}
        self._ids = itertools.count()
        self._hosts: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}
        self._answered: set[str] = set()
        self._missing = ""  # why there is no browser step on this machine, once known
        self._is_closed = False

    def __enter__(self) -> SessionBrowser:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def answers(self, host: str) -> bool:
        """Whether this session has already given a file from `host`."""
        return host in self._answered

    def fetch(self, url: str, *, max_bytes: int, pause_s: float, to: Path | None = None) -> bytes:
        """The body as served for `url`, query and all; with `to` it is written there and the return is empty."""
        host = urllib.parse.urlsplit(url).netloc
        with self._guard:
            lock = self._hosts.setdefault(host, threading.Lock())
        with lock:
            # the first request here follows a plain one that was refused, so it waits the whole pause
            wait = self._last.get(host, self._clock()) + pause_s - self._clock()
            if wait > 0:
                self._sleep(wait)
            try:
                out, answer = self._ask(url, max_bytes)
            finally:
                self._last[host] = self._clock()
        try:
            _judge(answer, out, host, max_bytes)
            self._answered.add(host)
            if to is None:
                return out.read_bytes()
            shutil.move(out, to)
            return b""
        finally:
            out.unlink(missing_ok=True)

    def close(self) -> None:
        with self._guard:
            self._is_closed = True
            process, self._process = self._process, None
        if process is not None:
            try:
                assert process.stdin is not None
                process.stdin.close()  # the script closes its browser and ends
                process.wait(timeout=30)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()  # the browser ends with the pipe that drives it
                process.wait()
        if self._folder is not None:
            self._folder.cleanup()
            self._folder = None

    def _ask(self, url: str, max_bytes: int) -> tuple[Path, dict[str, Any]]:
        done, answer = threading.Event(), cast("dict[str, Any]", {})
        with self._guard:
            process = self._running()
            assert self._folder is not None and process.stdin is not None
            n = next(self._ids)
            out = Path(self._folder.name) / str(n)
            self._waiting[n] = (done, answer)
            request = {"id": n, "url": url, "out": str(out), "max_bytes": max_bytes}
            request |= {"timeout_ms": int(self._timeout * 1000), "settle_ms": int(self._settle * 1000)}
            try:
                process.stdin.write(json.dumps(request) + "\n")
                process.stdin.flush()
            except OSError:
                done.set()
        done.wait(ANSWER_CAP_S)
        with self._guard:
            self._waiting.pop(n, None)
        return out, answer

    def _running(self) -> subprocess.Popen[str]:
        """The process, started if there is none. The caller holds `_guard`."""
        if self._is_closed:
            raise RefusedError("the browser step is closed")
        if self._missing:
            raise RefusedError(self._missing)
        if self._process is not None and self._process.poll() is None:
            return self._process
        try:
            process = subprocess.Popen(
                ["node", str(self._script)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
            )
            assert process.stdout is not None
            first = json.loads(process.stdout.readline() or "{}")
        except (OSError, ValueError) as exc:
            first, process = {"error": type(exc).__name__}, None
        if process is None or not first.get("ready"):
            why = first.get("error") or "the script did not start"
            self._missing = f"the browser step is not available (node, playwright-core, Chrome): {why}"
            raise RefusedError(self._missing)
        self._folder = self._folder or tempfile.TemporaryDirectory(prefix="minetl-browser-")
        self._process = process
        threading.Thread(target=self._read, args=(process,), name="minetl-browser", daemon=True).start()
        return process

    def _read(self, process: subprocess.Popen[str]) -> None:
        assert process.stdout is not None
        try:
            for line in process.stdout:
                row = json.loads(line)
                with self._guard:
                    if waiting := self._waiting.get(row["id"]):
                        waiting[1].update(row)
                        waiting[0].set()
        finally:  # the process ended: nothing that waits will be answered
            with self._guard:
                for done, _ in self._waiting.values():
                    done.set()


def _judge(answer: dict[str, Any], out: Path, host: str, max_bytes: int) -> None:
    """Raise unless the script's answer is a file."""
    kind, status = answer.get("kind"), cast("int | None", answer.get("status"))
    if kind == "too_large":
        raise UpstreamError(f"body is over {max_bytes} bytes ({host})", status=413)
    if status is not None and (status in (401, 403, 451) or (answer.get("challenge") and kind == "page")):
        raise RefusedError(f"HTTP {status} from {host} in the browser")
    if status is not None and (status in (408, 425, 429) or status >= 500):
        raise TransientError(f"HTTP {status} from {host} in the browser", status=status)
    if status is not None and status >= 400:
        raise UpstreamError(f"HTTP {status} from {host} in the browser", status=status)
    if kind == "page":
        raise RefusedError(f"{host} showed the browser a web page, not a file")
    if kind != "file" or not out.is_file():
        why = answer.get("error") or ("no answer" if answer else "the browser stopped")
        raise TransientError(f"the browser got nothing from {host}: {why}")
    with out.open("rb") as file:
        head = file.read(1024).removeprefix(b"\xef\xbb\xbf").lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")):
        raise RefusedError(f"{host} showed the browser a web page, not a file")
