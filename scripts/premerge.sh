#!/bin/sh
# Run right before merging a pull request (AGENTS.md rule 9): fails unless this branch contains origin/main, so a
# squash merge cannot put back older versions of files that changed on main since the branch was cut (#155 did).
# Prints the files the branch changes (they must be only the ones its work names) and, for each, the commits main
# gained on it since the branch was cut: check that the branch's version still holds every one of those changes, as a
# conflict resolved the wrong way drops them without any other sign.
set -eu
git fetch --quiet origin main

# Where the branch was cut. After a rebase the merge base is origin/main itself and says nothing, so take the older of
# two marks a rebase keeps: the branch's first reflog entry, and main as it stood when the branch's oldest commit was
# authored. Too early only lists more commits.
point=$(git merge-base origin/main HEAD)
branch=$(git symbolic-ref --quiet --short HEAD || true)
if [ -n "$branch" ]; then
  created=$(git reflog show --format=%H "refs/heads/$branch" -- | tail -n 1)
  [ -z "$created" ] || point=$(git merge-base "$point" "$created")
fi
authored=$(git log --format=%at origin/main..HEAD | sort -n | head -n 1)
if [ -n "$authored" ]; then
  then_main=$(git rev-list -1 --before="@$authored" origin/main)
  [ -z "$then_main" ] || point=$(git merge-base "$point" "$then_main")
fi

echo "premerge: the branch changes:"
git diff --stat origin/main...HEAD
echo "premerge: commits on main to those files since the branch was cut ($(git rev-parse --short "$point")):"
git diff --no-renames --name-only origin/main...HEAD | {
  found=0
  while IFS= read -r file; do
    commits=$(git log --format='    %h %s' "$point..origin/main" -- "$file")
    [ -n "$commits" ] || continue
    printf '  %s\n%s\n' "$file" "$commits"
    found=1
  done
  [ "$found" = 1 ] || echo "  none"
}

if ! git merge-base --is-ancestor origin/main HEAD; then
  behind=$(git rev-list --count HEAD..origin/main)
  echo "premerge: this branch is $behind commits behind origin/main. Rebase (git rebase origin/main), test, push, run this again, then merge." >&2
  exit 1
fi
echo "premerge: up to date with origin/main."
