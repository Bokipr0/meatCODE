# Oracle v2 implementation

_Last updated: 2026-10-29 · Codex · source: Sweet Memories/v2 notes.docx and attached steak/data image_

Changes: removed corpus/FTS technical line, long landing paragraph and starter instruction.
Kept the welcome heading. Cards now read Curated, Responsive and Human Validated, each with one
short line; Human Validated describes scientific review, not a promise that every answer is verified.
The footer Demo testing indicator is passive; Testing settings beside the user card retains
feedback, deletion and internal-browser exclusion. Capture rules and backend storage are unchanged.
History delete is a circular transparent control with cross on hover/focus, and visible cross on touch.
Release Center demo_badge and meatcode_avatar switches are ON in dev/prod; dashboard remains OFF prod.

The new default icon is app/assets/meatcode-avatar.jpg, optimized384px JPEG, generated using the
built-in image-generation tool. Clicking it opens upload/reset controls. A selected image is decoded,
center-cropped to256px, saved as WebP in this browser only, and persists across reload. Max upload5MB,
PNG/JPEG/WebP; SVG/HTML are not accepted. Reset restores the deployed default. This is not a
shared server upload. Release Center can restore the M avatar by turning meatcode_avatar OFF.

Generation prompt: Create a single square premium app avatar icon for MeatCODE, a GFI-inspired
meaty-flavor science platform. Reference mood: realistic grilled steak transitioning into luminous
teal data particles. Compose a compact elegant grilled meat cross-section on left smoothly dissolving
into a few bold seaweed-teal molecular nodes and digital particles on right. Deep near-black teal
background, rich warm caramel browned textures, subtle cream highlights, restrained GFI seaweed-teal
palette. Center composition with generous safe margins readable at64px inside a circular crop.
Sophisticated scientific editorial quality, not cartoon, no text, no letters, no logos, no border.
Fresh icon inspired by the reference concept, not an official GFI logo.

Validation: v2 Chromium fixture passes cards, copy removal, passive label, retained settings,
upload/reset/reload, hover deletion, flag OFF and zero JS errors. Dashboard flag tests4/4;
research backend55 tests,3 live-only skips. No model call or live research-data query.
Source2c83323985019fb3e9817be1ca582751a1fd4f7c; staging deployment dep-dbhrj9h42hec73btr8f0 and production deployment dep-dbhrk1h42hec73btsi80. Both live /api/version endpoints report2c8332398501; new switches ON, Dashboard OFF on production. Hosted UI was not authenticated/browser-tested; local browser fixtures plus hosted revision/flag verification establish release status.


## Light line-art revision — 2026-10-29

User requested a light theme and minimal meat line art. New generated master:
app/assets/meatcode-avatar-line-art.png. Deployed default remains the same optimized
app/assets/meatcode-avatar.jpg path (384px,24,076bytes). Browser-specific choices remain unchanged.
Built-in image generator prompt: clean square icon, warm ivory background, seaweed-teal monoline
steak outline connecting to three/four molecular nodes; flat minimal geometry, no texture,
photorealism, gradients, shadow, red meat colors or text; centered for64px circular crop.
Asset blob428894b0ca89b6cd18c7dab5ed575caa4a61e54a; sourcec36810226c50fc2902c1e61233d9378f531be58f.
Staging and production both verified live at c36810226c50; production deploy dep-dbhsl9nf3r2c7383cr2g. No code, feature flags or capture policy changed.


## Additional design alternatives — 2026-10-29

Two built-in image-generation variants saved for selection only; production icon unchanged.
- app/assets/meatcode-icon-geometric.png: geometric emblem. Prompt: one square light ivory
  MeatCODE icon, seaweed-teal bold geometric steak silhouette with ivory negative-space contour
  integrated with three molecular nodes; Swiss modernist identity, compact centered emblem,
  circular-crop margins, no text, realism, gradient, glow or enclosing border.
- app/assets/meatcode-icon-organic.png: organic editorial ink. Prompt: one square ivory MeatCODE
  icon, seaweed-teal flowing steak outline with two spare interior curves transitioning to an
  airy three-node molecular branch; softly imperfect polished ink, scientific notebook character,
  minimal asymmetry and circular-crop margins; no text, realism, gradients, shading or red.
