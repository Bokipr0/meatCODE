# V2 Oracle follow-up — 29 October 2026

Owner confirmed removing feedback and session-settings controls from the automatic login flow,
local two-word topic titles without an extra LLM request, and moving the whole welcome group lower.

The passive Demo testing label remains. Original questions and manual titles stay unchanged.
Automatic post-login capture, production-only intake, existing internal-browser exclusions and bot
filtering remain unchanged. Optional explicit-consent mode retains its existing privacy interface.
The rounded composer is shorter, starter buttons centered, and multiline input still expands.
The existing light avatar, hover delete control and Release Center flags are preserved.

Validation: Chromium fixtures pass automatic capture, question/answer collection, development
exclusion, provider masking, optional-mode withdrawal, topic titles, composer size and centering,
mobile multiline input, avatar customization, deletion and flag behavior, with no page errors.
All traffic was mocked; no live research writes or model requests were made.

Release: ed103052fcbc is live on staging and production (verified /api/version). Hosted UI remains behind the existing password gate; visual/functional QA used mocked local browser fixtures.
