"""The team tests run in the kit's template tree as in a deployed project: each finds its tools through
`kit_tree.WORK` (always's tools beside team's), never its own folder's parent, which in the kit lacks them.
`kit_tree` also sweeps the temp copies a killed run left.
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parents[2] / "templates" / "team" / "tools" / "work" / "tests"
sys.path.insert(0, str(TESTS))
import kit_tree  # noqa: E402

# tools/work as the test's own folder's parent: any `__file__` climb, with or without `resolve()`/`absolute()`
OWN = re.compile(r"__file__\)+(?:\.(?:resolve|absolute)\([^)]*\))*\.(?:parents\[(?!0\])|parent\.parent)"
                 r"|dirname\(\s*(?:os\.path\.)?dirname\(\s*(?:os\.path\.(?:abspath|realpath)\(\s*)?__file__")
CLIMBS = ['Path(__file__).resolve().parents[1]', 'Path(__file__).resolve().parents[2] / "work"',
          'Path(__file__).resolve().parent.parent', 'Path(__file__).parents[1]', 'Path(__file__).parent.parent',
          'Path(__file__).absolute().parents[1]', 'pathlib.Path(__file__).resolve(strict=True).parents[1]',
          'Path(os.path.abspath(__file__)).parents[1]', 'os.path.dirname(os.path.dirname(__file__))',
          'os.path.dirname(os.path.dirname(os.path.abspath(__file__)))']
STAYS = ['Path(__file__).resolve().parent', 'Path(__file__).parent / "fixtures"', 'Path(__file__).resolve().parents[0]',
         'os.path.dirname(os.path.abspath(__file__))', 'kit_tree.WORK / "flow.py"']


class InPlace(unittest.TestCase):
    def test_each_team_test_finds_its_tools_through_kit_tree(self):
        files = sorted(TESTS.glob("test_*.py"))
        self.assertGreater(len(files), 20)
        own = [f.name for f in files if OWN.search(f.read_text(encoding="utf-8"))]
        self.assertEqual(own, [], "use `import kit_tree` and `kit_tree.WORK` for the tools folder")

    def test_the_guard_catches_each_climb_above_its_own_folder(self):
        for line in CLIMBS:
            with self.subTest(climbs=line):
                self.assertTrue(OWN.search(f"WORK = {line}\n"))
        for line in STAYS:
            with self.subTest(stays=line):
                self.assertIsNone(OWN.search(f"HERE = {line}\n"))

    def test_a_killed_runs_stale_copy_is_swept_and_nothing_else(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        temp, now = root / "temp", time.time()
        old, new = now - kit_tree.STALE_S - 60, now - 60
        cases = {  # path: (mtime, a folder, swept)
            temp / "kit-team-dead": (old, True, True),
            temp / "kit-team-live": (new, True, False),
            temp / "kit-team-file": (old, False, False),
            temp / "other-dead": (old, True, False),
            root / "elsewhere" / "kit-team-dead": (old, True, False),  # outside the temp folder
        }
        for path, (mtime, folder, _) in cases.items():
            if folder:
                (path / "tools").mkdir(parents=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x", encoding="utf-8")
            os.utime(path, (mtime, mtime))
        with mock.patch.object(tempfile, "tempdir", str(temp)):
            gone = kit_tree.sweep(now)
        self.assertEqual(gone, [temp / "kit-team-dead"])
        for path, (_, _, swept) in cases.items():
            with self.subTest(path.relative_to(root).as_posix()):
                self.assertEqual(path.exists(), not swept)

    def test_each_build_sweeps_before_it_makes_its_own_copy(self):
        calls = []

        def mkdtemp(**_):
            calls.append("mkdtemp")
            raise InterruptedError  # stops before the copy

        with mock.patch.object(kit_tree, "sweep", lambda: calls.append("sweep")), \
                mock.patch.object(tempfile, "mkdtemp", mkdtemp), self.assertRaises(InterruptedError):
            kit_tree.overlay()
        self.assertEqual(calls, ["sweep", "mkdtemp"])


if __name__ == "__main__":
    unittest.main()
