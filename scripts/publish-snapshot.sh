#!/usr/bin/env bash
# Make the next snapshot commit for one of the public branches: another ref's tree minus the maintainer-only files, on top of
# what is public now, with the GitHub account's identity and no trailers. The working branches are never pushed: their history
# holds names and addresses. Prints the push command; pushing is a separate, manual step, and always a fast-forward.
# Usage: scripts/publish-snapshot.sh "<commit message>" [source ref, default stream-retry] [public branch, default alpha]
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
msg=${1:?commit message}; src=${2:-stream-retry}; line=${3:-alpha}
# Files that stay here: the working handoff between sessions, internal reviews, the tools for one particular unit.
EXCLUDE=(HANDOFF.md docs/design-review-2026-10-10.md docs/alpha-review.md scripts/ble_ota)
# What must not be in a snapshot, one extended regular expression a line. The list itself is private, so it is not in the tree.
words=$(git rev-parse --git-common-dir)/private-words
[ -s "$words" ] || { echo "ERROR: $words is missing: names, addresses and hosts to look for"; exit 1; }
git fetch -q github "$line"; parent=$(git rev-parse "github/$line")
GIT_INDEX_FILE=$(mktemp -u); export GIT_INDEX_FILE; trap 'rm -f "$GIT_INDEX_FILE"' EXIT
git read-tree "$src^{tree}"
git rm -rfq --cached --ignore-unmatch "${EXCLUDE[@]}"
tree=$(git write-tree)
export GIT_AUTHOR_NAME="F Rogers" GIT_COMMITTER_NAME="F Rogers"
export GIT_AUTHOR_EMAIL="1403140+auntiepickle@users.noreply.github.com" GIT_COMMITTER_EMAIL="1403140+auntiepickle@users.noreply.github.com"
new=$(git commit-tree "$tree" -p "$parent" -m "$msg")
for f in "${EXCLUDE[@]}"; do if git cat-file -e "$new:$f" 2>/dev/null; then echo "ERROR: $f is in the snapshot"; exit 1; fi; done
if git grep -n -I -i -E -f "$words" "$new" -- . | cut -c42-200; then echo "ERROR: private words in the files above"; exit 1; fi
if printf '%s' "$msg" | grep -iE -f "$words" || printf '%s' "$msg" | grep -qE '^[A-Za-z-]+: '; then echo "ERROR: a private word or a trailer line in the message"; exit 1; fi
git update-ref "refs/heads/clean/$line" "$new"
git diff --stat "$parent" "$new" | tail -1
echo "OK. To publish it:  git push github clean/$line:$line      (a release: git push github clean/$line:refs/tags/v<version>)"
