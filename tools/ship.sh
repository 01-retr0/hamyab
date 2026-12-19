#!/usr/bin/env bash
# Commit everything and push. GitHub does the rest (tests, version, build, release notes).
#   tools/ship.sh                      -> writes the commit message for you
#   tools/ship.sh "feat: new filter"   -> uses your message
# Message prefixes decide the version: "feat:" = minor, "fix:" = patch, "type!:" = major.
# Add [skip release] to the message to push without publishing a release.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
git add -A
if git diff --cached --quiet; then
  echo "Nothing to commit."
  exit 0
fi
if [ "$#" -gt 0 ]; then
  message="$*"
else
  areas=$(git diff --cached --name-only | awk -F/ 'NF > 1 { print $1; next } { print "root" }' | sort -u | paste -sd, - | sed 's/,/, /g')
  count=$(git diff --cached --name-only | wc -l | tr -d ' ')
  noun=files; [ "$count" = 1 ] && noun=file
  message="update: ${areas} (${count} ${noun})"
fi
git commit -m "$message"
git push
