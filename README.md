# MeatCODE

_Last updated: 2026-11-21 18:32 UTC · Claude (Haiku 5.5) · README review: updated product surface (Science/Ecosystem nav), restated phase and launch timing, added open Oracle credential blocker_

**Open Meaty Flavor & Aroma Initiative — GFI Israel.**

MeatCODE is a pre-competitive knowledge and collaboration platform that helps the alternative-meat
sector solve one of its hardest sensory barriers: *meaty flavor and aroma.* The core hypothesis is
that compelling meaty flavor should be engineered primarily as **process flavor** — the
cooking-generated chemistry that emerges from the right interaction of precursors, lipids, matrix,
and heat — and translated into plant-based, cultivated, and hybrid systems.

The product surface is the mockup at `app/meatcode_mockup.html`. The primary nav is **Oracle** (RAG chatbot grounded
in a curated literature corpus), **Science** (molecular and mechanistic database, which replaced Research on 26 Oct
2026; the Research chip is hidden behind a flag), and **Ecosystem** (worldwide expert and organization network,
formerly Map). Simulate has been removed from the primary nav. Analytics is a labelled demo workspace. The Protocol
Library is reachable from the app. The nav was last recorded in `PROJECT_STATE.md`; check there for the current state.

## For agents and contributors
Start with **[`START_HERE.md`](./START_HERE.md)**, which gives the reading order and every external system.
The core files are **[`ROLES.md`](./ROLES.md)** (who owns what), **[`CLAUDE.md`](./CLAUDE.md)** (operating
protocol and the three-homes model), and **[`PROJECT_STATE.md`](./PROJECT_STATE.md)** (current technical status).
In short:

- **Code, docs, mockup, SQL** live in this git repo, which is the single source of truth.
- **Structured data** (literature, molecules, experts, protocols) lives in **Neon Postgres**. Query it live; don't copy it into the repo.
- **Tasks and priorities** live in **Asana**.
- Agents build and verify locally, then stage requested changes as named files/patches in
  `Release Center/kg-queue.txt`. They do not run git or publish commands. Lior reviews and approves
  publication by running **`Release Center/push-kg.command`**; production promotion is a separate
  explicit decision.

## Quick start
```bash
cp .env.example .env        # fill in ANTHROPIC_API_KEY, DATABASE_URL, etc. (.env is gitignored)

# Local server (serves the mockup, the Oracle at /api/ask, and the Neon-backed /api/* read endpoints):
python3 server/meatcode_server.py        # or double-click "Release Center/run-local.command"
# Health check: http://localhost:8000/api/health  (expects db: true when DATABASE_URL is set)

# Then open the product at http://localhost:8000.
# Opening app/meatcode_mockup.html straight from disk skips the server, so the Oracle and data views won't load.
```

Without `DATABASE_URL` the server still serves the static pages and the Oracle; the data endpoints return
503 and the pages fall back to their labelled offline copy.

## Status
2026 is the **validation year**, not launch. The current phase is **Phase 2, MVP knowledge hub (Sep–Nov 2026)**:
a narrow, validated MVP for about 50 closed testers by the end of 2026. The public launch was planned for the end
of October 2026. The Oct 29 release went live with the user-testing and analytics flags on, but whether the public
launch has happened is not recorded here, so check Asana and `PROJECT_STATE.md` before stating a launch status.
The corpus holds about 818 citable sources, and the open problems are corpus trust (only about 39% pass the
Oracle's relevance gate) and the paper-to-molecule bridge. The live task list is in Asana.

**Known blocker: the Oracle may not answer.** The last recorded production logs (28 Oct 2026, and again on the
updated-key deploy) show `401 authentication_error invalid x-api-key` from Anthropic. A valid key must be deployed
to the original MeatCODE Render service (`srv-d96ftplaeets73da7vng`) and tested with a real signed-in answer. The
health endpoint only checks that a key is configured; it does not prove model access. No later record confirms the
fix, so treat the Oracle as unverified until a real answer comes back.

---
_Owner/supervisor: Daniel Dikovsky (GFI IL Head of SciTech). Author/core execution: Lior Teper._
