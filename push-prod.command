#!/bin/bash
# Last updated: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · NEW — put GitHub's dev LIVE on the public site.
# ============================================================================
# push-prod.command — make production (branch main) identical to GitHub's dev.
# ----------------------------------------------------------------------------
# Double-click ONLY after you have checked the dev site. It shows every commit and file that will change on the
# public site, runs the tests, asks you to type  yes , then moves main to dev. Render rebuilds the public site
# (1-2 min). The release is tagged prod-YYYYMMDD-HHMM, so Release Center/rollback-prod.command can undo it.
#
# Difference from Release Center/promote-to-prod.command: that one starts from the dev branch of THIS folder and
# commits the folder's files first. This one never reads or commits this folder's files — it works on a temporary
# copy of what is already on GitHub, so it also works while the folder is behind GitHub.
# Never force-pushes. If main cannot be moved forward cleanly, it stops and changes nothing.
# ============================================================================
set -uo pipefail
cd "$(dirname "$0")"; ROOT="$(pwd)"; DEV=dev; PROD=main
TMP="$(mktemp -d)"; WT="$TMP/release"
pause() { [ -t 0 ] && read -n1 -rp "Press any key to close." || true; echo; }
finish() { cd "$ROOT"; git worktree remove --force "$WT" >/dev/null 2>&1 || true; git worktree prune >/dev/null 2>&1 || true; rm -rf "$TMP"; }
stop() { echo; echo "STOPPED: $1"; echo "The public site was NOT changed."; finish; pause; exit 1; }

git rev-parse --git-dir >/dev/null 2>&1 || { echo "This folder is not a Git repository: $ROOT"; pause; exit 1; }
[ -f "$(git rev-parse --git-dir)/index.lock" ] && stop "another Git operation is running (index.lock exists). Close other Git windows and try again."
echo "Checking GitHub…"
git fetch origin --quiet "+refs/heads/$DEV:refs/remotes/origin/$DEV" "+refs/heads/$PROD:refs/remotes/origin/$PROD" || stop "could not reach GitHub"
DEV_AT="$(git rev-parse "origin/$DEV")"; PROD_AT="$(git rev-parse "origin/$PROD")"

git worktree prune >/dev/null 2>&1
git worktree add --quiet --detach "$WT" "origin/$DEV" || stop "could not prepare a temporary copy of dev"
cd "$WT"; EXTRA=0

# main must be able to move FORWARD to the release. If main holds commits dev lacks (someone pushed straight to main),
# they are merged in first — only when that needs no hand-editing — so nothing on main is lost and no force is used.
if ! git merge-base --is-ancestor "origin/$PROD" HEAD; then
  echo; echo "main has $(git rev-list --count "HEAD..origin/$PROD") commit(s) that dev does not have:"
  git log --format='  %h  %s' "HEAD..origin/$PROD"
  if ! git merge --quiet --no-ff --no-edit -m "Merge main into dev before release $(date '+%Y-%m-%d %H:%M')" "origin/$PROD" >"$TMP/merge.log" 2>&1; then
    tail -5 "$TMP/merge.log"; git merge --abort >/dev/null 2>&1 || true
    stop "main and dev changed the same lines differently. This needs a person to reconcile — ask Claude."
  fi
  CHANGED="$(git diff --stat "origin/$DEV" HEAD)"
  if [ -n "$CHANGED" ]; then echo "Bringing them into the release changes these files compared with dev:"; echo "$CHANGED" | sed 's/^/  /'
  else echo "They are already in dev under another commit: the release content is exactly dev."; fi
  EXTRA=1
fi
# A commit marked [skip render] would be pushed to main without Render rebuilding the site.
if git log -1 --format=%B | grep -Eiq '\[(skip (render|deploy|cd)|((render|deploy|cd) skip))\]'; then
  git commit --quiet --allow-empty -m "Release current dev build $(date '+%Y-%m-%d %H:%M')"; EXTRA=1
fi

COUNT="$(git rev-list --count "origin/$PROD..HEAD")"
if [ "$COUNT" = "0" ] || git diff --quiet "origin/$PROD" HEAD; then
  echo; echo "The public site already has everything that is on dev. Nothing to release."; finish; pause; exit 0
fi

echo; echo "=== Commits about to go LIVE ($COUNT) ================================="
git log --format='  %h  %<(14,trunc)%an %s' "origin/$PROD..HEAD"
echo; echo "=== Files that will change on the public site ======================"
git diff --stat "origin/$PROD" HEAD | tail -n 1 | sed 's/^/  /'
git diff --stat=100 "origin/$PROD" HEAD | sed '$d' | head -n 60 | sed 's/^/  /'
[ "$(git diff --name-only "origin/$PROD" HEAD | wc -l | tr -d ' ')" -gt 60 ] && echo "  … (more files; the summary line above counts all of them)"
# Feature switches that will be different on the public site.
python3 - "$PROD" <<'PY' 2>/dev/null || true
import json, subprocess, sys
def prod_flags(ref):
    try:
        data = json.loads(subprocess.run(["git", "show", ref + ":Release Center/features.json"], capture_output=True, text=True).stdout)
        return {k: bool(v.get("prod")) for k, v in data.get("flags", {}).items() if isinstance(v, dict)}
    except Exception:
        return {}
old, new = prod_flags("origin/" + sys.argv[1]), prod_flags("HEAD")
on = sorted(k for k, v in new.items() if v and not old.get(k)); off = sorted(k for k, v in new.items() if not v and old.get(k))
if on or off:
    print("\n=== Feature switches that change on the public site ================")
    for k in on: print("  ON   " + k)
    for k in off: print("  OFF  " + k)
PY
echo "====================================================================="

echo; echo "Running the tests on the release…"
ls tests/test_*.py >/dev/null 2>&1 && TESTS="$(ls tests/test_*.py | sed 's#/#.#;s#\.py$##' | tr '\n' ' ')" || TESTS=""
if [ -n "$TESTS" ]; then
  if python3 -m unittest $TESTS >"$TMP/tests.log" 2>&1; then tail -1 "$TMP/tests.log" | sed 's/^/  /'
  else tail -15 "$TMP/tests.log"; stop "the tests failed on this Mac. Send Claude what this window shows."; fi
fi

echo
echo "This puts ALL of the above live for everyone, including other people's work that is on dev."
read -rp "Type  yes  to put this LIVE (anything else cancels): " OK || OK=""
[ "$OK" = "yes" ] || { echo "Cancelled. The public site was NOT changed."; finish; pause; exit 0; }

# dev or main moved while this window was open? Then what was shown is no longer what would be released.
git fetch origin --quiet "+refs/heads/$DEV:refs/remotes/origin/$DEV" "+refs/heads/$PROD:refs/remotes/origin/$PROD" || stop "could not reach GitHub"
[ "$(git rev-parse "origin/$DEV")" = "$DEV_AT" ] && [ "$(git rev-parse "origin/$PROD")" = "$PROD_AT" ] || stop "GitHub changed while this window was open. Run it again to see the current list."

REL="$(git rev-parse HEAD)"
if [ "$EXTRA" -eq 1 ]; then          # dev gets the merge / release marker first, so main never holds a commit dev lacks
  git push --quiet origin "$REL:refs/heads/$DEV" || stop "could not update dev (someone may have pushed a moment ago — run this again)"
fi
git push --quiet origin "$REL:refs/heads/$PROD" || stop "GitHub refused to move main forward. Nothing was forced."
TAG="prod-$(date '+%Y%m%d-%H%M')"
git tag "$TAG" "$REL" >/dev/null 2>&1 && git push --quiet origin "$TAG" >/dev/null 2>&1 || echo "(could not save the rollback tag $TAG — tell Claude)"
SHORT="$(git rev-parse --short "$REL")"
finish
echo
echo "==================================================================="
echo "  DONE. Production is now at $SHORT. Render rebuilds the public site (1-2 min)."
echo "  Snapshot tagged: $TAG"
echo "  To undo: double-click Release Center/rollback-prod.command."
echo "==================================================================="
pause
