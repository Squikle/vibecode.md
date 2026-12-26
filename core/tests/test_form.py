"""The form: all of ours in the project's `.vibecode`, a repository of its own. What the project's git holds of it afterwards, and how
a job on that folder itself is judged."""
import hashlib
import json
import unittest
from datetime import datetime

import common
from branch import core_change
from project import module, PARTS, Project


class Form(Project):
    def his(self):
        """{file of the project's git: a mark of what is in it}; git's own objects are asked for by `reached`."""
        git = self.top / ".git"
        return {path.relative_to(git).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in git.rglob("*")
                if path.is_file() and "objects" not in path.parts}

    def reached(self):
        return set(self.git("rev-list", "--all", "--objects", "--reflog").splitlines())

    def test_a_job_leaves_one_plain_commit_and_nothing_of_ours(self):
        exclude = self.top / ".git/info/exclude"
        exclude.write_text("# his\n*.log", encoding="utf-8")
        self.git("config", "user.name", "Of The Project")
        files = ["app.py", "test_app.py"]
        self.git("add", *files)
        self.git("commit", "-q", "-m", "The project")
        before, had = self.his(), self.reached()
        self.put({".kit/ci.json": json.dumps(PARTS)})
        self.deploy()
        self.assertEqual(exclude.read_text(encoding="utf-8"), f"# his\n*.log\n/{common.HIDDEN}/\n")
        after = self.his()
        self.assertEqual({x for x in {*before, *after} if before.get(x) != after.get(x)}, {"info/exclude"})
        self.assertEqual(self.reached(), had)
        self.assertEqual(self.git("log", "-1", "--format=%an", cwd=self.home), "Of The Project")
        self.kit("tick", "mode", "all", "live")
        self.start("a", "a.py", "test_a.py", files=module("a", 2))
        self.assertEqual(self.lane("a"), self.home / "jobs/a")
        self.assertEqual(self.git("for-each-ref", "--format=%(refname)"), "refs/heads/main")
        self.assertEqual(self.git("status", "--porcelain", "--ignored"), f"!! {common.HIDDEN}/")
        self.ready("a")
        head = self.record("a", "ready")["head"]
        self.review("a")
        self.merged("a")
        self.assertEqual(self.git("log", "-1", "--format=%an|%B|%P"), f"Of The Project|Title a\n|{self.git('rev-parse', 'main~1')}")
        self.assertEqual(self.git("status", "--porcelain"), "")
        moved = {x for x in {*after, *self.his()} if after.get(x) != self.his().get(x)}
        self.assertEqual(moved, {"index", "refs/heads/main", "logs/refs/heads/main", "logs/HEAD", "ORIG_HEAD"} & moved)  # what each merge of his own leaves
        new = self.reached() - had
        self.assertEqual({x.partition(" ")[2] for x in new}, {"", "a.py", "test_a.py"})
        self.assertNotIn(head, {x.split()[0] for x in new})
        kept = self.home / ".work/kit/kept/a.bundle"
        self.assertIn(head, self.git("bundle", "list-heads", kept))

    def test_a_job_on_a_setting_lands_without_the_kits_own_tests(self):
        """They were green before the release and see nothing but `tools/kit/`. The first job of each move ran them all, for a line in `.kit/ci.json`."""
        self.deployed(parts=False)
        self.start("s", ".kit/ci.json", files={".kit/ci.json": json.dumps(PARTS, indent=4)}, by="own")
        ran = lambda head: [x["name"] for x in common.read(self.home / f".work/ci/{head[:8]}.json")["parts"] if not x.get("off")]
        self.assertEqual(ran(self.ready("s")), ["guards", "roles"])
        self.review("s")
        self.merged("s")
        self.start("k", "tools/kit/guard/README.md", files={"tools/kit/guard/README.md": "# Guards\n"}, by="own")
        self.assertEqual(ran(self.ready("k")), ["guards", "roles", "selftest"])

    def test_a_broken_guard_does_not_land(self):
        self.deployed()
        before = self.git("rev-parse", "main", cwd=self.home)
        self.start("g", "tools/kit/guard", files=None, by="own")
        self.assertEqual(common.main_tree(self.lane("g")), self.home)
        path = self.lane("g") / "tools/kit/guard/outside.mjs"
        path.write_text(path.read_text(encoding="utf-8") + "\nconst = 1\n", encoding="utf-8")
        self.git("commit", "-q", "-am", "Break it", cwd=self.lane("g"))
        self.ready("g", ends="red")
        self.assertIn("guards", self.record("g", "gate")["line"])
        level = self.record("g", "level")
        self.assertEqual((level["level"], level["fixed"]), ("full", True))
        self.assertIn("gate", self.kit("merge", "g", code=1))
        self.assertEqual(self.git("rev-parse", "main", cwd=self.home), before)
        self.git("revert", "--no-edit", "HEAD", cwd=self.lane("g"))
        self.commit("A line", {"tools/kit/guard/README.md": "# Guards\n"}, cwd=self.lane("g"))
        self.ready("g")
        self.review("g")  # it is a file of the kit, whatever the review says: the merge waits for the owner
        self.assertEqual(self.state("g"), "stopped", self.log())
        for x in ("changes vibecode's core: files of the kit itself: tools/kit/guard/README.md", "so the same quality is no longer promised.", 'kit merge g --words "<their words>"'):
            self.assertIn(x, "".join(self.told("coordinator")))
        self.world(lambda w: w["messages"].update(ses_chat=[{"id": who, "at": datetime.now().isoformat(timespec="seconds"), "who": who, "text": text, "tools": []} for who, text in (("agent", f"`g`: {core_change.WARNING}"), ("owner", "yes, change our guards"))]))
        self.kit("merge", "g", "--words", "yes, change our guards")
        self.merged("g")
        self.assertIn('CORE changed here: 1\nCORE ', self.kit("status", code=1))
        self.assertEqual(self.git("log", "-1", "--format=%s", cwd=self.home), "Title g")


if __name__ == "__main__":
    unittest.main()
