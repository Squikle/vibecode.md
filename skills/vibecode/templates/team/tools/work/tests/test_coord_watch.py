"""coord-watch.py: each WATCH key from a planted `.work` and fake children, the ack that quiets a key until a time,
and `OK` when nothing is wrong. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("coord_watch", WORK / "coord-watch.py")
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)

NOW = time.mktime((2026, 1, 2, 12, 0, 0, 0, 0, -1))
MS = lambda minutes_ago: (NOW - minutes_ago * 60) * 1000


class Watch(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()) / ".work"
        (self.work / "watch").mkdir(parents=True)
        (self.work / "ci").mkdir()
        self.addCleanup(shutil.rmtree, self.work.parent, True)

    def keys(self, **kw):
        return [p[6:p.index("]")] for p in watch.problems(self.work, "ses_parent", NOW, **kw)]

    def test_nothing_wrong_is_no_line(self):
        self.assertEqual(self.keys(kids=[("ses_aaaaaaaa", "lane", MS(5), True, None)]), [])

    def test_each_child_problem_has_its_key(self):
        (self.work / "watch" / "expect.json").write_text(json.dumps({
            "ses_owes0001": "READY FOR REVIEW", "ses_later001": "the verdict @2026-01-02T13:00",
            "ses_gated001": "READY FOR REVIEW"}), encoding="utf-8")
        run = self.work / "ci" / "abcdef12"
        run.mkdir()
        (run / "gate.pid").write_text(f"pid {os.getpid()}\nsession ses_gated001\n", encoding="utf-8")
        kids = [("ses_quiet001", "lane a", MS(80), True, None),
                ("ses_stop0001", "lane b", MS(10), False, "error"),
                ("ses_owes0001", "lane c", MS(40), False, "succeeded"),
                ("ses_later001", "lane d", MS(40), False, "succeeded"),
                ("ses_gated001", "lane e", MS(40), False, "succeeded")]
        self.assertEqual(self.keys(kids=kids), ["quiet-quiet001", "stopped-stop0001", "owes-owes0001"])
        self.assertEqual(self.keys(kids=None), ["db"])

    def test_verdict_parked_unshipped_and_worktrees(self):
        v = self.work / "ci" / "0123abcd.json"
        v.write_text(json.dumps({"verdict": "RED", "parts": [{"name": "unit", "failed": 2}]}), encoding="utf-8")
        os.utime(v, (NOW - 60, NOW - 60))
        (self.work / "watch" / "parked.json").write_text(json.dumps([
            {"item": "Flaky Login", "why": "upstream", "due": "2026-01-02T09:00"},
            {"item": "later", "why": "x", "due": "2026-01-03T09:00"}]), encoding="utf-8")
        trees = self.work.parent / ".git" / "worktrees"
        for n in range(watch.TREES_MAX):
            (trees / f"t{n}").mkdir(parents=True)
        got = watch.problems(self.work, None, NOW, ahead=(3, NOW - 7 * 3600))
        self.assertEqual([p[6:p.index("]")] for p in got],
                         ["verdict-0123abcd", "parked-flaky-login", "unshipped", "worktrees"])
        self.assertIn("unit 2", got[0])

    def test_the_main_tree_s_stray_change_shows_and_quiets(self):
        """`tree_watch.py`'s line comes through `problems`, so an ack quiets it as any other key."""
        repo = self.work.parent
        run = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                        check=True, capture_output=True)
        run("init", "-q", "-b", "main")
        (repo / ".gitignore").write_text(".work/\n", encoding="utf-8")
        run("add", "-A")
        run("commit", "-q", "-m", "base")
        (repo / "stray.md").write_text("a lane's relative-path write\n", encoding="utf-8")
        os.utime(repo / "stray.md", (NOW - 30 * 60,) * 2)
        self.assertEqual(self.keys(kids=[]), ["main-dirty"])
        watch.put_ack(self.work, "main-dirty", "2026-01-02T12:30")
        self.assertEqual(self.keys(kids=[]), [])

    def test_an_ack_quiets_a_key_until_its_time(self):
        kids = [("ses_quiet001", "lane a", MS(80), True, None)]
        watch.put_ack(self.work, "quiet-quiet001", "2026-01-02T12:30", "a long build")
        self.assertEqual(self.keys(kids=kids), [])
        watch.put_ack(self.work, "quiet-quiet001", "2026-01-02T11:30")
        self.assertEqual(self.keys(kids=kids), ["quiet-quiet001"])
        watch.put_ack(self.work, "quiet-quiet001", None)
        self.assertEqual(watch.load_ack(self.work), {})

    def test_ack_times(self):
        for text, want in (("+90m", "2026-01-02T13:30"), ("+1d", "2026-01-03T12:00"), ("13:00", "2026-01-02T13:00"),
                           ("11:00", "2026-01-03T11:00"), ("2026-02-01 08:00", "2026-02-01T08:00")):
            with self.subTest(text=text):
                self.assertEqual(watch.parse_until(text, NOW), want)
        with self.assertRaises(ValueError):
            watch.parse_until("soon", NOW)


if __name__ == "__main__":
    unittest.main()
