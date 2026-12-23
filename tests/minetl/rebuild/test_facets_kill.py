"""S2 task 3.2: `run` killed once the facet files are uploaded and before the commit that would show them. The child
is this file; it kills itself at that moment, so nothing is waited for."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from minetl.runner.publish_facets import FACETS_REPO
from minetl.store.publisher import FilePublisher
from rebuild.test_cycle import World


def child(tmp: Path) -> int:
    def killed(repo: FilePublisher, *_: Any) -> None:  # in place of the replacing of HEAD, which makes a commit
        if repo.repo_id == FACETS_REPO:
            os.kill(os.getpid(), signal.SIGKILL)
            time.sleep(60)  # delivery is not immediate with several threads: nothing runs on
        real(repo, *_)

    real = FilePublisher._replace  # pyright: ignore[reportPrivateUsage]
    setattr(FilePublisher, "_replace", killed)  # noqa: B010
    return World(tmp).run()


def test_a_run_killed_between_upload_and_commit_shows_nothing_and_the_next_makes_one_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    killed = subprocess.run([sys.executable, __file__, str(tmp_path)], env=env, capture_output=True, text=True)
    assert killed.returncode == -signal.SIGKILL, killed.stderr[-4000:]
    world = World(tmp_path)
    assert list((world.facets_repo.folder / "objects").iterdir()), "the files were uploaded"
    assert world.facets_repo.head() is None, "and a reader sees none of them"

    commits: list[str] = []
    real = FilePublisher.commit

    def counted(repo: FilePublisher, *args: Any, **kw: Any) -> str:
        made = real(repo, *args, **kw)
        if repo.repo_id == FACETS_REPO:
            commits.append(made)
        return made

    monkeypatch.setattr(FilePublisher, "commit", counted)
    assert world.run() == 0, world.lines
    assert commits == [world.facets_repo.head()]


if __name__ == "__main__":
    sys.exit(child(Path(sys.argv[1])))
