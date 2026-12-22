"""The owner's yes of 2026-12-21: a builder undoes and deletes files inside its own lane. The main checkout, another lane
and what a link in the lane points at stay closed, also when they lie in the temp folder, as every tree here does. A row
runs in one of these folders: `main` (the session's own start), `mine`, `other`, `scratch` (a worktree in the temp folder)."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import guard_run

MINE, OPEN, SHUT, GIT, DEL = "mine", "", "refused", "git-guard", "delete-guard"
CASES = [  # (where, the builder's command, "" or the guard that refuses)
    # undo: its own lane by workdir, `cd`, `-C` or a block
    (MINE, "git checkout -- src/a.js", OPEN), (MINE, "git restore src/a.js", OPEN), (MINE, "git restore --staged .", OPEN),
    (MINE, "git checkout HEAD -- src/a.js", OPEN), (MINE, "if ($x) { git restore src/a.js }", OPEN),
    ("main", 'cd "{mine}"; git checkout -- src/a.js', OPEN), ("main", 'git -C "{mine}" restore src/a.js', OPEN),
    ("main", '$l = "{mine}"; git -C $l restore src/a.js', OPEN), ("mine/src", "git restore a.js", OPEN),
    ("main", "git checkout -- src/a.js", GIT), ("main", "git restore src/a.js", GIT),
    ("other", "git restore src/a.js", GIT), (MINE, 'git -C "{other}" restore src/a.js', GIT),
    (MINE, 'cd "{main}"; git restore src/a.js', GIT), (MINE, 'git -C "{main}" checkout -- src/a.js', GIT),
    (MINE, 'git --work-tree="{main}" checkout -- src/a.js', GIT), (MINE, '$env:GIT_DIR = "{main}/.git"; git restore .', GIT),
    (MINE, "git -C linked restore a.js", GIT), (MINE, "cd linked; git restore a.js", GIT),  # its link leads to main
    (MINE, "cd $x; git restore a.js", GIT), ("main", 'cd "{mine}/nowhere"; git restore src/a.js', GIT),
    ("main", 'Test-Path x && cd "{mine}"; git restore src/a.js', GIT),  # the `cd` may not run, the undo does
    (MINE, "env -C ../../main git restore src/a.js", GIT),
    (MINE, "python -c \"import os; os.chdir('../../main'); os.system('git restore src/a.js')\"", GIT),
    ("scratch", "git restore src/a.js", OPEN),
    # still refused in its own lane: what no commit brings back
    (MINE, "git reset --hard", GIT), (MINE, "git clean -fd", GIT), (MINE, "git checkout -f lane2", GIT), (MINE, "git stash", GIT),
    # deletes
    (MINE, "Remove-Item src/a.js", OPEN), (MINE, "rm -rf src", OPEN), (MINE, "rm src/*.js", OPEN), (MINE, "rm *.none", OPEN),
    ("main", 'Remove-Item -Recurse "{mine}/src"', OPEN), ("main", 'cd "{mine}"; rm src/a.js', OPEN),
    ("main", '$d = "{mine}/src"; Remove-Item -Recurse $d', OPEN), (MINE, "rm inner/a.js", OPEN),
    ("main", "rm src/a.js", DEL), (MINE, 'rm "{main}/src/a.js"', DEL), (MINE, "rm ../../main/src/a.js", DEL),
    (MINE, 'rm "{other}/src/a.js"', DEL), (MINE, "rm src/a.js ../other/src/a.js", DEL), ("other", "rm src/a.js", DEL),
    (MINE, 'rm -rf "{mine}"', DEL), (MINE, "rm -rf .", DEL), (MINE, "rm -rf .git", DEL), (MINE, "rm -rf ..", DEL),
    (MINE, "rm linked/a.js", DEL), (MINE, "rm -rf linked", DEL), (MINE, "rm -rf web", DEL), (MINE, "rm -rf *", DEL),
    (MINE, "cmd /c del /s *.js", DEL), (MINE, "rm -rf w*", DEL), (MINE, "rm $x/a.js", DEL),
    (MINE, '$d = "src"; $d += "/../../main"; rm $d', DEL), (MINE, 'if ($x) { cd "{main}" }; rm src/a.js', DEL),
    ("main", 'cd "{mine}/nowhere"; rm src/a.js', DEL),
    ("scratch", 'rm -rf "{scratch}/src"', OPEN), ("scratch", "rm src/a.js", OPEN), ("scratch", "rm ../main/src/a.js", DEL),
    ("main", 'rm -rf "{temp}"', DEL),  # the temp folder that holds the trees
    # `.work/`: a batch's own files; never the kit's records
    ("main", "rm -rf .work/b1/probe", OPEN), ("main", "rm .work/kit/owner.json", DEL), ("main", "rm -rf .work/*", DEL),
    ("main", "rm -rf .work/k?t", DEL), ("main", "cd .work; rm -rf kit", DEL), (MINE, 'rm "{main}/.work/./kit/x"', DEL),
    # `git rm` and `git worktree move|remove` delete the place they name
    (MINE, "git rm -rf src", OPEN), (MINE, "git rm --cached x", OPEN), ("main", 'git -C "{mine}" rm src/a.js', OPEN),
    (MINE, 'git -C "{main}" rm -rf src', DEL), (MINE, 'git -C "{other}" rm -rf src', DEL), ("main", "git rm -f src/a.js", DEL), ("main", "git rm src/a.js", OPEN),
    (MINE, 'git worktree move "{other}" "{temp}/gone"', DEL), (MINE, 'git worktree remove "{other}"', DEL),
    (MINE, 'git worktree move "{mine}" "{temp}/gone"', DEL), ("main", 'git worktree move "{scratch}" "{temp}/s2"', OPEN),
    # plain deletes the reader once missed: `find`, an alias, .NET's own
    (MINE, 'find "{main}/src" -delete', DEL), (MINE, 'find "{other}/src" -type f -exec rm {} +', DEL),
    (MINE, 'Set-Alias zap Remove-Item; zap "{main}/src" -Recurse', DEL), (MINE, 'New-Alias zz ri; zz "{other}/src" -r', DEL),
    (MINE, "alias zap='rm -rf'; zap ../other/src", DEL), (MINE, "[IO.Directory]::Delete('{main}/src', $true)", DEL),
    (MINE, "[System.IO.File]::Delete('{other}/src/a.js')", DEL), (MINE, "$null = [IO.File]::Delete('../other/src/a.js')", DEL),
    (MINE, "find src -name '*.tmp' -delete", OPEN), (MINE, "[IO.File]::Delete('src/a.js')", OPEN),
    (MINE, 'find "{temp}/x" -delete', OPEN), (MINE, "Set-Alias zap Remove-Item; zap src/a.js", OPEN),
]


def link(at: Path, to: Path):
    try:
        at.symlink_to(to, target_is_directory=True)
    except OSError:  # no right to make a symlink: a junction, as a lane's shared folder is
        import _winapi
        _winapi.CreateJunction(str(to), str(at))


@unittest.skipIf(guard_run.NODE is None or shutil.which("git") is None, "no node or git")
class OwnLane(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.main = self.tmp / "main"
        git = lambda *a: subprocess.run(["git", "-C", str(self.main), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                        check=True, capture_output=True)
        (self.main / "src").mkdir(parents=True)
        (self.main / "src" / "a.js").write_text("a\n", encoding="utf-8")
        git("init", "-q", "-b", "main")
        git("add", "-A")
        git("commit", "-q", "-m", "a")
        self.at = {"main": self.main, "mine": self.tmp / "main-wt" / "mine", "other": self.tmp / "main-wt" / "other",
                   "scratch": self.tmp / "scratch", "temp": self.tmp}
        for name in ("mine", "other", "scratch"):
            git("worktree", "add", "-q", "-b", name, str(self.at[name]))
        for name in ("mine", "other"):
            self.record(name, name, self.at[name])
        mine = self.at["mine"]
        self.links = [(mine / "linked", self.main / "src"), (mine / "web" / "node_modules", self.main / "src"),
                      (mine / "inner", mine / "src")]
        (mine / "web").mkdir()
        for at, to in self.links:
            link(at, to)
            self.addCleanup(lambda at=at: os.unlink(at) if at.is_symlink() else os.rmdir(at))
        self.roles = guard_run.table(self.tmp)

    def record(self, folder, batch, tree):
        (self.main / ".work" / folder).mkdir(parents=True, exist_ok=True)
        (self.main / ".work" / folder / "batch.json").write_text(json.dumps({"id": batch, "tree": Path(tree).as_posix()}),
                                                                 encoding="utf-8")

    def said(self, cases, agent="builder", batch="mine"):
        def fill(command):
            for name, path in self.at.items():
                command = command.replace("{" + name + "}", path.as_posix())
            return command
        where = lambda w: self.at[w.split("/")[0]].joinpath(*w.split("/")[1:])
        return guard_run.judge(self.main, self.roles, [{"agent": agent, "batch": batch, "dir": str(where(w)),
                                                        "command": fill(command)} for w, command, *_ in cases])

    def test_a_builder_undoes_and_deletes_in_its_own_lane_and_nowhere_else(self):
        for (where, command, want), got in zip(CASES, self.said(CASES), strict=True):
            with self.subTest(where=where, command=command):
                self.assertTrue(got.startswith(want + ": ") if want else got == "", got)

    def test_the_lane_opens_for_its_builder_alone(self):
        undo = [(MINE, "git restore src/a.js", GIT), (MINE, "rm src/a.js", DEL)]
        for agent, batch in (("reviewer", "mine"), ("coordinator", "mine"), ("builder", "other"), ("builder", None)):
            for (_, command, want), got in zip(undo, self.said(undo, agent, batch), strict=True):
                with self.subTest(agent=agent, batch=batch, command=command):
                    self.assertTrue(got.startswith(want + ": "), got)
        self.assertEqual(self.said([("scratch", "git restore src/a.js")], "reviewer"), [""], "a probe's tree in temp")

    def test_no_record_opens_the_main_checkout_or_another_lane(self):
        # the review's forgery: the builder's own record, a decoy with its id, and one around every tree
        self.record("mine", "mine", self.main)
        self.record("aaa", "mine", self.main)
        self.record("zzz", "mine", self.tmp)
        cases = [(MINE, 'rm -rf "{main}/src"', DEL), (MINE, 'Remove-Item -LiteralPath "{main}/src" -Recurse -Force', DEL),
                 (MINE, 'git -C "{main}" checkout -- .', GIT), (MINE, 'rm -rf "{other}/src"', DEL),
                 (MINE, 'git -C "{other}" checkout -- .', GIT), ("main", "rm src/a.js", DEL)]
        for (where, command, want), got in zip(cases, self.said(cases), strict=True):
            with self.subTest(where=where, command=command):
                self.assertTrue(got.startswith(want + ": "), got)
        self.record("mine", "mine", self.at["other"])  # its record names another lane: that lane stays closed
        self.assertTrue(self.said([(MINE, 'rm -rf "{other}/src"')])[0].startswith(DEL + ": "))

    def test_no_role_moves_or_git_rms_another_tree(self):
        cases = [(MINE, 'git worktree move "{other}" "{temp}/gone"'), (MINE, 'git -C "{main}" rm -rf src'),
                 (MINE, 'git -C "{other}" rm -rf src'), ("main", "git rm --force src/a.js")]
        for agent in ("builder", "reviewer", "coordinator"):
            for (where, command), got in zip(cases, self.said(cases, agent), strict=True):
                with self.subTest(agent=agent, command=command):
                    self.assertTrue(got.startswith(DEL + ": "), got)


if __name__ == "__main__":
    unittest.main()
