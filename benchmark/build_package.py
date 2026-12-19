# Last updated: 2026-12-19 19:00 UTC · Claude (Sonnet 5.5, advisory 2) · package lists the 19 Dec scheme PDFs and the type-tags workbook v0.1 · earlier: 2026-12-19 19:00 UTC · Claude (Fable 5.2) for Lior · paths follow the move of the originals into benchmark/; the package is now a snapshot of the folder
"""Build the benchmark package: one zip holding every file of the Oracle benchmark, with 00_START_HERE.md on top.

    python3 -m benchmark.build_package            # from the meatCODE folder

The package is a COPY. The files it lists as "canonical" are the ones to edit; run this again after any change so the
package agrees with them. It contains private material (question texts, names, the working parameter sheet), so it is
written only to git-ignored `benchmark/private/package/` and to ~/Downloads. Never commit it and never upload it.
"""
import datetime
import hashlib
import os
import re
import sys
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.expanduser("~")
DOWNLOADS = os.path.join(HOME, "Downloads")
NAME = "MeatCODE_Benchmark_Package"
import glob
_MEMORY = glob.glob(os.path.join(HOME, "Library/Application Support/orca/claude-profiles/*/home/projects/*/memory/"
                                       "meatcode-benchmark-ab-project.md"))
MEMORY_FILE = _MEMORY[0] if _MEMORY else os.path.join(HOME, "meatcode-benchmark-ab-project.md")

# (folder in the package, canonical path, role, private?)   repo paths are relative to the meatCODE folder
FILES = [
    ("01_instructions", "benchmark/private/briefs/BENCHMARK_DEV_BRIEF.md",
     "THE instructions: decisions D1-D27, run design 6C, pipeline plan 6D, open items (section 13)", False),
    ("01_instructions", "benchmark/private/briefs/AB_TEST_DEV_BRIEF.md",
     "Design of the later blind tester A/B; refers to the benchmark brief", False),
    ("02_parameters", "benchmark/private/parameters/BENCHMARK_PARAMETERS_DRAFT.xlsx",
     "Parameter workbook, repo copy: 40 candidates, six recipes, Scoring method tab, Recipe debug (19 Dec) tab", False),
    ("02_parameters", "benchmark/private/parameters/BENCHMARK_PARAMETERS_DRAFT_with_calculation.xlsx",
     "Lior's working copy of the workbook (source of the repo copy; the Include? marks live in the Google Sheet)", True),
    ("02_parameters", "benchmark/private/parameters/benchmark_type_tags_and_weights_DRAFT.xlsx",
     "Question type tags and draft weights v0.1 (19 Dec, regenerated; applies D24 and D27); holds question texts", True),
    ("03_scheme_for_readers", "benchmark/private/scheme/BM doc (19 Dec).pdf",
     "2 pages, version of 19 Dec (40 parameters, D24 to D27): first-run pipeline route and the parameter matrix", True),
    ("03_scheme_for_readers", "benchmark/private/scheme/BM dev doc (19 Dec).pdf",
     "3 pages, version of 19 Dec: pipeline cards; two tests, question types, weights v0.1; judge and open items", True),
    ("04_runner_scaffold", "benchmark/README.md",
     "Runner design, D23 search settings, vendor control table, what the 5-answer pilot must verify", False),
    ("04_runner_scaffold", "benchmark/__init__.py", "Package marker", False),
    ("04_runner_scaffold", "benchmark/answer_record.py", "One record per answer, same shape for every vendor", False),
    ("04_runner_scaffold", "benchmark/anthropic_adapter.py", "Sonnet 5.5 / Opus 5.5 with Anthropic web search", False),
    ("04_runner_scaffold", "benchmark/tracing.py", "JSONL sink and Langfuse tracer (integration, 6B)", False),
    ("04_runner_scaffold", "benchmark/leak_check.py", "Flags returned URLs that point at our own repo or site", False),
    ("04_runner_scaffold", "benchmark/fakes.py", "Fake client for tests and dry runs", False),
    ("04_runner_scaffold", "benchmark/run_pilot.py", "Pilot runner; dry run by default", False),
    ("04_runner_scaffold", "benchmark/build_package.py", "Builds this package", False),
    ("04_runner_scaffold", "benchmark/START_HERE.md", "Map of the benchmark folder and the rules for agents", False),
    ("04_runner_scaffold", "benchmark/tools/autocommit.py", "Commits the public part of the folder to GitHub dev", False),
    ("04_runner_scaffold", "benchmark/tests/test_benchmark_scaffold.py", "Tests of the scaffold, no network", False),
    ("05_oracle_integration_D26", "server/oracle_answer_settings.py",
     "Env switches ORACLE_ANSWER_MODEL / _MAX_TOKENS / _TIMEOUT / _EFFORT for both Oracles (queued, not published)", False),
    ("05_oracle_integration_D26", "tests/test_oracle_answer_settings.py", "Tests of the switches", False),
    ("06_questions_PRIVATE", "benchmark/private/questions/MeatCODE Oracle Benchmark - User Question Inventory.xlsx",
     "Daniel's question inventory (export of 12 Dec). PRIVATE: question texts and asker names", True),
    ("07_blind_ab_test", "platform_docs/ORACLE_AB_TEST.md", "The blind A/B round as built and verified on staging", False),
    ("07_blind_ab_test", "analysis/ab_test_agent/README.md", "Scripted agents that test the A/B round on staging", False),
    ("08_background", "benchmark/docs/research/Scientific benchmarks for MeatCODE.md", "Research report of 3 Nov on published benchmarks", False),
    ("08_background", "benchmark/docs/research/notes/text_retrieval_reasoning.md", "Research note", False),
    ("08_background", "benchmark/docs/research/notes/graph_food_science.md", "Research note", False),
    ("08_background", "benchmark/docs/research/notes/multimodal_numbers_sensory.md", "Research note", False),
    ("08_background", "benchmark/docs/research/notes/evidence.csv", "Sources of the research report", False),
    ("09_superseded_history", "analysis/rag_eval/benchmark.py",
     "OLDER retrieval evaluation (Oct). Not the Dec benchmark; kept so nobody mistakes it for the runner", False),
    ("09_superseded_history", "benchmark/private/history/2026-10-18-pilot/questions.json",
     "OLDER pilot questions of 18 Oct. Not the Dec question set", True),
    ("09_superseded_history", "benchmark/private/history/MCP_PILOT_BENCHMARK_2026-11-16.md",
     "MCP pilot comparison of 16 Nov. D1 dropped the MCP route", False),
    ("10_state_and_memory", MEMORY_FILE,
     "Claude memory of this work: decisions by date, what is built, what is queued. PRIVATE (names)", True),
]

LOG_FILES = [("AGENT_UPDATE_LOG.md", "AGENT_UPDATE_LOG_benchmark_entries.md"),
             ("PROJECT_STATE.md", "PROJECT_STATE_benchmark_entries.md")]
LOG_WORDS = re.compile(r"benchmark|BM doc|judge|ORACLE_ANSWER_|oracle_answer_settings|Langfuse", re.I)


def _abs(path):
    return path if os.path.isabs(path) else os.path.join(REPO, path)


def _shown(path):
    return path.replace(HOME, "~") if os.path.isabs(path) else path


def _log_entries(path):
    """The dated entries (## 20..) of a log that mention the benchmark, newest first as in the file."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    parts = re.split(r"(?m)^(?=## 20\d\d-)", text)
    return [p.rstrip() + "\n" for p in parts if p.startswith("## 20") and LOG_WORDS.search(p)]


def _queue_lines():
    """The lines still waiting in the publish queue (not the done list)."""
    path = os.path.join(REPO, "Release Center", "kg-queue.txt")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [l.rstrip() for l in fh if l.strip() and not l.startswith("#")]


def build(stamp=None):
    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = stamp or now.strftime("%Y-%m-%d %H:%M UTC")
    rows, members, missing = [], [], []
    for folder, path, role, private in FILES:
        full = _abs(path)
        if not os.path.exists(full):
            missing.append(_shown(path))
            continue
        with open(full, "rb") as fh:
            data = fh.read()
        arc = "%s/%s" % (folder, os.path.basename(full))
        changed = datetime.datetime.fromtimestamp(os.path.getmtime(full)).strftime("%d %b %H:%M")
        rows.append((arc, _shown(path), role, "yes" if private else "", changed, hashlib.sha256(data).hexdigest()[:12]))
        members.append((arc, data))
    for src, out in LOG_FILES:
        full = os.path.join(REPO, src)
        if not os.path.exists(full):
            missing.append(src)
            continue
        entries = _log_entries(full)
        text = ("# Entries of `%s` that mention the benchmark (%d), copied %s\n\nThe full file is in the repo; "
                "this is an extract, newest first.\n\n" % (src, len(entries), stamp)) + "\n".join(entries)
        arc = "10_state_and_memory/" + out
        rows.append((arc, src + " (extract)", "State and audit trail, benchmark entries only", "",
                     datetime.datetime.fromtimestamp(os.path.getmtime(full)).strftime("%d %b %H:%M"),
                     hashlib.sha256(text.encode()).hexdigest()[:12]))
        members.append((arc, text.encode("utf-8")))
    queue = _queue_lines()
    start = _template().format(stamp=stamp,
                              table="\n".join("| `%s` | `%s` | %s | %s | %s | `%s` |" % r for r in rows),
                              missing=("\n".join("- `%s`" % m for m in missing) or "- none"),
                              queue=("\n".join("- `%s`" % q for q in queue) or "- nothing waiting"))
    targets = [os.path.join(REPO, "benchmark", "private", "package", NAME + ".zip"),
               os.path.join(DOWNLOADS, NAME + ".zip")]
    for target in targets:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(NAME + "/00_START_HERE.md", start)
            for arc, data in members:
                zf.writestr(NAME + "/" + arc, data)
    with open(os.path.join(REPO, "benchmark", "private", "package", "00_START_HERE.md"), "w", encoding="utf-8") as fh:
        fh.write(start)
    return targets, len(members) + 1, missing


# The text of the package's start file summarises the private brief, so it lives in private/ and is not in this file.
TEMPLATE = os.path.join(REPO, "benchmark", "private", "package", "START_HERE_TEMPLATE.md")


def _template():
    with open(TEMPLATE, encoding="utf-8") as fh:
        return fh.read()


if __name__ == "__main__":
    targets, count, missing = build()
    for t in targets:
        print("wrote %s (%d files, %.0f KB)" % (t, count, os.path.getsize(t) / 1024))
    if missing:
        print("NOT FOUND: " + ", ".join(missing))
        sys.exit(1)
