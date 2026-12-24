"""`core/branch/merge_gate.py`: a merge needs a counting gate on the exact head it merges. `refusal` is pure; `found_of`
reads `.work/ci`. The scratch repository is in test_merge.py."""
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


def res(verdict="GREEN", mode="auto", sha=HEAD, since=BASE):
    return {"sha": sha, "at": 1, "verdict": verdict, "mode": mode, "since": since}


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
        # `kit gate run <head> --base <head>~1`: green for the last commit alone
        ([(HEAD, res(since=PARENT))], "its gate looked at what changed since 21cdb9a1, and the branch left main at f4422e82"),
        ([(HEAD, res(mode="all", since=PARENT))], "looked at what changed since 21cdb9a1"),
        ([(HEAD, res(since=None))], "its gate does not say since where it looked"),
        ([(HEAD, "running")], "GATE NOT DONE: the gate of 5470ad2b is running: wait for it"),
        ([(HEAD, "unreadable: 5470ad2b.json (JSONDecodeError)")],
         "its result is unreadable: 5470ad2b.json (JSONDecodeError) (missing evidence never passes)"),
        # the reviewer's `git merge main` made the head; only the head before it had a GREEN
        ([(HEAD, None), (PARENT, res(sha=PARENT))],
         "NO GATE ON HEAD 5470ad2b: the last gate 21cdb9a1 (GREEN) is 1 commit behind; gate the head, then run again: "
         "kit gate run 5470ad2b --base f4422e82; nothing merged"),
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
        for main in (None, "main"):  # kit merge: its tree's HEAD; a check before the merge: main
            with self.subTest(main=main), tempfile.TemporaryDirectory() as ci:
                calls = []

                def git(*a, check=True):
                    calls.append(a)
                    return subprocess.CompletedProcess(a, 0, {"rev-list": HEAD, "merge-base": BASE}[a[0]] + "\n", "")
                Path(ci, "5470ad2b.json").write_text(json.dumps(res()), encoding="utf-8")
                self.assertIsNone(merge_gate.check(git, Path(ci), HEAD, *[main] * bool(main)))
                self.assertEqual([(c[0], c[-1]) for c in calls], [("rev-list", f"^{main or 'HEAD'}"), ("merge-base", HEAD)])
                self.assertEqual(calls[1][1], main or "HEAD")


if __name__ == "__main__":
    unittest.main()
