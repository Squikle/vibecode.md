"""check-docs.py on a scratch tree: the lint for another project's stories in what a session reads."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "check-docs.py"


class SourceProjectStories(unittest.TestCase):
    def setUp(self):
        self.tree = Path(tempfile.mkdtemp())
        (self.tree / "tools" / "work").mkdir(parents=True)
        shutil.copyfile(TOOL, self.tree / "tools" / "work" / "check-docs.py")
        (self.tree / "AGENTS.md").write_text("## 2. Sessions\n\n## 3. Work\n", encoding="utf-8")
        for rel in ("docs/workflow/lane.md", ".opencode/agents/builder.md", "tools/work/helper.md"):
            (self.tree / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.tree / rel).write_text("Read each brief once, in one call.\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tree, ignore_errors=True)

    def check(self):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.tree / "tools/work/check-docs.py")],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        return done.returncode, done.stdout + done.stderr

    def test_a_story_in_a_read_doc_is_red(self):
        self.assertEqual(self.check()[0], 0)
        for rel in ("docs/workflow/lane.md", ".opencode/agents/builder.md", "tools/work/helper.md"):
            with self.subTest(rel=rel):
                p = self.tree / rel
                keep = p.read_text(encoding="utf-8")
                p.write_text(keep + "In the Source Project it broke twice.\n", encoding="utf-8")
                rc, out = self.check()
                self.assertEqual(rc, 1, out)
                self.assertIn(rel, out)
                p.write_text(keep, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
