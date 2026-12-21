#!/bin/bash
# Last updated: 2026-12-21 23:32 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D94): double-click launcher of the one-off evidence-card extraction (sample size and replicates), cap 5 USD, typed word CARDS
# ============================================================================
# run_cards_extract.command: the one-off extraction for the evidence cards of the improved local graph cell (decided by Lior, D94, 21 Dec: "Yes, cap 5 USD").
# For each graph paper that has a corpus row, the model is shown the few passages that look like they state a sample or replicates and returns the sample size and
# the replicates as EXACT quotes; a quote that is not found in those passages is dropped. About 184 papers get one call each.
# Cost: the plan below prints the expected and the worst case (about 1.2 and 2.6 USD on 21 Dec). The cap is 5 USD and it is a hard stop: before each call the
# worst case of that call is reserved, so the run cannot pass the cap. NOTHING is spent until you type the word it asks for. A stopped run can be started again:
# papers already done are not paid for twice.
# Reads the corpus table and the graph store READ-ONLY. Writes only under benchmark/private/graph/cards/ (never committed): the card table, the progress file,
# and a reading list of 25 cards for the spot-check.
# Needs: neonctl signed in (the graph store's address is fetched with it and kept in this window only, never printed or written), the keys file with the Anthropic key.
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
OUT="$REPO/benchmark/private/graph/cards"
CAP="${CAP:-5.0}"
cd "$REPO" || exit 1
die() { printf '\nSTOPPED: %s\n' "$*" >&2; read -r -p "Press Enter to close this window. " _; exit 1; }
[ -x "$PY" ] || die "$PY not found (the python with the anthropic package)."
[ -f "$KEYS" ] || die "$KEYS is missing."
"$PY" -c 'import anthropic' 2>/dev/null || die "the anthropic package is not installed for $PY."
"$PY" -c 'import psycopg2' 2>/dev/null || die "psycopg2 is not installed for $PY."
set -a; source "$KEYS"; set +a
[ -n "${ANTHROPIC_API_KEY:-}" ] || die "ANTHROPIC_API_KEY is not set by the keys file."
if [ -z "${BENCHMARK_GRAPH_DATABASE_URL:-}" ]; then
  command -v neonctl >/dev/null 2>&1 || die "neonctl is not installed or not on the path (it fetches the graph store's address)."
  BENCHMARK_GRAPH_DATABASE_URL="$(neonctl connection-string br-crimson-fog-alm2s63w --project-id holy-mode-78356834 --database-name lightrag --role-name neondb_owner 2>/dev/null)"
  case "$BENCHMARK_GRAPH_DATABASE_URL" in postgres*) ;; *) die "neonctl did not give the graph store's address (sign in: neonctl auth).";; esac
  export BENCHMARK_GRAPH_DATABASE_URL
fi
if [ -z "${BENCHMARK_SOURCES_DATABASE_URL:-}" ]; then
  BENCHMARK_SOURCES_DATABASE_URL="$("$PY" -I -c 'import sys
for l in open(sys.argv[1], encoding="utf-8"):
    if l.startswith("DATABASE_URL="):
        print(l.split("=", 1)[1].strip().strip(chr(34)).strip(chr(39))); break' "$REPO/.env.dev")"
  case "$BENCHMARK_SOURCES_DATABASE_URL" in postgres*) ;; *) die ".env.dev has no DATABASE_URL (the dev corpus).";; esac
  export BENCHMARK_SOURCES_DATABASE_URL
fi
mkdir -p "$OUT"
echo "=== the plan (reads the two databases read-only; nothing is spent by this) ==="
"$PY" -B -m benchmark.cards_build --mode plan --max-cost "$CAP" --out-dir "$OUT" || die "the plan failed (see above): nothing was asked, nothing was spent."
echo
echo "This is the LIVE extraction: about 184 model calls, a hard cap of $CAP USD, about 10 to 20 minutes."
while command -v pmset >/dev/null 2>&1 && pmset -g batt | head -1 | grep -q "Battery Power"; do
  echo "WARNING: this Mac is running on BATTERY."
  read -r -p "Plug in the charger and press Enter (Enter with the charger still out goes on anyway; Ctrl+C = stop). " _
  pmset -g batt | head -1 | grep -q "Battery Power" && { echo "Still on battery: going on because you pressed Enter."; break; }
done
echo
echo "What to run (type the word, then Enter; anything else stops here and nothing is spent):"
echo "  CARDS = the live extraction, cap $CAP USD"
read -r -p "Word: " WORD
case "$WORD" in
  CARDS) ;;
  *) echo "Nothing was started and nothing was spent."; read -r -p "Press Enter to close this window. " _; exit 0 ;;
esac
CAFFEINATE=""
command -v caffeinate >/dev/null 2>&1 && CAFFEINATE="caffeinate -is"
$CAFFEINATE "$PY" -B -m benchmark.cards_build --mode extract --confirm-spend --max-cost "$CAP" --out-dir "$OUT"
rc=$?
echo
echo "Extraction finished with exit code $rc. Read the line 'EXTRACTION RESULT' above; then tell Claude: it reads the 25-card reading list and reports the spot-check."
read -r -p "Press Enter to close this window. " _
exit $rc
