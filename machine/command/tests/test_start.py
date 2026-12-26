"""bin/start.py: which place runs, by what is there; and a pull that was cut off at any file, ended by its finish()."""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

START = Path(__file__).resolve().parents[3] / "bin/start.py"
spec = importlib.util.spec_from_file_location("start", START)
start = importlib.util.module_from_spec(spec)
spec.loader.exec_module(start)

OLD = {"bin/vibecode": "old bin\n", "machine/a.py": "a1\n", "machine/gone.py": "g\n", "readme": "r1\n", "skills/x.py": "x1\n"}
MID = {"machine/a.py": "a2\n", "skills/x.py": "x2\n"}
NEW = {"bin/vibecode": "new bin\n", "machine/a.py": "a3\n", "machine/b.py": "b\n", "machine/gone.py": None}


class Repo(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        cfg = self.t / "gitconfig"
        cfg.write_text("[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = main\n[core]\n\tautocrlf = false\n", encoding="utf-8")
        env = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(cfg), "GIT_CONFIG_NOSYSTEM": "1"})
        env.start()
        self.addCleanup(env.stop)

    def git(self, at, *args):
        done = subprocess.run(["git", *map(str, args)], cwd=at, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def put(self, at, files):
        for rel, text in files.items():
            if text is None:
                (at / rel).unlink()
                continue
            (at / rel).parent.mkdir(parents=True, exist_ok=True)
            (at / rel).write_bytes(text.encode("utf-8"))


class WhichPlace(Repo):
    def test_the_new_place_when_whole_else_the_older_one(self):
        """Each row: what is there. The older kit's file, when it only points to the new place, is no way of its own."""
        says = "import sys; print({!r}, sys.argv[1:], __name__)\n"
        full = {f"machine/command/{name}": "x\n" for name in start.COMMAND} | {f"machine/command/{start.MAIN}": says.format("new")}
        old, points = {f"skills/vibecode/scripts/{start.MAIN}": says.format("old")}, {f"skills/vibecode/scripts/{start.MAIN}": "# machine/command\n"}
        less = lambda name, text: {**{k: v for k, v in full.items() if not k.endswith("/" + name)}, **({} if text is None else {f"machine/command/{name}": text})}
        for i, (what, files, want) in enumerate((
                ("both", {**full, **old}, "new"), ("the new one alone", full, "new"), ("the older one alone", old, "old"),
                ("a file missing", {**less("copies.py", None), **old}, "old"),
                ("a file empty", {**less("VERSION", ""), **old}, "old"),
                ("a file of zeros", {**less("home.py", "\0" * 40), **old}, "old"),
                ("the main file missing", {**less(start.MAIN, None), **old}, "old"),
                ("half of it, and the older one points to it", {**less("home.py", None), **points}, None))):
            with self.subTest(what):
                top = self.t / str(i)
                self.put(top, {"bin/start.py": START.read_text(encoding="utf-8"), **files})
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(top / "bin/start.py"), "a b", "--c"], capture_output=True,
                                      text=True, encoding="utf-8")
                self.assertEqual(done.stdout.strip(), "" if want is None else f"{want} ['a b', '--c'] __main__", done.stderr)
                self.assertEqual("not whole" in done.stderr, want is None, done.stderr)

    def test_the_list_is_what_the_folder_holds(self):
        here = START.parents[1] / "machine/command"
        self.assertEqual(sorted(p.name for p in here.iterdir() if p.is_file()), sorted(start.COMMAND))


class Finish(Repo):
    def cut(self, name, files, lock=True):
        """A clone at OLD that fetched NEW and whose pull got as far as `files`."""
        origin, clone = self.t / f"{name}.origin", self.t / name
        self.git(self.t, "init", "-q", origin)
        for i, more in enumerate((OLD, MID, NEW)):
            self.put(origin, more)
            self.git(origin, "add", "-A")
            self.git(origin, "commit", "-qm", f"v{i}")
            if not i:
                self.git(self.t, "clone", "-q", origin, clone)
        self.git(clone, "fetch", "-q", "origin", "main")
        self.put(clone, files)
        if lock:
            (clone / ".git/index.lock").touch()
        return clone, self.git(origin, "rev-parse", "HEAD")

    def test_a_cut_at_any_file_is_finished(self):
        steps = [("bin/vibecode", "new bin\n"), ("machine/a.py", "a3\n"), ("machine/b.py", "b\n"), ("skills/x.py", "x2\n")]
        rows = [(f"{n} files", {"machine/gone.py": None, **dict(steps[:n])}, True) for n in range(5)]
        rows += [("nothing yet", {}, True), ("one taken away, not yet written", {"bin/vibecode": None}, True),
                 ("one made, not yet written", {"bin/vibecode": "new bin\n", "machine/a.py": ""}, True),
                 ("a pull before the newest one", {"machine/a.py": "a2\n"}, True), ("CRLF", {"bin/vibecode": "new bin\r\n"}, True),
                 ("one of zeros, as a computer that went out leaves it", {"bin/vibecode": "new bin\n", "machine/a.py": "\0\0\0"}, True),
                 ("without git's lock", {"bin/vibecode": "new bin\n"}, False)]
        for i, (what, files, lock) in enumerate(rows):
            with self.subTest(what):
                clone, to = self.cut(f"c{i}", files, lock)
                for ref in ("HEAD.lock", "refs/heads/main.lock") if not lock else ():  # git died while it moved the branch
                    (clone / ".git" / ref).touch()
                (clone / "his.txt").write_text("his\n", encoding="utf-8")
                self.assertEqual(start.finish(clone), "")
                self.assertEqual((self.git(clone, "rev-parse", "main"), self.git(clone, "status", "--porcelain")), (to, "?? his.txt"))
                self.assertFalse((clone / "machine/gone.py").exists())
                self.assertIsNone(start.finish(clone))

    def test_what_is_the_owners_stops_it_and_no_cut_is_none(self):
        """Not known counts as his, also in a file the pull would add; then not one byte moves."""
        for i, (what, files, lock, said) in enumerate((
                ("no pull was cut", {}, False, None), ("only his change", {"machine/a.py": "his\n"}, False, None),
                ("a file he took away", {"machine/a.py": None}, False, None),
                ("a cut, and his change", {"bin/vibecode": "new bin\n", "machine/a.py": "his\n"}, True, "machine/a.py holds changes of yours"),
                ("a cut, and his own new file", {"bin/vibecode": "new bin\n", "machine/b.py": "his\n"}, True, "machine/b.py holds changes of yours"))):
            with self.subTest(what):
                clone, _ = self.cut(f"h{i}", files, lock)
                was = {p: p.read_bytes() for p in clone.rglob("*") if p.is_file() and ".git" not in p.parts}
                got = start.finish(clone)
                self.assertTrue(got is None if said is None else said in got, got)
                self.assertEqual({p: p.read_bytes() for p in clone.rglob("*") if p.is_file() and ".git" not in p.parts}, was)
                self.assertEqual((clone / ".git/index.lock").exists(), lock)

    def test_what_he_staged_before_a_cut_stops_it(self):
        clone, _ = self.cut("staged", {"readme": "staged\n"}, lock=False)
        self.git(clone, "add", "readme")
        self.put(clone, {"readme": "r1\n", "bin/vibecode": "new bin\n"})
        (clone / ".git/index.lock").touch()
        self.assertIn("readme holds changes of yours", start.finish(clone))
        self.assertEqual(self.git(clone, "show", ":readme"), "staged")

    def test_a_commit_of_his_at_work_is_no_cut(self):
        """Real commits with a hook that asks finish(), as a `vibecode update` in another window would at that moment."""
        ask = self.t / "ask.py"
        ask.write_text("import runpy, sys, pathlib\nm = runpy.run_path(sys.argv[1])\n"
                       "pathlib.Path(sys.argv[3]).write_text(repr(m['finish'](pathlib.Path(sys.argv[2]))))\n", encoding="utf-8")
        for i, (what, files, add, args) in enumerate((
                ("commit -a", {"readme": "his\n"}, False, ("-a",)), ("what is staged", {"readme": "his\n"}, True, ()),
                ("one file", {"readme": "his\n"}, False, ("--", "readme")),
                ("staged, with a file taken away that the newer commits drop too", {"readme": "his\n", "machine/gone.py": None}, True, ()),
                ("commit -a, with a file as the newer commits have it", {"readme": "his\n", "bin/vibecode": "new bin\n"}, False, ("-a",)))):
            with self.subTest(what):
                clone, to = self.cut(f"w{i}", files, lock=False)
                hook, said = clone / ".git/hooks/pre-commit", self.t / f"said{i}"
                hook.parent.mkdir(exist_ok=True)
                call = " ".join(f'"{Path(p).as_posix()}"' for p in (sys.executable, ask, START, clone, said))
                hook.write_bytes(f"#!/bin/sh\n{call.replace(' ', ' -I ', 1)}\n".encode())
                hook.chmod(0o755)
                if add:
                    self.git(clone, "add", "-A")
                self.git(clone, "commit", "-q", "-m", "mine", *args)
                self.assertEqual((said.read_text(), self.git(clone, "log", "-1", "--format=%s"), self.git(clone, "show", "HEAD:readme")),
                                 ("None", "mine", "his"))

    def test_a_git_at_work_is_left_alone(self):
        clone, _ = self.cut("busy", {"bin/vibecode": "new bin\n"})
        lock = clone / ".git/index.lock"
        holder = subprocess.Popen([sys.executable, "-I", "-c", "import sys, time; f = open(sys.argv[1], 'r+b'); print('up', flush=True); time.sleep(60)",
                                   str(lock)], stdout=subprocess.PIPE)
        self.addCleanup(holder.stdout.close)
        try:
            holder.stdout.readline()
            self.assertIn("git is at work", start.finish(clone))
            self.assertTrue(lock.exists())
        finally:
            holder.kill()
            holder.wait()
        time.sleep(0.2)
        self.assertEqual(start.finish(clone), "")


class Beside(unittest.TestCase):
    def test_a_program_is_looked_for_on_the_path_alone(self):
        """Windows before Python 3.12: `shutil.which` begins in the current folder. Its own code from 3.11, played here on any Python."""
        def old(cmd, mode, path):
            dirs = path.split(os.pathsep)
            return next((os.path.join(d, cmd) for d in ([] if os.curdir in dirs else [os.curdir]) + dirs if Path(d, cmd).is_file()), None)
        sys.path.insert(0, str(START.parents[1] / "core"))
        self.addCleanup(sys.path.remove, str(START.parents[1] / "core"))
        import common
        with tempfile.TemporaryDirectory() as tmp:
            here, there = Path(tmp).resolve() / "project", Path(tmp).resolve() / "bin"
            for at in here, there:
                at.mkdir()
                (at / "tool").write_text("", encoding="utf-8")
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(here)
            for look in start.on_path(old), common.on_path(old):
                for path, found in ((str(there), there / "tool"), ("", None), (os.curdir, None), (os.pathsep.join([os.curdir, "", str(there)]), there / "tool"), (str(here), here / "tool")):
                    self.assertEqual(look("tool", path=path), found and str(found))
                self.assertIsNone(look("other", path=str(there)))
            os.chdir(tempfile.gettempdir())

    @unittest.skipUnless(os.name == "nt", "only Windows looks for a program in the current folder first")
    def test_no_program_out_of_the_folder_one_stands_in_is_started(self):
        env = {k: v for k, v in os.environ.items() if k.lower() != "nodefaultcurrentdirectoryinexepath"}  # as in a plain terminal
        for name, args in ("python.bat", ["--help"]), ("opencode.cmd", []):
            with self.subTest(name), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as at:
                Path(at, name).write_text("@echo off\necho x> theirs-ran\nexit /b 1\n", encoding="utf-8")
                done = subprocess.run([os.environ["COMSPEC"], "/d", "/c", str(START.with_name("vibecode.cmd")), *args], cwd=at, env={**env, "USERPROFILE": at, "LOCALAPPDATA": at},
                                      stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
                self.assertFalse(Path(at, "theirs-ran").exists(), done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
