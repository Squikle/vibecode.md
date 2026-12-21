"""`gate.py mutate` (`gate_mutate.py`): the project's mutation tool on the diff's files, off by default and
never part of a gate's verdict: `python3 -I -X utf8 -m unittest discover -s tools/ci/tests`."""
import no_ssh  # noqa: F401  (no test reaches another machine)
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("gate", Path(__file__).resolve().parents[1] / "gate.py")
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)
mutate = sys.modules["gate_mutate"]

GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
SAY = "import sys; open('said.txt', 'w').write(' '.join(sys.argv[1:])); sys.exit(int(sys.argv[1] == 'src/bad.py'))"


class Mutate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        git = lambda *a: subprocess.run(["git", "-C", str(self.root), *GIT_ID, *a], capture_output=True, text=True,
                                        check=True).stdout.strip()
        git("init", "-q", "-b", "main")
        for name in ("src/a.py", "src/bad.py", "docs/x.md", "say.py"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(SAY if name == "say.py" else "x\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        self.base = git("rev-parse", "HEAD")
        git("switch", "-q", "-c", "lane")
        (self.root / "src" / "a.py").write_text("y\n", encoding="utf-8")
        (self.root / "docs" / "x.md").write_text("y\n", encoding="utf-8")
        git("commit", "-qam", "lane")
        self.sha = git("rev-parse", "HEAD")
        self.git = git
        here = os.getcwd()
        os.chdir(self.root)  # the caller's tree: where `gate.py mutate` runs
        self.addCleanup(os.chdir, here)

    def run_it(self, spec: dict | None, sha: str | None = None) -> tuple[str, int]:
        config = {"main": str(self.root), **({"mutate": spec} if spec is not None else {})}
        return mutate.mutate(config, sha or self.sha, self.base, self.root)

    def test_off_by_default(self):
        for spec in (None, {"cmd": ""}, {"cmd": "  ", "paths": ["src/*"]}):
            with self.subTest(spec=spec):
                self.assertEqual(self.run_it(spec), (mutate.OFF, 0))
                self.assertFalse((self.root / "said.txt").exists())

    def test_it_runs_on_the_diffs_files_that_match_and_logs_them(self):
        cmd = f'"{sys.executable}" -I say.py {{files}}'
        line, code = self.run_it({"cmd": cmd, "paths": ["src/*.py"], "timeout": 1})
        self.assertEqual(code, 0, line)
        self.assertEqual((self.root / "said.txt").read_text(encoding="utf-8"), "src/a.py")  # not docs/x.md
        log = self.root / ".work" / "ci" / f"{self.sha[:8]}.mutate.log"
        self.assertTrue(line.startswith(f"MUTATE {self.sha[:8]} exit 0 on 1 file(s)") and str(log) in line, line)
        self.assertIn("never part of the gate's verdict", line)
        self.assertFalse((self.root / ".work" / "ci" / f"{self.sha[:8]}.json").exists())  # no gate result written

    def test_a_failed_run_says_its_exit_and_no_file_is_nothing_to_run(self):
        (self.root / "src" / "bad.py").write_text("z\n", encoding="utf-8")
        self.git("commit", "-qam", "bad")
        sha = self.git("rev-parse", "HEAD")
        cmd = f'"{sys.executable}" -I say.py {{files}}'
        line, code = self.run_it({"cmd": cmd, "paths": ["src/bad.py"], "timeout": 1}, sha)
        self.assertEqual(code, 1, line)
        self.assertTrue(line.startswith(f"MUTATE {sha[:8]} exit 1 on 1 file(s)"), line)
        line, code = self.run_it({"cmd": cmd, "paths": ["lib/*"], "timeout": 1}, sha)
        self.assertEqual((code, line), (0, f"MUTATE {sha[:8]} nothing to run: no file of the diff matches `mutate.paths`"))

    def test_another_commit_than_the_trees_is_refused(self):
        line, code = self.run_it({"cmd": "x {files}", "paths": ["*"]}, self.base)
        self.assertEqual(code, 2)
        self.assertIn(f"is at {self.sha[:8]}, not {self.base[:8]}", line)

    def test_the_gate_parser_takes_the_verb(self):
        a = gate.parser().parse_args(["mutate", "HEAD", "--base", "main"])
        self.assertEqual((a.cmd, a.sha, a.base), ("mutate", "HEAD", "main"))


if __name__ == "__main__":
    unittest.main()
