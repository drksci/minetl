"""An edition is built only from main (lead, 2026-12-22): a publishing run from a git checkout refuses unless the
checkout is the branch `main`, at `origin/main`, with a clean tree. A run with no checkout (a Hugging Face Job runs the
code bundle, which carries no `.git`) is not checked here; `minetl-bootstrap.sh bundle` checks before it uploads.
"""

from __future__ import annotations

import subprocess
from pathlib import Path


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def publish_refusal(cwd: Path) -> str | None:
    """Why this checkout may not publish an edition, or None when it may."""
    try:
        top = _git(cwd, "rev-parse", "--show-toplevel")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None  # not a checkout: the code bundle of a Hub Job
    root = Path(top)
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if branch != "main":
        return f"the checkout is on {branch!r}; editions are built only from main"
    if _git(root, "status", "--porcelain", "--untracked-files=no"):
        return "the checkout has uncommitted changes; editions are built only from a clean main"
    try:
        _git(root, "fetch", "--quiet", "origin", "main")
    except subprocess.CalledProcessError:
        return "cannot fetch origin/main to check the checkout against it"
    head, origin = _git(root, "rev-parse", "HEAD"), _git(root, "rev-parse", "origin/main")
    if head != origin:
        return f"the checkout is at {head[:7]}, not origin/main ({origin[:7]}); pull first"
    return None
