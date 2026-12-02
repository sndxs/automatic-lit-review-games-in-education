#!/usr/bin/env bash
# Keeps ONE open pull request that proposes promoting the interim paper to official.
# Merging that PR (done by the human, on github.com or in the GitHub app) is the approval.
# Prints the PR URL to stdout's last line (empty if there is nothing to approve).
set -u -o pipefail

BRANCH="promote/interim"

python promote.py --prepare >&2
code=$?
if [ "$code" -eq 10 ]; then
  # Nothing new to approve. Keep an already-open PR if one exists.
  gh pr list --head "$BRANCH" --state open --json url --jq '.[0].url // ""'
  exit 0
elif [ "$code" -ne 0 ]; then
  echo "promote.py failed with exit code $code" >&2
  exit "$code"
fi

if [ -n "${GITHUB_ACTIONS:-}" ]; then   # on GitHub only; locally your own git identity is used
  git config user.name "github-actions[bot]"
  git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
fi

git switch -C "$BRANCH" >&2 || exit 1
git add literature_review_official.tex literature_review_official.pdf >&2 || git add literature_review_official.tex >&2
git commit -m "Propose official update from interim paper ($(date -u +%Y-%m-%d))" >&2 || exit 1
git push --force origin "$BRANCH" >&2 || exit 1

TITLE="$(cat out/pr_title.txt)"
URL="$(gh pr list --head "$BRANCH" --state open --json url --jq '.[0].url // ""')"
if [ -z "$URL" ]; then
  URL="$(gh pr create --base main --head "$BRANCH" --title "$TITLE" --body-file out/pr_body.md)"
else
  gh pr edit "$URL" --title "$TITLE" --body-file out/pr_body.md >&2
fi

git switch main >&2
echo "$URL"
