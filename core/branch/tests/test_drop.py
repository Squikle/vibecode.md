"""`kit drop`, `kit batch`: a lane is removed, and nothing shared or unsaved goes with it."""
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

import common
from branch import shared, state
from scratch import DAY, Working


class Drop(Working):
    def whole(self) -> bool:
        return (self.shared / "pkg.txt").is_file()

    def cut(self, keep=("a", "cache", "web"), late=None, code=255):
        """git's own removal, stopped by an open file: it forgets the lane, and part of the folder stays. `late`: a file
        that something writes there meanwhile."""
        real, lane = shared.git, self.wt / "a"

        def git(*args, **more):
            if args[:2] != ("worktree", "remove"):
                return real(*args, **more)
            shutil.move(lane, self.wt / "aside")
            done = real(*args, **more)
            lane.mkdir()
            for name in keep:
                if (self.wt / "aside" / name).exists():
                    shutil.move(self.wt / "aside" / name, lane / name)
            if late:
                (lane / late).write_text("written since", encoding="utf-8")
            return subprocess.CompletedProcess(args, code, done.stdout, f"error: failed to delete '{lane}'")
        return mock.patch.object(shared, "git", git)

    def test_nothing_git_was_told_to_hide_is_lost(self):
        """By a setting, or by a mark on the file: `core.ignoreStat` sets the first of the two by itself."""
        lane = self.wt / "a"

        def change(name):
            (lane / name).write_text("hours of work", encoding="utf-8")
        for name, hide, file in [
                ("untracked files", ["config", "status.showUntrackedFiles", "no"], "a/new.py"),
                ("assume-unchanged", ["update-index", "--assume-unchanged", "a/x.txt"], "a/x.txt"),
                ("skip-worktree", ["update-index", "--skip-worktree", "a/x.txt"], "a/x.txt")]:
            with self.subTest(name):
                self.setUp()
                self.built()
                lane = self.wt / "a"
                common.git(*hide, cwd=lane)
                self.assertEqual(shared.dirty(lane), [])
                change(file)
                self.assertIn(f"not committed: {file};", self.kit("ready", "a")[1])
                said = [self.kit("drop", "a", "--keep-branch", "x")]
                self.merge("a")
                said += [self.kit("drop", "a")]
                self.assertEqual([code for code, _ in said], [1, 1], said)
                self.assertTrue(all(file in text for _, text in said), said)
                self.assertEqual((lane / file).read_text(encoding="utf-8"), "hours of work")
        (lane / "a/x.txt").unlink()  # a sparse checkout: marked and not there
        self.assertEqual(shared.dirty(lane), [])

    def test_files_that_only_a_personal_ignore_list_hides(self):
        """They never stop `kit ready`. `kit drop` names them, also in what is left of a lane."""
        for name, merged, cut in ("merged", True, False), ("kept", False, False), ("the rest of a lane", True, True), \
                ("by git's own list", True, False):
            with self.subTest(name):
                self.setUp()
                head, lane = self.built(), self.wt / "a"
                common.write(self.wt / "personal", "*.sql\n.DS_Store\nThumbs.db\n")
                if "own" in name:
                    shutil.copy(self.wt / "personal", self.tree / ".git/info/exclude")
                else:
                    common.git("config", "core.excludesFile", str(self.wt / "personal"))
                for file in "deep/dump.sql", "deep/.DS_Store", "more/Thumbs.db", "cache/his.sql":
                    common.write(lane / file, "x")
                self.assertEqual(self.kit("ready", "a")[0], 0)
                self.until(lambda: not common.locked(f"check-a-{head[:8]}"))  # its gate has ended
                argv = ["drop", "a", *([] if merged else ["--keep-branch", "x"])]
                if merged:
                    self.merge("a")
                if cut:
                    with self.cut(("a", "cache", "web", "deep", "more")):
                        self.assertEqual(self.kit(*argv, "--with-hidden")[0], 0)
                code, said = self.kit(*argv)
                self.assertEqual((code, self.whole(), (lane / "deep/dump.sql").is_file()), (1, True, True), said)
                self.assertIn("hides: deep/dump.sql; fix", said)
                self.assertEqual(self.kit(*argv, "--with-hidden")[0], 0)
                self.assertFalse(lane.exists())
                self.assertTrue(shared.sha(head))

    def test_a_caller_inside_another_repository(self):
        """A git hook hands its own `GIT_DIR` and `GIT_INDEX_FILE` on to what it calls."""
        self.built()
        self.merge("a")
        (self.wt / "a/a/x.txt").write_text("changed", encoding="utf-8")
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.tree / ".git"), "GIT_WORK_TREE": str(self.tree)}):
            code, text = self.kit("drop", "a")
        self.assertEqual((code, (self.wt / "a/a/x.txt").read_text(encoding="utf-8")), (1, "changed"), text)
        self.assertIn("a/x.txt", text)

    def test_what_is_left_of_a_lane_is_looked_at_again(self):
        lane = self.wt / "a"

        def text(name):
            (lane / name).parent.mkdir(parents=True, exist_ok=True)
            (lane / name).write_text("written since", encoding="utf-8")
        for name, change, file in [
                ("nothing new", lambda: None, None),  # `cache/` is ignored, though the .gitignore went
                ("a new file", lambda: text("a/since.py"), "a/since.py"),
                ("a changed one", lambda: text("a/x.txt"), "a/x.txt"),
                ("a new .gitignore", lambda: text("web/.gitignore"), "web/.gitignore"),
                ("a repository", lambda: common.run(["git", "init", "-q", lane / "cache/new"], 60), "cache/new")]:
            for merged in (True, False):
                with self.subTest(name, merged=merged):
                    self.setUp()
                    self.built()
                    lane = self.wt / "a"
                    if merged:
                        self.merge("a")
                    text("cache/deep/mine.txt")
                    argv = ["drop", "a", *([] if merged else ["--keep-branch", "x"])]
                    with self.cut():
                        self.assertEqual(self.kit(*argv)[0], 0 if merged else 1)
                    self.assertTrue((lane / "a/x.txt").is_file())
                    change()
                    code, said = self.kit(*argv)
                    self.assertEqual((code, lane.exists(), self.whole()), (1, True, True) if file else (0, False, True), said)
                    self.assertIn(file or "DROPPED a", said.replace("\\", "/"))
                    if file:
                        self.assertTrue((lane / file).exists())
                    else:
                        self.assertEqual((self.state(), self.record("a/closed.json")["left"]), ("closed", None))

    def test_a_file_that_comes_while_git_removes(self):
        self.built(), self.merge("a")
        with self.cut(late="a/late.py", code=0):
            code, said = self.kit("drop", "a")
        self.assertEqual((code, (self.wt / "a/a/late.py").is_file()), (1, True), said)
        self.assertIn("a/late.py", said)

    def test_a_drop_killed_while_git_removed_and_its_git_file_there(self):
        """As on macOS: files are gone, `.git` is not. The next drop ends it, and names only what came since."""
        for name, merged, change, file in [
                ("merged", True, None, None), ("kept", False, None, None),
                ("a new file", True, "a/since.py", "a/since.py"), ("a changed one", True, "web/page.txt", "web/page.txt")]:
            with self.subTest(name):
                self.setUp()
                head, lane, real = self.built(), self.wt / "a", shared.git
                if merged:
                    self.merge("a")

                def git(*args, **more):
                    if args[:2] != ("worktree", "remove"):
                        return real(*args, **more)
                    (lane / "a/x.txt").unlink(), (lane / ".gitignore").unlink()
                    raise KeyboardInterrupt
                argv = ["drop", "a", *([] if merged else ["--keep-branch", "x"])]
                common.write(lane / "cache/mine.txt", "x")
                with mock.patch.object(shared, "git", git), self.assertRaises(KeyboardInterrupt):
                    self.kit(*argv)
                if change:
                    common.write(lane / change, "written since")
                code, said = self.kit(*argv)
                self.assertEqual((code, lane.exists(), self.whole()), (1, True, True) if file else (0, False, True), said)
                self.assertIn(file or "DROPPED a", said)
                self.assertTrue(shared.sha(head))
                self.assertEqual((self.wt / "a").as_posix() in common.git("worktree", "list"), bool(file))

    def test_a_lane_he_has_locked_stays(self):
        self.built(), self.merge("a")
        common.git("worktree", "lock", self.wt / "a")
        for _ in range(2):
            self.assertIn("unlock first", self.kit("drop", "a")[1])
            self.assertTrue((self.wt / "a/a/x.txt").is_file())
        common.git("worktree", "unlock", self.wt / "a")
        self.assertEqual((self.kit("drop", "a")[0], (self.wt / "a").exists()), (0, False))

    def test_a_drop_killed_while_git_removed(self):
        """git takes the lane's `.git` first and forgets the lane last."""
        self.built()
        self.merge("a")
        (self.wt / "a/.git").unlink()
        (self.wt / "a/web/page.txt").unlink()
        self.assertEqual(self.kit("drop", "a"), (0, "DROPPED a"))
        self.assertFalse((self.wt / "a").exists() or shared.sha("refs/heads/a"))
        self.assertNotIn((self.wt / "a").as_posix(), common.git("worktree", "list"))

    def test_a_list_git_cannot_give_stops_the_drop(self):
        self.built()
        self.merge("a")
        self.put("a/closed.json", {"id": "a", "as": "merged", "why": None, "left": (self.wt / "a").as_posix(), "at": f"{DAY}21:00:00"})
        real = common.run

        def run(args, *more, **kw):
            if "worktree" in args and "list" in args:
                return subprocess.CompletedProcess(args, 128, "", "fatal: no")
            return real(args, *more, **kw)
        with mock.patch.object(common, "run", run):
            code, text = self.kit("drop", "a")
        self.assertEqual((code, (self.wt / "a/a/x.txt").is_file()), (1, True), text)
        self.assertIn("fatal: no", text)

    def test_a_repository_inside_the_lane_stops_the_removal(self):
        def make(path, *how):
            common.git("init", "-q", *how, self.wt / "a" / path)
        for name, change, path in [
                ("ignored", lambda: make("cache/clone"), "cache/clone"),
                ("a bare one", lambda: make("cache/mirror", "--bare"), "cache/mirror"),
                ("a worktree of this one", lambda: common.git("worktree", "add", "-q", "--detach", self.wt / "a/cache/wt"), "cache/wt"),
                ("not ignored", lambda: make("own"), "own")]:
            with self.subTest(name):
                self.setUp()
                self.built()
                change()
                if name == "not ignored":
                    self.commit("in it", {"x.txt": "x"}, cwd=self.wt / "a" / path)
                for _ in range(2):  # not merged, then merged
                    code, text = self.kit("drop", "a", "--keep-branch", "x")
                    self.assertEqual((code, (self.wt / "a" / path).is_dir()), (1, True), text)
                    self.assertIn(path, text.replace("\\", "/"))
                    self.assertTrue((self.wt / "a/web/modules/pkg.txt").is_file(), "its link was taken")
                    self.merge("a")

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
            (self.wt / "a/new.txt").write_text("x", encoding="utf-8")
            return "git does not know"

        def unborn():
            common.git("update-ref", "-d", "refs/heads/a")
            return "a stands at no commit"
        for name, change, merged in (("on no branch", lambda: aside("--detach"), False),
                                     ("merged, then on no branch", lambda: aside("--detach"), True),
                                     ("on another branch", lambda: aside("-c", "side"), False),
                                     ("the branch deleted", no_branch, False),
                                     ("the branch deleted under its lane", unborn, True),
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
        self.assertIn("NOT MERGED, kept on branch a: goes on in b", self.kit("batch")[1])

    def test_a_link_that_does_not_go_stops_the_removal(self):
        self.built()
        self.merge("a")
        name = "rmdir" if os.name == "nt" else "unlink"
        real = getattr(os, name)
        for fault, why in ((PermissionError(13, "not allowed"), "not allowed"), (None, "a link is left")):  # None: it only says so
            def out(path, *more, **kw):
                if not str(path).startswith(str(self.wt / "a")):  # `tempfile` uses it too
                    return real(path, *more, **kw)
                if fault:
                    raise fault
            with mock.patch.object(os, name, out):
                code, text = self.kit("drop", "a")
            self.assertEqual((code, self.whole(), (self.wt / "a/a/x.txt").is_file()), (0, True, True), text)
            self.assertIn(why, text)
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

    def test_a_queued_batch_that_has_a_lane_after_all(self):
        """From a start that was killed, or that came between the first look and the lock."""
        def killed():
            common.git("worktree", "add", "-q", "-b", "a", self.wt / "a", "main")

        def between(batch, *more):
            looks.append(batch)
            if len(looks) == 1:
                found = need(batch, *more)
                self.assertIn("STARTED a", self.kit("start", "a")[1])
                return found
            return need(batch, *more)
        need = shared.need
        for name in ("killed", "between"):
            with self.subTest(name):
                self.setUp()
                self.batch("a", tree=None, base=None, **{"from": "main"})
                looks = []
                if name == "killed":
                    killed()
                with mock.patch.object(shared, "need", between if name == "between" else need):
                    self.assertEqual(self.kit("drop", "a", "--keep-branch", "x")[0], 0)
                self.assertEqual((self.state(), (self.wt / "a").exists()), ("closed", False))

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
