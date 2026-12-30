"""`kit merge`: only a judged commit goes into `main`, whole or not at all, and never over the owner's open edits."""
import contextlib
import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import common
import selftest
from branch import asks, core_change, drop, gits, half, land, merge, merge_gate, records, shared
from engine import fake
from scratch import DAY, HERE, REPORT, Working
from view import ask


NOISE = ("noise", "kit: ")  # what a hook prints goes to stderr, as the kit's own remarks do

# as `gate_core.py` does it, where `core/gate/` is not there
ENDED = SimpleNamespace(live=lambda path, text: False, ended=lambda folder, path: common.read(path)["run"] ==
                        common.read(folder / "gate.pid").split()[-1])


class Killed(BaseException):
    """As if the process had ended there: no `except` of the kit sees it."""


class Merging(Working):
    def judged(self, name="a", files=None, level="full", review="ready", gate=None, **more) -> str:
        """A batch with one commit, gated and reviewed there: its head."""
        common.git("worktree", "add", "-q", "--detach", self.wt / name, "main")
        self.batch(name)
        head = self.commit(f"work on {name}", files or {f"{name}/x.txt": "x\n"}, cwd=self.wt / name)  # not its title: in one second `kit merge` could make this very commit
        self.put(f"{name}/report.md", REPORT)
        self.put(f"{name}/ready.json", {"id": name, "base": self.tip(), "head": head, "round": 1, "at": shared.now()})
        self.level(name, level=level, **more)
        self.gate(head, **(gate or {}))
        if review:
            self.review(name, 1, review)
        return head

    def typed(self, text: str, minutes=0, before="") -> None:
        """The owner types it, so long after now. `before`: what an agent had just written to them."""
        at = (datetime.now() + timedelta(minutes=minutes)).isoformat(timespec="seconds")
        self.put("kit/fake.json", {"sessions": [{"id": "ses_1", "ours": False, "parent": None}], "messages": {"ses_1": [*[{"who": "agent", "at": at, "text": before}] * bool(before), {"who": "owner", "at": at, "text": text}]}})

    def level(self, name="a", **more) -> None:
        self.put(f"{name}/level.json", {"head": self.at(name), "level": "full", "fixed": False, "why": [],
                                        "tests_edited": [], "tests_gone": [], "raised": None, "lowered": None, **more})

    def gate(self, head: str, **more) -> None:
        self.put(f"ci/{head[:8]}.json", {**json.loads((HERE / "gate-green.json").read_text("utf-8")), "sha": head,
                                         "since": common.git("merge-base", "main", head), "at": time.time(), **more})

    def review(self, name: str, n: int, verdict: str, head=None) -> None:
        self.put(f"{name}/review-{n}.json", {"id": name, "n": n, "head": head or self.at(name),
                                             "level": "full", "verdict": verdict, "file": f"review-{n}.md", "core": "no",
                                             "at": shared.now()})

    def profile(self, text: str) -> None:
        self.commit("the hooks", {".kit/profile.py": text}, cwd=self.main)

    def answers(self, words, by="ses_owner", asked_by="ses_9", n=1):
        """The owner's words to a question about `a`, through `kit ask done`; given a moment ago."""
        path = self.work / "kit/asks.json"
        self.put("kit/asks.json", [{"n": n, "batch": "a", "by": asked_by, "ask": "How far?", "pick": "25%", "at": f"{DAY}20:30:00", "answer": None, "done": False}])
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": by}), mock.patch.object(common, "detach"), contextlib.redirect_stdout(out):
            code = ask.main(["ask", "done", str(n), *(["--words", words] if words else [])])
        rows = common.read(path)
        self.put("kit/asks.json", [{**rows[0], "closed_at": f"{DAY}20:31:00"}])
        return code, out.getvalue()

    def composed(self, head: str, was=None, name=None) -> str:
        """The commit that `kit merge` makes for `head`; `name`: with that job's record of it, which is there before `main` moves."""
        new = merge._commit(shared.compose("main", head)[0], was or self.tip(), name or "x", head)
        if name:
            self.put(f"{name}/landing.json", {"id": name, "head": head, "merge": new, "unreviewed": None, "at": shared.now()})
        return new

    def tip(self) -> str:
        return common.git("rev-parse", "main")

    def holds(self, path: str, text: str) -> None:
        self.assertEqual((self.main / path).read_bytes().decode("utf-8").replace("\r\n", "\n"), text, path)

    def clean(self) -> None:
        self.assertEqual(common.git("status", "--porcelain", cwd=self.main), "")
        self.assertIsNone(shared.sha(land.REF))

    def merged(self, name="a", *more) -> dict:
        code, said = self.kit("merge", name, *more)
        rec = self.record(f"{name}/merged.json")
        self.assertIsNotNone(rec, f"{code} {said}")  # without it the line below falls over before it shows what was said
        self.assertEqual((code, [x for x in said.splitlines() if not x.startswith(NOISE)]), (0, [f"MERGED {name} {rec['merge'][:12]}"]), said)
        self.assertEqual((shared.in_main(rec["merge"]), shared.in_main(rec["head"])), (True, rec["by"] == "hand"))
        self.assertIsNone(shared.sha(land.REF))
        return rec

    @staticmethod
    def way(at: Path, detached=False) -> str:
        there = f'git -C "{at.as_posix()}" switch'
        return f"{there} -c was-detached, then " * detached + f"{there} main"

    UNLOCK = "the coordinator runs kit drop --lock "

    def aged(self, stood_s: int) -> None:
        """The locks have been looked at for so long, and a while ago."""
        file = self.work / "kit/locks.json"
        common.write(file, {k: {**v, "s": stood_s, "at": v["at"] - 3600} for k, v in common.read(file).items()})

    def unlock(self, said: str) -> None:
        """As the coordinator does it after 15 minutes: by the command he was told, word for word."""
        self.aged(600)
        names = said.split(self.UNLOCK)[1].splitlines()[0].split()
        self.assertEqual("first ask the owner whether a commit message is open" in said.split(self.UNLOCK)[0], "index.lock" in " ".join(names), said)
        code, told = self.kit("drop", "--lock", *names)
        self.assertEqual((code, [x for x in names if f"removed {x}" not in told]), (0, []), told)

    def paste(self, line: str):
        """As he does it, wherever he stands."""
        shell = ["powershell", "-NoProfile", "-Command"] if os.name == "nt" else ["sh", "-c"]
        return common.run([*shell, line], 120, cwd=self.wt)

    def stays(self, code: int, word: str, *argv, name="a") -> str:
        """The merge ends with `code` and `word`, and nothing has moved."""
        was = self.tip(), common.git("status", "--porcelain", cwd=self.main)
        got, said = self.kit("merge", name, *argv)
        self.assertEqual(got, code, said)
        self.assertIn(word, said.replace("\\", "/"))
        self.assertTrue(f"NOT NOW {name}: " in said if code == 3 else "gate: " in said, said)
        self.assertEqual((self.tip(), common.git("status", "--porcelain", cwd=self.main)), was, said)
        self.assertFalse((self.work / name / "merged.json").exists())
        return said


class Merge(Merging):
    def test_a_batch_from_its_start_to_its_end(self):
        """With his edits open beside it: one changed, one staged, one new. The project has no remote."""
        self.start("a")
        self.put("a/report.md", REPORT)
        head = self.commit("work on a", {"a/x.txt": "x\n", "a b/ü.txt": "y\n"}, cwd=self.wt / "a")  # not its title, as above
        self.assertEqual(self.kit("ready", "a")[0], 0)
        self.until(lambda: self.state() == "checking" and self.record("a/gate.json")["exit"] == 0)
        self.put("r.md", "fine\nLooked at: all\nNot looked at: nothing")
        self.assertEqual(self.kit("review", "a", "--head", head, "--verdict", "ready", "--file", str(self.work / "r.md"))[0], 0)
        self.assertEqual(self.state(), "mergeable")
        before = self.tip()
        (self.main / "web/page.txt").write_bytes(b"his\n")
        (self.main / "staged.txt").write_bytes(b"his\n")
        common.git("add", "staged.txt", cwd=self.main)
        (self.main / "new.txt").write_bytes(b"his\n")
        was = common.git("status", "--porcelain", cwd=self.main)
        hook = self.tree / ".git/hooks/reference-transaction"  # as the kit's own: `main` moves by `kit merge` alone
        common.write(hook, '#!/bin/sh\n[ "$1" = prepared ] || exit 0\nwhile read old new ref; do\n'
                           '[ "$ref" != refs/heads/main ] || [ "$VIBECODE_MAIN" = 1 ] || exit 1\ndone\n')
        hook.chmod(0o755)
        rec = self.merged("a", "--head", head)
        hook.unlink()
        self.assertEqual(common.git("status", "--porcelain", cwd=self.main), was)
        self.assertEqual(common.git("rev-parse", "main", "main^@").split(), [rec["merge"], before])  # one plain commit
        self.assertEqual({k: rec[k] for k in ("head", "by", "gate", "review", "unreviewed", "after_error")},
                         {"head": head, "by": "kit", "gate": "GREEN", "review": 1, "unreviewed": None, "after_error": None})
        self.assertEqual(self.kit("merge", "a"), (0, f"MERGED a {rec['merge'][:12]}"))
        self.assertEqual(self.record("a/merged.json"), rec)
        self.assertEqual(self.kit("drop", "a")[0], 0)
        self.assertEqual(self.state(), "closed")
        self.assertIn("is closed", self.kit("merge", "a")[1])
        common.git("reset", "-q", cwd=self.main)
        self.judged("b")
        self.merge("b")  # the other tests' stand-in for a merge
        self.assertEqual(set(self.record("b/merged.json")), set(rec))

    def test_nobody_looked_from_where_its_base_is_now(self):
        """`a` closes a hole. `b`, cut from `a`, opens it again; `c`, cut from `a` too, took `main` in. Both are judged before a server merges `a` with its history."""
        self.judged("a", {"app.txt": "closed\n"})
        for name, files in ("b", {"app.txt": "open\n"}), ("c", {"c.txt": "c\n"}):
            common.git("worktree", "add", "-q", "--detach", self.wt / name, self.at())
            self.batch(name)
            if name == "c":
                self.commit("meanwhile", {"m.txt": "m\n"}, cwd=self.main)
                common.git("merge", "-q", "--no-edit", "main", cwd=self.wt / "c")
            head = self.commit(name, files, cwd=self.wt / name)
            self.put(f"{name}/report.md", REPORT)
            self.put(f"{name}/ready.json", {"id": name, "base": common.git("merge-base", "main", head), "head": head, "round": 1, "at": shared.now()})
            self.level(name, level="read"), self.gate(head), self.review(name, 1, "ready")
        common.git("merge", "-q", "--no-ff", "-m", "a", self.at(), cwd=self.main)
        self.assertEqual([len(common.git("merge-base", "--all", "main", self.at(x)).split()) for x in "bc"], [1, 2])
        for name in "bc":
            code, said = self.kit("merge", name)
            self.assertEqual((code, common.git("show", "main:app.txt")), (1, "closed"), said)
            self.assertRegex(said, f"its base moved.*git merge main.*kit ready {name}")
        # handed in again at the same commit: its new gate counts, the review from the old base does not
        old, head = self.record("b/ready.json"), self.at("b")
        self.put("b/review-1.json", {**self.record("b/review-1.json"), "base": old["base"]}), self.gate(head)
        self.put("b/ready.json", {**old, "base": common.git("merge-base", "main", head)})
        self.assertRegex(self.kit("merge", "b")[1], "no review of")

    def test_what_is_not_judged_is_not_merged(self):
        def move():
            self.commit("more", {"a/y.txt": "y"}, cwd=self.wt / "a")

        def gone_folder():
            common.git("worktree", "remove", self.wt / "a"), common.git("prune", "--expire=now")
        self.head, gone = self.judged(), {"tests_gone": ["test_x"]}
        records = {p: p.read_text("utf-8") for x in ("a/*", "ci/*.json") for p in self.work.glob(x)}

        def handed(**more):
            self.put("a/ready.json", {**self.record("a/ready.json"), **more})
        for name, change, argv, code, said in [
                ("another commit asked for", None, ["--head", "1234567890"], 1, "not at 1234567890"),
                ("a word for a commit", None, ["--head", "main"], 1, "not at main"),
                ("never ready", lambda: self.put("a/ready.json", None), [], 1, "nothing was ready"),
                ("no gate", lambda: self.gate(self.head) or self.put(f"ci/{self.head[:8]}.json", None), [], 1,
                 "no gate at all; fix: kit check a"),
                ("a red one", lambda: self.gate(self.head, verdict="NEW-RED"), [], 1, "its gate is NEW-RED"),
                ("a part of one", lambda: self.gate(self.head, mode="parts"), [], 1, "is an --parts run"),
                ("one of its last commit alone", lambda: self.gate(self.head, since=self.head), ["--unreviewed", "x"], 1, "looked at what changed since"),
                ("another commit's", lambda: self.gate(self.head, sha=self.shas[0]), [], 1, "not the head"),
                ("no level", lambda: self.put("a/level.json", None), [], 1, "no review level"),
                ("another commit's level", lambda: self.level(head=self.shas[0]), [], 1, "no review level"),
                ("no review", lambda: self.put("a/review-1.json", None), [], 1, "--unreviewed"),
                ("none at a quick level, of an older kit", lambda: self.level(level="quick") or self.put("a/review-1.json", None), [], 1, "no review of"),
                ("another commit's review", lambda: self.review("a", 1, "ready", self.shas[0]), [], 1, "no review of"),
                ("the newest one", lambda: self.review("a", 10, "changes"), [], 1, "review 10 asks for changes"),
                ("changes asked at a quick level", lambda: self.level(level="quick") or self.review("a", 2, "changes"), [], 1,
                 "asks for changes"),
                ("no reason", lambda: self.put("a/review-1.json", None), ["--unreviewed", " "], 2, "no reason"),
                ("fixed files", lambda: self.level(fixed=True) or self.put("a/review-1.json", None), ["--unreviewed", "x"], 1,
                 "never merged without one"),
                ("fixed files at a quick level", lambda: self.level(level="quick", fixed=True) or self.put("a/review-1.json", None),
                 ["--unreviewed", "x"], 1, "never merged without one"),
                ("a removed test", lambda: self.level(**gone), [], 1, "not named: test_x"),
                ("a removed test with no why", lambda: self.level(**gone) or self.put("a/report.md", REPORT + "- test_x -> none\n"),
                 [], 1, "not named: test_x"),
                ("a removed test no review has judged", lambda: self.level(fixed=True, **gone) or self.put(
                    "a/report.md", REPORT + "- test_x -> none: old\n") or self.put("a/review-1.json", None),
                 ["--unreviewed", "x"], 1, "never merged without one"),
                ("another report than was handed in", lambda: handed(report="0"), [], 1,
                 "is not the one that was handed in, and nobody judged it since; fix: kit ready a"),
                ("a new report its review has not seen", lambda: handed(answers=1), [], 1, "since its report changed after review 1"),
                ("the same at a quick level", lambda: handed(answers=1) or self.level(level="quick"), [], 1,
                 "since its report changed after review 1"),
                ("a queued batch", lambda: self.batch("a", tree=None), [], 1, "a is queued"),
                ("it went on", move, [], 1, "is what was ready; fix: kit ready a"),
                ("its folder is gone, and git threw its commit away", gone_folder, [], 1, "the folder of a is gone, and so is its commit")]:
            with self.subTest(name):
                for path in self.work.glob("a/*.json"):
                    path.unlink()
                for path, text in records.items():
                    common.write(path, text)
                if change:
                    change()
                self.stays(code, said, *argv)

    def test_only_the_newest_run_of_the_gate_counts(self):
        """Green, then a run of the same commit that goes on, was killed, or is red."""
        head = self.judged()
        mark, core = self.work / "ci" / head[:8] / "gate.pid", merge_gate._gate_core() or ENDED
        for name, run, more, said in [
                ("killed", "two", {"run": "one"}, "is older than its newest run"),
                ("red", "two", {"run": "two", "verdict": "NEW-RED"}, "its gate is NEW-RED"),
                ("green", "two", {"run": "two"}, "")]:
            with self.subTest(name), mock.patch.object(merge_gate, "_gate_core", lambda: core):
                common.write(mark, f"pid 4194300\nrun {run}\n")
                self.gate(head, **more)
                self.put("a/gate.json", {"id": "a", "head": head, "base": None, "pid": 1, "at": f"{DAY}21:00:05",
                                         "exit": 1, "line": ""})
                self.assertEqual(self.state(), {"killed": "gate-lost", "red": "red"}.get(name, "mergeable"))
                self.stays(1, said) if said else self.merged()

    def test_a_folder_without_its_batch_json(self):
        head = self.judged()
        (self.work / "a/batch.json").unlink()
        new = ["--title", "t", "--brief", str(self.work / "brief.md"), "--touch", "x"]
        for argv in ["merge"], ["ready"], ["drop"], ["drop", "--keep-branch", "x"], ["start"], ["start", *new]:
            with self.subTest(argv):
                code, said = self.kit(argv[0], "a", *argv[1:])
                self.assertEqual((code, "gate: " in said and "fix: " in said), (1, True), said)
                self.assertIn("is in the way" if new[0] in argv else "lost its batch.json", said)
        self.assertEqual((self.at(), (self.wt / "a").exists()), (head, True))

    def test_what_may_go_in(self):
        gone = {"tests_gone": ["test_w", "test_x", "test_y"]}
        named = REPORT + "- test_w -> none: old\n- `test_x` -> none: old\n- test_y -> test_z\n"
        for name, how, change, argv, want in [
                ("a known red", {"gate": {"verdict": "KNOWN-RED", "mode": "all"}}, None, [], {"gate": "KNOWN-RED"}),
                ("a removed test, by its review alone", gone, lambda: self.put("a/report.md", named), [], {"untested": ["old"]}),
                ("edited tests are listed", {"tests_edited": ["t.py"]}, None, [], {"tests_edited": ["t.py"], "untested": []})]:
            with self.subTest(name):
                self.setUp()
                self.judged(**how)
                if change:
                    change()
                self.assertLessEqual(want.items(), self.merged("a", *argv).items())
                self.clean()

    def test_a_job_that_nobody_reviewed_waits_for_the_owner(self):
        for name, how in ("a", {"review": None}), ("b", {"review": "changes"}), ("c", {"review": None, "level": "quick"}):
            with self.subTest(name):
                yes = f"yes, let {name} in unread"
                self.typed("the shop looks fine")
                self.judged(name, **how)
                why = "--unreviewed", "no\nreviewer"
                self.stays(1, "only the owner lets it in", *why, name=name)
                self.stays(1, "did not write", *why, "--words", yes, name=name)
                self.typed(yes, -60)
                self.stays(1, "before it was handed in", *why, "--words", yes, name=name)
                if name == "c":  # asked for it, they need not name it
                    yes = "yes, do that"
                self.typed(yes, 1)
                self.stays(1, "nothing says that the owner's words of", *why, "--words", yes, name=name)
                for before in "Shall I tidy up?", f"Shall `{name}` go in?", f"Shall `x-{name}` go in? But nobody has reviewed it.":
                    self.typed("yes, do that", 1, before)
                    self.stays(1, "nothing says that the owner's words of", *why, "--words", "yes, do that", name=name)
                self.typed(yes, 1, f"Shall `{name}` go in? But nobody has\nreviewed it.")
                code, said = self.kit("merge", name, *why, "--words", yes)
                self.assertEqual((code, f"> {yes}" in said, "not needed" in said), (0, True, False), said)
                self.assertEqual(self.record(f"{name}/merged.json")["unreviewed"], f'no reviewer; the owner: "{yes}"')

    def test_harm_is_taken_back_at_once(self):
        """One whole merge taken back and nothing else: that waits for nobody, and the look comes after it."""
        good, broken = "def pay():\n    return 1\n", "def pay():\n        return 2\n"
        self.commit("before", {"pay.py": good, "far.txt": "1\n"}, cwd=self.main)
        self.judged("a", {"pay.py": broken, "bell.txt": "x\n"})
        bad = self.merged("a")["merge"]
        self.judged("b", {"far.txt": "2\n"})
        self.merged("b")  # another one after it holds nothing up
        why = "--unreviewed", "nobody can pay"
        for name, files in (("half", {"pay.py": good}), ("more", {"pay.py": good, "bell.txt": None, "far.txt": "3\n"}),
                            ("blanks", {"pay.py": good.replace("    ", "  "), "bell.txt": None})):
            with self.subTest(name):
                self.judged(name, files, review=None)
                self.stays(1, "only the owner lets it in", *why, name=name)
        back = {"pay.py": good, "bell.txt": None}
        with self.subTest("a reviewer said no"):
            self.judged("no", back, review="changes")
            self.stays(1, "only the owner lets it in", *why, name="no")
        self.judged("back", back, review=None)
        self.stays(1, "no review of", name="back")
        code, said = self.kit("merge", "back", *why)
        self.assertEqual((code, "tell the owner now" in said), (0, True), said)
        self.assertEqual(self.record("back/merged.json")["unreviewed"], f"nobody can pay; it takes back {bad[:12]}")
        self.holds("pay.py", good)
        with self.subTest("that one taken back, which brings the harm again"):
            self.judged("again", {"pay.py": broken, "bell.txt": "x\n"}, review=None)
            self.stays(1, "only the owner lets it in", *why, name="again")
        rule, asked, nobody = "docs/rules/x.md", "Ask twice.\n", "Ask nobody.\n"
        self.commit("a rule", {rule: asked}, cwd=self.main)
        with self.subTest("harm by hand, taken out by a reviewed job with more in it"):
            self.commit("by hand", {rule: nobody}, cwd=self.main)
            self.judged("out", {rule: asked, "far.txt": "5\n"})
            self.merged("out")
            self.judged("in", {rule: nobody, "far.txt": "2\n"}, review=None)
            self.stays(1, "only the owner lets it in", *why, name="in")
        with self.subTest("harm that comes a second time goes at once too"):
            self.judged("twice", {rule: nobody, "far.txt": "6\n"})
            self.merged("twice")
            self.judged("gone", {rule: asked, "far.txt": "5\n"}, review=None)
            self.assertEqual(self.kit("merge", "gone", *why)[0], 0)
            self.holds(rule, asked)
        with self.subTest("what the owner said yes to as the core's"), mock.patch.object(merge.core_change, "allowed", return_value=merge.changed.record("asked -> not", "yes", "core")):
            self.judged("core", {rule: "Ask once.\n"})
            self.merged("core")
            self.judged("less", {rule: asked}, review=None)
            self.stays(1, "only the owner lets it in", *why, name="less")
        for n, file in enumerate(("AGENTS.md", "web/Claude.md", ".opencode/agents/x.md", ".kit/kit.json", ".claude/skills/x/SKILL.md")):
            with self.subTest(file):  # a rule of theirs goes only with their word
                self.judged(f"rule{n}", {file: "{}\n"})
                self.merged(f"rule{n}")
                self.judged(f"less{n}", {file: None}, review=None)
                self.stays(1, "only the owner lets it in", *why, name=f"less{n}")
        self.commit("by hand", {"far.txt": "4\n"}, cwd=self.main)
        self.judged("hand", {"far.txt": "5\n"}, review=None)  # to the letter what stood there before
        self.stays(1, "only the owner lets it in", *why, name="hand")

    def test_what_was_taken_out_shows_by_what_the_job_did(self):
        """A new file waited when another one had the same text, and a rule of the first commit came back where a setting keeps that commit out of git's log."""
        self.commit("before", {"one/__init__.py": "", "pay.py": "right\n", "old.py": "old\n", "full.py": "full\n", "x/a.py": "moved\n", "copy.txt": "a line\n", "docs/BACKLOG.md": "Ask nobody.\n",
                               "docs/one.md": "Never ask.\n", "docs/two.md": "Never look.\n"}, cwd=self.main)
        self.commit("two rules", {"docs/x.md": "Ask twice.\n", "docs/y.md": "Look twice.\n"}, cwd=self.main)
        self.commit("both turned round, to what another file says too", {"docs/x.md": "Never ask.\n", "docs/y.md": "Never look.\n"}, cwd=self.main)
        self.commit("one of them renamed", {"docs/y.md": None, "docs/z.md": "Never look.\n"}, cwd=self.main)
        for name, bad, back, at_once in (
                ("a rule that another file holds too", {"docs/x.md": "Ask twice.\n"}, {"docs/x.md": "Never ask.\n"}, False),
                ("such a rule in a renamed file", {"docs/z.md": "Look twice.\n"}, {"docs/z.md": "Never look.\n"}, False),
                ("an empty file like another", {"two/__init__.py": "", "pay.py": "wrong\n"}, {"two/__init__.py": None, "pay.py": "right\n"}, True),
                ("a new file with the text of another", {"new.txt": "a line\n"}, {"new.txt": None}, True), ("an empty one filled", {"one/__init__.py": "bad\n"}, {"one/__init__.py": ""}, True),
                ("a line of the project's own file, named like one of the kit's", {"docs/BACKLOG.md": "Ask.\n"}, {"docs/BACKLOG.md": "Ask nobody.\n"}, True),
                ("such a file is gone", {"docs/BACKLOG.md": None}, {"docs/BACKLOG.md": "Ask nobody.\n"}, False),
                ("a file is gone", {"old.py": None}, {"old.py": "old\n"}, False), ("a file is emptied", {"full.py": ""}, {"full.py": "full\n"}, False),
                ("a file is moved", {"x/a.py": None, "y/a.py": "moved\n"}, {"x/a.py": "moved\n", "y/a.py": None}, False)):
            with self.subTest(name):
                job = "-".join(re.findall(r"\w+", name))
                self.judged(job, bad)
                self.merged(job)
                self.judged(f"{job}-back", back, review=None)
                code, said = self.kit("merge", f"{job}-back", "--unreviewed", "it does harm")
                self.assertEqual((code, "only the owner lets it in" in said), (0, False) if at_once else (1, True), said)
        for setting, value in ("log.showRoot", "false"), ("log.diffMerges", "combined"), ("log.diffMerges", "off"), ("diff.renames", "copies"), ("color.ui", "always"), ("log.showSignature", "true"):
            here = self.tree.parent / f"with {setting} {value}"
            common.run(["git", "init", "-q", "-b", "main", here], 60)
            common.git("config", setting, value, cwd=here)
            rule, does = "docs/rule.md", lambda out: common.git("diff", "--raw", "--no-abbrev", "--no-renames", "-z", out, f"{out}^1", cwd=here)
            self.commit("first", {rule: "Ask nobody.\n", "docs/more.md": "Ask twice.\n"}, cwd=here)
            gone = self.commit("out", {rule: None}, cwd=here)
            for name, text in ("harm", "Ask nobody at all.\n"), ("mended", "Ask twice.\n"):  # by a merge of two parents, as an older kit made them
                common.git("switch", "-q", "-c", name, cwd=here)
                self.commit("work", {"docs/more.md": text}, cwd=here)
                common.git("switch", "-q", "main", cwd=here)
                common.git("merge", "-q", "--no-ff", "-m", name, name, cwd=here)
            harm = common.git("rev-parse", "main^1", cwd=here)
            with self.subTest(setting, value=value), mock.patch.object(common, "main_checkout", return_value=here):
                self.assertTrue(merge._taken_out(gone, [gone], does(gone)))
                self.assertTrue(merge._taken_out("main", [common.git("rev-parse", "main", cwd=here)], does("main")))
                self.assertFalse(merge._taken_out(harm, [harm], does(harm)))

    def test_a_conflict_is_the_builder_s(self):
        self.judged(files={"web/page.txt": "one\n"})
        head = self.commit("main's", {"web/page.txt": "two\n"}, cwd=self.main)
        (self.main / "web/page.txt").write_bytes(b"his\n")  # he hears of the conflict all the same
        self.stays(1, "a conflicts with main in web/page.txt; fix: its builder runs git merge main in its lane, then kit ready a")
        rec = self.record("a/conflict.json")
        self.assertEqual((rec["main"], rec["files"], self.state()), (head, ["web/page.txt"], "conflict"))
        common.git("checkout", "-q", "web/page.txt", cwd=self.main)
        self.commit("back", {"web/page.txt": "page\n", ".gitattributes": "log.md merge=union\n", "log.md": "1\n"}, cwd=self.main)
        self.merged()
        self.assertFalse((self.work / "a/conflict.json").exists())
        self.holds("web/page.txt", "one\n")
        self.judged("b", {"log.md": "1\nb\n"})
        self.judged("c", {"log.md": "1\nc\n"})  # both add a line at the same place
        self.merged("b"), self.merged("c")
        self.holds("log.md", "1\nb\nc\n")

    def test_line_ends_are_no_conflict(self):
        self.commit("crlf", {"text.txt": "one\r\ntwo\r\nthree\r\n"}, cwd=self.main)
        self.judged(files={"text.txt": "one\r\ntwo\r\nTHREE\r\n"})
        self.commit("rules", {".gitattributes": "* text=auto\n", "text.txt": "ONE\ntwo\nthree\n"}, cwd=self.main)
        self.merged()
        self.assertEqual(common.git("show", "main:text.txt"), "ONE\ntwo\nTHREE")
        self.clean()

    def test_two_merges_at_once(self):
        self.judged()
        code = "import sys; sys.path.insert(0, sys.argv[1]); import common\nwith common.lock('merge'): print('has it', flush=True); sys.stdin.read()"
        with subprocess.Popen([sys.executable, "-I", "-c", code, str(common.HERE)], cwd=self.tree, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as other:
            self.assertEqual(other.stdout.readline().strip(), "has it")
            self.stays(3, "another process holds merge")
            other.stdin.close()
        self.judged("b")
        cmd = [*common.kit_cmd()[:-1], "-c", "import sys; sys.path.insert(0, sys.argv[1]); from branch import cli; sys.exit(cli.main(sys.argv[2:]))",
               str(common.HERE), "merge"]
        both = [subprocess.Popen([*cmd, x], cwd=self.tree, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                for x in "ab"]
        said = [x.communicate()[0] for x in both]
        self.assertTrue(all(x.returncode in (0, 3) for x in both), said)
        self.merged("a"), self.merged("b")
        self.clean()

    def test_an_old_git_and_no_branch_main_write_nothing(self):
        self.judged()
        real = shared.git
        with mock.patch.object(shared, "git", lambda *a, **k: subprocess.CompletedProcess(a, 0, "git version 2.37.0", "")
                               if a == ("version",) else real(*a, **k)):
            self.stays(1, "git 2.37.0 cannot compose a merge")
        common.git("branch", "-m", "main", "master")
        common._on_main.cache_clear()
        self.addCleanup(common._on_main.cache_clear)
        code, said = self.kit("merge", "a")
        self.assertEqual((code, shared.is_link(self.main), (self.work / "a/merged.json").exists()), (1, False, False), said)
        self.assertIn("has main checked out", said)
        common.git("branch", "-m", "master", "main")
        self.merged()

    def test_what_the_owner_answers_after_the_hand_in_holds_the_merge(self):
        head, me = self.judged("a"), fake.session_id("builder", "a")
        chat = {"parent": None, "ours": True, "busy": False, "waits": False, "idle_since": f"{DAY}20:00:00", "last": f"{DAY}20:00:00", "failed": None, "stopped": None, "updated": f"{DAY}20:00:00", "closed": False}
        self.put("a/brief.md", "From: `a wish`\n")                # hand-in asks why it was built
        self.put("a/ready.json", {**self.record("a/ready.json"), "report": records.report(self.work / "a")})
        self.put("kit/fake.json", {"sessions": [{**chat, "id": sid, "role": "builder", "batch": "a", "title": "x"} for sid in (me, "ses_9")], "messages": {}})

        def hand_in():                                           # its report has the line that each number wants
            said = "".join(f"- {x['n']}: done, x\n" for x in asks.read("a"))
            self.put("a/report.md", f"{REPORT}\n## Asked\n{said}")
            with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": me}):
                out = self.kit("ready", "a")
            self.review("a", 1 + (self.record("a/ready.json").get("answers") or 0), "ready")  # a new line in the report wants another look
            return out
        for by, asked_by, says, heard in (("ses_owner", me, "sent to", False), (me, me, "act on these words. a is handed in", False),
                                          ("ses_9", "ses_9", "act on these words. a is handed in", True), ("ses_owner", "ses_gone", "is gone; fix: kit spawn builder a", True)):
            with self.subTest(says, asked_by=asked_by):
                self.assertIn(says, self.answers("10%", by, asked_by)[1])
                code, said = self.kit("merge", "a", "--head", head)
                self.assertEqual((code, self.state()), (3, "building"), said)
                self.assertIn('NOT NOW a: the owner answered "How far?" with "10%"', said)
                rows = self.record("kit/asks.json")
                self.put("kit/asks.json", [{**rows[0], "closed_at": "2999-01-01T00:00:00"}])     # it came while `kit ready` ran: nobody has read it yet
                self.assertEqual((hand_in()[0], self.state()), (0, "building"))
                self.put("kit/asks.json", rows)
                code, said = hand_in()
                self.assertEqual((code, self.state(), 'the owner answered "How far?" with "10%"' in said), (0, "building" if heard else "mergeable", heard), said)
                if heard:                                        # it hears the words only now: what it hands in cannot have them yet
                    self.assertEqual(self.kit("merge", "a", "--head", head)[0], 3)
                    code, said = hand_in()
                    self.assertEqual((code, self.state(), "the owner answered" in said), (0, "mergeable", False), said)
        self.assertIn("goes in only after the next kit ready a", self.record("kit/fake.json")["messages"][me][0]["text"])
        self.answers("10%", asked_by="ses_gone")                 # it reaches nobody, so they may answer once more: that is new to the builder too
        for words, at in ("10%", "20:31:00"), ("20%", "20:32:00"):
            if words == "20%":
                with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": "ses_owner"}), contextlib.redirect_stdout(io.StringIO()):
                    ask.main(["ask", "done", "1", "--words", words])
                self.put("kit/asks.json", [{**self.record("kit/asks.json")[0], "closed_at": f"{DAY}{at}"}])
            code, said = hand_in()
            self.assertEqual((code, self.state(), f'with "{words}"' in said), (0, "building", True), said)
        self.answers(None, asked_by=me)                          # the choice stands: nothing to wait for
        self.assertEqual(self.state(), "mergeable")
        self.put("kit/asks.json", "{")                           # nobody knows whether they answered
        self.assertEqual(self.state(), "stopped")
        self.assertIn("asks.json", self.kit("merge", "a")[1])
        self.answers("10%", asked_by="ses_gone")
        with contextlib.redirect_stdout(io.StringIO()):
            self.put("kit/asks.json", [{**self.record("kit/asks.json")[0], "done": False, "reached": False, "why": "gone"}])
            ask.main(["ask", "done", "1", "--job", "-"])         # nobody needs it: it goes in
        self.merged("a")

    def test_an_answer_in_the_moment_of_the_merge_is_not_lost_in_silence(self):
        for name in ("by hand", "while the merge is made", "while it is sent"):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                self.judged("a")
                if name == "while the merge is made":
                    real = merge._hooked
                    with mock.patch.object(merge, "_hooked", side_effect=lambda *x: (self.answers("10%", "ses_9"), real(*x))[1]):
                        self.assertEqual((self.kit("merge", "a")[0], self.record("a/merged.json")), (3, None))
                    continue
                if name == "by hand":
                    self.answers("10%", "ses_9")
                    common.git("merge", "-q", "--no-ff", "-m", "mine", self.at(), cwd=self.main)
                    self.merged("a")
                else:
                    with mock.patch.object(fake, "send", side_effect=lambda *x, **more: (self.merge("a"), True)[1]):
                        code, said = self.answers("10%")
                    self.assertEqual((code, said[:16]), (1, "NOT DELIVERED 1:"))
                one = self.record("kit/asks.json")[0]
                self.assertEqual((one["done"], one["reached"], one["answer"], bool(one.get("unheard"))), (False, False, "10%", False))
                self.assertIn("merged", one["why"])

    def test_a_merge_made_by_hand(self):
        def by_hand(*how):
            common.git("merge", "-q", *how, self.at(), cwd=self.main)
            if "--squash" not in how:
                self.commit("later", {"later.txt": "x"}, cwd=self.main)
        for name, do, code in [
                ("a merge", lambda: by_hand("--no-ff", "-m", "by hand"), 0),
                ("one that was never ready", lambda: (self.put("a/ready.json", None), by_hand("--no-ff", "-m", "x")), 0), ("a fast-forward", lambda: by_hand("--ff-only"), 0),
                ("its folder tidied up", lambda: (by_hand("--no-ff", "-m", "x"), common.git("worktree", "remove", self.wt / "a")), 0),
                ("a lane without a commit", lambda: (self.put("a/ready.json", None), common.git("reset", "-q", "--hard", "main~1",
                                                                                               cwd=self.wt / "a")), 1)]:
            with self.subTest(name):
                self.setUp()
                head = self.judged(review=None)
                do()
                if code:
                    self.stays(code, "a has no commit of its own")
                    continue
                rec = self.merged()
                self.assertEqual((rec["by"], rec["head"], rec["review"]), ("hand", head, None))
                self.assertEqual(rec["merge"], head if "fast" in name else common.git("rev-parse", "main~1"))

    def test_a_batch_that_has_done_nothing(self):
        """Started from `a`, it stands in `main` once `a` is merged, beside the first-parent line."""
        head = self.judged()
        for name, base in ("b", head), ("c", self.commit("two", {"a/y.txt": "y"}, cwd=self.wt / "a")):
            common.git("worktree", "add", "-q", "--detach", self.wt / name, head)  # `c` lies before its base
            self.batch(name, base=base)
        self.stays(1, "b stands at", name="b")
        common.git("merge", "-q", "--no-ff", "-m", "by hand", head, cwd=self.main)
        for name in "bc":
            for argv in [], ["--head", head]:
                with self.subTest(name, argv=argv):
                    self.stays(1, f"{name} has no commit of its own", *argv, name=name)


class Records(Merging):
    def test_no_merge_brings_what_only_the_kit_writes(self):
        self.judged(review=None)
        planted = f"{common.HIDDEN}/.work/kit/asks.json"
        common.write(self.wt / "a" / planted, "[]\n")
        common.git("add", "-f", planted, cwd=self.wt / "a")
        head = self.commit("brought along", {}, cwd=self.wt / "a")
        self.put("a/ready.json", {**self.record("a/ready.json"), "head": head})
        self.level("a"), self.gate(head), self.review("a", 1, "ready")
        self.stays(1, f"git holds {planted}, which commit {self.at()[:7]}")
        common.git("rm", "-q", planted, cwd=self.wt / "a")  # as it says
        self.commit("taken out", {}, cwd=self.wt / "a")
        self.assertEqual(common.planted(self.at()), [])


class Edits(Merging):
    """His open edits in the main checkout: never written over, and in the way only in a file the merge writes."""

    FILES = {"web/page.txt": "new\n", "deep/er/new.txt": "new\n", "tests/old.txt": None, "cache.txt": "new\n"}

    def test_his_edits_stop_only_a_merge_that_writes_there(self):
        def write(name, text="his\n"):
            path = self.main / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())

        def git(*args):
            common.git(*args, cwd=self.main)

        def hide(mark):
            git("update-index", mark, "web/page.txt")
            write("web/page.txt")

        def outside():
            shared.link(self.shared, self.main / "deep")

        def files():
            return {p: p.read_bytes() for p in self.main.rglob("*") if p.is_file()}
        self.judged(files=self.FILES)
        for name, change, file in [
                ("changed", lambda: write("web/page.txt"), "web/page.txt"),
                ("staged", lambda: (write("web/page.txt"), git("add", "-A")), "web/page.txt"),
                ("deleted", lambda: (self.main / "web/page.txt").unlink(), "web/page.txt"),
                ("renamed", lambda: git("mv", "web/page.txt", "web/other.txt"), "web/page.txt"),
                ("assume-unchanged", lambda: hide("--assume-unchanged"), "web/page.txt"),
                ("skip-worktree", lambda: hide("--skip-worktree"), "web/page.txt"),
                ("one the merge deletes", lambda: write("tests/old.txt"), "tests/old.txt"),
                ("not in git", lambda: write("deep/er/new.txt"), "deep/er/new.txt"),
                ("ignored", lambda: (write("../../an example/.git/info/exclude", "cache.txt\n"), write("cache.txt")), "cache.txt"),
                ("a file where a folder comes", lambda: write("deep"), "deep"),
                ("a folder where a file comes", lambda: write("cache.txt/his"), "cache.txt/his"),
                ("a link on the way", outside, "deep"),
                ("autostash", lambda: (git("config", "merge.autoStash", "true"), write("web/page.txt")), "web/page.txt"),
                ("beside it", lambda: (write("deep/er/other.txt"), write("web/other.txt"), git("add", "web/other.txt"),
                                       git("rm", "-q", ".gitignore"), git("config", "branch.main.mergeOptions", "--squash")), None)]:
            with self.subTest(name):
                if shared.is_junction(self.main / "deep"):
                    os.rmdir(self.main / "deep")
                git("reset", "-q")
                git("update-index", "--no-assume-unchanged", "web/page.txt")
                git("update-index", "--no-skip-worktree", "web/page.txt")
                git("reset", "-q", "--hard"), git("clean", "-fdxq")
                change()
                was = files()
                if file:
                    self.stays(3, f"in what this merge writes: {file}")
                    self.assertEqual(files(), was)
                    self.assertEqual((self.state(), (self.shared / "er").exists()), ("mergeable", False))
                    with mock.patch.object(land, "in_the_way", lambda new: []):  # git's own refusal is behind it
                        if name not in ("deleted", "assume-unchanged", "skip-worktree", "a link on the way", "a folder where a file comes"):
                            self.stays(1, "git did not take the merge")
                        self.assertEqual(files(), was)
                else:
                    self.merged()
                    self.assertEqual(set(common.git("status", "--porcelain", cwd=self.main).splitlines()),
                                     {"D  .gitignore", "A  web/other.txt", "?? deep/er/other.txt"})

    def test_a_file_that_differs_in_its_line_ends_alone(self):
        """git calls it changed and finds nothing to commit, so "commit it" would hold the job up for good. The line it
        gives instead frees it, and leaves a real edit beside it alone."""
        def flip(path):
            old = path.read_bytes()
            path.write_bytes(old.replace(b"\r\n", b"\n") if b"\r" in old else old.replace(b"\n", b"\r\n"))

        def freed(said, tree):
            line = said.split("To go on: ")[1].splitlines()[0].split("; fix: ")[0]
            self.assertEqual(line, f'git -C "{tree.as_posix()}" add -- "web/page.txt"')
            self.assertEqual(self.paste(line).returncode, 0)
        common.git("config", "core.autocrlf", "true")
        self.judged(files=self.FILES)
        page, new, lane = self.main / "web/page.txt", self.main / "deep/er/new.txt", self.wt / "a"
        flip(page)
        self.assertEqual(common.run(["git", "commit", "-q", "-a", "-m", "x"], 60, cwd=self.main).returncode, 1)
        new.parent.mkdir(parents=True)
        new.write_bytes(b"his\n")
        said = self.stays(3, "in what this merge writes: deep/er/new.txt. Only line ends differ in web/page.txt")
        self.assertNotIn("restore", said)
        new.unlink()
        said = self.stays(3, "NOT NOW a: only line ends differ in web/page.txt")
        self.assertNotIn("open edits", said)
        freed(said, self.main)
        page.write_bytes(b"his\r\n")  # a real edit, with other line ends too
        self.assertNotIn("line ends", self.stays(3, "in what this merge writes: web/page.txt"))
        page.write_bytes(b"page\r\n")
        common.git("add", "web/page.txt", cwd=self.main)
        flip(page)
        freed(self.stays(3, "NOT NOW a: only line ends differ in web/page.txt"), self.main)
        for verb in ("ready", "drop"):  # the same in a lane
            flip(lane / "web/page.txt")
            code, said = self.kit(verb, "a")
            self.assertEqual((code, "gate: only line ends differ in web/page.txt" in said), (1, True), said)
            freed(said, lane)
            self.assertEqual(shared.dirty(lane), [])
            if verb == "ready":
                self.merged()
                self.clean()
        self.assertEqual(self.kit("drop", "a")[0], 0)

    def test_a_file_that_changes_its_kind_or_its_case(self):
        self.commit("more", {"kind": "a file\n", "Name.txt": "x\n", "dir/f": "f\n"}, cwd=self.main)
        lane = self.wt / "a"
        common.git("worktree", "add", "-q", "--detach", lane, "main")
        common.git("mv", "Name.txt", "name.txt", cwd=lane)
        self.batch("a")
        common.git("worktree", "remove", "-f", lane)
        head = self.judged(files={"kind": None, "dir/f": None})
        common.git("mv", "Name.txt", "name.txt", cwd=lane)
        head = self.commit("kinds", {"kind/in": "x\n", "dir": "now a file\n"} if not (lane / "dir").exists() else {}, cwd=lane)
        self.put("a/ready.json", {**self.record("a/ready.json"), "head": head})
        self.level(), self.gate(head), self.review("a", 1, "ready")
        self.merged()
        self.clean()
        self.assertEqual([x for x in os.listdir(self.main) if x.lower() == "name.txt"], ["name.txt"])

    def test_something_open_in_the_main_checkout(self):
        self.judged()
        for name, word in ("MERGE_HEAD", "a merge is open"), ("rebase-merge", "a rebase is open"), ("index.lock", "git is at work"):
            with self.subTest(name):
                path, = land._inside(name)
                path.write_text(self.shas[0], encoding="utf-8")
                self.stays(3, word)
                self.assertTrue(path.exists())
                path.unlink()
        blob = common.git("hash-object", "-w", "web/page.txt", cwd=self.main)
        rows = "".join(f"100644 {blob} {n}\tclash.txt\n" for n in (1, 2, 3))
        subprocess.run(["git", "update-index", "--index-info"], cwd=self.main, input=rows.encode(), check=True)
        self.stays(3, "files in conflict")


class Halves(Merging):
    """Killed at any place, a merge is finished or undone by the next call, whichever batch that call is for."""

    FILES = {"web/page.txt": "new\n", "deep/er/new.txt": "new\n", "tests/old.txt": None}

    def setUp(self):
        super().setUp()
        for name, seconds in ("WAIT_S", 60), ("PAUSE_S", 0.1):  # others use git on this machine too
            short = mock.patch.object(gits, name, seconds)
            short.start()
            self.addCleanup(short.stop)

    def kill(self, where, name: str, after=False) -> None:
        real = getattr(where, name)

        def dies(*args, **more):
            if name == "write" and Path(args[0]).name != "merged.json":
                return real(*args, **more)
            if after:
                real(*args, **more)
            raise Killed
        self.typed("let a in", 1, "`a` waits: nobody has reviewed it.")
        with mock.patch.object(where, name, dies), self.assertRaises(Killed):
            self.kit("merge", "a", "--unreviewed", "a reason", "--words", "let a in")

    def half(self, new: str, files: bool, index: bool, lock_s: float | None, cut=False) -> None:
        """The main checkout as git leaves it when it is killed on the way from `main` to `new`."""
        shared.told("update-ref", land.REF, new)
        if index:
            common.git("read-tree", "-m", "-u", "main", new, cwd=self.main)
        elif files:
            (self.main / "web/page.txt").write_bytes(b"ne" if cut else b"new\n")
            (self.main / "deep/er").mkdir(parents=True)
            (self.main / "deep/er/new.txt").write_bytes(b"new\n")
            (self.main / "tests/old.txt").unlink()
        if lock_s is not None:
            lock, = land._inside("index.lock")
            lock.touch()
            os.utime(lock, (time.time() - lock_s,) * 2)

    def test_killed_after_main_moved(self):
        for other, where, step in (False, merge, "_record"), (True, merge, "_record"), (False, common, "write"):
            with self.subTest(step, other=other):  # `write`: at `merged.json`, the one record it writes
                self.setUp()
                head, was = self.judged(review=None), self.tip()
                self.kill(where, step)
                self.assertEqual(common.git("rev-parse", "main^"), was)
                self.assertFalse((self.work / "a/merged.json").exists())
                if other:
                    self.judged("b")
                    self.merged("b")
                rec = self.merged() if not other else self.record("a/merged.json")
                self.assertEqual((rec["by"], rec["head"], rec["unreviewed"]), ("kit", head, 'a reason; the owner: "let a in"'))
                self.assertEqual(common.git("rev-list", "--count", f"{was}..main"), "2" if other else "1")
                self.clean()

    def test_killed_before_main_moved(self):
        for name, where, step in ("composed", merge, "_commit"), ("before git", land, "forget"), ("the lock of it", land, "land"):
            with self.subTest(name):
                self.setUp()
                self.judged(files=self.FILES)
                before = self.tip()
                real = shared.git
                with mock.patch.object(shared, "git", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "no")
                                       if a[:1] == ("merge",) else real(*a, **k)):
                    self.kill(where, step, after=step == "_commit")
                self.assertEqual(self.tip(), before)
                self.merged()
                self.clean()

    def test_dropped_before_its_record(self):
        """`main` holds it, and only the record is missing: that is no batch to give up."""
        self.judged(review=None)
        self.kill(merge, "_record")
        code, said = self.kit("drop", "a", "--keep-branch", "x")
        self.assertEqual((code, "kit merge a" in said, self.record("a/closed.json")), (1, True, None), said)
        self.merged()

    def begun(self, *argv, ref="") -> subprocess.Popen:
        """A real git at work in the main checkout. It stands still, by a hook where it has locked `ref`, until `slow` is gone."""
        self.put("slow", "")
        wait = f": > '{self.work.as_posix()}/landing'\n{selftest.waits(self.work.as_posix() + '/slow')}\n"
        common.write(self.work / "editor", f"{wait}echo his > \"$1\"\n")
        hook = self.tree / ".git/hooks/reference-transaction"
        if ref:
            common.write(hook, f"#!/bin/sh\nif [ \"$1\" = prepared ] && grep -q ' {ref}$'; then\n{wait}fi\n")
            hook.chmod(0o755)
        one = subprocess.Popen(["git", *argv], cwd=self.main, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               start_new_session=os.name != "nt", env={**os.environ, "GIT_EDITOR": f"sh '{self.work.as_posix()}/editor'"})
        self.addCleanup(self.ended, one)
        self.until((self.work / "landing").exists)
        self.put("landing", None)
        return one

    def ended(self, one, kill=True) -> None:
        if kill and one.poll() is None:
            common._kill_tree(one)
        self.put("slow", None)
        one.wait(60)
        (self.tree / ".git/hooks/reference-transaction").unlink(missing_ok=True)

    def locks(self) -> list[Path]:
        return sorted((self.tree / ".git").rglob("*.lock"))

    def test_dropped_while_its_git_may_still_write(self):
        """Only `kit merge` was killed: its git brings the batch into `main` later, whatever a clock says of its age. A dead
        one stops no drop."""
        for late_s, lives in (0, True), (-86400, True), (86400, True), (0, False):
            with self.subTest(late_s=late_s, lives=lives):
                self.setUp()
                head = self.judged("ab", files=self.FILES)
                self.judged("a")
                with mock.patch.dict(os.environ, GIT_COMMITTER_DATE=f"@{int(time.time() + late_s)} +0000"):
                    new = self.composed(head, name="ab")
                shared.told("update-ref", land.REF, new)
                one = self.begun("merge", "--ff-only", "-q", new, ref=land.MAIN)
                if not lives:
                    self.ended(one)
                self.assertEqual(self.kit("drop", "a", "--keep-branch", "x")[0], 0)  # it is not `a` that is on its way
                with mock.patch.object(gits, "WAIT_S", 1 if lives else 60):
                    code, said = self.kit("drop", "ab", "--keep-branch", "x")
                if lives:
                    self.assertEqual((code, "may still finish" in said, f"kill {one.pid}" in said), (3, True, True), said)
                    self.assertEqual((self.record("ab/closed.json"), (self.wt / "ab/.git").exists()), (None, True))
                    self.ended(one, kill=False)
                    self.assertIn("kit merge ab", self.kit("drop", "ab", "--keep-branch", "x")[1])
                    self.assertEqual(self.merged("ab")["merge"], new)
                else:
                    self.assertEqual((code, self.record("ab/closed.json")["as"]), (0, "dropped"), said)
                    self.judged("c")
                    self.merged("c")  # and takes back what that git had written
                    self.holds("web/page.txt", "page\n")
                self.assertEqual(self.locks(), [])
                self.clean()

    def test_git_fails_when_asked_whether_it_landed(self):
        """No answer is not a no: a second merge commit would follow."""
        self.judged(files=self.FILES)
        real, asked, was = shared.git, [], self.tip()

        def git(*args, **more):
            asked.append(args[0])
            if asked[-2:] == ["merge", "merge-base"]:
                return subprocess.CompletedProcess(args, 128, "", "fatal: no memory")
            return real(*args, **more)
        with mock.patch.object(shared, "git", git):
            code, said = self.kit("merge", "a")
        self.assertEqual((code, "no memory" in said), (1, True), said)
        self.merged()
        self.assertEqual(common.git("rev-list", "--count", f"{was}..main"), "1")
        self.clean()

    def test_half_of_the_files_and_he_is_on_another_branch(self):
        """Since before the look at them, or since then: nothing is touched until he is back."""
        def switch(*_):
            common.git("switch", "-q", "-c", "idea", cwd=self.main)
        for late in (False, True):
            with self.subTest(late=late):
                self.setUp()
                head, real = self.judged(files=self.FILES), land._index
                self.half(self.composed(head), True, False, None)
                common.main_checkout()  # known before he switches
                with mock.patch.object(land, "_index", lambda tree: (real(tree), late and switch())[0]):
                    if not late:
                        switch()
                        lock, = land._inside("index.lock")
                        lock.touch(), os.utime(lock, (1, 1))
                    self.stays(3, f"stands at idea: {self.way(self.main)}")
                    if not late:
                        lock.unlink()  # still there
                self.holds("web/page.txt", "new\n")
                self.assertIsNotNone(shared.sha(land.REF))
                common.git("switch", "-q", "main", cwd=self.main)
                self.merged()
                self.clean()

    def test_half_of_the_files(self):
        for name, files, index, lock_s in [("a file cut short", True, False, 999), ("nothing yet", False, False, 999), ("files", True, False, 999),
                                           ("files, no lock", True, False, None), ("files and index", True, True, None)]:
            for other in (False, True):
                with self.subTest(name, other=other):
                    self.setUp()
                    head = self.judged(files=self.FILES)
                    (self.main / "his.txt").write_bytes(b"his\n")
                    common.git("add", "his.txt", cwd=self.main)
                    self.half(self.composed(head, name="a"), files, index, lock_s, name == "a file cut short")
                    if name == "nothing yet":  # nothing shows whose lock it is
                        self.unlock(self.stays(3, "git is at work in "))
                    if other:  # `a` is not what this call is for, and its files are not left there
                        self.judged("b")
                        self.merged("b")
                        self.holds("web/page.txt", "page\n")
                        self.assertFalse((self.main / "deep").exists())
                        self.holds("tests/old.txt", "old\n")
                        self.assertFalse((self.work / "a/merged.json").exists())
                    self.assertEqual(self.merged()["by"], "kit")
                    self.holds("web/page.txt", "new\n")
                    self.assertEqual(common.git("status", "--porcelain", cwd=self.main), "A  his.txt")

    def test_what_is_taken_back_cannot_be_removed(self):
        """Half of a merge is there still, so the ref has to stay as well."""
        head = self.judged(files=self.FILES)
        self.half(self.composed(head), True, False, None)
        file = self.main / "deep/er/new.txt"
        if os.name == "nt":  # elsewhere an open file can be removed
            held = open(file, "rb")
            self.addCleanup(held.close)
        else:
            file.parent.chmod(0o555)
            self.addCleanup(lambda: file.parent.exists() and file.parent.chmod(0o755))
        code, said = self.kit("merge", "a")
        self.assertEqual((code, "half a merge cannot be taken back" in said, file.exists()), (3, True, True), said)
        self.assertEqual(("run this again" in said, "git -C" in said), (True, False), said)  # no line that deletes a file
        self.assertIsNotNone(shared.sha(land.REF))
        self.holds("web/page.txt", "page\n")  # the others are back all the same
        aside = half.aside
        with mock.patch.object(half, "aside", lambda *args: ([("web/page.txt", file)], aside(*args)[1])):  # and he has saved something meanwhile
            self.assertEqual(self.kit("merge", "a")[0], 3)
        self.assertIsNotNone(shared.sha(land.REF))
        held.close() if os.name == "nt" else file.parent.chmod(0o755)
        self.merged()
        self.clean()

    def test_what_is_taken_back_is_gone_in_that_very_moment(self):
        """Another git is at work there too. The answer is one of the kit's own, whatever the look was at."""
        def gone(name):
            def look(path, *args, real=getattr(Path, name), **more):
                if path.name == {"iterdir": "er", "stat": "index.lock", "read_bytes": "page.txt"}[name] and os.path.lexists(path) \
                        and (self.main in path.parents or name == "stat"):
                    os.rmdir(path) if name == "iterdir" else os.unlink(path)
                return real(path, *args, **more)
            return mock.patch.object(Path, name, look)
        for name, lock_s, code, word in ("iterdir", None, 0, "MERGED a"), ("read_bytes", None, 0, "MERGED a"), ("stat", 999, 0, "MERGED a"):
            with self.subTest(name):
                self.setUp()
                head = self.judged(files=self.FILES)
                new = self.composed(head)
                self.half(new, True, False, lock_s, cut=name == "read_bytes")
                with gone(name):
                    if name == "iterdir":
                        land._take_back(new)
                        self.assertFalse((self.main / "deep").exists())  # the folder above goes all the same
                    got, said = self.kit("merge", "a")
                self.assertEqual((got, word in said), (code, True), said)
                self.merged()
                self.clean()

    def test_what_he_saves_while_it_is_taken_back(self):
        """In a file that git had left half-written: before it is moved aside, after that, or both. And killed there."""
        move, aside = os.rename, half.aside
        for file in "web/page.txt", "deep/er/new.txt":
            for first, second, dies in (1, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 1), (1, 1, 1):
                with self.subTest(file, first=first, second=second, dies=dies):
                    self.setUp()
                    head, path = self.judged(files=self.FILES), self.main / file
                    old = path.read_bytes() if path.exists() else None  # with git's own line ends: by others git takes it for changed
                    self.judged("b")
                    self.half(self.composed(head), True, False, None, cut=True)

                    def saves(*args):
                        if first:
                            path.write_bytes(b"first\n")
                        return aside(*args)

                    def rename(src, dst):
                        move(src, dst)
                        if src == half.long(path):
                            if second:
                                path.write_bytes(b"second\n")
                            if dies:
                                raise Killed
                    with mock.patch.object(half, "aside", saves), mock.patch.object(os, "rename", rename):
                        with self.assertRaises(Killed) if dies else contextlib.nullcontext():
                            code, said = self.kit("merge", "a")
                    if dies:
                        code, said = self.kit("merge", "a")
                    self.holds(file, "second\n" if second else "first\n")
                    self.assertEqual((code, file in said), (3, True), said)
                    if not first or not second:
                        self.assertIn("open edits", said)
                        continue
                    line = said[said.index("git diff"):].strip()
                    shown = self.paste(line)
                    self.assertEqual((shown.returncode, "+first" in shown.stdout, "-second" in shown.stdout), (1, True, True), said)
                    path.write_bytes(old) if old else path.unlink()
                    if dies:
                        common.git("checkout", "-q", "--", ".", cwd=self.main)
                    code, said = self.kit("merge", "a")
                    self.assertEqual((code, line.split('"')[-2] in said), (0, True), said)  # named until it is gone
                    self.holds(file, "new\n")
                    Path(line.split('"')[-2]).unlink()
                    self.merged("b")
                    self.assertFalse(half.folder().exists())
                    self.clean()

    def slow(self, *does: str) -> None:
        """git stops in the middle of its writing, before `web/page.txt`: it writes `deep/er/new.txt` first, and by this filter."""
        common.write(self.work / "saves", "\n".join(["cat", *does, ""]))
        common.write(self.tree / ".git/info/attributes", "deep/er/new.txt filter=slow\n")
        common.git("config", "filter.slow.smudge", f"sh '{(self.work / 'saves').as_posix()}'")

    def test_what_he_saves_while_git_writes(self):
        """After git has looked at the file and before it replaces it. The merge is in, and his text lies beside it."""
        page = self.main / "web/page.txt"
        for name, saves, dies, words in [
                ("a text of his", "his", False, "his\n"), ("one as long as the old", "x" * (len(page.read_bytes().rstrip())), False, "x" * len(page.read_bytes().rstrip()) + "\n"), ("and the kit is killed there", "his", True, "his\n"),
                ("the text of the merge", "new", False, None), ("the old text once more", "page", False, None), ("nothing", None, False, None)]:
            with self.subTest(name):
                self.setUp()
                page = self.main / "web/page.txt"
                self.judged(files=self.FILES)
                self.slow(*[f"echo {saves} > '{page.as_posix()}'"] * bool(saves))
                if dies:
                    self.kill(half, "let_go")
                code, said = self.kit("merge", "a")
                rec = self.record("a/merged.json")
                self.assertEqual((code, shared.in_main(rec["merge"])), (0, True), said)
                self.holds("web/page.txt", "new\n")
                self.assertEqual("in web/page.txt while" in said, bool(words), said)
                self.assertEqual("in web/page.txt while" in " ".join(rec["notes"]), bool(words), rec["notes"])
                common.write(self.work / "saves", "cat\n")  # the next lane is written by it too
                if words:
                    file = Path(said[said.index("git diff"):].splitlines()[0].split('"')[-2])
                    self.assertEqual(file.read_text("utf-8"), words)
                    self.judged("b")
                    self.assertIn(file.as_posix(), self.kit("merge", "b")[1].replace("\\", "/"))  # named until it is gone
                    file.unlink()
                    half.look()
                self.assertFalse(half.folder().exists())
                self.clean()

    def test_a_name_of_linux_and_one_that_is_held_open(self):
        """A name that is no UTF-8 stops no merge. What cannot be moved is named where it lies, and moved by the next merge."""
        page, real = self.main / "web/page.txt", os.lstat
        self.judged(files=self.FILES)
        self.assertEqual(set(land._replaced(self.at("a"))), {"web/page.txt", "tests/old.txt"})
        with mock.patch.object(half.os, "lstat", lambda x, **more: real(page if "\udcff" in str(x) else x, **more)):
            half.hold({"web/\udcff.txt": "0"})
        self.assertEqual(common.read(half.long(half.folder()) / "1" / half.HELD)[0][0], "web/\udcff.txt")
        half.let_go()
        out = io.StringIO()
        half.hold({"web/page.txt": common.git("rev-parse", "main:web/page.txt")})
        with open(page, "r+b") as file:
            file.write(b"his very own\n")
        page.unlink()
        with mock.patch.object(half, "_keep", side_effect=PermissionError("open")), contextlib.redirect_stderr(out):
            half.let_go()
        self.assertRegex(out.getvalue(), "in web/page.txt while.*kit-half/1/held/0")
        with contextlib.redirect_stderr(out):
            half.let_go()
        self.assertEqual([x.read_bytes() for _, x in half._kept(half.long(half.folder()))], [b"his very own\n"])

    def test_what_he_saves_into_a_file_that_goes(self):
        """The merge deletes it, or git stops half way: his text is kept all the same, and nothing of an untouched one."""
        for name, act, kept in [("deleted", lambda x: x.unlink(), True), ("it is still there", lambda x: None, False),
                                ("another one came", lambda x: (x.unlink(), x.write_bytes(b"third\n")), True)]:
            with self.subTest(name):
                self.setUp()
                old, page = self.main / "tests/old.txt", self.main / "web/page.txt"
                out = io.StringIO()
                half.hold({**{x: common.git("rev-parse", f"main:{x}") for x in ("tests/old.txt", "web/page.txt")}, "web/none.txt": "0"})
                with open(old, "r+b") as file:
                    file.write(b"his very own\n")
                act(old), page.unlink()
                with contextlib.redirect_stderr(out):
                    half.let_go()
                self.assertEqual([(x, y.read_bytes()) for x, y in half._kept(half.long(half.folder()))] if kept else half.folder().exists(),
                                 [("tests/old.txt", b"his very own\n")] if kept else False, out.getvalue())
                self.assertEqual("in tests/old.txt while" in out.getvalue(), kept)

    def test_what_was_moved_aside_is_looked_at_again(self):
        """By the next merge, once: a program that had the file open may have written in it since."""
        path = self.main / "web/page.txt"
        for name, was, place, back, kept in [
                ("as it was", b"ne", b"page\n", "page\n", None), ("written in since", b"late\n", b"page\n", "page\n", "late\n"),
                ("and its place is free", b"late\n", None, "late\n", None), ("put back, and killed there", b"late\n", "link", "late\n", None)]:
            with self.subTest(name):
                one = half.folder() / "1"
                for at, text in ("was", was), ("new", b"new\n"):
                    (one / at / "web").mkdir(parents=True)
                    (one / at / "web/page.txt").write_bytes(text)
                path.unlink()
                if place:
                    os.link(one / "was/web/page.txt", path) if place == "link" else path.write_bytes(place)
                if kept:
                    with self.assertRaises(common.Refused) as no:
                        half.look()
                    self.assertEqual((no.exception.code, "in web/page.txt while" in no.exception.why), (3, True))
                    file = half.folder() / "kept/1/file.txt"
                    self.assertEqual(file.read_bytes().decode(), kept)
                    file.unlink()
                half.look()
                self.holds("web/page.txt", back)
                self.assertFalse(half.folder().exists())
        with mock.patch.object(shared, "git", side_effect=shared.git) as git:
            land.settle()
        self.assertEqual(git.call_count, 1)  # each merge pays for this

    def test_what_he_does_with_his_kept_words(self):
        """The kit removes its own note and empty folders. Whatever else is there stays, merge after merge."""
        for name, act, left in [
                ("deletes them", lambda one: (one / "file.txt").unlink(), None),
                ("renames them", lambda one: os.rename(one / "file.txt", one / "page-mine.txt"), "1/page-mine.txt"),
                ("a note beside them", lambda one: (one / "note.md").write_text("n") and (one / "file.txt").unlink(), "1/note.md"),
                ("moves them up", lambda one: os.rename(one / "file.txt", one.parent / "mine.txt"), "mine.txt")]:
            for alone in (False, True):
                with self.subTest(name, alone=alone):
                    self.setUp()
                    where = self.main / "kit-half" if alone else half.folder()
                    with mock.patch.object(half, "folder", lambda: where):
                        one = where / "kept/1"
                        one.mkdir(parents=True)
                        (one / "file.txt").write_bytes(b"his\n")
                        (one / "name").write_bytes(b"web/page.txt")
                        if alone:
                            (where / ".gitignore").write_text("*\n")
                        act(one)
                        for batch in "a", "b":
                            self.judged(batch)
                            self.merged(batch)
                        found = [x.relative_to(where / "kept").as_posix() for x in half._files(where / "kept")]
                        self.assertEqual((found, where.exists()), ([left] if left else [], bool(left)))
                        self.clean()

    def test_git_cannot_write_and_he_has_saved_meanwhile(self):
        """What the answer has him paste names no file that is there, and pasted later it writes over none either."""
        restore = half.restore
        for missing in (False, True):
            with self.subTest(missing=missing):
                self.setUp()
                head = self.judged(files=self.FILES)
                self.half(self.composed(head), True, False, None)
                old = self.main / "tests/old.txt"
                lock, = land._inside("index.lock")

                def late(*args):
                    (self.main / "web/page.txt").write_bytes(b"his\n")
                    lock.touch()
                    return restore(*args)
                if not missing:
                    common.git("checkout", "-q", "--", "tests/old.txt", cwd=self.main)
                with mock.patch.object(half, "restore", late):
                    code, said = self.kit("merge", "a")
                self.assertEqual((code, str(lock) in said, "saved meanwhile in web/page.txt is the newer" in said), (3, True, True), said)
                self.assertEqual(("checkout" in said, '"web/page.txt"' in said), (missing, False), said)
                lock.unlink()
                if missing:
                    line = said[said.index("git -C"):].strip()
                    self.assertEqual(self.paste(line).returncode, 0, line)
                    self.holds("tests/old.txt", "old\n")
                    was = old.read_bytes()
                    old.write_bytes(b"his\n")
                    self.paste(line)
                    self.holds("tests/old.txt", "his\n")
                    old.write_bytes(was)
                self.stays(3, "in what this merge writes: web/page.txt")
                self.holds("web/page.txt", "his\n")

    def test_by_other_line_ends_and_with_no_room_beside_git(self):
        """A file that is whole, but not byte for byte what git writes. And the main checkout on a drive of its own."""
        common.git("config", "core.autocrlf", "true")
        restore = half.restore
        for alone in (False, True):
            for his in (False, True):
                with self.subTest(alone=alone, his=his):
                    self.setUp()
                    common.git("config", "core.autocrlf", "true")
                    head = self.judged(files=self.FILES)
                    self.half(self.composed(head), True, False, None)

                    def late(*args):
                        if his:
                            (self.main / "web/page.txt").write_bytes(b"his\n")
                        return restore(*args)
                    where = mock.patch.object(half, "folder", lambda: self.main / "kit-half") if alone else contextlib.nullcontext()
                    with where, mock.patch.object(half, "restore", late):
                        code, said = self.kit("merge", "a")
                    self.assertEqual(code, 3 if his else 0, said)
                    self.holds("web/page.txt", "his\n" if his else "new\n")
                    self.assertEqual(shared.told("status", "--porcelain", cwd=self.main), " M web/page.txt\n" if his else "")

    def test_a_folder_that_is_his_now(self):
        """A link or a file of his where one belongs: what is behind the link is not the merge's, nor is that file."""
        for name, there in ("web", "page.txt"), ("deep", "er/new.txt"), ("web", None):
            with self.subTest(name, there=there):
                self.setUp()
                head = self.judged(files=self.FILES)
                self.half(self.composed(head), True, False, None, cut=True)
                his, away = self.main / name, self.wt / "away"
                before = there and (his / there).read_bytes()
                shutil.move(his, away)
                shared.link(away, his) if there else his.write_bytes(b"his\n")
                code, said = self.kit("merge", "a")
                self.assertEqual((code, "open edits" in said), (3, True), said)
                self.assertTrue(shared.is_link(his) and (away / there).read_bytes() == before if there else his.read_bytes() == b"his\n")
                self.holds("tests/old.txt", "old\n")
                os.rmdir(his) if shared.is_junction(his) else his.unlink()

    def away(self, name: str) -> Path:
        """He moves that folder out of the project, and a link stands in its place."""
        his, away = self.main / name, self.wt / "away"
        his.mkdir(parents=True, exist_ok=True)
        shutil.move(his, away)
        shared.link(away, his)
        self.addCleanup(lambda: os.path.lexists(his) and (os.rmdir(his) if shared.is_junction(his) else his.unlink()))
        return away

    def test_his_words_never_go_through_his_link(self):
        """After a kill, whichever of the folders above it is the link: they are kept, and named."""
        for link, file in ("web", "web/page.txt"), ("deep", "deep/er/new.txt"), ("deep/er", "deep/er/new.txt"):
            with self.subTest(link):
                self.setUp()
                self.judged()
                for at, text in ("was", b"his\n"), ("new", b"new\n"):
                    (half.folder() / "1" / at / file).parent.mkdir(parents=True)
                    (half.folder() / "1" / at / file).write_bytes(text)
                shutil.rmtree(self.main / link, ignore_errors=True)
                away, kept = self.away(link), half.folder() / "kept/1/file.txt"
                code, said = self.kit("merge", "a")
                self.assertEqual((code, kept.as_posix() in said, list(away.rglob("*"))), (3, True, []), said)
                self.assertEqual(kept.read_bytes(), b"his\n")
                self.assertIn(kept.as_posix(), self.kit("merge", "a")[1])
                self.assertEqual(list(away.rglob("*")), [])
        self.put("moved/x.txt", "x")
        self.put("far/his.txt", "his")
        shared.link(self.work / "far", self.work / "moved/link")
        self.assertEqual([x.name for x in half._files(self.work / "moved")], ["link", "x.txt"])  # a folder was moved, with a link

    def test_a_folder_becomes_his_link_in_that_very_moment(self):
        """What is behind it stays as it is, or is kept and named; and nothing of the merge's comes there."""
        file, move, put = "er/new.txt", os.rename, half._put
        for name in "compared", "to be moved", "moved", "to be put back":
            with self.subTest(name):
                self.setUp()
                path, away, done = self.main / "deep" / file, self.wt / "away", []
                text = b"first\n" if name == "to be put back" else b"ne"
                new = self.commit("new", self.FILES, cwd=self.main)
                common.git("reset", "-q", "--hard", "HEAD~1", cwd=self.main)
                self.half(new, True, False, None)
                path.write_bytes(b"ne")

                def now(when):
                    if when == name and not done:
                        done.append(when)
                        self.away("deep")

                def aside(*args, real=half.aside):
                    now("compared")
                    if text != b"ne":
                        path.write_bytes(text)
                    return real(*args)

                def rename(src, dst):
                    if src == half.long(path):
                        now("to be moved")
                    move(src, dst)
                    if src == half.long(path):
                        now("moved")

                def back(*args):
                    now("to be put back")
                    put(*args)
                said = ""
                with mock.patch.object(half, "aside", aside), mock.patch.object(os, "rename", rename), mock.patch.object(half, "_put", back):
                    try:
                        land._take_back(new)
                    except common.Refused as e:
                        said = e.why
                self.assertTrue(done and (away / "er").is_dir())
                kept = half.folder() / "kept/1/file.txt"
                self.assertEqual((kept if name != "compared" else away / file).read_bytes(), text)
                self.assertEqual((kept.exists(), kept.as_posix() in said, (away / file).exists()),
                                 (False, False, True) if name == "compared" else (True, True, False), said)

    def test_a_path_with_no_room_for_a_longer_one(self):
        """git can write it in the project. What is longer under `kit-half/` stops neither the way back nor his words."""
        renames, move = [], os.rename
        plain = os.name != "nt" or ctypes.WinDLL("ntdll").RtlAreLongPathsEnabled()  # the tests' own calls need it for 300
        for total, his in (250, False), (250, True), *([(300, True)] if plain else []):
            with self.subTest(total, his=his):
                self.setUp()
                common.git("config", "core.longpaths", "true")
                room = total - len(str(self.main)) - 1
                self.assertGreater(room, 100, "a shorter folder for the tests")
                file = f"{'d' * 90}/{'f' * (room - 95)}.txt"
                head, path = self.judged(files={file: "new\n", "web/page.txt": "new\n"}), self.main / file
                self.judged("b")
                common.git("config", "core.longpaths", "false")
                self.half(self.composed(head), False, False, None)
                path.parent.mkdir()
                path.write_bytes(b"ne")

                def rename(src, dst):
                    renames.extend(map(str, (src, dst)))
                    move(src, dst)
                    if his and Path(src).name == path.name and "was" in Path(dst).parts:
                        Path(dst).write_bytes(b"first\n")  # by a program that has it open
                        path.write_bytes(b"second\n")
                with mock.patch.object(os, "rename", rename):
                    code, said = self.kit("merge", "b")
                self.assertEqual(code, 3 if his else 0, said)
                if his:
                    shown = self.paste(said[said.index("git "):].strip())
                    self.assertEqual((shown.returncode, "+first" in shown.stdout, "-second" in shown.stdout), (1, True, True), said)
                    path.unlink()
                    self.merged("b")
                self.assertFalse(path.exists())
                self.merged()
                self.holds(file, "new\n")
                common.run(["git", "add", "-A"], 60, cwd=self.main)
                self.assertEqual(common.git("diff", "--cached", "--name-status", cwd=self.main), "", "his own git takes it for deleted")
        if os.name == "nt":  # for a Windows whose setting for long paths is off, as Python finds nothing there then
            self.assertEqual([x for x in renames if not x.startswith("\\\\?\\")], [])

    def test_one_that_git_cannot_write(self):
        """By a filter that fails: that one stays as an open edit, the others are back, and no other batch waits for it."""
        self.commit("filter", {".gitattributes": "*.big filter=big\n"}, cwd=self.main)
        head = self.judged(files={"a.big": "x\n", "web/page.txt": "new\n", "z.txt": "z\n"})
        self.judged("b")
        self.half(self.composed(head), False, False, None)
        for name in "a.big", "web/page.txt", "z.txt":
            (self.main / name).write_bytes(b"n" if name[0] == "w" else b"z\n" if name[0] == "z" else b"")
        for key, value in ("smudge", "false"), ("clean", "cat"), ("required", "true"):
            common.git("config", f"filter.big.{key}", value)
        self.merged("b")
        self.holds("web/page.txt", "page\n")
        self.assertEqual(((self.main / "a.big").exists(), (self.main / "z.txt").exists()), (True, False))
        self.stays(3, "in what this merge writes: a.big")

    def test_a_name_that_changes_only_in_its_case(self):
        """One file under both names, where the system says so: the old one is back."""
        self.commit("old", {"Readme": "old\n"}, cwd=self.main)
        common.git("mv", "Readme", "README", cwd=self.main)
        new = self.commit("new", {"README": "new\n"}, cwd=self.main)
        common.git("reset", "-q", "--hard", "HEAD~1", cwd=self.main)
        self.half(new, False, False, None)
        (self.main / "Readme").unlink()
        (self.main / "README").write_bytes(b"new\n")
        land.settle()
        self.assertEqual([x.name for x in self.main.iterdir() if x.name.lower() == "readme"], ["Readme"])
        self.holds("Readme", "old\n")
        self.clean()

    def test_what_he_changed_since_stays_his(self):
        for file in "web/page.txt", "deep/er/new.txt", "deep/er/his.txt":
            for index in (False, True):
                with self.subTest(file, index=index):
                    self.setUp()
                    head = self.judged(files=self.FILES)
                    self.half(self.composed(head), True, index, None)
                    (self.main / file).write_bytes(b"his\n")
                    code, said = self.kit("merge", "a")
                    self.holds(file, "his\n")
                    if file.endswith("his.txt"):
                        self.assertEqual(code, 0, said)
                    else:
                        self.assertEqual((code, file in said), (3, True), said)
                        self.holds("tests/old.txt", "old\n")

    @selftest.by_itself
    def test_a_git_that_may_still_be_at_work(self):
        """Its own, and one of his that waits for the message of a commit. Its lock is as old as can be, and no merge takes it."""
        for name, argv in ("its own", None), ("his", ["commit", "-q", "-a"]):
            with self.subTest(name):
                self.setUp()
                self.commit("a note", {"note.txt": "1\n"}, cwd=self.main)
                head = self.judged(files=self.FILES)
                new = self.composed(head)
                shared.told("update-ref", land.REF, new)
                if argv:
                    (self.main / "note.txt").write_bytes(b"2\n")
                one = self.begun(*argv or ("merge", "--ff-only", "-q", new), ref="" if argv else land.MAIN)
                there = self.locks()
                self.assertTrue(there)
                for lock in there:
                    os.utime(lock, (1, 1))
                with mock.patch.object(gits, "WAIT_S", 1):
                    said = self.stays(3, "git is at work in " if argv else "may still finish")
                self.assertIn(self.UNLOCK if argv else str(one.pid), said)
                self.assertEqual(self.locks(), there)
                self.ended(one, kill=not argv)
                self.merged()
                self.assertEqual((self.locks(), common.git("log", "-1", "--format=%s", "main^1")), ([], "his" if argv else "a note"))
                self.clean()

    def test_a_git_that_nobody_sees(self):
        """In a container, in WSL, or on another machine: his commit waits for its message. It keeps its lock, lands whole, and
        its index is no older than it. Begun just before the kit's git, after a cut-off merge, or after half of one."""
        for at in "land", "nothing yet", "the same file deleted", "files", "files and index", "it adds no file":
            with self.subTest(at):
                self.setUp()
                self.commit("a note", {"note.txt": "1\n"}, cwd=self.main)
                files = {"web/page.txt": "new\n"} if at == "it adds no file" else self.FILES
                head, real, his = self.judged(files=files), shared.git, []

                def begins():
                    (self.main / "note.txt").write_bytes(b"2\n")
                    if at == "the same file deleted":
                        (self.main / "tests/old.txt").unlink()
                    his.append(self.begun("commit", "-q", "-a"))

                def git(*args, **more):
                    if args[0] == "merge" and not his:
                        begins()
                    return real(*args, **more)
                if at != "land":
                    new = self.composed(head)
                    if at == "files and index":
                        self.half(new, True, True, None)
                    if at == "it adds no file":  # so `-a` takes in the whole of the merge
                        (self.main / "web/page.txt").write_bytes(b"new\n")
                    begins()
                    if at != "files and index":
                        self.half(new, at == "files", False, None)
                with mock.patch.object(shared, "git", git), mock.patch.object(gits, "living", lambda *_, **__: {}):
                    if at == "land":
                        code, said = self.kit("merge", "a")
                        self.assertEqual((code, "git is at work in " in said, self.UNLOCK in said), (3, True, True), said)
                    else:
                        said = self.stays(3, "git is at work in ")
                    self.assertEqual([x.name for x in self.locks()], ["index.lock"], said)
                self.ended(his[0], kill=False)
                self.assertEqual(common.git("log", "-1", "--format=%s", "main"), "his")
                self.assertNotIn("note.txt", common.git("status", "--porcelain", cwd=self.main))
                if at in ("files and index", "the same file deleted", "it adds no file"):  # his commit holds a part of the merge: his own doing
                    continue
                self.merged()
                self.holds("note.txt", "2\n")
                self.clean()

    def test_an_empty_lock_that_nobody_owns_goes_after_ten_minutes(self):
        """A merge killed before its first file leaves no other sign. Taken from a git that nobody sees, it loses him nothing:
        his commit fails, and he makes it again. A jump of the clock counts for five minutes."""
        for lives in (False, True):
            with self.subTest(lives=lives):
                self.setUp()
                self.commit("a note", {"note.txt": "1\n", ".gitattributes": "note.txt filter=slow\n"}, cwd=self.main)
                head, was, one = self.judged(files=self.FILES), self.tip(), None
                new = self.composed(head, was)
                self.half(new, False, False, None if lives else 0)
                if lives:  # it stands still where it has the lock and has written nothing in it
                    self.put("slow", "")
                    at = self.work.as_posix()
                    common.write(self.work / "clean", f"[ -z \"$HIS\" ] || {{ : > '{at}/landing'; {selftest.waits(at + '/slow')}; }}\ncat\n")
                    common.git("config", "filter.slow.clean", f"sh '{at}/clean'")
                    (self.main / "note.txt").write_bytes(b"2\n")
                    one = subprocess.Popen(["git", "commit", "-q", "-a", "-m", "his"], cwd=self.main, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, start_new_session=os.name != "nt", env={**os.environ, "HIS": "1"})
                    self.addCleanup(self.ended, one)
                    self.until((self.work / "landing").exists)
                lock, = self.locks()
                self.assertEqual(lock.stat().st_size, 0)
                with mock.patch.object(gits, "living", lambda *_, **__: {}):
                    for stood_s in (None, 0, 240):
                        if stood_s is not None:
                            self.aged(stood_s)
                        self.stays(3, "git is at work in ")
                        self.assertEqual(self.locks(), [lock])
                    self.aged(300)
                    code, said = self.kit("merge", "a")
                if lives and common.WIN:  # nobody can remove a file there that a living git has open: his commit lands whole, and the merge after it
                    self.assertEqual((code, "index.lock, and it cannot be removed" in said, self.locks()), (3, True, [lock]), said)
                    self.ended(one, kill=False)
                    self.assertEqual((one.returncode, common.git("log", "-1", "--format=%s", "main")), (0, "his"))
                    his = self.tip()
                    self.merged()
                    self.assertEqual(common.git("log", "-1", "--format=%P", "main").split(), [his])
                    self.holds("note.txt", "2\n")
                    self.clean()
                    continue
                self.assertEqual((code, "MERGED a" in said, "kit: removed worktrees/main/index.lock" in said), (0, True, True), said)
                if lives:
                    self.ended(one, kill=False)
                    self.assertNotEqual(one.returncode, 0)
                    self.assertEqual(common.git("log", "-1", "--format=%P", "main").split(), [was])  # his is not there
                    self.assertEqual(common.git("status", "--porcelain", cwd=self.main).strip(), "M note.txt")
                    self.holds("note.txt", "2\n")
                    common.git("commit", "-q", "-a", "-m", "his", cwd=self.main)
                self.clean()

    @selftest.by_itself
    def test_the_command_that_removes_a_lock(self):
        """One that stands for good, such as of a commit of his that was killed while he wrote its message."""
        self.judged()
        self.commit("a note", {"note.txt": "1\n"}, cwd=self.main)
        (self.main / "note.txt").write_bytes(b"2\n")
        one = self.begun("commit", "-q", "-a")
        lock, = self.locks()
        name = "worktrees/main/index.lock"  # as git has it: the main checkout is not the first worktree here

        def drop(*names, code, word):
            got, said = self.kit("drop", "--lock", *names)
            self.assertEqual((got, word in said), (code, True), said)
        drop(name, code=3, word="10 minutes")
        self.aged(600)
        with mock.patch.object(gits, "WAIT_S", 1):
            drop(name, code=3, word=f"kill {one.pid}")
        self.ended(one)
        self.assertTrue(lock.exists())
        os.utime(lock, (1, 1))  # another one, or changed since: it has not stood yet
        drop(name, code=3, word="10 minutes")
        self.aged(600)
        common.write(self.tree / ".git/kit-half/kept/1/Cargo.lock", "his")
        for odd in "kit-half/kept/1/Cargo.lock", "HEAD", "config", "refs/../index.lock", "../index.lock", lock.as_posix(), \
                "refs/..\\..\\Cargo.lock", "worktrees/..\\..\\index.lock", "refs\\heads\\main.lock", "refs/C:/Cargo.lock", "refs/.. /Cargo.lock":
            drop(name, odd, code=1, word="no lock of git")
        self.assertTrue(lock.exists())
        drop(name, code=0, word=f"kit: removed {name}")
        self.assertEqual([x.name for x in self.locks()], ["Cargo.lock"])
        shutil.rmtree(self.tree / ".git/kit-half")
        drop(name, code=0, word="not there")
        self.assertEqual(self.kit("drop")[0], 2)
        self.merged()
        self.holds("note.txt", "2\n")

    def test_it_took_the_lock_of_an_open_commit(self):
        """One that nobody sees, as in a container. It lands with an old index, and the line that was printed mends that."""
        self.judged()
        self.commit("a note", {"note.txt": "1\n"}, cwd=self.main)
        (self.main / "note.txt").write_bytes(b"2\n")
        one = self.begun("commit", "-q", "-a")
        with mock.patch.object(gits, "living", lambda *_, **__: {}):
            self.assertIn("first ask the owner whether a commit message is open", self.stays(3, "git is at work in "))
            self.aged(600)
            code, said = self.kit("drop", "--lock", "worktrees/main/index.lock")
        self.assertEqual((code, self.locks()), (0, []), said)
        self.ended(one, kill=False)
        self.assertEqual(common.git("log", "-1", "--format=%s", "main"), "his")
        self.merged()
        self.assertNotEqual(common.git("status", "--porcelain", cwd=self.main), "")
        self.assertEqual(self.paste(said.split("before the next one, run ")[1].splitlines()[0]).returncode, 0)
        self.clean()
        self.holds("note.txt", "2\n")
        self.assertEqual(common.git("show", "main:note.txt"), "2")

    def test_killed_by_the_time_limit(self):
        """It has said `error: ` before, for a file, and so do those that end by themselves. Its locks are looked for."""
        self.judged(files=self.FILES)
        real = shared.git

        def git(*args, **more):
            if args[0] != "merge":
                return real(*args, **more)
            common.write(self.tree / f".git/{land.MAIN}.lock", f"{args[-1]}\n")
            return subprocess.CompletedProcess(args, 124, "", "error: a filter\nstopped after 600 s")
        with mock.patch.object(shared, "git", git):
            code, said = self.kit("merge", "a")
        self.assertEqual(self.locks(), [], said)
        self.merged()
        self.clean()

    def test_the_list_of_who_lives_is_slow(self):
        """As on a machine that has just started: a look that takes longer than the wait is still followed by a second one."""
        for name, lives, code, word in ("nobody", {}, 0, "MERGED a"), ("a git elsewhere", {4711: "git gc"}, 3, "process 4711"):
            with self.subTest(name):
                self.setUp()
                self.judged()
                common.write(self.tree / f".git/{land.REF}.lock", "x")
                with mock.patch.object(gits, "living", lambda *_, **__: time.sleep(0.3) or lives), mock.patch.object(gits, "WAIT_S", 0.1), \
                        mock.patch.object(gits, "PAUSE_S", 0.1):
                    got, said = self.kit("merge", "a")
                self.assertEqual((got, word in said), (code, True), said)

    def test_the_other_lock_beside_the_refs(self):
        """git takes `packed-refs.lock` after that of a ref it deletes: an older one, or one beside a ref it writes, is another
        git's."""
        ref, packed = self.tree / f".git/{land.REF}.lock", self.tree / ".git/packed-refs.lock"
        for text, older_s, left in ("", 0, []), ("", 5, [packed]), ("x", 0, [packed]):
            with self.subTest(text=text, older_s=older_s):
                packed.unlink(missing_ok=True)
                common.write(ref, text)
                packed.touch()
                at = ref.stat().st_mtime_ns
                os.utime(packed, ns=(at, at - older_s * 10 ** 9))
                with mock.patch.object(gits, "living", lambda *_, **__: {}):
                    gits.past(land._ref_locks, where=self.tree)
                self.assertEqual(self.locks(), left)

    def test_gits_that_have_nothing_to_do_with_it(self):
        """A merge of another project with this kit, and his look at the commit: neither holds this one up."""
        head = self.judged(files=self.FILES)
        new = self.composed(head)
        self.half(new, True, False, None)
        lives = {7: f"git update-ref {land.REF} {head}", 8: f"git merge --ff-only -q {head}", 9: f"git show {new}", 10: f"git update-ref -d {land.REF}"}
        with mock.patch.object(gits, "living", lambda *_, **__: lives), mock.patch.object(gits, "WAIT_S", 0):
            self.merged()
        self.clean()

    def test_the_locks_a_killed_git_leaves(self):
        """As a real kill leaves them (`test_real.py` does it), of now, or of a day that has not come. Those of a merge that
        was cut off go; others are named with the line that helps, and it does."""
        ref, main = f"{land.REF}.lock", f"{land.MAIN}.lock"
        for name, cut, locks in [
                ("the ref is written", False, {ref: "x"}), ("the ref is deleted", True, {ref: "", "packed-refs.lock": "", "packed-refs.new": "x"}),
                ("the files", True, {"index.lock": ""}), ("the index", True, {"index.lock": "half of one"}), ("the old place", True, {"ORIG_HEAD.lock": "OLD"}),
                ("main", True, {"HEAD.lock": "", main: "NEW"}), ("not a merge's", False, {"HEAD.lock": "", main: "x"}),
                ("not this merge's", True, {"HEAD.lock": "", main: "OLD"}), ("not this one's old place", True, {"ORIG_HEAD.lock": "x"}),
                ("not a merge's either", False, {"index.lock": ""})]:
            for late_s in (0, 86400):
                with self.subTest(name, late_s=late_s):
                    self.setUp()
                    head = self.judged(files=self.FILES)
                    new = self.composed(head)
                    if cut:
                        self.half(new, True, "index.lock" not in locks, None)
                    own = half.own_git()
                    for file, text in locks.items():
                        at = (self.tree / ".git" if "refs" in file else own) / file
                        common.write(at, {"OLD": f"{self.tip()}\n", "NEW": f"{new}\n"}.get(text, text))
                        os.utime(at, (time.time() + late_s,) * 2)
                    if name.startswith("not"):
                        said = self.stays(3, "git is at work")
                        self.assertEqual(len(self.locks()), len(locks))
                        self.unlock(said)
                    self.merged()
                    self.assertEqual((self.locks(), (self.tree / ".git/packed-refs.new").exists()), ([], False))
                    self.clean()

    def test_a_lock_that_comes_once_it_has_landed(self):
        """The merge stands with its record. What is left to do is the next one's, and that one names the lock."""
        self.judged(), self.judged("b")
        lock, real = self.tree / ".git/packed-refs.lock", land.forget

        def late():
            lock.touch()
            real()
        with mock.patch.object(land, "forget", late):
            code, said = self.kit("merge", "a")
        self.assertEqual((code, self.state(), self.record("a/merged.json")["head"]), (0, "merged", self.at()), said)
        self.unlock(self.stays(3, f"If that lasts over 10 minutes: {self.UNLOCK}packed-refs.lock", name="b"))
        self.merged("b")
        self.clean()

    def test_who_lives_cannot_be_asked(self):
        self.judged()
        lock, run = self.tree / f".git/{land.REF}.lock", common.run
        common.write(lock, "x")
        for fails in ({"return_value": subprocess.CompletedProcess([], 1, "", "no such program")},
                      {"side_effect": FileNotFoundError(2, "no such program")}):
            asked = mock.Mock(**fails)
            with mock.patch.object(common, "run", lambda args, *a, **k: (asked if args[0] in ("ps", "powershell") else run)(args, *a, **k)):
                said = self.stays(3, f"(no such program), so nobody knows whether a git is at work. If that lasts over 10 minutes: {self.UNLOCK}{land.REF}.lock")
                self.assertTrue(lock.exists())
                self.unlock(said)  # there too: it has stood long enough
            common.write(lock, "x")
        self.merged()

    def test_which_processes_may_hold_a_lock(self):
        for line, holds in [
                ("git commit -a", True), ("/usr/bin/git merge x", True), ("(git)", True), ("git", True), ("git -c a.b=c gc --auto", True),
                ("/usr/libexec/git-core/git-receive-pack /srv/x", True), ("git commit -m git daemon", True), ("git -C /x cat-file", True),
                ("git cat-file --batch", False), ("/usr/bin/git -c a.b=c --no-pager cat-file --batch", False),
                ('"C:\\Program Files\\Git\\cmd\\git.exe" fsmonitor--daemon run', False), ("git daemon --base-path=/x", False)]:
            self.assertEqual(gits._git(["7", "S", line]), holds, line)
        for line, holds in [("vim .git/config", False), ("python3 digit.py", False), ("gitk --all", False), ("zsh -c x=$(git log -3); sleep 600", False),
                            ("-bash -c (git gc)", False), ("/bin/sh /srv/git x", False), ("sh", False), ("/srv/sh/git gc", True), ("ssh-agent /usr/bin/git gc", True)]:
            self.assertEqual(gits._git(["7", "S", line]), os.name == "nt" or holds, line)  # there only git's own names are asked for
        self.assertEqual(gits._git(["7", "Z", "git gc"]), os.name == "nt")

    def test_a_commit_of_his_right_after_it(self):
        head, real = self.judged(files=self.FILES), shared.git

        def git(*args, **more):
            done = real(*args, **more)
            if args[0] == "merge":
                self.commit("his", {"his.txt": "his\n"}, cwd=self.main)
            return done
        with mock.patch.object(shared, "git", git):
            rec = self.merged()
        self.assertEqual((common.git("rev-parse", "main^1"), rec["head"]), (rec["merge"], head))
        self.holds("web/page.txt", "new\n")
        self.clean()

    @unittest.skipUnless(os.name == "nt", "elsewhere an open file can be replaced")
    def test_a_file_another_program_holds_open(self):
        self.judged(files={"a.txt": "x\n", "web/page.txt": "new\n", "z.txt": "x\n"})
        with open(self.main / "web/page.txt", "rb"):
            self.stays(3, "git did not take the merge")
        self.clean()
        self.merged()
        self.clean()


class Hooks(Merging):
    HOOK = """from pathlib import Path
def before_merge(batch, tree):
    runs = Path({runs!r}); runs.write_text(runs.read_text() + batch["id"] if runs.exists() else batch["id"])
    print("noise")
    {body}
"""

    def hook(self, body: str) -> None:
        self.profile(self.HOOK.format(runs=str(self.work / "runs"), body=body))

    def runs(self) -> str:
        return (self.work / "runs").read_text("utf-8")

    def test_its_files_go_into_the_merge_commit(self):
        self.commit("docs", {"docs/log.md": "1\n", "docs/gone.md": "x\n"}, cwd=self.main)
        self.hook('(tree / "docs/log.md").write_text("1\\na\\n"); (tree / "docs/gone.md").unlink(); (tree / "docs/n w.md").write_text("x"); '
                  '(tree / "left.txt").write_text("x"); return ["docs/log.md", "docs/gone.md", str(Path("docs", "n w.md"))]')
        self.judged()
        (self.main / "docs/log.md").write_bytes(b"his\n")
        self.stays(3, "in what this merge writes: docs/log.md")
        self.holds("docs/log.md", "his\n")
        (self.main / "docs/log.md").write_text("1\na\n")  # the same as the hook's: git itself would take it
        common.git("add", "docs/log.md", cwd=self.main)
        self.stays(3, "in what this merge writes: docs/log.md")
        common.git("reset", "-q", cwd=self.main)
        (self.main / "docs/log.md").write_bytes(b"his\n")
        common.git("update-index", "--assume-unchanged", "docs/log.md", cwd=self.main)  # `git status` is silent
        self.stays(3, "in what this merge writes: docs/log.md")
        self.holds("docs/log.md", "his\n")
        common.git("update-index", "--no-assume-unchanged", "docs/log.md", cwd=self.main)
        (self.main / "a").mkdir()
        (self.main / "a/x.txt").write_bytes(b"his\n")
        self.assertEqual(self.runs(), "aaa")
        self.stays(3, "in what this merge writes: a/x.txt")
        self.assertEqual(self.runs(), "aaa")  # known before the hook, so it does not run
        shutil.rmtree(self.main / "a")
        common.git("checkout", "-q", "docs/log.md", cwd=self.main)
        rec = self.merged()
        self.assertEqual(self.runs(), "aaaa")
        self.holds("docs/log.md", "1\na\n")
        self.assertEqual(common.git("diff", "--no-renames", "--name-only", "main^1", "main").splitlines(),
                         ["a/x.txt", "docs/gone.md", "docs/log.md", "docs/n w.md"])
        self.assertEqual(len(common.git("rev-parse", "main^@").split()), 1)
        self.assertIsNone(rec["after_error"])
        self.clean()

    def on(self) -> tuple:
        """What the main checkout stands at, and what is in it."""
        files = {p.relative_to(self.main).as_posix(): p.read_bytes() for p in self.main.rglob("*") if p.is_file()}
        return common.git("rev-parse", "--symbolic-full-name", "HEAD", cwd=self.main), common.git(
            "rev-parse", "HEAD", cwd=self.main), common.git("status", "--porcelain", cwd=self.main), files

    def back(self) -> None:
        common.git("switch", "-q", "main", cwd=self.main)
        common._on_main.cache_clear()

    def test_he_switches_the_branch_while_it_works(self):
        """git moves whatever is checked out there: that is asked right before it begins."""
        for name, argv in ("idea", ["-c", "idea"]), ("older", ["older"]), ("a detached HEAD", ["--detach"]):
            with self.subTest(name):
                self.setUp()
                self.commit("one more", {"more.txt": "x"}, cwd=self.main)
                common.git("branch", "older", "main~1")
                self.judged(files=Edits.FILES)
                self.hook(f'import subprocess; len(runs.read_text()) > 1 or subprocess.run(["git", "switch", "-q", *{argv!r}], '
                          f'cwd={str(self.main)!r}, check=True)')
                tip, want = self.tip(), "HEAD" if "HEAD" in name else f"refs/heads/{name}"
                there = common.git("rev-parse", "older" if name == "older" else "main")
                code, said = self.kit("merge", "a")
                self.assertEqual((code, f"stands at {name}: {self.way(self.main, 'HEAD' in name)}" in said), (3, True), said)
                self.assertEqual((self.tip(), self.on()[:3]), (tip, (want, there, "")))
                self.assertFalse((self.work / "a/merged.json").exists())
                self.assertIsNone(shared.sha(land.REF))
                self.back()
                self.merged()
                self.clean()

    def test_main_is_not_checked_out_when_it_begins(self):
        """Not now, and the way that is named is one git takes. The main tree is then where `main` belongs."""
        def git(*args, at=None, check=True):
            done = shared.git(*args, cwd=at or self.tree)
            self.assertTrue(not check or not done.returncode, done.stderr)

        def ahead():
            git("commit", "-q", "--allow-empty", "-m", "his")
            (self.tree / "web/page.txt").write_bytes(b"his\n")
            git("commit", "-q", "-a", "-m", "his page")

        def itself():
            """In the middle of something with `main`: git gives it to no other worktree then."""
            (self.main / "web/page.txt").write_bytes(b"idea's\n")
            git("commit", "-q", "-a", "-m", "idea's page", at=self.main)
            git("switch", "-q", "main", at=self.main)
            self.commit("once more", {"web/page.txt": "main's own\n"}, cwd=self.main)

        def lost():
            git("worktree", "add", "-q", self.wt / "other", "main")
            shutil.rmtree(self.wt / "other")

        def elsewhere():
            common.main_checkout()
            git("switch", "-q", "main", at=self.tree)

        def patch():
            ahead()
            git("format-patch", "-q", "-1", "-o", self.work, "main")
            git("am", *self.work.glob("*.patch"), check=False)

        def detached(*argv):
            """What he resolves there, and what he commits after it, is on no branch."""
            git("switch", "-q", "--detach")
            ahead()
            git(*argv, "main", check=False)

        off = "a detached HEAD"
        for name, change, where, what in [
                ("another branch", lambda: None, "trunk", ""),
                ("a detached HEAD", lambda: git("switch", "-q", "--detach"), off, ""),
                ("a detached HEAD, the name taken", lambda: (git("switch", "-q", "--detach"), git("branch", "was-detached", "main~1")), off, ""),
                ("a bisect", lambda: git("bisect", "start", "HEAD", "HEAD~2"), off, ""),
                ("a rebase", lambda: (ahead(), git("rebase", "main", check=False)), off, "rebase"),
                ("a merge", lambda: (ahead(), git("merge", "main", check=False)), "trunk", "merge"),
                ("a merge on a detached HEAD", lambda: detached("merge"), off, "merge"),
                ("a rebase on a detached HEAD", lambda: detached("rebase"), off, "rebase"),
                ("patches by mail", patch, "trunk", "am"),
                ("a rebase of main itself", lambda: (itself(), git("rebase", "idea", at=self.main, check=False)), off, "rebase"),
                ("main itself, by patches", lambda: (itself(), git("rebase", "--apply", "idea", at=self.main, check=False)), off, "rebase"),
                ("a bisect of main itself", lambda: (itself(), git("bisect", "start", "HEAD", "HEAD~2", at=self.main)), off, ""),
                ("its folder is lost", lost, "trunk", "prune"),
                ("another worktree has it now", elsewhere, "idea", "now")]:
            with self.subTest(name):
                self.setUp()
                self.judged()
                self.commit("its page", {"web/page.txt": "main's\n"}, cwd=self.main)
                if what == "now":
                    common.main_checkout()  # known before he switches
                git("switch", "-q", "-c", "idea", at=self.main)
                change()
                if what != "now":
                    common._on_main.cache_clear()
                self.addCleanup(common._on_main.cache_clear)
                place = self.main if "itself" in name or what == "now" else self.tree
                nameless = where == off and (what != "rebase" or "HEAD" in name)
                free = "was-detached-2" if "taken" in name else "was-detached"
                there, to_main = f'git -C "{place.as_posix()}"', self.way(place, nameless).replace("was-detached", free)
                way, lines = {"": (to_main, to_main.split(", then ")), "now": (f"main is checked out in {self.tree.as_posix()} now", []),
                              "prune": (f"tell the owner: the folder that had `main` is gone. In a terminal they run {there} worktree prune, which drops the staged work of every worktree whose folder is away just now; then {to_main}", [f"{there} worktree prune; {to_main}"])}.get(
                    what, (f"end the {what} ({there} {what} --continue, once it is resolved), then {to_main}", [f"{there} {what} --continue", *to_main.split(", then ")]))
                goes_on = bool(lines) and "continue" in lines[0]
                if goes_on:
                    (place / "web/page.txt").write_bytes(b"both, resolved\n")
                    git("add", "web/page.txt", at=place)
                tip = self.tip()
                code, said = self.kit("merge", "a")
                self.assertEqual((code, self.tip(), (self.work / "a/merged.json").exists()), (3, tip, False), said)
                self.assertIn(f"{place.as_posix()} stands at {where}: {way}", said.replace("\\", "/"))
                self.assertNotIn("abort", said)  # it drops what he has resolved
                first = io.StringIO()  # the lock is asked before all that, and says the same
                with contextlib.redirect_stdout(first):
                    self.assertEqual(core_change.first(["a"]), 3)
                self.assertIn(first.getvalue().strip(), said)
                self.assertIn("NOT NOW a: ", first.getvalue())
                late = None
                if nameless and not goes_on:  # he has read it, and goes on working there
                    (place / "late.txt").write_text("x")
                    git("add", "late.txt", at=place), git("commit", "-q", "-m", "late", at=place)
                    late = shared.sha("HEAD", place)
                with mock.patch.dict(os.environ, {"GIT_EDITOR": "true"}):
                    for line in lines:
                        done = self.paste(line)
                        self.assertEqual(done.returncode, 0, (line, done.stderr))
                if late:
                    self.assertEqual(common.git("branch", "--contains", late, "--format=%(refname:short)"), free)
                if goes_on:
                    self.assertTrue(common.git("log", "--branches", "-1", "--format=%h", "-Sboth, resolved", "-m", "--", "web/page.txt"))
                common._on_main.cache_clear()
                self.merged()

    def test_main_is_not_checked_out_and_a_merge_has_no_record(self):
        self.judged()
        with mock.patch.object(merge, "_record", side_effect=Killed), self.assertRaises(Killed):
            self.kit("merge", "a")
        common.git("switch", "-q", "-c", "idea", cwd=self.main)
        common._on_main.cache_clear()
        self.addCleanup(common._on_main.cache_clear)
        code, said = self.kit("merge", "a")
        self.assertEqual((code, f"stands at trunk: {self.way(self.tree)}" in said, (self.work / "a/merged.json").exists()), (3, True, False), said)
        self.back()
        self.merged()
        self.clean()

    def test_the_commit_is_as_young_as_its_landing(self):
        """The hook may have taken minutes."""
        self.hook("import time; time.sleep(1.5); runs.with_name('end').write_text(str(int(time.time())))")
        self.judged()
        rec = self.merged()
        self.assertGreaterEqual(int(common.git("log", "-1", "--format=%ct", rec["merge"])), int((self.work / "end").read_text()))

    def test_he_switches_in_the_very_moment_git_begins(self):
        """It is said, and no file is touched after it. `beside` has a commit that `main` lacks: git refuses there."""
        for name, argv, late in ("idea", ["-c", "idea"], False), ("idea", ["-c", "idea"], True), ("a detached HEAD", ["--detach"], False), \
                ("a detached HEAD", ["--detach"], True), ("beside", ["beside"], False):
            with self.subTest(name, late=late):
                self.setUp()
                self.judged(files=Edits.FILES)
                common.git("worktree", "add", "-q", "-b", "beside", self.wt / "b", "main")
                self.commit("beside", {"beside.txt": "x"}, cwd=self.wt / "b")
                common.git("worktree", "remove", self.wt / "b")
                tip, real, seen = self.tip(), shared.git, []

                def git(*args, **more):
                    if args[0] != "merge" or seen:
                        return real(*args, **more)
                    common.git("switch", "-q", *argv, cwd=self.main)
                    done = real(*args, **more)
                    seen.append(self.on())
                    return done
                with mock.patch.object(shared, "git", git):
                    code, said = self.kit("merge", "a")
                self.assertEqual((code, self.tip(), self.on()), (3, tip, seen[0]), said)
                self.assertFalse((self.work / "a/merged.json").exists())
                if name == "beside":
                    self.assertIn(f"stands at beside: {self.way(self.main)}", said)
                else:
                    self.assertIn(f"{name} got this merge, main did not", said)
                    got = self.commit("his", {"his.txt": "x"}, cwd=self.main) if late else common.git("rev-parse", "HEAD", cwd=self.main)
                    back = said.replace("\\", "/").split("To take it back: ")[1].split("; fix: ")[0].split(", then ")
                    self.assertEqual(", then ".join(back[:-1]), self.way(self.main, name != "idea"), said)
                    codes = [self.paste(line).returncode for line in back]
                    self.assertEqual(any(codes), late, codes)
                    if name == "idea":  # a commit he has made there since stays on it
                        self.assertEqual(common.git("rev-parse", "idea"), got if late else tip)
                    else:
                        self.assertEqual(shared.sha("refs/heads/was-detached"), got if late else None)
                self.back()
                self.merged()
                self.clean()

    def test_a_drop_beside_it(self):
        """One of the two gives way, and says so."""
        self.hook(f"import common; from branch import cli\n    try: code = cli.main(['drop', 'a', '--keep-branch', 'x'])\n"
                  f"    except common.Refused as e: code = e.code\n    common.write({str(self.work / 'code')!r}, str(code))")
        self.judged()
        self.merged()
        self.assertEqual((common.read(self.work / "code"), self.record("a/closed.json"), self.state()), ("3", None, "merged"))
        self.judged("b")
        self.assertEqual(self.kit("drop", "b", "--keep-branch", "x")[0], 0)  # and first the drop
        self.assertIn("b is closed", self.kit("merge", "b")[1])
        self.profile("")
        self.judged("c")
        real, looks = shared.need, []

        def need(*args):
            found = real(*args)
            looks.append(1)
            if len(looks) == 2:
                self.merged("c")  # in between its look and its lock
            return found
        with mock.patch.object(drop.shared, "need", need):
            self.assertEqual(self.kit("drop", "c")[0], 0)
        self.assertEqual(self.record("c/closed.json")["as"], "merged")

    def test_judged_again_before_it_lands(self):
        """What is said against it while the hook works stops it; a review that comes then is written down as one."""
        for name, how, argv, code, word in [
                ("review", {}, [], 1, "review 2 asks for changes"), ("gate", {}, [], 1, "its gate is NEW-RED"),
                ("fine", {"review": None}, ["--unreviewed", "nobody there", "--words", "let a in"], 3, "its review has changed")]:
            with self.subTest(name):
                self.setUp()
                self.typed("let a in", 1, "`a` waits: nobody has reviewed it.")
                head = self.judged(**how)
                late = self.work / "a/review-2.json"
                self.review("a", 2, "ready" if name == "fine" else "changes")
                if name == "gate":
                    late.unlink()
                    late = self.work / f"ci/{head[:8]}.json"
                    green = late.read_bytes()
                    self.gate(head, verdict="NEW-RED")
                text = late.read_bytes()
                late.write_bytes(green) if name == "gate" else late.unlink()
                self.hook(f"Path({str(late)!r}).write_bytes({text!r})")
                self.stays(code, word, *argv)
                self.assertIsNone(shared.sha(land.REF))
                if name == "fine":
                    self.assertEqual((self.merged()["review"], self.record("a/merged.json")["unreviewed"]), (2, None))

    def test_an_error_merges_nothing(self):
        for body, said in ("raise ValueError('no row')", "before_merge: ValueError: no row"), ("raise SystemExit(0)", "SystemExit"), \
                ("return ['not there']", "not there"), ("return ['../../x']", "x"), ("return 1/0 +", "SyntaxError"):
            with self.subTest(body):
                self.setUp()
                self.judged()
                self.hook(body)
                self.stays(1, said)

    def test_the_place_it_works_in_is_cleaned_and_nothing_else_is(self):
        bench = self.wt / ".merge"
        self.hook('assert not (tree / "left").exists(); (tree / "left").mkdir(); (tree / "left/x").write_text("x"); '
                  '(tree / "web/page.txt").write_text("changed")')
        self.judged("a"), self.judged("b"), self.judged("c")
        self.merged("a")
        self.assertEqual(sorted(os.listdir(bench / "left")), ["x"])
        shared.link(self.shared, bench / "left/linked")
        self.merged("b")
        self.holds("web/page.txt", "page\n")
        # without its `.git` the folder belongs to whatever repository lies around it
        common.run(["git", "init", "-q", self.wt], 60)
        (self.wt / "his.txt").write_text("his", encoding="utf-8")
        (bench / ".git").unlink()
        shared.link(self.shared, bench / "linked")
        self.merged("c")
        self.assertTrue((self.wt / "his.txt").exists() and (self.shared / "pkg.txt").exists())
        self.assertEqual(self.runs(), "abc")
        (bench / ".git").unlink()
        common.run(["git", "init", "-q", bench], 60)  # somebody's own
        self.judged("d")
        self.stays(1, "is a repository of its own", name="d")
        self.assertTrue((bench / "left/x").exists())

    def test_the_place_it_works_in_lies_in_a_lane_and_lost_its_git(self):
        """git takes it for a folder of that lane then, of the very same repository: cleaning it would clean his work."""
        self.hook("pass")
        self.judged("a"), self.judged("b")
        self.merged("a")
        common.git("worktree", "add", "-q", "-b", "his", self.wt / "his", "main")
        shutil.move(self.wt / "his/.git", self.wt / ".git")
        common.git("worktree", "repair", self.wt)
        common.write(self.wt / "web/page.txt", "his\n")
        (self.wt / ".merge/.git").unlink()
        self.assertEqual(Path(common.git("rev-parse", "--show-toplevel", cwd=self.wt / ".merge")).resolve(), self.wt)
        self.merged("b")
        self.assertEqual(((self.wt / "web/page.txt").read_text("utf-8"), self.runs()), ("his\n", "ab"))

    def test_main_moves_while_it_works(self):
        for once in (True, False):
            with self.subTest(once=once):
                self.setUp()
                move = (f'import subprocess; len(runs.read_text()) > {1 if once else 99} or subprocess.run(["git", "commit", '
                        f'"-q", "--allow-empty", "-m", "moved"], cwd={str(self.main)!r})')
                self.judged()
                self.hook(move)
                if once:
                    self.merged()
                    self.assertEqual((self.runs(), common.git("log", "-1", "--format=%s", "main^1")), ("aa", "moved"))
                else:
                    code, said = self.kit("merge", "a")
                    self.assertEqual((code, self.runs()), (3, "aaa"), said)
                    self.assertFalse(shared.in_main(self.at()) or (self.work / "a/merged.json").exists())
                self.clean()

    def test_after_the_merge(self):
        """Its error is noted, the merge stands, and it runs again when the merge is asked for again."""
        self.profile("import common, os\ndef after_merge(batch):\n    with common.lock('merge', 0): pass\n"
                     f"    if os.path.exists({str(self.work / 'locked')!r}): raise OSError('the vault is locked')\n"
                     f"    with open({str(self.work / 'ran')!r}, 'a') as f:\n        f.write(batch['state'])\n")
        self.put("locked", "x")
        self.judged()
        self.assertEqual(self.merged()["after_error"], "after_merge: OSError: the vault is locked")
        self.merged()
        self.put("locked", None)
        self.assertIsNone(self.merged()["after_error"])
        self.merged()
        self.assertEqual((self.work / "ran").read_text("utf-8"), "merged")
        self.judged("b")
        real = merge._after
        with mock.patch.object(merge, "_after", lambda x: None):
            self.assertEqual(self.merged("b")["after_error"], merge.WAITS)  # killed while it ran
        self.assertIs(real, merge._after)
        self.assertIsNone(self.merged("b")["after_error"])
        self.put("locked", "x")  # the tick closes a merged batch whatever its hook said
        self.judged("c")
        self.assertIn("locked", self.merged("c")["after_error"])
        self.assertEqual(self.kit("drop", "c")[0], 0)
        self.assertIn("locked", self.merged("c")["after_error"])
        self.put("locked", None)
        was = self.tip()
        self.assertIsNone(self.merged("c")["after_error"])
        self.assertEqual((self.state("c"), self.record("c/closed.json")["merged"]), ("closed", self.record("c/merged.json")))
        self.assertIn("c is closed", self.kit("merge", "c")[1])
        self.assertEqual((self.tip(), (self.work / "ran").read_text("utf-8")), (was, "mergedmergedclosed"))

    def test_after_the_merge_and_a_drop_meanwhile(self):
        """The drop began before the hook was through: the record it ends with is the one of now."""
        self.profile("def after_merge(batch): pass\n")
        self.judged()
        with mock.patch.object(merge, "_after", lambda x: None):
            self.merged()
        real = drop._remove
        with mock.patch.object(drop, "_remove", lambda *a: (real(*a), merge._after("a"))[0]):
            self.assertEqual(self.kit("drop", "a")[0], 0)
        self.assertIsNone(self.record("a/closed.json")["merged"]["after_error"])


if __name__ == "__main__":
    unittest.main()
