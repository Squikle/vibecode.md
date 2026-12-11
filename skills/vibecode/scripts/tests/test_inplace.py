"""The team tests run in the kit's template tree as in a deployed project: each finds its tools through
`kit_tree.WORK` (always's tools beside team's), never its own folder's parent, which in the kit lacks them.
`kit_tree` also sweeps the temp copies a killed run left.
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parents[2] / "templates" / "team" / "tools" / "work" / "tests"
sys.path.insert(0, str(TESTS))
import kit_tree  # noqa: E402

# An allowlist, not a list of climbs: a bare `__file__`/`__spec__`/`__loader__`/`__cached__` (the test's own location;
# `restart_oc.__file__` is another module's) may stand only in ALLOWED, which puts the test's own folder on `sys.path`.
# Any other line naming them fails, climb or not. Not seen: a route that names none bare (`sys.path[0]`,
# `inspect.getfile`, `sys.modules[__name__].__file__`).
BARE = re.compile(r"(?<![\w.])__(?:file|spec|loader|cached)__")
ALLOWED = "sys.path.insert(0, str(Path(__file__).resolve().parent))"


def own(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if BARE.search(line) and line.strip() != ALLOWED]


CLIMBS = ['Path(__file__).resolve().parents[1]', 'Path(__file__).resolve().parents[2] / "work"',
          'Path(__file__).resolve().parent.parent', 'Path(__file__).parents[1]', 'Path(__file__).parent.parent',
          'Path(__file__).absolute().parents[1]', 'pathlib.Path(__file__).resolve(strict=True).parents[1]',
          'Path(os.path.abspath(__file__)).parents[1]', 'os.path.dirname(os.path.dirname(__file__))',
          'os.path.dirname(os.path.dirname(os.path.abspath(__file__)))',
          # the 12 the kit-inplace-guard review found past a list of climbs
          'Path(__file__).resolve().parent\nWORK = HERE.parent', 'Path(__file__).resolve().parents\nWORK = P[1]',
          'dirname(dirname(abspath(__file__)))', 'p.dirname(p.dirname(__file__))',
          'Path(__file__).parent.resolve().parent', 'Path(__file__).parent / ".."',
          'Path(__file__).parent.joinpath("..")', 'os.path.join(os.path.dirname(__file__), os.pardir)',
          'Path(__file__ ).parents[1]', '(Path(__file__)\n        .resolve()\n        .parents[1])',
          'Path(__spec__.origin).parents[1]', 'up(__file__, 2)',
          # the location's other names (round 2's review)
          'Path(__loader__.path).parents[1]', 'Path(__cached__).parents[2]']
NEAR = ['sys.path.insert(0, str(Path(__file__).resolve().parents[1]))',  # ALLOWED's near misses: only its exact text
        'sys.path.insert(0, str(Path(__file__).parent.parent))', ALLOWED + '; WORK = Path(__file__).parents[1]']
STAYS = [ALLOWED, 'restart_oc.__file__', 'kit_tree.WORK / "flow.py"', 'kit_tree.WORK']


def unlink(link: Path) -> None:
    try:
        os.rmdir(link)  # a junction, or a folder symlink where folders and files link apart
    except OSError:
        os.unlink(link)


class InPlace(unittest.TestCase):
    def test_each_team_test_finds_its_tools_through_kit_tree(self):
        files = sorted(TESTS.glob("test_*.py"))
        self.assertGreater(len(files), 20)
        found = {f.name: own(f.read_text(encoding="utf-8")) for f in files}
        self.assertEqual({k: v for k, v in found.items() if v}, {},
                         "use `import kit_tree` and `kit_tree.WORK` for the tools folder")

    def test_the_guard_takes_only_the_one_own_folder_line(self):
        for line in CLIMBS:
            with self.subTest(climbs=line):
                self.assertTrue(own(f"WORK = {line}\n"))
        for line in NEAR:
            with self.subTest(near=line):
                self.assertTrue(own(f"    {line}\n"))
        for line in STAYS:
            with self.subTest(stays=line):
                self.assertEqual(own(f"    {line}\n"), [])

    def test_a_killed_runs_stale_copy_is_swept_and_nothing_else(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        temp, now = root / "temp", time.time()
        old, new = now - kit_tree.STALE_S - 60, now - 60
        cases = {  # path: (mtime, a folder, swept)
            temp / "kit-team-dead0001": (old, True, True),
            temp / "kit-team-live0001": (new, True, False),
            temp / "kit-team-file0001": (old, False, False),
            temp / "kit-team-inplace": (old, True, False),  # not `mkdtemp`'s shape: a batch id, maybe a worktree
            temp / "other-dead0001": (old, True, False),
            root / "elsewhere" / "kit-team-dead0001": (old, True, False),  # outside the temp folder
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
        self.assertEqual(gone, [temp / "kit-team-dead0001"])
        for path, (_, _, swept) in cases.items():
            with self.subTest(path.relative_to(root).as_posix()):
                self.assertEqual(path.exists(), not swept)

    def test_a_link_to_an_old_folder_is_neither_swept_nor_listed(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        temp, target, now = root / "temp", root / "target", time.time()
        temp.mkdir()
        (target / "tools").mkdir(parents=True)
        (target / "tools" / "keep.txt").write_text("x", encoding="utf-8")
        old = now - kit_tree.STALE_S - 60
        os.utime(target, (old, old))
        for kind in ("symlink", "junction"):
            with self.subTest(kind):
                link = temp / f"kit-team-{kind[:4]}0001"
                if kind == "symlink":
                    try:
                        os.symlink(target, link, target_is_directory=True)
                    except OSError as e:  # no right to make one here
                        self.skipTest(f"no symlink: {e}")
                else:
                    try:
                        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                                              capture_output=True).returncode == 0
                    except OSError:  # no `cmd` here
                        made = False
                    if not made:
                        self.skipTest("no junction here")
                self.addCleanup(unlink, link)
                with mock.patch.object(tempfile, "tempdir", str(temp)):
                    gone = kit_tree.sweep(now)
                self.assertEqual((gone, (target / "tools" / "keep.txt").is_file()), ([], True))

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
