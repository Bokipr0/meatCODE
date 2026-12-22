# Last updated: 2026-12-22 15:27 UTC · Claude (Sonnet 5.5, advisory 2) · test: a .command file goes into the zip with the execute bit · earlier 2026-12-21 22:45 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: guard that the package list names every module and every test file
"""Run:  /usr/local/bin/python3 benchmark/tests/test_build_package.py   (from anywhere)

build_package.py lists its files BY HAND. On 21 Dec three modules (calibration, deepinfra_adapter, graph_local) and their tests were missing from the list, so the
packaged score_run and run_pilot could not import them. These tests make a forgotten file fail here instead of in the package."""
import io
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import build_package

ROOT = Path(__file__).resolve().parents[2]


def listed():
    return {row[1] for row in build_package.FILES}


class PackageListTests(unittest.TestCase):
    def test_every_module_of_benchmark_is_in_the_package_list(self):
        missing = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "benchmark").glob("*.py") if str(p.relative_to(ROOT)) not in listed())
        self.assertEqual(missing, [], "add these modules to FILES in build_package.py")

    def test_every_test_file_is_in_the_package_list(self):
        missing = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "benchmark" / "tests").glob("test_*.py") if str(p.relative_to(ROOT)) not in listed())
        self.assertEqual(missing, [], "add these test files to FILES in build_package.py")

    def test_no_row_is_listed_twice_and_every_public_row_has_a_file(self):
        paths = [row[1] for row in build_package.FILES]
        self.assertEqual(sorted(p for p in set(paths) if paths.count(p) > 1), [])
        absent = sorted(row[1] for row in build_package.FILES if not row[3] and not (ROOT / row[1]).exists())
        self.assertEqual(absent, [], "a public row points at a file that does not exist")


class ZipModeTests(unittest.TestCase):
    def test_a_command_launcher_is_stored_with_the_execute_bit_and_other_files_without(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            build_package._add(zf, "P/04_runner_scaffold/benchmark/tools/run_mock.command", "#!/bin/bash\n")
            build_package._add(zf, "P/00_START_HERE.md", "x")
        with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as zf:
            modes = {i.filename: (i.external_attr >> 16) & 0o777 for i in zf.infolist()}
        self.assertEqual(modes["P/04_runner_scaffold/benchmark/tools/run_mock.command"], 0o755)
        self.assertEqual(modes["P/00_START_HERE.md"], 0o644)


if __name__ == "__main__":
    unittest.main()
