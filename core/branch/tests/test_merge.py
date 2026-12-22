"""`kit merge`: only a judged commit goes into `main`, whole or not at all, and never over the owner's open edits."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import common
from branch import drop, land, merge, merge_gate, shared
from scratch import DAY, HERE, REPORT, Working


NOISE = ("noise", "kit: ")  # what a hook prints goes to stderr, as the kit's own remarks do

# as `gate_core.py` does it, where `core/gate/` is not there
ENDED = SimpleNamespace(live=lambda path, text: False, ended=lambda folder, path: common.read(path)["run"] ==
                        common.read(folder / "gate.pid").split()[-1])


class Killed(BaseException):
    """As if the process had ended there: no `except` of the kit sees it."""


class Merging(Working):
    def judged(self, name="a", files=None, level="full", review="ready", gate=None, **more) -> str:
        """A batch with one commit, gated and reviewed there: its head."""
        common.git("worktree", "add", "-q", "-b", name, self.wt / name, "main")
        self.batch(name)
        head = self.commit(name, files or {f"{name}/x.txt": "x\n"}, cwd=self.wt / name)
        self.put(f"{name}/report.md", REPORT)
        self.put(f"{name}/ready.json", {"id": name, "base": self.tip(), "head": head, "round": 1, "needs_yes": [],
                                        "at": shared.now()})
        self.level(name, level=level, **more)
        self.gate(head, **(gate or {}))
        if review:
            self.review(name, 1, review)
        return head

    def level(self, name="a", **more) -> None:
        self.put(f"{name}/level.json", {"head": common.git("rev-parse", name), "level": "full", "fixed": False, "why": [],
                                        "tests_edited": [], "tests_gone": [], "raised": None, "lowered": None, **more})

    def gate(self, head: str, **more) -> None:
        self.put(f"ci/{head[:8]}.json", {**json.loads((HERE / "gate-green.json").read_text("utf-8")), "sha": head,
                                         "at": time.time(), **more})

    def review(self, name: str, n: int, verdict: str, head=None) -> None:
        self.put(f"{name}/review-{n}.json", {"id": name, "n": n, "head": head or common.git("rev-parse", name),
                                             "level": "full", "verdict": verdict, "file": f"review-{n}.md",
                                             "at": shared.now()})

    def profile(self, text: str) -> None:
        self.commit("the hooks", {".kit/profile.py": text}, cwd=self.main)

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
        self.assertEqual((code, [x for x in said.splitlines() if not x.startswith(NOISE)]), (0, [f"MERGED {name} {rec['merge'][:12]}"]), said)
        self.assertTrue(shared.in_main(rec["merge"]) and shared.in_main(rec["head"]))
        self.assertIsNone(shared.sha(land.REF))
        return rec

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
        head = self.built(files={"a/x.txt": "x\n", "a b/ü.txt": "y\n"})
        self.assertEqual(self.kit("ready", "a")[0], 0)
        self.until(lambda: self.state() == "checking" and self.record("a/gate.json")["exit"] == 0)
        self.put("r.md", "fine")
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
        self.assertEqual(common.git("rev-parse", "main", "main^1", "main^2").split(), [rec["merge"], before, head])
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

    def test_what_is_not_judged_is_not_merged(self):
        def move():
            self.commit("more", {"a/y.txt": "y"}, cwd=self.wt / "a")

        def gone_branch():
            common.git("worktree", "remove", self.wt / "a"), common.git("branch", "-D", "a")
        self.head, gone = self.judged(), {"tests_gone": ["test_x"]}
        records = {p: p.read_text("utf-8") for x in ("a/*", "ci/*.json") for p in self.work.glob(x)}
        for name, change, argv, code, said in [
                ("another commit asked for", None, ["--head", "1234567890"], 1, "not at 1234567890"),
                ("a word for a commit", None, ["--head", "main"], 1, "not at main"),
                ("never ready", lambda: self.put("a/ready.json", None), [], 1, "nothing was ready"),
                ("no gate", lambda: self.gate(self.head) or self.put(f"ci/{self.head[:8]}.json", None), [], 1,
                 "no gate at all; fix: kit check a"),
                ("a red one", lambda: self.gate(self.head, verdict="NEW-RED"), [], 1, "its gate is NEW-RED"),
                ("a part of one", lambda: self.gate(self.head, mode="parts"), [], 1, "is an --parts run"),
                ("another commit's", lambda: self.gate(self.head, sha=self.shas[0]), [], 1, "not the head"),
                ("no level", lambda: self.put("a/level.json", None), [], 1, "no review level"),
                ("another commit's level", lambda: self.level(head=self.shas[0]), [], 1, "no review level"),
                ("no review", lambda: self.put("a/review-1.json", None), [], 1, "--unreviewed"),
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
                ("no yes to it", lambda: self.level(**gone) or self.put("a/report.md", REPORT + "- test_x -> none: old\n"),
                 [], 1, "kit owner yes tests-a"),
                ("no yes to one that only `kit ready` found", lambda: self.put("a/ready.json", {
                    **self.record("a/ready.json"), "needs_yes": ["test_y"]}), [], 1, "without his yes: test_y"),
                ("a queued batch", lambda: self.batch("a", tree=None), [], 1, "a is queued"),
                ("the branch moved", move, [], 1, "is what was ready; fix: kit ready a"),
                ("the branch is gone", gone_branch, [], 1, "the branch a is gone; fix: git branch a ")]:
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
                self.assertIn("a branch a already" if new[0] in argv else "lost its batch.json", said)
        self.assertEqual((shared.sha("a"), (self.wt / "a").exists()), (head, True))

    def test_what_may_go_in(self):
        gone = {"tests_gone": ["test_x", "test_y"]}
        named = REPORT + "- `test_x` -> none: old\n- test_y -> test_z\n"
        for name, how, change, argv, want in [
                ("a known red", {"gate": {"verdict": "KNOWN-RED", "mode": "all"}}, None, [], {"gate": "KNOWN-RED"}),
                ("quick needs no review", {"level": "quick", "review": None}, None, [], {"review": None, "unreviewed": None}),
                ("on his word", {"review": None}, None, ["--unreviewed", "no\nreviewer"], {"unreviewed": "no reviewer"}),
                ("a removed test with his yes", gone, lambda: self.put("a/report.md", named) or self.put(
                    "kit/owner.json", {"yes": {"tests-a": {"covers": ["test_x"]}}}), [], {}),
                ("edited tests are listed", {"tests_edited": ["t.py"]}, None, [], {"tests_edited": ["t.py"]})]:
            with self.subTest(name):
                self.setUp()
                self.judged(**how)
                if change:
                    change()
                self.assertLessEqual(want.items(), self.merged("a", *argv).items())
                self.clean()

    def test_a_conflict_is_the_builder_s(self):
        self.judged(files={"web/page.txt": "one\n"})
        head = self.commit("main's", {"web/page.txt": "two\n"}, cwd=self.main)
        (self.main / "web/page.txt").write_bytes(b"his\n")  # he hears of the conflict all the same
        self.stays(1, "a conflicts with main in web/page.txt; fix: in its lane, git merge main, then kit ready a")
        rec = self.record("a/conflict.json")
        self.assertEqual((rec["main"], rec["files"], self.state()), (head, ["web/page.txt"], "conflict"))
        common.git("checkout", "-q", "web/page.txt", cwd=self.main)
        self.commit("back", {"web/page.txt": "page\n", ".gitattributes": "log.md merge=union\n", "log.md": "1\n"}, cwd=self.main)
        self.merged()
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

    def test_a_merge_made_by_hand(self):
        def by_hand(*how):
            common.git("merge", "-q", *how, "a", cwd=self.main)
            if "--squash" not in how:
                self.commit("later", {"later.txt": "x"}, cwd=self.main)
        for name, do, code in [
                ("a merge", lambda: by_hand("--no-ff", "-m", "by hand"), 0),
                ("one that was never ready", lambda: (self.put("a/ready.json", None), by_hand("--no-ff", "-m", "x")), 0), ("a fast-forward", lambda: by_hand("--ff-only"), 0),
                ("its branch tidied up", lambda: (by_hand("--no-ff", "-m", "x"), common.git("worktree", "remove", self.wt / "a"),
                                                  common.git("branch", "-D", "a")), 0),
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
            common.git("worktree", "add", "-q", "-b", name, self.wt / name, head)  # `c` lies before its base
            self.batch(name, base=base)
        self.stays(1, "b stands at", name="b")
        common.git("merge", "-q", "--no-ff", "-m", "by hand", "a", cwd=self.main)
        for name in "bc":
            for argv in [], ["--head", head]:
                with self.subTest(name, argv=argv):
                    self.stays(1, f"{name} has no commit of its own", *argv, name=name)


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
                                       git("rm", "-q", ".gitignore")), None)]:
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

    def test_a_file_that_changes_its_kind_or_its_case(self):
        self.commit("more", {"kind": "a file\n", "Name.txt": "x\n", "dir/f": "f\n"}, cwd=self.main)
        lane = self.wt / "a"
        common.git("worktree", "add", "-q", "-b", "a", lane, "main")
        common.git("mv", "Name.txt", "name.txt", cwd=lane)
        self.batch("a")
        common.git("worktree", "remove", "-f", lane), common.git("branch", "-D", "a")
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
        late = mock.patch.object(land, "OVER_S", 0)  # the two minutes are over
        late.start()
        self.addCleanup(late.stop)

    def kill(self, where, name: str, after=False) -> None:
        real = getattr(where, name)

        def dies(*args, **more):
            if after:
                real(*args, **more)
            raise Killed
        with mock.patch.object(where, name, dies), self.assertRaises(Killed):
            self.kit("merge", "a", "--unreviewed", "a reason")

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
                head = self.judged(review=None)
                self.kill(where, step)
                self.assertTrue(shared.in_main(head))
                self.assertFalse((self.work / "a/merged.json").exists())
                if other:
                    self.judged("b")
                    self.merged("b")
                rec = self.merged() if not other else self.record("a/merged.json")
                self.assertEqual((rec["by"], rec["head"], rec["unreviewed"]), ("kit", head, "a reason"))
                self.assertEqual(common.git("rev-parse", f"{rec['merge']}^2"), head)
                self.assertEqual(common.git("rev-list", "--count", "--merges", "main"), "2" if other else "1")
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

    def test_git_fails_when_asked_whether_it_landed(self):
        """No answer is not a no: a second merge commit would follow."""
        self.judged(files=self.FILES)
        real, asked = shared.git, []

        def git(*args, **more):
            asked.append(args[0])
            if asked[-2:] == ["merge", "merge-base"]:
                return subprocess.CompletedProcess(args, 128, "", "fatal: no memory")
            return real(*args, **more)
        with mock.patch.object(shared, "git", git):
            code, said = self.kit("merge", "a")
        self.assertEqual((code, "no memory" in said), (1, True), said)
        self.merged()
        self.assertEqual(common.git("rev-list", "--count", "--merges", "main"), "1")
        self.clean()

    def test_half_of_the_files_and_he_is_on_another_branch(self):
        """Since before the look at them, or since then: nothing is touched until he is back."""
        def switch(*_):
            common.git("switch", "-q", "-c", "idea", cwd=self.main)
        for late in (False, True):
            with self.subTest(late=late):
                self.setUp()
                head, real = self.judged(files=self.FILES), land._index
                self.half(merge._commit(shared.compose("main", head)[0], self.tip(), head, "x"), True, False, None)
                common.main_checkout()  # known before he switches
                with mock.patch.object(land, "_index", lambda tree: (real(tree), late and switch())[0]):
                    if not late:
                        switch()
                        lock, = land._inside("index.lock")
                        lock.touch(), os.utime(lock, (1, 1))
                    self.stays(3, "stands at idea: git switch main there")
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
                    tree = shared.compose("main", head)[0]
                    self.half(merge._commit(tree, self.tip(), head, "Merge a\n\nKit-Batch: a"), files, index, lock_s,
                              name == "a file cut short")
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

    def test_what_he_changed_since_stays_his(self):
        for file in "web/page.txt", "deep/er/new.txt", "deep/er/his.txt":
            for index in (False, True):
                with self.subTest(file, index=index):
                    self.setUp()
                    head = self.judged(files=self.FILES)
                    self.half(merge._commit(shared.compose("main", head)[0], self.tip(), head, "x"), True, index, None)
                    (self.main / file).write_bytes(b"his\n")
                    code, said = self.kit("merge", "a")
                    self.holds(file, "his\n")
                    if file.endswith("his.txt"):
                        self.assertEqual(code, 0, said)
                    else:
                        self.assertEqual((code, file in said), (3, True), said)
                        self.holds("tests/old.txt", "old\n")

    @staticmethod
    def old_commit(*args, real=shared.told, **more):
        return "1" if args[0] == "log" else real(*args, **more)

    def test_a_git_that_may_still_be_at_work(self):
        head = self.judged(files=self.FILES)
        new = merge._commit(shared.compose("main", head)[0], self.tip(), head, "x")
        self.half(new, True, True, None)
        with mock.patch.object(land, "OVER_S", 120):
            self.stays(3, "its git may still finish it")
            self.half(new, False, False, 5)
            lock, = land._inside("index.lock")
            with mock.patch.object(land.shared, "told", self.old_commit):
                self.stays(3, "git is at work")
        self.assertTrue(lock.exists())
        lock.write_bytes(b"a commit whose message he writes")
        os.utime(lock, (1, 1))
        self.assertEqual((self.kit("merge", "a")[0], lock.exists()), (3, True))
        lock.unlink()
        self.merged()
        self.clean()

    def test_a_commit_of_his_right_after_it(self):
        head, real = self.judged(files=self.FILES), shared.git

        def git(*args, **more):
            done = real(*args, **more)
            if args[0] == "merge":
                self.commit("his", {"his.txt": "his\n"}, cwd=self.main)
            return done
        with mock.patch.object(shared, "git", git):
            rec = self.merged()
        self.assertEqual(common.git("rev-parse", "main^1", "main^1^2").split(), [rec["merge"], head])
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
        common.git("update-index", "--assume-unchanged", "docs/log.md", cwd=self.main)  # `git status` is silent
        self.stays(3, "in what this merge writes: docs/log.md")
        self.holds("docs/log.md", "his\n")
        common.git("update-index", "--no-assume-unchanged", "docs/log.md", cwd=self.main)
        (self.main / "a").mkdir()
        (self.main / "a/x.txt").write_bytes(b"his\n")
        self.assertEqual(self.runs(), "aa")
        self.stays(3, "in what this merge writes: a/x.txt")
        self.assertEqual(self.runs(), "aa")  # known before the hook, so it does not run
        shutil.rmtree(self.main / "a")
        common.git("checkout", "-q", "docs/log.md", cwd=self.main)
        rec = self.merged()
        self.assertEqual(self.runs(), "aaa")
        self.holds("docs/log.md", "1\na\n")
        self.assertEqual(common.git("diff", "--no-renames", "--name-only", "main^1", "main").splitlines(),
                         ["a/x.txt", "docs/gone.md", "docs/log.md", "docs/n w.md"])
        self.assertEqual(len(common.git("rev-parse", "main^@").split()), 2)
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
                there = common.git("rev-parse", "main~2" if name == "older" else "main")
                code, said = self.kit("merge", "a")
                self.assertEqual((code, f"stands at {name}: git switch main there" in said), (3, True), said)
                self.assertEqual((self.tip(), self.on()[:3]), (tip, (want, there, "")))
                self.assertFalse((self.work / "a/merged.json").exists())
                self.assertIsNone(shared.sha(land.REF))
                self.back()
                self.merged()
                self.clean()

    def test_he_switches_in_the_very_moment_git_begins(self):
        """It is said, and no file is touched after it. `beside` has a commit that `main` lacks: git refuses there."""
        for name, argv in ("idea", ["-c", "idea"]), ("beside", ["beside"]):
            with self.subTest(name), mock.patch.object(land, "OVER_S", 0):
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
                if name == "idea":
                    self.assertIn("idea got this merge, main did not", said)
                    self.assertIn(f"git reset --keep {tip[:12]}", said)
                    common.git("reset", "-q", "--keep", tip[:12], cwd=self.main)
                else:
                    self.assertIn("stands at beside: git switch main there", said)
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
                ("fine", {"review": None}, ["--unreviewed", "nobody there"], 3, "its review has changed")]:
            with self.subTest(name):
                self.setUp()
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
                    self.assertFalse(shared.in_main("a") or (self.work / "a/merged.json").exists())
                self.clean()

    def test_after_the_merge(self):
        """Its error is noted, the merge stands, and it runs again when the merge is asked for again."""
        self.profile("import common, os\ndef after_merge(batch):\n    with common.lock('merge', 0): pass\n"
                     f"    if os.path.exists({str(self.work / 'locked')!r}): raise OSError('the vault is locked')\n"
                     f"    open({str(self.work / 'ran')!r}, 'a').write(batch['state'])\n")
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
