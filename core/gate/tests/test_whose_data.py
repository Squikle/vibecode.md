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

    def test_a_ci_json_that_mains_checkout_lacks(self):
        """Never there: a new project. Hidden by a sparse checkout: read all the same. Gone: refused."""
        self.assertEqual(core.load(None)["parts"], [])
        path = self.main / ".kit" / "ci.json"
        path.write_text('{"parts": [], "ship": {"deploy": "x"}}', encoding="utf-8")
        self.git(self.main, "add", "-A")
        self.git(self.main, "commit", "-q", "-m", "ci.json")
        self.git(self.main, "sparse-checkout", "set", "docs")
        self.assertFalse(path.exists())
        self.assertEqual(core.load(None)["ship"], {"deploy": "x"})
        self.git(self.main, "sparse-checkout", "disable")
        path.unlink()
        for text in (None, "", "[]", '{"parts"'):  # a good one is committed
            with self.subTest(text=text):
                if text is not None:
                    path.write_text(text, encoding="utf-8")
                with self.assertRaises(SystemExit) as refused:
                    core.load(None)
                self.assertEqual(refused.exception.code, 2)
        for text in ("", "[]", '"x"', '{"parts"'):  # that is what `main` holds: none
            with self.subTest(committed=text):
                path.write_text(text, encoding="utf-8")
                self.git(self.main, "commit", "-q", "-a", "-m", "no object")
                self.assertEqual(core.load(None)["parts"], [])


if __name__ == "__main__":
    unittest.main()
