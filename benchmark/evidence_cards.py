# Last updated: 2026-12-22 11:05 UTC · Claude (Sonnet 5.5, advisory 2) · a review card shows no sample or replicate quote (the spot-check found quotes about the studies a review cites) · earlier 2026-12-21 23:27 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D94): evidence cards, agreement labels and the evidence tier rule for the improved local graph cell
"""D94 (Lior, 21 Dec): the improved local graph cell shows the answer model one CARD per paper, built from the corpus table's own typed columns, and sets an
evidence TIER by rule from the cards. Pure functions and small classes: no database, no network, no key, no question and no answer text.

A card holds, for one paper: study type, year, journal, a one-line main finding (the database's own summary), the matrix and the method when they are
recorded, and, once the one-off extraction has run (D94, typed go), the sample size and the replicates as VERBATIM quotes from the paper that passed a
string check. Where a paper has no typed columns (22 of the 840 corpus rows) or no corpus row at all (graph documents without a source row) the card says
so in plain words: "study details not recorded". It is never empty and never guessed.

The tier rule (`evidence_tier`) turns the cards and the agreement label into one of four tiers, each with the verbs the answer may use. It is a rule in code,
not a model opinion; the agreement label itself comes from the cell (one short model call, or "single study" by count).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

CARD_VERSION = "cards-v1"
NOT_RECORDED = "study details not recorded"
STUDY_WORDS = {"experimental": "primary experimental study", "review": "review", "method": "methods paper", "modeling": "modelling study",
               "other": "other type of study"}
PRIMARY_TYPES = ("experimental", "modeling")        # studies that produce their own data; reviews and methods papers do not count as primary
LABELS = ("agree", "complementary", "conflicting", "single study", "no papers")
TIERS = ("strong", "moderate", "limited", "very uncertain")
TIER_TEXT = {
    "strong": 'Findings that rest on this evidence may be stated with plain verbs such as "shows" or "increases".',
    "moderate": 'Use verbs such as "probably", "indicates" or "is associated with"; do not use "proves" or "confirms".',
    "limited": 'Use verbs such as "may", "suggests" or "one study reports", and say that the evidence is limited and why (a single study, a model system, or papers that disagree).',
    "very uncertain": "Say that the evidence is very uncertain and that the retrieved papers do not settle the question; do not state any finding as established.",
}
CLAIM_CHARS = 300
QUOTE_CHARS = 240


def _clean(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _list(v: Any) -> tuple[str, ...]:
    """A typed array column as a tuple of non-empty strings (a database array, a list, or a JSON/Postgres-style text)."""
    if v is None:
        return ()
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("{") and s.endswith("}"):
            s = s[1:-1]
        elif s.startswith("[") and s.endswith("]"):
            try:
                v = json.loads(s)
            except ValueError:
                s = s[1:-1]
            else:
                return tuple(x for x in (_clean(i) for i in v) if x)
        return tuple(x for x in (_clean(i).strip('"\'') for i in s.split(",")) if x)
    return tuple(x for x in (_clean(i) for i in v) if x)


def normalise_quote_text(s: str) -> str:
    """The form in which a quote is compared with the paper text: lower case, every run of white space or dash or quote mark made plain."""
    s = str(s or "").lower()
    s = re.sub(r"[‐-―−]", "-", s)
    s = re.sub(r"[‘’‚‛′]", "'", s)
    s = re.sub(r"[“”„‟″]", '"', s)
    return re.sub(r"\s+", " ", s).strip()


def quote_in_text(quote: str, text: str) -> bool:
    """The string check of D94: the quote must occur in the paper text exactly, up to case, white space and the usual dash and quote variants."""
    q = normalise_quote_text(quote)
    return bool(q) and q in normalise_quote_text(text)


@dataclass(frozen=True)
class Card:
    source_id: int
    study_type: Optional[str] = None
    year: Optional[int] = None
    journal: Optional[str] = None
    main_claim: Optional[str] = None
    matrix: tuple[str, ...] = ()
    method: tuple[str, ...] = ()
    sample: Optional[str] = None                  # a verbatim quote, or None
    replicates: Optional[str] = None              # a verbatim quote, or None
    extraction_done: bool = False                 # True once the extraction looked at this paper (so None means "not stated")

    @property
    def recorded(self) -> bool:
        return bool(self.study_type)

    @property
    def kind(self) -> str:
        """review / primary / other / unknown, for the counts and the tier rule."""
        if not self.recorded:
            return "unknown"
        if self.study_type == "review":
            return "review"
        return "primary" if self.study_type in PRIMARY_TYPES else "other"

    @property
    def model_system(self) -> Optional[bool]:
        """True when every recorded matrix is a model system, False when at least one is a real food or product, None when no matrix is recorded."""
        if not self.matrix:
            return None
        return all("model" in m.lower() for m in self.matrix)


def card_from_row(source_id: int, row: Optional[Mapping[str, Any]], extra: Optional[Mapping[str, Any]] = None) -> Card:
    """A card from the corpus table's columns (`study_type`, `main_claim`, `year`, `journal`, `matrix`, `method`). `row` None = the paper has no corpus row.
    `is_review` is NOT used: it disagrees with `study_type` in the table (62 true against 194 reviews). A row whose study_type is empty is a card without
    study details, whatever else it has."""
    extra = dict(extra or {})
    done = bool(extra.get("extraction_done"))
    if not row or not _clean(row.get("study_type")):
        return Card(int(source_id), year=(row or {}).get("year") if row else None, extraction_done=done)
    year = row.get("year")
    return Card(int(source_id), study_type=_clean(row.get("study_type")).lower(), year=int(year) if year else None, journal=_clean(row.get("journal")) or None,
                main_claim=_clean(row.get("main_claim")) or None, matrix=_list(row.get("matrix")), method=_list(row.get("method")),
                sample=_clean(extra.get("sample")) or None, replicates=_clean(extra.get("replicates")) or None, extraction_done=done)


def render_card(card: Card) -> str:
    """The card as the lines printed under the paper's header. The same wording is used by the server patch (D92) so both graph cells read alike."""
    if not card.recorded:
        return "  Study card: " + NOT_RECORDED + "."
    kind = STUDY_WORDS.get(card.study_type or "", "study of type '%s'" % card.study_type)
    where = ", ".join(x for x in (str(card.year) if card.year else "", card.journal or "") if x)
    lines = ["  Study card: %s%s." % (kind, (" (" + where + ")") if where else "")]
    lines.append("  Matrix: %s. Method: %s." % ("; ".join(card.matrix) if card.matrix else "not recorded", "; ".join(card.method) if card.method else "not recorded"))
    if card.main_claim:
        lines.append("  Main finding (the database's summary of the paper): " + card.main_claim[:CLAIM_CHARS].rstrip())
    if card.kind == "review":
        pass                                                                                            # a review's quotes describe the studies it cites, not its own sample (spot-check of 22 Dec)
    elif card.sample or card.replicates:
        parts = []
        if card.sample:
            parts.append('Sample, quoted from the paper: "%s"' % card.sample[:QUOTE_CHARS])
        if card.replicates:
            parts.append('Replicates, quoted from the paper: "%s"' % card.replicates[:QUOTE_CHARS])
        lines.append("  " + ". ".join(parts) + ".")
    elif card.extraction_done:
        lines.append("  Sample and replicates: not stated in the passages checked.")
    return "\n".join(lines)


def overview(cards: Sequence[Card]) -> dict[str, int]:
    """Counts by rule over distinct papers (a paper appears once, even when several of its passages were kept)."""
    seen: dict[int, Card] = {}
    for c in cards:
        seen.setdefault(c.source_id, c)
    cs = list(seen.values())
    return {"papers": len(cs), "reviews": sum(c.kind == "review" for c in cs), "primary": sum(c.kind == "primary" for c in cs),
            "other": sum(c.kind == "other" for c in cs), "not_recorded": sum(c.kind == "unknown" for c in cs),
            "real_food": sum(c.model_system is False for c in cs), "model_system": sum(c.model_system is True for c in cs)}


def evidence_tier(cards: Sequence[Card], label: str) -> str:
    """The tier by rule. strong: 3 or more distinct papers, 2 or more primary studies, the label "agree", and at least one paper on a real food or product.
    moderate: 2 or more papers and the label "agree" or "complementary". limited: any paper otherwise (a single study, papers that conflict, a model
    system only). very uncertain: no paper."""
    o = overview(cards)
    if o["papers"] == 0:
        return "very uncertain"
    if o["papers"] >= 3 and o["primary"] >= 2 and label == "agree" and o["real_food"] >= 1:
        return "strong"
    if o["papers"] >= 2 and label in ("agree", "complementary"):
        return "moderate"
    return "limited"


def overview_block(cards: Sequence[Card], label: str, reason: str = "") -> str:
    """The pre-answer block: counts, agreement label, tier and the verbs for the tier."""
    o = overview(cards)
    tier = evidence_tier(cards, label)
    lines = ["EVIDENCE OVERVIEW (counted by rule from the papers and cards above)",
             "- Distinct papers: %d (primary studies: %d, reviews: %d, other: %d, study details not recorded: %d)." % (o["papers"], o["primary"], o["reviews"], o["other"], o["not_recorded"]),
             "- Papers on a real food or product matrix: %d; on a model system only: %d." % (o["real_food"], o["model_system"]),
             "- Agreement across the papers: %s%s" % (label, (" (" + _clean(reason)[:240] + ")") if _clean(reason) else "") + ".",
             "- Evidence tier: %s. %s" % (tier, TIER_TEXT[tier]),
             "- State the conditions (matrix, method, temperature) of each finding you use, so that differences between papers can be explained."]
    return "\n".join(lines)


# ---- the card table (a side table, one file; its hash is part of the run's freeze) ---------------------------------------------
@dataclass
class CardBook:
    cards: dict[int, Card] = field(default_factory=dict)
    sha256: str = ""
    version: str = CARD_VERSION
    extraction_done: bool = False

    def card_for(self, paper: Mapping[str, Any]) -> Card:
        """The card of a retrieved paper; a synthetic id (a graph document without a corpus row) or an id missing from the book gets the "not recorded" card."""
        pid = int(paper["id"])
        if paper.get("synthetic") or pid not in self.cards:
            return Card(pid, year=paper.get("year"), extraction_done=self.extraction_done)
        return self.cards[pid]

    @classmethod
    def from_json(cls, text: str) -> "CardBook":
        data = json.loads(text)
        if data.get("version") != CARD_VERSION:
            raise ValueError("unknown card table version %r (expected %s)" % (data.get("version"), CARD_VERSION))
        done = bool(data.get("extraction_done"))
        cards = {}
        for k, v in (data.get("cards") or {}).items():
            cards[int(k)] = card_from_row(int(k), v, {"sample": (v.get("sample") or {}).get("quote") if isinstance(v.get("sample"), dict) else v.get("sample"),
                                                      "replicates": (v.get("replicates") or {}).get("quote") if isinstance(v.get("replicates"), dict) else v.get("replicates"),
                                                      "extraction_done": done and bool(v.get("extracted"))})
        return cls(cards, hashlib.sha256(text.encode("utf-8")).hexdigest(), data["version"], done)

    @classmethod
    def load(cls, path: Path | str) -> "CardBook":
        return cls.from_json(Path(path).read_text(encoding="utf-8"))


def empty_book() -> CardBook:
    """A book with no cards: every paper gets the "not recorded" card (used by tests, never by a run)."""
    return CardBook({}, hashlib.sha256(b"").hexdigest(), CARD_VERSION, False)


def book_to_json(rows: Mapping[int, Mapping[str, Any]], extracted: Optional[Mapping[int, Mapping[str, Any]]] = None, *, built_at: str = "", note: str = "") -> str:
    """Write the table: the typed columns per corpus source id, plus (when the extraction ran) the verbatim sample and replicates quotes per id."""
    extracted = extracted or {}
    cards = {}
    for sid in sorted(rows):
        r = rows[sid]
        entry: dict[str, Any] = {"study_type": _clean(r.get("study_type")) or None, "year": r.get("year"), "journal": _clean(r.get("journal")) or None,
                                 "main_claim": _clean(r.get("main_claim")) or None, "matrix": list(_list(r.get("matrix"))), "method": list(_list(r.get("method")))}
        if sid in extracted:
            e = extracted[sid]
            entry["extracted"] = True
            entry["sample"] = {"quote": _clean((e.get("sample") or {}).get("quote"))} if (e.get("sample") or {}).get("quote") else None
            entry["replicates"] = {"quote": _clean((e.get("replicates") or {}).get("quote"))} if (e.get("replicates") or {}).get("quote") else None
        cards[str(sid)] = entry
    return json.dumps({"version": CARD_VERSION, "built_at": built_at, "note": note, "extraction_done": bool(extracted), "cards": cards}, ensure_ascii=False, indent=1, sort_keys=True)
