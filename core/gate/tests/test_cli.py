"""`kit gate` as it is called, in a scratch project with the gate in it: whose `ci.json` counts, and the forward."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_gate import Repo, core

GATE = Path(__file__).resolve().parents[1]
PY = f'"{sys.executable}"'


def ci(script: str, **more) -> str:
    return json.dumps({"parts": [{"name": "unit", "cmd": f"{PY} {script}", "paths": ["*"], "junit": "out.xml"}],
                       "cpu_slots": 0, "cache": False, **more})


def suite(red: bool) -> str:
    """A test command that writes its report: one test, `t::a`."""
    body = '<failure message="broken"/>' if red else ""
    return (f"open('out.xml', 'w').write('<testsuite><testcase classname=\"t\" name=\"a\">{body}</testcase></testsuite>')\n"
            f"raise SystemExit({int(red)})\n")


class Project(unittest.TestCase):
    """One scratch project for a class; each row makes a lane of its own."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.main = Repo(cls.root / "main")
        shutil.copytree(GATE, cls.main.root / "kit/gate", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        shutil.copy(GATE.parent / "common.py", cls.main.root / "kit")
        cls.main.commit("start", {".gitignore": "kit/\n.work/\n", "t.py": suite(False), ".kit/ci.json": ci("t.py")})

    def lane(self, name: str, files: dict) -> Repo:
        tree = self.root / name
        self.main.git("worktree", "add", "-q", "-b", name, str(tree), "main")
        lane = Repo.__new__(Repo)
        lane.root = tree
        for path in [f for f, text in files.items() if text is None]:
            lane.git("rm", "-q", path)
        lane.commit(name, {f: text for f, text in files.items() if text is not None})
        return lane

    def gate(self, cwd: Path, *words, **env) -> tuple[int, str, str]:
        done = subprocess.run([*self.kit(), *words], cwd=cwd, capture_output=True, input="typed", text=True,
                              encoding="utf-8", timeout=120, env={**os.environ, **env})
        return done.returncode, done.stdout, done.stderr

    def kit(self) -> list[str]:
        return [sys.executable, "-I", "-X", "utf8", str(self.main.root / "kit/gate/cli.py")]


class WhoseCi(Project):
    def test_a_lanes_commands_are_its_own_its_excuses_are_mains(self):
        listed = json.dumps({"reds": [{"part": "unit", "test": "t::a", "kind": "red", "machines": ["any"], "why": "x",
                                       "source": "x"}]})
        start = self.main.git("rev-parse", "main")
        for name, files, code, out, err in (
                ("renamed", {"t.py": None, "new.py": suite(False), ".kit/ci.json": ci("new.py")}, 0, " GREEN ", ""),
                ("its-own-red-listed", {"t.py": suite(True), ".kit/known-reds.json": listed}, 1, " NEW-RED ", ""),
                ("no-ci-json", {".kit/ci.json": None}, 0, " GREEN ", "no .kit/ci.json: main's is used"),
                ("broken", {".kit/ci.json": "{"}, 6, " PRECHECK - .kit/ci.json: ", "")):
            with self.subTest(name):
                lane = self.lane(name, files)
                got = self.gate(lane.root, "run", "HEAD")
                self.assertEqual(got[0], code, got)
                self.assertIn(out, got[1])
                self.assertIn(err, got[2])
                path = self.main.root / f".work/ci/{lane.git('rev-parse', 'HEAD')[:8]}.json"
                self.assertEqual(path.exists(), code != 6)
                if code != 6:  # `since`, a sha, also when `base` is a word that moves
                    result = json.loads(path.read_text(encoding="utf-8"))
                    self.assertEqual((result["base"], result["since"]), ("main", start))
        with self.subTest("the same red listed in main's checkout"):
            (self.main.root / ".kit/known-reds.json").write_text(listed, encoding="utf-8")
            self.addCleanup((self.main.root / ".kit/known-reds.json").unlink)
            code, out, _ = self.gate(self.root / "its-own-red-listed", "run", "HEAD")
            self.assertEqual((code, " KNOWN-RED " in out), (0, True), out)

    def test_which_keys_a_commit_sets(self):
        """A key's value in main, in the commit and on this machine (None: not there), and the one that counts."""
        own = self.root / "machine.json"
        config = {**core.DEFAULTS, "main": str(self.main.root)}

        def of_commit(text, **mains):
            shown = subprocess.CompletedProcess([], 0, text, "")
            with mock.patch.object(core, "run", return_value=shown):
                return core.of_commit({**config, **mains}, "a" * 40, str(own))
        for key, mains, commits, machines, want in (
                ("gate_slots", 2, 9, None, 2), ("ship", {"deploy": "a"}, {"deploy": "b"}, None, {"deploy": "a"}),
                ("stop_reds", 5, 7, None, 7), ("stop_reds", 5, 7, 3, 3),
                ("precheck", "a", None, None, core.DEFAULTS["precheck"]), ("setup", "a", None, None, None),
                ("docker", {"service": "a"}, {"service": "b"}, {"x": 1}, {"service": "b", "x": 1})):
            with self.subTest(key=key, commits=commits, machines=machines):
                own.write_text(json.dumps({key: machines} if machines else {}), encoding="utf-8")
                text = json.dumps({"parts": [], **({key: commits} if commits else {})})
                self.assertEqual(of_commit(text, **{key: mains}).get(key), want)
        for text in ("{}", "[]", '{"parts": {}}'):
            with self.subTest(text), self.assertRaises(ValueError):
                of_commit(text)

    def test_the_end_of_a_gate_ends_what_it_started(self):
        """A part whose command starts two more processes; the gate is stopped as Ctrl+C does, or killed by the pid in
        its `gate.pid`. Within seconds none of them is left."""
        child = "import os,time;open(os.environ['PIDS'],'a').write(str(os.getpid())+'\\n');time.sleep(25)"
        lane = self.lane("slow", {"t.py": "import subprocess, sys\n"
                                          f"subprocess.Popen([sys.executable, '-c', {child!r}])\n"
                                          f"subprocess.run([sys.executable, '-c', {child!r}])\n"})
        sha = lane.git("rev-parse", "HEAD")
        as_ctrl_c = """import _thread, os, sys, threading, time
def press():
    while not os.path.exists(os.environ['PIDS'] + '.stop'):
        time.sleep(0.1)
    _thread.interrupt_main()
threading.Thread(target=press, daemon=True).start()
sys.path.insert(0, sys.argv.pop(1))
import cli
sys.exit(cli.main(sys.argv[1:]))"""
        py, own = [sys.executable, "-I", "-X", "utf8"], str(self.main.root / "kit/gate")
        for name, start in (("ctrl-c", [*py, "-c", as_ctrl_c, own]), ("killed", self.kit())):
            with self.subTest(name):
                pids = self.root / f"{name}.pids"
                gate = subprocess.Popen([*start, "run", sha], cwd=lane.root, env={**os.environ, "PIDS": str(pids)},
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                self.addCleanup(gate.stdout.close)
                started = self.until(lambda: pids.exists() and pids.read_text().count("\n") == 2, 30)
                self.assertTrue(started, "the part did not start")
                running = [int(pid) for pid in pids.read_text().split()]
                if name == "killed":
                    pid = core.PID.search((self.main.root / f".work/ci/{sha[:8]}/gate.pid").read_text(encoding="utf-8"))
                    os.kill(int(pid[1]), signal.SIGTERM)  # on Windows no signal: it ends that process, at once
                else:
                    pids.with_name(pids.name + ".stop").touch()
                self.assertTrue(self.until(lambda: not any(core.alive(pid) for pid in running), 10), "still running")
                code = gate.wait(20)
                if name == "ctrl-c":
                    self.assertEqual(code, 3)
                    self.assertIn(f"GATE {sha[:8]} STOPPED", gate.stdout.read().decode())
                    self.assertFalse((self.main.root / f".work/ci/{sha[:8]}.json").exists())

    @staticmethod
    def until(true, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while not (got := true()) and time.monotonic() < end:
            time.sleep(0.1)
        return bool(got)


class Forward(Project):
    ECHO = ("import os, sys\nprint(sys.stdin.read(), '{whose}', os.path.basename(os.getcwd()), *sys.argv[1:])\n"
            "sys.exit(int(os.environ['CODE']))\n")

    def test_every_word_goes_to_the_projects_gate_and_its_exit_code_comes_back(self):
        self.main.commit("own gate", {".kit/kit.json": json.dumps({"gate": f"{PY} tools/gate.py"}),
                                      "tools/gate.py": self.ECHO.format(whose="mains")})
        lane = self.lane("lane", {"tools/gate.py": self.ECHO.format(whose="lanes"), ".kit/kit.json": '{"gate": ""}'})
        for code, words, said in ((0, ["run", "HEAD", "--queue"], "run HEAD --queue --attached"),
                                  (1, ["run", "HEAD", "--attached"], "run HEAD --attached"),
                                  (3, ["wait", "HEAD"], "wait HEAD"), (4, ["flow"], "flow"),
                                  (5, ["lock", "a", "b c"], "lock a b c"),
                                  (6, ["ship", "x", "--what", "two words"], "ship x --what two words")):
            with self.subTest(words):
                self.assertEqual(self.gate(lane.root, *words, CODE=str(code))[:2], (code, f"typed mains lane {said}\n"))

    def test_a_gate_that_cannot_be_known_or_started_is_never_the_cores(self):
        for name, text, want in (("broken", "{", "does not parse"), ("not a text", '{"gate": ["x"]}', "is not a text"),
                                 ("gone", '{"gate": "no-such-gate-here"}', "does not start")):
            with self.subTest(name):
                (self.main.root / ".kit/kit.json").write_text(text, encoding="utf-8")
                code, out, err = self.gate(self.main.root, "run", "HEAD")
                self.assertEqual((code, out), (2, ""))
                self.assertIn(want, err)


if __name__ == "__main__":
    unittest.main()
