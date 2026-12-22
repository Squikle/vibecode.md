"""`kit start`, `kit drop`: a lane is made, linked and removed, and nothing shared or unsaved goes with it."""
import os
import subprocess
import sys
import unittest
from unittest import mock

import common
from branch import shared, state
from scratch import DAY, Working


class Start(Working):
    def test_a_batch_gets_its_lane_and_its_builder(self):
        text = self.start("a", touch="./web/, a\\b")
        tree = self.wt / "a"
        self.assertEqual(text, f"STARTED a {tree.as_posix()} on a")
        rec = self.record("a/batch.json")
        self.assertEqual((rec["tree"], rec["base"], rec["touch"]),
                         (tree.as_posix(), common.git("rev-parse", "main"), ["web/", "a/b"]))
        self.assertEqual(common.read(self.work / "a/brief.md"), "Do it.")
        self.assertTrue(shared.is_link(tree / "web/modules") and (tree / "web/modules/pkg.txt").is_file())
        self.assertEqual((shared.dirty(tree), self.state()), ([], "building"))
        (tree / ".gitignore").write_bytes(b".work/\n")  # as `modules/` in it misses a symlink
        common.git("commit", "-q", "-m", "no ignore", ".gitignore", cwd=tree)
        self.assertEqual(shared.dirty(tree), [])
        self.assertEqual(self.kit("start", "a")[0], 0)  # again: the builder's message has the same text, so the same key
        self.assertEqual(self.calls("spawn"), ["spawn builder a"] * 2)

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

    def test_refusals_make_nothing(self):
        self.start("a", touch="src")
        common.git("branch", "old")
        (self.wt / "there").mkdir()
        self.put("c/brief.md", "someone's")
        brief = ["--title", "t", "--brief", str(self.work / "brief.md"), "--touch"]
        for name, argv, code, word in [
                ("taken", ["a", *brief, "x"], 1, "a batch a already"),
                ("a branch", ["old", *brief, "x"], 1, "a branch old already"),
                ("a folder", ["there", *brief, "x"], 1, "in the way"),
                ("the id of main", ["main", *brief, "x"], 2, "is no name"),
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
        self.assertIn("no web/modules", self.kit("start", "b", *brief, "x")[1])
        self.assertFalse((self.work / "b").exists() or (self.wt / "b").exists() or shared.sha("refs/heads/b"))

    def test_what_a_killed_start_left_is_taken_over(self):
        def tree_only():
            common.git("worktree", "add", "-q", "-b", "a", self.wt / "a", "main")
            (self.wt / "a/web/page.txt").unlink()

        def cut_off():  # the folder is gone, git still knows it
            tree_only()
            common.run(["git", "worktree", "lock", self.wt / "a"], 60)
            shared.link(self.shared, self.wt / "a/web/modules")
            os.rmdir(self.wt / "a/web/modules") if os.name == "nt" else os.unlink(self.wt / "a/web/modules")
            os.rename(self.wt / "a", self.wt / "elsewhere")
        for name, left in (("only the record", lambda: None), ("a branch", lambda: common.git("branch", "a", "main")),
                           ("half a lane", tree_only), ("a lane without its folder", cut_off)):
            with self.subTest(name):
                self.setUp()
                self.batch("a", tree=None, base=None, **{"from": "main"})
                left()
                self.assertIn("STARTED a", self.kit("start", "a")[1])
                self.assertEqual(shared.dirty(self.wt / "a"), [])
                self.assertTrue((self.wt / "a/web/modules/pkg.txt").is_file())

    def test_a_branch_someone_worked_on_is_not_taken_over(self):
        self.batch("a", tree=None, base=None, **{"from": "main"})
        common.git("switch", "-q", "-c", "a", "main")
        head = self.commit("theirs", {"theirs.txt": "x"})
        common.git("switch", "-q", "trunk")
        self.assertIn("commits of its own", self.kit("start", "a")[1])
        self.assertEqual((shared.sha("refs/heads/a"), (self.wt / "a").exists()), (head, False))

    def test_a_builder_that_does_not_come_is_asked_for_again(self):
        self.put("stub.json", {"spawn": "no model"})
        code, text = self.kit("start", "a", "--title", "a", "--brief", str(self.work / "brief.md"), "--touch", "a")
        self.assertEqual((code, self.state()), (1, "building"))
        self.assertIn("did not start: gate: no model; fix: kit start a", text)
        self.put("stub.json", None)
        self.assertIn("STARTED a", self.kit("start", "a")[1])


class Drop(Working):
    def whole(self) -> bool:
        return (self.shared / "pkg.txt").is_file()

    def test_a_merged_lane_goes_and_the_shared_folder_stays_whole(self):
        self.built()
        tree = self.wt / "a"
        shared.link(self.shared, tree / "cache" / "deep" / "unlisted")  # nobody told the kit of this one
        (tree / "cache" / "mine.txt").write_text("x", encoding="utf-8")
        engine = common.engine()
        engine.start("builder", "a", "go", "k", "m", "high")
        self.merge("a")
        self.assertEqual(self.kit("drop", "a"), (0, "DROPPED a"))
        self.assertFalse(tree.exists() or shared.sha("refs/heads/a"))
        self.assertTrue(self.whole())
        self.assertNotIn(tree.as_posix(), common.git("worktree", "list"))
        self.assertTrue(engine.sessions()[0]["closed"])
        rec = self.record("a/closed.json")
        self.assertEqual((rec["as"], rec["left"], self.state()), ("merged", None, "closed"))
        self.assertEqual(self.kit("drop", "a")[0], 0)
        self.assertEqual(self.record("a/closed.json"), rec)

    def test_a_closed_batch_is_read_from_one_file(self):
        """The row is the same as from its three files, as an older `closed.json` has it."""
        self.built("a")
        self.merge("a")
        self.put("a/merged.json", {**self.record("a/merged.json"), "after_error": "x", "unreviewed": None})
        self.batch("b", tree=None, base=None)
        for name, how in (("a", []), ("b", ["--keep-branch", "x"])):
            with self.subTest(name):
                self.assertEqual(self.kit("drop", name, *how)[0], 0)
                with mock.patch.object(common, "read", wraps=common.read) as read:
                    one = state.of(name)
                self.assertEqual([c.args[0].name for c in read.call_args_list if name in c.args[0].parts], ["closed.json"])
                self.put(f"{name}/closed.json", {k: v for k, v in self.record(f"{name}/closed.json").items()
                                                 if k not in ("batch", "merged")})
                self.assertEqual(one, state.of(name))
                self.assertEqual((one["title"], bool(one["merged"])), (name, name == "a"))

    def test_a_real_folder_in_the_place_of_a_link(self):
        """Ignored by git it goes with the merged lane, as every ignored file does; else it stops the removal."""
        for name, path, code in (("ignored", "web/modules", 0), ("not ignored", "web/mine", 1)):
            with self.subTest(name):
                self.setUp()
                self.built()
                self.merge("a")
                shared.link(self.shared, self.wt / "a/web/mine")
                for link in ("web/mine", "web/modules"):
                    os.rmdir(self.wt / "a" / link) if os.name == "nt" else os.unlink(self.wt / "a" / link)
                (self.wt / "a" / path).mkdir()
                (self.wt / "a" / path / "own.txt").write_text("own", encoding="utf-8")
                got, text = self.kit("drop", "a")
                self.assertEqual((got, (self.wt / "a").exists(), self.whole()), (code, bool(code), True), text)

    def test_what_is_not_merged_or_not_saved_stays(self):
        self.built()
        tree = self.wt / "a"
        self.assertIn('kit drop a --keep-branch "<why>"', self.kit("drop", "a")[1])
        (tree / "a/x.txt").write_text("changed", encoding="utf-8")
        for argv in (["drop", "a", "--keep-branch", "not needed"], ["drop", "a"]):
            code, text = self.kit(*argv)
            self.assertEqual((code, (tree / "a/x.txt").read_text(encoding="utf-8")), (1, "changed"))
        common.git("checkout", "--", ".", cwd=tree)
        head = shared.sha("refs/heads/a")
        with common.lock(f"check-a-{head[:8]}"):
            self.assertEqual(self.kit("drop", "a", "--keep-branch", "not needed")[0], 3)
        self.assertEqual(self.kit("drop", "a", "--keep-branch", "not needed"), (0, "DROPPED a"))
        self.assertEqual((tree.exists(), shared.sha("refs/heads/a")), (False, head))
        rec = self.record("a/closed.json")
        self.assertEqual((rec["as"], rec["why"]), ("dropped", "not needed"))
        line = f"BATCH a closed head={head[:12]} since {rec['at']} (NOT MERGED, kept on branch a: not needed)"
        self.assertIn(line, self.kit("batch")[1])
        common.git("merge", "-q", "--no-edit", "a", cwd=self.main)
        self.assertNotIn("BATCH a", self.kit("batch")[1])
        self.kit("drop", "a")  # now main holds it
        self.assertIsNone(shared.sha("refs/heads/a"))

    def test_commits_that_no_look_would_find(self):
        """Each row: what became of the lane, what the refusal says. `--keep-branch` keeps nothing that has no name."""
        def aside(*how):
            common.git("switch", "-q", *how, cwd=self.wt / "a")
            return self.commit("aside", {"a/aside.txt": "x"}, cwd=self.wt / "a")

        def no_branch():
            head = shared.sha("refs/heads/a")
            self.put("a/ready.json", {"base": self.shas[4], "head": head, "round": 1, "needs_yes": [], "at": f"{DAY}20:00:00"})
            common.git("switch", "-q", "--detach", "main", cwd=self.wt / "a")
            common.git("branch", "-q", "-D", "a")
            return head

        def unknown():
            common.git("worktree", "lock", self.wt / "a")
            (self.wt / "a/.git").unlink()
            common.git("worktree", "unlock", self.wt / "a")
            common.git("worktree", "prune")
            return "git does not know"
        for name, change, merged in (("on no branch", lambda: aside("--detach"), False),
                                     ("merged, then on no branch", lambda: aside("--detach"), True),
                                     ("on another branch", lambda: aside("-c", "side"), False),
                                     ("the branch deleted", no_branch, False),
                                     ("a folder git forgot", unknown, True)):
            with self.subTest(name):
                self.setUp()
                self.built()
                if merged:
                    self.merge("a")
                word = change()
                code, text = self.kit("drop", "a", "--keep-branch", "x")
                self.assertEqual((code, (self.wt / "a/a/x.txt").exists() or name == "the branch deleted"), (1, True), text)
                self.assertIn(word if " " in word else word[:12], text)
                self.assertFalse((self.work / "a/closed.json").exists())

    def test_a_branch_of_a_remote_is_judged_by_main(self):
        self.built()
        self.merge("a")
        late = self.commit("late", cwd=self.wt / "a")
        common.git("update-ref", "refs/remotes/origin/a", late)
        common.run(["git", "config", "branch.a.remote", "origin"], 60)
        common.run(["git", "config", "branch.a.merge", "refs/heads/a"], 60)
        common.run(["git", "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*"], 60)
        self.assertEqual(self.kit("drop", "a", "--keep-branch", "x")[0], 0)
        self.assertEqual(shared.sha("refs/heads/a"), late)

    def test_a_broken_record_removes_nothing(self):
        self.built()
        self.merge("a")
        (self.work / "a/batch.json").write_text("{", encoding="utf-8")
        self.assertIn("batch.json", self.kit("drop", "a", "--keep-branch", "x")[1])
        self.assertTrue((self.wt / "a").exists() and not (self.work / "a/closed.json").exists())

    def test_commits_after_the_merge_are_not_lost(self):
        self.built()
        self.merge("a")
        late = self.commit("late", cwd=self.wt / "a")
        self.assertIn("commits that main does not", self.kit("drop", "a")[1])
        self.assertEqual(self.kit("drop", "a", "--keep-branch", "goes on in b")[0], 0)
        self.assertEqual(shared.sha("refs/heads/a"), late)

    def test_a_link_that_does_not_go_stops_the_removal(self):
        self.built()
        self.merge("a")
        with mock.patch.object(os, "rmdir" if os.name == "nt" else "unlink", side_effect=PermissionError(13, "no")):
            code, text = self.kit("drop", "a")
        self.assertEqual((code, self.whole(), (self.wt / "a/a/x.txt").is_file()), (0, True, True), text)
        self.assertEqual(self.record("a/closed.json")["left"], (self.wt / "a").as_posix())
        self.assertEqual((self.kit("drop", "a")[0], (self.wt / "a").exists(), self.whole()), (0, False, True))
        self.assertIsNone(self.record("a/closed.json")["left"])
        self.assertIsNone(shared.sha("refs/heads/a"))

    @unittest.skipUnless(os.name == "nt", "elsewhere a folder in use can go")
    def test_a_process_that_stands_in_the_lane(self):
        self.built("a")
        self.built("b")
        self.merge("a")
        for name in "ab":
            with self.subTest(name), subprocess.Popen(
                    [sys.executable, "-c", "input()"], stdin=subprocess.PIPE, cwd=self.wt / name / name) as proc:
                code, text = self.kit("drop", name, *(["--keep-branch", "x"] if name == "b" else []))
                self.assertTrue((self.wt / name / "web/modules/pkg.txt").is_file(), "its link was taken")
                self.assertEqual((code, (self.work / name / "closed.json").exists()), ((0, True) if name == "a" else (1, False)),
                                 text)
                proc.communicate(b"\n")
        self.assertEqual(self.record("a/closed.json")["left"], (self.wt / "a").as_posix())
        self.assertEqual((self.kit("drop", "a")[0], (self.wt / "a").exists()), (0, False))

    def test_a_drop_killed_between_its_renames(self):
        self.built()
        self.merge("a")
        os.rename(self.wt / "a", self.wt / "a.busy-probe")
        self.assertEqual(self.kit("drop", "a")[0], 0)
        self.assertFalse((self.wt / "a").exists() or (self.wt / "a.busy-probe").exists())
        self.assertTrue(self.whole())

    def test_a_queued_batch_is_dropped(self):
        self.batch("a", tree=None, base=None)
        self.assertEqual(self.kit("drop", "a")[0], 1)
        self.assertEqual(self.kit("drop", "a", "--keep-branch", "not needed")[0], 0)
        self.assertEqual(self.state(), "closed")

    def test_the_line_of_each_batch(self):
        self.start("a", touch="src")
        self.start("b", touch="src/x")
        self.batch("c", at=f"{DAY}19:00:00")
        self.put("c/closed.json", {"id": "c", "as": "dropped", "why": "x", "left": None, "at": f"{DAY}20:00:00"})
        code, text = self.kit("batch")
        lines = text.splitlines()
        self.assertEqual((code, len(lines)), (0, 3))
        self.assertRegex(lines[0], r"^BATCH a building head=[0-9a-f]{12} since 2")
        self.assertIn("BATCH b queued head=- since", lines[1])
        self.assertIn("(behind a: both touch src/x)", lines[1])
        self.assertIn("BATCH main not gated", lines[2])
        self.assertIn("BATCH c closed", self.kit("batch", "c")[1])
        self.assertEqual(self.kit("batch", "nobody")[0], 1)


if __name__ == "__main__":
    unittest.main()
