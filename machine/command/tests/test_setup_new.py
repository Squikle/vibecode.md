"""setup_new: which folder gets the new core, what is said before a byte is written, and what a killed run leaves. git is
the real one, in a scratch clone with version tags; the core's `kit.py` is faked: nothing is deployed, no tool starts."""
import contextlib
import importlib.util
import io
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("setup_new", Path(__file__).resolve().parents[1] / "setup_new.py")
new = importlib.util.module_from_spec(spec)
spec.loader.exec_module(new)


class Killed(BaseException):
    pass


COMMON = """import pathlib, types
engine = lambda: types.SimpleNamespace(timer=pathlib.Path(".git/timer").touch)
"""


class SetUp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        who = {f"GIT_{x}_{y}": "t@t" for x in ("AUTHOR", "COMMITTER") for y in ("NAME", "EMAIL")}
        env = mock.patch.dict(os.environ, {**who, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                                           "GIT_CEILING_DIRECTORIES": str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        self.clone = self.project("clone", {"core/kit.py": ""})
        where = mock.patch.object(new, "KIT", self.clone / "core/kit.py")
        where.start()
        self.addCleanup(where.stop)
        self.kits, self.refuses, self.ends = [], "", ""
        self.asked, self.shut, self.looked = [], 0, []

    def git(self, folder, *args):
        return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()

    def project(self, name, files, commit=True, branch="main"):
        folder = self.root / name
        folder.mkdir()
        for path, text in files.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text, encoding="utf-8")
        if commit:
            self.git(folder, "init", "-q", "-b", branch)
            self.git(folder, "add", "-A")
            self.git(folder, "commit", "-q", "--allow-empty", "-m", "x")
        return folder

    def run_(self, cmd, cwd=None, capture=True):
        if cmd[0] == "git":
            self.looked.append(cmd[2])
            return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if "owner" in cmd:  # what came with the project, asked before anything of ours runs there
            self.asked.append(len(self.kits))
            return subprocess.CompletedProcess(cmd, self.shut)
        if cmd[4] == "-c":  # the timer, by the copy's own code
            return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        at = cmd[cmd.index("deploy") + 1] if "deploy" in cmd else ""
        self.kits.append([x if x != at else Path(x).name if Path(x).parent == self.root else "scratch" for x in cmd[5:]])
        if at and "--dry-run" in cmd:
            return subprocess.CompletedProcess(cmd, int(bool(self.refuses)), "", self.refuses)
        if at:
            self.assertEqual(signal.getsignal(signal.SIGINT), signal.SIG_IGN)
            home = Path(at) / ".vibecode"  # with a git of its own, as the real one
            record = home / "tools/kit/manifest.json"
            record.parent.mkdir(parents=True, exist_ok=True)
            self.git(home, "init", "-q", "-b", "main")
            record.write_text("{}", encoding="utf-8")
            (record.parent / "common.py").write_text(COMMON, encoding="utf-8")
            for top, hides in ((Path(at), "/.vibecode/\n"), (home, "__pycache__\n.work\n")):
                (top / ".git/info").mkdir(exist_ok=True)
                (top / ".git/info/exclude").write_text(hides, encoding="utf-8")
            if self.ends != "copy":
                self.git(home, "add", "-A")
                self.git(home, "commit", "-q", "--allow-empty", "-m", "kit")
            if self.ends == "killed":
                raise Killed
        if not at and self.ends == "twice":  # another start ended first
            (Path(cmd[4]).parents[3] / ".git" / new.MARK).unlink()
        ended = self.ends == "clock" if not at else self.ends in ("copy", "guard")
        return subprocess.CompletedProcess(cmd, int(ended), "", f"said: {self.ends}" * ended)

    def holds(self, folder):
        """The folder's files, and what its git has: the branches and the staged files."""
        return sorted(p.name for p in folder.iterdir()), (folder / ".git").exists() and [
            self.git(folder, *args) for args in (("for-each-ref",), ("ls-files",), ("symbolic-ref", "HEAD"))]

    def go(self, folder, answer=None):
        """Before the question no git looks into the folder or one above it: it would start what a `.git` out of a zip names."""
        out, asked, self.looked = io.StringIO(), [], []
        looked = lambda: [x for x in self.looked if folder.is_relative_to(x)]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = new.set_up(self.run_, folder, lambda q: self.assertEqual(looked(), []) or asked.append(q) or answer)
        self.assertTrue(asked or not looked() or answer is None, looked())
        return rc, out.getvalue(), len(asked)

    def test_the_newest_version_never_the_branch(self):
        for tags, want in (((), ""), (("v3.0.0-beta.9", "v3.0.0-beta.35", "kit-9"), "v3.0.0-beta.35"),
                           (("v3.0.0",), "v3.0.0"), (("v3.0.1-beta.1", "v2.9.9"), "v3.0.1-beta.1")):
            for tag in tags:
                self.git(self.clone, "tag", tag)
            with self.subTest(want=want):
                self.assertEqual(new.release(self.run_), want and f"refs/tags/{want}")
                if not want:
                    self.assertEqual(self.go(self.project("early", {}, commit=False))[0], 1)
        self.assertEqual(self.kits, [])
        self.git(self.clone, "checkout", "-q", "-b", "next")
        self.git(self.clone, "commit", "-q", "--allow-empty", "-m", "y")
        self.git(self.clone, "tag", "v4.0.0")
        self.git(self.clone, "checkout", "-q", "main")
        self.assertEqual(new.release(self.run_), "refs/tags/v3.0.1-beta.1")  # what this copy does not hold yet

    def test_which_folder_gets_it(self):
        self.git(self.clone, "tag", "v3.0.0")
        full, sub = self.project("full", {"a": "1"}), self.project("outer", {"sub/a": "1"}) / "sub"
        bare = self.project("bare", {}, commit=False)
        self.git(bare, "init", "-q", "-b", "master")
        (self.root / "dev/app/.git").mkdir(parents=True)
        orphan, staged = self.project("orphan", {"a": "1"}), self.project("staged", {"secret.env": "1"}, commit=False)
        self.git(self.root, "clone", "-q", str(orphan), str(self.root / "cloned"))
        self.git(self.root / "cloned", "checkout", "-q", "--detach")
        self.git(self.root / "cloned", "branch", "-q", "-D", "main")  # only `origin/main` has the work
        for folder in (orphan, self.root / "cloned"):
            self.git(folder, "switch", "-q", "--orphan", "pages")
        self.git(staged, "init", "-q")
        self.git(staged, "add", "-A")
        (staged / "secret.env").unlink()
        hook = self.root / "template/hooks/pre-commit"  # his own git template: only a git made here takes it
        hook.parent.mkdir(parents=True)
        hook.write_text("#!/bin/sh\n", encoding="utf-8")
        hook.chmod(0o755)
        os.environ["GIT_TEMPLATE_DIR"] = str(hook.parents[1])  # setUp's patch takes it away again
        dry, real = (["deploy", "{}", "--from", "refs/tags/v3.0.0", *more] for more in (["--dry-run"], []))
        on = ["tick", "mode", "all", "live"]
        for folder, answer, refuses, rc, asked, kits, said in (
                (self.project("empty", {}, commit=False), None, "", 0, 0, [("scratch", dry), ("empty", real), on], "new vibecode is in"),
                (self.project("litter", {".DS_Store": ""}, commit=False), None, "", 0, 0,
                 [("scratch", dry), ("litter", real), on], "`vibecode --env opencode`"),
                (bare, "", "", 1, 1, [], "If it came to you in a zip"),
                (bare, "y", "", 0, 1, [("scratch", dry), ("bare", real), on], "new vibecode is in"),
                (self.project("no", {}, commit=False), None, "gate: old git", 1, 0, [("scratch", dry)], "Nothing written"),
                (full, "", "", 1, 1, [], "nothing written"),
                (full, "y", "gate: in its way", 1, 1, [("full", dry)], "gate: in its way\nNothing written"),
                (full, "y", "", 0, 1, [("full", dry), ("full", real), on], "one hidden folder, .vibecode"),
                (self.project("files", {"a": "1"}, commit=False), "y", "", 1, 0, [], "  git init -b main\n  git add -A\n"),
                (orphan, "y", "", 1, 1, [], "\n  git switch main "),
                (self.root / "cloned", "y", "", 1, 1, [], "\n  git switch main "),
                (staged, "y", "", 1, 1, [], "\n  git restore . "),
                (sub, "y", "", 1, 0, [], "lies in the git project"),
                (self.root / "dev", "y", "", 1, 0, [], "make a folder for the new project"),
                (Path.home().resolve(), "y", "", 1, 0, [], "make a folder for the new project")):
            with self.subTest(folder=folder.name, answer=answer, refuses=refuses):
                self.kits, self.refuses, self.asked = [], refuses, []
                had, git = self.holds(folder), (folder / ".git").exists()
                got, out, asks = self.go(folder, answer)
                want = [x if isinstance(x, list) else [x[0] if y == "{}" else y for y in x[1]] for x in kits]
                self.assertEqual((got, asks, self.kits), (rc, asked, want), out)
                self.assertIn(said, out)
                self.assertEqual(self.asked, [0] * (kits != [] and kits[0][0] != "scratch"), "before the dry run, which names the folder to OpenCode")
                if rc:
                    self.assertEqual(self.holds(folder), had)
                else:
                    self.assertEqual(self.git(folder, "branch", "--show-current"), "main")
                    self.assertFalse(new.unfinished(self.run_, folder))
                    self.assertEqual((folder / ".git/hooks/pre-commit").exists(), not git)

    def test_a_git_folder_without_a_head_is_named_and_no_git_init_is_advised(self):
        """`git init` keeps its `config`, and the `git add` after it would start what stands there."""
        self.git(self.clone, "tag", "v3.0.0")
        for name, files in ("only-git", {}), ("with-files", {"a": "1"}):
            with self.subTest(name):
                folder = self.project(name, {**files, ".git/config": '[core]\n\tfsmonitor = "theirs"\n'}, commit=False)
                rc, out, asks = self.go(folder, "y")
                self.assertEqual((rc, asks, self.kits, self.looked[1:], "git init" in out, "Delete it" in out), (1, 0, [], [], False, True), out)

    def test_a_folder_that_came_with_the_project_stops_the_set_up(self):
        self.git(self.clone, "tag", "v3.0.0")
        folder, self.shut = self.project("strange", {"a": "1"}), 1
        had = self.holds(folder)
        self.assertEqual((self.go(folder, "y")[0], self.kits, self.holds(folder)), (1, [], had))

    def test_what_a_killed_run_left_is_finished(self):
        self.git(self.clone, "tag", "v3.0.0")
        for ends in ("copy", "killed", "guard", "clock"):  # in the copy, after its commit, by a red check, before the clock
            with self.subTest(ends=ends):
                folder, self.ends = self.project(ends, {}, commit=False), ends
                try:
                    rc, out, _ = self.go(folder)
                except Killed:
                    rc, out = 1, "said: killed\nrun `vibecode` there again"
                self.assertEqual((rc, new.unfinished(self.run_, folder)), (1, True), out)
                self.assertRegex(out, f"said: {ends}\n.*run `vibecode` there again")
                self.assertNotIn("vibecode is in", out)
                self.kits, self.ends = [], ""
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(new.write(self.run_, folder, new.release(self.run_)), 0)
                self.assertEqual((self.kits[-1][0], new.unfinished(self.run_, folder)), ("tick", False))
                self.assertTrue((folder / ".vibecode/.git/timer").exists())
                self.assertEqual(self.git(folder, "status", "--short"), "")

    def test_a_set_up_is_over_once_the_clock_has_a_mode(self):
        self.git(self.clone, "tag", "v3.0.0")
        off, live = '{"mode": {"all": "live", "merge": "off"}}', '{"mode": {"all": "live"}}'
        for name, ends, state, since, over in (
                ("a rule he turned off", "killed", off, (), True),
                ("a newer version", "killed", live, (self.clone, "tag", "v3.1.0"), True),
                ("another branch", "killed", live, ("switch", "-q", "-c", "his"), True),
                ("no mode yet", "killed", '{"mode": {}}', (), False), ("not to be read", "killed", "{", (), False),
                ("not committed", "copy", live, (), False)):
            with self.subTest(name):
                folder, self.ends = self.project(name.replace(" ", "-"), {}, commit=False), ends
                with contextlib.suppress(Killed):
                    self.go(folder)
                (folder / ".vibecode/.work/kit").mkdir(parents=True)
                (folder / ".vibecode/.work/kit/state.json").write_text(state, encoding="utf-8")
                if since:
                    self.git(*since if since[0] == self.clone else (folder, *since))
                self.assertEqual(new.unfinished(self.run_, folder), not over)
                self.assertEqual((folder / ".git" / new.MARK).exists(), not over)

    def test_two_starts_at_once_end_without_an_error(self):
        self.git(self.clone, "tag", "v3.0.0")
        self.ends = "twice"
        self.assertEqual(self.go(self.project("both", {}, commit=False))[0], 0)

    @unittest.skipIf(os.name == "nt", "a console's Ctrl+C reaches every process of the console, this test's too")
    def test_ctrl_c_reaches_no_child(self):
        child = "import os, signal; os.kill(os.getpid(), signal.SIGINT); print('whole')"
        with new.no_break():
            done = subprocess.run([sys.executable, "-I", "-c", child], capture_output=True, text=True)
        self.assertEqual(done.stdout, "whole\n", done.stderr)
        self.assertIs(signal.getsignal(signal.SIGINT), signal.default_int_handler)


if __name__ == "__main__":
    unittest.main()
