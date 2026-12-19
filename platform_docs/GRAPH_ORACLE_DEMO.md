# Knowledge Graph Oracle demo

_Last updated: 2026-11-18 · Codex · native LightRAG feedback synchronization and provenance pages._

Start `Release Center/demo-graph-oracle.command`, then open http://localhost:18806/app/modules/graph-oracle.html. The Dev Area contains an Oracle experiments section. The product navigation adds Graph Oracle when its connection reports ready.

## Data and model

`KG_ORACLE_GRAPH_PATH` points to a LightRAG GraphML export. The launcher defaults to `/Users/lior/LightRAG/rag_storage/graph_chunk_entity_relation.graphml`. This is a separate graph source. The existing literature Oracle still owns `/api/ask` and its Neon retrieval.

The demo ranks graph entities lexically, expands their adjacent connections and sends the bounded extracted records to Claude Sonnet via the existing server client. `KG_ORACLE_MODEL` optionally selects another compatible Anthropic model. Lior explicitly approved sending selected extracted entity descriptions, relationship descriptions and evidence IDs to Anthropic on 17 November 2026. Original paper text is not read by this adapter.

The model selects stage assignments and relationship IDs. The server filters them against the retrieved graph and limits each stage to three components. Unsupported stages remain empty. The five arrows describe navigation order. Expanded edges retain their original directed/undirected semantics. Descriptions are extracted evidence, not expert-validated facts.

## Map lifecycle

Ingredient/process questions trigger map generation when supported entities can be selected. Company-only answers receive no new map. Each map records graph digest, overlay revision, source IDs, entity IDs, edge IDs, parent map and process family. Sidebar stages open diagrams in the conversation. Entity clicks reveal descriptions, graph identifiers, chunk references and paper filenames from the export. Earlier maps collapse in the sidebar. An earlier map can seed a new conversation through a question/comment form.

Conversations and diagram selections persist in this browser tab's session storage. Server snapshots persist under `KG_ORACLE_STATE_DIR`, defaulting to `meatcode_oracle/` beside the graph export, outside the served website. Session capabilities restrict access to map IDs. This is demo session attribution, not a verified account identity or production research-log integration.

## Feedback and graph updates

Corrections append source-linked, unverified feedback annotations to a shared graph overlay in `state.json` (including explicit feedback nodes and `annotates` edges under `graph_updates`), increment its revision, and regenerate an individual map. Retrieval includes those annotations on matching entities for later questions. Browser session identifiers are excluded from model-visible annotations. Feedback request IDs prevent duplicate contributions after retries. An annotation persists even when reasoning fails, so retry can regenerate the map without losing the contribution.

`KG_ORACLE_LIGHTRAG_URL=http://127.0.0.1:9621` enables the native writer. The development environment and local launcher now configure it. The writer verifies that LightRAG is serving the exact configured graph directory and that its pipeline is idle. It creates a MEATCODE_FEEDBACK entity and low-weight annotation links through the running service's graph APIs, which update entity and relationship vector indexes. Scientific stage selection excludes these annotation nodes and their edges. Contributions remain available as provenance-labelled feedback context.

The private state also acts as a durable outbox. A background worker retries pending updates, including after a server restart. Unique contribution IDs and create/edit recovery prevent duplicates and repair partial graph/vector writes. The UI reports enabled/synchronized/pending status. If LightRAG is unavailable, the contribution and regenerated map remain in the local outbox while native synchronization retries.

Each contribution gets a private Markdown page under `meatcode_oracle/wiki/feedback/`, recording its map, entity IDs, graph version and unverified contribution text. These are local Wiki source pages. A separate LLM Wiki application was not identified in the supplied folder. Native LightRAG graph/index synchronization is implemented and verified.

## Verification and current limits

Sixteen graph backend tests cover real IDs, edge direction, noningredient suppression, feedback durability/idempotency, ownership, invalid feedback IDs, empty retrieval, lineage, pending retries, partial writes, Wiki-page provenance, graph-directory mismatch, pipeline busy handling and annotation isolation. Six existing Oracle presentation tests also pass. Synthetic browser tests cover five stages, stage/entity clicks, previous maps, chat forks, feedback revision, reload and company-only suppression.

The actual local export was read successfully, with 5,101 entities and 6,240 connections. The initial live Sonnet call returned 401. At Lior’s explicit request, the supplied key was installed in local .env.dev and LightRAG .env (primary LLM field only, file permissions 0600). The restarted real graph-only request succeeded with 11 entities and 10 existing connections. This confirms integration, not expert-adjudicated scientific quality. Synthetic browser fixtures were tested separately; a real-answer browser preview was also captured.

The live server test uses a temporary state directory to keep verification records separate. The normal launcher uses persistent storage beside the graph. Hosting this module requires provisioning the private graph and a persistent state location on the server. The Mac path is unavailable on Render. This change is local and has not been published.

## Native writer verification on 18 November

Verified the installed LightRAG 1.5.7 API contract against local source and upstream documentation. A separate temporary instance with synthetic records verified one feedback node, two annotation connections, three total entity vectors (including two test entities), two relationship vectors, persisted Wiki page, successful outbox completion and a duplicate-free retry. The test instance was stopped afterward. No synthetic records were inserted into the user's scientific graph. The local real preview was restarted and reported native synchronization enabled. Browser fixtures still pass map navigation, expansion, forks, feedback, reload and company suppression.
