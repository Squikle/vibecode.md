"""A deployed tree's own suites: a fleet deploy (the team templates, the vault on) into a folder named `p`, then each
`tools/<part>/tests` run there, the parts side by side. The `templates/*` runs hold the same tests in place (the team
ones on `kit_tree.WORK`'s always+team copy), but only here are the files filled by `deploy.py` (`roles.json`,
`jobs.json`, `ci.json`), the team tools beside always's `jobs`, `kmap` and `vault`, and the project folder a one-letter
name: it catches a rule built from that name that matches too much (`role_data.project_rules` took
`<parent>/other-app` as this project when the parent was `p`).

Unset `VIBECODE_FULL`, it is a smoke: the deploy and its `ci` suite. The full run (all 5 parts, `work` in 3 groups, and
the runner's own test `SuiteRun`) takes as long as its longest run, about 1150 s per Python on a loaded machine by the
seconds of its files. It is for a release, a change to `deploy.py`, a placeholder, a template's folder layout or this
runner:
`VIBECODE_FULL=1 python3 -X utf8 -m unittest discover -s scripts/tests -p test_deployed_suites.py`."""
import collections
import concurrent.futures
import contextlib
import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
from trial import kill  # noqa: E402  (the process and its children)

PARTS = ("ci", "jobs", "kmap", "vault", "work")
FULL = bool(os.environ.get("VIBECODE_FULL"))  # set: every part and the runner's own tests; unset: the `ci` smoke
SMOKE = ("ci",)
ANSWERS = {"PROJECT": "demo", "SETUP": "fleet-6", "VAULT": True, "USAGE": "tokens", "M_PRODUCT": "p/top",
           "M_REVIEW": "p/top", "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small"}
TIMEOUT = 2700  # s for the deploy and for each run: one past it is cut, and red. It leaves 300 s under the 3000 s a kit
# merge gives this whole file; the runs go side by side, and all else in the file took 43-49 s beside a cut `work`
# `work` alone needs more than that whole file has (its files one at a time: 3258 s in a release, 2026-12-23), so it
# runs as 3 groups side by side: the files named here, and every other one. Seconds then: 1052, 1072, 1134. The two
# longest start their group. A new file needs no line here; a group near TIMEOUT: move files by their seconds
WORK_FIRST = (("test_git_argv.py", "test_coord_watch_ready.py"),  # 755, 297
              ("test_integrate_args.py", "test_ext_lane.py", "test_flow_ready.py", "test_lk.py"))  # 428, 300, 267, 77
RUNNER = '''\
import sys
import unittest


class Result(unittest.TextTestResult):
    """`-v`'s result plus one flushed `RED <kind>: <test>` line per red, as it happens: 3.10's `-v` prints no verdict
    for a failed subTest, and a suite killed at the limit never reaches its tracebacks."""

    def red(self, kind, test):
        self.stream.write(f"\\nRED {kind}: {test}\\n")
        self.stream.flush()

    def addFailure(self, test, err):
        self.red("FAIL", test)
        super().addFailure(test, err)

    def addError(self, test, err):
        self.red("ERROR", test)
        super().addError(test, err)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.red("FAIL" if issubclass(err[0], test.failureException) else "ERROR", subtest)
        super().addSubTest(test, subtest, err)

    def addUnexpectedSuccess(self, test):
        self.red("UNEXPECTED SUCCESS", test)
        super().addUnexpectedSuccess(test)

    def addSkip(self, test, reason):
        self.stream.write(f"\\nSKIPPED: {test}: {reason!r}\\n")
        super().addSkip(test, reason)


tests, files = sys.argv[1], sys.argv[2:] or ["test*.py"]
suite = unittest.TestSuite(unittest.TestLoader().discover(tests, f, tests) for f in files)
sys.exit(not unittest.TextTestRunner(resultclass=Result, verbosity=2).run(suite).wasSuccessful())
'''
RED = re.compile(r"^RED (?:FAIL|ERROR|UNEXPECTED SUCCESS): ")  # RUNNER's line for a test that failed or broke


def setUpModule():
    os.name == "nt" and ctypes.windll.kernel32.SetErrorMode(0x8003)  # a child that crashes opens no window (inherited)


def own_home(tmp: Path) -> dict:
    """The environment with this test's own HOME and config: a deploy or a suite never reaches the account's."""
    home = tmp / "home"
    home.mkdir()
    git = {"user.name": "t", "user.email": "t@t", "init.defaultBranch": "main", "commit.gpgsign": "false"}
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
           "XDG_DATA_HOME": str(home / ".local" / "share"), "GIT_CONFIG_COUNT": str(len(git))}
    for i, (key, value) in enumerate(git.items()):
        env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = key, value
    return env


def run(cmd, cwd, env):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=TIMEOUT)


def suite_cmd(tests: Path, files=()) -> list:
    """`tests`, or `files` of it in their order, run by RUNNER in this Python."""
    return [sys.executable, "-I", "-X", "utf8", "-c", RUNNER, str(tests), *files]


def groups(part: str, tests: Path) -> list:
    """The files of each run of `part`: `work`'s 3 groups; one run of the whole folder (no files) for another part."""
    if part != "work":
        return [()]
    named = {f for group in WORK_FIRST for f in group}
    return [*WORK_FIRST, tuple(sorted(p.name for p in tests.glob("test*.py") if p.name not in named))]


def misplaced(tests: Path, split: list) -> list:
    """The test files of `tests`, its sub-folders' too, that are not in exactly one group; a grouped one that is gone."""
    found = {p.relative_to(tests).as_posix() for p in tests.rglob("test*.py")}
    count = collections.Counter(f for group in split for f in group)
    return sorted(f for f in found | set(count) if count[f] != 1 or f not in found)


def suite_run(cmd, cwd, env, log: Path):
    """A suite's exit code (None: past TIMEOUT, then killed with its children; an interrupt kills them and is re-raised;
    a non-zero exit kills what is left of its process group), its stdout and stderr so far (apart:
    a test's buffered stdout would land after unittest's `Ran` line), its seconds. The output goes to `<log>.out` and
    `<log>.err`, not pipes: a child that outlives the suite holding them can't keep this waiting."""
    start = time.monotonic()
    with open(f"{log}.out", "wb") as out, open(f"{log}.err", "wb") as err:
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=out, stderr=err, start_new_session=True)  # for kill
        try:
            code = p.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            code = None
            kill(p)
            p.wait(timeout=60)
        except BaseException:  # a Ctrl-C too: in its own session, the suite no longer gets the terminal's
            kill(p)
            raise
        if code:  # a crash or a red: what it started goes with it (a group outlives its leader; a tree does not)
            kill(p)
    took = time.monotonic() - start
    return (code, *(Path(f"{log}.{x}").read_text(encoding="utf-8", errors="replace") for x in ("out", "err")), took)


def judge(code, out, err, took) -> tuple:
    """`("pass", "")` or `("fail", why)` for one `suite_run`. Cut at the limit is a fail too, slow or hung: what did not
    run is not green. Its why has the seconds, the reds it showed before and the test still running."""
    tail = (out + err).strip().splitlines()
    if code is None:
        reds = [line for line in err.splitlines() if RED.match(line)]
        last = next((line.strip() for line in reversed(err.splitlines()) if line.strip()), "")
        running = f"; still running: {last}" if last.endswith("...") else ""
        cut = f"cut after {took:.0f} s, at the {TIMEOUT} s limit; "
        if reds:
            return "fail", f"{cut}red before it: {reds[:5]}{running}\n" + "\n".join(tail[-40:])
        return "fail", f"{cut}no red before it{running}"
    if code != 0:
        return "fail", "\n".join(tail[-40:])
    if not any(line.startswith("Ran ") and not line.startswith("Ran 0 ") for line in tail[-6:]):
        return "fail", f"no tests ran: {tail[-6:]}"
    return "pass", ""


def parts_pass(case, app: Path, parts: list, logs: Path) -> None:
    """Each `tools/<part>/tests` of `app` in its `groups`, all side by side, each with a home of its own, its output in
    `logs`: a red subTest of `case` for each run that is not green, and for a part with a file no group runs. A skip is
    no red: `<run>: <n> skipped` and each skipped test with its reason go to stderr, for whoever reads the release."""
    runs = []
    for part in parts:
        tests = app / "tools" / part / "tests"
        split = groups(part, tests)
        for n, files in enumerate(split, 1):
            many = len(split) > 1
            where = f"tools/{part}/tests" + f", group {n} of {len(split)}" * many
            runs.append((f"{part}-{n}" if many else part, where, suite_cmd(tests, files)))
        if len(split) > 1:
            with case.subTest(part=part):
                lost = misplaced(tests, split)
                case.assertEqual(lost, [], f"tools/{part}/tests: not in exactly one group: {lost}")

    def suite(run):
        (box := logs / f"{run[0]}-box").mkdir()
        return suite_run(run[2], app, own_home(box), logs / run[0])
    with concurrent.futures.ThreadPoolExecutor(len(runs)) as pool:
        results = list(pool.map(suite, runs))
    for (name, where, _), result in zip(runs, results):
        skips = [f"  {line}" for line in result[2].splitlines() if line.startswith("SKIPPED: ")]
        print("\n".join([f"{where}: {len(skips)} skipped", *skips]), file=sys.stderr)
        with case.subTest(part=name):
            verdict, why = judge(*result)
            case.assertEqual(verdict, "pass", f"{where}: {why}")


class DeployedSuites(unittest.TestCase):
    def test_each_tools_suite_passes_in_a_deployed_team_tree(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        env = own_home(tmp)
        (tmp / "a.json").write_text(json.dumps(ANSWERS), encoding="utf-8")
        app = tmp / "p"
        py = [sys.executable, "-I", "-X", "utf8"]
        done = run(py + [str(SKILL / "scripts" / "deploy.py"), str(app), str(tmp / "a.json")], tmp, env)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
        for args, want in ((["log", "-1", "--format=%s"], "Set up the vibecode workflow."), (["status", "--porcelain"], "")):
            self.assertEqual(run(["git", *args], app, env).stdout.strip(), want, args)  # deploy.first_commit
        self.assertTrue((app / ".opencode" / "plugins" / "relpath-guard.js").is_file(), "not a team tree")
        parts = [p for p in PARTS if (app / "tools" / p / "tests").is_dir()]
        self.assertEqual(parts, list(PARTS))
        parts_pass(self, app, parts if FULL else list(SMOKE), tmp)


SLOW = "class B(unittest.TestCase):\n    def test_2(self):\n        time.sleep(600)\n"  # runs after class A's
# a grandchild on the suite's own stdout and stderr: a dot per 0.2 s into dots, for 120 s or until stop exists
TICK = ("import os, sys, time\nend = time.time() + 120\n"
        "while time.time() < end and not os.path.exists(sys.argv[2]):\n    open(sys.argv[1], 'a').write('.')\n"
        "    time.sleep(0.2)\n")
CHILD = "        subprocess.Popen([sys.executable, '-c', {tick!r}, {dots!r}, {stop!r}])\n"
RUNNER_TESTS = "VIBECODE_FULL=1 runs the runner's own test (~24 s): with the full deployed run, not per merge"


@unittest.skipUnless(FULL, RUNNER_TESTS)
class SuiteRun(unittest.TestCase):
    """`suite_run` and `judge` on a tiny suite, TIMEOUT 20 s: a red shown before the limit is named on any Python, a
    hang fails and names its test, and neither a grandchild on the suite's output nor a crash leaves this waiting or a
    process behind."""

    def test_a_red_before_the_limit_fails_and_a_hang_or_crash_ends_in_time(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        dots, stop = tmp / "dots", str(tmp / "stop")
        self.addCleanup(lambda: ((tmp / "stop").write_text("", encoding="utf-8"), time.sleep(1)))  # ends the crash's
        child = CHILD.format(tick=TICK, dots=str(dots), stop=stop)
        hung = "no red before it; still running: test_2 (test_p.B"
        cases = (  # name, class A (B, a hang, follows unless A ends the run), verdict, a text in its why
            ("fail", "    def test_1(self):\n        self.fail('x')\n", "fail", "RED FAIL: test_1"),
            ("subtest", "    def test_1(self):\n        with self.subTest(i=1):\n            self.fail('x')\n",
             "fail", "RED FAIL: test_1"),
            ("setUpClass", "    @classmethod\n    def setUpClass(cls):\n        raise OSError('x')\n\n"
                           "    def test_1(self):\n        pass\n", "fail", "RED ERROR: setUpClass"),
            ("hang", "    def test_1(self):\n        pass\n", "fail", hung),
            ("grandchild", "    def test_1(self):\n" + child, "fail", hung),
            ("crash", "    def test_1(self):\n" + CHILD.format(tick=TICK, dots=str(tmp / "dots-2"), stop=stop)
             + f"        while not os.path.exists({str(tmp / 'dots-2')!r}):\n            time.sleep(0.05)\n"
             + "        os._exit(3)\n", "fail", ""),  # its grandchild, ticking, holds the output past the limit
            ("empty", None, "fail", "Ran 0 tests"))  # 3.10 exits 0 on it, 3.12+ exits 5

        def one(case):
            name, a, _, _ = case
            (tmp / name).mkdir()
            (tmp / name / "test_p.py").write_text("import os, subprocess, sys, time, unittest\n" + (
                "" if a is None else "\n\nclass A(unittest.TestCase):\n" + a + "\n\n" + SLOW), encoding="utf-8")
            return suite_run(suite_cmd(tmp / name), tmp, dict(os.environ), tmp / f"{name}-log")
        with mock.patch.object(sys.modules[__name__], "TIMEOUT", 20):
            with concurrent.futures.ThreadPoolExecutor(len(cases)) as pool:
                results = list(pool.map(one, cases))
            left = grows(dots, tmp / "dots-2")
            for (name, _, verdict, said), (code, out, err, took) in zip(cases, results):
                with self.subTest(name):
                    got, why = judge(code, out, err, took)
                    self.assertEqual(got, verdict, why)
                    self.assertIn(said, why)
                    self.assertLess(took, TIMEOUT + 15, "past the limit and the kill")
        self.assertEqual(left[0], 0, "a grandchild still ran after the kill")
        if os.name != "nt":  # taskkill finds no tree once its root exited; a process group outlives its leader
            self.assertEqual(left[1], 0, "a crashed suite's grandchild still ran")


class CutPart(unittest.TestCase):
    """Per merge (~3 s): a part cut at the limit is red, never a skip. Two releases (beta.34, beta.36) were green with
    `tools/work` cut at 1500 s and counted as skipped."""

    def test_a_part_cut_at_the_limit_is_red_with_its_name_and_seconds(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tests := tmp / "tools" / "slow" / "tests").mkdir(parents=True)
        (tests / "test_s.py").write_text("import time, unittest\n\n\n" + SLOW, encoding="utf-8")

        class Made(unittest.TestCase):  # in here, so discovery does not find it
            def runTest(self):
                parts_pass(self, tmp, ["slow"], tmp)
        got = unittest.TestResult()
        with mock.patch.object(sys.modules[__name__], "TIMEOUT", 2):
            Made().run(got)
        self.assertEqual((len(got.failures), got.errors, got.skipped), (1, [], []))
        self.assertIn("(part='slow')", str(got.failures[0][0]))
        self.assertRegex(got.failures[0][1], r"tools/slow/tests: cut after \d+ s, at the 2 s limit")


class Groups(unittest.TestCase):
    """Per merge: `work`'s test files in their groups, so a file no group runs is red long before a release."""

    def test_each_work_test_file_of_a_team_tree_is_in_exactly_one_group(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        for layer in ("always", "team", "reviewers"):
            shutil.copytree(SKILL / "templates" / layer / "tools" / "work" / "tests", tmp, dirs_exist_ok=True)
        self.assertEqual(misplaced(tmp, groups("work", tmp)), [])
        self.assertEqual(len(groups("work", tmp)), 3)
        self.assertEqual([g[0] for g in groups("work", tmp)[:2]], ["test_git_argv.py", "test_integrate_args.py"])
        (tmp / "test_new.py").write_text("", encoding="utf-8")  # a new file needs no edit here
        self.assertIn("test_new.py", groups("work", tmp)[2])
        self.assertEqual(misplaced(tmp, groups("work", tmp)), [])
        twice = [*groups("work", tmp), ["test_new.py", "test_gone.py"]]
        self.assertEqual(misplaced(tmp, twice), ["test_gone.py", "test_new.py"])  # no such file; in two groups

    def test_a_file_in_no_group_and_a_red_in_one_are_red_with_their_names(self):
        """Made-up `work`: a red, a green, a skip (said with its test and reason) and a file in a sub-folder, which no
        group runs."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tests := tmp / "tools" / "work" / "tests" / "sub").mkdir(parents=True)
        one = "import unittest\n\n\nclass A(unittest.TestCase):\n    def test_1(self):\n        self.assertTrue({})\n"
        for name, good in (("test_a.py", True), ("test_b.py", False), ("test_c.py", True), ("sub/test_lost.py", True)):
            (tests.parent / name).write_text(one.format(good), encoding="utf-8")
        (tests.parent / "test_a.py").write_text(one.format(True).replace("    def", "    @unittest.skip('no node')\n    def"),
                                                encoding="utf-8")

        class Made(unittest.TestCase):
            def runTest(self):
                parts_pass(self, tmp, ["work"], tmp)
        got, said = unittest.TestResult(), io.StringIO()
        with contextlib.redirect_stderr(said), \
                mock.patch.object(sys.modules[__name__], "WORK_FIRST", (("test_a.py",), ("test_b.py",))):
            Made().run(got)
        self.assertEqual((got.errors, got.skipped), ([], []))
        reds = [why for _, why in got.failures]
        self.assertEqual(len(reds), 2, reds)
        self.assertIn("not in exactly one group: ['sub/test_lost.py']", reds[0])
        self.assertIn("tools/work/tests, group 2 of 3: ", reds[1])
        self.assertIn("RED FAIL: test_1 (test_b.A", reds[1])
        self.assertRegex(said.getvalue(), r"tools/work/tests, group 1 of 3: 1 skipped\n  SKIPPED: test_1 \(test_a\.A.*: 'no node'\n")
        self.assertIn("group 3 of 3: 0 skipped\n", said.getvalue())


class Judge(unittest.TestCase):
    """`judge` alone, per merge: the smoke's verdict goes through it."""

    def test_a_run_of_no_tests_fails_whatever_its_exit_code(self):
        self.assertEqual(judge(0, "", "\n----\nRan 0 tests in 0.000s\n\nOK\n", 0.1)[0], "fail")  # 3.10's empty run


def grows(*files) -> list:
    """How many bytes each tick file gained in 1.5 s: 0 once its ticker is gone."""
    sizes = [f.stat().st_size for f in files]
    time.sleep(1.5)
    return [f.stat().st_size - s for f, s in zip(files, sizes)]


class Interrupted(unittest.TestCase):
    """A Ctrl-C (or any exception) while a turn or a suite runs stops it and its children: started in their own
    session, they no longer get the terminal's SIGINT (POSIX). Per merge (5 s): the only guard of `trial.Real.run`'s."""

    def test_an_interrupt_mid_wait_leaves_no_process(self):
        import trial
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        stop = str(tmp / "stop")
        self.addCleanup(lambda: ((tmp / "stop").write_text("", encoding="utf-8"), time.sleep(1)))
        # the process: a grandchild ticking into <name>-2, then a tick of its own into <name>
        body = "import subprocess, sys\n{child}" + TICK.replace("sys.argv[1]", "{dots!r}").replace("sys.argv[2]",
                                                                                                   "{stop!r}")

        def script(name):
            child = CHILD.format(tick=TICK, dots=str(tmp / f"{name}-2"), stop=stop).strip() + "\n"
            return [sys.executable, "-c", body.format(child=child, dots=str(tmp / name), stop=stop)]
        real_popen, real_wait, real_sleep = subprocess.Popen, subprocess.Popen.wait, time.sleep
        ours = []

        def ticks(name):  # a Popen that runs `script(name)` for the turn's or suite's command, any other as asked
            def popen(cmd, **kw):
                if cmd[0] not in ("opencode", "x"):
                    return real_popen(cmd, **kw)  # kill's own run
                ours.append(real_popen(script(name), **{**kw, "cwd": str(tmp)}))
                return ours[-1]
            return popen

        def wait(p, timeout=None):  # suite_run's wait, interrupted once both tick
            if p not in ours:
                return real_wait(p, timeout)
            while not (tmp / "suite").exists() or not (tmp / "suite-2").exists():
                real_sleep(0.1)
            raise KeyboardInterrupt

        def poll():  # Real.run's poll, interrupted once both tick
            if (tmp / "turn").exists() and (tmp / "turn-2").exists():
                raise KeyboardInterrupt
            return ""
        turn = trial.Real("opencode", dict(os.environ), tmp, "p/m", None)
        runs = {"turn": (lambda: turn.run(None, None, "hi", poll), mock.patch.object(trial.time, "sleep",
                                                                                      lambda s: real_sleep(0.2))),
                "suite": (lambda: suite_run(["x"], tmp, dict(os.environ), tmp / "log"),
                          mock.patch.object(subprocess.Popen, "wait", wait))}
        for name, (go, patch) in runs.items():
            with self.subTest(name), mock.patch.object(subprocess, "Popen", ticks(name)), patch:
                with self.assertRaises(KeyboardInterrupt):
                    go()
            with self.subTest(name):
                self.assertEqual(grows(tmp / name, tmp / f"{name}-2"), [0, 0], "still running after the interrupt")


if __name__ == "__main__":
    unittest.main()
