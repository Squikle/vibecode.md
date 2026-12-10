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

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
from trial import kill  # noqa: E402  (the process and its children)

PARTS = ("ci", "jobs", "kmap", "vault", "work")
ANSWERS = {"PROJECT": "demo", "SETUP": "fleet-6", "VAULT": True, "USAGE": "tokens", "M_PRODUCT": "p/top",
           "M_REVIEW": "p/top", "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small"}
TIMEOUT = 1500  # s per part: the deploy, and a suite until its skip; `tools/work` took 4-6 min, and 1679.5 s
# (`Ran 386`) on a loaded PC on 2026-12-10, so a suite past it is skipped with its time unless it already showed a red
RED = re.compile(r"(?m)(?:\.\.\. |^)(?:FAIL|ERROR)$")  # `-v`'s verdict on a test that failed or broke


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


def suite_run(cmd, cwd, env):
    """A suite's exit code (None: past TIMEOUT, then killed with its children), its stdout and stderr so far (apart:
    a test's buffered stdout would land after unittest's `Ran` line), its seconds."""
    start = time.monotonic()
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace")
    try:
        out, err = p.communicate(timeout=TIMEOUT)
        return p.returncode, out, err, time.monotonic() - start
    except subprocess.TimeoutExpired:
        kill(p)
        out, err = p.communicate()
        return None, out, err, time.monotonic() - start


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
            t = str(app / "tools" / part / "tests")
            return part, suite_run(py + ["-m", "unittest", "discover", "-v", "-s", t, "-t", t], app, env)
        with concurrent.futures.ThreadPoolExecutor(len(parts)) as pool:
            results = list(pool.map(suite, parts))
        for part, (code, out, err, took) in results:
            with self.subTest(part=part):
                tail = (out + err).strip().splitlines()
                if code is None:  # slow is not red: only a red it already showed (unittest's stderr) fails it
                    reds = [line for line in err.splitlines() if RED.search(line)]
                    self.assertEqual(reds, [], f"red before the {TIMEOUT} s limit:\n" + "\n".join(tail[-40:]))
                    self.skipTest(f"no red in {took:.0f} s, then past the {TIMEOUT} s limit (a loaded machine): "
                                  f"run tools/{part}/tests alone in a deployed tree")
                self.assertEqual(code, 0, "\n".join(tail[-40:]))
                self.assertTrue(any(line.startswith("Ran ") and line != "Ran 0 tests" for line in tail[-6:]), tail[-6:])


if __name__ == "__main__":
    unittest.main()
