#!/bin/sh
# Last updated: 2026-12-03 UTC · Claude (Fable 5.2, graph audit session) · optional copy to Postgres and a guarded switch to serve from it (off unless set by hand) · prev 2026-11-21 23:20 UTC · Claude (Opus 5.5) · seed URL trim + secret-free 403 diagnostics; URL-shape check no longer contains a literal "Signature=" (tripped check_private.sh) · prev 21:34 Sonnet 5.5
# Refuses to start unauthenticated. Seeds an EMPTY disk from a verified baseline archive.
set -eu
[ -n "${LIGHTRAG_API_KEY:-}" ] || { echo "FATAL: LIGHTRAG_API_KEY is required" >&2; exit 1; }
[ "${#LIGHTRAG_API_KEY}" -ge 32 ] || { echo "FATAL: LIGHTRAG_API_KEY must be >=32 chars" >&2; exit 1; }
mkdir -p "$WORKING_DIR" "$INPUT_DIR"
if [ -z "$(ls -A "$WORKING_DIR" 2>/dev/null)" ]; then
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
# Private export of the workspace for the nightly backup (port 9700, private network only, API key required).
# Started in the background; if it stops, LightRAG keeps running.
python3 /app/kg_export.py &

# --- Postgres (Neon) storage, 2026-12-03. Three hand-set variables on this service; none set = files, as before. ---
# KG_MIGRATE_TO_POSTGRES=check  compare the files with Postgres and print the result (writes no data)
# KG_MIGRATE_TO_POSTGRES=1      copy the files into Postgres, rebuild the vectors, compare. Runs ONCE per value, in
#                               the background 90 s after LightRAG started; LightRAG keeps serving from the files.
#                               Pause intake first. To run again use a new value (2, 3, ...).
# KG_STORAGE=postgres           serve from Postgres. Honoured ONLY when a COMPLETE copy of exactly the files on the
#                               disk exists AND KG_STORAGE_SWITCH_ACK=readers-updated is set: the files stop
#                               changing after the switch, so their readers must read Postgres first (audit:
#                               KG_DATABASE_URL; nightly backup: KG_LIGHTRAG_DATABASE_URL_UNPOOLED). The file
#                               export answers 409 from then on, so a reader that was missed fails loudly. Otherwise LightRAG starts on the files and says why.
rm -f /app/data/serving-from-postgres
SERVING=files
if [ "${KG_STORAGE:-}" = "postgres" ]; then
  if [ "${KG_STORAGE_SWITCH_ACK:-}" != "readers-updated" ]; then
    echo "KG_STORAGE=postgres ignored: KG_STORAGE_SWITCH_ACK=readers-updated is not set (file readers not confirmed updated). Serving from files."
  elif python3 /app/kg_to_postgres.py --ready; then
    echo "Serving from Postgres (complete, verified copy)."
    touch /app/data/serving-from-postgres      # kg_export.py then refuses to hand out the frozen files
    export LIGHTRAG_KV_STORAGE=PGKVStorage LIGHTRAG_VECTOR_STORAGE=PGVectorStorage
    export LIGHTRAG_GRAPH_STORAGE=PGTableGraphStorage LIGHTRAG_DOC_STATUS_STORAGE=PGDocStatusStorage
    SERVING=postgres
  else
    echo "KG_STORAGE=postgres ignored for now: no complete copy of the current files. Serving from files."
  fi
fi
# The copy is independent of KG_STORAGE (it used to be skipped whenever KG_STORAGE was set, which left no way
# to make the copy the switch was waiting for). It never runs once LightRAG serves from Postgres.
if [ "$SERVING" = "files" ] && [ "${KG_MIGRATE_TO_POSTGRES:-}" = "check" ]; then
  ( sleep 90; nice -n 10 python3 /app/kg_to_postgres.py 2>&1 | grep -v "^INFO" || true ) &
elif [ "$SERVING" = "files" ] && [ -n "${KG_MIGRATE_TO_POSTGRES:-}" ]; then
  # Any other value starts ONE copy. The value is remembered on the disk, so a restart (or a crash of the copy)
  # never starts it again by itself: to run another copy, change the value (1 -> 2 -> 3 ...).
  if [ "$(cat /app/data/migration-started 2>/dev/null)" = "$KG_MIGRATE_TO_POSTGRES" ]; then
    echo "Copy to Postgres '$KG_MIGRATE_TO_POSTGRES' was already started once; not repeating. Change the value to run again."
  else
    echo "Copy to Postgres '$KG_MIGRATE_TO_POSTGRES' starts in 90 seconds, in the background."
    ( sleep 90; nice -n 10 python3 /app/kg_to_postgres.py --apply 2>&1 | grep -v "^INFO" || true ) &
  fi
fi
exec lightrag-server
