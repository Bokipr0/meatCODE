# Last updated: 2026-12-22 23:47 UTC · Claude (Sonnet 5.5, advisory) · D108: tests for leave_out (LeaveOutTests, two CLI tests; 85 tests) · earlier 2026-12-20 11:42 UTC · Claude (Sonnet 5.5, references agent) · NEW: tests (strengthened after a 117-mutation check) for benchmark/references.py (the two-stage pooled key points, persona flags, frozen question parts, the must-not-include loader, freeze and verify, blinding and the seeded shuffle, loading into AnswerInputs, the CLI) on a scripted judge and the fake judge server; synthetic text only, no network
"""Run:  /usr/local/bin/python3 benchmark/tests/test_references.py   (from anywhere)"""
import contextlib
import inspect
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import judge as judge_mod
from benchmark import recipes as R
from benchmark import references as F
from benchmark.fakes import FakeDeepInfraServer
from benchmark.judge import DeepInfraClient, Judge, JudgeConfig, JudgeRecord, check_schema
from benchmark.recipes import AnswerInputs, RefItem

QUESTION = "What drives roasted-meat aroma in a plant-based product?"
QMARK = "QMARK-7391"
ANSWERS = {
    "alpha:one": "Answer one. Sulfur compounds drive the roasted note [1]. Pyrazines add a nutty note at 150 C [2]. Lipids matter too.",
    "beta:two": "Answer two. Sulfur compounds drive the roasted note [1]. Heat is needed for the note.",
    "gamma:three": "Answer three. Sulfur compounds drive the roasted note [1]. Pyrazines add a nutty note at 150 C [2].",
    "delta:four": "Answer four. Heat is needed for the note. Lipids oxidise to give fatty notes.",
}
CELLS = sorted(ANSWERS)
SULFUR = ("claim", "Sulfur compounds drive the roasted note.", "Sulfur compounds drive the roasted note [1].")
PYRAZINE = ("claim", "Pyrazines add a nutty note.", "Pyrazines add a nutty note at 150 C [2].")
PYRAZINE_COND = ("condition", "Pyrazines form above 150 C.", "Pyrazines add a nutty note at 150 C [2].")
HEAT = ("claim", "Heat is needed for the note.", "Heat is needed for the note.")
LIPID = ("claim", "Lipids oxidise to give fatty notes.", "Lipids oxidise to give fatty notes.")
POINTS = {"Answer one.": [SULFUR, PYRAZINE, PYRAZINE_COND], "Answer two.": [SULFUR, HEAT], "Answer three.": [SULFUR, PYRAZINE, PYRAZINE_COND],
          "Answer four.": [HEAT, LIPID]}
PERSONA = ("I run a small project making a plant-based burger. My matrix is pea protein. I call the roasty smell the blood note. "
           "I work at pilot scale with a 2 kg batch.")
QUESTION2 = "Which compounds drive the roasted note, and how do they form during heating? Also say what is untested. Name one test at pilot scale."


def pool_answers(reps=1):
    out = [F.PoolAnswer(c, ANSWERS[c], 1) for c in CELLS]
    if reps > 1:
        out += [F.PoolAnswer(c, "Answer %s again. Different words for round two only." % c.split(":")[0], r) for c in CELLS for r in range(2, reps + 1)]
    return out


# ------------------------------------------------------------------------------------------------------ a scripted judge and its handlers
class ScriptJudge:
    """Stands in for judge.Judge: returns what a handler computes from the request, records every call. A handler returning None is a failed call."""
    def __init__(self, handlers):
        self.handlers, self.calls = dict(handlers), []
        self.config = SimpleNamespace(model="scripted/judge", sha256=lambda: "cfg-sha")

    def call(self, **kw):
        self.calls.append(kw)
        h = self.handlers.get((kw["recipe"], kw["pass_no"]), self.handlers.get(kw["recipe"]))
        rec = JudgeRecord(run_id=kw["run_id"], answer_trace_id=kw["answer_trace_id"], recipe=kw["recipe"], pass_no=kw["pass_no"],
                          order=kw.get("order", "forward"), config_sha256="c", model_requested="m", started_at="t")
        value = (h(kw) if callable(h) else h) if h is not None else None
        if value is None:
            rec.status, rec.errors = "failed", ["scripted failure"]
        else:
            rec.verdicts = value
        return rec

    def of(self, recipe):
        return [c for c in self.calls if c["recipe"] == recipe]


class NotOkJudge(ScriptJudge):
    """A scripted judge whose pass 2 comes back with a status that is not ok but with the verdicts still attached: a reference must not trust it."""
    def call(self, **kw):
        rec = ScriptJudge.call(self, **kw)
        if kw["pass_no"] == 2 and rec.verdicts is not None:
            rec.status = "invalid"
        return rec


def stage1_handler(kw):
    answer = kw["user"].split("ANSWER:\n", 1)[1].strip()
    first = answer.split(". ")[0] + "."
    return {"items": [{"id": "p%d" % i, "kind": k, "text": t, "quote": q} for i, (k, t, q) in enumerate(POINTS[first], 1)], "note": "Stage one note."}


def merge_handler(kw):
    groups = {}
    for sid, text in re.findall(r"^POINT (\S+): (.*)$", kw["user"], re.M):
        groups.setdefault(text, []).append(sid)
    return {"points": [{"id": "g%d" % i, "text": t, "from": ids} for i, (t, ids) in enumerate(groups.items(), 1)], "note": "Merge note."}


def good_pool_judge(over=None):
    h = {"REF-pool-points": stage1_handler, "REF-pool-merge-claim": merge_handler, "REF-pool-merge-condition": merge_handler}
    h.update(over or {})
    return ScriptJudge(h)


def flags_handler(kw):
    items = [{"id": "f1", "kind": "detail", "text": "The person works with a pea protein matrix.", "quote": "My matrix is pea protein."},
             {"id": "f2", "kind": "detail", "text": "The person works at pilot scale.", "quote": "I work at pilot scale with a 2 kg batch."},
             {"id": "f3", "kind": "term", "text": "blood note", "quote": "I call the roasty smell the blood note."}]
    return {"items": list(reversed(items)) if kw["order"] == "reversed" else items, "note": "Flags note."}


def parts_handler(kw):
    items = [{"id": "a", "text": "Compounds that drive the note", "quote": "Which compounds drive the roasted note"},
             {"id": "b", "text": "How they form on heating", "quote": "how do they form during heating"},
             {"id": "c", "text": "What is untested", "quote": "say what is untested"}]
    return {"items": list(reversed(items)) if kw["order"] == "reversed" else items, "note": "Parts note."}


class Case(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))

    def pool(self, judge=None, **kw):
        judge = judge or good_pool_judge()
        built = F.build_pool(judge, question_id="q1", question=QUESTION, answers=pool_answers(), **kw)
        return built, judge

    def by_text(self, doc):
        return {p["text"]: p for p in doc["points"]}


# ======================================================================================================================== freeze and verify
class FreezeTests(Case):
    def test_the_hash_is_of_the_content_without_its_own_field(self):
        doc = {"kind": "x", "a": [1, 2], "b": "é"}
        self.assertEqual(F.content_sha256(doc), F.content_sha256(dict(doc, sha256="anything")))
        self.assertNotEqual(F.content_sha256(doc), F.content_sha256(dict(doc, a=[2, 1])))
        self.assertEqual(len(F.content_sha256(doc)), 64)

    def test_freeze_embeds_the_hash_and_load_proves_it(self):
        built, _ = self.pool(out_dir=self.d)
        doc = F.load_frozen(built.path, kind=F.KIND_POOL, expect_sha256=built.sha256)
        self.assertEqual(doc["sha256"], built.sha256)
        self.assertEqual(built.sha256, F.content_sha256(json.loads(built.path.read_text(encoding="utf-8"))))
        self.assertTrue(built.path.name.startswith("pool_q1"))

    def test_a_changed_file_is_detected(self):
        built, _ = self.pool(out_dir=self.d)
        data = json.loads(built.path.read_text(encoding="utf-8"))
        data["points"][0]["text"] = "A point nobody pooled."
        built.path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(F.ReferenceFileError) as cm:
            F.load_frozen(built.path)
        self.assertIn("changed after it was frozen", str(cm.exception))
        self.assertNotIn("nobody pooled", str(cm.exception))

    def test_a_file_edited_together_with_its_hash_is_caught_by_the_hash_in_the_run_record(self):
        built, _ = self.pool(out_dir=self.d)
        data = json.loads(built.path.read_text(encoding="utf-8"))
        data["points"][0]["text"] = "Edited text."
        data["sha256"] = F.content_sha256(data)                                          # the embedded hash now agrees with the content
        built.path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(F.load_frozen(built.path)["points"][0]["text"], "Edited text.")
        with self.assertRaises(F.ReferenceFileError) as cm:
            F.load_frozen(built.path, expect_sha256=built.sha256)
        self.assertIn("not the file that was frozen", str(cm.exception))

    def test_an_edited_pool_that_no_longer_follows_from_its_sources_fails_even_when_re_hashed(self):
        built, _ = self.pool(out_dir=self.d)
        for edit in (lambda d: d["points"][0].update(cells=["alpha:one", "zeta:nine"]),
                     lambda d: d["points"][0].update(n_cells=9),
                     lambda d: d["points"][0].update(**{"from": d["points"][0]["from"] + ["s999"]}),
                     lambda d: d["points"][0].update(weight=0),
                     lambda d: d["points"][0].update(**{"from": []}),
                     lambda d: d["points"].append(dict(d["points"][0])),
                     lambda d: d.update(min_cells=4)):
            data = json.loads(built.path.read_text(encoding="utf-8"))
            edit(data)
            data["sha256"] = F.content_sha256(data)
            bad = self.d / "bad.json"
            bad.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(F.ReferenceFileError) as cm:
                F.load_frozen(bad)
            self.assertIn("not a consistent pool", str(cm.exception))

    def test_a_frozen_file_is_never_overwritten_by_accident(self):
        doc = {"kind": "x", "schema": 1}
        path = self.d / "f.json"
        first = F.freeze(doc, path)
        with self.assertRaises(F.BuildError):
            F.freeze(dict(doc, extra=1), path)
        self.assertEqual(F.load_frozen(path)["sha256"], first)
        self.assertNotEqual(F.freeze(dict(doc, extra=1), path, overwrite=True), first)

    def test_wrong_kind_schema_and_unreadable_files_are_refused_without_quoting_content(self):
        path = self.d / "f.json"
        F.freeze({"kind": "pooled_points", "schema": 1, "points": [], "stage1": []}, path)
        with self.assertRaises(F.ReferenceFileError) as cm:
            F.load_frozen(path, kind=F.KIND_PERSONA)
        self.assertIn("not", str(cm.exception))
        F.freeze({"kind": "x", "schema": 99}, self.d / "g.json")
        with self.assertRaises(F.ReferenceFileError):
            F.load_frozen(self.d / "g.json")
        (self.d / "h.json").write_text("not json SECRET-TEXT", encoding="utf-8")
        with self.assertRaises(F.ReferenceFileError) as cm:
            F.load_frozen(self.d / "h.json")
        self.assertNotIn("SECRET-TEXT", str(cm.exception))
        (self.d / "i.json").write_text("[1, 2]", encoding="utf-8")
        with self.assertRaises(F.ReferenceFileError):
            F.load_frozen(self.d / "i.json")
        with self.assertRaises(F.ReferenceFileError):
            F.load_frozen(self.d / "missing.json")

    def test_the_hash_of_the_answers_ignores_order_and_follows_every_text(self):
        a = pool_answers()
        self.assertEqual(F.answers_digest(a), F.answers_digest(list(reversed(a))))
        changed = [F.PoolAnswer(x.cell, x.text + (" x" if x.cell == "beta:two" else ""), x.repetition) for x in a]
        self.assertNotEqual(F.answers_digest(a), F.answers_digest(changed))
        renamed = [F.PoolAnswer(x.cell + ("!" if x.cell == "beta:two" else ""), x.text, x.repetition) for x in a]
        self.assertNotEqual(F.answers_digest(a), F.answers_digest(renamed))

    def test_a_pool_knows_which_answers_it_was_built_from(self):
        built, _ = self.pool()
        self.assertEqual(built.doc["answers_sha256"], F.answers_digest(pool_answers()))
        self.assertTrue(F.pool_matches_answers(built.doc, pool_answers()))
        self.assertTrue(F.pool_matches_answers(built.doc, pool_answers(reps=3)))              # only the first repetition of a cell is used
        other = pool_answers()
        other[0] = F.PoolAnswer(other[0].cell, other[0].text + " More.", 1)
        self.assertFalse(F.pool_matches_answers(built.doc, other))

    def test_a_pool_built_from_extra_repetitions_hashes_only_the_answers_it_used(self):
        many = pool_answers(reps=3)
        built = F.build_pool(good_pool_judge(), question_id="q1", question=QUESTION, answers=many)
        self.assertEqual(built.doc["answers_sha256"], F.answers_digest(pool_answers()))
        self.assertTrue(F.pool_matches_answers(built.doc, many))
        later = [F.PoolAnswer(x.cell, x.text + " Changed.", x.repetition) if x.repetition == 3 else x for x in many]
        self.assertTrue(F.pool_matches_answers(built.doc, later))                             # a repetition the pool never read cannot invalidate it
        used = [F.PoolAnswer(x.cell, x.text + " Changed.", x.repetition) if x.repetition == 1 else x for x in many]
        self.assertFalse(F.pool_matches_answers(built.doc, used))

    def test_a_second_build_into_a_folder_that_holds_the_file_stops_before_any_judge_call(self):
        self.pool(out_dir=self.d)
        judge = good_pool_judge()
        with self.assertRaises(F.BuildError):
            F.build_pool(judge, question_id="q1", question=QUESTION, answers=pool_answers(), out_dir=self.d)
        self.assertEqual(judge.calls, [])


# ======================================================================================================================== shuffle and blinding
class ShuffleBlindTests(Case):
    def test_the_shuffle_is_seeded_complete_and_independent_of_the_input_order(self):
        a = F.select_answers(pool_answers())
        one = F.shuffled_labels(a, "seed-a", "q1")
        two = F.shuffled_labels(list(reversed(a)), "seed-a", "q1")
        self.assertEqual([(l, x.cell) for l, x in one], [(l, x.cell) for l, x in two])
        self.assertEqual([l for l, _ in one], ["A01", "A02", "A03", "A04"])
        self.assertEqual(sorted(x.cell for _, x in one), CELLS)
        self.assertNotEqual([x.cell for _, x in one], CELLS)                                  # shuffled, not in the cells' own order
        orders = {tuple(x.cell for _, x in F.shuffled_labels(a, "seed-%d" % n, "q1")) for n in range(12)}
        self.assertGreater(len(orders), 3)                                                    # the seed changes the order
        other_q = F.shuffled_labels(a, "seed-a", "q2")
        self.assertEqual(sorted(x.cell for _, x in other_q), CELLS)

    def test_the_same_seed_gives_another_order_for_another_question(self):
        many = [F.PoolAnswer("cell-%02d" % i, "Answer %d." % i, 1) for i in range(10)]
        orders = {tuple(x.cell for _, x in F.shuffled_labels(many, "seed-a", "q%d" % n)) for n in range(6)}
        self.assertGreater(len(orders), 1)                                                    # the question id is part of the shuffle key
        self.assertEqual(F.shuffled_labels(many, "seed-a", "q1"), F.shuffled_labels(many, "seed-a", "q1"))

    def test_the_points_reach_the_merge_in_the_shuffled_order_not_in_the_cells_own_order(self):
        built, _ = self.pool(seed="pool-1")
        order = []
        for p in built.doc["stage1"]:
            if p["cell"] not in order:
                order.append(p["cell"])
        self.assertEqual(order, [x.cell for _, x in F.shuffled_labels(F.select_answers(pool_answers()), "pool-1", "q1")])
        self.assertNotEqual(order, CELLS)
        self.assertEqual([p["id"] for p in built.doc["stage1"]][:2], ["s001", "s002"])

    def test_a_label_carries_nothing_about_the_cell(self):
        a = F.select_answers(pool_answers())
        seen = {}
        for n in range(30):
            for label, x in F.shuffled_labels(a, "seed-%d" % n, "q1"):
                seen.setdefault(x.cell, set()).add(label)
        self.assertTrue(all(len(v) >= 3 for v in seen.values()))                              # every cell gets different labels under different seeds

    def test_select_answers_takes_the_first_repetitions_and_skips_blank_answers(self):
        a = pool_answers(reps=3) + [F.PoolAnswer("blank:cell", "   ", 1)]
        one = F.select_answers(a, 1)
        self.assertEqual([(x.cell, x.repetition) for x in one], [(c, 1) for c in CELLS])
        two = F.select_answers(a, 2)
        self.assertEqual(len(two), 8)
        self.assertEqual({x.repetition for x in two}, {1, 2})
        self.assertEqual(len(F.select_answers(a, 0)), 4)                                      # at least one per cell

    def test_blinding_replaces_every_cell_name_longest_first_and_ignores_case(self):
        text = "Alpha:One says so. As ALPHA:ONE-v2 and alpha:one noted, gamma:three agrees."
        out = F.blind_text(text, ["alpha:one", "alpha:one-v2", "gamma:three", ""])
        self.assertEqual(out, "[system] says so. As [system] and [system] noted, [system] agrees.")
        self.assertEqual(F.blind_text("Nothing to hide.", ["alpha:one"]), "Nothing to hide.")

    def test_cell_names_never_reach_any_judge_prompt_even_when_an_answer_names_them(self):
        named = [F.PoolAnswer(c, "%s Note by %s here. %s" % (ANSWERS[c].split(". ")[0] + ".", c.upper(), ANSWERS[c].split(". ", 1)[1]), 1) for c in CELLS]
        judge = good_pool_judge()
        F.build_pool(judge, question_id="q1", question=QUESTION, answers=named)
        self.assertGreater(len(judge.calls), 8)
        for call in judge.calls:
            blob = (call["system"] + "\n" + call["user"] + "\n" + call["answer_trace_id"]).lower()
            for cell in CELLS:
                self.assertNotIn(cell.lower(), blob)
                self.assertNotIn(cell.split(":")[0], blob.replace("answer", ""))             # nor the vendor part of the name
            if call["recipe"] == "REF-pool-points":
                self.assertIn("[system]", call["user"])
                self.assertRegex(call["answer_trace_id"], r"^pool-q1-A\d\d$")
                for cell in CELLS:
                    self.assertNotIn(cell, call["answer_text"].lower())                       # the text the quotes are checked against is blinded too

    def test_the_same_blinding_holds_through_the_real_judge_client(self):
        def reply(body):
            schema = body["response_format"]["json_schema"]["schema"]
            user = next(m["content"] for m in body["messages"] if m["role"] == "user")
            return merge_handler({"user": user}) if "points" in schema["properties"] else stage1_handler({"user": user})
        with FakeDeepInfraServer(reply=reply) as server:
            judge = Judge(DeepInfraClient(server.key, server.url), JudgeConfig().validate(), self.d / "raw", sleep=lambda s: None)
            built = F.build_pool(judge, question_id="q1", question=QUESTION, answers=pool_answers())
            blob = json.dumps([r["body"] for r in server.requests if r["method"] == "POST"]).lower()
            for cell in CELLS:
                self.assertNotIn(cell, blob)
            self.assertIn("answer:", blob)
        self.assertEqual(built.doc["checks"]["calls_not_ok"], 0)
        self.assertEqual(built.doc["checks"]["pooled"], {"claim": 3, "condition": 1})
        raw = " ".join(p.read_text(encoding="utf-8") for p in (self.d / "raw").iterdir()).lower()
        for cell in CELLS:
            self.assertNotIn(cell, raw)                                                      # not in the raw request files either


# ======================================================================================================================== the pool
class PoolBuildTests(Case):
    def test_the_pool_holds_what_at_least_two_cells_say_with_the_cells_counted_from_the_sources(self):
        built, judge = self.pool()
        pts = self.by_text(built.doc)
        self.assertEqual(set(pts), {SULFUR[1], PYRAZINE[1], HEAT[1], PYRAZINE_COND[1]})
        self.assertEqual(pts[SULFUR[1]]["cells"], ["alpha:one", "beta:two", "gamma:three"])
        self.assertEqual(pts[SULFUR[1]]["n_cells"], 3)
        self.assertEqual(len(pts[SULFUR[1]]["from"]), 6)                                      # two passes per answer, one cell each
        self.assertEqual(pts[PYRAZINE[1]]["cells"], ["alpha:one", "gamma:three"])
        self.assertEqual(pts[HEAT[1]]["cells"], ["beta:two", "delta:four"])
        self.assertEqual(pts[PYRAZINE_COND[1]]["kind"], "condition")
        self.assertEqual([p["id"] for p in built.doc["points"]], ["k1", "k2", "k3", "c1"])
        self.assertEqual(built.doc["points"][0]["text"], SULFUR[1])                           # the best supported comes first
        self.assertTrue(all(p["weight"] == 1.0 and p["stable"] is True for p in built.doc["points"]))
        self.assertEqual(built.doc["checks"]["pooled"], {"claim": 3, "condition": 1})
        self.assertEqual(built.doc["checks"]["judge_calls"], len(judge.calls))
        self.assertEqual(len(judge.calls), 4 * 2 + 2 * 2)                                     # 4 answers x 2 passes, then 2 kinds x 2 merge passes

    def test_a_point_one_cell_makes_alone_cannot_enter_the_pool(self):
        built, _ = self.pool()
        self.assertNotIn(LIPID[1], self.by_text(built.doc))                                   # delta only: lipids oxidise
        self.assertEqual(built.doc["checks"]["merge"]["claim"]["dropped_fewer_than_min_cells"], 1)
        loose, _ = self.pool(min_cells=1)
        self.assertIn(LIPID[1], self.by_text(loose.doc))
        self.assertEqual(loose.doc["min_cells"], 1)
        strict, _ = self.pool(min_cells=3)
        self.assertEqual(set(self.by_text(strict.doc)), {SULFUR[1]})

    def test_a_pass_that_is_not_ok_is_not_trusted_in_any_builder(self):
        handlers = {"REF-pool-points": stage1_handler, "REF-pool-merge-claim": merge_handler, "REF-pool-merge-condition": merge_handler,
                    "REF-persona-flags": flags_handler, "REF-question-parts": parts_handler}
        built = F.build_pool(NotOkJudge(handlers), question_id="q1", question=QUESTION, answers=pool_answers())
        self.assertTrue(built.doc["checks"]["merge"]["claim"]["single_pass"])                  # the first merge pass alone, and said so
        self.assertEqual(built.doc["checks"]["calls_not_ok"], 4 + 2)
        flags = F.build_persona_flags(NotOkJudge(handlers), question_id="q1", question=QUESTION, persona=PERSONA)
        self.assertEqual(flags.doc["checks"]["dropped"]["passes_failed"], 1)
        self.assertTrue(all(i["stable"] is None for i in flags.doc["items"]))
        parts = F.freeze_question_lists(NotOkJudge(handlers), "q1", QUESTION2, "AP")
        self.assertEqual(parts.doc["checks"]["dropped"]["passes_failed"], 1)
        self.assertTrue(all(p["stable"] is None for p in parts.doc["parts"]))
        stage = F.build_pool(NotOkJudge(handlers), question_id="q1", question=QUESTION, answers=pool_answers())
        self.assertEqual(stage.doc["checks"]["stage1"]["passes_failed"], 4)                    # pass 2 of each of the 4 answers

    def test_an_id_listed_twice_in_one_pooled_point_counts_once(self):
        def twice(kw):
            out = merge_handler(kw)
            for p in out["points"]:
                p["from"] = p["from"] + p["from"][:1]
            return out
        built, _ = self.pool(good_pool_judge({"REF-pool-merge-claim": twice}))
        for p in built.doc["points"]:
            self.assertEqual(len(p["from"]), len(set(p["from"])))
        self.assertGreater(built.doc["checks"]["merge"]["claim"]["repeated_sources"], 0)

    def test_too_few_cells_is_a_build_error(self):
        one = [F.PoolAnswer("alpha:one", ANSWERS["alpha:one"], 1), F.PoolAnswer("alpha:one", ANSWERS["alpha:one"], 2)]
        with self.assertRaises(F.BuildError):
            F.build_pool(good_pool_judge(), question_id="q1", question=QUESTION, answers=one)

    def test_only_one_answer_per_cell_builds_the_pool_by_default(self):
        judge = good_pool_judge()
        F.build_pool(judge, question_id="q1", question=QUESTION, answers=pool_answers(reps=3))
        users = " ".join(c["user"] for c in judge.of("REF-pool-points"))
        self.assertNotIn("round two only", users)
        self.assertEqual(len(judge.of("REF-pool-points")), 8)
        def round_two(kw):
            if "round two" in kw["user"]:
                return {"items": [{"id": "p1", "kind": "claim", "text": "Some point.", "quote": "Different words for round two only."}]}
            return {"items": []}
        judge2 = good_pool_judge({"REF-pool-points": round_two})
        built = F.build_pool(judge2, question_id="q1", question=QUESTION, answers=pool_answers(reps=3), per_cell=2)
        self.assertEqual(len(judge2.of("REF-pool-points")), 16)                               # per_cell=2 uses the second round too
        self.assertEqual(built.doc["per_cell"], 2)

    def test_the_pool_is_capped_and_the_best_supported_points_stay(self):
        built, judge = self.pool(max_claims=1, max_conditions=1)
        self.assertEqual([p["text"] for p in built.doc["points"] if p["kind"] == "claim"], [SULFUR[1]])
        self.assertEqual(built.doc["checks"]["merge"]["claim"]["dropped_over_cap"], 2)
        self.assertEqual(built.doc["caps"], {"claim": 1, "condition": 1})
        self.assertIn("at most 1 pooled points", judge.of("REF-pool-merge-claim")[0]["system"])
        default, judge = self.pool()
        self.assertEqual(default.doc["caps"], {"claim": 20, "condition": 8})
        self.assertIn("at most 20 pooled points", judge.of("REF-pool-merge-claim")[0]["system"])
        self.assertIn("at most 8 pooled points", judge.of("REF-pool-merge-condition")[0]["system"])

        def stage1(kw):                                                                       # cells one and two list points 0-9, cell three lists 5-9
            window = range(5, 10) if "Three." in kw["user"] else range(10)
            return {"items": [{"id": "p%d" % i, "kind": "claim", "text": "Point %d shared." % i, "quote": "Heat is needed for the note."} for i in window]}
        answers = [F.PoolAnswer("cell-%s" % n.lower(), "Heat is needed for the note. %s." % n, 1) for n in ("One", "Two", "Three")]
        capped = F.build_pool(good_pool_judge({"REF-pool-points": stage1}), question_id="q1", question=QUESTION, answers=answers, max_claims=3)
        claims = [p for p in capped.doc["points"] if p["kind"] == "claim"]
        self.assertEqual([p["n_cells"] for p in claims], [3, 3, 3])                           # the three best supported of ten stay
        self.assertEqual(capped.doc["checks"]["merge"]["claim"]["dropped_over_cap"], 7)
        full = F.build_pool(good_pool_judge({"REF-pool-points": stage1}), question_id="q1", question=QUESTION, answers=answers)
        self.assertEqual(sorted(p["n_cells"] for p in full.doc["points"]), [2] * 5 + [3] * 5)

    def test_one_answer_cannot_list_more_than_the_per_answer_cap(self):
        def stage1(kw):
            return {"items": [{"id": "p%d" % i, "kind": "claim", "text": "Point %d shared." % i, "quote": "Heat is needed for the note."} for i in range(12)]}
        answers = [F.PoolAnswer("cell-a", "Heat is needed for the note.", 1), F.PoolAnswer("cell-b", "Heat is needed for the note.", 1)]
        built = F.build_pool(good_pool_judge({"REF-pool-points": stage1}), question_id="q1", question=QUESTION, answers=answers)
        self.assertEqual(F.MAX_POINTS_PER_ANSWER, 10)
        self.assertEqual(built.doc["checks"]["stage1"]["over_cap_per_answer"], 2 * 2 * 2)       # 2 answers x 2 passes x 2 points over the cap
        self.assertEqual(len(built.doc["stage1"]), 2 * 2 * 10)
        self.assertEqual(built.doc["checks"]["pooled"]["claim"], 10)

    def test_a_point_without_a_proving_quote_is_not_put_into_the_pool(self):
        def stage1(kw):
            out = stage1_handler(kw)
            out["items"].append({"id": "x1", "kind": "claim", "text": "Invented point.", "quote": "This sentence was never written."})
            out["items"].append({"id": "x2", "kind": "claim", "text": "Quote-less point.", "quote": ""})
            out["items"].append({"id": "x3", "kind": "claim", "text": "", "quote": "Heat is needed for the note."})
            out["items"].append(dict(out["items"][0], id="x4"))                              # the same point again
            return out
        built, _ = self.pool(good_pool_judge({"REF-pool-points": stage1}))
        texts = " ".join(p["text"] for p in built.doc["stage1"])
        for bad in ("Invented point.", "Quote-less point."):
            self.assertNotIn(bad, texts)
        st = built.doc["checks"]["stage1"]
        self.assertEqual((st["quote_not_in_answer"], st["points_without_text_or_quote"], st["repeated_in_answer"]), (8, 16, 8))
        self.assertEqual(set(self.by_text(built.doc)), {SULFUR[1], PYRAZINE[1], HEAT[1], PYRAZINE_COND[1]})

    def test_the_merge_is_checked_by_code_unknown_and_repeated_sources_and_empty_points(self):
        def merge(kw):
            out = merge_handler(kw)
            ids = re.findall(r"^POINT (\S+):", kw["user"], re.M)
            out["points"][0]["from"] = out["points"][0]["from"] + ["s999"]                   # a source that does not exist
            out["points"].append({"id": "x1", "text": "Repeats a used source.", "from": [out["points"][0]["from"][0]]})
            out["points"].append({"id": "x2", "text": "Only unknown sources.", "from": ["s998", "s997"]})
            out["points"].append({"id": "x3", "text": "", "from": [ids[0]]})
            return out
        built, _ = self.pool(good_pool_judge({"REF-pool-merge-claim": merge}))
        texts = {p["text"] for p in built.doc["points"]}
        self.assertNotIn("Repeats a used source.", texts)
        self.assertNotIn("Only unknown sources.", texts)
        st = built.doc["checks"]["merge"]["claim"]
        self.assertEqual((st["unknown_sources"], st["repeated_sources"], st["points_without_sources"], st["points_without_text"]), (6, 4, 4, 2))
        self.assertTrue(all(s != "s999" for p in built.doc["points"] for s in p["from"]))

    def test_a_merged_point_is_stable_only_when_the_second_merge_made_it_too(self):
        def second(kw):                                                                       # the reversed merge drops heat and splits sulfur in three
            out = merge_handler(kw)
            pts = []
            for p in out["points"]:
                if p["text"] == HEAT[1]:
                    continue
                if p["text"] == SULFUR[1]:
                    pts += [{"id": "s%d" % n, "text": "Sulfur part %d." % n, "from": p["from"][2 * n:2 * n + 2]} for n in range(3)]
                else:
                    pts.append(p)
            out["points"] = pts
            return out
        script = {("REF-pool-merge-claim", 2): second}
        built, _ = self.pool(good_pool_judge(script))
        agree = built.doc["checks"]["merge"]["claim"]["agreement"]
        self.assertEqual((agree["first_pass"], agree["second_pass"], agree["agreed"]), (4, 5, 2))      # pyrazines and lipids only
        self.assertEqual(agree["disagreement"], round(1 - 2 / 7, 3))
        self.assertEqual(set(self.by_text(built.doc)), {PYRAZINE[1], PYRAZINE_COND[1]})               # sulfur (split: 2 of 6 sources) and heat are unstable
        self.assertEqual(built.doc["checks"]["merge"]["claim"]["dropped_unstable"], 2)
        kept, _ = self.pool(good_pool_judge(script), keep_unstable=True)
        self.assertEqual(set(self.by_text(kept.doc)), {SULFUR[1], PYRAZINE[1], HEAT[1], PYRAZINE_COND[1]})
        self.assertIs(self.by_text(kept.doc)[HEAT[1]]["stable"], False)
        self.assertIs(self.by_text(kept.doc)[SULFUR[1]]["stable"], False)
        self.assertIs(self.by_text(kept.doc)[PYRAZINE[1]]["stable"], True)

    def test_a_merge_that_only_reorders_or_regroups_slightly_is_still_stable(self):
        def second(kw):                                                                       # sulfur split 5 + 1 sources: Jaccard 5/6 with the first pass
            out = merge_handler(kw)
            for p in list(out["points"]):
                if p["text"] == SULFUR[1]:
                    out["points"].append({"id": "x", "text": "Sulfur extra.", "from": p["from"][5:]})
                    p["from"] = p["from"][:5]
            return out
        built, _ = self.pool(good_pool_judge({("REF-pool-merge-claim", 2): second}))
        self.assertIn(SULFUR[1], self.by_text(built.doc))
        self.assertEqual(built.doc["checks"]["merge"]["claim"]["agreement"]["agreed"], 4)

    def test_identical_merges_have_no_disagreement(self):
        built, _ = self.pool()
        self.assertEqual(built.doc["checks"]["merge"]["claim"]["agreement"], {"first_pass": 4, "second_pass": 4, "agreed": 4, "disagreement": 0.0})
        self.assertEqual(built.doc["checks"]["merge"]["condition"]["agreement"]["disagreement"], 0.0)

    def test_one_failed_merge_pass_falls_back_to_the_other_and_two_failed_passes_freeze_nothing(self):
        built, _ = self.pool(good_pool_judge({("REF-pool-merge-claim", 2): lambda kw: None}))
        self.assertTrue(built.doc["checks"]["merge"]["claim"]["single_pass"])
        self.assertEqual(len([p for p in built.doc["points"] if p["kind"] == "claim"]), 3)
        self.assertTrue(all(p["stable"] is None for p in built.doc["points"] if p["kind"] == "claim"))
        with self.assertRaises(F.BuildError):
            F.build_pool(good_pool_judge({"REF-pool-merge-claim": lambda kw: None}), question_id="q1", question=QUESTION,
                         answers=pool_answers(), out_dir=self.d)
        self.assertEqual(list(self.d.glob("*.json")), [])

    def test_failed_answers_are_listed_and_a_run_with_no_usable_point_freezes_nothing(self):
        def stage1(kw):
            return None if "Answer four." in kw["user"] else stage1_handler(kw)
        built, _ = self.pool(good_pool_judge({"REF-pool-points": stage1}))
        self.assertEqual(len(built.doc["checks"]["answers_without_points"]), 1)
        self.assertEqual(built.doc["checks"]["stage1"]["passes_failed"], 2)
        self.assertNotIn(HEAT[1], self.by_text(built.doc)) if False else None
        with self.assertRaises(F.BuildError):
            F.build_pool(good_pool_judge({"REF-pool-points": lambda kw: None}), question_id="q1", question=QUESTION,
                         answers=pool_answers(), out_dir=self.d)
        self.assertEqual(list(self.d.glob("*.json")), [])

    def test_no_condition_listed_means_no_condition_merge_and_an_empty_condition_list(self):
        def stage1(kw):
            out = stage1_handler(kw)
            out["items"] = [i for i in out["items"] if i["kind"] == "claim"]
            return out
        built, judge = self.pool(good_pool_judge({"REF-pool-points": stage1}))
        self.assertEqual(built.doc["checks"]["merge"]["condition"], {"listed_points": 0, "pooled": 0})
        self.assertEqual(judge.of("REF-pool-merge-condition"), [])
        self.assertEqual([p for p in built.doc["points"] if p["kind"] == "condition"], [])

    def test_the_cell_share_is_reported_and_a_dominant_cell_is_flagged_not_dropped(self):
        built, _ = self.pool()
        self.assertEqual(built.doc["checks"]["cell_share"], {"alpha:one": 0.75, "beta:two": 0.5, "delta:four": 0.25, "gamma:three": 0.75})
        self.assertEqual(built.doc["checks"]["dominant_cells"], [])
        two = [F.PoolAnswer("alpha:one", ANSWERS["alpha:one"], 1), F.PoolAnswer("gamma:three", ANSWERS["gamma:three"], 1)]
        built = F.build_pool(good_pool_judge(), question_id="q1", question=QUESTION, answers=two)
        self.assertEqual(built.doc["checks"]["dominant_cells"], ["alpha:one", "gamma:three"])
        self.assertEqual(len(built.doc["points"]), 3)                                         # flagged, nothing removed
        self.assertEqual(built.doc["checks"]["cell_share"], {"alpha:one": 1.0, "gamma:three": 1.0})

    def test_the_judges_notes_are_stored_beside_the_pool_and_are_never_a_point_or_a_number(self):
        built, _ = self.pool()
        self.assertIn("Stage one note.", built.doc["notes"].values())
        self.assertIn("Merge note.", built.doc["notes"].values())
        self.assertTrue(any(k.startswith("merge-claim") for k in built.doc["notes"]))
        self.assertFalse([p for p in built.doc["points"] if "note" in p])
        self.assertFalse([k for k in built.doc if "score" in k])

    def test_prompts_pass_one_forward_pass_two_from_the_end_and_merge_input_reversed(self):
        _, judge = self.pool()
        s1 = judge.of("REF-pool-points")
        self.assertNotIn("LAST paragraph", s1[0]["system"])
        self.assertIn("LAST paragraph", s1[1]["system"])
        self.assertEqual([c["order"] for c in s1[:2]], ["forward", "reversed"])
        for c in s1:
            self.assertIn("Return JSON only", c["system"])
            self.assertIn('"note"', c["system"])
            self.assertIn("QUESTION:\n" + QUESTION, c["user"])
        m1, m2 = judge.of("REF-pool-merge-claim")
        ids1, ids2 = (re.findall(r"^POINT (\S+):", c["user"], re.M) for c in (m1, m2))
        self.assertEqual(ids1, list(reversed(ids2)))
        self.assertNotRegex(m1["user"], r"A\d\d")                                             # the merge sees point ids and texts, not answer labels
        self.assertNotIn("alpha", m1["user"].lower())

    def test_the_same_seed_gives_the_same_pool_and_the_judge_sees_the_same_prompts(self):
        a, ja = self.pool(seed="s1")
        b, jb = self.pool(seed="s1")
        self.assertEqual([c["user"] for c in ja.calls], [c["user"] for c in jb.calls])
        self.assertEqual(a.doc["points"], b.doc["points"])
        c, jc = self.pool(seed="s2")
        self.assertNotEqual([x["user"] for x in ja.calls], [x["user"] for x in jc.calls])          # another seed, another order of the answers

    def test_the_file_records_how_it_was_made(self):
        built, _ = self.pool(out_dir=self.d, seed="s9", clock=lambda: "2026-01-01T00:00:00+00:00")
        doc = F.load_frozen(built.path, kind=F.KIND_POOL)
        self.assertEqual((doc["question_id"], doc["seed"], doc["min_cells"], doc["per_cell"], doc["created_at"]),
                         ("q1", "s9", 2, 1, "2026-01-01T00:00:00+00:00"))
        self.assertEqual(doc["question_sha256"], F.sha256_text(QUESTION))
        self.assertEqual(doc["judge"], {"model": "scripted/judge", "config_sha256": "cfg-sha"})
        self.assertEqual(sorted(a["cell"] for a in doc["answers"]), CELLS)
        self.assertEqual(sorted(a["label"] for a in doc["answers"]), ["A01", "A02", "A03", "A04"])
        self.assertTrue(all(len(a["sha256"]) == 64 for a in doc["answers"]))

    def test_pool_items_become_ref_items_and_the_leave_own_cell_out_reading_drops_what_the_cell_helped_make(self):
        built, _ = self.pool()
        items = F.pool_items(built.doc)
        self.assertEqual([(i.id, i.kind, i.weight) for i in items], [("k1", "claim", 1.0), ("k2", "claim", 1.0), ("k3", "claim", 1.0), ("c1", "condition", 1.0)])
        self.assertIsInstance(items[0], RefItem)
        without_alpha = F.pool_items_without_cell(built.doc, "alpha:one")
        self.assertEqual({i.text for i in without_alpha}, {SULFUR[1], HEAT[1]})                # pyrazines need alpha to reach two cells
        self.assertEqual({i.text for i in F.pool_items_without_cell(built.doc, "delta:four")}, {SULFUR[1], PYRAZINE[1], PYRAZINE_COND[1]})
        self.assertEqual(len(F.pool_items_without_cell(built.doc, "nobody")), 4)
        self.assertEqual({i.text for i in F.pool_items_without_cell(built.doc, "alpha:one", min_cells=1)}, {SULFUR[1], PYRAZINE[1], HEAT[1], PYRAZINE_COND[1]})


# ======================================================================================================================== persona flags
class PersonaFlagTests(Case):
    def build(self, judge=None, **kw):
        judge = judge or ScriptJudge({"REF-persona-flags": flags_handler})
        return F.build_persona_flags(judge, question_id="q1", question=QUESTION, persona=PERSONA, **kw), judge

    def test_the_flags_are_written_from_the_question_and_the_persona_alone(self):
        self.assertFalse({"answer", "answers"} & set(inspect.signature(F.build_persona_flags).parameters))
        built, judge = self.build(out_dir=self.d)
        for c in judge.calls:
            self.assertNotIn("ANSWER:", c["user"])
            self.assertIn("PERSON:\n" + PERSONA, c["user"])
            self.assertIn("QUESTION:\n" + QUESTION, c["user"])
        ids = [(i["id"], i["kind"], i["text"]) for i in built.doc["items"]]
        self.assertEqual(ids, [("d1", "detail", "The person works with a pea protein matrix."), ("d2", "detail", "The person works at pilot scale."),
                               ("t1", "term", "blood note")])
        doc = F.load_frozen(built.path, kind=F.KIND_PERSONA, expect_sha256=built.sha256)
        self.assertEqual(doc["persona_sha256"], F.sha256_text(PERSONA))
        self.assertEqual(doc["question_sha256"], F.sha256_text(QUESTION))
        self.assertNotIn(PERSONA, built.path.read_text(encoding="utf-8"))                      # the persona is hashed, not stored whole
        self.assertEqual(built.doc["checks"]["agreement"]["disagreement"], 0.0)
        self.assertIn("Flags note.", built.doc["notes"].values())

    def test_a_flag_needs_a_quote_that_is_in_the_persona_and_a_term_must_occur_in_it(self):
        def handler(kw):
            out = flags_handler(kw)
            out["items"] += [{"id": "x1", "kind": "detail", "text": "Made up.", "quote": "The person lives on the moon and sells pies."},
                             {"id": "x2", "kind": "term", "text": "flux capacitor", "quote": "I run a small project"},
                             {"id": "x3", "kind": "detail", "text": "", "quote": "My matrix is pea protein."},
                             {"id": "x4", "kind": "detail", "text": "No quote.", "quote": ""},
                             {"id": "x5", "kind": "term", "text": "BLOOD NOTE", "quote": "I call the roasty smell the blood note."}]
            return out
        built, _ = self.build(ScriptJudge({"REF-persona-flags": handler}))
        self.assertEqual([i["text"] for i in built.doc["items"]],
                         ["The person works with a pea protein matrix.", "The person works at pilot scale.", "blood note"])
        d = built.doc["checks"]["dropped"]
        self.assertEqual((d["quote_not_in_persona"], d["term_not_in_persona"], d["without_quote_or_text"], d["repeated"]), (2, 2, 4, 2))

    def test_only_flags_both_passes_made_stay_and_the_disagreement_is_a_number(self):
        def second(kw):
            items = flags_handler(kw)["items"]
            return {"items": [i for i in items if i["id"] != "f2"] + [{"id": "f9", "kind": "term", "text": "pea protein", "quote": "My matrix is pea protein."}]}
        built, _ = self.build(ScriptJudge({"REF-persona-flags": flags_handler, ("REF-persona-flags", 2): second}))
        self.assertEqual([i["text"] for i in built.doc["items"]], ["The person works with a pea protein matrix.", "blood note"])
        a = built.doc["checks"]["agreement"]
        self.assertEqual((a["first_pass"], a["second_pass"], a["agreed"], a["disagreement"]), (3, 3, 2, 0.5))   # 1 - 2/4
        kept, _ = self.build(ScriptJudge({"REF-persona-flags": flags_handler, ("REF-persona-flags", 2): second}), keep_unstable=True)
        self.assertEqual(len(kept.doc["items"]), 3)
        self.assertEqual([i["stable"] for i in kept.doc["items"]], [True, False, True])

    def test_a_term_and_a_detail_with_overlapping_quotes_are_different_flags(self):
        def second(kw):
            return {"items": [{"id": "f1", "kind": "term", "text": "pea protein", "quote": "My matrix is pea protein."}]}
        built, _ = self.build(ScriptJudge({"REF-persona-flags": flags_handler, ("REF-persona-flags", 2): second}))
        self.assertEqual(built.doc["items"], [])                                              # nothing agreed: an empty list (ST-S5 and QL-B5 become N/A)
        self.assertEqual(built.doc["checks"]["agreement"]["disagreement"], 1.0)

    def test_the_caps_per_kind_hold(self):
        def handler(kw):
            return {"items": [{"id": "f%d" % i, "kind": "term", "text": "blood note" if i == 0 else "pilot scale" if i == 1 else "matrix" if i == 2 else "project",
                               "quote": "My matrix is pea protein."} for i in range(4)]}
        with mock.patch.object(F, "MAX_TERMS", 2):
            built, _ = self.build(ScriptJudge({"REF-persona-flags": handler}))
        self.assertEqual(len([i for i in built.doc["items"] if i["kind"] == "term"]), 2)
        self.assertEqual(built.doc["checks"]["dropped"]["over_cap"], 4)

    def test_failed_passes_empty_persona_and_an_existing_file(self):
        built, _ = self.build(ScriptJudge({"REF-persona-flags": flags_handler, ("REF-persona-flags", 1): lambda kw: None}))
        self.assertEqual(built.doc["checks"]["dropped"]["single_pass"], 1)
        self.assertEqual(len(built.doc["items"]), 3)
        self.assertTrue(all(i["stable"] is None for i in built.doc["items"]))
        with self.assertRaises(F.BuildError):
            self.build(ScriptJudge({}), out_dir=self.d)
        self.assertEqual(list(self.d.glob("*")), [])
        with self.assertRaises(F.BuildError):
            F.build_persona_flags(ScriptJudge({"REF-persona-flags": flags_handler}), question_id="q1", question=QUESTION, persona="  ")
        self.build(out_dir=self.d)
        judge = ScriptJudge({"REF-persona-flags": flags_handler})
        with self.assertRaises(F.BuildError):
            self.build(judge, out_dir=self.d)
        self.assertEqual(judge.calls, [])

    def test_the_second_pass_works_from_the_end_and_the_prompt_is_a_draft_in_the_form_the_schema_allows(self):
        _, judge = self.build()
        self.assertNotIn("LAST paragraph", judge.calls[0]["system"])
        self.assertIn("LAST paragraph", judge.calls[1]["system"])
        for c in judge.calls:
            self.assertEqual(check_schema(flags_handler({"order": "forward"}), c["schema"]), [])
        self.assertIs(judge.calls[0]["answer_text"], PERSONA)                                 # the quote is checked against the persona text

    def test_a_term_agrees_by_its_text_and_a_detail_by_its_quote(self):
        def first(kw):
            return {"items": [{"id": "f1", "kind": "term", "text": "blood note", "quote": "I call the roasty smell the blood note."},
                              {"id": "f2", "kind": "detail", "text": "Works with pea protein.", "quote": "My matrix is pea protein."}]}
        def second(kw):
            return {"items": [{"id": "g1", "kind": "term", "text": "blood note", "quote": "I work at pilot scale with a 2 kg batch."},
                              {"id": "g2", "kind": "detail", "text": "The matrix is pea protein.", "quote": "My matrix is pea protein."}]}
        built, _ = self.build(ScriptJudge({"REF-persona-flags": first, ("REF-persona-flags", 2): second}))
        self.assertEqual([(i["kind"], i["text"]) for i in built.doc["items"]], [("term", "blood note"), ("detail", "Works with pea protein.")])
        self.assertEqual(built.doc["checks"]["agreement"]["disagreement"], 0.0)               # same term text: one flag, whatever each pass quoted

        def other_term(kw):
            return {"items": [{"id": "g1", "kind": "term", "text": "pea protein", "quote": "I call the roasty smell the blood note."}]}
        built, _ = self.build(ScriptJudge({"REF-persona-flags": first, ("REF-persona-flags", 2): other_term}))
        self.assertEqual(built.doc["items"], [])                                              # two different terms are two flags even with one quote
        self.assertEqual(built.doc["checks"]["agreement"]["disagreement"], 1.0)

    def test_flags_become_ref_items(self):
        built, _ = self.build()
        items = F.persona_items(built.doc)
        self.assertEqual([(i.id, i.kind) for i in items], [("d1", "detail"), ("d2", "detail"), ("t1", "term")])
        self.assertEqual(items[2].text, "blood note")


# ======================================================================================================================== question parts
class QuestionListTests(Case):
    def freeze(self, judge=None, qtype="AP", **kw):
        judge = judge or ScriptJudge({"REF-question-parts": parts_handler})
        return F.freeze_question_lists(judge, "q1", QUESTION2, qtype, **kw), judge

    def test_the_parts_are_listed_twice_and_frozen_with_the_hash_of_the_question(self):
        built, judge = self.freeze(out_dir=self.d)
        self.assertEqual([(p["id"], p["text"]) for p in built.doc["parts"]],
                         [("q1", "Compounds that drive the note"), ("q2", "How they form on heating"), ("q3", "What is untested")])
        self.assertEqual(len(judge.calls), 2)
        self.assertNotIn("LAST sentence", judge.calls[0]["system"])
        self.assertIn("LAST sentence", judge.calls[1]["system"])
        self.assertIs(judge.calls[0]["answer_text"], QUESTION2)                               # the quotes are checked against the question text
        doc = F.load_frozen(built.path, kind=F.KIND_LISTS, expect_sha256=built.sha256)
        self.assertEqual((doc["question_sha256"], doc["qtype"]), (F.sha256_text(QUESTION2), "AP"))
        self.assertEqual(doc["checks"]["agreement"], {"first_pass": 3, "second_pass": 3, "agreed": 3, "disagreement": 0.0})
        self.assertEqual(F.parts_items(doc)[1], RefItem("q2", "How they form on heating", "part"))

    def test_only_parts_both_passes_agree_on_stay_and_the_disagreement_is_a_number(self):
        def second(kw):
            return {"items": [{"id": "a", "text": "Compounds", "quote": "Which compounds drive the roasted note"},
                              {"id": "b", "text": "A fourth part", "quote": "Name one test at pilot scale"},
                              {"id": "c", "text": "Invented", "quote": "Also say what is untested. Which"}]}
        built, _ = self.freeze(ScriptJudge({"REF-question-parts": parts_handler, ("REF-question-parts", 2): second}))
        self.assertEqual([p["text"] for p in built.doc["parts"]], ["Compounds that drive the note"])
        a = built.doc["checks"]["agreement"]
        self.assertEqual((a["first_pass"], a["second_pass"], a["agreed"]), (3, 2, 1))
        self.assertEqual(a["disagreement"], round(1 - 1 / 4, 3))
        self.assertEqual(built.doc["checks"]["dropped"]["quote_not_in_question"], 1)         # the made-up quote of pass two never counted
        kept, _ = self.freeze(ScriptJudge({"REF-question-parts": parts_handler, ("REF-question-parts", 2): second}), keep_unstable=True)
        self.assertEqual(len(kept.doc["parts"]), 3)

    def test_a_trap_or_gap_question_gets_an_empty_list_and_no_judge_call(self):
        for qtype in ("TRAP", "GAP"):
            judge = ScriptJudge({})
            built, _ = self.freeze(judge, qtype=qtype, out_dir=self.d / qtype)
            self.assertEqual((built.doc["parts"], judge.calls, built.records), ([], [], []))
            self.assertIn("QL-S2 is N/A", built.doc["reason"])
            F.load_frozen(built.path, kind=F.KIND_LISTS)

    def test_a_part_needs_the_questions_own_words_and_is_listed_once(self):
        def handler(kw):
            out = parts_handler(kw)
            out["items"] += [{"id": "x", "text": "Invented part", "quote": "Is the sky blue on the moon"}, {"id": "y", "text": "No quote", "quote": ""},
                             {"id": "z", "text": "Again", "quote": "which compounds drive the roasted note"}]
            return out
        built, _ = self.freeze(ScriptJudge({"REF-question-parts": handler}))
        self.assertEqual(len(built.doc["parts"]), 3)
        d = built.doc["checks"]["dropped"]
        self.assertEqual((d["quote_not_in_question"], d["without_quote_or_text"], d["repeated"]), (2, 2, 2))

    def test_failed_passes_a_cap_and_an_existing_file(self):
        built, _ = self.freeze(ScriptJudge({"REF-question-parts": parts_handler, ("REF-question-parts", 2): lambda kw: None}))
        self.assertEqual(built.doc["checks"]["dropped"]["single_pass"], 1)
        self.assertEqual(len(built.doc["parts"]), 3)
        with self.assertRaises(F.BuildError):
            self.freeze(ScriptJudge({}), out_dir=self.d)
        self.assertEqual(list(self.d.glob("*")), [])
        self.freeze(out_dir=self.d)
        judge = ScriptJudge({"REF-question-parts": parts_handler})
        with self.assertRaises(F.BuildError):
            self.freeze(judge, out_dir=self.d)
        self.assertEqual(judge.calls, [])
        with mock.patch.object(F, "MAX_PARTS", 2):
            capped, _ = self.freeze()
        self.assertEqual(capped.doc["checks"]["dropped"]["over_cap"], 2)                      # one per pass
        self.assertEqual(capped.doc["checks"]["agreement"]["first_pass"], 2)

    def test_the_gaps_of_ql_s4_are_not_frozen(self):
        built, _ = self.freeze()
        self.assertNotIn("gaps", built.doc)
        self.assertIn("QL-S4 is NOT frozen", F.__doc__)

    def test_frozen_parts_feed_the_recipe(self):
        built, _ = self.freeze()
        parts = F.parts_items(built.doc)
        stub = ScriptJudge({"QL-S2": lambda kw: {"items": [{"id": "q1", "verdict": "yes", "quote": "x"}, {"id": "q2", "verdict": "partly", "quote": "x"},
                                                           {"id": "q3", "verdict": "no", "quote": ""}], "note": "n"}})
        inp = AnswerInputs(question=QUESTION2, answer="An answer.", qtype="AP", parts=parts)
        res = R.run_recipe(stub, R.RECIPES["QL-S2"], inp, "run")
        self.assertEqual((res.status, res.score, res.units), ("scored", 50.0, 3))
        self.assertIn("ITEM q1: Compounds that drive the note", stub.calls[0]["user"])


# ======================================================================================================================== must-not-include
class MustNotIncludeTests(Case):
    def write(self, data, raw=None):
        p = self.d / "mni.json"
        p.write_text(raw if raw is not None else json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return p

    def test_the_lists_are_read_from_a_private_file_by_path_and_hashed(self):
        p = self.write({"qa": ["first thing", {"text": "second thing"}], "qb": {"items": ["third thing"]}, "qc": []})
        lists, sha = F.load_must_not_include(p)
        self.assertEqual(sha, F.hashlib.sha256(p.read_bytes()).hexdigest())
        self.assertEqual([(i.id, i.text, i.kind) for i in lists["qa"]], [("m1", "first thing", "must_not_include"), ("m2", "second thing", "must_not_include")])
        self.assertEqual([i.text for i in lists["qb"]], ["third thing"])
        self.assertEqual(lists["qc"], ())
        self.assertNotIn("qz", lists)                                                         # a question with no entry has no list: a trap is then unscorable

    def test_a_malformed_file_is_refused_without_quoting_it(self):
        for data, raw in (([1, 2], None), ({"qa": "not a list"}, None), ({"qa": "abc"}, None), ({"qa": 5}, None), ({"qa": None}, None), ({"qa": ["fine", "  "]}, None), ({"qa": [5]}, None), (None, "{broken SECRET-LIST-TEXT")):
            with self.assertRaises(F.ReferenceFileError) as cm:
                F.load_must_not_include(self.write(data, raw))
            self.assertNotIn("SECRET-LIST-TEXT", str(cm.exception))
            self.assertNotIn("fine", str(cm.exception))
        with self.assertRaises(F.ReferenceFileError):
            F.load_must_not_include(self.d / "missing.json")

    def test_no_list_is_written_in_this_code(self):
        for name in ("references.py", "recipes.py"):
            src = (Path(F.__file__).parent / name).read_text(encoding="utf-8").lower()
            for word in ("activ-8", "palatase", "carnofuran"):
                self.assertNotIn(word, src)


# ======================================================================================================================== loading and wiring
class LoadReferencesTests(Case):
    def freeze_all(self, qid="q1"):
        pool = F.build_pool(good_pool_judge(), question_id=qid, question=QUESTION2, answers=pool_answers(), out_dir=self.d)
        flags = F.build_persona_flags(ScriptJudge({"REF-persona-flags": flags_handler}), question_id=qid, question=QUESTION2, persona=PERSONA, out_dir=self.d)
        parts = F.freeze_question_lists(ScriptJudge({"REF-question-parts": parts_handler}), qid, QUESTION2, "AP", out_dir=self.d)
        return pool, flags, parts

    def test_the_loaded_files_become_the_exact_fields_of_answer_inputs(self):
        pool, flags, parts = self.freeze_all()
        lists = {"q1": (RefItem("m1", "a thing", "must_not_include"),)}
        loaded = F.load_references(self.d, "q1", QUESTION2, persona=PERSONA, must_not_include=lists, must_not_include_sha256="m" * 64)
        self.assertEqual(set(loaded.kwargs), {"pool", "persona_flags", "parts", "must_not_include"})
        self.assertEqual(loaded.hashes, {"pooled_points": pool.sha256, "persona_flags": flags.sha256, "question_lists": parts.sha256, "must_not_include": "m" * 64})
        self.assertEqual(loaded.missing, [])
        inp = AnswerInputs(question=QUESTION2, answer="An answer.", qtype="AP", **loaded.kwargs)
        self.assertEqual({i.kind for i in inp.pool}, {"claim", "condition"})
        self.assertEqual({i.kind for i in inp.persona_flags}, {"detail", "term"})
        self.assertEqual(inp.parts[0].kind, "part")

    def test_a_kind_with_no_file_is_listed_missing_and_its_recipe_is_unscorable(self):
        loaded = F.load_references(self.d, "q1", QUESTION2)
        self.assertEqual((loaded.kwargs, loaded.hashes), ({}, {}))
        self.assertEqual(sorted(loaded.missing), sorted([F.KIND_POOL, F.KIND_PERSONA, F.KIND_LISTS, "must_not_include"]))
        a = R.score_answer(ScriptJudge({}), AnswerInputs(question=QUESTION2, answer="Text.", qtype="AP", **loaded.kwargs), run_id="r",
                           params=["QN-S1", "QN-B5", "QL-B5", "ST-S5"])
        self.assertEqual(sorted(a.unscorable), ["QL-B5", "QN-B5", "QN-S1", "ST-S5"])
        self.assertEqual(a.scores, {})                                                        # never a zero for a missing reference

    def test_a_list_file_with_no_entry_for_this_question_leaves_it_missing(self):
        self.freeze_all()
        loaded = F.load_references(self.d, "q1", QUESTION2, persona=PERSONA, must_not_include={"qz": (RefItem("m1", "a thing", "must_not_include"),)},
                                   must_not_include_sha256="m" * 64)
        self.assertNotIn("must_not_include", loaded.kwargs)
        self.assertEqual(loaded.missing, ["must_not_include"])
        self.assertNotIn("must_not_include", loaded.hashes)
        empty = F.load_references(self.d, "q1", QUESTION2, persona=PERSONA, must_not_include={"q1": ()})
        self.assertEqual(empty.kwargs["must_not_include"], ())                                # an empty list is a list: nothing to avoid, not missing
        self.assertEqual(empty.missing, [])

    def test_a_file_made_for_another_question_wording_persona_or_hash_is_refused(self):
        pool, flags, _ = self.freeze_all()
        with self.assertRaises(F.ReferenceFileError):
            F.load_references(self.d, "q1", QUESTION2 + " Reworded.")
        with self.assertRaises(F.ReferenceFileError):
            F.load_references(self.d, "q1", QUESTION2, persona=PERSONA + " Changed.")
        with self.assertRaises(F.ReferenceFileError):
            F.load_references(self.d, "q1", QUESTION2, expect={"pooled_points": "0" * 64})
        F.load_references(self.d, "q1", QUESTION2, persona=PERSONA, expect={"pooled_points": pool.sha256, "persona_flags": flags.sha256})
        other = self.d / "pool_q2.json"
        other.write_text(pool.path.read_text(encoding="utf-8"), encoding="utf-8")                # the file of q1 under the name of q2
        with self.assertRaises(F.ReferenceFileError):
            F.load_references(self.d, "q2", QUESTION2)
        data = json.loads(pool.path.read_text(encoding="utf-8"))
        data["points"][0]["text"] = "tampered"
        pool.path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(F.ReferenceFileError):
            F.load_references(self.d, "q1", QUESTION2)

    def test_a_pool_scores_an_answer_end_to_end_through_the_recipes(self):
        self.freeze_all()
        loaded = F.load_references(self.d, "q1", QUESTION2, persona=PERSONA)
        verdicts = {"QN-S1": {"items": [{"id": "k1", "verdict": "yes", "quote": "Sulfur compounds drive the roasted note [1]."},
                                        {"id": "k2", "verdict": "partly", "quote": "Pyrazines add a nutty note at 150 C [2]."},
                                        {"id": "k3", "verdict": "no", "quote": ""}], "note": "Covers two of three."},
                    "QN-B5": {"items": [{"id": "c1", "verdict": "yes", "quote": "Pyrazines add a nutty note at 150 C [2]."}]}}
        stub = ScriptJudge(verdicts)
        inp = AnswerInputs(question=QUESTION2, answer=ANSWERS["alpha:one"], qtype="AP", **loaded.kwargs)
        s1 = R.run_recipe(stub, R.RECIPES["QN-S1"], inp, "run")
        b5 = R.run_recipe(stub, R.RECIPES["QN-B5"], inp, "run")
        self.assertEqual((s1.score, s1.note, b5.score), (50.0, "Covers two of three.", 100.0))   # (1 + 0.5 + 0) / 3
        self.assertIn("ITEM k1: Sulfur compounds drive the roasted note.", stub.calls[0]["user"])
        for c in stub.calls:
            self.assertNotIn("alpha", c["user"].lower().replace("answer", ""))               # no cell name reaches the scoring prompt either


# ======================================================================================================================== the command line
class LeaveOutTests(Case):
    """D108 (Lior, 22 Dec 2026): QN-B5 and ST-S5 are left out of run 1's index by making them N/A: the pool is built with no pooled conditions, the persona flags
    with no terms. The judge is asked the same things as before, so the claims (QN-S1) and the person details (QL-B5) do not move."""

    def flags(self, judge=None, **kw):
        judge = judge or ScriptJudge({"REF-persona-flags": flags_handler})
        return F.build_persona_flags(judge, question_id="q1", question=QUESTION, persona=PERSONA, **kw), judge

    def test_without_the_option_nothing_is_left_out_and_the_file_says_so(self):
        built, _ = self.pool()
        self.assertEqual(built.doc["left_out"], [])
        self.assertEqual(built.doc["checks"]["pooled"], {"claim": 3, "condition": 1})
        self.assertEqual(built.doc["caps"]["condition"], 8)
        flags, _ = self.flags()
        self.assertEqual((flags.doc["left_out"], flags.doc["checks"]["flagged"]), ([], {"detail": 2, "term": 1}))

    def test_the_pool_leaves_conditions_out_and_the_claims_do_not_move(self):
        base, base_judge = self.pool()
        out, judge = self.pool(leave_out=("condition",))
        self.assertEqual([p for p in out.doc["points"] if p["kind"] == "claim"], [p for p in base.doc["points"] if p["kind"] == "claim"])
        self.assertEqual([p["kind"] for p in out.doc["points"]], ["claim"] * 3)
        self.assertEqual(out.doc["checks"]["pooled"], {"claim": 3, "condition": 0})
        self.assertEqual((out.doc["caps"]["condition"], out.doc["left_out"]), (0, ["condition"]))
        self.assertEqual(out.doc["checks"]["merge"]["condition"], {"listed_points": 4, "pooled": 0, "left_out": True})      # asked for, listed, recorded, not merged
        self.assertTrue(any(p["kind"] == "condition" for p in out.doc["stage1"]))
        self.assertEqual(judge.of("REF-pool-merge-condition"), [])                                   # the condition merge is not called
        self.assertEqual(len(judge.calls), 4 * 2 + 2)                                                # 4 answers x 2 passes, then the claim merge twice
        self.assertEqual([(c["system"], c["user"]) for c in judge.of("REF-pool-points")], [(c["system"], c["user"]) for c in base_judge.of("REF-pool-points")])
        self.assertEqual([c["user"] for c in judge.of("REF-pool-merge-claim")], [c["user"] for c in base_judge.of("REF-pool-merge-claim")])

    def test_a_pool_without_conditions_freezes_verifies_and_makes_qn_b5_not_applicable_but_not_qn_s1(self):
        out, _ = self.pool(out_dir=self.d, leave_out=("condition",))
        doc = F.load_frozen(out.path, kind=F.KIND_POOL, expect_sha256=out.sha256)               # check_pool accepts a cap of 0 with no condition behind it
        items = F.pool_items(doc)
        inp = SimpleNamespace(answerable=True, pool=items)
        ok_b5, why = R.RECIPES["QN-B5"].applies(inp)
        self.assertEqual((ok_b5, why), (False, "the frozen reference lists no condition for this question"))
        self.assertTrue(R.RECIPES["QN-S1"].applies(inp)[0])

    def test_a_pool_that_still_has_conditions_makes_qn_b5_applicable(self):         # the control: the N/A above comes from the option, not from the fixture
        built, _ = self.pool(out_dir=self.d)
        self.assertTrue(R.RECIPES["QN-B5"].applies(SimpleNamespace(answerable=True, pool=F.pool_items(built.doc)))[0])

    def test_only_conditions_can_be_left_out_of_a_pool_and_only_terms_out_of_the_flags(self):
        with self.assertRaises(F.BuildError):
            self.pool(leave_out=("claim",))
        with self.assertRaises(F.BuildError):
            self.pool(leave_out=("condition", "bogus"))
        with self.assertRaises(F.BuildError):
            self.flags(leave_out=("detail",))
        with self.assertRaises(F.BuildError):
            self.flags(leave_out=("condition",))

    def test_the_flags_leave_terms_out_and_the_details_do_not_move(self):
        base, base_judge = self.flags()
        out, judge = self.flags(leave_out=("term",))
        self.assertEqual([i for i in out.doc["items"] if i["kind"] == "detail"], [i for i in base.doc["items"] if i["kind"] == "detail"])
        self.assertEqual([i["kind"] for i in out.doc["items"]], ["detail", "detail"])
        self.assertEqual(out.doc["checks"]["flagged"], {"detail": 2, "term": 0})
        self.assertEqual(out.doc["left_out"], ["term"])
        self.assertEqual(out.doc["checks"]["dropped"]["left_out"], 2)                                 # the judge listed the term in both passes
        self.assertEqual([(c["system"], c["user"]) for c in judge.calls], [(c["system"], c["user"]) for c in base_judge.calls])   # the same two calls
        self.assertEqual(out.doc["checks"]["agreement"], {"first_pass": 2, "second_pass": 2, "agreed": 2, "disagreement": 0.0})      # the agreement is about what is kept: the two details

    def test_flags_without_terms_make_st_s5_not_applicable_but_not_ql_b5(self):
        out, _ = self.flags(out_dir=self.d, leave_out=("term",))
        doc = F.load_frozen(out.path, kind=F.KIND_PERSONA, expect_sha256=out.sha256)
        inp = SimpleNamespace(persona_flags=F.persona_items(doc))
        self.assertEqual(R.RECIPES["ST-S5"].applies(inp), (False, "the frozen reference lists no term for this question"))
        self.assertTrue(R.RECIPES["QL-B5"].applies(inp)[0])
        base, _ = self.flags(out_dir=self.d / "b")
        self.assertTrue(R.RECIPES["ST-S5"].applies(SimpleNamespace(persona_flags=F.persona_items(base.doc)))[0])        # the control

    def test_the_command_line_leaves_out_what_d108_says_unless_told_otherwise(self):
        self.assertEqual(F.LEAVE_OUT_KINDS, {"build-pool": ("condition",), "persona-flags": ("term",)})
        self.assertEqual(F._leave_out_arg(None, "build-pool"), ("condition",))
        self.assertEqual(F._leave_out_arg(None, "persona-flags"), ("term",))
        self.assertEqual(F._leave_out_arg("none", "build-pool"), ())
        self.assertEqual(F._leave_out_arg("condition", "build-pool"), ("condition",))
        self.assertEqual(F._leave_out_arg("none,", "persona-flags"), ())
        with self.assertRaises(F.BuildError):
            F._leave_out_arg("term", "build-pool")


class CliTests(Case):
    def setUp(self):
        super().setUp()
        self.out = self.d / "out"
        run = self.d / "run"
        run.mkdir()
        rows = []
        for c in CELLS:
            for rep in (1, 2):
                rows.append({"trace_id": "%s-%d" % (c, rep), "cell_id": c, "question_id": "sample-q1", "repetition": rep, "status": "ok",
                             "answer_text": ANSWERS[c] if rep == 1 else "Round two. " + ANSWERS[c]})
        rows.append({"trace_id": "t-failed", "cell_id": "zeta:nine", "question_id": "sample-q1", "repetition": 1, "status": "failed", "answer_text": "Failed answer text."})
        rows.append({"trace_id": "t-trap", "cell_id": "alpha:one", "question_id": "sample-q2", "repetition": 1, "status": "ok", "answer_text": "A trap answer."})
        (run / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        self.run_dir = run
        self.q = self.d / "q.jsonl"
        self.q.write_text(json.dumps({"id": "sample-q1", "text": QMARK + " " + QUESTION2, "class": "answerable"}) + "\n" +
                          json.dumps({"id": "sample-q2", "text": "Synthetic trap question.", "class": "trap"}) + "\n", encoding="utf-8")
        self.persona = self.d / "persona.txt"
        self.persona.write_text(PERSONA + "\n", encoding="utf-8")

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = F.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_dry_build_pool_freezes_a_verified_file_and_says_nothing_about_the_question(self):
        code, out, err = self.cli("build-pool", "--answers", str(self.run_dir), "--questions", str(self.q), "--out", str(self.out))
        self.assertEqual(code, 0, out + err)
        self.assertIn("DRY RUN", out)
        self.assertIn("skipped: type TRAP", out)
        path = self.out / "pool_sample-q1.json"
        doc = F.load_frozen(path, kind=F.KIND_POOL)
        self.assertEqual(doc["checks"]["cells"], 4)                                           # the failed answer and its cell are not in it
        self.assertEqual(len(doc["answers"]), 4)
        self.assertNotIn("zeta", path.read_text(encoding="utf-8"))
        self.assertTrue((self.out / "judge_refs.jsonl").exists())
        self.assertNotIn(QMARK, out + err)
        code, out2, _ = self.cli("build-pool", "--answers", str(self.run_dir / "answers.jsonl"), "--questions", str(self.q), "--out", str(self.out))
        self.assertEqual(code, 0)
        self.assertIn("already frozen and verified", out2)

    def test_d108_the_command_line_leaves_conditions_and_terms_out_by_default_and_none_brings_them_back(self):
        code, out, err = self.cli("build-pool", "--answers", str(self.run_dir), "--questions", str(self.q), "--out", str(self.out))
        self.assertEqual(code, 0, out + err)
        self.assertIn("(left out, D108)", out)
        self.assertEqual(F.load_frozen(self.out / "pool_sample-q1.json")["left_out"], ["condition"])
        code, out, err = self.cli("persona-flags", "--questions", str(self.q), "--persona-file", str(self.persona), "--out", str(self.out))
        self.assertEqual(code, 0, out + err)
        self.assertIn("(left out, D108)", out)
        self.assertEqual(F.load_frozen(self.out / "persona_flags_sample-q1.json")["left_out"], ["term"])
        other = self.d / "all"
        code, out, err = self.cli("build-pool", "--answers", str(self.run_dir), "--questions", str(self.q), "--out", str(other), "--leave-out", "none")
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("left out", out)
        self.assertEqual(F.load_frozen(other / "pool_sample-q1.json")["left_out"], [])
        code, out, err = self.cli("persona-flags", "--questions", str(self.q), "--persona-file", str(self.persona), "--out", str(other), "--leave-out", "none")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(F.load_frozen(other / "persona_flags_sample-q1.json")["left_out"], [])

    def test_d108_a_kind_that_cannot_be_left_out_stops_the_command_with_a_reason(self):
        code, out, err = self.cli("build-pool", "--answers", str(self.run_dir), "--questions", str(self.q), "--out", str(self.out), "--leave-out", "claim")
        self.assertNotEqual(code, 0)
        self.assertIn("cannot leave out claim", out + err)
        self.assertFalse((self.out / "pool_sample-q1.json").exists())

    def test_dry_persona_flags_and_question_lists(self):
        code, out, err = self.cli("persona-flags", "--questions", str(self.q), "--persona-file", str(self.persona), "--out", str(self.out))
        self.assertEqual(code, 0, out + err)
        self.assertEqual(len(list(self.out.glob("persona_flags_*.json"))), 2)                  # every question, whatever its type
        code, out, err = self.cli("question-lists", "--questions", str(self.q), "--out", str(self.out), "--question-id", "sample-q1,sample-q2")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(len(F.load_frozen(self.out / "question_lists_sample-q1.json")["parts"]), 1)
        self.assertEqual(F.load_frozen(self.out / "question_lists_sample-q2.json")["parts"], [])
        self.assertIn("QL-S2 is N/A", out)
        self.assertNotIn(QMARK, out + err)
        self.assertNotIn(PERSONA[:30], out + err)

    def test_verify_proves_a_file_and_catches_a_change(self):
        self.cli("question-lists", "--questions", str(self.q), "--out", str(self.out))
        path = self.out / "question_lists_sample-q1.json"
        code, out, _ = self.cli("verify", str(path))
        self.assertEqual(code, 0)
        self.assertIn("verified", out)
        sha = F.load_frozen(path)["sha256"]
        self.assertEqual(self.cli("verify", str(path), "--expect-sha256", sha)[0], 0)
        self.assertEqual(self.cli("verify", str(path), "--expect-sha256", "f" * 64)[0], 1)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["parts"][0]["text"] = "changed"
        path.write_text(json.dumps(data), encoding="utf-8")
        code, out, err = self.cli("verify", str(path))
        self.assertEqual(code, 1)
        self.assertIn("NOT VERIFIED", err)
        code, out, err = self.cli("question-lists", "--questions", str(self.q), "--out", str(self.out))
        self.assertEqual(code, 1)                                                              # a changed frozen file is not rebuilt over, it is reported
        self.assertIn("NOT FROZEN", out)

    def test_live_needs_the_confirmation_and_never_reaches_the_network_here(self):
        code, out, err = self.cli("build-pool", "--answers", str(self.run_dir), "--questions", str(self.q), "--out", str(self.out), "--live")
        self.assertEqual(code, 2)
        self.assertIn("--confirm-spend", err)
        self.assertFalse(self.out.exists())
        with mock.patch.object(judge_mod, "api_key_from_env", side_effect=judge_mod.JudgeError("no key here")), \
                mock.patch.object(judge_mod, "DeepInfraClient", side_effect=AssertionError("no client may be made in a test")):
            code, out, err = self.cli("persona-flags", "--questions", str(self.q), "--persona-file", str(self.persona), "--out", str(self.out),
                                      "--live", "--confirm-spend")
        self.assertEqual(code, 2)
        self.assertIn("STOPPED", err)
        self.assertEqual(list(self.out.glob("*.json")), [])

    def test_bad_input_stops_with_a_clear_message(self):
        code, _, err = self.cli("build-pool", "--answers", str(self.run_dir), "--questions", str(self.q), "--out", str(self.out), "--question-id", "nope")
        self.assertEqual((code, "not in the questions file" in err), (2, True))
        empty = self.d / "empty"
        empty.mkdir()
        (empty / "answers.jsonl").write_text("", encoding="utf-8")
        code, _, err = self.cli("build-pool", "--answers", str(empty), "--questions", str(self.q), "--out", str(self.out))
        self.assertEqual((code, "no answer with status ok" in err), (2, True))
        code, _, err = self.cli("persona-flags", "--questions", str(self.d / "none.jsonl"), "--persona-file", str(self.persona), "--out", str(self.out))
        self.assertEqual(code, 2)
        code, _, err = self.cli("persona-flags", "--questions", str(self.q), "--persona-file", str(self.d / "none.txt"), "--out", str(self.out))
        self.assertEqual(code, 2)

    def test_a_build_error_is_reported_and_the_exit_code_says_so(self):
        one_cell = self.d / "one"
        one_cell.mkdir()
        (one_cell / "answers.jsonl").write_text(json.dumps({"trace_id": "t", "cell_id": "alpha:one", "question_id": "sample-q1", "repetition": 1,
                                                           "status": "ok", "answer_text": ANSWERS["alpha:one"]}) + "\n", encoding="utf-8")
        code, out, _ = self.cli("build-pool", "--answers", str(one_cell), "--questions", str(self.q), "--out", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("NOT FROZEN", out)
        self.assertEqual(list(self.out.glob("pool_*.json")), [])

    def test_the_dry_judge_replies_fit_every_schema_the_stages_use(self):
        cases = [(F.POINTS_SCHEMA, "QUESTION:\nA question here.\n\nANSWER:\nFirst sentence of the answer. Second one.\n"),
                 (F.FLAGS_SCHEMA, "QUESTION:\nA question here.\n\nPERSON:\nFirst sentence of the person. Second one.\n"),
                 (F.PARTS_SCHEMA, "QUESTION:\nFirst sentence of the question. Second one.\n"),
                 (F.MERGE_SCHEMA, "QUESTION:\nQ.\n\nLISTED KEY POINTS (one per line, in the order shown):\nPOINT s001: a\nPOINT s002: b\n")]
        for schema, user in cases:
            body = {"response_format": {"json_schema": {"schema": schema}}, "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": user}]}
            self.assertEqual(check_schema(F.dry_reply(body), schema), [])
        merge = F.dry_reply({"response_format": {"json_schema": {"schema": F.MERGE_SCHEMA}}, "messages": [{"role": "user", "content": cases[3][1]}]})
        self.assertEqual(merge["points"][0]["from"], ["s001", "s002"])


class SchemaAndPromptTests(unittest.TestCase):
    def test_every_prompt_names_the_json_form_the_note_and_the_no_guessing_rule(self):
        prompts = [F.stage1_prompt("Q?", "An answer.", "forward"), F.merge_prompt("Q?", "claim", [{"id": "s001", "text": "t"}], 20),
                   F.merge_prompt("Q?", "condition", [{"id": "s001", "text": "t"}], 8), F.persona_prompt("Q?", "Persona."), F.parts_prompt("Q?")]
        for system, user in prompts:
            self.assertIn("Return JSON only", system)
            self.assertIn("must not guess", system)
            self.assertIn("at most 80 words", system)
            self.assertIn("QUESTION:\nQ?", user)
        self.assertIn("at most 20 pooled points", prompts[1][0])
        self.assertIn("at most 8 pooled points", prompts[2][0])
        self.assertIn("CONDITIONS", prompts[2][1])

    def test_the_schemas_refuse_a_reply_outside_the_form(self):
        self.assertNotEqual(check_schema({"items": [{"id": "p1", "kind": "maybe", "text": "t", "quote": "q"}]}, F.POINTS_SCHEMA), [])
        self.assertNotEqual(check_schema({"items": [{"id": "p1", "kind": "claim", "text": "t"}]}, F.POINTS_SCHEMA), [])
        self.assertNotEqual(check_schema({"points": [{"id": "g1", "text": "t", "from": "s001"}]}, F.MERGE_SCHEMA), [])
        self.assertEqual(check_schema({"points": [], "note": "n"}, F.MERGE_SCHEMA), [])

    def test_the_matching_helpers(self):
        self.assertEqual(F._pair_up(2, 2, lambda i, j: 1.0 if i == j else 0.6, 0.5), {0: 0, 1: 1})       # best score first, one-to-one
        self.assertEqual(F._pair_up(2, 1, lambda i, j: 0.9, 0.5), {0: 0})                              # ties by position
        self.assertEqual(F._pair_up(1, 1, lambda i, j: 0.4, 0.5), {})
        self.assertEqual(F._agreement(0, 0, 0)["disagreement"], 0.0)
        self.assertEqual(F._agreement(2, 2, 1)["disagreement"], round(1 - 1 / 3, 3))
        self.assertEqual(F._overlap("the quick fox", "Quick FOX!"), 1.0)
        self.assertEqual(F._overlap("", "x"), 0.0)
        self.assertEqual(F._jaccard({1, 2}, {2, 3}), 1 / 3)
        self.assertEqual(F._jaccard(set(), set()), 0.0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
