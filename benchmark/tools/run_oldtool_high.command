#!/bin/bash
# Last updated: 2026-12-21 08:20 UTC · Claude (Sonnet 5.5, advisory) · D58: sheet off, caffeinate, lid warning, CELLS variable · earlier 2026-12-20 22:42 UTC · Claude (Sonnet 5.5, advisory) · D56: the older tool is now the default; baseline lines say newer · earlier 2026-12-20 20:35 UTC · earlier 2026-12-20 20:15 UTC · Claude (Sonnet 5.5, advisory) · NEW (D50/D54, Lior: compare both Anthropic search tools at the high cells in smoke test 2): double-click launcher; contains no secret
# ============================================================================
# run_oldtool_high.command: Sonnet 5.5 high and Opus 5.5 high with the OLDER Anthropic search tool (web_search_20250305), the same question and the
# same shared prompt as the smoke test, in a run folder of their own (so the lanes and the answer store of smoke test 2 are untouched). Run it before the full run (smoke test 2 is done).
# About 1.50 USD, about 4 minutes. Afterwards it prints, per answer (counts only, no text): time, cost, searches, structured citations
# and the [n] markers the citation view makes of them; under it the answers of every smoke test so far for the same two cells, which ran the NEWER tool (web_search_20260318), so the
# two tools can be read side by side. Loads the keys from benchmark/private/benchmark_keys.env (names and values never printed). Langfuse is off.
# The answers go to data/benchmark/runs/bm-oldtool-<time>/ (git-ignored).
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
QUESTIONS="$REPO/benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl"
PROMPT="$REPO/benchmark/private/prompts/shared_prompt_DRAFT.txt"
BASELINES="$REPO/data/benchmark/runs"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; exit 1; }
[ -f "$QUESTIONS" ] || { echo "STOPPED: the questions file is missing."; exit 1; }
[ -f "$PROMPT" ] || { echo "STOPPED: the shared prompt file is missing."; exit 1; }
CELLS="${CELLS:-sonnet-5-5:high,opus-5-5:high}"   # run_oldtool_opus_high.command sets only the Opus cell
RUN="bm-oldtool-$(date -u +%Y%m%d-%H%M)"
OUT="$REPO/data/benchmark/runs/$RUN"
echo "This is a LIVE test: Sonnet 5.5 high and Opus 5.5 high on the older search tool, about 1.50 USD, about 4 minutes. Nothing goes to Langfuse or the sheet (the sheet is switched off here). Keep the lid OPEN and the Mac on power until it says Done: a closed lid puts the Mac to sleep and cuts the connection (the first high-cell check lost its Opus answer that way)."
read -r -p "Press Enter to start, or Ctrl+C to stop. " _
set -a; source "$KEYS"; set +a
mkdir -p "$OUT" || exit 1
"$PY" - "$QUESTIONS" "$OUT/question.jsonl" <<'PYEOF' || { echo "STOPPED: could not prepare the question."; exit 1; }
import json, sys
src, dst = sys.argv[1], sys.argv[2]
rows = [json.loads(l) for l in open(src, encoding="utf-8") if l.strip()]
row = next(r for r in rows if str(r.get("id")) == "inv-02")
open(dst, "w", encoding="utf-8").write(json.dumps(row, ensure_ascii=False) + "\n")
PYEOF
caffeinate -i "$PY" -m benchmark.run_pilot --live --confirm-spend --no-langfuse --sheet off --run-id "$RUN" --out "$OUT" \
  --cells "$CELLS" --tool-version web_search_20250305 \
  --questions "$OUT/question.jsonl" --system-file "$PROMPT" --max-answers 2 --max-cost 4 2>&1 | grep -v "ydantic\|__pydantic_serializer"
rc=${PIPESTATUS[0]}
echo
echo "---- older tool (web_search_20250305), then the NEWER tool (web_search_20260318) of every smoke test so far (counts only, no text) ----"
"$PY" - "$OUT/answers.jsonl" "$BASELINES" "$REPO" <<'PYEOF'
import json, sys
sys.path.insert(0, sys.argv[3])
from benchmark import cite_view
def rows(path):
    try:
        return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    except OSError:
        return []
def show(tag, r):
    rep = cite_view.report(r); c = r.get("cost_usd") or {}; u = r.get("usage") or {}
    print("%-8s %-24s %-9s %5.0f s | cost $%.3f | searches %s | input tokens %s | structured citations %d | markers %d | links the model wrote %d"
          % (tag, r.get("cell_id", "?").split("models:")[-1], r.get("status"), r.get("latency_s") or 0, c.get("total", 0), r.get("search_count_logged"),
             u.get("input_tokens"), rep["structured"], rep["markers"], rep["inline"]))
    for e in (r.get("errors") or [])[:2]:
        print("    error:", str(e)[:160])
new = rows(sys.argv[1])
for r in new:
    show("older", r)
if not new:
    print("no answers were written")
import glob, os
for f in sorted(glob.glob(os.path.join(sys.argv[2], "bm-oldtool-*", "answers.jsonl"))):
    if os.path.abspath(f) == os.path.abspath(sys.argv[1]):
        continue
    for r in rows(f):
        if r.get("status") == "ok":
            show("earlier", r)
for f in sorted(glob.glob(os.path.join(sys.argv[2], "bm-smoke-*", "answers.jsonl"))):
    if "dry" in os.path.basename(os.path.dirname(f)):
        continue
    for r in rows(f):
        if r.get("vendor") == "anthropic" and str(r.get("cell_id", "")).endswith(":high") and r.get("status") == "ok":
            show("newer", r)
PYEOF
echo
echo "Done (exit code $rc). Tell Claude: the lines above are all that is needed."
read -r -p "Press Enter to close this window. " _
exit $rc
