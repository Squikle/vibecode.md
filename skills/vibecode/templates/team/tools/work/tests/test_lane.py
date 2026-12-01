"""lane.py on a scratch repository: `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LANE_PY = Path(__file__).resolve().parents[1] / "lane.py"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


class Lane(unittest.TestCase):
    def repo(self, where: str) -> Path:
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        root = Path(tmp).resolve() / where / "proj"  # git prints real paths: macOS' /var is /private/var
        (root / "tools" / "work").mkdir(parents=True)
        shutil.copy(LANE_PY, root / "tools" / "work" / "lane.py")
        (root / "deps" / "node_modules").mkdir(parents=True)
        (root / "deps" / "node_modules" / "pkg.txt").write_text("shared", encoding="utf-8")
        (root / ".gitignore").write_text("deps/\n", encoding="utf-8")
        env = {**os.environ, **GIT_ENV}
        for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "start"]):
            subprocess.run(["git", "-c", "core.autocrlf=false", "-C", str(root), *cmd], check=True, env=env)
        return root

    def lane(self, root: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(root / "tools" / "work" / "lane.py"), *args], cwd=root,
                              capture_output=True, text=True, env={**os.environ, **GIT_ENV}, timeout=60)

    def test_a_lane_is_made_linked_and_removed_without_touching_the_shared_folder(self):
        for where in ("plain", "with space"):
            with self.subTest(where=where):
                root = self.repo(where)
                done = self.lane(root, "new", "l1", "b1", "--from", "HEAD", "--link", "deps/node_modules")
                self.assertEqual(done.returncode, 0, done.stderr)
                wt = root.parent / "proj-wt" / "l1"
                self.assertIn(f"lane l1 at {wt} on b1 (from HEAD)", done.stdout)
                self.assertEqual((wt / "deps" / "node_modules" / "pkg.txt").read_text(encoding="utf-8"), "shared")
                done = self.lane(root, "remove", "l1", "--link", "deps/node_modules")
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertFalse(wt.exists())
                self.assertEqual((root / "deps" / "node_modules" / "pkg.txt").read_text(encoding="utf-8"), "shared")

    def test_a_real_folder_in_a_links_place_stops_the_removal(self):
        root = self.repo("real")
        self.assertEqual(self.lane(root, "new", "l2", "b2", "--from", "HEAD").returncode, 0)
        wt = root.parent / "proj-wt" / "l2"
        (wt / "deps" / "node_modules").mkdir(parents=True)
        (wt / "deps" / "node_modules" / "own.txt").write_text("mine", encoding="utf-8")
        done = self.lane(root, "remove", "l2", "--link", "deps/node_modules")
        self.assertEqual(done.returncode, 1)
        self.assertIn("not a link", done.stderr)
        self.assertEqual((wt / "deps" / "node_modules" / "own.txt").read_text(encoding="utf-8"), "mine")

    def test_a_missing_shared_folder_is_said_and_skipped(self):
        root = self.repo("nolink")
        done = self.lane(root, "new", "l3", "b3", "--from", "HEAD", "--link", "web/node_modules")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("no ", done.stderr)
        self.assertFalse((root.parent / "proj-wt" / "l3" / "web").exists())


if __name__ == "__main__":
    unittest.main()
