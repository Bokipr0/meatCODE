_Last updated: 2026-12-19 UTC · Claude (Fable 5.2) · PROD switches are live (code on dev; production needs migration 0045 and a release) · prev 2026-07-23 · Advisory · feature flags + the Release Center_

# The Release Center — control what's live, per feature

Your private cockpit for deciding, feature by feature, what's visible in **dev** vs **production** — without touching code. Deploy your code once; turn features on where and when you want.

## The idea in one line

Every experimental feature is wrapped in a **switch** that's ON in dev and OFF in prod. The code ships to both environments, but a feature only *appears* where its switch is on. Flip it on for prod when you're ready.

## Open it

Double-click **`release-center.command`**. It starts a local server (admin powers on) and opens the dashboard at `http://localhost:8000/app/release-center.html`. It runs only on your Mac — it is never public.

You can also press **H** anywhere inside the dev app to slide the Release Center open as an overlay (H or Esc to close). On your local cockpit it's fully interactive; on the hosted dev site it opens **read-only** (viewing only — changing and deploying happen on your Mac). It never appears on production.

## Use it

1. Each feature has two switches: **Dev** and **Prod**. Flipping one saves to `features.json` instantly.
2. Flip a feature ON for **Dev**, then hit **Deploy to staging** — check it on your `meatcode-dev` URL.
3. Happy? Flip it ON for **Prod**, then hit **Promote to production**. A Terminal window opens where you type `yes` to confirm. It goes live.
4. The Deploy / Promote buttons just launch your existing `deploy-dev.command` / `promote-to-prod.command`, so every safety prompt stays.

Nothing reaches users until you Promote.

## Roll back a bad release

Open the Release Center (locally) and scroll to **Version history**. Every promotion is a saved snapshot, listed newest-first, with the one that's currently live marked. Click **Roll back to this** on any earlier snapshot, confirm, and production redeploys that exact version (~1–2 min). You can roll forward again the same way — nothing is lost. Only real snapshots can be targeted (the server rejects anything that isn't a `prod-…` tag), and it's available on your local cockpit only, since rolling back drives git.

The list is empty until you've promoted at least once — each Promote creates a snapshot.

## How it works (so you can trust it)

- **`features.json`** (committed, at the repo root) holds every flag with a `dev` and a `prod` boolean. One file, both environments — each server reads only its own column based on `APP_ENV`.
- The mockup fetches `GET /api/flags` on load and turns on any feature that's on for its environment (each becomes a `ff-<name>` body class).
- The write/deploy endpoints and the dashboard page exist **only** on the local cockpit: they require `RELEASE_CENTER=1` (set solely by `release-center.command`, never on Render) **and** a loopback caller. On any hosted server they return 404 — verified.

## Adding a feature flag

1. Add an entry to `features.json`:
   ```json
   "my_feature": { "label": "My feature", "description": "What it does.", "dev": true, "prod": false }
   ```
2. Gate the feature on `body.ff-my_feature` in CSS, or check it in JS (`document.body.classList.contains('ff-my_feature')`).
3. It now appears in the Release Center automatically.

## Flag #1: the new logo

`new_logo` is wired as the first example (currently a placeholder restyle of the wordmark until the real asset is dropped in). It's ON in dev, OFF in prod — so staging shows it and the public site doesn't. Drop the real logo file in and it swaps in behind the same switch.

## DEV switches are live (2026-11-22)
Flipping a **DEV** switch in the Release Center now changes the **dev site within seconds — no deploy needed** (reload the dev page). The switch is saved to `features.json` as before AND written to the dev database table `feature_flag_overrides` (migration 0036); every dev server merges those rows into its flags (cached ~5 s). The page shows `dev · live` next to the toggle when this is working, and `dev · saved` when only the file could be saved (the toast then says "Deploy to update staging").
- **Production is unchanged:** PROD switches still change only through *Promote*; the table rejects any non-dev row and production never reads it.
- **Needs:** the local cockpit must run the new code (**restart** `release-center.command`) and its `.env.dev` `DATABASE_URL` must be the dev database.
- **If the file and the live value ever differ** (e.g. someone edits `features.json` and deploys), the live dev value wins on the dev site until that switch is toggled again; the Release Center always shows the live value.
- **Stale servers can no longer hide this:** `release-center.command` reuses a running Release Center only if it supports live dev switches; an older server of ours on port 8000 is stopped and replaced. If dev switches ever can't go live (old server, dev database unreachable), the page shows a red-bordered **"Dev switches are NOT live right now"** notice and the toggle label stays `dev · saved`.

## PROD switches are live too (2026-12-10)
Lior's decision: flipping a **PROD** switch changes the production site within seconds, with no confirmation and no Promote.
- **How:** the toggle is saved to `features.json` and written to `feature_flag_overrides` in the **production** database (migration `0045`, accepts only `env = 'prod'`). A production server merges those rows into its prod column every 5 seconds. The dev table from `0036` still accepts only `env = 'dev'`.
- **Who can write:** only the local cockpit started by `release-center.command`, which sets `RELEASE_CENTER=1` and `RELEASE_CENTER_LIVE_PROD=1`. It finds the production database as the `DATABASE_URL` in `.env` (before `.env.dev` is laid over it). Hosted servers never write.
- **One-time step:** the production server must run this code. Until it does, the page says "Production does not follow live switches yet" and labels prod switches `saved`; the server reports support as `live_switches` in `/api/version`.
- **Switches in every module:** the Features tab of a module has the same Dev and Prod switches as the All features list.
- **No Promote button.** A switch can only show a feature whose code is already on production. When a feature is ON for production and its newest code is not there, a marked box appears with a big **Release code to production** button (the same guarded release as before, with its confirmation). The bottom button only says **Deploy to staging**.
- **If the two ever differ:** the live production value wins on the site and is what the Release Center shows; the file is the fallback when the table has no row for a feature.
- **Status on 19 Dec 2026:** the code is on `dev`. Production follows live switches only after (1) migration `0045` is applied to the production database and (2) this code is released to production. Until then a PROD switch is saved to `features.json` only.
