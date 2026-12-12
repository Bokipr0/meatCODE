# Last updated: 2026-12-10 19:00 UTC · Claude (Sonnet 5.5) · NEW — per-user memory service: profile building and per-agent context packs (pure functions)
"""Pure functions: no database, no I/O. The service feeds them rows and stores / returns what they produce.

Packs are PERSONALISATION HINTS. Nothing here removes or hides a result: the retriever pack carries weights for re-ranking
only (design doc, principle 5: "personalisation reorders results; it never hides them").

Sensitive-category facts (only exist when the user ticked 'sensitive' for an import) are never put in the stored profile JSON, in
the query_rewriter pack or in the retriever pack, so they cannot turn into search terms or ranking signals. They reach ONLY the
answer_writer pack, to tailor an answer.
"""
from . import constants as C


def _weight(fact):
    return float(fact.get("weight") or 0.0)


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def _item(fact, *, avoid=None):
    item = {"id": fact["id"], "text": fact["text"], "weight": round(_weight(fact), 4)}
    if fact.get("confidence") is not None:
        item["confidence"] = round(float(fact["confidence"]), 4)
    if fact.get("import_id") is not None:
        item["import_id"] = str(fact["import_id"])
    if fact.get("accepted_at") is not None:
        item["accepted_at"] = _iso(fact["accepted_at"])
    if fact.get("graph_entity_ids"):
        item["entities"] = list(fact["graph_entity_ids"])
    if avoid is not None:
        item["avoid"] = avoid
    return item


def _ranked(facts, predicate):
    return sorted((f for f in facts if predicate(f)), key=lambda f: (-_weight(f), f["id"]))


def _is_settled(f):          # topics the user already knows well / does not want repeated
    return f["kind"] == "avoid" and f["category"] == "interests"


def _is_style(f):
    return f["kind"] == "style" or (f["kind"] == "avoid" and f["category"] == "style")


def make_summary(persona_texts, limit=C.SUMMARY_MAX_CHARS):
    """Short persona summary for prompts, built deterministically from the persona facts (no model call)."""
    parts = [t.strip().rstrip(".") + "." for t in persona_texts if t and t.strip()]
    summary = " ".join(parts)
    if len(summary) <= limit:
        return summary or None
    cut = summary[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def build_profile(facts):
    """(summary, profile_json) from the user's ACCEPTED, consented, non-paused facts. JSON-safe; holds no sensitive-category facts."""
    open_facts = [f for f in facts if f["category"] != "sensitive"]
    persona = _ranked(open_facts, lambda f: f["kind"] == "persona")
    profile = {
        "persona": [_item(f) for f in persona],
        "interests": [_item(f) for f in _ranked(open_facts, lambda f: f["kind"] == "interest")],
        "vocabulary": [_item(f) for f in _ranked(open_facts, lambda f: f["kind"] == "term")],
        "settled": [_item(f) for f in _ranked(open_facts, _is_settled)],
        "style": [_item(f, avoid=(f["kind"] == "avoid")) for f in _ranked(open_facts, _is_style)],
        "counts": {
            "facts": len(facts),
            "snippets": sum(1 for f in open_facts if f["kind"] == "snippet"),
            "sensitive": len(facts) - len(open_facts),
        },
    }
    return make_summary([f["text"] for f in persona]), profile


def slice_pack(agent, facts, *, profile_version, summary=None, snippets=None, min_similarity=C.MIN_SNIPPET_SIMILARITY):
    """The slice of memory one agent may see, or None when there is nothing to personalise with.

    `facts`    accepted facts of an import that is committed and whose category the import consented to (the caller filters).
    `snippets` candidate snippet facts with a `similarity` to the current task, best first (only used for the answer_writer).
    """
    if agent not in C.AGENTS:
        raise ValueError("unknown agent")
    open_facts = [f for f in facts if f["category"] != "sensitive"]
    pack = {"origin": "user_memory", "agent": agent, "profile_version": profile_version}
    served = []

    if agent == "query_rewriter":
        terms = _ranked(open_facts, lambda f: f["kind"] == "term")[:C.PACK_MAX_TERMS]
        pack["terms"] = [_item(f) for f in terms]
        served = terms
    elif agent == "retriever":
        interests = _ranked(open_facts, lambda f: f["kind"] == "interest")[:C.PACK_MAX_INTERESTS]
        settled = _ranked(open_facts, _is_settled)[:C.PACK_MAX_SETTLED]
        pack["interests"] = [_item(f) for f in interests]
        pack["settled"] = [_item(f) for f in settled]
        served = interests + settled
    else:   # answer_writer
        style = _ranked(open_facts, _is_style)[:C.PACK_MAX_STYLE]
        picked = [s for s in (snippets or []) if s["category"] != "sensitive" and s.get("similarity") is not None
                  and s["similarity"] >= min_similarity][:C.PACK_MAX_SNIPPETS]
        sensitive = _ranked([f for f in facts if f["category"] == "sensitive"], lambda f: True)[:C.PACK_MAX_SNIPPETS]
        pack["summary"] = summary
        pack["style"] = [_item(f, avoid=(f["kind"] == "avoid")) for f in style]
        pack["snippets"] = [dict(_item(f), similarity=round(float(f["similarity"]), 4)) for f in picked]
        pack["sensitive"] = [_item(f) for f in sensitive]
        served = style + picked + sensitive
        if summary:
            served = served + _ranked(open_facts, lambda f: f["kind"] == "persona")

    pack["fact_ids"] = sorted({f["id"] for f in served})
    has_content = any(pack.get(k) for k in ("terms", "interests", "settled", "style", "snippets", "sensitive", "summary"))
    return pack if has_content else None
