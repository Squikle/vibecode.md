"""A changed file in the main folder that nobody commits: told after 10 minutes, again every two hours, and at once after it changed."""
import contextlib
import json
import os
import shutil
import sqlite3
from unittest import mock

import common
from engine import fake
from watch import tree
from seen import Seen


class Tree(Seen):
    GIT = True

    def setUp(self):
        super().setUp()
        common.run(["git", "clean", "-fdxq"], 60, cwd=self.checkout)
        common.git("checkout", "-q", ".", cwd=self.checkout)
        with open(self.checkout / ".git", encoding="utf-8") as at:  # `.kit/` is this test's own setting
            self.git = self.checkout / at.read().split("gitdir:")[1].strip()
        common.write(self.git / "../../info/exclude", ".kit/\n.work/\n")
        self.settings({})

    def test_a_file_that_nobody_commits(self):
        self.put_old("notes.md", "one", 0)
        self.runs("once after 10 minutes", ((0, None), (9, None), (11, "notes.md was changed in the main folder"), (16, None), (300, "still: notes.md was changed")))
        self.put_old("notes.md", "two", 301)
        self.runs("saved again, soon after it was told", ((302, None), (312, None), (370, None)))
        self.assertIn(self.iso(301)[11:16], "".join(x["what"] for x in self.page().values()))
        self.runs("again only after it changed, six hours after it was told", ((372, "notes.md was changed"), (377, None), (800, "still: notes.md was changed")))
        for minute in range(810, 1000, 20):
            self.put_old("notes.md", f"{minute}", minute)
            self.runs("saved all the time: once in two hours", ((minute + 1, None), (minute + 15, {810: "] notes.md was changed", 930: "still: notes.md was changed"}.get(minute))))
        self.put_old("more.md", "x", 1005)
        self.assertEqual(["more.md" in x for x in self.at(1016)], [True])  # and not the first one with it
        (self.checkout / "notes.md").unlink()
        (self.checkout / "m1.txt").unlink()
        self.runs("a deleted one", ((1017, None), (1028, "m1.txt was deleted"), (1033, None)))

    def test_the_hidden_folder_too(self):
        """The docs lie there, in a repository of their own. Each of the two is looked at by itself."""
        self.put_old("notes.md", "one", 0)
        self.runs("no hidden folder: one line", ((11, "notes.md was changed in the main folder"), (16, None)))
        self.assertEqual(len(self.page()), 1)
        hidden = self.tree.parent / "hidden"
        self.addCleanup(shutil.rmtree, hidden, True)
        common.run(["git", "init", "-q", "-b", "main", hidden], 60)
        common.write(hidden / ".git/info/exclude", ".kit/\n")
        shutil.copytree(self.checkout / ".kit", hidden / ".kit")
        self.stub(common, "home", lambda: hidden)
        common.write(hidden / "notes.md", "one")
        os.utime(hidden / "notes.md", (self.zero + 60 * 20,) * 2)
        self.runs("the same name there is another file", ((29, None), (31, f"[{common.HIDDEN[1:]}-changed-"), (36, None)))
        self.assertEqual(sorted(x["what"].split(" at ")[0] for x in self.page().values()),
                         [f"notes.md was changed in the folder {common.HIDDEN}", "notes.md was changed in the main folder"])
        self.assertEqual([" still: " in x for x in self.at(132)], [True] * 2)
        with self.there(hidden / ".git/index.lock"):
            self.put_old("more.md", "x", 140)
            self.runs("git is at work in the one: the other is looked at", ((151, "more.md was changed in the main folder"),))
            self.assertEqual(len(self.page()), 3)
        (hidden / "notes.md").unlink()
        self.runs("committed there", ((156, None),))
        self.assertEqual(len(self.page()), 2)

    def test_who_is_at_work_there(self):
        self.put_old("docs/a.md", "x", 0)
        job = {**self.job("a", "building"), "tree": str(self.checkout), "touch": ["docs/"]}
        merge_head = self.git / "MERGE_HEAD"
        for name, jobs, around, want in (
                ("a merge or a commit of docs", [], common.lock("merge"), None), ("the plan's own", [], common.lock("plan"), None),
                ("a merge by hand", [], self.there(merge_head), None), ("a commit by hand", [], self.there(self.git / "index.lock"), None),
                ("a job that works in the main folder", [job], contextlib.nullcontext(), None),
                ("a job on other files", [{**job, "touch": ["src/"]}], contextlib.nullcontext(), "docs/a.md"), ("nobody", [], contextlib.nullcontext(), "docs/a.md")):
            self.acts.clear()
            self.jobs = jobs
            with around:
                self.runs(name, ((20, want),))

    def test_git_broke_off(self):
        """Its lock stays, and every merge waits for it: no reason to be silent for ever."""
        self.put_old("notes.md", "one", 0)
        with self.there(self.git / "index.lock"):
            self.runs("a commit runs, for an hour", ((11, None), (60, None), (72, "index.lock is there"), (77, None), (200, "still: the watch cannot look")))
        self.runs("mended", ((205, "notes.md was changed"),))
        self.assertEqual(len(self.page()), 1)

    @contextlib.contextmanager
    def there(self, path):
        path.write_text("0" * 40, encoding="utf-8")
        yield
        os.unlink(path)

    def test_a_merge_runs_right_after_it_was_told(self):
        """What is not known now has not ended: it is not told anew."""
        self.put_old("notes.md", "one", 0)
        self.runs("told", ((11, "notes.md"),))
        with common.lock("merge"):
            self.runs("a merge runs", ((16, None),))
            self.assertEqual(len(self.page()), 1)
        self.runs("and is over", ((21, None),))

    def test_many_files(self):
        for n in range(25):
            self.put_old(f"new/{n:02}.txt", "x", 0)
        said = self.at(11)
        self.assertEqual(len(said), 6)
        self.assertIn("20 more files are changed in the main folder", said[-1])
        self.put_old("a.txt", "x", 0)  # it comes first by name
        self.assertEqual(self.at(16), [])
        self.assertEqual([" still: " in x for x in self.at(370)], [True] * 6)
        self.runs("that one more came is told, six hours after the last word", ((372, "] 21 more files are changed"), (377, None)))
        self.assertEqual([" still: " in x for x in self.at(800)], [True] * 6)
        self.put_old("new/lost.txt", "x", 1440)
        self.assertEqual([" still: " in x for x in self.at(1445)], [True] * 6)
        self.runs("and another one", ((1451, "] 22 more files are changed"), (1456, None)))
        self.assertEqual([" still: " in x for x in self.at(1900)], [True] * 6)

    def test_who_wrote_it(self):
        """By the coding tool's database; whoever is still at work there has an hour to commit it."""
        path = self.put_old("docs/a.md", "x", 0)
        db = sqlite3.connect(":memory:")
        db.execute("create table session_part (session_id, type, time_updated, data)")
        for sid, at, name, given in (("s1", -300, "edit", {"path": str(path)}), ("s2", 1, "edit", {"filePath": str(path).replace("\\", "/")}),
                                     ("s3", 2, "read", {"path": str(path)}), ("s4", 3, "edit", {"path": "b.md"})):
            db.execute("insert into session_part values (?, 'tool', ?, ?)", (sid, (self.zero + at) * 1000, json.dumps({"name": name, "state": {"input": given}})))
        chats = [self.session(f"writer{n}", id=f"s{n}", idle=0) for n in range(1, 5)]
        with mock.patch.object(fake, "database", lambda: contextlib.nullcontext(db), create=True):
            self.chats = [{**x, "busy": True} for x in chats]
            self.runs("at work", ((11, None), (55, None), (61, 'The writer2 "writer2" wrote it'), (66, None)))
            self.acts.clear()
            self.chats = chats
            self.runs("it ended its turn", ((70, 'The writer2 "writer2" wrote it'),))
            for name, minute, sid, steps in (("the same one again", 80, "s2", ((81, None), (91, None), (200, "still: docs/a.md was changed"))),
                                             ("another one", 1440, "s3", ((1441, "still: docs/a.md was changed"), (1445, None), (1451, 'The writer3 "writer3" wrote it'), (1456, None))),
                                             ("and one more, at once", 1460, "s1", ((1461, None), (1471, 'The writer1 "writer1" wrote it'), (1476, None))),
                                             ("and that one again", 1480, "s1", ((1491, None), (1700, "still: docs/a.md was changed"))),
                                             ("two in turn", 1710, "s3", ((1721, None), (1750, None))), ("each once in six hours", 1810, "s3", ((1812, None), (1821, "writer3"), (1826, None)))):
                self.put_old("docs/a.md", name, minute)
                db.execute("insert into session_part values (?, 'tool', ?, ?)",
                           (sid, (self.zero + 60 * minute + 1) * 1000, json.dumps({"name": "edit", "state": {"input": {"path": str(path)}}})))
                self.runs(name, steps)

    def test_git_does_not_answer(self):
        self.put_old("notes.md", "one", 0)
        self.runs("told", ((11, "notes.md"),))
        with mock.patch.object(tree, "_git", side_effect=RuntimeError("git status: stopped after 20 s")):
            self.runs("known no more, and not over", ((16, None), (21, "the watch cannot look at the main folder: git status: stopped after 20 s"), (26, None)))
        self.runs("it answers", ((31, None),))
