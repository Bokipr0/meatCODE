#!/bin/bash
# Last updated: 2026-12-21 08:20 UTC · Claude (Sonnet 5.5, advisory) · NEW (D57): double-click launcher; contains no secret
# run_oldtool_opus_high.command: only the Opus 5.5 high cell on the older search tool (web_search_20250305), about 1.10 USD, about 2 minutes. The first
# high-cell check (run bm-oldtool-20261220-2342) lost its Opus answer when the Mac went to sleep with the lid closed; its Sonnet answer is kept and printed
# next to the new Opus one. Same question, same shared prompt, own run folder, sheet off. Keep the lid OPEN and the Mac on power until it says Done.
HERE="$(cd "$(dirname "$0")" && pwd)"
CELLS="opus-5-5:high" exec "$HERE/run_oldtool_high.command"
