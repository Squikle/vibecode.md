"""`kit drop`, `kit batch`: a lane is removed, and nothing shared or unsaved goes with it."""
import contextlib
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import common
from branch import check, half, shared, spare, state
from scratch import DAY, Working


class Drop(Working):
    def whole(self) -> bool:
        return (self.shared / "pkg.txt").is_file()

    def cut(self, keep=("a", "cache", "web"), late=None, code=255):
        """git's own removal, stopped by an open file: it forgets the lane, and part of the folder stays. `late`: a file
        that something writes there meanwhile."""
        real, lane = shared.git, self.wt / "a"

        def git(*args, **more):
            if args[:2] != ("worktree", "remove") or not lane.exists():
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

    IGNORED = {".gitignore": ".work/\nmodules/\ncache/\n.env*\nsecrets/\ndist/*\n!dist/.gitkeep\nout/\nbin/*.key\n*.o\nown-venv/\nenv/\n*.ini\n",
               "dist/.gitkeep": "", "bin/run.sh": "x\n"}

    def test_an_ignored_file_that_nobody_can_make_again(self):
        """It moves to `.work/a/kept/`, and is named until he deletes it. What a tool makes again goes with the lane."""
        his = {".env": "KEY=1\n", "web/.env.local": "KEY=2\n", "secrets/deep/key.txt": "his\n", "bin/a.key": "his\n", "own-venv/pyvenv.cfg": "x\n", "own-venv/lib/x.py": "his\n", "a/remote-desktop.ini": "his\n",
               "secrets/logs/token.txt": "his\n", "out/plan.md": "his\n", "cache/work.log": "his\n"}
        made = ("web/modules2/node_modules/x/index.js", "dist/app.js", "a/x.o", "cache/__pycache__/b.txt", "env/pyvenv.cfg",
                "env/lib/x.py", "own-venv/lib/site-packages/x.py")
        for name, merged, cut in ("merged", True, False), ("kept", False, False), ("the rest of a lane", True, True):
            with self.subTest(name):
                self.setUp()
                self.commit("rules", {**self.IGNORED, ".gitignore": self.IGNORED[".gitignore"] + "node_modules/\n"}, cwd=self.main)
                self.built()
                lane, kept = self.wt / "a", self.work / "a/kept"
                common.write(self.main / ".env", "KEY=0\n")
                common.write(self.main / ".env.same", "as here\n")
                common.write(self.tree / ".env.tree", "as there\n")
                for file, text in {**his, **dict.fromkeys(made, "made\n"), ".env.same": "as here\n", ".env.tree": "as there\n"}.items():
                    common.write(lane / file, text)
                argv = ["drop", "a", *([] if merged else ["--keep-branch", "x"])]
                if merged:
                    self.merge("a")
                if cut:  # and one that a program writes after the look
                    his = {**his, ".env.late": "written since"}
                    with self.cut(("a", "cache", "web"), late=".env.late", code=0):
                        code, said = self.kit(*argv)
                else:
                    code, said = self.kit(*argv)
                self.assertEqual((code, lane.exists(), self.whole()), (0, False, True), said)
                self.assertEqual({p.relative_to(kept).as_posix(): p.read_text("utf-8") for p in kept.rglob("*") if p.is_file()}, his)
                for text in said, self.kit("batch")[1]:
                    self.assertIn(".env", text)
                    self.assertIn(kept.as_posix(), text)
                shutil.rmtree(kept)
                self.assertNotIn(kept.as_posix(), self.kit("batch", "a")[1])

    def test_a_folder_that_ignores_itself(self):
        """Its `.gitignore` is kept too, and what goes with the lane stays ignored until then: the first drop ends it."""
        for name, tracked, his, made in [
                ("an environment around his files", "tool/readme.md", ["tool/scripts/clean.py", "tool/lib/helper.py", "tool/bin/deploy.sh"], "tool/lib/site-packages/x.py"),
                ("node_modules", "a/x.txt", ["tool/plan.md"], "tool/node_modules/x/index.js"),
                ("__pycache__", "a/x.txt", ["tool/plan.md"], "tool/__pycache__/b.txt")]:
            with self.subTest(name):
                self.setUp()
                self.commit("a tool", {tracked: "x\n"}, cwd=self.main)
                self.built(), self.merge("a")
                lane, kept = self.wt / "a", self.work / "a/kept"
                for file in his:  # they are there first
                    common.write(lane / file, "his\n")
                if name.startswith("an env"):
                    done = common.run([sys.executable, "-I", "-m", "venv", "--without-pip", lane / "tool"], 120)
                    self.assertEqual((done.returncode, (lane / "tool/pyvenv.cfg").is_file()), (0, True), done.stderr)
                common.write(lane / "tool/.gitignore", "*\n")  # by the newer ones of its makers
                common.write(lane / made, "made\n")
                code, said = self.kit("drop", "a")
                self.assertEqual((code, lane.exists(), "stays" in said), (0, False, False), said)
                self.assertEqual({x: (kept / x).read_text("utf-8") for x in his}, dict.fromkeys(his, "his\n"))
                self.assertEqual(((kept / "tool/.gitignore").is_file(), (kept / made).exists()), (True, False))

    def test_a_drop_that_stopped_within_an_environment(self):
        """`uv` marks one as a cache too. The mark counts for nothing beside a `pyvenv.cfg`, so that one moves last."""
        self.commit("rules", {".gitignore": "/tool/\n"}, cwd=self.main)
        self.built(), self.merge("a")
        his = ["tool/scripts/clean.py", "tool/src/main.py"]
        for top, version in (self.main, "1"), (self.wt / "a", "2"):
            common.write(top / "tool/CACHEDIR.TAG", "the same in both\n")
            common.write(top / "tool/pyvenv.cfg", f"uv = {version}\n")
        for file in his:
            common.write(self.wt / "a" / file, "his\n")

        def move(src, dst, *more, real=shutil.move, **kw):
            if Path(src).name == "clean.py":
                raise PermissionError(13, "not allowed", "clean.py")
            return real(src, dst, *more, **kw)
        with mock.patch.object(shutil, "move", move):
            self.assertIn("clean.py cannot be moved", self.kit("drop", "a")[1])
        code, said = self.kit("drop", "a")
        self.assertEqual((code, (self.wt / "a").exists()), (0, False), said)
        for file in his:
            self.assertEqual([x.read_text("utf-8") for x in (self.work / "a").glob(f"kept*/{file}")], ["his\n"], said)
            self.assertIn(file, said)

    def test_a_removal_that_took_a_gitignore_first(self):
        """One that hid its own folder. Nobody can tell any more what in it is his: the next drop refuses and names it."""
        for name in "killed", "stopped":
            with self.subTest(name):
                self.setUp()
                self.built(), self.merge("a")
                lane, real = self.wt / "a", shared.git
                common.write(lane / ".venv/.gitignore", "*\n"), common.write(lane / ".venv/lib/x.py", "made\n")

                def git(*args, **more):
                    if args[:2] == ("worktree", "remove"):
                        raise KeyboardInterrupt
                    return real(*args, **more)
                if name == "stopped":  # at an open file, and git forgets the lane
                    with self.cut((".venv",)):
                        self.assertIn("stays", self.kit("drop", "a")[1])
                else:
                    with mock.patch.object(shared, "git", git), self.assertRaises(KeyboardInterrupt):
                        self.kit("drop", "a")
                (lane / ".venv/.gitignore").unlink()
                common.write(lane / ".venv/plan.md", "his\n")
                code, said = self.kit("drop", "a")
                self.assertEqual((code, str(lane) in said, ": .venv/;" in said, ("remove it by hand" if name == "killed" else "the owner deletes these files") in said), (1, True, True, True), said)
                self.assertEqual((lane / ".venv/plan.md").read_text("utf-8"), "his\n")
                shutil.move(lane / ".venv", self.wt / "saved")
                code, said = self.kit("drop", "a")
                self.assertEqual((code, lane.exists()), (0, False), said)

    def test_a_killed_question_loses_no_file(self):
        """A killed git may end with 1, as one that says "not there" does."""
        self.commit("rules", {".gitignore": ".env\n"}, cwd=self.main)
        real, names, name, asked, n = common.run, iter("abcdefghijklmnopqrstuvwxyz"), None, 1, 0
        while asked > n - 1:  # until there was no n-th one to be killed
            if not name or not (self.wt / name).exists():
                name = next(names)
                self.built(name), self.merge(name)
                common.write(self.wt / name / ".env", f"his {name}\n")
            asked = 0

            def run(args, *more, **kw):
                nonlocal asked
                done = real(args, *more, **kw)
                if args[0] == "git" and "rev-parse" in args:
                    asked += 1
                    if asked == n + 1:
                        return subprocess.CompletedProcess(args, 1, "", "")
                return done
            with mock.patch.object(common, "run", run):
                code, said = self.kit("drop", name)
            there = [self.wt / name / ".env", *(self.work / name).glob("kept*/.env")]
            self.assertEqual([x.read_text("utf-8") for x in there if x.exists()], [f"his {name}\n"], (n, code, said))
            n += 1

    def test_a_drop_that_is_tried_again_keeps_one_copy(self):
        self.built(), self.merge("a")
        for file, text in ("c/.gitignore", "*\n"), ("c/note.md", "his\n"):
            common.write(self.wt / "a" / file, text)
        with mock.patch.object(shutil, "move", side_effect=PermissionError(13, "not allowed", "note.md")):
            self.kit("drop", "a"), self.kit("drop", "a")
        self.assertEqual(self.kit("drop", "a")[0], 0)
        self.assertEqual(sorted(x.relative_to(self.work / "a").as_posix() for x in (self.work / "a").glob("kept*/c/*")), ["kept/c/.gitignore", "kept/c/note.md"])

    def test_an_ignored_file_that_cannot_be_moved(self):
        self.commit("rules", self.IGNORED, cwd=self.main)
        self.built(), self.merge("a")
        common.write(self.wt / "a/.env", "his")
        with mock.patch.object(shutil, "move", side_effect=PermissionError(13, "not allowed", ".env")):
            code, said = self.kit("drop", "a")
        self.assertIn(f"{(self.wt / 'a').as_posix()} stays, as .env cannot be moved", self.record("a/closed.json")["kept"])
        self.assertIn("That is the only copy", self.record("a/closed.json")["kept"])
        self.assertEqual((code, (self.wt / "a/.env").read_text("utf-8")), (0, "his"), said)
        self.assertIn("stays: .env cannot be moved", said)
        common.write(self.work / "a/kept/.env", "of an earlier try")
        self.assertEqual((self.kit("drop", "a")[0], (self.wt / "a").exists()), (0, False))
        self.assertEqual([(self.work / x / ".env").read_text("utf-8") for x in ("a/kept", "a/kept2")], ["of an earlier try", "his"])
        kept = (self.work / "a/kept").as_posix()
        self.assertIn(f"kept in {kept} (.env) and {kept}2 (.env): only the owner", self.record("a/closed.json")["kept"])
        (self.work / "a/kept/.env").unlink()
        self.assertIn(f"kept in {kept}2: only the owner", self.kit("batch")[1])

    def test_a_file_on_a_path_that_git_does_not_list_by_itself(self):
        """Over 259 signs on Windows, with `core.longpaths` off, as it is unless he turns it on."""
        deep = "/".join(["d" * 50] * 5)
        for name, file, merged in ("ignored", f"secrets/{deep}/key.txt", True), ("not committed", f"a/{deep}/work.txt", True), \
                ("not committed, not merged", f"a/{deep}/work.txt", False):
            with self.subTest(name):
                self.setUp()
                common.git("config", "core.longpaths", "false")
                self.commit("rules", self.IGNORED, cwd=self.main)
                self.built()
                lane, kept = half.long(self.wt / "a"), half.long(self.work / "a/kept")
                (lane / file).parent.mkdir(parents=True)
                (lane / file).write_text("his")
                argv = ["drop", "a", *([] if merged else ["--keep-branch", "x"])]
                if merged:
                    self.merge("a")
                for _ in range(2):  # the second one was the one that lost it
                    code, said = self.kit(*argv)
                there = (kept if name == "ignored" else lane) / file
                self.assertEqual((there.is_file(), lane.exists(), code), (True, name != "ignored", int(name != "ignored")), said)
                self.assertIn("key.txt" if name == "ignored" else "not committed: a/ddd", said)

    def test_an_ignored_folder_of_many_files(self):
        """It moves whole by one rename, with what is in it. One that cannot be renamed stays, and its lane with it."""
        rename, seen = os.rename, []
        for name, merged, fault in ("moved", True, None), ("another disk", True, OSError(18, "Cross-device link")), \
                ("held open", False, PermissionError(13, "not allowed")):
            with self.subTest(name):
                self.setUp()
                self.commit("rules", {".gitignore": ".work/\nmodules/\ncache/\n.env*\n/web/data/\n"}, cwd=self.main)
                self.built()
                lane, kept = self.wt / "a", self.work / "a/kept"
                (lane / "web/data/deep").mkdir(parents=True)
                for n in range(spare.MANY + 1):
                    (lane / f"web/data/{n}.json").write_text(str(n))
                (lane / "web/data/deep/x.txt").write_text("deep")
                common.write(lane / ".env", "his")

                def move(src, dst, *more, **kw):
                    if Path(src).name == "data":
                        seen.append(dst)
                        if fault:
                            raise fault
                    return rename(src, dst, *more, **kw)
                argv = ["drop", "a", *([] if merged else ["--keep-branch", "x"])]
                if merged:
                    self.merge("a")
                with mock.patch.object(os, "rename", move):
                    code, said = self.kit(*argv)
                there = (lane if fault else kept) / "web/data"
                self.assertEqual((code, lane.exists(), len(list(there.iterdir())), (there / "deep/x.txt").read_text(), (kept / ".env").read_text()),
                                 (0 if merged else 1, bool(fault), spare.MANY + 2, "deep", "his"), said)
                self.assertIn("web/data cannot be moved to" if fault else f"web/data/ (more than {spare.MANY} files), so main", said)
                if merged:
                    self.assertIn(".env", self.record("a/closed.json")["kept"])
                    self.assertEqual(fault is not None, "web/data cannot be moved" in self.record("a/closed.json")["kept"])
                self.assertEqual((self.kit(*argv)[0], lane.exists(), len(list(kept.rglob("web/data/*.json")))), (0, False, spare.MANY + 1))
                self.assertNotIn("stays", self.record("a/closed.json")["kept"])
        self.assertEqual(len(seen), 3)

    def test_which_ignored_files_a_tool_makes(self):
        many = [f"data/{n}.json" for n in range(spare.MANY + 1)]
        for files, project, kept in [
                ([".env", "a/.env"], ["a/x.txt"], [".env", "a/.env"]),
                (many, [], ["data"]), (many[1:], [], many[1:]), (many, ["data/readme.md"], many), (many, ["data/.gitkeep"], many),
                ([*many, "notes/a.md"], [], ["data", "notes/a.md"]), ([f"{x}.txt" for x in many], ["data/a.md", "b.md"], [f"{x}.txt" for x in many]),
                ([f"deep/{x}" for x in many], ["deep/a.md"], ["deep/data"]), ([str(n) for n in range(300)], [], [str(n) for n in range(300)]),
                (["Dist/x.js", "a/dist/deep/x.js"], ["a/x.txt"], []),
                (["dist/local.env"], ["dist/make.sh"], ["dist/local.env"]),  # the project's own folder
                (["dist/local.env"], ["dist/.gitkeep"], []),
                (["build/deep/dist/x.js"], ["build/make.sh"], []),
                *([[f"{x}/a.md"], [], [f"{x}/a.md"]] for x in ("logs", "tmp", "temp", "build", "bin", "out", "target", "vendor", "cache", "coverage", "obj")),
                (["work.log", "a.tmp", "ca.a", "model.obj", "x.exe"], [], ["work.log", "a.tmp", "ca.a", "model.obj", "x.exe"]),
                (["w/CACHEDIR.TAG", "w/a/b.txt", "v/b.txt"], [], ["v/b.txt"]),
                (["a/remote-desktop.ini", "my-thumbs.db", "x.DS_Store", "my.coverage"], [], ["a/remote-desktop.ini", "my-thumbs.db", "x.DS_Store", "my.coverage"]),
                (["a/Desktop.ini", ".DS_Store", "a/.coverage", ".eslintcache", "tsconfig.tsbuildinfo"], [], []),
                (["w/my-pyvenv.cfg", "w/lib/x.py", "v/notes-CACHEDIR.TAG"], [], ["w/my-pyvenv.cfg", "w/lib/x.py", "v/notes-CACHEDIR.TAG"]),
                (["w/lib/site-packages/x.py", *(odd := [f"w/{x}" for x in ("pyvenv.cfg", ".gitignore", "CACHEDIR.TAG", "bin/pip", "lib/c.py", "scripts/d.py", "notes.md")])], [], odd),
                *([[f"{x}/pyvenv.cfg", f"{x}/lib/c.py", f"a/{x}/lib/c.py"], [], [f"a/{x}/lib/c.py"]] for x in ("env", ".env", "virtualenv")),
                ([".venv/pyvenv.cfg", ".venv/etc/x.json"], [], []),
                (["dist/pass.txt"], ["dist/.gitlab-ci.yml"], ["dist/pass.txt"]),
                (["x.CLASS", "a.pyc", "Thumbs.db", "log"], [], ["log"]),
                (["same.txt", "other.txt"], [], ["other.txt"])]:
            with self.subTest(files[-1], project=project):
                self.assertEqual(spare._wanted(files, project, lambda x: x == "same.txt"), kept)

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
        self.assertFalse((self.wt / "a").exists())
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
        (tree / "cache" / "mine.pyc").write_text("x", encoding="utf-8")
        engine = common.engine()
        engine.start("builder", "a", "go", "k", "m", "high")
        self.merge("a")
        self.assertEqual(self.kit("drop", "a"), (0, "DROPPED a"))
        self.assertFalse(tree.exists())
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
        head = self.at()
        with common.lock(f"check-a-{head[:8]}"):
            self.assertEqual(self.kit("drop", "a", "--keep-branch", "not needed")[0], 3)
        self.assertEqual(self.kit("drop", "a", "--keep-branch", "not needed"), (0, "DROPPED a"))
        self.assertEqual((tree.exists(), self.kept()), (False, [head]))
        rec = self.record("a/closed.json")
        self.assertEqual((rec["as"], rec["why"]), ("dropped", "not needed"))
        line = f"BATCH a closed head={head[:12]} since {rec['at']} (NOT MERGED, kept in .work/kit/kept/a.bundle: not needed)"
        self.assertIn(line, self.kit("batch")[1])
        common.git("merge", "-q", "--no-edit", head, cwd=self.main)
        self.assertNotIn("BATCH a", self.kit("batch")[1])

    def test_commits_that_no_look_would_find(self):
        """Each row: what became of the lane, then the commit that is kept in the job's record, or what the refusal says."""
        def aside(*how):
            common.git("switch", "-q", *how, cwd=self.wt / "a")
            return self.commit("aside", {"a/aside.txt": "x"}, cwd=self.wt / "a")

        def elsewhere():
            head = self.at()
            self.put("a/ready.json", {"id": "a", "base": self.shas[4], "head": head, "round": 1, "at": f"{DAY}20:00:00"})
            common.git("switch", "-q", "--detach", "main", cwd=self.wt / "a")
            return head

        def deleted():
            head = self.at()
            shutil.rmtree(self.wt / "a")
            return head

        def unknown():
            common.git("worktree", "lock", self.wt / "a")
            (self.wt / "a/.git").unlink()
            common.git("worktree", "unlock", self.wt / "a")
            common.git("worktree", "prune")
            (self.wt / "a/new.txt").write_text("x", encoding="utf-8")
            return "git does not know"

        def unborn():
            common.git("symbolic-ref", "HEAD", "refs/heads/none", cwd=self.wt / "a")
            return "a stands at no commit"
        for name, change, merged in (("one more commit", lambda: aside("--detach"), False),
                                     ("merged, then one more", lambda: aside("--detach"), True),
                                     ("on another branch", lambda: aside("-c", "side"), False),
                                     ("handed in, then its folder at another commit", elsewhere, False),
                                     ("its folder deleted by hand", deleted, False), ("merged, one more, then deleted", lambda: aside("--detach") and deleted(), True),
                                     ("its folder at no commit", unborn, True),
                                     ("a folder git forgot", unknown, True)):
            with self.subTest(name):
                self.setUp()
                self.built()
                if merged:
                    self.merge("a")
                word = change()
                code, text = self.kit("drop", "a", "--keep-branch", "x")
                if " " not in word:
                    self.assertEqual((code, word in self.kept(), "NOT MERGED" in self.kit("batch")[1]), (0, True, True), text)
                    self.assertEqual(common.git("for-each-ref", "refs/kit"), "")
                    continue
                self.assertEqual((code, (self.wt / "a/a/x.txt").exists()), (1, True), text)
                self.assertIn(word, text)
                self.assertFalse((self.work / "a/closed.json").exists())

    def test_a_commit_that_only_the_lane_s_log_names(self):
        """Its builder took it back, or made it beside the work. That log goes with the lane, by the tick too: nobody heard of it. One made anew, or
        taken in again, is not meant."""
        lane = lambda: self.wt / "a"

        def back():
            lone = self.commit("alone", {"a/alone.txt": "hours of work"}, cwd=lane())
            common.git("reset", "-q", "--hard", "HEAD~", cwd=lane())
            return lone

        def below():
            """The one on top was made anew and is taken along, this one is not."""
            lone = self.commit("alone", {"a/alone.txt": "hours of work"}, cwd=lane())
            self.commit("top", {"a/top.txt": "1"}, cwd=lane()), common.git("commit", "-q", "--amend", "-m", "top, anew", cwd=lane())
            top = self.at()
            common.git("reset", "-q", "--hard", "HEAD~2", cwd=lane()), common.git("cherry-pick", top, cwd=lane())
            return lone

        def beside():
            head = self.at()
            common.git("switch", "-q", "--detach", "main", cwd=lane())
            lone = self.commit("alone", {"a/alone.txt": "hours of work"}, cwd=lane())
            common.git("switch", "-q", "--detach", head, cwd=lane())
            return lone

        def anew():
            self.commit("old", {"a/more.txt": "1"}, cwd=lane()), common.git("commit", "-q", "--amend", "-m", "new", cwd=lane())

        def again():
            lone = back()
            self.commit("other", {"a/other.txt": "1"}, cwd=lane()), common.git("cherry-pick", lone, cwd=lane())
        for change in back, below, beside, anew, again:
            for merged, gone in (True, ""), (False, ""), (True, "its folder"), (True, "its .git"):
                with self.subTest(change.__name__, merged=merged, gone=gone):
                    self.setUp()
                    self.built()
                    lone, head = change(), self.at()
                    if merged:
                        self.merge("a")
                    if gone:
                        shutil.rmtree(lane()) if "folder" in gone else (lane() / ".git").unlink()
                    there = shared.in_main(head)  # one commit, squashed in the same second, is the very same one
                    code, text = self.kit("drop", "a", *([] if merged else ["--keep-branch", "x"]))
                    said = self.record("a/closed.json")["kept"]
                    self.assertEqual((code, lane().exists(), self.kept()), (0, False, [head] * (not there) + [lone] * bool(lone)), text)
                    self.assertEqual((said or "").count(lone[:12]) if lone else said, 1 if lone else None)
                    self.assertTrue(not lone or said in text and "/.work/kit/kept/a.bundle" in said, text)
                    self.assertEqual(("NOT MERGED" in self.kit("batch")[1], common.git("for-each-ref", "refs/kit")), (not merged, ""))

    def test_a_subject_with_a_letter_that_ends_a_line_elsewhere(self):
        """Python cuts a line there, git does not. The rest was taken for a commit, so that job could never be dropped."""
        for sign in "\v", "\f", "\x1c", "\x85", "\u2028", "\r":
            with self.subTest(ascii(sign)):
                self.setUp()
                self.built()
                lone = self.commit(f"look at{sign}main now", {"a/alone.txt": "1"}, cwd=self.wt / "a")
                common.git("reset", "-q", "--hard", "HEAD~", cwd=self.wt / "a")
                head = self.commit(f"for{sign}ibecode", {"a/more.txt": "1"}, cwd=self.wt / "a")
                self.merge("a")
                self.assertEqual((self.kit("drop", "a"), self.kept(), (self.wt / "a").exists()), ((0, mock.ANY), [head, lone], False))

    def test_a_log_that_cannot_be_read_is_not_an_empty_one(self):
        self.built()
        self.merge("a")
        real = shared.told

        def told(*args, **more):
            return common.refuse("git log: it broke off", "see git's message") if args[0] == "log" and "-g" in args else real(*args, **more)
        with mock.patch.object(shared, "told", told):
            code, text = self.kit("drop", "a")
        self.assertEqual((code, (self.wt / "a/a/x.txt").is_file(), (self.work / "a/closed.json").exists()), (1, True, False), text)
        self.assertIn("it broke off", text)
        self.assertEqual(self.kit("drop", "a"), (0, "DROPPED a"))

    def test_the_second_run_writes_over_nothing_that_the_first_one_kept(self):
        """The first met an open file, and git had forgotten the lane by then, its log too."""
        self.built()
        lane, handed = self.wt / "a", self.at()
        lone = self.commit("alone", {"a/alone.txt": "hours of work"}, cwd=lane)
        common.git("reset", "-q", "--hard", "HEAD~", cwd=lane)
        self.merge("a")
        late = self.commit("late", {"a/late.txt": "1"}, cwd=lane)
        with self.cut():
            self.assertEqual(self.kit("drop", "a", "--keep-branch", "x")[0], 0)
        first = self.record("a/closed.json")
        self.assertEqual((first["left"], first["kept_at"], self.kept()), (lane.as_posix(), late, [late, lone]))
        self.assertTrue(shared.within(handed, late))
        code, text = self.kit("drop", "a")
        self.assertEqual((code, lane.exists(), self.kept(), self.record("a/closed.json")), (0, False, [late, lone], {**first, "left": None}), text)

    def test_what_is_kept_outlives_the_folder_of_its_job(self):
        """Every agent may delete `.work/<job>/`, none below `.work/kit/`. Its record is gone then, and the list names the file all the same."""
        self.built()
        head, file = self.at(), self.work / "kit/kept/a.bundle"
        self.assertEqual(self.kit("drop", "a", "--keep-branch", "x")[0], 0)
        self.assertEqual([x.name for x in self.work.glob("*/*.bundle")], [])
        self.assertIn("NOT MERGED, kept in .work/kit/kept/a.bundle: x", self.kit("batch")[1])
        shutil.rmtree(self.work / "a")
        self.assertIn(f"BATCH a gone head={head[:12]} (kept in .work/kit/kept/a.bundle; its record is gone, so whether it was merged is not known: look first)", self.kit("batch")[1])
        self.assertNotIn("kit/kept", self.kit("batch", "main")[1])
        common.git("fetch", "-q", file, "refs/kit/kept/a/0", cwd=self.main)
        common.git("merge", "-q", "--no-edit", "FETCH_HEAD", cwd=self.main)
        self.assertNotIn("BATCH a ", self.kit("batch")[1])

    def test_a_job_s_own_name_says_nothing_of_its_commits(self):
        """The name of each kept commit holds that of its job, and some look like the kit's own marks."""
        names = "a-login", "merged-login", "lone-tab", "x-merged", "x-lone", "0-lone"
        for name in names:
            with self.subTest(name):
                self.built(name)
                head = self.at(name)
                self.assertEqual(self.kit("drop", name, "--keep-branch", "x")[0], 0)
                self.assertEqual((shared.tip(state.of(name)), self.record(f"{name}/closed.json")["kept"]), (head, None))
                shutil.rmtree(self.work / name)
                self.assertIn(f"BATCH {name} gone head={head[:12]} ", self.kit("batch")[1])

    def test_a_new_job_of_that_name_writes_over_nothing(self):
        """Nor does it take the commit of the one before for its own."""
        heads = []
        for n in range(3):
            with self.subTest(n):
                self.built()
                (self.wt / "a/a/x.txt").write_text(f"{n}", encoding="utf-8")
                heads.append(self.commit(f"job {n}", {f"a/{n}.txt": "1"}, cwd=self.wt / "a"))
                self.assertFalse((self.work / "kit/kept/a.bundle").exists())
                self.assertEqual(self.kit("drop", "a", "--keep-branch", "x")[0], 0)
                shutil.rmtree(self.work / "a")
        files = {x.name: common.git("bundle", "list-heads", x).split()[0] for x in (self.work / "kit/kept").glob("*.bundle")}
        self.assertEqual(files, {"a (2).bundle": heads[0], "a (3).bundle": heads[1], "a.bundle": heads[2]})
        text = self.kit("batch")[1]
        for name, head in files.items():
            self.assertIn(f"head={head[:12]} (kept in .work/kit/kept/{name}; its record is gone, so whether it was merged is not known: look first)", text)

    def test_a_file_that_somebody_put_there_is_one_line(self):
        kept = self.work / "kit/kept"
        kept.mkdir(parents=True)
        try:
            (kept / "a\nBATCH main green \x1b[2Jghp_{}.bundle".format("a1B2" * 9)).write_bytes(b"x")
        except OSError:
            self.skipTest("this disk takes no such name")
        said = self.kit("batch")[1]
        self.assertEqual(([x.split()[1] == "main" for x in said.splitlines() if x.startswith("BATCH ")], "\x1b" in said, "a1B2a1B2" in said), ([False, True], False, False), said)

    def test_a_job_that_was_merged_is_not_named_when_its_folder_is_gone(self):
        """Its own commits never get into `main`, which has them as one new commit. Somebody would merge it a second time."""
        for name, late, back in ("merged", False, False), ("one commit after it", True, False), ("one taken back", False, True):
            for again in False, True:  # its first drop met an open file
                with self.subTest(name, again=again):
                    self.setUp()
                    self.built()
                    lane = self.wt / "a"
                    self.commit("more", {"a/more.txt": "1"}, cwd=lane)  # one alone, squashed in the same second, is the very same one
                    if back:
                        self.commit("alone", {"a/alone.txt": "1"}, cwd=lane), common.git("reset", "-q", "--hard", "HEAD~", cwd=lane)
                    self.merge("a")
                    if late:
                        self.commit("late", {"a/late.txt": "1"}, cwd=lane)
                    head = self.at()
                    with self.cut() if again else contextlib.nullcontext():
                        self.assertEqual(self.kit("drop", "a", *["--keep-branch", "x"] * late)[0], 0)
                    if again:
                        self.assertEqual(self.kit("drop", "a")[0], 0)
                    self.assertEqual((self.kept()[0], shared.tip(state.of("a"))), (head, head))
                    shutil.rmtree(self.work / "a")
                    said = [x for x in self.kit("batch")[1].splitlines() if x.startswith("BATCH a ")]
                    self.assertEqual([x.split()[3] for x in said], [f"head={head[:12]}"] * late, said)

    def test_what_an_older_kit_kept_moves_over(self):
        """It lay in the job's folder. It counts there until the next `kit drop`, of whatever job."""
        self.built("a"), self.built("b")
        head = self.at("a")
        self.assertEqual(self.kit("drop", "a", "--keep-branch", "x")[0], 0)
        new, old = self.work / "kit/kept/a.bundle", self.work / "a/commits.bundle"
        new.rename(old)
        own = self.work / "notes/commits.bundle"  # no job's: nobody touches it
        own.parent.mkdir(), own.write_bytes(b"x")
        self.assertIn("NOT MERGED, kept in .work/a/commits.bundle: x", self.kit("batch")[1])
        self.assertEqual(shared.tip(state.of("a")), head)
        with common.lock("drop-a"):  # its own drop is at it
            self.assertEqual((self.kit("drop", "b", "--keep-branch", "x")[0], old.is_file(), new.exists()), (0, True, False))
        self.assertEqual((self.kit("drop", "b")[0], old.exists(), new.is_file(), own.is_file()), (0, False, True, True))
        self.assertIn("NOT MERGED, kept in .work/kit/kept/a.bundle: x", self.kit("batch")[1])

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
        self.assertEqual(self.kept()[0], late)
        self.assertIn("NOT MERGED, kept in .work/kit/kept/a.bundle: goes on in b", self.kit("batch")[1])

    def test_a_link_that_does_not_go_stops_the_removal(self):
        self.built()
        self.merge("a")
        name = "rmdir" if os.name == "nt" else "unlink"
        real = getattr(os, name)
        for fault, why in ((PermissionError(13, "not allowed"), "not allowed"), (None, "a link is left")):  # None: it only says so
            def out(path, *more, **kw):
                if str(self.wt / "a") not in str(path):  # `tempfile` uses it too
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

    def test_a_commit_in_the_last_moment(self):
        """git asks for open files before it removes a lane, not for a commit that nobody has."""
        self.built()
        lane, real, late = self.wt / "a", spare.keep, []

        def keep(*args):
            why = real(*args)
            late.extend([] if late else [self.commit("late", {"a/late.txt": "l\n"}, cwd=lane)])
            return why
        with mock.patch.object(spare, "keep", keep):
            code, said = self.kit("drop", "a", "--keep-branch", "x")
            self.assertEqual((code, self.at()), (1, late[0]), said)
            self.assertIn("got a commit just now", said)
            self.assertEqual(self.kit("drop", "a", "--keep-branch", "x"), (0, "DROPPED a"))
        self.assertIn(late[0], self.kept())

    def test_a_gate_whose_wrapper_is_gone_still_runs(self):
        self.built()
        head, drop = self.at(), ("drop", "a", "--keep-branch", "not needed")
        self.put(f"ci/{head[:8]}/gate.pid", f"pid {os.getpid()}\n")
        code, text = self.kit(*drop)
        self.assertEqual((code, (self.wt / "a").exists()), (3, True), text)
        self.assertIn(f"the gate of a runs; fix: kit gate cancel {head[:12]}", text)
        (self.work / f"ci/{head[:8]}/gate.pid").unlink()
        self.assertEqual(self.kit(*drop), (0, "DROPPED a"))

    def test_no_gate_begins_while_the_lane_goes(self):
        """The tick starts a cancelled one once more. It would step into the folder that git is emptying."""
        self.built()
        head, real, looked = self.at(), spare.keep, []

        def keep(*args):
            with mock.patch.object(common, "detach") as begun, mock.patch.object(check, "STARTS_S", 0):
                check.launch("a", head, self.wt / "a")
                looked.append(begun.called)
            return real(*args)
        with mock.patch.object(spare, "keep", keep):
            self.assertEqual(self.kit("drop", "a", "--keep-branch", "x"), (0, "DROPPED a"))
        self.assertEqual(set(looked), {False})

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
            common.git("worktree", "add", "-q", "--detach", self.wt / "a", "main")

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
