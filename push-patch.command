#!/bin/bash
# Last updated: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · Choose patch files from this folder and publish them on dev.
#   Double-click (or run in Terminal). It lists every *.patch here, newest first, and says which are already on dev.
#   You type the numbers you want. Each chosen patch becomes a commit on top of GitHub's dev, in a temporary copy —
#   your local folder's files are never committed or changed. Nothing is pushed until you answer "y" at the end, and
#   nothing at all is pushed if any patch does not fit. Only the dev branch is touched; never main / production.
set -uo pipefail
cd "$(dirname "$0")"; ROOT="$(pwd)"; BRANCH=dev
TMP="$(mktemp -d)"; WT="$TMP/dev"
pause() { [ -t 0 ] && read -n1 -rp "Press any key to close." || true; echo; }
finish() { cd "$ROOT"; git worktree remove --force "$WT" >/dev/null 2>&1 || true; git worktree prune >/dev/null 2>&1 || true; rm -rf "$TMP"; }
stop() { echo; echo "STOPPED: $1"; echo "Nothing was pushed."; finish; pause; exit 1; }

git rev-parse --git-dir >/dev/null 2>&1 || { echo "This folder is not a Git repository: $ROOT"; pause; exit 1; }
[ -f "$(git rev-parse --git-dir)/index.lock" ] && stop "another Git operation is running (index.lock exists). Close other Git windows and try again."
echo "Checking GitHub…"
git fetch origin --quiet "$BRANCH" || stop "could not reach GitHub"
git log "origin/$BRANCH" -800 --format=%s > "$TMP/on_dev.txt"

# One line per patch file: status <tab> file <tab> number of commits <tab> title. Newest file first.
python3 - "$ROOT" "$TMP/on_dev.txt" > "$TMP/list.txt" <<'PY' || stop "could not read the patch files"
import email.header, email.utils, os, re, sys
root, on_dev = sys.argv[1], set(l.rstrip("\n") for l in open(sys.argv[2], encoding="utf-8", errors="replace"))
def written(f):
    """When the patch's (first) commit was made — its own Date line; the file's time if it has none."""
    try:
        head = open(os.path.join(root, f), encoding="utf-8", errors="replace").read(4000)
        return email.utils.parsedate_to_datetime(re.search(r"^Date: (.+)$", head, re.M).group(1)).timestamp()
    except Exception:
        return os.path.getmtime(os.path.join(root, f))
files = sorted((f for f in os.listdir(root) if f.endswith(".patch")), key=lambda f: -written(f))
for f in files:
    text = open(os.path.join(root, f), encoding="utf-8", errors="replace").read()
    titles = []
    for m in re.finditer(r"^Subject: (.*(?:\n[ \t].*)*)", text, re.M):
        raw = re.sub(r"\n[ \t]+", " ", m.group(1))
        try:
            raw = str(email.header.make_header(email.header.decode_header(raw)))
        except Exception:
            pass
        titles.append(re.sub(r"^\[PATCH[^\]]*\]\s*", "", raw).strip())
    if not titles:
        status = "unreadable"
    else:
        done = sum(1 for t in titles if t in on_dev)
        status = "on dev" if done == len(titles) else "partly" if done else "NEW"
    print("\t".join([status, f, str(len(titles)), (titles[0] if titles else "(not a Git patch)")[:90], "%d" % written(f)]))
PY
COUNT=$(wc -l < "$TMP/list.txt" | tr -d ' ')
[ "$COUNT" -gt 0 ] || { echo "No .patch files in $ROOT"; finish; pause; exit 0; }

echo; echo "Patches in this folder (newest first):"; echo
n=0
while IFS=$'\t' read -r status file commits title when; do
  n=$((n+1)); mark="   "; [ "$status" = "NEW" ] && mark=" * "; [ "$status" = "partly" ] && mark=" ~ "
  more=""; [ "$commits" -gt 1 ] 2>/dev/null && more=" (+$((commits-1)) more)"
  printf "%s%2d  %-9s %s\n         %s%s\n" "$mark" "$n" "[$status]" "$file" "$title" "$more"
done < "$TMP/list.txt"
echo; echo " * = not on dev yet     ~ = only part of it is on dev"
echo
read -rp "Which ones? Numbers with spaces (e.g. 1 3), 'new' for every * one, or Enter to cancel: " ANSWER || ANSWER=""
[ -n "$ANSWER" ] || { echo "Cancelled. Nothing was pushed."; finish; pause; exit 0; }

: > "$TMP/chosen.txt"
if [ "$ANSWER" = "new" ] || [ "$ANSWER" = "NEW" ]; then
  awk -F'\t' '$1=="NEW"{print $2}' "$TMP/list.txt" > "$TMP/chosen.txt"
else
  for k in $ANSWER; do
    case "$k" in ''|*[!0-9]*) stop "'$k' is not a number from the list";; esac
    [ "$k" -ge 1 ] && [ "$k" -le "$COUNT" ] || stop "there is no patch number $k"
    sed -n "${k}p" "$TMP/list.txt" | awk -F'\t' '{print $2}' >> "$TMP/chosen.txt"
  done
fi
[ -s "$TMP/chosen.txt" ] || { echo "Nothing to publish: no patch chosen."; finish; pause; exit 0; }
# Oldest change first, so a patch that builds on an earlier one is applied after it.
awk -F'\t' 'NR==FNR{want[$0]=1;next} ($2 in want){print $5 "\t" $2}' "$TMP/chosen.txt" "$TMP/list.txt" | sort -n | cut -f2 > "$TMP/order.txt"

git worktree prune >/dev/null 2>&1
git worktree add --quiet --detach "$WT" "origin/$BRANCH" || stop "could not prepare a temporary copy of dev"
cd "$WT"; APPLIED=0
echo
while IFS= read -r file; do
  [ -n "$file" ] || continue
  status=$(awk -F'\t' -v f="$file" '$2==f{print $1}' "$TMP/list.txt")
  if [ "$status" = "on dev" ]; then echo "skip   $file (already on dev)"; continue; fi
  if [ "$status" = "unreadable" ]; then stop "$file is not a Git patch"; fi
  if git am --quiet --3way "$ROOT/$file" >"$TMP/am.log" 2>&1; then
    echo "ok     $file"; APPLIED=$((APPLIED+1))
  else
    tail -4 "$TMP/am.log"; git am --abort >/dev/null 2>&1 || true
    stop "$file does not fit today's dev. Ask Claude to rebuild it on the current dev."
  fi
done < "$TMP/order.txt"
[ "$APPLIED" -gt 0 ] || { echo; echo "Everything you chose is already on dev. Nothing to push."; finish; pause; exit 0; }

echo; echo "Commits to publish on $BRANCH:"; git log --format='  %h  %s' "origin/$BRANCH..HEAD"
echo; echo "Files changed:"; git diff --stat "origin/$BRANCH" HEAD | sed 's/^/  /'

TESTS=$(git diff --name-only "origin/$BRANCH" HEAD -- 'tests/test_*.py' | tr '\n' ' ')
if [ -n "$TESTS" ]; then
  echo; echo "Running the tests these patches touch…"
  if python3 -m unittest $TESTS >"$TMP/tests.log" 2>&1; then tail -1 "$TMP/tests.log" | sed 's/^/  /'
  else tail -12 "$TMP/tests.log"; stop "the tests failed on this Mac. Send Claude what this window shows."; fi
fi
if [ -f "$ROOT/infra/lightrag-cloud/check_private.sh" ]; then
  NEW="$(git rev-parse HEAD)"; git reset --quiet --soft "origin/$BRANCH"      # stage the change so the privacy check can read it
  CHECK_PRIVATE_ENV_ROOT="$ROOT" bash "$ROOT/infra/lightrag-cloud/check_private.sh" || { git reset --quiet --soft "$NEW"; stop "the privacy check refused these changes"; }
  git reset --quiet --soft "$NEW"
fi

echo
read -rp "Push $APPLIED patch(es) to $BRANCH now? The dev site rebuilds in 1-2 minutes. [y/N] " GO || GO=""
case "$GO" in y|Y|yes|YES) ;; *) echo "Not pushed."; finish; pause; exit 0;; esac
git push --quiet origin "HEAD:$BRANCH" || stop "the push failed (someone may have pushed to dev a moment ago — run this again)"
DONE="$(git rev-parse --short HEAD)"
finish
echo; echo "DONE. dev is now at $DONE. Tell Claude: 'pushed'."
pause
