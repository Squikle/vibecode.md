"""What asks about code and docs at once, in a real project: the code lies there, the plans and the records in the hidden folder. In the
kit's own source both are one folder, so only a deployed one tells the two apart."""
import json
import os
import re
import unittest
from unittest import mock

import common
from habits import shell
from project import Project


class Hidden(Project):
    def test_relate_knows_the_code_of_the_project_and_the_docs_of_the_hidden_folder(self):
        self.deployed()
        common.write(self.home / "docs/specs/more.md", "# More of it (`more`)\n\n## What must be true\nIt changes `app.py`.\n")
        lane = self.top.parent / "lane"
        self.git("worktree", "add", "-q", "--detach", lane)
        for name, where in ("a lane", lane), ("the project", self.top), ("the hidden folder", self.home):
            with self.subTest(name):
                self.assertIn(".vibecode/docs/specs/more.md", self.kit("relate", "app.py", cwd=where))
                self.assertIn("app.py", self.kit("relate", "more", cwd=where))
        sha = self.commit("More", {"app.py": "def app():\n    return 1  # x\n"})
        self.kit("relate", "learn", sha, "--batch", "more")  # as after a merge, from the hidden folder
        learned = json.loads((self.home / ".work/kit/relate-recall.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((learned["batch"], learned["sha"], learned.get("found"), learned.get("of")), ("more", sha[:8], 1, 1))

    def test_relate_says_that_it_measures_an_old_merge_against_the_docs_of_today(self):
        """The spec named no file at the merge, and does since: that is in the number, and nothing said so."""
        self.deployed()
        spec, note = self.home / "docs/specs/more.md", "The docs were read as they are today"
        common.write(spec, "# More of it (`more`)\n\n## What must be true\nIt changes a thing.\n")
        self.git("checkout", "-q", "-b", "more")
        sha = self.commit("x", {"app.py": "def app():\n    return 1  # x\n"})
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Merge more: x", "more")
        said = self.kit("relate", "check", "--last", "1")
        self.assertIn("more: the map named 0 of the 1", said)
        self.assertIn(note, said)
        common.write(spec, "# More of it (`more`)\n\n## What must be true\nIt changes `app.py`.\n")
        for words in ("check", "--last", "1"), ("export", self.top.parent / "notes", "--rev", sha), ("learn", "HEAD", "--batch", "more"):
            with self.subTest(words[0]):
                self.assertEqual(self.kit("relate", *words).count(note), 1)
        for words in ("check",), ("export", self.top.parent / "notes"), ("more",):
            with self.subTest("the map of today", words=words[0]):
                self.assertNotIn(note, self.kit("relate", *words))

    def test_find_searches_the_docs_of_the_project_and_of_the_hidden_folder(self):
        self.deployed()
        self.git("config", "user.name", "Test"), self.git("config", "user.email", "test@example.com")
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_DATE": "2026-01-02T10:00:00", "GIT_COMMITTER_DATE": "2026-01-02T10:00:00"}):
            self.commit("The page", {"README.md": "# Shop\n\nThe quokka export runs at night.\n", "docs/plan.md": "# Plan\n\nA quokka of the project.\n"})
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_DATE": "2026-01-03T10:00:00", "GIT_COMMITTER_DATE": "2026-01-03T10:00:00"}):
            self.commit("Its plan", {"docs/plan.md": "# Plan\n\nA quokka of the hidden folder.\n"}, cwd=self.home)
        said = self.kit("find", "quokka", "--in", "docs")
        for name, text in ("README.md:3", "The quokka export"), ("docs/plan.md:3", "A quokka of the project"), (".vibecode/docs/plan.md:3", "A quokka of the hidden folder"):
            with self.subTest(name):
                self.assertRegex(said, rf"(?m)[ (]{re.escape(name)}\b")
                self.assertIn(text, self.kit("find", "--show", name))
        for day, name in ("2026-01-02", "docs/plan.md"), ("2026-01-03", ".vibecode/docs/plan.md"):  # of its commit, in the repository that has it
            self.assertRegex(said, rf"(?m)^\d\. {day} .* {re.escape(name)}:3$")

    def test_plan_lookup_lesson_habits_and_tally_ask_the_repository_that_has_it(self):
        self.deployed()
        lane = self.top.parent / "lane"
        self.git("worktree", "add", "-q", "-b", "one", lane)
        self.commit("One", {"one.py": "one = 1\n"}, cwd=lane)
        self.git("merge", "-q", "--no-ff", "-m", "Merge one", "one")
        self.kit("plan", "add", "more", "More of it", "--spec")
        self.assertEqual(self.git("log", "-1", "--format=%s", cwd=self.home), "Backlog: add more")
        self.assertIn("More of it", self.kit("plan", "list", cwd=lane))
        self.assertIn(".vibecode/docs/specs/more.md: ", self.kit("section", "more", cwd=lane))
        self.kit("lesson", "add", "Never give back 2", "--act", "build", "--guard", "`test_app.py`", cwd=lane)
        self.assertIn("1 held by a check on main", self.kit("lesson", "owed", "--all"))
        self.assertIn("1 merges measured", self.kit("tally", "eta", "more"))
        for at in self.top, self.home, self.home / "jobs/a":  # this process stands in the project
            self.assertEqual(shell.inside(at / "docs/a.md"), "docs/a.md")
        self.assertEqual(self.git("status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
