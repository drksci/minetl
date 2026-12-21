"""Run a minetl command on a named runtime (`runtimes:` in fetch.yaml): a machine on another network, reached by ssh.

The working tree (tracked and untracked, not ignored) is streamed over ssh as a tar into `<dir>/<branch>` on the
runtime,
`uv sync` builds its environment, and the command runs there with `MINETL_RUNTIME=<name>`, so the one HTTP client
knows which hosts it may ask (`hosts:` in fetch.yaml). Nothing is tunnelled request by request. Credentials stay on
the runtime (`~/.config/minetl/hf_token`); none is sent from here."""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Sequence

from minetl.core.http import Runtime

UV = "$HOME/.local/bin/uv"
SYNCED = (b"src/", b"catalog/", b"scripts/", b"tests/", b"pyproject.toml", b"uv.lock", b"README.md")


def run_on_runtime(name: str, runtime: Runtime, args: Sequence[str]) -> int:
    ssh = ["ssh", "-o", "BatchMode=yes", runtime.ssh]
    files = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        check=True,
    ).stdout
    # the Job needs the package, the catalogue and the lockfile; the site and the deprecated AMA code stay here
    files = b"\0".join(f for f in files.split(b"\0") if f and f.startswith(SYNCED))
    if files:
        files += b"\0"
    # a file deleted in the working tree is listed by the index but absent on disk; tar is told to skip it
    pack = subprocess.Popen(
        ["tar", "-c", "--null", "-T", "-", "--ignore-failed-read"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    dest = shlex.quote(
        f"{runtime.dir}/{branch.replace('/', '-')}"
    )  # one tree per branch: sessions do not clobber each other
    unpack = subprocess.Popen(
        [*ssh, f"mkdir -p {dest} && tar -x -C {dest}"], stdin=pack.stdout, stderr=subprocess.PIPE, text=True
    )
    assert pack.stdin is not None and pack.stdout is not None
    pack.stdin.write(files)
    pack.stdin.close()
    pack.stdout.close()
    _, err = unpack.communicate()
    pack.wait()
    if unpack.returncode != 0:
        print(f"sync to {name} failed: {(err or '').strip()[-300:]}")
        return unpack.returncode
    command = (
        f"cd {dest} && {UV} sync --quiet && MINETL_RUNTIME={shlex.quote(name)} {UV} run --quiet minetl "
        + " ".join(shlex.quote(a) for a in args)
    )
    return subprocess.run([*ssh, command], check=False).returncode
