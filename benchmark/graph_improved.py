# Last updated: 2026-12-22 23:34 UTC · Claude (Fable 5.2) for Lior · A5: the shared prompt's own short-answer rule is restated word for word before the question (mock finding: 5 to 7 sentence openings) · earlier 2026-12-22 23:00 UTC · Claude (Sonnet 5.5, advisory 2) · ESTIMATE_USD 0.12 -> 0.10: the mock measured 0.0903 an answer · earlier 2026-12-21 23:36 UTC · Claude (Sonnet 5.5, advisory 2) · card table path/loader and an injectable labeller for dry runs · earlier 2026-12-21 23:28 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D94): the improved local graph cell (answer-step changes only), a variant of graph_local
"""D94 (Lior, 21 Dec): the IMPROVED local graph cell, the 13th cell of run 1. It changes the answer step only. Retrieval, the graph, the keyword terms, the
reranker, the model, the effort level and the shared persona prompt are exactly those of the plain local cell (`graph_local`, D87); the persona goes out
unchanged as the system prompt, so its hash is the same as every other cell's.

What is different, in the user turn only (the report "Graph answer quality practices", changes A1 to A4):
  A1  layout: the evidence comes first, in tagged document blocks; then an evidence overview; then THIS PERSON'S OWN WORDS, restated word for word from the
      shared prompt (found by its heading, never written here); the question comes last;
  A2  one study card under each paper's header (`evidence_cards`: study type, year, journal, the database's main finding, matrix and method when recorded,
      and sample and replicates as verbatim quotes once the one-off extraction has run); "study details not recorded" where the table has nothing;
  A3  passages stay grouped by paper; a count of distinct papers; an agreement label (agree, complementary, conflicting, single study): "single study" by
      count, the rest from ONE short model call per answer, whose cost is added to the answer's cost;
  A4  an evidence tier set by rule from the cards and the label, with the verbs the answer may use for that tier.
  A5  (22 Dec, after the mock rehearsal, asked for by Lior) the shared prompt's own SHORT-ANSWER RULE is restated word for word just before the question
      (found by pattern in the prompt text, never written here). Why: in the rehearsal the cell opened with a "short answer" of 5 to 7 sentences in 3 of 4
      answers, where the prompt asks for a short one; with the evidence first, that rule sits far above the question. Nothing new is asked of the model,
      and a prompt that states no such rule gets no restatement. Not yet tried on a live answer.
No code check and no retry inside the answer step (D94: "Leave it out").

Disclosure (D94): developed on the run's own questions; recipe V3 was picked on one question; one question was used in smoke v4. A failed agreement-label call
marks the answer failed (never a plainer prompt).

This module is public: it holds no key, no connection string, no persona text, no question and no answer.
"""
from __future__ import annotations

import json
import re
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from . import evidence_cards as EC
from .graph_local import (DEFAULT_MODEL, GraphError, GraphLocalAdapter, GraphLocalCell, Prepared, Retrieval, cost_usd, group_by_paper, _clip)

ENV_CARDS_FILE = "BENCHMARK_CARDS_FILE"          # optional: the card table to use instead of the default file (a path, not a secret)
DEFAULT_CARDS_FILE = "benchmark/private/graph/cards/evidence_cards_v1.json"
VARIANT = "graph-improved"                      # the cell id is meatcode:meatcode:graph-improved:<level>
ESTIMATE_USD = 0.10                             # per answer: MEASURED 0.0903 on the 4 answers of the mock rehearsal (22 Dec: 2 questions x 2 repetitions; it was a planning figure of 0.12), rounded up because other questions may bring more evidence
LABEL_MAX_TOKENS = 1500
LABEL_PASSAGE_CHARS = 700
LABEL_SYSTEM = ("You read the papers retrieved for one question and say how they relate to each other. Reply with one JSON object and nothing else: "
                '{"label": "agree" | "complementary" | "conflicting", "reason": "at most 30 words"}. '
                '"agree": the papers support the same conclusion. "complementary": they address different parts of the question or different conditions and do not '
                'contradict each other. "conflicting": at least two papers report findings that contradict each other. Judge only from the text given.')
OWN_WORDS_HEAD = re.compile(r"^[A-Z][A-Z' ]*\bOWN WORDS\b")
SHORT_FIRST_RULE = re.compile(r"\bshort\b.*\banswer\b.*\bfirst\b", re.I)      # A5: the line of the shared prompt that asks for a short answer first


@dataclass(frozen=True)
class ImprovedGraphCell(GraphLocalCell):
    kind: str = VARIANT


def cards_path(environ: Optional[dict[str, str]] = None) -> Path:
    """Where the card table is: the file named by BENCHMARK_CARDS_FILE, else the default under benchmark/private/graph/cards/ (relative to the repository root)."""
    env = os.environ if environ is None else environ
    named = (env.get(ENV_CARDS_FILE) or "").strip()
    return Path(named) if named else Path(__file__).resolve().parents[1] / DEFAULT_CARDS_FILE


def load_book(environ: Optional[dict[str, str]] = None) -> EC.CardBook:
    """The card table of the run, or a GraphError that names the file (never a silent run without cards)."""
    path = cards_path(environ)
    try:
        return EC.CardBook.load(path)
    except FileNotFoundError:
        raise GraphError("the card table %s is missing: build it with python3 -m benchmark.cards_build --mode table" % path) from None
    except (ValueError, KeyError) as exc:
        raise GraphError("the card table %s cannot be read: %s" % (path, exc)) from None


def own_words_block(system_text: str) -> str:
    """The section of the shared prompt whose heading ends in "OWN WORDS", word for word: the heading line and the lines under it up to the next blank line.
    Empty when the prompt has no such section (the cell then says so in its settings)."""
    lines = (system_text or "").splitlines()
    for i, line in enumerate(lines):
        if OWN_WORDS_HEAD.match(line.strip()):
            out = [line.strip()]
            for nxt in lines[i + 1:]:
                if not nxt.strip():
                    break
                out.append(nxt.rstrip())
            return "\n".join(out)
    return ""


def short_answer_rule(system_text: str) -> str:
    """A5: the line of the shared prompt that asks for a short answer first, word for word (its list mark dropped). Empty when the prompt states no such rule."""
    for line in (system_text or "").splitlines():
        if SHORT_FIRST_RULE.search(line):
            return re.sub(r"^\s*[-*•]\s+", "", line).strip()
    return ""


def parse_label(text: str) -> tuple[str, str]:
    """(label, reason) from the label call's reply; raises GraphError when the reply is not the JSON object asked for or the label is not an allowed one."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise GraphError("the agreement-label reply holds no JSON object")
    try:
        obj = json.loads(m.group(0))
    except ValueError as exc:
        raise GraphError("the agreement-label reply is not valid JSON: %s" % exc)
    label = str(obj.get("label") or "").strip().lower()
    if label not in ("agree", "complementary", "conflicting"):
        raise GraphError("the agreement label %r is not one of agree, complementary, conflicting" % label[:40])
    return label, str(obj.get("reason") or "").strip()[:240]


def label_prompt(question_text: str, papers: Sequence[dict], cards: Sequence[EC.Card]) -> str:
    parts = ["QUESTION\n" + question_text, "", "PAPERS"]
    for pap, card in zip(papers, cards):
        parts.append("[%d] %s" % (pap["id"], pap["title"]))
        parts.append(EC.render_card(card))
        parts += ["  - " + _clip(t, LABEL_PASSAGE_CHARS) for t in pap["passages"][:2]]
        parts.append("")
    return "\n".join(parts)


def compose(papers: Sequence[dict], cards: Sequence[EC.Card], entities: Sequence[dict], relations: Sequence[dict], overview: str, own_words: str, question_text: str,
            answer_rule: str = "") -> str:
    """The user turn of the improved cell, in the order of A1: evidence (tagged), graph leads, overview, the person's own words, the short-answer rule of the
    shared prompt when it has one (A5), the question."""
    lines = ["RETRIEVED EVIDENCE. The numbered papers below are the only sources you may cite. Cite a paper by its number in square brackets,",
             "for example [195] or [195, 874]. Entities and relations are leads from the knowledge graph, not sources.", "", "<documents>"]
    for pap, card in zip(papers, cards):
        lines.append("<document>")
        lines.append("[%d] %s%s" % (pap["id"], pap["title"], (" (%s)" % pap["year"]) if pap.get("year") else ""))
        lines.append(EC.render_card(card))
        lines.append("  Passages from this paper:")
        lines += ["  - " + re.sub(r"\n{2,}", "\n", t) for t in pap["passages"]]
        lines += ["</document>", ""]
    lines.append("</documents>")
    lines += ["", "<graph_leads>", "Entities:"]
    lines += ["  - " + _clip(e["text"]) for e in entities]
    lines += ["Relations:"]
    lines += ["  - %s -> %s: %s" % (r["source"], r["target"], _clip(r["text"])) for r in relations]
    lines += ["</graph_leads>", "", overview, ""]
    if own_words:
        lines += ["RESTATED FROM YOUR INSTRUCTIONS, unchanged. These are the person's own definitions, never evidence and never a source.", own_words, ""]
    if answer_rule:
        lines += ["RESTATED FROM YOUR INSTRUCTIONS, unchanged. This rule sets how your answer opens:", answer_rule, ""]
    lines += ["QUESTION", question_text]
    return "\n".join(lines)


class ImprovedGraphAdapter(GraphLocalAdapter):
    """The plain local graph adapter with a different answer step (see the module text). `book` is the card table; its hash is recorded in every answer."""

    def __init__(self, retriever, resolver, client, cell: ImprovedGraphCell, raw_dir, *, book: EC.CardBook, condenser: Optional[Any] = None,
                 labeller: Optional[Callable[[str, Sequence[dict], Sequence[EC.Card]], tuple[str, str, Optional[dict]]]] = None, **kw):
        """`labeller` (dry runs and tests) replaces the label model call: (question, papers, cards) -> (label, reason, cost or None)."""
        super().__init__(retriever, resolver, client, cell, raw_dir, condenser=condenser, **kw)
        self.book, self.labeller = book, labeller

    def _label(self, question_text: str, papers: Sequence[dict], cards: Sequence[EC.Card]) -> tuple[str, str, Optional[dict]]:
        """(label, reason, cost) for the papers: no papers and one paper are decided by count; two or more need the model call."""
        if not papers:
            return "no papers", "", None
        if len(papers) == 1:
            return "single study", "", None
        if self.labeller is not None:
            return self.labeller(question_text, papers, cards)
        req = {"model": self.cell.model, "max_tokens": LABEL_MAX_TOKENS, "system": LABEL_SYSTEM, "output_config": {"effort": "low"},
               "messages": [{"role": "user", "content": label_prompt(question_text, papers, cards)}]}
        dump, _ = self._ask(req)
        text = "".join(b.get("text", "") for b in dump.get("content", []) if b.get("type") == "text")
        label, reason = parse_label(text)
        return label, reason, cost_usd(self.cell.model, dump.get("usage") or {})

    def _prepare(self, got: Retrieval, question_text: str, system: str) -> Prepared:
        papers = list(group_by_paper(got.chunks, self.resolver).values())
        cards = [self.book.card_for(p) for p in papers]
        label, reason, cost = self._label(question_text, papers, cards)
        own, rule = own_words_block(system), short_answer_rule(system)
        text = compose(papers, cards, got.entities, got.relations, EC.overview_block(cards, label, reason), own, question_text, rule)
        o = EC.overview(cards)
        settings = {"improved": {"version": "D94", "card_table_version": self.book.version, "card_table_sha256": self.book.sha256, "sample_extraction_done": self.book.extraction_done,
                                 "agreement_label": label, "evidence_tier": EC.evidence_tier(cards, label), "overview": o, "own_words_found": bool(own), "short_answer_rule_restated": bool(rule),
                                 "label_call": cost is not None, "retry_step": False}}
        notes = ["Improved local graph cell (D94): answer-step changes only (layout, study cards, agreement label, evidence tier); the retrieval is the plain local cell's."]
        if o["not_recorded"]:
            notes.append("%d retrieved paper(s) show a 'study details not recorded' card." % o["not_recorded"])
        if not own:
            notes.append("The shared prompt has no section of the person's own words, so none was restated.")
        return Prepared(text, papers, [cost] if cost else [], settings, notes)
