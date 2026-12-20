# Last updated: 2026-12-20 00:20 UTC · Claude (Sonnet 5.5, advisory 2 fork) · benchmark cell classic-partial: the same gate over a frozen list of paper ids instead of the relevance pool (GATED_SQL_IN, select_in); nothing existing changed · Prev: 2026-12-19 UTC · Claude (Sonnet 5.5) · request-phrasing words ("walk me through", "come from", "tell me") no longer count as specific search terms: search_text() · Prior 2026-12-12 · NEW — relevance gate for the classic Oracle's keyword retrieval
"""Relevance gate: the Oracle no longer hands Claude (and cites to the user) six papers for every question.

THE DEFECT (reproduced 12 Dec 2026 on the dev corpus, 341 citable sources): `_retrieve_sources()` ranks the corpus with
Postgres full-text search and returns the top ORACLE_TOP_K=6 rows whose ts_rank_cd is merely > 0. The strict AND query
matches nothing for a natural question, so the OR-fallback runs, and an OR query matches any paper containing ONE of
the question's words. In a corpus about meat flavour, words such as "meat", "flavor", "aroma", "compound", "food" are in
most papers, so almost every question got exactly six sources: 8 of 9 probe questions (pizza-dough hydration, a made-up
compound, the plant-based market in Brazil...) returned six, shown as citations and used as "grounding". The 1 Nov
tester session reported the same (39 of 41 answers with exactly 6 sources).

THE GATE: in the fallback path, a paper is kept only if it contains enough of the question's SPECIFIC terms. Each term
is weighted by how rare it is in the citable corpus (idf = ln((N+1)/(df+0.5)); a term no paper contains gets the
highest weight, so a made-up word counts heavily against). A paper's coverage is the share of that weight it contains;
below MIN_COVERAGE (0.40) it is dropped. Papers that pass keep the ORIGINAL ranking (ts_rank_cd of the OR query), so
only the cut is new. Rules fixed on a 48-question calibration set (analysis/oracle_eval/gate_audit.py): only the 8
most specific terms count (long guided queries stay comparable); hyphenated compounds ("off-flavors",
"2-methyl-3-furanthiol") are skipped because their parts are already terms and the compound is often absent only by
spelling. The result is 0..ORACLE_TOP_K sources; 0 is the honest "the corpus does not cover this".

The strict AND path is unchanged and not gated: every paper it returns contains all of the question's words.
Coverage is computed over the WHOLE citable corpus in one statement (an earlier draft judged only the top 60 by the
old rank, which is dominated by generic words, and lost papers matching the rare terms: caught by the audit).

NOT solved here (measured, documented): keyword matching cannot tell a made-up compound from a spelling variant, so a
question made of generic words plus one invented name can still keep a source, and a genuine question using a rare
variant ("juicier" against "juiciness") can lose all of them. The next step for both is a short model relevance check
over the candidates (platform_docs/ORACLE_GROUNDED_RETRIEVAL.md).

A failure in the gate never breaks answering: select() falls back to the old query and says so on stderr.

SECOND DEFECT (found 19 Dec 2026 on the staging A/B log): the gate's own weighting punished ordinary questions. A term
no paper contains gets the HIGHEST weight (that is how a made-up compound is caught), but the same is true of the words
people use to PHRASE a request. "Where does meaty flavor come from when meat is cooked? Walk me through the roles of
juice, fat, the meat matrix and processing" has the eight "most specific" terms walk (in 0 papers), come (1 paper),
juice, matrix, meaty, cook, fat, role: "walk" and "come" alone are 42% of the weight, so no paper reaches the 40% cutoff
and the answer got NO sources, although the corpus holds papers on every content word. 4 of 11 logged corpus answers had
retrieved nothing. search_text() removes those phrasing words before the search and before the weights are computed
(PHRASING below); a question made only of them is left whole. Made-up technical names are untouched: they are not on the
list, so "zorbylene-7" and "blorvenol" still pull their weight against a paper.
"""
from __future__ import annotations

import os
import re
import sys

MIN_COVERAGE = float(os.environ.get("ORACLE_MIN_COVERAGE", "0.40"))   # 0 turns the gate off (old behaviour)
PHRASING_FILTER = os.environ.get("ORACLE_PHRASING_FILTER", "1") != "0"  # 0 = keep every word of the question (old behaviour)

# Words that phrase a request and say nothing about the subject. Only words that are RARE in scientific abstracts matter:
# a common word has a low weight anyway. Whole words, lower case, the usual inflections; deliberately conservative
# (no "mean", "like", "level", "step": they can be content words in this field).
PHRASING = frozenset("""
walk walks walked walking come comes came coming tell tells told telling talk talks talked talking
give gives gave giving show shows showed showing help helps helped helping know knows knew knowing
need needs needed want wants wanted please thanks thank wonder wonders wondering curious interested
understand understanding explain explains explained explaining describe describes described describing
list lists listing share shares sharing teach teaches guide guides overview summary summarize summarise
summarizing summarising brief briefly idea ideas suggest suggests suggested suggestion suggestions
try tries tried trying figure figures figuring tackle going gonna wanna gotta kindly
""".split())

# Function words: they carry no subject either, so they do not count as "something left" after the phrasing is removed.
_FUNCTION = frozenset("""
a an and are as at be been but by can could did do does for from had has have how i if in into is it its me my of on or our
shall should so some than that the their them then there these they this those through to up us was we were what when where
which who why will with would you your about
""".split())
_WORD = re.compile(r"[^\s]+")


def search_text(question):
    """The question without its request-phrasing words: what the search and the gate's term weights are built from.
    A question that is nothing BUT phrasing words ("walk me through it") is returned unchanged."""
    if not PHRASING_FILTER:
        return question
    kept = [w for w in _WORD.findall(question) if w.strip(".,;:!?()[]{}\"'").lower() not in PHRASING]
    text = " ".join(kept).strip()
    left = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9-]*", text) if w.lower() not in _FUNCTION]
    return text if left else question


MAX_TERMS = 8                                                         # most specific query terms that count

# One statement, named parameters: minrel, question (for the terms), or_query (for the ranking), min_cov, max_terms, limit.
GATED_SQL = """
    WITH pool AS (
        SELECT id, search_vec FROM sources
        WHERE search_vec IS NOT NULL AND (relevance_llm IS NULL OR relevance_llm >= %(minrel)s)
    ),
    n AS (SELECT count(*)::float AS n FROM pool),
    terms AS (
        SELECT DISTINCT lexeme AS lex FROM unnest(to_tsvector('english', %(question)s)) WHERE lexeme !~ '-'
    ),
    w AS (
        SELECT t.lex,
               ln(((SELECT n FROM n) + 1) /
                  ((SELECT count(*) FROM pool p WHERE p.search_vec @@ plainto_tsquery('simple', t.lex)) + 0.5)) AS idf
        FROM terms t
    ),
    wk AS (SELECT lex, idf FROM w ORDER BY idf DESC, lex LIMIT %(max_terms)s),
    tot AS (SELECT sum(idf) AS total FROM wk),
    cov AS (
        SELECT p.id, sum(wk.idf) / tot.total AS coverage
        FROM pool p JOIN wk ON p.search_vec @@ plainto_tsquery('simple', wk.lex), tot
        GROUP BY p.id, tot.total
    )
    SELECT * FROM (
        SELECT s.id, s.name AS title, s.year, COALESCE(s.journal, s.venue) AS journal, s.venue,
               s.doi, s.url, s.abstract, s.main_claim,
               ts_rank_cd(s.search_vec, websearch_to_tsquery('english', %(or_query)s)) AS rank,
               cov.coverage
        FROM sources s JOIN cov ON cov.id = s.id
        WHERE cov.coverage >= %(min_cov)s
    ) gated
    WHERE rank > 0
    ORDER BY rank DESC, id
    LIMIT %(limit)s
"""


def params(question, or_query, min_relevance, limit, min_coverage=None):
    return {"minrel": min_relevance, "question": question, "or_query": or_query, "max_terms": MAX_TERMS,
            "min_cov": MIN_COVERAGE if min_coverage is None else min_coverage, "limit": limit}


def select(pg_rows, question, or_query, min_relevance, limit, ungated, min_coverage=None):
    """The gated fallback retrieval. `ungated()` is the old query (called when the gate is off or fails)."""
    p = params(question, or_query, min_relevance, limit, min_coverage)
    if p["min_cov"] <= 0:
        return ungated()
    try:
        return [dict(r, coverage=round(float(r["coverage"]), 3)) for r in pg_rows(GATED_SQL, p)]
    except Exception as e:  # noqa: BLE001 — the answer path must survive a gate problem
        sys.stderr.write("[oracle] relevance gate skipped: %s\n" % type(e).__name__)
        return ungated()


# ---- benchmark cell classic-partial (decisions D29, D35): the same gate over a FROZEN LIST of paper ids --------------------------
# The pool is the list (benchmark.corpus_manifest, server/oracle_benchmark.py), not `search_vec IS NOT NULL AND relevance_llm >= 60`.
# Everything else is the production gate: the term weights (idf) and the coverage are computed over the papers of the list, the cut
# is MIN_COVERAGE, the ranking is the OR query's ts_rank_cd, the answer has 0..limit papers. Built from GATED_SQL by replacing its
# pool clause; if that clause ever changes, GATED_SQL_IN is None and the cell refuses to answer (it never falls back to another pool).
_POOL_CLAUSE = "WHERE search_vec IS NOT NULL AND (relevance_llm IS NULL OR relevance_llm >= %(minrel)s)"
GATED_SQL_IN = GATED_SQL.replace(_POOL_CLAUSE, "WHERE search_vec IS NOT NULL AND id = ANY(%(ids)s)") if GATED_SQL.count(_POOL_CLAUSE) == 1 else None


def select_in(pg_rows, question, or_query, ids, limit, ungated, min_coverage=None):
    """The gated fallback retrieval over the papers in `ids`. `ungated()` is the plain OR query over the same ids (gate off).
    Unlike select(), an error is not swallowed: the cell must not answer from a different pool or a different rule."""
    if GATED_SQL_IN is None:
        raise RuntimeError("the gate query changed: the benchmark pool clause was not found")
    p = params(question, or_query, 0, limit, min_coverage)
    p["ids"] = [int(i) for i in ids]
    if p["min_cov"] <= 0:
        return ungated()
    return [dict(r, coverage=round(float(r["coverage"]), 3)) for r in pg_rows(GATED_SQL_IN, p)]
