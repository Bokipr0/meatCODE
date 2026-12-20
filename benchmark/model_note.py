# Last updated: 2026-12-20 14:40 UTC · Claude (Sonnet 5.5) for Lior · NEW (D43): the answering model's own note: split off the answer before the judge sees it, counted by the run check, listed beside the judge's notes
"""The answering model's own note (decision D43, 20 Dec 2026) and the file that sets it beside the judge's note.

The shared prompt asks every answering model to end its reply with a last section that starts with a line `MODEL NOTE` and holds at most
80 words: how sure it is, what is weakest, what it could not check. The note is for the reader of the report. It is NOT part of the answer:

  * `split_note(text)` cuts the reply at the LAST line that starts with `MODEL NOTE`; the part before it is the answer the judge sees (the
    score-run, the probes, the pooled key points and the smoke test all read the answer through `body`), the part after it is the note.
    A reply with no such line has no note and is returned unchanged.
  * The raw answer record is never changed: `answers.jsonl` keeps the whole reply and its hash, so the run can be audited.
  * The judge never sees the note while it scores (a model that says "I am very sure" must not move a score), and the note is never scored.
  * `python3 -m benchmark.model_note --run <run folder>` (also run by `full_run report`) writes `<run>/notes.jsonl` and `<run>/notes.md`:
    for every answer the model's note and the judge's notes (one per recipe, as the score-run stored them), side by side. The files hold free
    text, so they stay in the private run folder like `judge.jsonl`; the command refuses a folder inside the public `benchmark/`.

No network, no key, no cost.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Optional

MARKER = "MODEL NOTE"
ASKED_WORDS = 80          # what the prompt asks for
LONG_WORDS = 200          # a note this long probably swallowed something that is not the note (listed in the notes file, nothing is dropped)
_LINE = re.compile(r"^[ \t>#*_\-]*MODEL NOTE\b[ \t*_]*:?[ \t*_]*(.*)$", re.I | re.M)
PACKAGE = Path(__file__).resolve().parent


def split_note(text: str) -> tuple[str, Optional[str]]:
    """-> (the answer, the note or None). The note starts after the last `MODEL NOTE` line; an empty note counts as no note (the line is still cut)."""
    text = text or ""
    last = None
    for m in _LINE.finditer(text):
        last = m
    if last is None:
        return text, None
    note = (last.group(1) + text[last.end():]).strip()
    return text[:last.start()].rstrip(), (note or None)


def body(text: str) -> str:
    """The answer the judge sees: the reply without its note."""
    return split_note(text)[0]


def note_of(text: str) -> Optional[str]:
    return split_note(text)[1]


def words(text: Optional[str]) -> int:
    return len((text or "").split())


# ============================================================================================================== the run's notes
def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows


def _latest(rows: list[dict[str, Any]], key) -> dict[Any, dict[str, Any]]:
    out: dict[Any, dict[str, Any]] = {}
    for r in rows:                                    # a re-run of an answer: the last line wins
        out[key(r)] = r
    return out


def build_notes(run_dir: Path) -> dict[str, Any]:
    """Read answers.jsonl and scoring/scores.jsonl (and consistency.jsonl) of a run -> the rows of notes.jsonl, plus counts."""
    answers = _latest(read_jsonl(run_dir / "answers.jsonl"), lambda r: str(r.get("trace_id")))
    scores = _latest(read_jsonl(run_dir / "scoring" / "scores.jsonl"), lambda r: str(r.get("trace_id")))
    groups = _latest(read_jsonl(run_dir / "scoring" / "consistency.jsonl"), lambda r: (str(r.get("cell")), str(r.get("question_id"))))
    rows: list[dict[str, Any]] = []
    for trace, rec in answers.items():
        if rec.get("status") != "ok":
            continue
        note = note_of(str(rec.get("answer_text") or ""))
        sc = scores.get(trace) or {}
        g = groups.get((str(rec.get("cell_id")), str(rec.get("question_id")))) or {}
        rows.append({"trace_id": trace, "cell": rec.get("cell_id"), "question_id": rec.get("question_id"), "repetition": rec.get("repetition", 1),
                     "model_note": note, "model_note_words": words(note), "judge_notes": {p: n for p, n in sorted((sc.get("notes") or {}).items()) if n},
                     "judge_consistency_note": g.get("note") or None})
    rows.sort(key=lambda r: (str(r["question_id"]), str(r["cell"]), int(r["repetition"] or 1)))
    return {"rows": rows, "counts": counts(rows)}


def counts(rows: list[dict[str, Any]]) -> dict[str, Any]:
    per_cell: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        c = per_cell[str(r["cell"])]
        c[1] += 1
        c[0] += 1 if r.get("model_note") else 0
    return {"answers_ok": len(rows), "with_model_note": sum(c[0] for c in per_cell.values()),
            "long_notes": sum(1 for r in rows if r.get("model_note_words", 0) > LONG_WORDS),
            "judge_note_answers": sum(1 for r in rows if r.get("judge_notes")),
            "per_cell": {k: {"with_note": v[0], "answers": v[1]} for k, v in sorted(per_cell.items())}}


def render_md(built: dict[str, Any]) -> str:
    c = built["counts"]
    out = ["# Notes on the answers: the model's own and the judge's", "",
           "Free text, private (this file stays in the run folder). Neither kind of note is scored. The judge never saw the model's note while it scored.", "",
           "- Answers with status ok: %d. With a model note: %d. Notes over %d words (check that the cut is right): %d. Answers with at least one judge note: %d." % (
               c["answers_ok"], c["with_model_note"], LONG_WORDS, c["long_notes"], c["judge_note_answers"]), ""]
    out += ["| cell | answers | with a model note |", "|---|---|---|"] + ["| %s | %d | %d |" % (k, v["answers"], v["with_note"]) for k, v in c["per_cell"].items()] + [""]
    q = None
    for r in built["rows"]:
        if r["question_id"] != q:
            q = r["question_id"]
            out += ["## Question %s" % q, ""]
        out += ["### %s · repetition %s · %s" % (r["cell"], r["repetition"], r["trace_id"]), ""]
        out += ["**Model's note** (%d words): %s" % (r["model_note_words"], r["model_note"]) if r["model_note"] else "**Model's note:** none given.", ""]
        if r["judge_notes"]:
            out += ["**Judge's notes** (one per scoring recipe):", ""] + ["- `%s`: %s" % (p, n) for p, n in r["judge_notes"].items()] + [""]
        else:
            out += ["**Judge's notes:** none stored (not scored yet, or the judge returned none).", ""]
        if r["judge_consistency_note"]:
            out += ["**Judge's note on the repetitions of this question (ST-S6):** %s" % r["judge_consistency_note"], ""]
    return "\n".join(out).rstrip() + "\n"


def refuse_public(out: Path) -> None:
    try:
        out.resolve().relative_to(PACKAGE)
    except ValueError:
        return
    if "private" not in out.resolve().relative_to(PACKAGE).parts:
        raise ValueError("%s is inside the public benchmark/ folder; the notes hold free text and belong in a private run folder." % out)


def write_notes(run_dir: Path) -> dict[str, Any]:
    refuse_public(run_dir)
    built = build_notes(run_dir)
    (run_dir / "notes.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in built["rows"]), encoding="utf-8")
    (run_dir / "notes.md").write_text(render_md(built), encoding="utf-8")
    return built["counts"]


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="a run folder (answers.jsonl, and scoring/scores.jsonl when scored)")
    args = ap.parse_args(argv)
    run = Path(args.run)
    if not (run / "answers.jsonl").exists():
        sys.stderr.write("STOPPED: no answers.jsonl in %s.\n" % run)
        return 2
    try:
        c = write_notes(run)
    except (OSError, ValueError) as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    print("NOTES · %d answer(s) ok, %d with a model note, %d with a judge note -> %s, %s" % (
        c["answers_ok"], c["with_model_note"], c["judge_note_answers"], run / "notes.jsonl", run / "notes.md"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
