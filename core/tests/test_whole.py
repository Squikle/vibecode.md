"""The parts together: batches from `kit deploy` to merged, and a newer kit over a running batch and back. What goes wrong on the
way: test_wrong.py."""
import json
import os
import re
import shutil
import sys
import unittest
from datetime import datetime
from unittest import mock

import common
from project import module, PARTS, Project


class Whole(Project):
    def test_a_new_project_goes_from_the_deploy_to_its_first_merge(self):
        self.deployed(parts=False)
        self.start("a", "a.py", "test_a.py")
        self.tick()
        self.assertTrue(self.session("builder", "a")["busy"])
        self.assertIn("kit.py\" ready a", self.told("builder", "a")[0])
        self.assertIn("**Title a**", self.page())
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": "ses_chat"}):  # what the owner's chat reads before it says "done"
            self.assertIn('NOT done, NOT in the project: "Title a" (being built)', self.kit("batch"))
        self.commit("Add a", module("a", 2), cwd=self.lane("a"))
        self.ready("a", ends="red")  # a new project has no part yet: that red shows how one is written
        shape = json.loads(re.search(r"\{.*\}", self.told("builder", "a")[-1])[0])
        shape["parts"][0]["cmd"] = PARTS["parts"][0]["cmd"]
        self.start("tests", ".kit/ci.json", files={".kit/ci.json": json.dumps(shape)}, by="own")
        self.ready("tests")
        self.review("tests")
        self.merged("tests")
        self.assertNotIn(".kit", self.git("ls-files"))
        self.kit("spawn", "reviewer", "a")  # as the tick does while a gate runs: a slow one had the reviewer begin on this head
        self.commit("Say it better", {"a.py": "def a():\n    return 1 + 1\n"}, cwd=self.lane("a"))
        self.turn_ends("reviewer", "a")
        self.assertIn("## Try: it names the lane", self.hand_in("a", code=1, see=f"python {self.lane('a').as_posix()}/a.py"))
        head = self.ready("a", see="python -c 'import a; print(a.a())'")
        self.assertIn("GREEN", self.record("a", "gate")["line"])
        self.assertEqual(self.record("a", "level")["level"], "full")
        self.assertIn(f"kit.py\" review a --head {head}", self.told("reviewer", "a")[-1])  # the same session, told of the new head
        self.review("a")
        self.merged("a")
        for text in (self.page(), (self.home / ".work/vault/live/sessions/Title a.md").read_text(encoding="utf-8")):
            self.assertNotIn("jobs/a", text)
            does = re.search(r"`python (-c) '(import a.*)'`", text)  # he stands in his project, does what it says and sees it
            self.assertEqual(common.run([sys.executable, *does.groups()], 60, cwd=self.top).stdout.strip(), "2")
        self.assertTrue(self.session("builder", "a")["closed"] and self.session("reviewer", "a")["closed"])
        self.assertEqual(sum("Merged: Title a (a). " in x for x in self.told("coordinator")), 1)
        self.until("main's gate", lambda: "BATCH main green" in self.kit("batch"))
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.git("rev-parse", "main"))  # he ships by hand
        self.kit("gate", "ship", self.git("rev-parse", "main"))
        self.assertEqual(self.git("rev-parse", "main", cwd=self.remote), self.git("rev-parse", "main"))
        self.assertIn("Nothing waits on you", self.page())

    def test_a_deploy_over_a_running_batch_and_the_way_back(self):
        self.deployed()
        old = self.git("rev-parse", "main", cwd=self.home)
        self.start("b", "b.py", "test_b.py", files=module("b", 1))
        self.put({"core/VERSION": "0.9.0\n"}, self.source)
        second = self.commit("Kit, the next", {"core/view/README.md": "# Next\n"}, cwd=self.source)
        kit = f"kit-0.9.0-{second[:7]}"
        self.assertIn(f"batch {kit}", self.deploy())
        self.assertIn("behind 0.9.0", self.kit("status"))
        self.until(kit, lambda: self.record(kit, "gate") and self.record(kit, "gate")["exit"] is not None)
        self.tick()
        self.assertEqual(self.record(kit, "level")["level"], "full")
        self.assertIsNone(self.session("builder", kit))
        self.review(kit)
        self.ready("b")  # by main's copy, whichever that is
        self.review("b")
        self.merged(kit, "b")
        self.assertIn("KIT 0.9.0 in sync", self.kit("status"))
        self.start("c", "c.py", "test_c.py", files=module("c", 1))
        back = f"kit-{(common.HERE / 'VERSION').read_text().strip()}-{self.first[:7]}"
        self.assertIn(f"batch {back}", self.deploy("--from", self.first))
        self.until(back, lambda: self.record(back, "gate") and self.record(back, "gate")["exit"] is not None)
        self.tick()
        self.review(back)
        self.merged(back)
        self.assertEqual(self.git("diff", "--stat", old, "main", "--", "tools", ".fake", cwd=self.home), "")
        self.ready("c")
        self.review("c")
        self.merged("c")

    def test_an_update_that_brings_a_new_guard(self):
        """Its file lies outside of the copy, among the plug-ins. The hook that a first chat puts on `main` of the hidden folder lets the
        kit's own commits pass: this landing, what the owner says of a role, how deep children start children, and the end of a deploy
        that was cut off. The update changes a role as well: its agent files are held against its own table."""
        self.deployed()
        common.run([shutil.which("node"), self.home / "tools/kit/guard/main_hook.mjs", "install", self.home], 60)
        self.assertIn("main-guard", (self.home / ".git/hooks/reference-transaction").read_text(encoding="utf-8"))
        self.assertNotIn("not committed", self.kit("plan", "question", "Which colour?", "--choice", "blue"))  # docs alone pass, by the kit's own hand too
        self.assertIn("docs/QUESTIONS.md", self.git("show", "--name-only", "--format=", "HEAD", cwd=self.home))
        words = "let the reviewer think less"
        self.world(lambda w: w["messages"].update(ses_chat=[{"id": "m", "at": datetime.now().isoformat(timespec="seconds"), "who": "owner", "text": words, "tools": []}]))
        self.kit("owner", "role", "reviewer", "--effort", "medium", "--words", words)
        self.assertIn("by the owner's word", self.git("log", "-1", "--format=%s", cwd=self.home))
        for _ in range(2):  # the second time the file says so already, and the coding tool has not read it yet
            self.world(lambda w: w.update(depth=2))
            self.assertIn("DEPTH 3", self.kit("roles", "depth"))
        self.assertIn("three levels deep", self.git("log", "-1", "--format=%s", cwd=self.home))
        gone = "tools/kit/view/README.md"
        (self.home / gone).unlink()
        self.assertIn(f"put back from HEAD: {gone}", self.deploy())
        common.git("rm", "-q", "--cached", gone, ".fake/wall.json", cwd=self.home)
        common.git("commit", "-q", "-m", "Half of it", cwd=self.home, permit=True)
        self.assertIn(f"KIT not committed: .fake/wall.json, {gone}", self.kit("status", code=1))
        self.deploy()
        self.assertIn("Finish the kit", self.git("log", "-1", "--format=%s", cwd=self.home))
        self.assertIn("in sync", self.kit("status"))
        brief = self.source / "core/roles/briefs/builder.md"
        self.put({"core/VERSION": "0.9.0\n", "core/roles/briefs/builder.md": brief.read_text(encoding="utf-8") + "\nOne more line.\n"}, self.source)
        new = self.commit("A new guard", {"core/guard/newest.js": 'export default { id: "newest", setup() {} }\n'}, cwd=self.source)
        kit = f"kit-0.9.0-{new[:7]}"
        self.assertIn(f"batch {kit}", self.deploy())
        self.until(kit, lambda: self.record(kit, "gate") and self.record(kit, "gate")["exit"] is not None)
        self.assertIn("GREEN", self.record(kit, "gate")["line"])
        self.tick()
        self.assertEqual(self.record(kit, "level")["level"], "full")  # a guard: somebody reads it
        self.review(kit)
        self.merged(kit)
        self.assertIn('"newest"', self.git("show", "main:.fake/plugins/newest.js", cwd=self.home))
        self.assertIn("KIT 0.9.0 in sync", self.kit("status"))

    def test_the_kit_stops_and_the_merged_work_stays(self):
        """It lies in the hidden folder alone, so nothing has to be taken out of the project: only its timer ends."""
        self.deployed()
        self.start("w", "w.py", "test_w.py", files=module("w", 1))
        self.ready("w")
        self.review("w")
        self.merged("w")
        self.start("o", "o.py", files={"o.py": "O = 1\n"})
        before = self.git("rev-parse", "main")
        self.assertIn("batches are open: o", self.deploy("--remove", code=1))
        self.kit("drop", "o", "--keep-branch", "going back")
        self.put({"app.py": "def app():\n    return 1  # his own open edit\n"})
        self.assertEqual((self.git("rev-parse", "main"), self.world()["timer"]), (before, True))
        self.assertIn("in sync", self.kit("status"))
        self.assertIn("REMOVED", self.deploy("--remove"))
        self.assertEqual((self.git("rev-parse", "main"), self.git("status", "--porcelain")), (before, "M app.py"))
        self.assertEqual(self.git("ls-files", "tools", ".fake", common.HIDDEN), "")
        self.assertIn("w.py", self.git("ls-files"))
        self.assertIn("his own open edit", (self.top / "app.py").read_text(encoding="utf-8"))
        hooks = [p.read_text(encoding="utf-8") for p in (self.top / ".git/hooks").glob("*") if not p.suffix]
        self.assertFalse([x for x in hooks if "tools/kit" in x] or self.world()["timer"])
        self.commit("His next commit, with no kit")


if __name__ == "__main__":
    unittest.main()
