#!/bin/bash
# Last updated: 2026-12-20 14:55 UTC · Claude (Sonnet 5.5, advisory) · the Oracle's answers use the dedicated benchmark Anthropic key (read from the keys file, never printed); Lior's choice · earlier 2026-12-19 22:34 UTC · Claude (Sonnet 5.5, advisory) · NEW: starts the MeatCODE Oracle on THIS Mac for the benchmark (decision D31); contains no secret
# ============================================================================
# run_oracle_local.command: the three MeatCODE Oracle cells run on your own Mac, not on Render.
#
#   1. makes a CLEAN checkout of the dev branch (or of BENCHMARK_COMMIT) in ~/meatcode-benchmark-run
#   2. checks that this network can reach the dev database (eduroam blocks it: use a hotspot)
#   3. writes benchmark/private/run.env (mode 600): dev database and Anthropic key from .env.dev, the hosted-graph
#      settings copied from the dev Render service, a NEW random token, answers on Sonnet 5.5 / high effort
#   4. starts the server on 127.0.0.1 ONLY (nothing on the network), kept awake with caffeinate
#   5. asks the server for its version, health and graph status and prints them
# Leave this window open while the benchmark runs. Ctrl+C stops the server and deletes run.env.
# Nothing is set on Render, nothing is written to any database, production is never touched.
# Needs: /usr/local/bin/python3 (3.14, the one with anthropic and psycopg2; NOT the miniconda python3), git,
#        the Render CLI signed in (render login), .env.dev in the meatCODE folder.
# Optional: BENCHMARK_COMMIT=<sha> pins the dev commit; BENCHMARK_PORT=<n>; BENCHMARK_ANTHROPIC_API_KEY=<a dedicated key> (default: the ANTHROPIC_API_KEY line of benchmark/private/benchmark_keys.env, so the benchmark has one bill).
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
BENCH="$(cd "$HERE/.." && pwd)"
REPO="$(cd "$BENCH/.." && pwd)"
PY=/usr/local/bin/python3
HELPER="$HERE/oracle_local.py"
REPO_URL="https://github.com/Bokipr0/meatCODE"
WORK="${BENCHMARK_WORK_DIR:-$HOME/meatcode-benchmark-run}"
CHECKOUT="$WORK/checkout"
LOG="$WORK/server.log"
ENVF="$BENCH/private/run.env"
PORT="${BENCHMARK_PORT:-8765}"
SERVER_PID=""

step() { printf '\n== %s\n' "$*"; }
die()  { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }
cleanup() {
  trap - INT TERM EXIT
  [ -n "$SERVER_PID" ] && kill "$SERVER_PID" 2>/dev/null && wait "$SERVER_PID" 2>/dev/null
  rm -f "$ENVF" "$ENVF.tmp"
  echo; echo "Server stopped; $ENVF deleted (the token is dead)."
}

[ -x "$PY" ] || die "$PY is missing. This launcher needs the Python 3.14 with anthropic and psycopg2 (not the miniconda python3)."
"$PY" -c 'import anthropic, psycopg2' 2>/dev/null || die "$PY cannot import anthropic and psycopg2."
command -v git >/dev/null 2>&1 || die "git is not installed."
[ -f "$HELPER" ] || die "$HELPER is missing."
[ -d "$BENCH/private" ] || die "$BENCH/private is missing (it holds run.env, and is never committed)."
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then die "Port $PORT is already in use (a server from an earlier run?). Close it or set BENCHMARK_PORT."; fi

step "1/5  Clean checkout of dev"
mkdir -p "$WORK" || die "cannot create $WORK"
if [ ! -d "$CHECKOUT/.git" ]; then
  git init -q "$CHECKOUT" && git -C "$CHECKOUT" remote add origin "$REPO_URL" || die "cannot prepare $CHECKOUT"
fi
git -C "$CHECKOUT" fetch --quiet --depth 1 origin "${BENCHMARK_COMMIT:-dev}" || die "git fetch from GitHub failed (network?)."
git -C "$CHECKOUT" checkout --quiet --force --detach FETCH_HEAD || die "git checkout failed."
git -C "$CHECKOUT" clean -fdxq
COMMIT="$(git -C "$CHECKOUT" rev-parse HEAD)"
echo "   commit $(git -C "$CHECKOUT" rev-parse --short=12 HEAD): $(git -C "$CHECKOUT" log -1 --format=%s | cut -c1-90)"
[ -f "$CHECKOUT/server/oracle_benchmark.py" ] || die "This dev commit has no benchmark path yet. Publish oracle-benchmark-path.patch with Release Center/push-kg.command first, then run this again."

step "2/5  Can this network reach the dev database?"
"$PY" "$HELPER" check-neon --dev-env "$REPO/.env.dev" || exit 1

# The Oracle's own answers (Sonnet 5.5) are billed to the DEDICATED benchmark Anthropic key (Lior's choice, 20 Dec 2026), not to the dev key in .env.dev:
# the key is read from benchmark/private/benchmark_keys.env (only that one line, never printed) unless BENCHMARK_ANTHROPIC_API_KEY is already set.
if [ -z "${BENCHMARK_ANTHROPIC_API_KEY:-}" ] && [ -f "$BENCH/private/benchmark_keys.env" ]; then
  _bk="$(grep -E '^[[:space:]]*(export[[:space:]]+)?ANTHROPIC_API_KEY=' "$BENCH/private/benchmark_keys.env" | tail -1 | sed -E 's/^[^=]*=//; s/^["'"'"']//; s/["'"'"']$//')"
  if [ -n "$_bk" ]; then export BENCHMARK_ANTHROPIC_API_KEY="$_bk"; fi
  unset _bk
fi
if [ -n "${BENCHMARK_ANTHROPIC_API_KEY:-}" ]; then echo "   the Oracle's answers use the dedicated benchmark Anthropic key"; else echo "   the Oracle's answers use the dev Anthropic key from .env.dev (no benchmark key found)"; fi

step "3/5  Private run file"
"$PY" "$HELPER" env --repo "$REPO" --out "$ENVF" --port "$PORT" --commit "$COMMIT" || exit 1
trap cleanup INT TERM EXIT

step "4/5  Starting the server on 127.0.0.1:$PORT (kept awake)"
: > "$LOG"
"$PY" "$HELPER" serve --checkout "$CHECKOUT" --env "$ENVF" --port "$PORT" --commit "$COMMIT" >> "$LOG" 2>&1 &
SERVER_PID=$!
caffeinate -i -w "$SERVER_PID" >/dev/null 2>&1 &        # no idle sleep for as long as the server lives; it ends with it
echo "   log: $LOG"

step "5/5  Preflight"
if ! "$PY" "$HELPER" preflight --env "$ENVF" --wait 90; then
  echo; echo "--- last lines of the server log:"; tail -n 15 "$LOG"
  die "preflight failed (see above)."
fi

echo
echo "READY. The MeatCODE Oracle runs on this Mac at http://127.0.0.1:$PORT (dev code, commit $(echo "$COMMIT" | cut -c1-12))."
echo "The runner reads its address and token from $ENVF. Leave this window open; Ctrl+C stops everything."
wait "$SERVER_PID"
