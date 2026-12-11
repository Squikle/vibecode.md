"""A deployed tree's own suites: a fleet deploy (the team templates, the vault on) into a folder named `p`, then each
`tools/<part>/tests` run there, the parts side by side. The team tests only pass in their deployed layout
(`relpath-guard.js` under `.opencode/`, `merge_gate.py` beside `flow.py`), so no other kit suite guards them; the
one-letter folder catches a rule built from the project's folder name that matches too much (`role_data.project_rules`
took `<parent>/other-app` as this project when the parent was `p`)."""
import concurrent.futures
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
ANSWERS = {"PROJECT": "demo", "SETUP": "fleet-6", "VAULT": True, "USAGE": "tokens", "M_PRODUCT": "p/top",
           "M_REVIEW": "p/top", "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small"}
TIMEOUT = 1500  # s per part: the deploy, and a suite until its skip; `tools/work` took 4-6 min, and 1679.5 s
# (`Ran 386`) on a loaded PC on 2026-12-10, so a suite past it is skipped with its time unless it already showed a red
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


unittest.main(module=None, argv=["unittest", "discover", "-s", sys.argv[1], "-t", sys.argv[1]],
              testRunner=unittest.TextTestRunner(resultclass=Result, verbosity=2))
'''
RED = re.compile(r"^RED (?:FAIL|ERROR|UNEXPECTED SUCCESS): ")  # RUNNER's line for a test that failed or broke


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


def suite_cmd(tests: Path) -> list:
    """`tests` discovered and run by RUNNER, in this Python."""
    return [sys.executable, "-I", "-X", "utf8", "-c", RUNNER, str(tests)]


def suite_run(cmd, cwd, env, log: Path):
    """A suite's exit code (None: past TIMEOUT, then killed with its children), its stdout and stderr so far (apart:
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
    took = time.monotonic() - start
    return (code, *(Path(f"{log}.{x}").read_text(encoding="utf-8", errors="replace") for x in ("out", "err")), took)


def judge(code, out, err, took) -> tuple:
    """`("pass", "")`, `("fail", why)` or `("skip", why)` for one `suite_run`: past the limit, only a red it already
    showed fails it (slow is not red), and the skip names the test still running."""
    tail = (out + err).strip().splitlines()
    if code is None:
        reds = [line for line in err.splitlines() if RED.match(line)]
        if reds:
            return "fail", f"red before the {TIMEOUT} s limit: {reds[:5]}\n" + "\n".join(tail[-40:])
        last = next((line.strip() for line in reversed(err.splitlines()) if line.strip()), "")
        running = f", still running: {last}" if last.endswith("...") else ""
        return "skip", f"no red in {took:.0f} s, then past the {TIMEOUT} s limit (slow or hung{running})"
    if code != 0:
        return "fail", "\n".join(tail[-40:])
    if not any(line.startswith("Ran ") and not line.startswith("Ran 0 ") for line in tail[-6:]):
        return "fail", f"no tests ran: {tail[-6:]}"
    return "pass", ""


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
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "deploy"]):
            self.assertEqual(run(["git", *args], app, env).returncode, 0, args)
        self.assertTrue((app / ".opencode" / "plugins" / "relpath-guard.js").is_file(), "not a team tree")
        parts = [p for p in PARTS if (app / "tools" / p / "tests").is_dir()]
        self.assertEqual(parts, list(PARTS))

        def suite(part):
            return part, suite_run(suite_cmd(app / "tools" / part / "tests"), app, env, tmp / part)
        with concurrent.futures.ThreadPoolExecutor(len(parts)) as pool:
            results = list(pool.map(suite, parts))
        for part, result in results:
            with self.subTest(part=part):
                verdict, why = judge(*result)
                if verdict == "skip":
                    self.skipTest(f"{why}: run tools/{part}/tests alone in a deployed tree")
                self.assertEqual(verdict, "pass", why)


SLOW = "class B(unittest.TestCase):\n    def test_2(self):\n        time.sleep(600)\n"  # runs after class A's
# a grandchild on the suite's own stdout and stderr: a dot per 0.2 s into dots, for 120 s or until stop exists
TICK = ("import os, sys, time\nend = time.time() + 120\n"
        "while time.time() < end and not os.path.exists(sys.argv[2]):\n    open(sys.argv[1], 'a').write('.')\n"
        "    time.sleep(0.2)\n")
CHILD = "        subprocess.Popen([sys.executable, '-c', {tick!r}, {dots!r}, {stop!r}])\n"


class SuiteRun(unittest.TestCase):
    """`suite_run` and `judge` on a tiny suite, TIMEOUT 20 s: a red shown before the limit fails on any Python, a hang
    names its test, and neither a grandchild on the suite's output nor a crash leaves this waiting or a process
    behind."""

    def test_a_red_before_the_limit_fails_and_a_hang_or_crash_ends_in_time(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        dots, stop = tmp / "dots", str(tmp / "stop")
        self.addCleanup(lambda: ((tmp / "stop").write_text("", encoding="utf-8"), time.sleep(1)))  # ends the crash's
        child = CHILD.format(tick=TICK, dots=str(dots), stop=stop)
        cases = (  # name, class A (B, a hang, follows unless A ends the run), verdict, a text in its why
            ("fail", "    def test_1(self):\n        self.fail('x')\n", "fail", "RED FAIL: test_1"),
            ("subtest", "    def test_1(self):\n        with self.subTest(i=1):\n            self.fail('x')\n",
             "fail", "RED FAIL: test_1"),
            ("setUpClass", "    @classmethod\n    def setUpClass(cls):\n        raise OSError('x')\n\n"
                           "    def test_1(self):\n        pass\n", "fail", "RED ERROR: setUpClass"),
            ("hang", "    def test_1(self):\n        pass\n", "skip", "still running: test_2 (test_p.B"),
            ("grandchild", "    def test_1(self):\n" + child, "skip", "still running: test_2 (test_p.B"),
            ("crash", "    def test_1(self):\n" + CHILD.format(tick=TICK, dots=str(tmp / "dots-2"), stop=stop)
             + "        os._exit(3)\n", "fail", ""))  # its grandchild holds the output past the limit

        def one(case):
            name, a, _, _ = case
            (tmp / name).mkdir()
            (tmp / name / "test_p.py").write_text(
                "import os, subprocess, sys, time, unittest\n\n\nclass A(unittest.TestCase):\n" + a + "\n\n" + SLOW,
                encoding="utf-8")
            return suite_run(suite_cmd(tmp / name), tmp, dict(os.environ), tmp / f"{name}-log")
        with mock.patch.object(sys.modules[__name__], "TIMEOUT", 20):
            with concurrent.futures.ThreadPoolExecutor(len(cases)) as pool:
                results = list(pool.map(one, cases))
            size = dots.stat().st_size
            time.sleep(1.5)
            left = dots.stat().st_size - size
            for (name, _, verdict, said), (code, out, err, took) in zip(cases, results):
                with self.subTest(name):
                    got, why = judge(code, out, err, took)
                    self.assertEqual(got, verdict, why)
                    self.assertIn(said, why)
                    self.assertLess(took, TIMEOUT + 15, "past the limit and the kill")
        self.assertEqual(left, 0, "a grandchild still ran after the kill")


if __name__ == "__main__":
    unittest.main()
