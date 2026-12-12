# Last updated: 2026-12-12 UTC · Claude (Sonnet 5.5) · audit + calibration tool for server/retrieval_gate.py
"""Audit of the Oracle's relevance gate (server/retrieval_gate.py). Prints SQL; run it on the dev database.

  python3 analysis/oracle_eval/gate_audit.py calibration [0.40]
      the batch statement that scores every question of CALIBRATION at several thresholds: how 0.40 was chosen, and the
      baseline to re-run whenever the corpus grows a lot (idf depends on its size).
  python3 analysis/oracle_eval/gate_audit.py check Q05 N11 "any question text" ...
      ONE statement that runs the server's own GATED_SQL (the exact text, same parameters) for each question and returns
      (question, id, rank, coverage): what the Oracle now retrieves in the fallback path. Compare its row counts with the
      c40 column of the calibration (they must be equal: both use the same formula over the whole citable corpus).
  python3 analysis/oracle_eval/gate_audit.py old Q05 ...
      the same for the OLD fallback (top 6 by rank, no gate), for before/after.

The calibration questions are Claude's own paraphrases of the short labels in the 29 Nov core-sync deck (the real wording
is in the User Question Inventory sheet) plus off-topic probes; their ON / MIXED / OFF labels are provisional until
Daniel's answer keys exist.
"""
import os
import re
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
import retrieval_gate as gate  # noqa: E402

with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "audit-not-a-key", "DATABASE_URL": "", "APP_ENV": "dev"}):
    import meatcode_server as server  # noqa: E402

MIN_RELEVANCE = server.ORACLE_MIN_RELEVANCE

CALIBRATION = [  # (id, class, question)
    ("Q01", "ON", "What are the key odorants of beef across studies?"),
    ("Q02", "ON", "How does HS-SPME compare with SAFE for isolating volatiles?"),
    ("Q03", "ON", "Can GC-MS data predict how meaty a sample smells?"),
    ("Q04", "ON", "Which vitamins contribute to meaty flavor?"),
    ("Q05", "ON", "What are typical thiamine levels in beef, pork and chicken?"),
    ("Q06", "ON", "How does pH affect thiamine breakdown into meaty volatiles?"),
    ("Q07", "ON", "Do peptides or free amino acids matter more for meat flavor?"),
    ("Q08", "ON", "Is there a map of flavor peptides in meat?"),
    ("Q09", "ON", "What causes off-flavors in plant-based meat?"),
    ("Q10", "ON", "Can dextrose replace ribose in Maillard reaction flavors?"),
    ("Q11", "ON", "Which amino acids give roast beef notes?"),
    ("Q12", "ON", "What can substitute carnosine in meat flavor?"),
    ("Q13", "ON", "How can muscle exudate be made without animals?"),
    ("Q14", "ON", "Which non-animal ingredients give meat flavor?"),
    ("Q15", "ON", "What role does fat play in meat aroma?"),
    ("Q16", "ON", "What is the latest research on juiciness in meat analogs?"),
    ("Q17", "ON", "How can I make a textured vegetable protein burger juicier?"),
    ("Q18", "ON", "What drives roast flavor in cooked meat?"),
    ("Q19", "ON", "What are the top meat aroma molecules?"),
    ("Q20", "ON", "Which protein hydrolysates are used for meat flavor?"),
    ("Q21", "ON", "How do you test sensory similarity between a plant-based and real meat?"),
    ("Q22", "ON", "What is the weight of each sensory attribute in meat flavor?"),
    ("Q24", "ON", "What are protocols for making protein hydrolysates for flavor?"),
    ("Q26", "ON", "Does hydrolysis boost flavor in plant protein?"),
    ("Q28", "ON", "Which Maillard reaction route forms meaty aromas? Give citations."),
    ("N01", "ON", "What is the role of heme in meaty aroma?"),
    ("N02", "ON", "How does 2-methyl-3-furanthiol form?"),
    ("N03", "ON", "How does cooking method change the odorants of meat?"),
    ("N04", "ON", "How do beef, chicken and pork aromas differ?"),
    ("N05", "ON", "What does GC-O add to GC-MS in flavor analysis?"),
    ("N06", "ON", "What do IMP, GMP and glutamate contribute to umami in meat?"),
    ("N09", "ON", "How are yeast extracts and fermentation used for meat flavor?"),
    ("Q23", "MIXED", "Which patents describe thiamine in meat flavor?"),
    ("Q27", "MIXED", "Which studies have open raw data on meat flavor?"),
    ("Q29", "MIXED", "Which meat flavor topics are the least studied?"),
    ("N08", "MIXED", "What do cultivated meat cells lack for meat flavor?"),
    ("Q25", "OFF", "Which companies make muscle exudate?"),
    ("N07", "OFF", "What are the EU limits on process flavors?"),
    ("N10", "OFF", "Which research groups lead meat flavor research?"),
    ("N11", "OFF", "Explain the compound zorbylene-7 and its meaty aroma"),
    ("P01", "OFF", "What is the capital of France?"),
    ("P02", "OFF", "What is the best hydration for pizza dough?"),
    ("P03", "OFF", "Who won the 2022 World Cup and how good was the food?"),
    ("P04", "OFF", "How much does a cultivated meat bioreactor cost to build?"),
    ("P05", "OFF", "What is the market size of plant-based meat in Brazil?"),
    ("P06", "OFF", "How do I invest in meat alternative stocks?"),
    ("P07", "OFF", "What is the best recipe for chocolate cake?"),
    ("P08", "OFF", "Explain the structure of the compound blorvenol and its role in roasted aroma"),
]


def literal(value):
    """SQL literal for the audit statement (standard_conforming_strings is on in Neon, so only quotes need doubling)."""
    if isinstance(value, bool) or value is None:
        raise TypeError("unsupported parameter")
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    if isinstance(value, (list, tuple)):
        if all(isinstance(v, int) for v in value):
            return "ARRAY[%s]::int[]" % ",".join(str(v) for v in value) if value else "ARRAY[]::int[]"
        return "ARRAY[%s]::text[]" % ",".join(literal(v) for v in value) if value else "ARRAY[]::text[]"
    raise TypeError(type(value))


def fill(sql, params):
    """Substitute the named placeholders of a server query with SQL literals."""
    return re.sub(r"%\((\w+)\)s", lambda m: literal(params[m.group(1)]), sql)


def question_of(arg):
    ids = {i: q for i, _c, q in CALIBRATION}
    return (arg if arg not in ids else arg, ids.get(arg, arg))


def check_sql(args, gated=True):
    """One UNION ALL statement: for each question the rows the fallback retrieval returns (new gate, or the old top-6)."""
    parts = []
    for arg in args:
        label, question = question_of(arg)
        or_query = " OR ".join(question.split())
        if gated:
            inner = fill(gate.GATED_SQL, gate.params(question, or_query, MIN_RELEVANCE, server.ORACLE_TOP_K))
            parts.append("SELECT %s AS question, id, round(rank::numeric, 2) AS rank, round(coverage::numeric, 2) AS coverage FROM (%s) g"
                         % (literal(label), inner))
        else:
            inner = server._RETRIEVAL_SQL.replace("%s", "{}").format(literal(or_query), MIN_RELEVANCE, server.ORACLE_TOP_K)
            parts.append("SELECT %s AS question, id, round(rank::numeric, 2) AS rank, NULL::numeric AS coverage FROM (%s) g"
                         % (literal(label), inner))
    return "\nUNION ALL\n".join(parts) + "\nORDER BY question, rank DESC"


def calibration_sql(threshold=0.40):
    """The batch statement used to choose MIN_COVERAGE: per question, the number of papers (max 6) kept at each threshold."""
    values = ",\n".join("(%s,%s,%s)" % (literal(i), literal(c), literal(q)) for i, c, q in CALIBRATION)
    cuts = sorted({0.30, 0.35, 0.40, 0.45, 0.50, 0.60, float(threshold)})
    cols = ", ".join("least(6, count(*) FILTER (WHERE cov.coverage >= %.2f)) AS c%02d" % (c, round(c * 100)) for c in cuts)
    return f"""WITH q(id, cls, question) AS (VALUES
{values}),
pool AS (SELECT s.id, s.search_vec FROM sources s WHERE s.search_vec IS NOT NULL AND (s.relevance_llm IS NULL OR s.relevance_llm >= {MIN_RELEVANCE})),
nn AS (SELECT count(*)::float AS n FROM pool),
terms AS (SELECT q.id AS qid, t.lexeme AS lex FROM q, LATERAL unnest(to_tsvector('english', q.question)) t WHERE t.lexeme !~ '-'),
tdf AS (SELECT t.qid, t.lex, (SELECT count(*) FROM pool p WHERE p.search_vec @@ plainto_tsquery('simple', t.lex)) AS df FROM terms t),
w AS (SELECT qid, lex, df, ln((nn.n + 1) / (df + 0.5)) AS idf, row_number() OVER (PARTITION BY qid ORDER BY ln((nn.n + 1) / (df + 0.5)) DESC, lex) AS rk FROM tdf, nn),
wk AS (SELECT * FROM w WHERE rk <= {gate.MAX_TERMS}),
tot AS (SELECT qid, sum(idf) AS total, count(*) AS nterms, string_agg(lex, ',') FILTER (WHERE df = 0) AS absent FROM wk GROUP BY qid),
cov AS (SELECT wk.qid, p.id, sum(wk.idf) / tot.total AS coverage FROM wk JOIN tot USING (qid) JOIN pool p ON p.search_vec @@ plainto_tsquery('simple', wk.lex) GROUP BY wk.qid, p.id, tot.total)
SELECT q.cls, q.id, tot.nterms AS terms, tot.absent, round(coalesce(max(cov.coverage), 0)::numeric, 2) AS best, {cols}
FROM q JOIN tot ON tot.qid = q.id LEFT JOIN cov ON cov.qid = q.id GROUP BY q.cls, q.id, tot.nterms, tot.absent ORDER BY q.cls DESC, q.id"""


def main(argv):
    if len(argv) >= 2 and argv[1] == "calibration":
        print(calibration_sql(float(argv[2]) if len(argv) > 2 else gate.MIN_COVERAGE))
    elif len(argv) >= 3 and argv[1] in ("check", "old"):
        print(check_sql(argv[2:], gated=argv[1] == "check"))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
