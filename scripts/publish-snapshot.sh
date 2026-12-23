#!/usr/bin/env bash
# Make the next snapshot commit on the `publish` branch from master's tree (or another ref's), minus the maintainer-only files,
# with the GitHub account's identity and no trailers. Prints the new commit; pushing is a separate, manual step:
#   git push github publish:main            (always a fast-forward)
# Usage: scripts/publish-snapshot.sh "<commit message>" [source ref, default master]
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
msg=${1:?commit message}; src=${2:-master}
# Files that stay in master only: the working handoff between sessions and internal reviews.
EXCLUDE=(HANDOFF.md docs/design-review-2026-10-10.md docs/alpha-review.md)
export GIT_INDEX_FILE; GIT_INDEX_FILE=$(mktemp); trap 'rm -f "$GIT_INDEX_FILE"' EXIT
git read-tree "$src^{tree}"
git rm -q --cached --ignore-unmatch "${EXCLUDE[@]}"
tree=$(git write-tree)
ident_name="F Rogers"; ident_mail="1403140+auntiepickle@users.noreply.github.com"
new=$(GIT_AUTHOR_NAME="$ident_name" GIT_AUTHOR_EMAIL="$ident_mail" GIT_COMMITTER_NAME="$ident_name" GIT_COMMITTER_EMAIL="$ident_mail" \
      git commit-tree "$tree" -p publish -m "$msg")
git update-ref refs/heads/publish "$new"
echo "publish -> $new"
git diff --stat publish~1 publish | tail -1
# Sanity: the snapshot must not carry the excluded files, trailers or a non-GitHub identity.
for f in "${EXCLUDE[@]}"; do git cat-file -e "publish:$f" 2>/dev/null && { echo "ERROR: $f is in the snapshot"; exit 1; }; done
[ "$(git log -1 --format='%an <%ae>|%cn <%ce>' publish)" = "$ident_name <$ident_mail>|$ident_name <$ident_mail>" ] || { echo "ERROR: wrong identity"; exit 1; }
git log -1 --format=%b publish | grep -qE '^[A-Za-z-]+: ' && { echo "ERROR: a trailer line is in the message"; exit 1; }
echo OK
