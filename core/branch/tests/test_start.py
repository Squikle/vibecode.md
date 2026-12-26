"""`kit start`: a lane is made and linked, or what is there already is taken over, never written over."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import common
from branch import shared, state
from scratch import Working


class Start(Working):
    def of_git(self, name):
        """A file of git's own for the lane `a`."""
        return self.wt / "a" / common.git("rev-parse", "--git-path", name, cwd=self.wt / "a")

    def look(self, lane):
        files = {str(x): x.read_bytes() for x in lane.rglob("*") if x.is_file() and "modules" not in x.parts}
        return files, common.git("ls-files", "-s", cwd=lane), self.of_git("index.lock").exists()

    def test_a_batch_gets_its_lane_and_its_builder(self):
        text = self.start("a", touch="./web/, a\\b")
        tree = self.wt / "a"
        self.assertEqual(text, f"STARTED a {tree.as_posix()}")
        rec = self.record("a/batch.json")
        self.assertEqual((rec["tree"], rec["base"], rec["touch"]),
                         (tree.as_posix(), common.git("rev-parse", "main"), ["web/", "a/b"]))
        self.assertEqual(common.read(self.work / "a/brief.md"), common.read(self.work / "brief.md"))
        self.assertTrue(shared.is_link(tree / "web/modules") and (tree / "web/modules/pkg.txt").is_file())
        self.assertEqual((shared.dirty(tree), self.state()), ([], "building"))
        (tree / ".gitignore").write_bytes(b".work/\n")  # as `modules/` in it misses a symlink
        common.git("commit", "-q", "-m", "no ignore", ".gitignore", cwd=tree)
        self.assertEqual(shared.dirty(tree), [])
        self.assertEqual(self.kit("start", "a")[0], 0)  # again: the builder's message has the same text, so the same key
        self.assertEqual(self.calls("spawn"), ["spawn builder a"] * 2)

    def test_the_record_says_which_chat_started_the_job(self):
        """Of two coordinator chats the clock has to know whose work runs. An empty word: a terminal. No word at all is an older record."""
        for name, env, want in (("a", {"OPENCODE_SESSION_ID": "ses_x"}, "ses_x"), ("b", {}, None)):
            with self.subTest(name), mock.patch.dict(os.environ, env):
                if not env:
                    os.environ.pop("OPENCODE_SESSION_ID", None)
                self.start(name, touch=name)
                rec = self.record(f"{name}/batch.json")
                self.assertEqual((rec["chat"], bool(rec["tree"])), (want, True))

    def test_a_batch_in_the_place_of_another(self):
        self.start("a")
        self.start("b", "--replaces", "a", "--goal", "Größe", touch="b")
        self.assertEqual((self.record("b/batch.json")["replaces"], "replaces" in self.record("a/batch.json")), ("a", False))
        self.assertEqual((self.record("b/batch.json")["goal"], "goal" in self.record("a/batch.json")), ("Größe", False))
        new = ("c", "--title", "C", "--brief", self.work / "a/brief.md", "--touch", "c", "--goal")
        for args, says in (((*new, "two words"), "is not one word"), ((*new, "-"), "is not one word"), (("b", "--goal", "x"), "belong to a new batch"),
                           (("c", "--title", "C", "--brief", self.work / "a/brief.md", "--touch", "c", "--replaces", "nope"), "no such batch"),
                           (("b", "--replaces", "a"), "belong to a new batch")):
            with self.subTest(says):
                code, said = self.kit("start", *map(str, args))
                self.assertEqual((code, says in said), (2, True), said)

    def test_a_link_in_a_folder_with_a_mark_of_the_shell(self):
        """`R&D` with no blank in it got no quotes, so `cmd` took the end of the path for a command: no lane of that project could start."""
        with tempfile.TemporaryDirectory() as temp:
            here = Path(temp).resolve() / "R&D"
            (here / "modules").mkdir(parents=True), (here / "modules/pkg.txt").write_text("x")
            shared.link(here / "modules", here / "lane/modules")
            self.assertEqual((shared.is_link(here / "lane/modules"), (here / "lane/modules/pkg.txt").read_text()), (True, "x"))
            with self.assertRaises((common.Refused, OSError)):  # what is there stays
                shared.link(here / "modules", here / "lane/modules")
            (os.rmdir if os.name == "nt" else os.unlink)(here / "lane/modules")

    def test_a_link_is_never_committed(self):
        """`git add -A` takes in a symlink, which `folder/` in .gitignore misses, and all that lies behind a junction no
        rule names."""
        self.commit("no rule for it", {".gitignore": ".work/\n"}, cwd=self.main)
        for name in "ab":
            self.start(name)
            self.commit("all", {f"{name}.txt": "x"}, cwd=self.wt / name)
            self.assertEqual(common.git("ls-files", "web", cwd=self.wt / name), "web/page.txt")
        rules = common.read(self.tree / ".git/info/exclude").splitlines()
        self.assertEqual(rules.count("/web/modules"), 1)

    def test_git_s_list_keeps_his_lines_and_loses_the_kit_s(self):
        """His may stand in any encoding. The kit's line goes with the last lane that has the link; else it would hide a
        real folder of that name."""
        self.commit("no rule for it", {".gitignore": ".work/\n"}, cwd=self.main)
        path = self.tree / ".git/info/exclude"
        for his in ("# мои\r\n*.sql".encode("cp1251"), "*.sql\n".encode("utf-16"), b"/web/modules2\n", None):
            with self.subTest(his):
                path.unlink(missing_ok=True) if his is None else path.write_bytes(his)
                for name in "ab":
                    self.start(name)
                    self.assertEqual(shared.dirty(self.wt / name), [])
                both = path.read_bytes()
                self.assertEqual((both.startswith(his or b""), both.count(b"/web/modules\n")), (True, 1))
                self.assertEqual(self.kit("drop", "a", "--keep-branch", "x")[0], 0)
                self.assertEqual(path.read_bytes(), both)
                path.write_bytes(both.replace(b"last one\n", b"last one\r\n"))  # an editor of his
                self.assertEqual(self.kit("drop", "b", "--keep-branch", "x")[0], 0)
                self.assertIn(path.read_bytes(), ((his or b""), (his or b"") + b"\n"))
                for name in "ab":
                    shutil.rmtree(self.work / name)

    def test_ids_at_the_edge_of_the_rule(self):
        for name in ("0", "con-1", "a_b.c-9", "x" * 60):
            with self.subTest(name):
                self.assertIn(f"STARTED {name}", self.start(name, "--no-spawn"))

    def test_one_free_slot_takes_three_in_order(self):
        self.put("kit/owner.json", {"set": {"builders": {"value": 1}}})
        for name, word in (("a", "STARTED a"), ("b", "QUEUED b: no free slot of 1"), ("c", "QUEUED c: no free slot of 1")):
            self.assertIn(word, self.start(name))
        self.assertFalse((self.wt / "b").exists())
        for done, name, other in (("a", "b", "c"), ("b", "c", None)):
            self.merge(done)
            if other:
                self.assertIn("QUEUED", self.kit("start", other)[1])
            self.assertIn("STARTED", self.kit("start", name)[1])
        self.assertIn("STARTED d", self.start("d", "--no-spawn"))  # no slot, no builder
        self.assertEqual(self.calls("spawn"), [f"spawn builder {x}" for x in "abc"])

    def test_near_the_usage_limit_a_start_by_hand_waits_too(self):
        said = {"ok": True, "at": time.time(), "usage": {"h5": {"pct": 96, "reset": time.time() + 3600}}}
        self.put("kit/limit.txt", json.dumps(said))
        self.assertIn("QUEUED a: 96 % of the 5-hour usage limit is gone, so nothing new starts until", self.start("a"))
        with mock.patch("tick.limit.stops", side_effect=ValueError):  # an answer nobody can read is no number
            self.assertEqual(state.queue(), {"a": None})
        self.assertIn("STARTED b", self.start("b", "--no-spawn"))  # nobody works there
        self.put("kit/owner.json", {"set": {"stop_at": {"value": 97}}})  # his word lets it through
        self.assertIn("STARTED a", self.kit("start", "a")[1])

    def test_refusals_make_nothing(self):
        self.start("a", touch="src")
        (self.wt / "there").mkdir()
        self.put("c/brief.md", "someone's")
        self.put("e/report.md", "of an earlier one")
        self.put("file", "x")
        brief = ["--title", "t", "--brief", str(self.work / "brief.md"), "--touch"]
        for name, argv, code, word in [
                ("taken", ["a", *brief, "x"], 1, "a batch a already"),
                ("a folder", ["there", *brief, "x"], 1, "in the way"),
                ("the id of main", ["main", *brief, "x"], 2, "is no name"),
                ("the folder of the docs", ["docs", *brief, "x"], 2, "is no name"),
                ("a path as id", ["../x", *brief, "x"], 2, "cannot name"),
                ("a capital", ["Login", *brief, "x"], 2, "cannot name"),
                ("61 signs", ["a" * 61, *brief, "x"], 2, "1-60 of a-z"),
                ("a dash first", ["--", "-x", *brief, "x"], 2, ""),
                ("two dots, for git a range", ["a..b", *brief, "x"], 2, "is no name"),
                ("a dot last", ["a.", *brief, "x"], 2, "is no name"),
                ("a lock file of git", ["x.lock", *brief, "x"], 2, "is no name"),
                ("a device of Windows", ["nul", *brief, "x"], 2, "is no name"),
                ("a device with an ending", ["com1.x", *brief, "x"], 2, "is no name"),
                ("outside the project", ["b", *brief, "../other"], 2, "no path inside"),
                ("touches nothing", ["b", *brief, " , "], 2, "names nothing"),
                ("no such base", ["b", *brief, "x", "--from", "nowhere"], 2, "no commit nowhere"),
                ("no brief", ["b", "--title", "t", "--brief", "none.md", "--touch", "x"], 1, "no text"),
                ("another brief is there", ["c", *brief, "x"], 1, "brief.md already"),
                ("records of an earlier batch", ["e", *brief, "x"], 1, "report.md of an earlier batch"),
                ("a file where its records go", ["file", *brief, "x"], 1, "is a file"),
                ("half a batch", ["b", "--title", "t"], 2, "needs --title"),
                ("nothing queued", ["b"], 1, "no batch b"),
                ("no builder, but an overlap", ["b", *brief, "src/x", "--no-spawn"], 1, "behind a"),
                ("a word nobody knows", ["b", *brief, "x", "--links", "y"], 2, "--links")]:
            with self.subTest(name):
                got, text = self.kit("start", *argv)
                self.assertEqual(got, code, text)
                self.assertIn(word, text)
        (self.shared / "pkg.txt").unlink()
        self.shared.rmdir()
        for _ in ("nothing there", "a file there"):
            self.assertIn("no web/modules", self.kit("start", "b", *brief, "x")[1])
            self.shared.write_text("x", encoding="utf-8")
        self.assertFalse((self.work / "b").exists() or (self.wt / "b").exists())
        self.assertFalse((self.work / "e/batch.json").exists())

    def test_a_stranger_s_commit_starts_by_a_take_alone(self):
        theirs = common.git("commit-tree", "main^{tree}", "-p", "main", "-m", "theirs")
        common.git("update-ref", "refs/kit/pulls/7", theirs)
        brief = ("--title", "t", "--brief", str(self.work / "brief.md"), "--touch", "x", "--from")
        for ref in "refs/kit/pulls/7", "kit/pulls/7", "refs/kit/pulls/7~0", theirs, theirs[:10]:
            with self.subTest(ref):
                code, text = self.kit("start", "b", *brief, ref)
                self.assertEqual((code, "kit pulls take" in text, (self.work / "b").exists()), (2, True, False), text)
        common.git("update-ref", "-d", "refs/kit/pulls/7")  # fetched by its number: no ref at all holds it
        self.assertEqual(self.kit("start", "b", *brief, theirs)[0], 2)
        self.put("kit/pulls.json", {"7": {"taken": {"head": theirs, "job": "pull-7"}}})
        self.assertEqual(self.kit("start", "b", *brief, theirs)[0], 2)
        self.assertEqual(self.kit("start", "pull-7", *brief, theirs)[0], 0)
        self.assertEqual(self.kit("start", "c", *brief[:5], "y", "--from", f"{theirs}~1")[0], 0)  # what they began from is ours
        mine = self.commit("ours", {"y/a.txt": "y\n"}, cwd=self.wt / "c")
        self.assertEqual(self.kit("start", "d", *brief[:5], "z", "--from", "c")[0], 0)  # a job is on no branch, and ours all the same
        self.assertEqual(self.at("d"), mine)

    def test_a_stranger_s_tests_run_only_after_a_take(self):
        from branch import start
        theirs = common.git("commit-tree", "main^{tree}", "-p", "main", "-m", "theirs")
        common.git("update-ref", "refs/kit/pulls/7", theirs)
        ran = []
        spec = importlib.util.spec_from_file_location("gate_cli", Path(start.__file__).parents[1] / "gate/cli.py")
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        with mock.patch.object(sys, "path", [gate.HERE, *sys.path]):
            core, real = importlib.import_module("gate_core"), gate.gate_file()
        for of, name, what in ((gate, "project_gate", ""), (gate, "gate_file", mock.Mock(parser=real.parser, main=lambda argv, heard: ran.append(argv) or 0)),
                               (core, "caller", Path.cwd())):  # the last: this kit's own file lies in another repository
            patch = mock.patch.object(of, name, return_value=what)
            patch.start()
            self.addCleanup(patch.stop)

        def run(*argv, code):
            ran.clear()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual((gate.main(["gate", "run", *argv]), len(ran), "kit pulls take" in err.getvalue()), (code, int(not code), bool(code)), err.getvalue())
        for ref in "refs/kit/pulls/7", theirs[:10]:
            run(ref, "--queue", code=2)
            run("--only", "unit", ref, code=2)
        run(code=0)  # where one stands: `main`
        run("main~0", "--base", "main", code=0)
        common.git("worktree", "add", "-q", "--detach", self.wt / "theirs", theirs)
        with mock.patch.object(core, "caller", return_value=self.wt / "theirs"):
            run(code=2), run("--base", "main", code=2)
            run("main", code=0)
            with mock.patch.object(gate, "project_gate", return_value="own"), mock.patch.object(gate, "forward", side_effect=lambda own, argv: ran.append(argv) or 0):
                run("--since", "main", code=2)  # nobody here knows its words: any may be what it runs
                with mock.patch.object(core, "caller", return_value=Path.cwd()):
                    run("--at", theirs, code=2), run("--since", "main", code=0)
        brief = ("--title", "t", "--brief", str(self.work / "brief.md"), "--touch", "x", "--from")
        self.put("kit/pulls.json", {"7": {"taken": {"head": theirs, "job": "pull-7"}}})
        self.assertEqual(self.kit("start", "pull-7", *brief, theirs)[0], 0)
        run(theirs, code=0)
        mine = self.commit("ours", {"x/a.txt": "y\n"}, cwd=self.wt / "pull-7")
        run(mine, code=0)
        run(theirs, code=0)  # an earlier commit of the job
        other = self.wt / "own"  # an open job on vibecode, older than that one: its commits lie in the hidden folder's repository
        common.git("init", "-q", other)
        self.commit("own", {"a.txt": "y\n"}, cwd=other)
        common.git("worktree", "add", "-q", "--detach", self.wt / "own-job", cwd=other)
        have = json.loads((self.work / "pull-7/batch.json").read_text(encoding="utf-8"))
        self.put("own/batch.json", {**have, "id": "own", "of": "vibecode", "tree": str(self.wt / "own-job"), "at": "2000-01-01T00:00:00"})
        run(mine, code=0)

    def test_what_a_killed_start_left_is_taken_over(self):
        def tree_only():
            common.git("worktree", "add", "-q", "--detach", self.wt / "a", "main")
            (self.wt / "a/web/page.txt").unlink()

        def cut_off():  # the folder is gone, git still knows it
            tree_only()
            common.run(["git", "worktree", "lock", self.wt / "a"], 60)
            shared.link(self.shared, self.wt / "a/web/modules")
            os.rmdir(self.wt / "a/web/modules") if os.name == "nt" else os.unlink(self.wt / "a/web/modules")
            os.rename(self.wt / "a", self.wt / "elsewhere")

        def no_index():  # git writes the files first, its index last, and marks the lane as locked until then
            tree_only()
            common.git("worktree", "lock", "--reason", "initializing", self.wt / "a")
            self.of_git("index").unlink()
            (self.wt / "a/tests/old.txt").write_bytes(b"")  # opened, not yet written

        def index_lock():
            no_index()
            self.of_git("index.lock").write_bytes(b"")
            os.utime(self.of_git("index.lock"), (1, 1))

        def of_a_feature():
            common.git("branch", "feature")
            common.git("switch", "-q", "feature")
            self.commit("feature", {"feature.txt": "x"})
            common.git("switch", "-q", "trunk")
            common.git("branch", "a", "feature")
        for name, left in (("only the record", lambda: None), ("a branch", lambda: common.git("branch", "a", "main")),
                           ("half a lane", tree_only), ("a lane without its folder", cut_off),
                           ("an empty folder", lambda: (self.wt / "a").mkdir(parents=True)), ("no index yet", no_index),
                           ("a lock of git's", index_lock), ("a branch from a feature", of_a_feature)):
            with self.subTest(name):
                self.setUp()
                self.batch("a", tree=None, base=None, **{"from": "feature" if left is of_a_feature else "main"})
                left()
                self.assertIn("STARTED a", self.kit("start", "a")[1])
                self.assertEqual(shared.dirty(self.wt / "a"), [])
                self.assertNotIn("locked", common.git("worktree", "list", "--porcelain"))
                self.assertTrue((self.wt / "a/web/modules/pkg.txt").is_file())

    def test_work_in_a_lane_made_by_hand_is_not_taken_over(self):
        lane = self.wt / "a"

        def text(name, what="mine\n"):
            (lane / name).write_bytes(what.encode())

        def staged(name, then):
            text(name)
            common.git("add", name, cwd=lane)
            then()
        for name, change, file, code in [
                ("edited", lambda: text("web/page.txt"), "web/page.txt", 1),
                ("new", lambda: text("new.txt"), "new.txt", 1),
                ("new and staged", lambda: staged("new.txt", lambda: None), "new.txt", 1),
                ("staged, then gone", lambda: staged("new.txt", (lane / "new.txt").unlink), "new.txt", 1),
                ("staged, then as before", lambda: staged("web/page.txt", lambda: text("web/page.txt", "page\n")), "web/page.txt", 1),
                ("a staged removal", lambda: common.git("rm", "-q", "--cached", "web/page.txt", cwd=lane), "web/page.txt", 1),
                ("git at work", lambda: self.of_git("index.lock").write_bytes(b""), "git is at work", 3)]:
            with self.subTest(name):
                self.setUp()
                lane = self.wt / "a"
                self.batch("a", tree=None, base=None, **{"from": "main"})
                common.git("worktree", "add", "-q", "--detach", lane, "main")
                change()
                before = self.look(lane)
                got, said = self.kit("start", "a")
                self.assertEqual((got, self.look(lane), self.state()), (code, before, "queued"), said)
                self.assertIn(file, said)

    def test_one_at_a_time(self):
        """Who comes while another one starts or drops waits, then hears `not now`."""
        self.built()
        self.merge("a")
        real = common.lock
        for lock, argv in (("start", ["start", "a"]), ("drop-a", ["drop", "a"])):
            with self.subTest(lock), common.lock(lock), mock.patch.object(common, "lock", lambda name, wait=0: real(name, 0)):
                self.assertEqual(self.kit(*argv)[0], 3)
        self.batch("b", tree=None, base=None)
        with common.lock("start"), mock.patch.object(common, "lock", lambda name, wait=0: real(name, 0)):
            self.assertEqual(self.kit("drop", "b", "--keep-branch", "x")[0], 3)
        self.assertTrue((self.wt / "a/a/x.txt").is_file())

    def test_a_branch_of_the_project_with_that_name_stays_as_it_is(self):
        self.batch("a", tree=None, base=None, **{"from": "main"})
        common.git("switch", "-q", "-c", "a", "main")
        head = self.commit("theirs", {"theirs.txt": "x"})
        common.git("switch", "-q", "trunk")
        self.assertIn("STARTED a", self.kit("start", "a")[1])
        self.assertEqual((shared.sha("refs/heads/a"), self.at()), (head, shared.sha("main")))

    def test_a_builder_that_does_not_come_is_asked_for_again(self):
        self.put("stub.json", {"spawn": "no model"})
        code, text = self.kit("start", "a", "--title", "a", "--brief", str(self.work / "brief.md"), "--touch", "a")
        self.assertEqual((code, self.state()), (1, "building"))
        self.assertIn("did not start: gate: no model; fix: kit start a", text)
        self.put("stub.json", None)
        self.assertIn("STARTED a", self.kit("start", "a")[1])


if __name__ == "__main__":
    unittest.main()
