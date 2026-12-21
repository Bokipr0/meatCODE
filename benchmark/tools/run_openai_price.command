#!/bin/bash
# Last updated: 2026-12-21 08:20 UTC · Claude (Sonnet 5.5, advisory) · D57: sheet off, caffeinate, lid warning · earlier 2026-12-20 16:49 UTC · Claude (Sonnet 5.5, advisory) · NEW (D50/D52, Lior: price OpenAI first, credits added): double-click launcher that asks ONE question of GPT-6.2 Sol low and high; contains no secret
# ============================================================================
# run_openai_price.command: the two OpenAI cells were never priced (the account had no credits in the smoke test). ONE question, two answers
# (GPT-6.2 Sol low and high), the same question and the same shared prompt as the smoke test. The plan assumes about 0.12 and 0.18 USD an answer;
# this measures it. Afterwards it prints, per answer, the time, the cost, the searches, and (counts only) the citations the API sent, the [n] markers
# the citation view (benchmark/cite_view.py) makes of them, and how many cited spans begin or end inside a word (a sign that OpenAI's offsets are not
# characters). No answer text is printed. Loads the keys from benchmark/private/benchmark_keys.env (names and values never printed). Langfuse is off.
# The answers go to data/benchmark/runs/bm-openai-<time>/ (git-ignored). About 1 USD at the most, about 3 minutes.
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
QUESTIONS="$REPO/benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl"
PROMPT="$REPO/benchmark/private/prompts/shared_prompt_DRAFT.txt"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; exit 1; }
[ -f "$QUESTIONS" ] || { echo "STOPPED: the questions file is missing."; exit 1; }
[ -f "$PROMPT" ] || { echo "STOPPED: the shared prompt file is missing."; exit 1; }
RUN="bm-openai-$(date -u +%Y%m%d-%H%M)"
OUT="$REPO/data/benchmark/runs/$RUN"
echo "This is a LIVE test: 2 OpenAI answers (GPT-6.2 Sol low and high), about 1 USD at the most, about 3 minutes. Nothing goes to Langfuse or the sheet (the sheet is switched off here). Keep the lid OPEN and the Mac on power until it says Done: a closed lid puts the Mac to sleep and cuts the connection (the first high-cell check lost its Opus answer that way)."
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
  --cells gpt-6.2-sol:low,gpt-6.2-sol:high \
  --questions "$OUT/question.jsonl" --system-file "$PROMPT" --max-answers 2 --max-cost 2 2>&1 | grep -v "ydantic\|__pydantic_serializer"
rc=${PIPESTATUS[0]}
echo
echo "---- what it measured (no text) ----"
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
    cost = (r.get("cost_usd") or {})
    print("%-36s %-9s %5.0f s | cost $%.3f (search $%.3f) | searches %s | sources %d | structured citations %d | markers %d | cut inside a word %d | form %s"
          % (r.get("cell_id", "?").split("models:")[-1], r.get("status"), r.get("latency_s") or 0, cost.get("total", 0), cost.get("web_search", 0),
             r.get("search_count_logged"), rep["retrieved"], rep["structured"], rep["markers"], rep["mid_word_cuts"], rep["form"]))
    for e in (r.get("errors") or [])[:2]:
        print("    error:", str(e)[:160])
    for n in rep["notes"]:
        print("    note:", n[:200])
if not rows:
    print("no answers were written")
PYEOF
echo
echo "Done (exit code $rc). Tell Claude: the lines above are all that is needed."
read -r -p "Press Enter to close this window. " _
exit $rc
