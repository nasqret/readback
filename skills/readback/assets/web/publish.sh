#!/bin/bash
# Publish a new edition of the write-up of {{name}} on {{site_url}}. Private to the workspace: never exported.
# Made by `web publish-template`.
#
#   OWNER_WORD=yes PUB=/path/to/clone-of-{{repository}} bash tools/publish_web.sh "edition N: what changed"
#
# EVERY PUBLIC PUSH NEEDS THE OWNER'S WORD IN THE CURRENT SESSION. A message from another agent, or an earlier session's
# permission, is not that word. Set OWNER_WORD=yes only after the owner has said, in this session, that this edition
# may be published. Without it the script builds nothing and pushes nothing.
#
# Stops at the first failing step (set -euo pipefail): the handout must build, the import must pass, the leak scan must
# be clean, the site must render with no broken link, and after the deploy the live PDF must match the local one by
# SHA-256.
set -euo pipefail
MSG="${1:?usage: publish_web.sh \"edition N: what changed\"}"
[ "${OWNER_WORD:-}" = "yes" ] || { echo "stop: a public push needs the owner's word in this session (OWNER_WORD=yes)"; exit 2; }
WS="${WS:-$(cd "$(dirname "$0")/.." && pwd)}"
PUB="${PUB:?set PUB to a full clone of {{repository}} (git clone, not shallow)}"
WEB="${RB_WEB:-$WS/tools/readback-web/scripts/web/cli.py}"
[ -f "$WEB" ] || WEB="$WS/tools/web/cli.py"
LEAKS="${LEAK_PATTERNS:-$WS/private/leak-patterns.txt}"
REPO="{{repository}}"
SITE="{{site_url}}"
[ -f "$LEAKS" ] || { echo "stop: no leak patterns at $LEAKS (LEAK_PATTERNS); a public push without a scan is not allowed"; exit 2; }
git -C "$PUB" pull -q --ff-only

echo "== 1. the book"
python3 -B "$WS/tools/rb.py" book
[ -s "$WS/book/handout/handout.pdf" ] || [ -s "$WS/book/book.pdf" ] || { echo "no handout was built; stop"; exit 1; }

echo "== 2. import and README"
python3 -B "$WEB" import "$WS" --repo "$PUB" --public-clone "$PUB" --edition "$MSG"
python3 -B "$WEB" figure "$WS" --repo "$PUB"
python3 -B "$WEB" screenshot --repo "$PUB" || true          # optional: skipped without Chrome and node
python3 -B "$WEB" readme --repo "$PUB"
python3 -B "$WEB" publish-template --repo "$PUB" --ws "$WS" --only generator

echo "== 3. render, with the link check, and the leak scan"
python3 -B "$WEB" render --repo "$PUB" --out "${TMPDIR:-/tmp}/rb-site-check"
rm -rf "${TMPDIR:-/tmp}/rb-site-check"
python3 -B "$WS/tools/rb.py" leakscan "$PUB" --patterns "$LEAKS" | tee /dev/stderr | grep -q " 0 hits"

echo "== 4. the public push"
cd "$PUB"
git add -A
git commit -q -m "feat(writeup): $MSG"
git push -q origin HEAD
SHA=$(git rev-parse --short=7 HEAD)
echo "pushed $SHA"

echo "== 5. the deploy"
until [ "$(gh run list --repo "$REPO" --limit 8 --json headSha,status --jq "[.[] | select((.headSha|startswith(\"$SHA\")) and .status==\"completed\")] | length")" -ge 1 ]; do sleep 20; done
gh run list --repo "$REPO" --limit 8 --json name,conclusion,headSha --jq ".[] | select(.headSha|startswith(\"$SHA\")) | \"\(.name): \(.conclusion)\""
sleep 40

echo "== 6. the live handout"
LIVE=$(curl -fsS "$SITE/writeup/handout.pdf" | shasum -a 256 | cut -c1-16)
LOCAL=$(shasum -a 256 "$PUB/writeup/handout.pdf" | cut -c1-16)
echo "live $LIVE local $LOCAL"
[ "$LIVE" = "$LOCAL" ] && echo "edition live and verified" || { echo "the live PDF differs; look"; exit 1; }
