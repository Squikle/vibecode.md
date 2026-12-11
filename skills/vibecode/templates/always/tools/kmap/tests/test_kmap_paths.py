"""kmap's git path lists (`run_git` passes `core.quotepath=off`): in a project whose own folder has a space and an em
dash, a code file with a space or an em dash in its path is one real file to the build (`Builder.files`) and to the cache
key (`state_key`: a change to it is a new key). A quoted path (`"docs/a \\342\\200\\224 b.md"`) is no file on disk."""
import importlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
kmap_build = importlib.import_module("kmap_build")
kmap_store = importlib.import_module("kmap_store")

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

    def test_a_spaced_or_em_dash_code_file_is_one_file(self):
        b = kmap_build.Builder(self.repo)
        b.build()
        key = kmap_store.state_key(self.repo)
        for name in NAMES:
            with self.subTest(build=name):
                self.assertIn(name, b.files)
            with self.subTest(state=name):
                (self.repo / name).write_text("x = 22\n", encoding="utf-8", newline="\n")
                self.assertNotEqual(kmap_store.state_key(self.repo), key)
                key = kmap_store.state_key(self.repo)


if __name__ == "__main__":
    unittest.main()
