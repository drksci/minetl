"""Ladder rung 3 as an adapter: `scripts/browser_fetch.mjs` (a real headless browser; the site's own check runs).

Never solves a CAPTCHA, logs in or takes credentials (AGENTS rule 6). A challenge page or a missing download is a
refusal."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from minetl.core.errors import RefusedError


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
