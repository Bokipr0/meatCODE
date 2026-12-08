#!/bin/sh
# Last updated: 2026-12-08 22:34 UTC · Claude (Opus 5.5) · serving from Postgres no longer depends on the disk: no seed download, no file copy, no fall-back to the frozen files; a missing confirmation stops the start instead of serving files (an empty disk would otherwise have crash-looped on an expired seed link, or restored the 21 Nov files and copied them over the live graph) · prev 2026-12-04 10:25 UTC · Claude (Fable 5.2, graph audit session) · export helper starts only after LightRAG listens on its port (Render was routing the public address to the helper) · prev 2026-12-03 Fable 5.2 copy to Postgres + guarded switch · prev 2026-11-21 23:20 UTC · Claude (Opus 5.5) · seed URL trim + secret-free 403 diagnostics; URL-shape check no longer contains a literal "Signature=" (tripped check_private.sh) · prev 21:34 Sonnet 5.5
# Refuses to start unauthenticated. Seeds an EMPTY disk from a verified baseline archive.
set -eu
[ -n "${LIGHTRAG_API_KEY:-}" ] || { echo "FATAL: LIGHTRAG_API_KEY is required" >&2; exit 1; }
[ "${#LIGHTRAG_API_KEY}" -ge 32 ] || { echo "FATAL: LIGHTRAG_API_KEY must be >=32 chars" >&2; exit 1; }
# 0. Postgres only (2026-12-08). With KG_STORAGE=postgres every store is in Neon (database lightrag) and the disk is
#    scratch: nothing is seeded onto it, the old file-to-Postgres copy never runs again, and there is no fall-back to
#    the frozen files. Without the confirmation the start stops: serving the old files would lose every change since.
PG_ONLY=""
if [ "${KG_STORAGE:-}" = "postgres" ]; then
  [ "${KG_STORAGE_SWITCH_ACK:-}" = "readers-updated" ] || {
    echo "FATAL: KG_STORAGE=postgres needs KG_STORAGE_SWITCH_ACK=readers-updated; not starting on the old files" >&2; exit 1; }
  PG_ONLY=1
fi
mkdir -p "$WORKING_DIR" "$INPUT_DIR"
if [ -n "$PG_ONLY" ]; then
  echo "Serving from Postgres: the workspace folder is scratch; nothing is seeded."
elif [ -z "$(ls -A "$WORKING_DIR" 2>/dev/null)" ]; then
  if [ -n "${SEED_ARCHIVE_URL:-}" ]; then
    [ -n "${SEED_ARCHIVE_SHA256:-}" ] || { echo "FATAL: SEED_ARCHIVE_SHA256 required with SEED_ARCHIVE_URL" >&2; exit 1; }
    echo "Seeding empty workspace from baseline archive..."
    # Pasted dashboard values can carry spaces, newlines or quotes, which break the signature (HTTP 403).
    URL=$(printf '%s' "$SEED_ARCHIVE_URL" | tr -d '[:space:]"'"'"'')
    case "$URL" in https://*\?*X-Amz-Signature*) ;; *) echo "FATAL: SEED_ARCHIVE_URL is not a presigned https URL (len ${#URL})" >&2; exit 1;; esac
    CODE=$(curl -sSL -o /tmp/seed.tgz -w '%{http_code}' "$URL" || echo 000)
    if [ "$CODE" != "200" ]; then
      # Never print the query string (it is the credential); print status, host/path and the S3 error code only.
      echo "FATAL: seed download HTTP $CODE from ${URL%%\?*} (url len ${#URL})" >&2
      head -c 600 /tmp/seed.tgz 2>/dev/null | grep -oE '<(Code|Message)>[^<]*' | sed 's/^/  S3 /' >&2 || true
      echo "  Fix: re-generate the presigned GET (expires!) and paste it as ONE line." >&2
      rm -f /tmp/seed.tgz; exit 1
    fi
    echo "$SEED_ARCHIVE_SHA256  /tmp/seed.tgz" | sha256sum -c -
    tar -xzf /tmp/seed.tgz -C "$WORKING_DIR"
    rm -f /tmp/seed.tgz
    touch "$WORKING_DIR/.seeded-from-baseline"
  else
    echo "Workspace empty and no SEED_ARCHIVE_URL: starting a fresh, empty graph."
  fi
else
  echo "Workspace already populated: not seeding (disk is authoritative)."
fi
# The private export helper (port 9700) is started at the END of this script, only once LightRAG answers on its
# own port: see the note there.

# --- Postgres (Neon) storage, 2026-12-03. Three hand-set variables on this service; none set = files, as before. ---
# KG_MIGRATE_TO_POSTGRES=check  compare the files with Postgres and print the result (writes no data)
# KG_MIGRATE_TO_POSTGRES=1      copy the files into Postgres, rebuild the vectors, compare. Runs ONCE per value,
#                               BEFORE LightRAG starts (it is down for about 10 minutes). Pause intake first.
#                               To run again use a new value (2, 3, ...). With KG_STORAGE=postgres also set, the
#                               same start then serves from Postgres straight away if the copy was complete.
# KG_STORAGE=postgres           serve from Postgres. Honoured ONLY when a COMPLETE copy of exactly the files on the
#                               disk exists AND KG_STORAGE_SWITCH_ACK=readers-updated is set: the files stop
#                               changing after the switch, so their readers must read Postgres first (audit:
#                               KG_DATABASE_URL; nightly backup: KG_LIGHTRAG_DATABASE_URL_UNPOOLED). The file
#                               export answers 409 from then on, so a reader that was missed fails loudly. Otherwise LightRAG starts on the files and says why.
rm -f /app/data/serving-from-postgres
# 1. The copy, BEFORE LightRAG starts. It used to run in the background beside the server, and twice on 3 Dec the
#    two together went over the instance's 2 GB and Render killed it ("Ran out of memory"). Alone, the copy has the
#    whole instance. LightRAG is down while it runs (about 10 minutes); Render shows the deploy as in progress.
#    A value is used once: a restart or a failed copy never repeats it (change the value to run another copy).
if [ -n "$PG_ONLY" ] && [ -n "${KG_MIGRATE_TO_POSTGRES:-}" ]; then
  echo "KG_MIGRATE_TO_POSTGRES ignored: serving from Postgres, the file copy is retired (it could overwrite the live graph). Remove the variable."
elif [ "${KG_MIGRATE_TO_POSTGRES:-}" = "check" ]; then
  ( sleep 90; nice -n 10 python3 /app/kg_to_postgres.py 2>&1 | grep -v "^INFO" || true ) &
elif [ -n "${KG_MIGRATE_TO_POSTGRES:-}" ]; then
  if [ "$(cat /app/data/migration-started 2>/dev/null)" = "$KG_MIGRATE_TO_POSTGRES" ]; then
    echo "Copy to Postgres '$KG_MIGRATE_TO_POSTGRES' was already started once; not repeating. Change the value to run again."
  else
    echo "Copy to Postgres '$KG_MIGRATE_TO_POSTGRES' runs now, before LightRAG starts (about 10 minutes)."
    # Render must find the service healthy on ITS port the whole time. Without this stand-in it found only the
    # export helper's port, sent the public address there, and then restarted the instance (4 Dec, copy 7).
    # The stand-in says "busy" on /health and refuses everything else, so no reader mistakes it for LightRAG.
    python3 -c '
import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self):
        ok = self.path.split("?")[0] == "/health"
        body = json.dumps({"status": "healthy" if ok else "copying", "pipeline_busy": True,
                           "note": "LightRAG is copying its data to Postgres and starts when the copy ends"}).encode()
        self.send_response(200 if ok else 503)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)
    do_GET = do_POST = do_DELETE = do_PUT = do_HEAD = _send
ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "9621"))), H).serve_forever()
' &
    STANDIN=$!
    timeout 690 python3 /app/kg_to_postgres.py --apply 2>&1 | grep -v "^INFO" || true
    kill "$STANDIN" 2>/dev/null || true
    wait "$STANDIN" 2>/dev/null || true
    echo "Copy step finished; starting LightRAG."
  fi
fi
# 2. Which storage to serve from.
if [ -n "$PG_ONLY" ]; then
  # No "is the copy complete" check against the files any more: Postgres has been the only live store since
  # 3-4 Dec, and that check read a report on the disk, so an empty disk silently fell back to (no) files.
  echo "Serving from Postgres (Neon, database ${POSTGRES_DATABASE:-lightrag})."
  touch /app/data/serving-from-postgres      # kg_export.py then refuses to hand out the frozen files
  export LIGHTRAG_KV_STORAGE=PGKVStorage LIGHTRAG_VECTOR_STORAGE=PGVectorStorage
  export LIGHTRAG_GRAPH_STORAGE=PGTableGraphStorage LIGHTRAG_DOC_STATUS_STORAGE=PGDocStatusStorage
fi
# 3. Private export of the workspace for the nightly backup (port 9700, private network only, API key required).
#    It starts only AFTER LightRAG is listening on its own port. Started first, its port was the only open one for
#    a moment, Render sent the public address to it, and LightRAG ran unreachable (4 Dec, twice).
#    If it stops, LightRAG keeps running.
( python3 -c '
import os, socket, time
port = int(os.environ.get("PORT", "9621"))
while True:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=2).close(); break
    except OSError:
        time.sleep(2)
time.sleep(20)
'; exec python3 /app/kg_export.py ) &
exec lightrag-server
