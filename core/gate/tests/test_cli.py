"""`kit gate` as it is called, in a scratch project with the gate in it: whose `ci.json` counts, and the forward."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_gate import Repo, core

GATE = Path(__file__).resolve().parents[1]
PY = f'"{sys.executable}"'


def ci(script: str, **more) -> str:
    return json.dumps({"parts": [{"name": "unit", "cmd": f"{PY} {script}", "paths": ["*"], "junit": "out.xml"}],
                       "cpu_max": 101, "cache": False, **more})


def suite(red: bool) -> str:
    """A test command that writes its report: one test, `t::a`."""
    body = '<failure message="broken"/>' if red else ""
    return (f"open('out.xml', 'w').write('<testsuite><testcase classname=\"t\" name=\"a\">{body}</testcase></testsuite>')\n"
            f"raise SystemExit({int(red)})\n")


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.main = Repo(self.root / "main")
        shutil.copytree(GATE, self.main.root / "kit", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        self.main.commit("start", {".gitignore": "kit/\n.work/\n", "t.py": suite(False), ".kit/ci.json": ci("t.py")})

    def lane(self, name: str, files: dict) -> Repo:
        tree = self.root / name
        self.main.git("worktree", "add", "-q", "-b", name, str(tree), "main")
        lane = Repo.__new__(Repo)
        lane.root = tree
        for path in [f for f, text in files.items() if text is None]:
            lane.git("rm", "-q", path)
        lane.commit(name, {f: text for f, text in files.items() if text is not None})
        return lane

    def gate(self, cwd: Path, *words) -> tuple[int, str, str]:
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.main.root / "kit" / "cli.py"), *words],
                              cwd=cwd, capture_output=True, input="typed", text=True, encoding="utf-8", timeout=120)
        return done.returncode, done.stdout, done.stderr


class WhoseCi(Project):
    def test_a_lanes_commands_are_its_own_its_excuses_are_mains(self):
        listed = json.dumps({"reds": [{"part": "unit", "test": "t::a", "kind": "red", "machines": ["any"], "why": "x",
                                       "source": "x"}]})
        for name, files, code, out, err in (
                ("renamed", {"t.py": None, "new.py": suite(False), ".kit/ci.json": ci("new.py")}, 0, " GREEN ", ""),
                ("its-own-red-listed", {"t.py": suite(True), ".kit/known-reds.json": listed}, 1, " NEW-RED ", ""),
                ("no-ci-json", {".kit/ci.json": None}, 0, " GREEN ", "no .kit/ci.json: main's is used"),
                ("broken", {".kit/ci.json": "{"}, 6, " PRECHECK - .kit/ci.json: ", ""),
                ("no-parts", {".kit/ci.json": "{}"}, 6, " PRECHECK - .kit/ci.json: ", "")):
            with self.subTest(name):
                lane = self.lane(name, files)
                got = self.gate(lane.root, "run", "HEAD")
                self.assertEqual(got[0], code, got)
                self.assertIn(out, got[1])
                self.assertIn(err, got[2])
                sha = lane.git("rev-parse", "HEAD")
                self.assertEqual((self.main.root / f".work/ci/{sha[:8]}.json").exists(), code != 6)
        with self.subTest("the same red listed in main's checkout"):
            (self.main.root / ".kit/known-reds.json").write_text(listed, encoding="utf-8")
            code, out, _ = self.gate(self.root / "its-own-red-listed", "run", "HEAD")
            self.assertEqual((code, " KNOWN-RED " in out), (0, True), out)

    def test_which_keys_a_commit_sets(self):
        """A key's value in main, in the commit and on this machine (None: not there), and the one that counts."""
        own = self.root / "machine.json"
        config = {**core.DEFAULTS, "main": str(self.main.root)}
        for key, mains, commits, machines, want in (
                ("gate_slots", 2, 9, None, 2), ("ship", {"deploy": "a"}, {"deploy": "b"}, None, {"deploy": "a"}),
                ("stop_reds", 5, 7, None, 7), ("stop_reds", 5, 7, 3, 3),
                ("precheck", "a", None, None, core.DEFAULTS["precheck"]), ("setup", "a", None, None, None),
                ("docker", {"service": "a"}, {"service": "b"}, {"x": 1}, {"service": "b", "x": 1})):
            with self.subTest(key=key, commits=commits, machines=machines):
                its = {"parts": [], **({key: commits} if commits else {})}
                sha = self.main.commit(key, {".kit/ci.json": json.dumps(its)})
                own.write_text(json.dumps({key: machines} if machines else {}), encoding="utf-8")
                self.assertEqual(core.of_commit({**config, key: mains}, sha, str(own)).get(key), want)

    def test_the_result_holds_where_its_diff_starts(self):
        """`since`, a sha, also when `base` is a word that moves."""
        start = self.main.git("rev-parse", "main")
        lane = self.lane("lane", {"a.txt": "x"})
        self.gate(lane.root, "run", "HEAD")
        sha = lane.git("rev-parse", "HEAD")
        result = json.loads((self.main.root / f".work/ci/{sha[:8]}.json").read_text(encoding="utf-8"))
        self.assertEqual((result["base"], result["since"]), ("main", start))


class Forward(Project):
    ECHO = "import os, sys\nprint(sys.stdin.read(), '{whose}', os.path.basename(os.getcwd()), *sys.argv[1:])\n"

    def forwarded(self, gate, **files) -> Repo:
        self.main.commit("own gate", {".kit/kit.json": json.dumps({"gate": gate}),
                                      "tools/gate.py": self.ECHO.format(whose="mains")})
        return self.lane("lane", {"tools/gate.py": self.ECHO.format(whose="lanes"),
                                  ".kit/kit.json": json.dumps({"gate": ""})})

    def test_every_word_goes_to_the_projects_gate(self):
        lane = self.forwarded(f"{PY} tools/gate.py")
        for words, said in ((["run", "HEAD", "--queue"], "run HEAD --queue --attached"),
                            (["run", "HEAD", "--attached"], "run HEAD --attached"),
                            (["wait", "HEAD"], "wait HEAD"), (["flow"], "flow"), (["lock", "a", "b c"], "lock a b c"),
                            (["ship", "x", "--what", "two words"], "ship x --what two words")):
            with self.subTest(words):
                self.assertEqual(self.gate(lane.root, *words)[:2], (0, f"typed mains lane {said}\n"))

    def test_its_exit_code_is_unchanged(self):
        self.forwarded(f"{PY} -c \"import sys;sys.exit(int(sys.argv[2]))\"")
        for code in (0, 1, 3, 4, 5, 6):
            with self.subTest(code):
                self.assertEqual(self.gate(self.main.root, "wait", str(code))[0], code)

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
