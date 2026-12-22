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

import kit_tree

TOOL = kit_tree.WORK / "reply.py"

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
        (cls.root / "tools" / "ci").mkdir(parents=True)  # a project with the kit's gate; an outside one has none
        (cls.root / "tools" / "ci" / "gate.py").write_text("", encoding="utf-8")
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

    def test_a_ready_s_gate_line_and_counts_are_backed_by_its_logs(self):
        """A READY FOR REVIEW whose report quotes a GATE line no run log or gate record holds, or no count and no
        `no suite run`, is refused; a plain count no log holds only warns; no report only warns."""
        gate = "GATE abcdef12 GREEN 3m10s | unit 5/0"
        cases = [  # (report, {file under .work: its text}, refused with, warned with)
            (f"done\n{gate}\n", {}, "which no run log", None),
            (f"done\n{gate}\n", {"7/gate-abcdef12.log": f"x\n{gate} | api 2/0\n"}, None, None),
            ("done\nGATE abcdef12 GREEN 3m10s\n", {"ci/abcdef12.json": '{"verdict": "GREEN"}'}, None, None),
            ("done\nGATE abcdef12 GREEN 3m10s\n", {"ci/abcdef12.json": '{"verdict": "RED"}'}, "no gate record", None),
            ("done, all fine\n", {}, "quotes no test count", None),
            ("docs only: no suite run\n", {}, None, None),
            ("done\n12 passed\n", {}, None, "which no run log of the batch holds"),
            (None, {}, None, "the counts not checked"),
        ]
        work = self.root / ".work"
        for report, files, refused, warned in cases:
            with self.subTest(report=report, files=files):
                shutil.rmtree(work, ignore_errors=True)
                (work / "7").mkdir(parents=True)
                if report is not None:
                    (work / "7" / "report.md").write_text(report, encoding="utf-8")
                for rel, text in files.items():
                    (work / rel).parent.mkdir(parents=True, exist_ok=True)
                    (work / rel).write_text(text, encoding="utf-8")
                rc, out = self.check("builder", f"READY FOR REVIEW 7 base={self.b} head={self.h}\nBrief: ok", "--id", "7")
                self.assertEqual(rc, int(bool(refused)), out)
                if refused:
                    self.assertIn(refused, out)
                else:
                    warn = json.loads(out).get("warn", [])
                    self.assertTrue(any(warned in w for w in warn) if warned else not warn, out)
        shutil.rmtree(work, ignore_errors=True)

    def test_a_ready_in_an_outside_repository_needs_no_local_gate(self):
        """`--repo` an outside code repository (no `tools/ci/gate.py`: its checks run on its PR or MR): the shas are
        checked there, the report is this project's `.work/<id>/` (its main tree's, then the repository's), a quoted
        GATE line is still checked, and a missing report or count only warns."""
        with tempfile.TemporaryDirectory() as tree, tempfile.TemporaryDirectory() as other:
            tree, other = Path(tree), Path(other)
            shutil.copytree(TOOL.parent, tree / "tools" / "work", ignore=shutil.ignore_patterns("tests", "__pycache__"))
            subprocess.run(["git", "init", "-q", str(tree)], check=True, capture_output=True)
            subprocess.run(["git", "clone", "-q", str(self.root), str(other)], check=True, capture_output=True)
            shutil.rmtree(other / "tools", ignore_errors=True)  # its own CI, no kit gate
            gate = "GATE abcdef12 GREEN 3m10s | unit 5/0"
            cases = [  # (this project's report, refused with, warned with)
                (None, None, "outside repository"),
                ("done: the MR's pipeline passed\n", None, "its PR or MR checks"),
                ("done\n12 passed\n", None, "which no run log of the batch holds"),
                (f"done\n{gate}\n", "which no run log", None),
            ]
            for report, refused, warned in cases:
                with self.subTest(report=report):
                    shutil.rmtree(tree / ".work", ignore_errors=True)
                    (tree / ".work" / "7").mkdir(parents=True)
                    if report is not None:
                        (tree / ".work" / "7" / "report.md").write_text(report, encoding="utf-8")
                    done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(tree / "tools" / "work" / "reply.py"),
                                           "check", "builder", "--repo", str(other), "--id", "7", "-"],
                                          input=f"READY FOR REVIEW 7 base={self.b} head={self.h}\nBrief: ok",
                                          capture_output=True, text=True, encoding="utf-8", timeout=60)
                    self.assertEqual(done.returncode, int(bool(refused)), done.stdout + done.stderr)
                    if refused:
                        self.assertIn(refused, done.stdout)
                    else:
                        warn = json.loads(done.stdout).get("warn", [])
                        self.assertTrue(any(warned in w for w in warn), done.stdout)

    def test_usage_and_an_unknown_role_exit_2(self):
        self.assertEqual(self.check("nobody", "READY TO MERGE 7 head=x")[0], 2)
        self.assertEqual(subprocess.run([sys.executable, "-I", str(TOOL)], capture_output=True, timeout=60).returncode, 2)


if __name__ == "__main__":
    unittest.main()
