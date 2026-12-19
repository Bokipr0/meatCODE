## Current Implementation

**SDKs:** Microsoft Clarity web client; bundled PostHog browser 1.442.0; first-party Neon API
**Captured:** 2026-10-30

### Initialization

`app/assets/user-research.js` loads after the site gate. Collection starts only when the production research configuration permits it and the applicable consent/demo policy is active. Clarity is loaded from the configured project; PostHog is loaded from the repository’s vendored SDK.

### Client vs Server

The browser creates allow-listed lifecycle events. `/api/research/*` validates and writes consented events to `user_research`; Clarity and PostHog receive restricted provider payloads directly from the browser.

### Call Routing

The `event()` wrapper in `app/assets/user-research.js` queues first-party events, emits Clarity events/tags, and emits a sanitized PostHog event. Oracle transcript capture uses a separate consent-gated route.

### Identity Management

A random UUID in `localStorage` (`mc_oracle_history_client_v1`) represents one anonymous browser profile across same-origin tabs. Every tab retains a separate session UUID in `sessionStorage`. The browser UUID is sent as `user_ref` to Neon and as a Clarity custom user ID. PostHog uses a separate random in-memory identity with person profiles disabled. There is no login-backed or cross-device identity.

### Environment Variables

Research configuration uses `USER_RESEARCH_ENABLED`, `RESEARCH_DATABASE_URL`, `RESEARCH_DATABASE_REQUIRED`, the Clarity project configuration, and PostHog public ingestion configuration. Secrets are not exposed to the browser.

### Error Handling

Provider and first-party requests are non-blocking. Failed batches are not retained locally. Server validation constrains event names, scenes, UUIDs, text limits, timing, errors, and source counts.

### Shutdown / Flush

Queued first-party events flush in bounded batches. Stopping research aborts pending requests, clears tab-scoped state, opts out PostHog, stops Clarity, and requests first-party deletion for the current tab session.
