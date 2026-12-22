"""Whose `.kit/` counts: the main checkout's, never the branch's own."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import no_ssh  # noqa: E402, F401 - the guard
import gate_core as core  # noqa: E402

NAME = "known-reds.json"


class WhoseData(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.main, self.lane = Path(tmp.name).resolve() / "main", Path(tmp.name).resolve() / "lane"
        self.main.mkdir()
        self.git(self.main, "init", "-q", "-b", "main")
        self.commit(self.main, "committed on main")
        self.git(self.main, "worktree", "add", "-q", "-b", "lane", str(self.lane))
        self.commit(self.lane, "the lane's own")
        self.addCleanup(setattr, core, "HERE", core.HERE)
        core.HERE = self.lane  # the worst case: the gate code itself runs from the lane

    def git(self, tree, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=tree, check=True, capture_output=True)

    def commit(self, tree, text):
        (tree / ".kit").mkdir(exist_ok=True)
        (tree / ".kit" / NAME).write_text(text, encoding="utf-8")
        self.git(tree, "add", "-A")
        self.git(tree, "commit", "-q", "-m", text)

    def test_the_main_checkouts_counts(self):
        mine = self.main / ".kit" / NAME
        for name, change, want in (
                ("the committed file", lambda: None, "committed on main"),
                ("edited there, not committed", lambda: mine.write_text("edited", encoding="utf-8"), "edited"),
                ("gone there: none, not the lane's", mine.unlink, ""),
                ("no tree on main: main's commit", lambda: self.git(self.main, "checkout", "-q", "--detach"), "committed on main")):
            with self.subTest(name):
                change()
                self.assertEqual(core.data(NAME), want)

    def test_no_ci_json_is_refused_with_its_fix(self):
        with self.assertRaises(SystemExit) as refused:
            core.load(None)
        self.assertEqual(refused.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
