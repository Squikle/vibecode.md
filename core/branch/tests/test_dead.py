"""`kit drop --dead`: only what `main` holds and nobody uses goes, and what is written down brings it back."""
import os
import re
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

import common
from branch import dead, shared
from scratch import Working


class Dead(Working):
    def lane(self, name, files=None, *, merged=True, days=5, detached=False) -> str:
        """A worktree that nobody made with the kit: its commit. Its head last moved `days` ago."""
        tree = self.wt / name
        common.git("worktree", "add", "-q", *(["--detach", tree, "main"] if detached else ["-b", name, tree, "main"]))
        at = f"{int(time.time() - days * 86400)} +0000"
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": at, "GIT_AUTHOR_DATE": at}):
            head = self.commit(name, files if files is not None else {f"{name}/x.txt": "x\n"}, cwd=tree)
        if merged:
            common.git("merge", "-q", "--no-ff", "-m", f"Merge {name}", head, cwd=self.main)
        self.old(name, days)
        return head

    def old(self, name, days=5):
        git = common.git("rev-parse", "--absolute-git-dir", cwd=self.wt / name)
        when = time.time() - days * 86400
        os.utime(os.path.join(git, "logs", "HEAD"), (when, when))

    def there(self) -> set[str]:
        return {x.name for x in self.wt.iterdir() if x.is_dir()} - {"main"}

    def test_one_of_each_kind(self):
        head = self.lane("done")
        loose = self.lane("loose", detached=True)
        self.lane("linked")
        shared.link(self.shared, self.wt / "linked" / "web" / "modules")
        self.lane("cached"), common.write(self.wt / "cached" / "cache" / "CACHEDIR.TAG", "x")
        self.lane("changed"), common.write(self.wt / "changed" / "new.txt", "hours of work")
        self.lane("ignored"), common.write(self.wt / "ignored" / "cache" / ".env", "a key")
        self.lane("open", merged=False, days=1)
        self.lane("left", merged=False, days=9)
        self.lane("talked"), self.lane("titled"), self.lane("busy", days=0), self.lane("locked"), self.lane("gated"), self.lane("job")
        common.git("worktree", "lock", self.wt / "locked")
        self.lane("release-2"), self.lane("halfway")
        git = common.git("rev-parse", "--absolute-git-dir", cwd=self.wt / "halfway")
        common.write(Path(git) / "BISECT_LOG", "x")
        self.put("job/batch.json", {"id": "job", "title": "job", "branch": "job", "base": self.shas[4], "tree": (self.wt / "job").as_posix(),
                                    "touch": ["job/"], "at": "2026-12-21T20:00:00"})
        common.git("branch", "mark", "main~1"), common.git("branch", "bare", head)
        for name in "mark", "bare":
            os.utime(self.tree / ".git/logs/refs/heads" / name, (1e9, 1e9))
        common.git("worktree", "add", "-q", "--detach", self.work / "tool", head)
        now = shared.now()
        said = {"role": "x", "parent": None, "ours": False, "busy": False, "waits": False, "updated": now, "last": now, "closed": False}
        self.put("kit/fake.json", {"sessions": [{**said, "id": "1", "title": "a chat", "batch": None, "folder": str(self.wt / "talked" / "web")},
                                                {**said, "id": "2", "title": "builder titled, again", "batch": None},
                                                {**said, "id": "3", "title": "about linked", "batch": None, "closed": True}]})
        self.put(f"ci/{common.git('rev-parse', 'gated')[:8]}/gate.pid", f"pid {os.getpid()}\n")
        every, branches = self.there(), common.git("branch", "--format=%(refname:short)")
        code, text = self.kit("drop", "--dead")
        self.assertEqual((code, self.there(), common.git("branch", "--format=%(refname:short)")), (0, every, branches), text)
        goes = {"done", "loose", "linked", "cached"}
        self.assertEqual({x.split(":")[0].split(" ", 1)[1] for x in text.splitlines() if x.startswith("GOES ")}, {*goes, "branch bare"}, text)
        looks = {x.split(": ")[0][5:]: x.split(": ", 1)[1] for x in text.splitlines() if x.startswith("LOOK ")}
        self.assertEqual(set(looks), {"changed", "ignored", "left", "branch mark"}, text)
        self.assertIn("not new.txt", looks["changed"])
        self.assertIn("cache/.env", looks["ignored"])
        for name, why in (("open", "not merged yet"), ("talked", "a session is there"), ("titled", "a session is there"), ("busy", "not long ago"), ("locked", "locked"),
                          ("gated", "a gate runs"), ("job", "a job of the kit"), ("release-2", "more than one job"), ("halfway", "in the middle"), ("tool", "under .work"),
                          ("main", "own folder")):
            with self.subTest(name):
                self.assertTrue([x for x in text.splitlines() if x.startswith("STAYS ") and why in x.split(": ")[0] and name in x.split(": ")[1].split(", ")], text)
        self.assertIn("5 would go, 4 to look at, ", text)
        code, text = self.kit("drop", "--dead", "--go")
        self.assertEqual((code, self.there()), (0, every - goes), text)
        self.assertEqual((self.shared / "pkg.txt").read_text(), "shared")
        self.assertEqual(set(branches.split()) - set(common.git("branch", "--format=%(refname:short)").split()), {"done", "linked", "cached", "bare"})
        back = [x.split(" ", 1)[1] for x in common.read(self.work / "kit/dead.log").splitlines()]
        self.assertEqual(len(back), 5)
        for line in (x for x in back if "'done'" in x or loose in x):
            for part in line.split(" && "):
                subprocess.run([x.strip("'") for x in re.findall(r"'[^']*'|\S+", part)], check=True, capture_output=True)
        self.assertEqual((common.git("rev-parse", "done"), common.git("rev-parse", "HEAD", cwd=self.wt / "loose")), (head, loose))
        self.assertTrue((self.wt / "done/done/x.txt").is_file())

    def test_a_commit_that_only_the_worktree_s_own_log_names(self):
        """Made off its branch, or taken back, in a worktree or of a branch that has none any more: it stays, also with the time
        and the words of another, and also a merge with work in it. One that was only made anew does not count."""
        names = "off", "solved", "back", "anew", "again", "bare back", "bare anew"
        tree, lost, times = {x: self.wt / x.replace(" ", "-") for x in names}, {}, {}
        for name in names:
            self.lane(tree[name].name, merged=False)
            times[name] = common.git("log", "-1", "--format=%at +0000", "HEAD", cwd=tree[name])
        other = self.commit("other", {"q.txt": "q\n"}, cwd=self.main)
        for name in "off", "solved", "again":
            common.git("switch", "-q", "--detach", cwd=tree[name])
        for name in "off", "back", "again", "bare back":
            with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": times[name], "GIT_AUTHOR_DATE": times[name]}):
                lost[name] = self.commit(tree[name].name, {"alone.txt": f"hours of work on {name}\n"}, cwd=tree[name])
        common.git("merge", "-q", "--no-ff", "--no-commit", other, cwd=tree["solved"])
        lost["solved"] = self.commit("solved", {"solved.txt": "by hand\n"}, cwd=tree["solved"])
        for name in "off", "solved", "again":
            common.git("switch", "-q", name, cwd=tree[name])
        common.git("cherry-pick", lost.pop("again"), cwd=tree["again"])
        for name in "back", "bare back":
            common.git("reset", "-q", "--hard", "HEAD~1", cwd=tree[name])
        for name in "anew", "bare anew":
            common.write(tree[name] / "anew.txt", "more"), common.git("add", "-A", cwd=tree[name])
        common.git("commit", "-q", "--amend", "-m", "anew, with more in it", cwd=tree["anew"])
        common.git("commit", "-q", "--fixup", "HEAD", cwd=tree["bare anew"])
        with mock.patch.dict(os.environ, {"GIT_SEQUENCE_EDITOR": ":"}):
            common.git("rebase", "-q", "-i", "--autosquash", "main", cwd=tree["bare anew"])
        for name in names:
            branch = tree[name].name
            common.git("merge", "-q", "--no-ff", "-m", f"Merge {branch}", branch, cwd=self.main)
            if branch == name:
                self.old(name)
            else:
                common.git("worktree", "remove", tree[name])
                os.utime(self.tree / ".git/logs/refs/heads" / branch, (time.time() - 5 * 86400,) * 2)
        code, text = self.kit("drop", "--dead", "--go")
        self.assertEqual((code, self.there()), (0, {"off", "solved", "back"}), text)
        self.assertEqual({*common.git("branch", "--format=%(refname:short)").split()} & {x.name for x in tree.values()}, {"off", "solved", "back", "bare-back"}, text)
        for name, commit in lost.items():
            self.assertIn(f"git branch <name> {commit[:7]}", text, name)

    def test_one_that_cannot_be_read_ends_no_list(self):
        """It is a row to look at, with git's reason, and stays. The others are listed, and go."""
        self.lane("done")
        broken = {"index": ("index", b"x"), "headless": ("HEAD", b"rubbish\n"), "nowhere": ("HEAD", b"1" * 40 + b"\n"), "empty": ("HEAD", b"")}
        for name, (file, data) in broken.items():
            self.lane(name)
            (Path(common.git("rev-parse", "--absolute-git-dir", cwd=self.wt / name)) / file).write_bytes(data)
        real = dead._own_git

        def own(path):  # what is asked before anybody looks into it can fail too
            return common.refuse("git: it broke off", "see git's message") if path.name == "asked" else real(path)
        self.lane("asked")
        self.addCleanup(mock.patch.stopall), mock.patch.object(dead, "_own_git", own).start()
        broken["asked"] = None
        for argv, there in ([], {"done", *broken}), (["--go"], {*broken}):
            code, text = self.kit("drop", "--dead", *argv)
            self.assertEqual((code, self.there()), (0, there), text)
            self.assertIn("GONE done" if argv else "GOES done", text)
            looks = {x.split(": ")[0][5:]: x for x in text.splitlines() if x.startswith("LOOK ")}
            self.assertEqual({*looks} & {*broken}, {*broken}, text)
            self.assertIn("it cannot be looked into: git status in ", looks["index"])
            self.assertIn("it cannot be looked into: git: it broke off", looks["asked"])

    def test_nobody_knows_who_works_there(self):
        self.lane("done")
        self.put("kit/fake.json", {"away": True})
        code, text = self.kit("drop", "--dead", "--go")
        self.assertEqual((code, self.there()), (0, {"done"}), text)
        self.assertIn("the coding tool does not say who works where: done", text)

    def test_it_changed_since_it_was_listed(self):
        self.lane("done"), self.lane("more"), self.lane("wanted")
        real, late = dead._take, self.wt / "done/late.txt"

        def take(*args, **more):
            late.write_text("just now", encoding="utf-8")
            return real(*args, **more)
        with mock.patch.object(dead, "_take", take):
            code, text = self.kit("drop", "--dead", "--go", "--keep", "wanted", "x")
        self.assertEqual((code, self.there(), late.is_file()), (0, {"done", "wanted"}, True), text)
        self.assertIn("kept by --keep: wanted", text)
        self.assertIn("but not late.txt: done", text)

    def test_the_words_and_the_line_of_kit_batch(self):
        for argv in ["--go"], ["a", "--keep", "b"], ["a", "--dead"], ["--dead", "--lock", "x"]:
            self.assertEqual(self.kit("drop", *argv)[0], 2)
        for n in range(4):
            self.lane(f"l{n}")
        self.lane("open", merged=False)
        self.assertNotIn("dead lanes", self.kit("batch")[1])
        self.lane("l4")
        self.assertEqual(self.kit("batch")[1].splitlines()[-1], "5 dead lanes: the coordinator runs kit drop --dead")
        self.assertNotIn("dead lanes", self.kit("batch", "main")[1])


if __name__ == "__main__":
    unittest.main()
