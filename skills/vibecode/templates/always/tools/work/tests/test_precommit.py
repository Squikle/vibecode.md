"""`tools/work/precommit.py` on a scratch repository with a stand-in docs check: the installed `pre-commit` refuses a red
docs commit on `main`, passes a green one, and is a no-op off `main` or with no docs file staged; a foreign hook is
chained and `remove` puts it back; a missing check refuses the install with the fix."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2]
CHECK = ("import sys\nfrom pathlib import Path\n"
         "sys.exit('RED in docs/a.md' if 'RED' in (Path(__file__).parents[2] / 'docs/a.md').read_text() else 0)\n")
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
           GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "core.autocrlf=false", *args], capture_output=True, text=True,
                          env=ENV)


class Precommit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.repo = self.dir / "r"
        (self.repo / "tools" / "work").mkdir(parents=True)  # alone: a tree with no tools/vault (VAULT off) has it too
        shutil.copy(TOOLS / "work" / "precommit.py", self.repo / "tools" / "work" / "precommit.py")
        for rel, text in {"tools/work/check-docs.py": CHECK, "docs/a.md": "ok\n", "notes.md": "ok\n",
                          "code.py": "x = 1\n"}.items():
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / rel).write_text(text, encoding="utf-8")
        for args in (("init", "-q", "-b", "main"), ("add", "-A"), ("commit", "-qm", "base")):
            self.assertEqual(git(self.repo, *args).returncode, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def tool(self, *args):
        return subprocess.run([sys.executable, "-I", str(self.repo / "tools" / "work" / "precommit.py"), *args,
                               "--repo", str(self.repo)], capture_output=True, text=True, env=ENV)

    def commit(self, where, path, text):
        (where / path).write_text(text, encoding="utf-8")
        git(where, "add", path)
        return git(where, "commit", "-qm", f"edit {path}")

    def test_the_hook_checks_a_docs_commit_on_main_alone(self):
        for branch, path, text, refused, said in (
                ("main", "docs/a.md", "RED\n", True, "commit refused"),
                ("main", "docs/a.md", "green\n", False, "docs check: green"),
                ("main", "notes.md", "RED in docs? no\n", False, "docs check: green"),  # any .md runs it
                ("main", "code.py", "x = 2\n", False, None),  # no docs file staged: no check, a red doc on disk too
                ("lane", "docs/a.md", "RED\n", False, None),  # another worktree's branch: a no-op
                ("main wt", "docs/a.md", "RED\n", True, "commit refused")):  # main in a linked worktree
            with self.subTest(f"{branch} {path} {text.strip()}"):
                self.tearDown()  # each case on a fresh repository
                self.setUp()
                self.assertEqual(self.tool("install", "--python", sys.executable).returncode, 0)
                where = self.repo
                if branch != "main":
                    where = self.dir / "wt"
                    if branch == "lane":
                        self.assertEqual(git(self.repo, "worktree", "add", "-q", "-b", "lane", str(where)).returncode, 0)
                    else:
                        git(self.repo, "checkout", "-q", "-b", "explorer")
                        self.assertEqual(git(self.repo, "worktree", "add", "-q", str(where), "main").returncode, 0)
                if path == "code.py":
                    (self.repo / "docs" / "a.md").write_text("RED\n", encoding="utf-8")
                done = self.commit(where, path, text)
                self.assertEqual(done.returncode != 0, refused, done.stderr)
                self.assertEqual("docs check" in done.stderr, said is not None, done.stderr)
                self.assertIn(said or "", done.stderr)

    def test_staged_conflict_markers_are_refused_on_every_branch(self):
        """merge-marker-guard: a resolve that left a marker refused before any check, a lane's commit too."""
        self.assertEqual(self.tool("install", "--python", sys.executable).returncode, 0)
        for branch, text, refused in (("main", "<<<<<<< a\nx = 2\n=======\nx = 3\n>>>>>>> b\n", True),
                                      ("lane", "<<<<<<< a\nx = 2\n=======\nx = 3\n>>>>>>> b\n", True),
                                      ("lane", "x = 4\n", False)):
            with self.subTest(f"{branch} refused={refused}"):
                git(self.repo, "checkout", "-q", "-B", branch)
                done = self.commit(self.repo, "code.py", text)
                self.assertEqual(done.returncode != 0, refused, done.stderr)
                self.assertEqual("merge-marker-guard" in done.stderr, refused, done.stderr)
                git(self.repo, "reset", "-q", "--hard")

    def test_a_foreign_hook_runs_first_and_remove_puts_it_back(self):
        hooks = self.repo / ".git" / "hooks"
        hooks.mkdir(exist_ok=True)
        foreign = b"#!/bin/sh\necho foreign >&2\nexit 1\n"
        (hooks / "pre-commit").write_bytes(foreign)
        (hooks / "pre-commit").chmod(0o755)
        self.assertEqual(self.tool("install", "--python", sys.executable).returncode, 0)
        self.assertEqual((hooks / "pre-commit.docs-chained").read_bytes(), foreign)
        done = self.commit(self.repo, "docs/a.md", "green\n")
        self.assertTrue(done.returncode != 0 and "foreign" in done.stderr and "docs check" not in done.stderr)
        self.assertIn("pre-commit: ours, chained to pre-commit.docs-chained", self.tool("print").stdout)
        self.assertEqual(self.tool("remove").returncode, 0)
        self.assertEqual((hooks / "pre-commit").read_bytes(), foreign)
        self.assertFalse((hooks / "pre-commit.docs-chained").exists())

    def test_a_missing_check_refuses_the_install_with_the_fix_and_is_named_by_the_hook(self):
        self.assertEqual(self.tool("install", "--python", sys.executable).returncode, 0)
        (self.repo / "tools" / "work" / "check-docs.py").unlink()
        git(self.repo, "commit", "-qam", "no check")
        hooks = self.repo / ".git" / "hooks"
        (hooks / "pre-commit").unlink()
        done = self.tool("install", "--python", sys.executable)
        self.assertEqual(done.returncode, 1)
        self.assertIn("refused: no tools/work/check-docs.py in this tree: set CHECKS in tools/work/precommit.py",
                      done.stdout)
        self.assertFalse((hooks / "pre-commit").exists())
        self.assertEqual(self.tool("print").returncode, 1)
        self.assertEqual(self.tool("remove").returncode, 0)  # nothing installed: nothing changed
        (self.repo / "docs" / "a.md").write_text("RED\n", encoding="utf-8")
        git(self.repo, "add", "docs/a.md")
        hook = self.tool("run")  # a hook installed before the check went: it names the gap, never blocks
        self.assertEqual(hook.returncode, 0)
        self.assertIn("docs check: no tools/work/check-docs.py, not judged: set CHECKS", hook.stderr)


if __name__ == "__main__":
    unittest.main()
