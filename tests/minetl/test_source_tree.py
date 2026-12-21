import subprocess
from pathlib import Path

from minetl.jobs.source_tree import publish_refusal


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def make(tmp: Path) -> Path:
    origin, work = tmp / "origin.git", tmp / "work"
    git(tmp, "init", "--quiet", "--bare", "-b", "main", str(origin))
    git(tmp, "clone", "--quiet", str(origin), str(work))
    git(work, "config", "user.email", "t@example.invalid")
    git(work, "config", "user.name", "t")
    (work / "a.txt").write_text("a\n")
    git(work, "add", "a.txt")
    git(work, "commit", "--quiet", "-m", "a")
    git(work, "push", "--quiet", "origin", "main")
    return work


def test_a_clean_main_at_origin_may_publish(tmp_path: Path) -> None:
    assert publish_refusal(make(tmp_path)) is None


def test_another_branch_a_dirty_tree_or_an_unpushed_commit_may_not(tmp_path: Path) -> None:
    work = make(tmp_path)
    (work / "a.txt").write_text("b\n")
    assert "uncommitted" in (publish_refusal(work) or "")
    git(work, "commit", "--quiet", "-am", "b")
    assert "not origin/main" in (publish_refusal(work) or "")
    git(work, "checkout", "--quiet", "-b", "nnc")
    assert "'nnc'" in (publish_refusal(work) or "")


def test_no_checkout_is_not_checked(tmp_path: Path) -> None:
    assert publish_refusal(tmp_path) is None
