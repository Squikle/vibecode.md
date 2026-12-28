"""kit.py: a command reaches its part, a lane is judged by main's copy, every end has its exit code."""
import ctypes
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import common
import selftest
from gate import lock
from scratch import CORE, Project, git

CLI = '''import common
def main(argv):
    print("WHO", argv)
    word = argv[1] if argv[1:] else ""
    if word == "refuse": common.refuse("no", "yes")
    if word == "held": raise common.Held("x", "wait", 3)
    if word == "crash": 1 / 0
    if word == "mode":
        import sys
        print(common.run([sys.executable, "-I", "-c", "import ctypes; print(ctypes.windll.kernel32.GetErrorMode() & 3)"], 60).stdout)
    if word.isdigit(): return int(word)
    return 0
'''


LATER = {"lookup": ("map", "who", "grep", "section", "tail", "test"), "plan": ("plan", "decide"), **{part: (part,) for part in (
    "lesson", "app", "walk", "design", "pictures", "docs", "vault", "relate", "tally", "pack", "preview", "night")}}


class Kit(Project):
    def setUp(self):
        super().setUp()
        for top, who in ((self.main, "main"), (self.lane, "lane")):
            for name in ("kit.py", "common.py", "selftest.py"):
                self.put(top / "tools/kit" / name, (CORE / name).read_text(encoding="utf-8"))
            self.put(top / "tools/kit/tick/cli.py", CLI.replace("WHO", who))

    def kit(self, top, *argv, cwd=None):
        return common.run([sys.executable, "-I", "-X", "utf8", top / "tools/kit/kit.py", *argv], 60, cwd=cwd or top)

    def test_each_end_has_its_exit_code(self):
        for argv, code, out, err in (
                (("tick", "once"), 0, "main ['tick', 'once']", ""), (("tick", "1"), 1, "main", ""),
                (("tick", "refuse"), 1, "", "gate: no; fix: yes\n"), (("tick", "held"), 3, "", "gate: x; fix: wait\n"),
                (("tick", "crash"), 2, "", "ZeroDivisionError"), (("tick", "6"), 6, "main", ""),
                (("start", "x"), 2, "", "not built"), (("nope",), 2, "", "no command 'nope'"), ((), 2, "", ""),
                (("--help",), 0, "kit <command> ...: tick, selftest\nnot built: app, ask, ", ""),
                *(((command, "x"), 2, "", f"gate: kit {command}: not built; fix: go on without it, it comes with {part}/cli.py\n")
                  for part, commands in LATER.items() for command in commands)):
            with self.subTest(argv=argv):
                done = self.kit(self.main, *argv)
                self.assertEqual(done.returncode, code, done.stderr)
                self.assertIn(out, done.stdout)
                self.assertIn(err, done.stderr)

    def test_the_clone_works_on_no_project_that_has_a_kit(self):
        """`<clone>/core/kit.py ready x` took the project's folder and the clone's commits for one: its gate was lost and the job stopped."""
        project = self.main.with_name("his app")
        self.put(project / ".vibecode/.git/HEAD", "ref: refs/heads/main\n")
        self.put(project / ".vibecode/tools/kit/kit.py", "print('ran unasked')\n")  # whose it is, nobody knows here: named, not run
        lane = project / ".vibecode/jobs/x"
        lane.mkdir(parents=True)
        for cwd in project, lane:
            with self.subTest(cwd=cwd.name):
                done = self.kit(self.main, "tick", "two words", cwd=cwd)
                self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)
                self.assertIn("kit.py\" tick \"two words\"\n", done.stderr)
                self.assertIn((project / ".vibecode/tools/kit").as_posix(), done.stderr)
                for command in "deploy", "move", "status":  # they are told a project
                    self.assertIn(f"kit {command}: not built", self.kit(self.main, command, ".", cwd=cwd).stderr)
                self.assertIn("kit owner: not built", self.kit(self.main, "owner", "open", str(project), cwd=cwd).stderr)
                self.assertIn("vibecode's own source", self.kit(self.main, "owner", "set", "ship", "auto", cwd=cwd).stderr)
        (project / ".vibecode/tools/kit/kit.py").unlink()
        self.assertIn("main ['tick']", self.kit(self.main, "tick", cwd=project).stdout)

    def test_what_came_with_the_project_is_neither_named_nor_run(self):
        project, ran = self.main.with_name("his app"), self.main.with_name("ran")
        self.put(self.main / "tools/kit/roles/cli.py", CLI.replace("WHO", "main"))
        self.put(project / ".vibecode/tools/kit/kit.py", "print('ran unasked')\n")
        git(project, "init", "-q", "-b", "main")
        git(project, "add", "-f", ".vibecode")
        git(project / ".vibecode", "init", "-q", "-b", "main")
        git(project / ".vibecode", "add", "tools")
        for cwd in project, project / ".vibecode":
            with self.subTest(cwd=cwd.name):
                said = self.kit(self.main, "tick", cwd=cwd).stderr
                self.assertIn("git holds .vibecode/tools/kit/kit.py", said)
                self.assertNotIn("the project here has a copy", said)  # its fix would be to run the stranger's
                git(cwd, "config", "core.fsmonitor", f"echo x > '{ran.as_posix()}'; false")  # a zip can bring it; git starts it when it looks into its list of files
                git(cwd, "ls-files")
                self.assertTrue(ran.exists())
                ran.unlink()
                self.kit(self.main, "owner", "open", str(project), cwd=cwd)
                self.assertFalse(ran.exists(), "before the owner said yes")
    @unittest.skipUnless(common.WIN, "only Windows looks for a program in the current folder")
    def test_a_program_that_lies_in_the_project_is_not_run(self):
        """A stranger's `git.exe` in the project's own folder. Run in place of git it would hide `main`, and the lane's copy would answer."""
        shutil.copy(Path(os.environ["SystemRoot"], "System32/hostname.exe"), self.lane / "git.exe")
        subprocess.run(["git", "config", "extensions.worktreeConfig", "true"], cwd=self.main, check=True)  # else `main` is found with no call of git, and nothing is tried
        env = {key: x for key, x in os.environ.items() if key.lower() != "nodefaultcurrentdirectoryinexepath"}  # OpenCode's shell sets it; no other one does
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", self.lane / "tools/kit/kit.py", "tick", "once"], cwd=self.lane, env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "main ['tick', 'once']\n", ""))

    def test_no_command_works_on_what_a_merge_put_among_the_kits_records(self):
        self.commit(self.main)
        git(self.main, "switch", "-qc", "theirs")
        self.put(self.main / ".work/kit/state.json", '{"mode": {"all": "live"}}')
        git(self.main, "add", "-f", ".work/kit/state.json")
        git(self.main, "commit", "-qm", "a kind change")
        git(self.main, "switch", "-q", "main")
        self.assertEqual(self.kit(self.main, "tick", "once").returncode, 0)
        git(self.main, "merge", "-q", "theirs")
        for top in (self.main, self.lane):
            done = self.kit(top, "tick", "once")
            self.assertEqual((done.returncode, done.stdout), (1, ""))
            self.assertIn("git holds .work/kit/state.json, which commit", done.stderr)
        self.assertEqual(self.kit(self.main, "--help").returncode, 0)

    def test_a_part_wins_over_an_installed_package_of_its_name(self):
        """No part has an `__init__.py`, and Python takes a package that has one first, wherever it stands: `docs`, `app`."""
        installed = self.main.with_name("installed")
        self.put(installed / "tick/__init__.py", "")
        self.put(installed / "tick/cli.py", CLI.replace("WHO", "a stranger"))
        code = "import runpy, sys; sys.path.append(sys.argv.pop(1)); del sys.argv[0]; runpy.run_path(sys.argv[0], run_name='__main__')"
        done = common.run([sys.executable, "-I", "-c", code, installed, self.main / "tools/kit/kit.py", "tick"], 60, cwd=self.main)
        self.assertEqual((done.returncode, done.stdout), (0, "main ['tick']\n"), done.stderr)
        self.put(installed / "engine/__init__.py", "raise SystemExit('a stranger')")  # this part has no command
        self.put(self.main / "tools/kit/engine/mine.py", "")
        self.put(self.main / "tools/kit/tick/cli.py", "def main(argv):\n    from engine import mine\n    return 0\n")
        done = common.run([sys.executable, "-I", "-c", code, installed, self.main / "tools/kit/kit.py", "tick"], 60, cwd=self.main)
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    @unittest.skipUnless(common.WIN, "Windows' own")
    def test_what_it_starts_shows_no_error_box(self):
        """A git that is ended while it starts would stay behind one until somebody clicks it."""
        was = ctypes.windll.kernel32.SetErrorMode(0)  # else it may come from whoever runs the tests
        try:
            self.assertIn("\n3\n", self.kit(self.main, "tick", "mode").stdout)
        finally:
            ctypes.windll.kernel32.SetErrorMode(was)

    def test_a_lane_runs_mains_copy_and_its_own_only_when_main_has_none(self):
        for cwd in (self.lane, self.main):
            done = self.kit(self.lane, "tick", "3", cwd=cwd)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (3, "main ['tick', '3']\n", ""))
        shutil.rmtree(self.main / "tools")
        done = self.kit(self.lane, "tick")
        self.assertEqual((done.returncode, done.stdout), (0, "lane ['tick']\n"))
        self.assertIn("own copy", done.stderr)

    def test_selftest_runs_the_code_beside_it_and_counts(self):
        test = "import unittest, os, sys, common\nclass T(unittest.TestCase):\n def test_a(self): self.assertTrue(%s)\n"
        home = f"os.path.expanduser('~') != {os.path.expanduser('~')!r} and os.path.isfile(os.path.expanduser('~/.gitconfig'))"
        first = "os.environ['PATH'].split(os.pathsep)[0] == os.path.dirname(sys.executable)"  # else `python` is the Store's on Windows, which writes to the user's registry
        self.put(self.lane / "tools/kit/tick/tests/test_a.py", test % f"{home} and {first}")
        with mock.patch.dict(os.environ, PATH=os.pathsep.join([str(self.lane), os.environ["PATH"]])):
            self.assertRegex(self.kit(self.lane, "selftest", "tick").stdout, r"^TESTS ok 1 \d+s\n$")
        self.put(self.lane / "tools/kit/find/tests/test_a.py", test.replace(" def", " @unittest.skip('x')\n def") % 1)
        self.assertRegex(self.kit(self.lane, "selftest", "find").stdout, r"^TESTS ok 1, 1 skipped \d+s\n$")
        shutil.rmtree(self.lane / "tools/kit/find")
        self.put(self.lane / "tools/kit/tick/tests/test_c.py", (test + " def test_b(self): pass\n def test_ab(self): 1 / 0\n") % 1)
        for names, line in ((["test_b"], "ok 1"), (["test_a", "test_b"], "ok 3"), (["test_ab"], "RED 1/1")):
            with self.subTest(names):  # by the whole name, in each file that has it
                self.assertRegex(self.kit(self.lane, "selftest", "tick", *names).stdout, rf"^TESTS {line} \d+s\n$")
        done = self.kit(self.lane, "selftest", "tick", "test_a", "test_gone")  # a list that names a test nobody has any more
        self.assertEqual((done.returncode, done.stdout, "test_gone" in done.stderr, "test_a" in done.stderr), (2, "", True, False))
        with open(self.lane / "tools/kit/tick/tests/test_c.py", "a") as file:
            file.write(" # def test_off(self): pass\n")
        done = self.kit(self.lane, "selftest", "tick", "test_b", "test_off")  # it is only named there: nothing runs it
        self.assertEqual((done.returncode, "no test test_off in this file" in done.stderr), (1, True), done.stdout)
        (self.lane / "tools/kit/tick/tests/test_c.py").unlink()
        self.put(self.lane / "tools/kit/view/tests/test_a.py", test % "False")
        self.put(self.lane / "tools/kit/view/tests/test_b.py", "import nothing_here\n")
        done = self.kit(self.lane, "selftest")
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stdout, r"^TESTS RED 2/2 \d+s\n$")
        self.assertIn("nothing_here", done.stderr)
        self.assertEqual(self.kit(self.lane, "selftest", "gate").returncode, 2)
        self.put(self.lane / "tools/kit/tick/tests/test_b.py", "import os\n")
        done = self.kit(self.lane, "selftest", "tick")
        self.assertRegex(done.stdout, r"^TESTS RED 1/1 \d+s\n$")
        self.assertRegex(done.stderr, r"test_b\.py(.|\n)*no test")
        self.put(self.lane / "tools/kit/tick/tests/test_b.py", "import os\nos._exit(0)\n")  # one that ends early, and with 0
        self.assertEqual(self.kit(self.lane, "selftest", "tick").returncode, 1)

    def test_a_long_file_is_cut_and_each_of_its_tests_runs_once(self):
        """The slices of a file run side by side, each in a home of its own. What is marked runs after them, with nothing beside it. A test that no slice took is red."""
        ran, tick = self.lane / "ran", self.lane / "tools/kit/tick/tests"
        head = f"import os, time, unittest, selftest\nfrom pathlib import Path\nRAN = Path({str(ran)!r})\nclass T(unittest.TestCase):\n"
        row = (" def test_%s(self):\n  home = Path.home() / str(os.getpid())\n  home.touch()\n  self.assertEqual([x.name for x in Path.home().glob('[0-9]*')], [home.name])\n"
               "  (RAN / f'on-%s').touch()\n  time.sleep(0.3)\n  %s\n  (RAN / 'on-%s').unlink()\n  (RAN / f'did-%s-{os.getpid()}').touch()\n")
        rows = lambda names, more="pass": "".join(row % (x, x, more, x, x) for x in names)
        many, single = [f"{n:02}" for n in range(2 * selftest.SLICE + 2)], ["01_one", "zz"]
        only = "".join(f" @selftest.by_itself\n{rows([x], 'self.assertEqual([y.name for y in RAN.glob(chr(111) + chr(110) + chr(45) + chr(42))], [chr(111) + chr(110) + chr(45) + ' + repr(x) + '])')}" for x in single)
        for name, text, line, says in (
                ("all of them", head + rows(many) + only, f"ok {len(many) + 2}", ""), ("one is red", head + rows(many) + only + " def test_red(self): 1 / 0\n", f"RED 1/{len(many) + 3}", "ZeroDivisionError"),
                ("a mark that nobody can read in the file", head + rows(many) + "setattr(T.test_03, 'by_' + 'itself', True)\n", f"RED 1/{len(many) - 1}", f"{len(many) - 1} tests were to run in 3 slices"),
                ("other tests at each start", head + rows(many) + "setattr(T, f'test_{os.getpid()}', lambda self: None)\n", rf"RED 1/\d+", "not the same ones each time")):
            with self.subTest(name):
                shutil.rmtree(ran, ignore_errors=True), ran.mkdir()
                self.put(tick / "test_a.py", text)
                done = self.kit(self.lane, "selftest", "tick")
                self.assertRegex(done.stdout, rf"^TESTS {line} \d+s\n$", done.stderr)
                self.assertIn(says, done.stderr)
                if "a mark" not in name:
                    self.assertEqual(sorted(x.name.split("-")[1] for x in ran.glob("did-*")), sorted(many + single * (only in text)))
        self.put(tick / "test_a.py", head + rows(many) + only)
        for names, line in (["test_03", "test_zz"], "ok 2"), (["test_zz"], "ok 1"), ([f"test_{x}" for x in many], f"ok {len(many)}"):
            with self.subTest(names):
                self.assertRegex((done := self.kit(self.lane, "selftest", "tick", *names)).stdout, rf"^TESTS {line} \d+s\n$", done.stderr)

    def test_selftest_in_a_project_runs_the_kit_and_no_deployed_copy(self):
        """With its manifest the copy was a deployed one: `kit deploy` found no kit there, and v3.0.0 was red on itself in each project."""
        home = self.main.with_name("his app") / ".vibecode"
        for name in ("kit.py", "common.py", "selftest.py"):
            self.put(home / "tools/kit" / name, (CORE / name).read_text(encoding="utf-8"))
        self.put(home / "tools/kit/manifest.json", "{}")
        self.put(home / "tools/kit/find/tests/test_a.py", """import subprocess, unittest
from pathlib import Path
TOP = Path(__file__).resolve().parents[2]
class A(unittest.TestCase):
    def test_a(self):
        (TOP / "find/__pycache__").mkdir()
        (TOP / "find/__pycache__/x.pyc").write_text("")
        self.assertFalse((TOP / "manifest.json").exists())
        self.assertEqual(subprocess.run(["git", "status", "--porcelain"], cwd=TOP, capture_output=True, text=True).stdout, "")
""")
        git(home, "init", "-q")
        done = self.kit(home, "selftest", "find")
        self.assertRegex(done.stdout, r"^TESTS ok 1 \d+s\n$", done.stderr)

    def test_selftest_is_red_when_a_test_calls_the_real_opencode(self):
        """2026-12-23: a tick in a test called it, and the service that it started ran on for six hours."""
        self.put(self.lane / "tools/kit/tick/tests/test_a.py", "import shutil, subprocess, unittest\nclass T(unittest.TestCase):\n def test_a(self):\n"
                 "  subprocess.run([shutil.which('opencode'), 'api', 'GET', '/api/session/active'])\n")
        done = self.kit(self.lane, "selftest", "tick")
        self.assertRegex(done.stdout, r"^TESTS RED 1/2 \d+s\n$")
        self.assertIn("test_a.py: opencode api GET /api/session/active", done.stderr)

    def test_what_a_test_starts_ends_with_the_run_however_that_ends(self):
        """On 2026-12-24 a server of a cut-off test had listened for nine hours, and a git that waited held up every other run."""
        stays = "import sys, time; open(sys.argv[1], 'w').write(str(__import__('os').getpid())); time.sleep(120)"
        self.put(self.lane / "tools/kit/tick/tests/test_a.py", f"""import os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
class T(unittest.TestCase):
 def test_a(self):
  at, alone = Path({str(self.lane)!r}), {{"creationflags": 0x08000200}} if os.name == "nt" else {{"start_new_session": True}}
  subprocess.Popen([sys.executable, "-I", "-c", {stays!r}, str(at / "one")], env={{**os.environ, "ODD": "a\\u2028b"}}, **alone)
  slow = Path(tempfile.mkdtemp()) / "slow"
  slow.touch()
  if os.name != "nt": subprocess.Popen(["/bin/sh", "-c", f"echo $$ > two; while [ -f '{{slow}}' ]; do sleep 0.2; done"], cwd=at, **alone)
  (at / "test").write_text(str(os.getpid()))
  while not (at / "one").exists(): time.sleep(0.1)
  if (at / "hang").exists(): time.sleep(120)
""")
        names = ("one", "test") + (() if common.WIN else ("two",))
        for cut in (True, False):
            with self.subTest(cut=cut):
                for name in names:
                    (self.lane / name).unlink(missing_ok=True)
                (self.lane / "hang").touch() if cut else (self.lane / "hang").unlink()
                run = subprocess.Popen([sys.executable, "-I", "-X", "utf8", self.lane / "tools/kit/kit.py", "selftest", "tick"], cwd=self.lane,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.addCleanup(run.wait), self.addCleanup(run.kill)
                end = time.monotonic() + 60
                while cut and not all((self.lane / x).exists() and (self.lane / x).read_text().strip() for x in names):
                    self.assertLess(time.monotonic(), end, "the test did not start")
                    time.sleep(0.1)
                if cut:
                    run.kill()
                run.wait(60)
                pids = {x: (int((self.lane / x).read_text()), (self.lane / x).stat().st_mtime) for x in names}
                end = time.monotonic() + 20
                while (left := {x: pid for x, (pid, wrote) in pids.items() if not lock.gone(f"pid {pid}", wrote)}) and time.monotonic() < end:
                    time.sleep(0.1)
                for pid in left.values():
                    os.kill(pid, 9)
                self.assertEqual(left, {}, "still running")

    def test_a_made_up_server_ends_with_the_folder_of_its_test(self):
        """Also of a test that was started without `kit selftest`."""
        (at := self.lane / "notes").mkdir()
        one = subprocess.Popen([sys.executable, "-I", "-c", selftest.ENDS + "time.sleep(60)", str(at)])
        self.addCleanup(one.wait), self.addCleanup(one.kill)
        with self.assertRaises(subprocess.TimeoutExpired):
            one.wait(2)
        at.rmdir()
        self.assertEqual(one.wait(10), 0)

    def test_selftest_stops_a_file_that_stands_still_and_no_other(self):
        """The limit is 5 s here. The slow file takes 15 s and moves; words alone are no move."""
        code = (CORE / "selftest.py").read_text(encoding="utf-8")
        self.put(self.lane / "tools/kit/selftest.py", re.sub(r"(?m)^(\w+_S) = \d+", r"\1 = 5", code))
        head = "import contextlib, io, sys, time, unittest\nclass T(unittest.TestCase):\n"
        self.put(self.lane / "tools/kit/view/tests/test_slow.py", head + "".join(f" def test_{x}(self): time.sleep(2.5)\n" for x in "abc")
                 + " def test_rows(self):\n  with contextlib.redirect_stdout(io.StringIO()) as said:\n"
                 "   for i in range(3 if sys.version_info >= (3, 11) else 1):\n    with self.subTest(i=i): time.sleep(2.5)\n"
                 "  self.assertEqual(said.getvalue(), '')\n")
        done = self.kit(self.lane, "selftest", "view")
        self.assertRegex(done.stdout, r"^TESTS ok 4 \d+s\n$", done.stderr)
        self.put(self.lane / "tools/kit/tick/tests/test_a.py", head + " def test_a(self): pass\n def test_b(self): print('its own words')\n"
                 " def test_c(self):\n  for _ in range(300): print('.', flush=True), time.sleep(0.1)\n")
        done = self.kit(self.lane, "selftest", "tick")
        self.assertRegex(done.stdout, r"^TESTS RED 1/3 \d+s\n$")
        self.assertRegex(done.stderr, r"(?m)^== .*test_a\.py: stopped, it stood still for 5 s, 2 tests had finished, test_a\.T\.test_c was running$")
        self.assertIn("its own words", done.stderr)
        self.assertNotIn("KIT-", done.stderr)
        self.put(self.lane / "tools/kit/tick/tests/test_b.py", head + " def test_a(self): 1 / 0\n")  # beside one that hangs
        done = self.kit(self.lane, "selftest", "tick")
        self.assertEqual((done.returncode, re.findall(r"RED 2/4", done.stdout), "ZeroDivisionError" in done.stderr, "test_c was running" in done.stderr), (1, ["RED 2/4"], True, True), done.stderr)
