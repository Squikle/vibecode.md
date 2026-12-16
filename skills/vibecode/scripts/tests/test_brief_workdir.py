"""brief-workdir: each brief of a role that runs shell calls names their workdir beside absolute writes. A relative
path or a call with no workdir resolves to the agent's start folder, not the session's worktree."""
import re
import unittest
from pathlib import Path

T = Path(__file__).resolve().parents[2] / "templates"
BRIEFS = ("team/docs/workflow/lane-mistakes.md", "team/docs/workflow/integrator-brief.md")


class Briefs(unittest.TestCase):
    def test_each_brief_names_the_workdir_and_absolute_writes(self):
        for rel in BRIEFS:
            with self.subTest(rel):
                text = (T / rel).read_text(encoding="utf-8")
                line = next((ln for ln in text.splitlines() if re.search(r"\bworkdir\b", ln)), "")
                self.assertIn("shell call", line, f"{rel}: no line names the shell call's workdir")
                self.assertIn("absolute path", line, f"{rel}: the workdir line names no absolute write")


if __name__ == "__main__":
    unittest.main()
