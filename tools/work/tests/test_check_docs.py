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

    def test_a_placeholder_left_in_a_deployed_doc_is_red(self):  # kit trial existing-2-b 12: the owner's hole stayed
        H = "{" + "{"  # split: a deploy fills a whole placeholder in this file too
        for rel, extra, rc in (("AGENTS.md", H + "OWNER}} owns the project.\n", 1), ("docs/VISION.md", H + "IDEA}}\n", 1),
                               ("docs/workflow/lane.md", "Model: " + H + "M_EXEC}}\n", 1),
                               ("docs/specs/a.md", H + "OWNER}}\n", 0),  # a spec is the project's own text
                               ("docs/VISION.md", "A template prints {{ name }}.\n", 0)):
            with self.subTest(rel=rel, extra=extra):
                p = self.tree / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                keep = p.read_text(encoding="utf-8") if p.is_file() else ""
                p.write_text(keep + extra, encoding="utf-8")
                got, out = self.check()
                self.assertEqual(got, rc, out)
                self.assertEqual(f"{rel}:" in out and "placeholder" in out, rc == 1, out)
                p.write_text(keep, encoding="utf-8")

    def test_the_tour_pointer_in_start_reads_stays_under_160_bytes(self):
        role = self.tree / "docs/workflow/role.md"
        start = "**Start reads** (at most 60 KB): `AGENTS.md`, `docs/workflow/role.md`.\n"
        pointer = "**Tour:** `.work/first-run.md` exists: run `python3 -I tools/work/tour.py` now, never read the note; end your reply with what it prints.\n"
        for case, text, rc in (("one pointer", start + pointer, 0), ("two", start + pointer * 2, 1)):
            with self.subTest(case=case):
                role.write_text(text, encoding="utf-8")
                got, out = self.check()
                self.assertEqual(got, rc, out)
                self.assertEqual("naming tour.py" in out, rc == 1, out)

    def test_a_files_own_budget_warns_and_is_red_only_past_a_quarter_over(self):
        head = "## 2. Sessions\n\n## 3. Work\n"
        for case, kb, rc in (("under", 10, 0), ("over", 12, 0), ("past a quarter", 14, 1)):
            with self.subTest(case=case):
                (self.tree / "AGENTS.md").write_text(head + "x" * (kb * 1024 - len(head)), encoding="utf-8")
                got, out = self.check()  # AGENTS.md's budget: 11 KB
                self.assertEqual(got, rc, out)
                self.assertEqual("AGENTS.md: 12.0 KB > 11 KB (warn" in out, case == "over", out)
                self.assertEqual("AGENTS.md: 14.0 KB > 13.8 KB" in out, rc == 1, out)

    def test_a_missing_role_file_or_start_read_is_a_red_line(self):
        (self.tree / "AGENTS.md").write_text("## 2. Sessions\n\n| **Role** | `docs/workflow/role.md` |\n\n## 3. Work\n",
                                             encoding="utf-8")
        start = "**Start reads** (at most 60 KB): `AGENTS.md`, `docs/workflow/role.md`, `docs/VISION.md`.\n"
        for case, role, vision, gone in (("both there", start, True, None), ("role file", None, True, "docs/workflow/role.md"),
                                         ("a start read", start, False, "docs/VISION.md")):
            with self.subTest(case=case):
                for rel, text in (("docs/workflow/role.md", role), ("docs/VISION.md", "# Vision\n" if vision else None)):
                    p = self.tree / rel
                    p.unlink(missing_ok=True)
                    if text:
                        p.write_text(text, encoding="utf-8")
                rc, out = self.check()
                self.assertEqual(rc, 1 if gone else 0, out)
                self.assertNotIn("Traceback", out)
                if gone:
                    self.assertIn(gone, out)


class HelperLine(unittest.TestCase):
    """Each planning role that reads code or logs points at the helper's rule, so a big read goes to the cheap model."""

    def test_each_reading_role_names_the_helper_rule(self):
        docs = Path(__file__).resolve().parents[3] / "docs" / "workflow"
        for name in ("architect", "librarian", "plan-review", "pregroomer", "designer", "product"):
            with self.subTest(name=name):
                self.assertIn("`helper` by its rule (`tools/work/helper.md`)",
                              (docs / f"{name}.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
