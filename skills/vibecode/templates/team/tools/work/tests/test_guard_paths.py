"""guard-debt.py's and guards_owed.py's git path lists: in a project whose own folder has a space and an em dash, a
guard naming a tracked file with a space or an em dash in its path finds it (`git_exists`, `judge`). Without `-z`
git quotes a non-ASCII path (`"tools/a \\342\\200\\224 b.py"`), so the guard read as missing."""
import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, WORK / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


debt, owed = load("guard_debt", "guard-debt.py"), load("guards_owed", "guards_owed.py")
NAMES = ["tools/How it works/a note.py", "tools/a — b.py"]


class Paths(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.repo = tmp / "a project — x"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        for name in NAMES:
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text("x = 1\n", encoding="utf-8", newline="\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")

    def git(self, *a):
        subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c", "commit.gpgsign=false",
                        *a], cwd=self.repo, capture_output=True, check=True)

    def test_a_guard_finds_a_spaced_or_em_dash_file(self):
        exists = debt.git_exists(self.repo, {("file", n) for n in NAMES})
        for name in NAMES:
            with self.subTest(debt=name):
                self.assertEqual(exists("file", name), name)
            with self.subTest(owed=name):
                guard = owed.judge([owed.Guard("1", 1, name, [("file", name)])], self.repo)[0]
                self.assertEqual(guard.status, "unclear", guard.names)  # a file found, nothing else: not missing


if __name__ == "__main__":
    unittest.main()
