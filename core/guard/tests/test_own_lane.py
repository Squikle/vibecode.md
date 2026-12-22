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
    (MINE, "env -C ../main git restore src/a.js", GIT),
    (MINE, "python -c \"import os; os.chdir('../main'); os.system('git restore src/a.js')\"", GIT),
    ("scratch", "git restore src/a.js", OPEN),
    # still refused in its own lane: what no commit brings back
    (MINE, "git reset --hard", GIT), (MINE, "git clean -fd", GIT), (MINE, "git checkout -f lane2", GIT), (MINE, "git stash", GIT),
    # deletes
    (MINE, "Remove-Item src/a.js", OPEN), (MINE, "rm -rf src", OPEN), (MINE, "rm src/*.js", OPEN), (MINE, "rm *.none", OPEN),
    ("main", 'Remove-Item -Recurse "{mine}/src"', OPEN), ("main", 'cd "{mine}"; rm src/a.js', OPEN),
    ("main", '$d = "{mine}/src"; Remove-Item -Recurse $d', OPEN), (MINE, "rm inner/a.js", OPEN),
    ("main", "rm src/a.js", DEL), (MINE, 'rm "{main}/src/a.js"', DEL), (MINE, "rm ../main/src/a.js", DEL),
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
        for name in ("mine", "other", "scratch"):
            git("worktree", "add", "-q", "-b", name, str(self.tmp / name))
        for name in ("mine", "other"):
            (self.main / ".work" / name).mkdir(parents=True)
            (self.main / ".work" / name / "batch.json").write_text(
                json.dumps({"id": name, "tree": (self.tmp / name).as_posix()}), encoding="utf-8")
        self.links = [(self.tmp / "mine" / "linked", self.main / "src"),
                      (self.tmp / "mine" / "web" / "node_modules", self.main / "src"),
                      (self.tmp / "mine" / "inner", self.tmp / "mine" / "src")]
        (self.tmp / "mine" / "web").mkdir()
        for at, to in self.links:
            link(at, to)
            self.addCleanup(lambda at=at: os.unlink(at) if at.is_symlink() else os.rmdir(at))
        self.roles = guard_run.table(self.tmp)

    def said(self, cases, agent="builder", batch="mine"):
        at = {n: (self.tmp / n).as_posix() for n in ("main", "mine", "other", "scratch")} | {"temp": self.tmp.as_posix()}

        def fill(command):
            for name, path in at.items():
                command = command.replace("{" + name + "}", path)
            return command
        return guard_run.judge(self.main, self.roles, [{"agent": agent, "batch": batch, "dir": str(self.tmp / where),
                                                        "command": fill(command)} for where, command, *_ in cases])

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


if __name__ == "__main__":
    unittest.main()
