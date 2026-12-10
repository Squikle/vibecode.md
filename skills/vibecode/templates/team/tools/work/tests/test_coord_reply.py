"""reply.py on a scratch repository: a child's reply as one JSON line, or the one line the coordinator pastes back
as its single correction turn (Hermes Agent delegation's `output_schema`).
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "reply.py"

GOOD = [
    ("builder", "READY FOR REVIEW 7 base={b} head={h}\n- x\nGATE GREEN", {"kind": "review", "id": "7"}),
    ("builder", "**READY FOR REVIEW 7** base=`{b}` head=`{h}` and notes", {"kind": "review", "id": "7"}),
    ("builder", "DONE 7 head={h}\nGATE GREEN 12 passed", {"kind": "done", "head": "{h}"}),
    ("builder", "ALREADY BUILT 7 by {h}", {"kind": "built", "by": "{h}"}),
    ("builder", "PAUSED 7 {h} step 3 of the plan", {"kind": "paused", "sha": "{h}", "where": "step 3 of the plan"}),
    ("reviewer", "Verdict: GREEN WITH NOTES\n2 minors fixed\nREADY TO MERGE 7 head={h}", {"kind": "merge", "head": "{h}"}),
    ("reviewer", "Verdict: CHANGES NEEDED, 1 major\n1. the check never runs", {"kind": "changes"}),
    ("builder", "\u2705 READY FOR REVIEW 7 base={b} head={h}\n- Brief: ok\nNext: run z", {"kind": "review", "brief": "ok"}),
    ("builder", "READY FOR REVIEW 7 base={b} head={h}\n- Brief: limited by \"x\" (did y instead)\nNext: run z",
     {"kind": "review", "brief": 'limited by "x"'}),
    ("builder", "ALREADY BUILT 7 by {h}\nBrief: ok", {"kind": "built", "brief": "ok", "by": "{h}"}),
]
WARNED = [  # off the brief, but no reason to answer again
    ("builder", "READY FOR REVIEW 7 base={b} head={h}\n" + "x\n" * 9, "10 lines, the brief allows 8", None),
    ("builder", "READY FOR REVIEW 7 base={b} head={h}\nBrief: ok", "no git repository", "not a repo"),
    ("builder", "READY FOR REVIEW 7 base={b} head={h}\nall done", "no `Brief: ok`", None),  # no Brief line
    ("builder", "DONE 7 head={h}", "no `Brief: ok`", None),
]
BAD = [
    ("builder", "READY FOR REVIEW 7 base={b}", "head="),                       # no head
    ("builder", "READY FOR REVIEW 7 base={b} head=deadbeef", "deadbeef is not a commit"),
    ("builder", "READY FOR REVIEW 6 base={b} head={h}", "id 6, not 7"),
    ("builder", "Done! READY FOR REVIEW 7 base={b} head={h}", "first line"),    # prose first
    ("builder", "READY FOR REVIEW 7 base={h} head={b}", "not an ancestor"),
    ("builder", "READY TO MERGE 7 head={h}", "first line"),                    # a builder never merges
    ("reviewer", "Verdict: GREEN\nlooks fine", "READY TO MERGE"),
    ("reviewer", "Verdict: GREEN, no CHANGES NEEDED\nREADY TO MERGE 7 {h}", "READY TO MERGE"),  # verdict line only
]


class Reply(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.root = Path(cls.tmp)
        shas = []
        cls.git("init", "-q")
        for n in ("a", "b"):
            (cls.root / n).write_text(n, encoding="utf-8")
            cls.git("add", "-A")
            cls.git("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "commit", "-qm", n)
            shas.append(cls.git("rev-parse", "HEAD"))
        cls.b, cls.h = shas

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def git(cls, *args):
        return subprocess.run(["git", "-C", str(cls.root), *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def check(self, role, text, *extra, repo=None):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), "check", role, "--repo", repo or str(self.root),
                               *extra, "-"], input=text, capture_output=True, text=True, encoding="utf-8", timeout=60)
        return done.returncode, done.stdout.strip()

    def test_a_good_reply_is_one_json_line(self):
        for role, text, want in GOOD:
            with self.subTest(text=text):
                rc, out = self.check(role, text.format(b=self.b, h=self.h), "--id", "7")
                self.assertEqual(rc, 0, out)
                got = json.loads(out)
                self.assertEqual({k: got.get(k) for k in want}, {k: v.format(b=self.b, h=self.h) for k, v in want.items()})

    def test_what_the_brief_does_not_forbid_only_warns(self):
        for role, text, said, elsewhere in WARNED:
            with self.subTest(text=text), tempfile.TemporaryDirectory() as bare:
                rc, out = self.check(role, text.format(b=self.b, h=self.h), "--id", "7", repo=bare if elsewhere else None)
                self.assertEqual(rc, 0, out)
                self.assertTrue(any(said in w for w in json.loads(out)["warn"]), out)

    def test_a_bad_reply_is_one_line_to_paste_back(self):
        for role, text, said in BAD:
            with self.subTest(text=text):
                rc, out = self.check(role, text.format(b=self.b, h=self.h), "--id", "7")
                self.assertEqual(rc, 1, out)
                self.assertTrue(out.startswith("REPLY REFUSED: ") and "Answer again: " in out and "\n" not in out, out)
                self.assertIn(said, out)

    def test_a_row_answered_by_its_name_is_the_row(self):
        """`docs/BACKLOG.md` pairs the number with the name: a copy of the tool in a tree with its own BACKLOG."""
        with tempfile.TemporaryDirectory() as tree:
            (Path(tree) / "tools" / "work").mkdir(parents=True)
            (Path(tree) / "docs").mkdir()
            (Path(tree) / "docs" / "BACKLOG.md").write_text("| 7 | `feat-a` the row |\n", encoding="utf-8")
            tool = Path(tree) / "tools" / "work" / "reply.py"
            tool.write_bytes(TOOL.read_bytes())
            for said, rc in [("feat-a", 0), ("feat-b", 1)]:
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(tool), "check", "builder", "--repo",
                                       str(self.root), "--id", "7", "-"], capture_output=True, text=True,
                                      input=f"READY FOR REVIEW {said} base={self.b} head={self.h}\nBrief: ok",
                                      encoding="utf-8", timeout=60)
                self.assertEqual(done.returncode, rc, done.stdout)
                if rc == 0:
                    self.assertEqual(json.loads(done.stdout)["id"], "feat-a")

    def test_usage_and_an_unknown_role_exit_2(self):
        self.assertEqual(self.check("nobody", "READY TO MERGE 7 head=x")[0], 2)
        self.assertEqual(subprocess.run([sys.executable, "-I", str(TOOL)], capture_output=True, timeout=60).returncode, 2)


if __name__ == "__main__":
    unittest.main()
