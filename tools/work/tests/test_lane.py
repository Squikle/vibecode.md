"""lane.py on a scratch repository: `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import kit_tree

LANE_PY = kit_tree.WORK / "lane.py"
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

    def test_a_wrong_link_makes_no_lane_and_says_which(self):
        """(--link, what is there): a missing folder, a file; a right --link beside it changes nothing: no tree, no
        branch (a tree made without its dependency folder ran no test, unseen)."""
        for n, (rel, make) in enumerate((("web/node_modules", None), ("deps/a-file", "file"))):
            with self.subTest(link=rel):
                root = self.repo(f"nolink{n}")
                if make:
                    (root / rel).write_text("x", encoding="utf-8")
                done = self.lane(root, "new", "l3", "b3", "--from", "HEAD", "--link", rel, "--link", "deps/node_modules")
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertEqual(done.stderr.splitlines(), [f"lane.py: no {root / rel} to link, so no lane made: install"
                                                            " it in the main tree, or pass a dependency folder that"
                                                            " exists there"])
                self.assertFalse((root.parent / "proj-wt" / "l3").exists())
                branches = subprocess.run(["git", "-C", str(root), "branch", "--list", "b3"], capture_output=True,
                                          text=True).stdout
                self.assertEqual(branches, "")


if __name__ == "__main__":
    unittest.main()
