# The improved Graph Oracle: settings, checks, switching it off

_Last updated: 2026-12-29 22:49 UTC · Claude (Opus 5.6, advisory 2) for Lior · NEW_

The Graph Oracle's search and answer step follow the improved graph version that was built for the benchmark. Code: `server/graph_improved.py`; the page, the
process maps, the guided questions and the reply shape stay in `server/graph_oracle.py`. The blind test (`server/oracle_ab.py`) uses the same engine.

## What happens for one question
1. Search terms from the question (or the guided step's own search phrase), one embedding, one read-only visit to the LightRAG database.
2. A reranker reads the question and keeps 8 passages; each paper gets a short study card; one short call says whether the papers agree; a rule sets the evidence tier.
3. The answer model writes the page's JSON. It cites papers by number, and the page lists them under the answer.

If the search or the answer step fails, the earlier search and model answer the question. The reply says which one did: `retrieval` is `improved_v1`, or `lightrag_query` / `keyword`.

## Settings (Render, dev service; never in the repository)
| Name | What it is |
|---|---|
| `KG_ORACLE_IMPROVED_DATABASE_URL` | read-only login to the LightRAG database (SELECT on four tables, nothing else) |
| `KG_ORACLE_IMPROVED_DEEPINFRA_KEY` | embeddings and reranker |
| `KG_ORACLE_IMPROVED` | `0` switches the improved version off; anything else, or not set, leaves it on when the two settings above are present |
| `KG_ORACLE_IMPROVED_MODEL`, `KG_ORACLE_IMPROVED_EFFORT` | the answer model and its effort (default `claude-sonnet-5-5`, `high`) |
| secret files `evidence_cards_v1.json`, `unlisted_papers_v1.json` | study cards and titles of papers outside the corpus table; optional |

Without the first two settings nothing changes, so a service that does not have them (the public site) keeps the earlier Graph Oracle.

## Check after a deploy
- `/api/graph-oracle/status` says `"retrieval": "improved_v1"`.
- Ask one question: the answer shows "Papers cited". An answer usually takes 20 to 40 seconds.
- In the service log, `improved search unavailable` or `improved answer failed` means the earlier version answered; the line names the kind of error only.

## Switch it off
Set `KG_ORACLE_IMPROVED` to `0` on the service and deploy (or restart). No code change is needed.

## Good to know
- The user research table accepts only the two older search names, so the page sends it an empty value for the improved version; the staging log and the blind test's log hold `improved_v1`.
- This is not the benchmarked cell itself: the page keeps its own answer format, word limit and process map, and no benchmark prompt is used.
