# Dashboard / Release Center synchronization

_Last updated: 2026-10-29 · Codex · dashboard flag enforcement repair_

Root cause: the right-side Dashboard links were unconditional, and the existing dashboard
pages/APIs did not enforce live_testing_dashboard. Release Center correctly reported PROD OFF,
but that setting did not control those links or routes.

The application now hides all Dashboard links until the current-environment flag is ON.
The Dev Area Research operations card uses the same flag. Server guards cover the pretty URL,
direct HTML path (including HEAD), dashboard, transcript, journey and read-only operations APIs.
OFF returns404 before any dashboard reads. Data collection, withdrawal, and research retention
are independent: this dashboard-visibility fix does not disable production capture.

Registry remains dev=true/prod=false. Four isolated routing/registry tests, research backend
regressions and synthetic browser ON/OFF navigation checks passed. Source commit:
18c83412ae8c6d354127850040af754f36d50e39, based on current shared dev/main8e81cdc2.
Only five scoped files changed; unrelated local work was not published.

User confirmed Render workspace My Workspace (tea-d96e0v58nd3s73bat120). Staging deployed
successfully (dep-dbhr7g29lscs738s1cmg), then main was fast-forwarded to the same tested revision.
Production deployed successfully (dep-dbhr8mfb9u1s73cmp480). Both public /api/version endpoints
now report commit18c83412ae8c: production dashboard=false, development dashboard=true.
No extra deploy was triggered; both services deployed automatically from their branch updates.

Authenticated hosted dashboard navigation was not exercised because local site credentials were
unavailable. Browser/route tests verified ON/OFF behavior using synthetic authenticated requests;
the live checks confirm deployment revision and runtime flag values. No research data was queried.
