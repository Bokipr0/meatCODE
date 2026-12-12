# Last updated: 2026-12-12 15:56 UTC · Claude (Sonnet 5.5) · review fixes: MIN_SNIPPET_CHARS. Prev: 2026-12-10 18:00 UTC NEW — vocabularies and defaults
"""Vocabularies mirror the CHECK constraints of db/migrations/0045_memory_service.sql; defaults are tunable and listed in the report."""

CATEGORIES = ("persona", "interests", "vocabulary", "style", "sensitive")
KINDS = ("persona", "interest", "term", "style", "avoid", "snippet")

# Which categories a fact of each kind may carry. 'sensitive' is its own opt-in (design doc 2.4): health, finances,
# politics, religion and similar are never extracted unless the user ticks that category for the import.
KIND_CATEGORIES = {
    "persona": ("persona", "sensitive"),
    "interest": ("interests", "sensitive"),
    "term": ("vocabulary",),
    "style": ("style",),
    "avoid": ("interests", "style", "sensitive"),      # settled / avoided topics, or "do not write like this"
    "snippet": ("persona", "interests", "vocabulary", "style", "sensitive"),
}

AGENTS = ("query_rewriter", "retriever", "answer_writer")

# Raw uploads: default and MAXIMUM 24 hours (AGENT_BRIEF.md: nothing is retained beyond 24h in v1). Drafts expire with the raw upload.
RAW_TTL_HOURS = 24
MAX_PASTE_CHARS = 12000          # also the input ceiling of the default distiller; bounds the cost of one import
MAX_FACTS_PER_IMPORT = 40
MAX_FACT_CHARS = 300
MAX_SNIPPET_CHARS = 300
MIN_SNIPPET_CHARS = 10                    # a 1-3 character 'snippet' would match almost any source and prove nothing
MAX_LABEL_CHARS = 80
SUMMARY_MAX_CHARS = 400

# Maintenance defaults (tunable).
ACCESS_LOG_DAYS = 90
DECAY_HALF_LIFE_DAYS = 90
DECAY_MIN_INTERVAL_DAYS = 1
WEIGHT_FLOOR = 0.05

# Pack slicing defaults (tunable; the similarity floor is to be calibrated by the offline comparison in deliverable 5).
PACK_MAX_TERMS = 20
PACK_MAX_INTERESTS = 20
PACK_MAX_SETTLED = 20
PACK_MAX_STYLE = 10
PACK_MAX_SNIPPETS = 5
MIN_SNIPPET_SIMILARITY = 0.30

EMBED_DIM = 1024                 # bge-m3
PLACEHOLDERS = ("[email]", "[phone]", "[address]", "[secret]", "[link]", "[contact]", "[person]", "[handle]", "[ip]", "[number]")
