"""Git path lists read with `-z`, one path per NUL (ship-split-paths): in a project whose own folder has a space and an
em dash, a path with a space or an em dash is one whole path to the gate's plan (`gate_core.changed_files`), its
tracked files (`gate_history.tracked`), `spawn_check.problems` and `reads.top_folders`. `.split()` cut it into words,
and without `-z` git quotes a non-ASCII path (`"a \\342\\200\\224 b.md"`)."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WORK.parent / "ci"), str(WORK)]
import gate_core  # noqa: E402
import gate_history  # noqa: E402
import reads  # noqa: E402
import spawn_check  # noqa: E402

WHOLE = ["My notes — x/c.md", "tools/work/How it works/a note.md", "tools/work/a — b.md"]  # git's order


class SpacedPaths(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.tree = tmp / "a project — x"
        self.tree.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        self.a = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "-b", "lane")
        for name in WHOLE:
            (self.tree / name).parent.mkdir(parents=True, exist_ok=True)
            (self.tree / name).write_text(name, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "spaced")
        self.b = self.git("rev-parse", "HEAD")

    def git(self, *a):
        return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c",
                               "commit.gpgsign=false", *a], cwd=self.tree, capture_output=True, text=True,
                              encoding="utf-8", check=True).stdout.strip()

    def test_each_git_path_list_reads_a_spaced_and_an_em_dash_path_whole(self):
        kit = [f"{self.tree}'s coordinator kit differs from {spawn_check.MAIN} in 2 files (first: {WHOLE[1]})"]
        for name, read, want in [
            ("gate plan", lambda: gate_core.changed_files(self.b, self.a, cwd=self.tree), WHOLE),
            ("tracked", lambda: gate_history.tracked(self.b, self.tree), WHOLE),
            ("spawn check", lambda: spawn_check.problems(self.tree, None), kit),
            ("top folders", lambda: reads.top_folders(self.tree), frozenset({"My notes — x", "tools"})),
        ]:
            with self.subTest(name):
                self.assertEqual(read(), want)


if __name__ == "__main__":
    unittest.main()
