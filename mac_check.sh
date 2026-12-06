#!/bin/bash
# Home backup for the closings check. Some district sites (all Finalsite sites and
# a couple of WordPress ones) refuse GitHub's servers but answer a home connection.
# This runs check_closings.py from a home computer and pushes status.json; the push
# starts the GitHub workflow, which keeps these results for 90 minutes and deploys.
#
# Works in its own clone (RUNNER_DIR), reset to origin/main every run, so it never
# touches a working copy someone is editing.
set -euo pipefail
export PATH="/Library/Frameworks/Python.framework/Versions/3.11/bin:/usr/local/bin:/usr/bin:/bin"
REPO="https://github.com/shellback13/nj-school-closing-index.git"
RUNNER_DIR="${RUNNER_DIR:-$HOME/.nj-closings-runner}"

echo "== $(date '+%a %b %-d %-I:%M %p') home closings check"
if [ ! -d "$RUNNER_DIR/.git" ]; then
  git clone --quiet "$REPO" "$RUNNER_DIR"
fi
cd "$RUNNER_DIR"
git fetch --quiet origin main
git reset --quiet --hard origin/main

# --if-due: every run (30 min) when snow or ice is near, every 3 hours in a quiet week
python3 check_closings.py --if-due

git add status.json
if git diff --cached --quiet; then
  echo "no change"
  exit 0
fi
git -c user.name="home-check" -c user.email="home-check@users.noreply.github.com" \
  commit --quiet -m "Closings check (home) $(date '+%a %-I:%M %p')"
for try in 1 2 3; do
  if git push --quiet origin HEAD:main; then
    echo "pushed"
    exit 0
  fi
  # The forecast bot pushed in between: put this check on top of its commit.
  git pull --quiet --rebase -X theirs origin main
done
echo "push failed" >&2
exit 1
