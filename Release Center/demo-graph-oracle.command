#!/bin/bash
# Last updated: 2026-11-17 · Codex · local graph Oracle preview.
set -e
cd "$(dirname "$0")/.."
export APP_ENV=dev
export KG_ORACLE_GRAPH_PATH="${KG_ORACLE_GRAPH_PATH:-/Users/lior/LightRAG/rag_storage/graph_chunk_entity_relation.graphml}"
export KG_ORACLE_LIGHTRAG_URL="${KG_ORACLE_LIGHTRAG_URL:-http://127.0.0.1:9621}"
export PORT="${PORT:-18806}"
( sleep 2; open "http://localhost:${PORT}/app/modules/graph-oracle.html" ) &
python3 server/meatcode_server.py
