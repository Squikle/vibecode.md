"""vault_source's git logs (`log` passes `core.quotepath=off`): in a project whose own folder has a space and an em
dash, a doc with a space or an em dash in its path is one real path in a land's files (`lands`) and in when a spec
reached `docs/specs/done` (`history`'s `done`). A quoted path (`"docs/a \\342\\200\\224 b.md"`) ends in a quote."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vault_source  # noqa: E402

NAMES = ["docs/specs/done/How it works.md", "docs/specs/done/a — b.md"]


class Paths(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.repo = tmp / "a project — x"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        for name in NAMES:
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text("# A spec\n", encoding="utf-8", newline="\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "Merge specs: done")

    def git(self, *a):
        subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c", "commit.gpgsign=false",
                        *a], cwd=self.repo, capture_output=True, check=True)

    def test_a_spaced_or_em_dash_doc_is_one_path(self):
        merge, _ = vault_source.lands(self.repo, "main")
        files = [f for land in merge.values() for f in land["files"]]
        done = vault_source.history(self.repo, "main")["done"]
        for name in NAMES:
            with self.subTest(land=name):
                self.assertIn(name, files)
            with self.subTest(done=name):
                self.assertIn(Path(name).stem, done)


if __name__ == "__main__":
    unittest.main()
