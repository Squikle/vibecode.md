"""integrate.py builds the merged docs' vault before it commits: a miss stops it with nothing committed; fixed in the
work tree, the same call resumes. `python3 -I -X utf8 -m unittest discover -s tools/work/tests` (needs git)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "integrate.py"
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
def gated(root: Path, sha: str) -> None:
    """The branch head's GREEN gate, as `tools/ci/gate.py run` writes it: integrate.py merges only a gated head."""
    ci = root / ".work" / "ci"
    ci.mkdir(parents=True, exist_ok=True)
    (ci / f"{sha[:8]}.json").write_text(json.dumps({"sha": sha, "verdict": "GREEN", "mode": "auto"}), encoding="utf-8")


TABLE = "# Decisions\n\n| # | Decision | Why | Where |\n|---|---|---|---|\n| 1 | a | b | c |\n"


@unittest.skipUnless((TOOL.parents[1] / "vault" / "vaultify.py").is_file(), "no tools/vault/ (deployed with --no-vault)")
class Vault(unittest.TestCase):
    def test_miss_stops_then_fix_resumes(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # git's objects are read-only on Windows
            root = Path(tmp)

            def git(*a):
                return subprocess.run(["git", "-C", tmp, *a], capture_output=True, text=True, env=ENV, check=True).stdout

            def integrate():
                return subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), "lane/x", "x1"], cwd=tmp,
                                      capture_output=True, text=True, encoding="utf-8", env=ENV)

            git("init", "-q", "-b", "main")
            (root / "docs" / "specs").mkdir(parents=True)
            dec = root / "docs" / "DECISIONS.md"
            dec.write_text(TABLE, encoding="utf-8")
            (root / ".gitignore").write_text(".work/\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "start")
            git("checkout", "-qb", "lane/x")
            (root / "docs" / "specs" / "x1.md").write_text("# x1\n", encoding="utf-8")
            dec.write_text(TABLE + "| NEW | d | e | f | stray |\n", encoding="utf-8")  # a cell too many
            notes = root / "docs" / "notes.md"
            notes.write_text("# Notes\n\n## A\n\none\n\n## a\n\ntwo\n", encoding="utf-8")  # one note name, twice
            git("add", "-A")
            git("commit", "-qm", "x1")
            git("checkout", "-q", "main")
            gated(root, git("rev-parse", "lane/x").strip())
            report = root / ".work" / "x1" / "report.md"
            report.parent.mkdir(parents=True)
            report.write_text("## x1\n\n| `x1` | built | ok |\n", encoding="utf-8")

            done = integrate()
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn("VAULT MISS: docs/DECISIONS.md:6: 5 cells, the header has 4", done.stderr)
            self.assertIn("VAULT MISS: REPEATED HEADING in docs/notes.md: '## a' a second time", done.stderr)
            self.assertIn("nothing committed", done.stderr)
            self.assertEqual(len(git("log", "--oneline").splitlines()), 1)

            dec.write_text(TABLE + "| NEW | d | e | f |\n", encoding="utf-8")
            notes.write_text("# Notes\n\n## A\n\none\n\n## B\n\ntwo\n", encoding="utf-8")
            git("add", "-A")
            done = integrate()
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("vault check: clean", done.stdout)
            self.assertIn("decision 2:", done.stdout)
            self.assertIn("Merge lane/x: x1.", git("log", "-1", "--format=%s"))

    def test_a_miss_main_holds_already_never_stops_a_merge(self):
        """a miss main's own docs make (every merge stopped until main was fixed) is named as main's and the
        merge goes on; a miss the merge brings still stops it, named alone."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)

            def git(*a):
                return subprocess.run(["git", "-C", tmp, *a], capture_output=True, text=True, env=ENV, check=True).stdout

            git("init", "-q", "-b", "main")
            (root / "docs" / "specs").mkdir(parents=True)
            (root / "docs" / "DECISIONS.md").write_text(TABLE.replace("| c |\n", "| c | stray |\n"), encoding="utf-8")
            (root / ".gitignore").write_text(".work/\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "start")
            for lane, batch, extra in (("lane/x", "x1", None), ("lane/y", "y1", "# Notes\n\n## A\n\none\n\n## a\n\ntwo\n")):
                git("checkout", "-q", "-b", lane, "main")
                (root / "docs" / "specs" / f"{batch}.md").write_text(f"# {batch}\n", encoding="utf-8")
                if extra:
                    (root / "docs" / "notes.md").write_text(extra, encoding="utf-8")
                git("add", "-A")
                git("commit", "-qm", batch)
                git("checkout", "-q", "main")
                gated(root, git("rev-parse", lane).strip())
                report = root / ".work" / batch / "report.md"
                report.parent.mkdir(parents=True)
                report.write_text(f"## {batch}\n\n| `{batch}` | built | ok |\n", encoding="utf-8")
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), lane, batch], cwd=tmp,
                                      capture_output=True, text=True, encoding="utf-8", env=ENV)
                with self.subTest(lane=lane):
                    said = done.stdout + done.stderr
                    self.assertIn("on main already, not this merge's: docs/DECISIONS.md:5: 5 cells, the header has 4", said)
                    self.assertNotIn("VAULT MISS: docs/DECISIONS.md", done.stderr)
                    if extra:
                        self.assertEqual(done.returncode, 1, said)
                        self.assertIn("VAULT MISS: REPEATED HEADING in docs/notes.md: '## a' a second time", done.stderr)
                    else:
                        self.assertEqual(done.returncode, 0, said)
                        self.assertIn("Merge lane/x: x1.", git("log", "-1", "--format=%s"))

    def test_no_handover_row_merges_only_with_no_row(self):
        """A batch with a BACKLOG row whose report has no HANDOVER row: `--no-row` merges it without one, and nothing
        else does."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)

            def git(*a):
                return subprocess.run(["git", "-C", tmp, *a], capture_output=True, text=True, env=ENV, check=True).stdout

            git("init", "-q", "-b", "main")
            (root / "docs" / "specs").mkdir(parents=True)
            (root / "docs" / "BACKLOG.md").write_text("# Backlog\n\n| # | Batch | Status | Spec |\n|---|---|---|---|\n| 1 | `x1` | ready | x |\n",
                                                      encoding="utf-8")
            (root / ".gitignore").write_text(".work/\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "start")
            git("checkout", "-qb", "lane/x")
            (root / "docs" / "specs" / "x1.md").write_text("# x1\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "x1")
            git("checkout", "-q", "main")
            gated(root, git("rev-parse", "lane/x").strip())
            report = root / ".work" / "x1" / "report.md"
            report.parent.mkdir(parents=True)
            report.write_text("## x1\n\nwhat it did\n", encoding="utf-8")
            for flags, rc in (((), 1), (("--no-row",), 0)):
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), "lane/x", "x1", *flags], cwd=tmp,
                                      capture_output=True, text=True, encoding="utf-8", env=ENV)
                self.assertEqual(done.returncode, rc, done.stdout + done.stderr)
                self.assertEqual("NO HANDOVER ROW" in done.stderr, rc == 1)
            self.assertIn("Merge lane/x: x1.", git("log", "-1", "--format=%s"))


if __name__ == "__main__":
    unittest.main()
