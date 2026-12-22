"""`tools/work/merge_gate.py`: a merge needs a counting gate on the exact head it merges. `refusal` is pure; `found_of`
reads `.work/ci`; the last class runs integrate.py on a scratch repo. `python3 -I -X utf8 -m unittest discover -s
tools/work/tests` (the last class needs git)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import merge_gate  # noqa: E402

HEAD, PARENT, BASE = "5470ad2bd" + "0" * 31, "21cdb9a1" + "1" * 32, "f4422e82" + "2" * 32
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def res(verdict="GREEN", mode="auto", sha=HEAD):
    return {"sha": sha, "at": 1, "verdict": verdict, "mode": mode}


class Refusal(unittest.TestCase):
    CASES = [
        ([(HEAD, res())], None),
        ([(HEAD, res("KNOWN-RED"))], None),
        ([(HEAD, res(mode="all"))], None),
        ([(HEAD, res(mode="only"))], "its gate is an --only run, which never counts"),
        ([(HEAD, res(mode="parts"))], "its gate is an --parts run, which never counts"),
        ([(HEAD, {"sha": HEAD, "verdict": "GREEN"})], "its gate has no mode, which never counts"),
        *[([(HEAD, res(v))], f"NO GATE ON HEAD 5470ad2b: its gate is {v}; gate the head")
          for v in ("NEW-RED", "WAITED", "BUSY", "ERROR")],
        ([(HEAD, res(sha=PARENT))], "its gate names 21cdb9a1, not the head"),
        ([(HEAD, "running")], "GATE NOT DONE: the gate of 5470ad2b is running: wait for it"),
        ([(HEAD, "unreadable: 5470ad2b.json (JSONDecodeError)")],
         "its result is unreadable: 5470ad2b.json (JSONDecodeError) (missing evidence never passes)"),
        # the reviewer's `git merge main` made the head; only the head before it had a GREEN
        ([(HEAD, None), (PARENT, res(sha=PARENT))],
         "NO GATE ON HEAD 5470ad2b: the last gate 21cdb9a1 (GREEN) is 1 commit behind; gate the head, then run again: "
         "python3 tools/ci/gate.py run 5470ad2b --base f4422e82; nothing merged"),
        ([(HEAD, None), ("a" * 40, None), (PARENT, res("NEW-RED", sha=PARENT))],
         "the last gate 21cdb9a1 (NEW-RED) is 2 commits behind"),
        ([(HEAD, None), (PARENT, None)], "NO GATE ON HEAD 5470ad2b: no gate at all; gate the head"),
    ]

    def test_refusal(self):
        for chain, said in self.CASES:
            with self.subTest(chain=chain):
                got = merge_gate.refusal(HEAD, chain, BASE)
                if said is None:
                    self.assertIsNone(got)
                else:
                    self.assertIn(said, got or "")

    def test_found_of(self):
        for files, head, want in [
            ({"5470ad2b.json": res()}, True, res()),
            ({"5470ad2b.only.json": res(mode="only")}, True, res(mode="only")),  # refused later as --only
            ({"5470ad2b.json": res("NEW-RED"), "5470ad2b.only.json": res(mode="only")}, True, res("NEW-RED")),
            ({"5470ad2b.only.json": res(mode="only")}, False, None),  # an older commit's --only is no gate
            ({"5470ad2b.json": "{not json"}, True, "unreadable: 5470ad2b.json (JSONDecodeError)"),
            ({}, True, None),
            (None, True, "unreadable: no folder"),
        ]:
            with self.subTest(files=files, head=head), tempfile.TemporaryDirectory() as tmp:
                ci = Path(tmp) / "ci"
                if files is not None:
                    ci.mkdir()
                    for name, body in files.items():
                        (ci / name).write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
                got = merge_gate.found_of(ci, HEAD, head)
                if isinstance(want, str):
                    self.assertTrue(str(got).startswith(want), got)
                else:
                    self.assertEqual(got, want)


class Check(unittest.TestCase):
    def test_check_reads_the_chain_and_base_against_the_main_it_is_given(self):
        for main in (None, "main"):  # integrate.py: its tree's HEAD; a check before the merge: main
            with self.subTest(main=main), tempfile.TemporaryDirectory() as ci:
                calls = []

                def git(*a, check=True):
                    calls.append(a)
                    return subprocess.CompletedProcess(a, 0, {"rev-list": HEAD, "merge-base": BASE}[a[0]] + "\n", "")
                Path(ci, "5470ad2b.json").write_text(json.dumps(res()), encoding="utf-8")
                self.assertIsNone(merge_gate.check(git, Path(ci), HEAD, *[main] * bool(main)))
                self.assertEqual([(c[0], c[-1]) for c in calls], [("rev-list", f"^{main or 'HEAD'}"), ("merge-base", HEAD)])
                self.assertEqual(calls[1][1], main or "HEAD")


class Integrate(unittest.TestCase):
    """integrate.py refuses an ungated head with nothing merged; `--ungated` merges and writes its why."""

    def test_ungated_head(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)

            def git(*a):
                return subprocess.run(["git", "-C", tmp, *a], capture_output=True, text=True, env=ENV, check=True).stdout

            git("init", "-q", "-b", "main")
            (root / "docs" / "specs").mkdir(parents=True)
            (root / ".gitignore").write_text(".work/\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "start")
            git("checkout", "-qb", "lane/x")
            (root / "docs" / "specs" / "x1.md").write_text("# x1\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "x1")
            git("checkout", "-q", "main")
            report = root / ".work" / "x1" / "report.md"
            report.parent.mkdir(parents=True)
            report.write_text("## x1\n\n| `x1` | built | ok |\n", encoding="utf-8")
            (root / ".work" / "ci").mkdir()
            run = [sys.executable, "-I", "-X", "utf8", str(HERE / "integrate.py"), "lane/x", "x1"]

            done = subprocess.run(run, cwd=tmp, capture_output=True, text=True, encoding="utf-8", env=ENV)
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn("NO GATE ON HEAD", done.stderr)
            self.assertEqual(len(git("log", "--oneline").splitlines()), 1)

            done = subprocess.run([*run, "--ungated", "the gate machine is down"], cwd=tmp, capture_output=True,
                                  text=True, encoding="utf-8", env=ENV)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("UNGATED: the gate machine is down", git("log", "-1", "--format=%B"))

    def test_a_resumed_merge_keeps_each_why(self):
        """A merge stopped on a conflict and run again keeps each why its first run wrote into MERGE_MSG."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            msg = Path(tmp) / "MERGE_MSG"
            msg.write_text("Merge lane/x\n\nUNGATED: down\n\nGATE LISTS: a flake listed\n", encoding="utf-8")
            out = {"MERGE_HEAD": HEAD, "MERGE_HEAD^{commit}": HEAD, "MERGE_MSG": str(msg)}
            git = lambda *a, check=True: subprocess.CompletedProcess(a, 0, out.get(a[-1], ""), "")
            for given, want in ((None, "\n\nUNGATED: down\n\nGATE LISTS: a flake listed"),
                                ("again", "\n\nUNGATED: again\n\nGATE LISTS: a flake listed")):
                with self.subTest(given=given):
                    self.assertEqual(merge_gate.head(git, "lane/x", given, {"GATE LISTS": None, "TEST SKIP ADDED": None}),
                                     (True, HEAD, want))


class MergeLog(unittest.TestCase):
    """merge-log.py carries the merge commit's `UNGATED: <why>` into its entry, right under From."""

    def test_ungated_bullet(self):
        for message, bullet in [("Merge x: it.\n\nUNGATED: the gate machine is down",
                                 "- **UNGATED:** the gate machine is down\n"), ("Merge x: it.", "")]:
            with self.subTest(message=message), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                f = Path(tmp) / "docs" / "MERGES.md"
                f.parent.mkdir()
                f.write_text("# Merges\n\n<!-- merge-log.py adds each new entry below this line, newest first -->\n",
                             encoding="utf-8")
                git = ["git", "-C", tmp]
                subprocess.run([*git, "init", "-q"], check=True, env=ENV)
                subprocess.run([*git, "add", "-A"], check=True, env=ENV)
                subprocess.run([*git, "commit", "-q", "-m", message], check=True, env=ENV)
                sha = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, env=ENV,
                                     check=True).stdout.strip()
                got = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HERE / "merge-log.py"), "--file", str(f),
                                      "--batch", "x", "--sha", sha, "--what", "w", "--up", "no, docs only", "--try", "t",
                                      "--when", "2026-12-07 10:00", "--from", "`docs/specs/x.md`", "--no-recall"],
                                     capture_output=True, text=True, encoding="utf-8", env=ENV)
                self.assertEqual(got.returncode, 0, got.stderr)
                text = f.read_text(encoding="utf-8")
                self.assertIn(f"- **From:** `docs/specs/x.md`\n{bullet}", text)
                self.assertEqual("UNGATED" in text, bool(bullet))


if __name__ == "__main__":
    unittest.main()
