#!/usr/bin/env bash
# Run only in the disposable GitHub Actions checkout. Recompute from the
# newest committed catalog if the branch changes; never force-push data.
set -euo pipefail
mode="$1"
message="$2"
git config user.name "radar-okazji-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
for attempt in 1 2 3; do
  git fetch origin main
  git reset --hard origin/main
  python -m py_compile scripts/refresh.py scripts/source_verification.py scripts/document_analysis.py
  python -m unittest discover -s tests -q
  python scripts/refresh.py --mode "$mode"
  git add data/verified.json
  if git diff --cached --quiet; then
    exit 0
  fi
  git commit -m "$message [skip ci]"
  if git push origin HEAD:main; then
    exit 0
  fi
  echo "Catalog changed or push failed; retrying against latest main ($attempt/3)"
  sleep 3
done
echo "Catalog not published after three attempts; latest remote data remains untouched" >&2
exit 1
