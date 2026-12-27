# Last updated: 2026-12-27 11:02 UTC · Claude (Opus 5.6, advisory 2) · the terms freeze gets --allow-mixed, no other step does · earlier 2026-12-23 00:09 UTC · Claude (Sonnet 5.5, advisory 2) · tests: the Google reminder quotes the plan's count; a failing plan stops · earlier 2026-12-23 00:09 UTC · Claude (Sonnet 5.5, advisory 2) · tests: a different run id is refused, NEW_RUN=1, the run id and its answers are printed before the word · earlier 2026-12-23 00:07 UTC · Claude (Sonnet 5.5, advisory 2) · tests for the remembered run id (a resume after midnight UTC) · earlier 2026-12-23 00:04 UTC · Claude (Sonnet 5.5, advisory 2) · two more tests (neonctl and env file give no address) · earlier 2026-12-23 00:05 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: tests of the two-part run_full.command (D111): the real script runs against stubs; no network, no model, no spend
"""Run:  /usr/local/bin/python3 benchmark/tests/test_run_full_launcher.py   (from anywhere)

The REAL launcher script is copied into a scratch tree and run with `bash`, with stub programs in place of python, neonctl, pmset and caffeinate. The stubs only write the
arguments they were called with into a log, so the tests can say which stages the launcher started, with which cells, and which checks it made for each part. Nothing here
touches a network, a database, a key or a model. All values are synthetic (a connection address is built without any password)."""
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import run_pilot

REPO = Path(__file__).resolve().parents[2]
LAUNCHER = REPO / "benchmark" / "tools" / "run_full.command"

STUB_PY = """#!/bin/bash
# stub python: log the call, answer the few things the launcher reads from it
echo "PY $*" >> "$STUB_LOG"
case "$*" in
  *"merge-terms"*|*"condenser freeze"*) exit "${STUB_RC_TERMS:-0}" ;;
  *"full_run plan"*) echo "PLAN stub"; [ -n "${STUB_PLAN_NO_GOOGLE:-}" ] || echo "  Google Search grounding: about 1,680 queries (synthetic) · default limit 1,500 a day per project"; exit "${STUB_RC_PLAN:-0}" ;;
esac
if [ "$1" = "-I" ] && [ "$2" = "-c" ] && [[ "${@: -1}" == *.env.dev ]]; then [ -n "${STUB_ENVDEV_EMPTY:-}" ] || echo "postgresql://localhost/stub"; fi
if [ "$1" = "-c" ] && [[ "$2" == *import\\ psycopg2* ]]; then exit "${STUB_RC_PSYCOPG:-0}"; fi
exit "${STUB_RC:-0}"
"""
STUB_NEONCTL = """#!/bin/bash
echo "NEONCTL $*" >> "$STUB_LOG"
[ -n "${STUB_NEON_EMPTY:-}" ] || echo "postgresql://localhost/graph-stub"
"""
STUB_PMSET = """#!/bin/bash
echo "Now drawing from 'AC Power'"
"""
STUB_CAFFEINATE = """#!/bin/bash
shift
exec "$@"
"""
STUB_DATE = """#!/bin/bash
echo "${STUB_DATE:-20261223}"
"""


def parse_cells(name: str) -> list[str]:
    text = LAUNCHER.read_text(encoding="utf-8")
    m = re.search(r'^%s="([^"]+)"$' % name, text, re.M)
    assert m, name
    return m.group(1).split(",")


class Scratch:
    """A scratch tree that looks enough like the repo for the launcher: it finds itself at <tree>/benchmark/tools/run_full.command and works from there."""

    def __init__(self, with_run_env: bool = True):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "benchmark" / "tools").mkdir(parents=True)
        shutil.copy2(LAUNCHER, self.root / "benchmark" / "tools" / "run_full.command")
        priv = self.root / "benchmark" / "private"
        for d in ("probes/condensed_terms_draft3_21dec", "questions", "graph/cards"):
            (priv / d).mkdir(parents=True)
        (priv / "benchmark_keys.env").write_text("SYNTHETIC_NAME=1\n", encoding="utf-8")
        (priv / "probes" / "condenser_selection_history_21dec.json").write_text("{}", encoding="utf-8")
        (priv / "questions" / "oracle_run1_questions_DRAFT.jsonl").write_text('{"id": "sq-1", "text": "synthetic"}\n', encoding="utf-8")
        (priv / "graph" / "cards" / "evidence_cards_v1.json").write_text("{}", encoding="utf-8")
        if with_run_env:
            (priv / "run.env").write_text("SYNTHETIC=1\n", encoding="utf-8")
        (self.root / ".env.dev").write_text("DATABASE_URL=postgresql://localhost/stub\n", encoding="utf-8")
        self.bin = self.root / "stubs"
        self.bin.mkdir()
        for name, text in (("python", STUB_PY), ("neonctl", STUB_NEONCTL), ("pmset", STUB_PMSET), ("caffeinate", STUB_CAFFEINATE), ("date", STUB_DATE)):
            f = self.bin / name
            f.write_text(text, encoding="utf-8")
            f.chmod(f.stat().st_mode | stat.S_IXUSR)
        self.log = self.root / "calls.log"
        self.log.write_text("", encoding="utf-8")

    def run(self, stdin: str, **env):
        e = {"PATH": "%s:/usr/bin:/bin" % self.bin, "PY": str(self.bin / "python"), "STUB_LOG": str(self.log), "RUN_ID": "rt", "HOME": str(self.root),
             "NEW_TERMS_DIR": str(self.root / "newterms")}
        self.log.write_text("", encoding="utf-8")                                 # the calls of THIS start only
        e.update({k: v for k, v in env.items() if v is not None})
        for k, v in env.items():
            if v is None:
                e.pop(k, None)
        p = subprocess.run(["bash", str(self.root / "benchmark" / "tools" / "run_full.command")], input=stdin, text=True, capture_output=True, env=e, timeout=60)
        return p.returncode, p.stdout + p.stderr, self.log.read_text(encoding="utf-8").splitlines()

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


def stage_calls(calls, stage):
    return [c for c in calls if " -B -m benchmark.full_run %s " % stage in c + " "]


class Case(unittest.TestCase):
    def scratch(self, **kw):
        s = Scratch(**kw)
        self.addCleanup(s.close)
        return s


class TheTwoPartsAreTheThirteenCells(unittest.TestCase):
    def test_api_and_local_together_are_exactly_the_cells_of_run_1(self):
        api, local = parse_cells("API_CELLS"), parse_cells("LOCAL_CELLS")
        self.assertEqual(sorted(api + local), sorted(run_pilot.RUN1_CELLS.split(",")))
        self.assertFalse(set(api) & set(local))
        self.assertEqual((len(api), len(local)), (9, 4))

    def test_no_local_cell_is_in_the_api_part_and_no_model_cell_in_the_local_part(self):
        self.assertTrue(all(c.startswith(("oracle:", "local:")) for c in parse_cells("LOCAL_CELLS")))
        self.assertFalse(any(c.startswith(("oracle:", "local:")) for c in parse_cells("API_CELLS")))


class TheRunIdSurvivesMidnight(Case):
    """Found 23 Dec 2026 00:06 UTC: a date in the run id made a resume after midnight open a NEW run folder and ask every answer again."""

    def pointer(self, s):
        return s.root / "data" / "benchmark" / "runs" / ".run1_id"

    def test_the_first_start_names_the_run_after_the_day_and_remembers_it_once_the_word_is_accepted(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("api\nANSWERS-API\n\n", RUN_ID=None, STUB_DATE="20261223")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.pointer(s).read_text().strip(), "bm-run1-20261223")
        self.assertIn("--run-id bm-run1-20261223", stage_calls(calls, "answers")[0])

    def test_a_later_start_on_another_day_continues_the_same_run(self):
        s = self.scratch(with_run_env=False)
        s.run("api\nANSWERS-API\n\n", RUN_ID=None, STUB_DATE="20261223")
        rc, out, calls = s.run("api\nANSWERS-API\n\n", RUN_ID=None, STUB_DATE="20261224")
        self.assertEqual(rc, 0, out)
        self.assertIn("continuing the run recorded", out)
        for stage in ("plan", "preflight", "references", "answers", "check"):
            self.assertIn("--run-id bm-run1-20261223", stage_calls(calls, stage)[0], stage)
        self.assertNotIn("bm-run1-20261224", "\n".join(calls))

    def test_the_second_part_on_another_day_also_continues_it(self):
        s = self.scratch()
        s.run("api\nANSWERS-API\n\n", RUN_ID=None, STUB_DATE="20261223")
        rc, out, calls = s.run("local\nANSWERS-LOCAL\n\n", RUN_ID=None, STUB_DATE="20261225")
        self.assertEqual(rc, 0, out)
        self.assertIn("--run-id bm-run1-20261223", stage_calls(calls, "answers")[0])

    def test_a_start_that_stops_at_the_word_remembers_nothing(self):
        s = self.scratch(with_run_env=False)
        s.run("api\nno\n", RUN_ID=None, STUB_DATE="20261223")
        self.assertFalse(self.pointer(s).exists())
        rc, out, calls = s.run("api\nANSWERS-API\n\n", RUN_ID=None, STUB_DATE="20261224")
        self.assertIn("--run-id bm-run1-20261224", stage_calls(calls, "answers")[0])

    def test_the_same_run_id_given_in_the_environment_is_fine(self):
        s = self.scratch(with_run_env=False)
        s.run("api\nANSWERS-API\n\n", RUN_ID="bm-run1-20261223", STUB_DATE="20261223")
        rc, out, calls = s.run("api\nANSWERS-API\n\n", RUN_ID="bm-run1-20261223", STUB_DATE="20261224")
        self.assertEqual(rc, 0, out)
        self.assertIn("--run-id bm-run1-20261223", stage_calls(calls, "answers")[0])
        self.assertIn("the run id you gave", out)

    def test_a_different_run_id_than_the_remembered_one_is_refused_before_anything_runs(self):
        s = self.scratch(with_run_env=False)
        s.run("api\nANSWERS-API\n\n", RUN_ID=None, STUB_DATE="20261223")
        rc, out, calls = s.run("api\nANSWERS-API\n\n", RUN_ID="other-run", STUB_DATE="20261224")
        self.assertEqual(rc, 1)
        self.assertIn("Both parts of run 1 must use one run id", out)
        self.assertFalse([c for c in calls if "benchmark." in c])                # nothing at all ran, not even the free steps
        self.assertEqual(self.pointer(s).read_text().strip(), "bm-run1-20261223")

    def test_new_run_lets_a_different_run_id_begin_another_run(self):
        s = self.scratch(with_run_env=False)
        s.run("api\nANSWERS-API\n\n", RUN_ID=None, STUB_DATE="20261223")
        rc, out, calls = s.run("api\nANSWERS-API\n\n", RUN_ID="other-run", NEW_RUN="1")
        self.assertEqual(rc, 0, out)
        self.assertIn("--run-id other-run", stage_calls(calls, "answers")[0])
        self.assertEqual(self.pointer(s).read_text().strip(), "other-run")

    def test_the_run_id_and_what_it_holds_are_printed_before_the_word_is_asked(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("api\nno\n", RUN_ID=None, STUB_DATE="20261223")
        self.assertIn("Run id: bm-run1-20261223", out)
        self.assertLess(out.index("Run id:"), out.index("What to run"))
        self.assertTrue([c for c in calls if "benchmark.run_state" in c and "--run-dir" in c])

    def test_a_remembered_id_that_is_not_a_plain_name_stops_everything(self):
        s = self.scratch(with_run_env=False)
        self.pointer(s).parent.mkdir(parents=True)
        self.pointer(s).write_text("../../elsewhere\n", encoding="utf-8")
        rc, out, calls = s.run("api\nANSWERS-API\n\n", RUN_ID=None)
        self.assertEqual(rc, 1)
        self.assertIn("not a plain name", out)
        self.assertFalse(stage_calls(calls, "answers"))
        self.assertFalse(stage_calls(calls, "plan"))


class ApiPartTests(Case):
    def test_it_needs_no_rig_no_neonctl_and_no_database_port(self):
        s = self.scratch(with_run_env=False)                                    # no run.env at all
        rc, out, calls = s.run("api\nANSWERS-API\n\n")
        self.assertEqual(rc, 0, out)
        self.assertFalse([c for c in calls if c.startswith("NEONCTL")])
        self.assertFalse([c for c in calls if "psycopg2" in c or "socket" in c or ".env.dev" in c])
        self.assertNotIn("local Oracle is not running", out)

    def test_the_stages_run_in_order_with_the_api_cells_and_the_check_covers_the_same_cells(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("api\nANSWERS-API\n\n")
        api = ",".join(parse_cells("API_CELLS"))
        order = [c.split("benchmark.full_run ")[1].split()[0] for c in calls if "benchmark.full_run" in c]
        self.assertEqual(order, ["plan", "preflight", "references", "answers", "check"])
        for stage in ("plan", "preflight", "references", "answers", "check"):
            call = stage_calls(calls, stage)[0]
            self.assertIn("--cells %s" % api, call, stage)
            self.assertIn("--run-id rt", call)
        self.assertIn("Part api is done", out)

    def test_it_prints_the_google_reminder_before_the_word(self):
        s = self.scratch(with_run_env=False)
        rc, out, _ = s.run("api\nnothing\n")
        self.assertIn("GOOGLE:", out)
        self.assertLess(out.index("GOOGLE:"), out.index("What to run"))

    def test_the_google_reminder_quotes_the_plans_own_search_count(self):
        s = self.scratch(with_run_env=False)
        rc, out, _ = s.run("api\nno\n")
        reminder = out[out.index("GOOGLE:"):out.index("What to run")]
        self.assertIn("about 1,680 queries", reminder)
        self.assertIn("2,500", reminder)

    def test_a_plan_with_no_google_line_says_so_instead_of_staying_quiet(self):
        s = self.scratch(with_run_env=False)
        rc, out, _ = s.run("api\nno\n", STUB_PLAN_NO_GOOGLE="1")
        self.assertIn("the plan above has no Google line", out)

    def test_a_failing_plan_stops_before_the_word_is_asked(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("api\nANSWERS-API\n", STUB_RC_PLAN="3")
        self.assertEqual(rc, 1)
        self.assertIn("the plan failed", out)
        self.assertNotIn("What to run", out)
        self.assertFalse(stage_calls(calls, "answers"))

    def test_the_local_word_does_nothing_in_the_api_part(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("api\nANSWERS-LOCAL\n")
        self.assertIn("Nothing was started and nothing was spent.", out)
        self.assertFalse(stage_calls(calls, "answers"))


class LocalPartTests(Case):
    def test_it_stops_without_the_rig_before_anything_else(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("local\nANSWERS-LOCAL\n\n")
        self.assertEqual(rc, 1)
        self.assertIn("the local Oracle is not running", out)
        self.assertFalse(stage_calls(calls, "answers"))

    def test_it_makes_every_local_check_and_runs_the_local_cells_with_the_check_on_all_thirteen(self):
        s = self.scratch()
        rc, out, calls = s.run("local\nANSWERS-LOCAL\n\n")
        self.assertEqual(rc, 0, out)
        self.assertTrue([c for c in calls if c.startswith("NEONCTL")])
        self.assertTrue([c for c in calls if "psycopg2" in c])
        self.assertTrue([c for c in calls if "create_connection" in c or "socket" in c])
        local = ",".join(parse_cells("LOCAL_CELLS"))
        for stage in ("plan", "preflight", "references", "answers"):
            self.assertIn("--cells %s" % local, stage_calls(calls, stage)[0], stage)
        self.assertNotIn("--cells", stage_calls(calls, "check")[0])              # the default: the 13 cells of run 1
        self.assertIn("Part local is done", out)

    def test_a_port_that_is_not_reachable_stops_it_before_the_word(self):
        s = self.scratch()
        bad = s.bin / "python"
        bad.write_text(STUB_PY.replace('if [ "$1" = "-c" ]', 'if [ "$1" = "-I" ] && [ "$2" = "-c" ] && [[ "$*" == *create_connection* ]]; then exit 1; fi\nif [ "$1" = "-c" ]'), encoding="utf-8")
        rc, out, calls = s.run("local\nANSWERS-LOCAL\n")
        self.assertEqual(rc, 1)
        self.assertIn("does not reach the dev database on port 5432", out)
        self.assertFalse(stage_calls(calls, "answers"))

    def test_an_address_neonctl_does_not_give_stops_it(self):
        s = self.scratch()
        rc, out, calls = s.run("local\nANSWERS-LOCAL\n", STUB_NEON_EMPTY="1")
        self.assertEqual(rc, 1)
        self.assertIn("neonctl did not give the graph store's address", out)
        self.assertFalse(stage_calls(calls, "answers"))

    def test_an_env_file_without_a_database_address_stops_it(self):
        s = self.scratch()
        rc, out, calls = s.run("local\nANSWERS-LOCAL\n", STUB_ENVDEV_EMPTY="1")
        self.assertEqual(rc, 1)
        self.assertIn(".env.dev has no DATABASE_URL", out)
        self.assertFalse(stage_calls(calls, "answers"))

    def test_the_api_word_does_nothing_in_the_local_part(self):
        s = self.scratch()
        rc, out, calls = s.run("local\nANSWERS-API\n")
        self.assertIn("Nothing was started and nothing was spent.", out)
        self.assertFalse(stage_calls(calls, "answers"))


class AllPartTests(Case):
    def test_answers_runs_the_four_stages_without_cells_and_stops_before_the_judge(self):
        s = self.scratch()
        rc, out, calls = s.run("all\nANSWERS\n\n")
        self.assertEqual(rc, 0, out)
        self.assertFalse(stage_calls(calls, "all"))
        for stage in ("preflight", "references", "answers", "check"):
            self.assertNotIn("--cells", stage_calls(calls, stage)[0], stage)
        self.assertIn("The judge has NOT run", out)

    def test_the_word_all_starts_the_whole_run_stage_once(self):
        s = self.scratch()
        rc, out, calls = s.run("all\nALL\n\n")
        self.assertEqual(len(stage_calls(calls, "all")), 1)
        self.assertFalse(stage_calls(calls, "answers"))

    def test_the_part_can_come_from_the_environment(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("ANSWERS-API\n\n", PART="api")
        self.assertEqual(rc, 0, out)
        self.assertTrue(stage_calls(calls, "answers"))


class NothingSpentWithoutTheWordTests(Case):
    def test_each_wrong_word_and_an_empty_word_stop_before_any_stage(self):
        for part, word in (("api", ""), ("api", "answers-api"), ("api", "ANSWERS"), ("api", "ALL"), ("local", "ANSWERS"), ("all", "ANSWERS-API"), ("all", "yes")):
            s = self.scratch()
            rc, out, calls = s.run("%s\n%s\n" % (part, word))
            self.assertIn("Nothing was started and nothing was spent.", out, (part, word))
            for stage in ("preflight", "references", "answers", "check", "all"):
                self.assertFalse(stage_calls(calls, stage), (part, word, stage))

    def test_an_unknown_part_stops_at_once(self):
        s = self.scratch()
        rc, out, calls = s.run("everything\n")
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [])

    def test_the_plan_never_spends_and_the_free_terms_steps_come_before_it(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("api\nno\n")
        order = [c for c in calls if "merge-terms" in c or "condenser freeze" in c or "benchmark.full_run plan" in c]
        self.assertEqual([("merge-terms" in c, "condenser freeze" in c, "full_run plan" in c) for c in order], [(True, False, False), (False, True, False), (False, False, True)])


class TermsTests(Case):
    def test_the_merge_gets_both_folders_in_order_and_writes_its_record_into_the_run_folder(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("api\nno\n")
        merge = [c for c in calls if "merge-terms" in c][0]
        self.assertLess(merge.index("condensed_terms_draft3_21dec"), merge.index("newterms"))
        self.assertIn("--record data/benchmark/runs/rt/condenser_merge.json", merge)
        freeze = [c for c in calls if "condenser freeze" in c][0]
        self.assertIn("--from data/benchmark/runs/rt/condenser_source", freeze)
        self.assertIn(" --allow-mixed", freeze)                              # the merged folder holds the terms of two drafts
        self.assertEqual([c for c in calls if "--allow-mixed" in c], [freeze])      # and no other step gets the flag

    def test_a_question_without_usable_terms_stops_the_launcher_before_the_plan(self):
        s = self.scratch(with_run_env=False)
        rc, out, calls = s.run("api\nANSWERS-API\n", STUB_RC_TERMS="2")
        self.assertEqual(rc, 1)
        self.assertIn("not every question has usable keyword terms", out)
        self.assertFalse([c for c in calls if "benchmark.full_run" in c])

    def test_the_question_file_can_be_named_in_the_environment_and_every_stage_gets_it(self):
        s = self.scratch(with_run_env=False)
        other = s.root / "other_questions.jsonl"
        other.write_text('{"id": "sq-2", "text": "synthetic two"}\n', encoding="utf-8")
        rc, out, calls = s.run("api\nANSWERS-API\n\n", QUESTIONS=str(other))
        self.assertEqual(rc, 0, out)
        for stage in ("plan", "preflight", "references", "answers", "check"):
            self.assertIn("--questions %s" % other, stage_calls(calls, stage)[0], stage)


class PublicTextTests(unittest.TestCase):
    def test_the_launcher_names_no_question_id_and_holds_no_secret_pattern(self):
        text = LAUNCHER.read_text(encoding="utf-8")
        self.assertIsNone(re.search("in" + "v-\\d", text))
        self.assertIsNone(re.search(r"postgres(ql)?://[^\s:@/]+:[^\s@]{6,}@", text))
        self.assertTrue(os.access(LAUNCHER, os.X_OK))


if __name__ == "__main__":
    unittest.main()
