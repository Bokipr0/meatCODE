#!/bin/bash
# Last updated: 2026-12-21 08:20 UTC · Claude (Sonnet 5.5, advisory) · D58: sheet off, caffeinate, lid warning · earlier 2026-12-20 22:42 UTC · Claude (Sonnet 5.5, advisory) · D56: wording · earlier 2026-12-20 16:38 UTC · Claude (Sonnet 5.5, advisory) · NEW (D50, Lior: test the older Anthropic search tool first): double-click launcher of the citation test; contains no secret
# ============================================================================
# run_citation_test.command: does the OLDER Anthropic search tool (web_search_20250305) send citations on the text blocks, where the newer tool
# (web_search_20260318, dynamic filtering) sent none? (D56: the older tool has since become the default) ONE question, two answers (Sonnet 5.5 low, Opus 5.5 low), about 0.50 USD, about 3 minutes.
# Afterwards it prints, for each answer, how many structured citations the API sent and how many [n] markers the citation view (benchmark/cite_view.py)
# makes of them. Counts only: no answer text is printed. Loads the keys from benchmark/private/benchmark_keys.env (names and values never printed).
# Langfuse is off for this test. The answers go to data/benchmark/runs/bm-citetest-<time>/ (git-ignored).
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
QUESTIONS="$REPO/benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl"
PROMPT="$REPO/benchmark/private/prompts/shared_prompt_DRAFT.txt"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found (the python with the anthropic package)."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; exit 1; }
[ -f "$QUESTIONS" ] || { echo "STOPPED: the questions file is missing."; exit 1; }
[ -f "$PROMPT" ] || { echo "STOPPED: the shared prompt file is missing."; exit 1; }
RUN="bm-citetest-$(date -u +%Y%m%d-%H%M)"
OUT="$REPO/data/benchmark/runs/$RUN"
echo "This is a LIVE test: 2 Anthropic answers with the older search tool, about 0.50 USD, about 3 minutes. Nothing is sent to Langfuse or the sheet (the sheet is switched off here). Keep the lid OPEN and the Mac on power until it says Done: a closed lid puts the Mac to sleep and cuts the connection (the first high-cell check lost its Opus answer that way)."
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
  --cells sonnet-5-5:low,opus-5-5:low --tool-version web_search_20250305 \
  --questions "$OUT/question.jsonl" --system-file "$PROMPT" --max-answers 2 --max-cost 2 2>&1 | grep -v "ydantic\|__pydantic_serializer"
rc=${PIPESTATUS[0]}
echo
echo "---- citation counts (no text) ----"
"$PY" - "$OUT/answers.jsonl" "$REPO" <<'PYEOF'
import json, sys
sys.path.insert(0, sys.argv[2])
from benchmark import cite_view
try:
    rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
except OSError:
    rows = []
for r in rows:
    rep = cite_view.report(r)
    print("%-42s status %-9s sources %3d | structured citations %3d | markers made %3d | links the model wrote %3d | form %s"
          % (r.get("cell_id", "?").split("models:")[-1], r.get("status"), rep["retrieved"], rep["structured"], rep["markers"], rep["inline"], rep["form"]))
    for n in rep["notes"]:
        print("    note:", n[:200])
if not rows:
    print("no answers were written")
PYEOF
echo
echo "Done (exit code $rc). Tell Claude: the lines above are all that is needed."
read -r -p "Press Enter to close this window. " _
exit $rc
