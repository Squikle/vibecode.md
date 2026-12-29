"""`kit selftest` over all parts: what it says while it runs. How it counts: `engine/tests/test_kit.py`. And that no way to start a test
reaches the project it stands in."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import common
import selftest
from find.mask import mask


class Selftest(unittest.TestCase):
    def test_no_folder_of_a_test_looks_like_a_key(self):
        """Else the kit hides its name, and a test that compares its own folder is red by chance."""
        for base in "/tmp", "C:/Users/anna/AppData/Local/Temp", "C:/Users/MSmith2/AppData/Local/Temp":
            paths = [f"{base}/tmp{name}/garden shop" for name, _ in zip(tempfile._RandomNameSequence(), range(500))]
            self.assertEqual([x for x in paths if mask(x) != x], [])

    def test_each_file_is_said_as_it_ends(self):
        """The gate of an update runs all of them, for up to an hour, and its log is all that shows whether it moves. The second file here
        waits until the first one stands in that log."""
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        top = Path(temp.name).resolve()
        for name in ("kit.py", "common.py", "selftest.py"):
            common.write(top / "core" / name, (common.HERE / name).read_text(encoding="utf-8"))
        test = "import time, unittest\nfrom pathlib import Path\nclass T(unittest.TestCase):\n def test_a(self):\n"
        common.write(top / "core/find/tests/test_a.py", test + "  pass\n")
        common.write(top / "core/find/tests/test_b.py", test + f"  end = time.monotonic() + 20\n  while 'find/tests/test_a.py' not in Path({str(top / 'log')!r}).read_text(encoding='utf-8'):\n"
                     "   self.assertLess(time.monotonic(), end, 'nothing was said yet')\n   time.sleep(0.1)\n")
        common.git("init", "-q", cwd=top)
        with open(top / "log", "wb") as log:
            code = subprocess.run([sys.executable, "-I", "-X", "utf8", top / "core/kit.py", "selftest"], cwd=top, stdin=subprocess.DEVNULL, stdout=log, stderr=log, timeout=120).returncode
        said = (top / "log").read_text(encoding="utf-8")
        self.assertEqual(code, 0, said)
        self.assertRegex(said, r"(?s)^ok 1 \d+s find/tests/test_a\.py\s+ok 1 \d+s find/tests/test_b\.py\s+TESTS ok 2 \d+s\s*$")

    def test_as_many_files_at_once_as_there_are_cores_but_four_at_least_and_the_user_goes_first(self):
        """An update runs all of them on the user's computer while they work: 30 parts at once froze one (2026-12-25). One of every 20 cores begun stays theirs. The files of
        one part run side by side too: the gate asks for one part at a time, and took 54 minutes when they did not (2026-12-28).
        Under four at once they would not end within the 120 minutes that a gate gives them: 189 with two, 105 from four on (GitHub's times)."""
        test = '''import ctypes, os, subprocess, sys, time, unittest
from pathlib import Path
from unittest import mock
at, me = Path(%r), Path(__file__).parents[1].name + Path(__file__).stem
def cores():
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    if not hasattr(ctypes, "WinDLL"):
        return 0  # macOS cannot say, nor hold it
    k32, mask, all_ = ctypes.WinDLL("kernel32"), ctypes.c_size_t(), ctypes.c_size_t()
    k32.GetProcessAffinityMask(ctypes.c_void_p(-1), ctypes.byref(mask), ctypes.byref(all_))
    return bin(mask.value).count("1")
class T(unittest.TestCase):
    def test_a(self):
        for kind in "begun", "on":
            (at / kind / me).touch()
        end, most = time.monotonic() + 20, 0
        while len(list((at / "begun").iterdir())) < %d and time.monotonic() < end:
            time.sleep(0.05)
        for _ in range(20):  # is there one more than may be?
            most = max(most, len(list((at / "on").iterdir())))
            time.sleep(0.05)
        first = ctypes.windll.kernel32.GetPriorityClass(ctypes.c_void_p(-1)) if sys.platform == "win32" else 0x4000 * (int(subprocess.check_output([sys.executable, "-c", "import os; print(os.getpriority(os.PRIO_PROCESS, 0))"])) >= %d)
        (at / "on" / me).unlink()
        (at / "saw" / me).write_text(f"{most} {first:#x} {cores()}")
'''
        for cores, want, words in (2, 4, []), (5, 4, ["a"]), (6, 5, ["a"]):
            with self.subTest(cores=cores), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
                top = Path(box).resolve()
                for name in "common.py", "selftest.py":
                    common.write(top / "core" / name, (common.HERE / name).read_text(encoding="utf-8"))
                for name in "begun", "on", "saw":
                    (top / name).mkdir()
                for part, file in zip("aaaaaa" if words else "abcdef", "uvwxyz"):
                    common.write(top / "core" / part / f"tests/test_{file}.py", test % (str(top), want, 0 if common.WIN else min(os.getpriority(os.PRIO_PROCESS, 0) + 10, 19)))
                start = f"import os, sys; os.cpu_count = lambda: {cores}; sys.path.insert(0, {str(top / 'core')!r}); import selftest; sys.exit(selftest.main(['selftest', *{words}]))"
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", start], cwd=top, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
                                      creationflags=0x20 if common.WIN else 0)  # normal priority
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                saw = [x.read_text().split() for x in (top / "saw").iterdir()]
                self.assertEqual((len(saw), max(int(n) for n, *_ in saw), {first for _, first, _ in saw}), (6, want, {"0x4000"}))  # below normal; elsewhere: what a test starts is 10 nicer than we are
                self.assertLessEqual(max(int(n) for *_, n in saw), want, "all that a test starts keeps to these cores")

    def test_no_two_tests_get_one_port(self):
        """Two slices of one file run side by side. As if another process asked: the first one's mark is bound."""
        one = selftest.free_port(lambda port: False)
        two, three = (20000 + (one - 20000 + n) % 10000 for n in (3000, 6000))
        with mock.patch.object(selftest.random, "randrange", side_effect=[one, one, two, *range(20000, 30000, selftest.PORTS)]):
            self.assertNotEqual(selftest.free_port(lambda port: False), one)
        with mock.patch.object(selftest.random, "randrange", side_effect=[three, *range(20000, 30000, selftest.PORTS)]):
            self.assertNotEqual(selftest.free_port(lambda port: port == three), three)
        with mock.patch.object(selftest.random, "randrange", return_value=one), self.assertRaisesRegex(OSError, "other test runs"):  # all are held: it does not look for ever
            selftest.free_port()

    def test_no_setting_of_the_user_reaches_a_test(self):
        """An update stayed out where CLAUDE_CONFIG_DIR was set (2026-12-25), and where OpenCode was started by `... &`: all below it ignores Ctrl+C. So each
        name that the kit asks the surroundings for is set here. Not those that every program needs, or that only the kit itself sets."""
        asks = re.compile(r"""(?:environ(?:\.get\(|\[|\.pop\()|getenv\()["'](\w+)["']|process\.env\.(\w+)""")
        code = [p for p in common.HERE.rglob("*") if p.suffix in (".py", ".mjs", ".js", ".ts") and "tests" not in p.parts]
        names = {a or b for p in code for a, b in asks.findall(p.read_text(encoding="utf-8"))} - {"PATH", "HOME", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT", "KIT_TEST", "CI_LOCK_HELD", "KEY_WALL_REGISTRY", "NoDefaultCurrentDirectoryInExePath"}
        self.assertLess({"CLAUDE_CONFIG_DIR", "PI_CODING_AGENT_DIR", "XDG_CONFIG_HOME", "OPENCODE_SESSION_ID"}, names)
        names |= {"FORCE_COLOR", "PYTHONWARNINGS"}  # what a test starts would write otherwise
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
            top = Path(box).resolve()
            for name in "common.py", "selftest.py":
                common.write(top / "core" / name, (common.HERE / name).read_text(encoding="utf-8"))
            common.write(top / "core/a/tests/test_x.py", f"""import os, signal, subprocess, tempfile, unittest, urllib.request
class T(unittest.TestCase):
    def test_a(self):
        self.assertEqual([x for x in {sorted(names)} if os.environ.get(x) == "theirs"], [])
    def test_b(self):
        self.assertIs(signal.getsignal(signal.SIGINT), signal.default_int_handler)
    def test_c(self):
        said = subprocess.run(["git", "--git-dir=none", "rev-parse"], cwd={str(top)!r}, capture_output=True, text=True, encoding="utf-8").stderr
        self.assertIn("not a git repository", said)
    def test_d(self):
        self.assertTrue(urllib.request.proxy_bypass("127.0.0.1"))
    def test_e(self):
        self.assertEqual("Anna" in tempfile.gettempdir() + os.environ.get("TEMP", ""), {not selftest.alone(top)})
        os.chmod(tempfile.mkstemp()[1], 0o444)  # and leaves something behind, read-only as git's own files are
""")
            odd = top / "Anna Müller"  # a temp folder lies in the home folder on Windows, and that bears the user's name
            odd.mkdir()
            start = f"import signal, sys; signal.signal(signal.SIGINT, signal.SIG_IGN); sys.path.insert(0, {str(top / 'core')!r}); import selftest; sys.exit(selftest.main(['selftest']))"
            done = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", start], cwd=top, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
                                  env={**os.environ, **dict.fromkeys(names, "theirs"), "LC_ALL": "de_DE.UTF-8", "LANGUAGE": "de", "HTTP_PROXY": "http://127.0.0.1:9", "NO_PROXY": "",
                                       "TEMP": str(odd), "TMP": str(odd), "TMPDIR": str(odd), "PUBLIC": str(top)})
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual({x.name for x in top.iterdir()}, {"core", odd.name})  # nothing of it stays in the folder that all users have

    def test_all_of_it_lies_in_a_plain_folder(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
            top = Path(box).resolve()
            open_ = not selftest.alone(top)  # an older Python on Windows: what it makes in a folder of all is for all, so the usual one stays
            (top / "in git/.git").mkdir(parents=True), (top / "git/.git").mkdir(parents=True), (top / "git/deep").mkdir()
            for name, plain in ("fine", True), ("Anna Müller", False), ("O'Brien", False), ("in git", False), ("git/deep", False):
                (top / name).mkdir(exist_ok=True)
                with self.subTest(name), mock.patch.object(tempfile, "tempdir", str(top / name)), mock.patch.dict(os.environ, {"PUBLIC": str(top)}):
                    self.assertEqual(Path(selftest.ground()) == top / name, plain or open_, selftest.ground())
            with mock.patch.object(tempfile, "tempdir", str(top / "in git")), mock.patch.object(selftest, "loose", return_value=False):
                self.assertEqual(Path(selftest.ground()), top / "in git")  # nothing better here: as it was

    def test_what_windows_says_of_a_folder_decides(self):
        for said, code, want in ("C:\\x OWNER RIGHTS:(OI)(CI)(F)\n", 0, True), ("C:\\x NT AUTHORITY\\INTERACTIVE:(I)(OI)(CI)(M,DC)\n", 0, False), ("", 5, False):
            with self.subTest(said), mock.patch.object(common, "WIN", True), mock.patch.object(common, "run", return_value=subprocess.CompletedProcess([], code, said, "")):
                self.assertIs(selftest.alone("x"), want)

    @unittest.skipUnless(common.WIN, "elsewhere each Python makes it for its owner alone")
    def test_no_code_lies_where_others_may_change_it(self):
        """In C:\\Users\\Public a folder takes over that all who are logged in may write, unless Python asks for its owner alone; an older one does not."""
        def older(suffix=None, prefix=None, dir=None):
            os.mkdir(at := os.path.join(dir, "older"))
            return at
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
            odd = Path(box).resolve() / "Anna Müller"
            odd.mkdir()
            with mock.patch.object(tempfile, "tempdir", str(odd)), mock.patch.object(tempfile, "mkdtemp", older):
                self.assertEqual(Path(selftest.ground()), odd)

    def project(self):
        """A project with settings of its own, the kit in it and in a job's folder; a clone of the kit beside it. And `seen`: all that no test may change."""
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        shop = Path(temp.name).resolve() / "shop"
        ours, lane, clone = shop / ".vibecode", shop / ".vibecode/jobs/a", shop.parent / "clone"
        test = ("import os, sys, unittest\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parents[2]))\nimport common\n"
                "class T(unittest.TestCase):\n def test_a(self):\n"
                "  common.write(common.home() / '.kit/kit.json', '{}')\n  common.git('add', '-A', cwd=common.home())\n  common.write(common.work() / 'a/batch.json', '{}')\n"
                "  common.write(Path.home() / 'seen.txt', 'x')\n  print('IT RAN')\n"
                "if __name__ == '__main__':\n unittest.main()\n")

        def kit(core):
            for name in ("kit.py", "common.py", "selftest.py"):
                common.write(core / name, (common.HERE / name).read_text(encoding="utf-8"))
            common.write(core / "find/tests/test_a.py", test)
            common.write(core / "find/tests/by_hand.py", test.partition("class T")[0] + "common.write(common.home() / '.kit/kit.json', '{}')\ncommon.write(common.work() / 'a/batch.json', '{}')\nprint(*sys.argv[1:])\nsys.exit(7)\n")
        kit(ours / "tools/kit"), kit(clone / "core")
        common.write(shop / "page.txt", "page\n"), common.write(shop / ".gitignore", "/.vibecode/\n")
        common.write(ours / ".kit/kit.json", '{"builders": 2}\n'), common.write(ours / ".gitignore", "/.work/\n/jobs/\n__pycache__/\n")
        common.write(ours / ".work/a/batch.json", '{"id": "a"}\n')
        home = Path(temp.name).resolve() / "home"
        home.mkdir()
        env = selftest.scratch_env(home)
        for tree in shop, ours, lane:
            common.git(*(("worktree", "add", "-q", "-b", "a", tree) if tree == lane else ("init", "-q", "-b", "main", tree)), cwd=ours)
            if tree == lane:
                kit(lane / "core")
            common.git("add", "-A", cwd=tree), common.git("commit", "-q", "-m", "x", cwd=tree)

        def seen():
            files = {x.relative_to(shop).as_posix(): x.read_bytes() for x in shop.rglob("*") if x.is_file() and not {".git", "__pycache__"} & {*x.relative_to(shop).parts}}
            return files, [common.git(*x, cwd=y) for x in (("config", "--local", "--list"), ("status", "--porcelain"), ("log", "--format=%s")) for y in (shop, ours, lane)], (home / "seen.txt").exists()
        return shop, ours, lane, clone, home, env, seen

    def test_no_way_to_start_a_test_reaches_the_project_it_stands_in(self):
        """In an update that did not end, an agent started two test files by hand. Their made-up settings went over the user's own, and into git's index."""
        shop, ours, lane, clone, home, env, seen = self.project()
        env, was = {**env, "GIT_DIR": str(ours / ".git")}, seen()  # as a hook of git starts it
        for core in ours / "tools/kit", lane / "core", clone / "core":  # that one lies in no project, and is started from inside one
            file, safe = core / "find/tests/test_a.py", ["-I", "-X", "utf8"]
            out = shop if core.is_relative_to(clone) else shop.parent
            for way, args, cwd, runs in (
                    ("kit selftest, from outside", [*safe, core / "kit.py", "selftest", "find"], out, True), ("selftest.py, from outside", [*safe, core / "selftest.py", file], out, True),
                    ("the file itself, from outside", [file], out, False),
                    ("kit selftest", [*safe, core / "kit.py", "selftest", "find"], out if out == shop else core.parent, True),
                    ("selftest.py with the file", [*safe, core / "selftest.py", file], out if out == shop else core.parent, True),
                    ("the same from the project's folder, and one test", [*safe, core / "selftest.py", os.path.relpath(file, shop), "test_a"], shop, True),
                    *[("the file itself", [file], core.parent, False), ("the file itself, by its name", [*safe, "test_a.py"], file.parent, False)] * (out != shop),
                    ("unittest", ["-m", "unittest", "discover", "-s", file.parent], out if out == shop else core, False),
                    ("a check by hand", [*safe, file.with_name("by_hand.py"), "a word"], out if out == shop else core, 7), ("the same by selftest.py", [*safe, core / "selftest.py", file.with_name("by_hand.py"), "a word"], out, 7)):
                with self.subTest(way, core=core.relative_to(shop.parent).as_posix()):
                    done = subprocess.run([sys.executable, *args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
                    said = done.stdout + done.stderr
                    self.assertEqual(seen(), was, said)
                    self.assertEqual((done.returncode, "a word" in said if runs == 7 else "selftest.py" in said or runs), (7 if runs == 7 else 0 if runs else 1, True), said)
                common.git("checkout", "-q", "HEAD", "--", ".kit/kit.json", cwd=ours), common.write(ours / ".work/a/batch.json", '{"id": "a"}\n')  # for the next way
                common.git("reset", "-q", "--hard", cwd=lane), (home / "seen.txt").unlink(missing_ok=True)

    def test_a_hook_of_git_that_starts_a_test_changes_nothing(self):
        """A real one, in a job's folder too: git names that folder's own part of the repository to all that the hook starts. `core.bare` was set there,
        and the copy's commit "The kit" stood on the job's branch. This hook, for git holds no lock while it runs: in one before a commit the lock hides the half of it."""
        shop, ours, lane, _, home, env, seen = self.project()
        hook, log, was = ours / ".git/hooks/post-checkout", home / "log.txt", seen()
        for tree, core in (lane, lane / "core"), (lane, lane / "tools/kit"), (ours, ours / "tools/kit"):
            for args in ("selftest.py", core / "find/tests/test_a.py"), ("kit.py", "selftest", "find"):
                with self.subTest(args[0], core=core.relative_to(shop).as_posix()):
                    line = " ".join(f'"{Path(x).as_posix()}"' for x in (sys.executable, "-I", "-X", "utf8", core / args[0], *args[1:]))
                    common.write(hook, f'#!/bin/sh\necho "$GIT_DIR" > "{log.as_posix()}"\n{line} >> "{log.as_posix()}" 2>&1\necho "code $?" >> "{log.as_posix()}"\nexit 1\n')
                    hook.chmod(0o755)
                    done = subprocess.run(["git", "checkout", "-q"], cwd=tree, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True)
                    said = common.read(log) or ""
                    self.assertEqual((done.returncode, said.splitlines()[-1:]), (1, ["code 0"]), said + done.stderr)
                    self.assertEqual("worktrees/a" in said.splitlines()[0], tree == lane, said)  # git names it in a job's folder alone
                    self.assertEqual(seen(), was, said)

    def test_each_check_that_is_started_by_hand_runs_in_a_copy(self):
        """`by_hand.py` wrote its made-up builder and reviewer over a project's own. Not by its name: whatever lies in a `tests` folder, can be started and is no `test_*`."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as at:
            kit = Path(at).resolve() / "shop/.vibecode/tools/kit"
            shutil.copytree(common.HERE, kit, ignore=shutil.ignore_patterns("__pycache__"))
            common.write(kit / "selftest.py", "import sys\nprint('A COPY OF', *sys.argv[1:])\n")
            files = [x for x in sorted(kit.rglob("*.py")) if "tests" in x.relative_to(kit).parts and not x.name.startswith("test_") and re.search("__name__ == .__main__.", x.read_text(encoding="utf-8"))]
            self.assertGreater(len(files), 5)
            for file in files:
                with self.subTest(file.relative_to(kit).as_posix()):
                    done = subprocess.run([sys.executable, "-I", "-X", "utf8", file, at], cwd=at, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
                    self.assertEqual((done.returncode, done.stdout.strip()), (0, f"A COPY OF {file} {at}"), done.stderr)


if __name__ == "__main__":
    unittest.main()
