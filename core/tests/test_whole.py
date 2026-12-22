"""The parts together: batches from `kit deploy` to merged, and a newer kit over a running batch and back. What goes wrong on the
way: test_wrong.py."""
import json
import re
import unittest

import common
from project import module, PARTS, Project


class Whole(Project):
    def test_a_new_project_goes_from_the_deploy_to_its_first_merge(self):
        self.deployed(parts=False)
        self.start("a", "a.py", "test_a.py", ".kit/ci.json")
        self.tick()
        self.assertTrue(self.session("builder", "a")["busy"])
        self.assertIn("kit ready a", self.told("builder", "a")[0])
        self.assertIn("**Title a**", self.page())
        self.commit("Add a", module("a", 2), cwd=self.lane("a"))
        self.ready("a", ends="red")  # a new project has no part yet: that red shows the builder how one is written
        shape = json.loads(re.search(r"\{.*\}", self.told("builder", "a")[-1])[0])
        shape["parts"][0]["cmd"] = PARTS["parts"][0]["cmd"]
        self.kit("spawn", "reviewer", "a")  # as the tick does while a gate runs: a slow one had the reviewer begin on this head
        self.commit("Say how the tests run", {".kit/ci.json": json.dumps(shape)}, cwd=self.lane("a"))
        self.turn_ends("reviewer", "a")
        head = self.ready("a")
        self.assertIn("GREEN", self.record("a", "gate")["line"])
        self.assertEqual(self.record("a", "level")["level"], "full")
        self.assertIn(f"kit review a --head {head}", self.told("reviewer", "a")[-1])  # the same session, told of the new head
        self.review("a")
        self.merged("a")
        self.assertTrue(self.session("builder", "a")["closed"] and self.session("reviewer", "a")["closed"])
        self.assertEqual(sum("Merged: Title a (a). " in x for x in self.told("coordinator")), 1)
        self.until("main's gate", lambda: "BATCH main green" in self.kit("batch"))
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.git("rev-parse", "main"))  # he ships by hand
        self.kit("gate", "ship", self.git("rev-parse", "main"))
        self.assertEqual(self.git("rev-parse", "main", cwd=self.remote), self.git("rev-parse", "main"))
        self.assertIn("Nothing waits on you", self.page())

    def test_a_deploy_over_a_running_batch_and_the_way_back(self):
        self.deployed()
        old = self.git("rev-parse", "main")
        self.start("b", "b.py", "test_b.py", files=module("b", 1))
        self.put({"core/VERSION": "0.9.0\n"}, self.source)
        second = self.commit("Kit, the next", {"core/view/README.md": "# Next\n"}, cwd=self.source)
        kit = f"kit-0.9.0-{second[:7]}"
        self.assertIn(f"batch {kit}", self.deploy())
        self.assertIn("behind 0.9.0", self.kit("status"))
        self.until(kit, lambda: self.record(kit, "gate") and self.record(kit, "gate")["exit"] is not None)
        self.tick()
        self.assertEqual(self.record(kit, "level")["level"], "quick")  # an untouched copy of a commit of the kit
        self.assertEqual((self.session("builder", kit), self.session("reviewer", kit)), (None, None))
        self.ready("b")  # by main's copy, whichever that is
        self.review("b")
        self.merged(kit, "b")
        self.assertIn("KIT 0.9.0 in sync", self.kit("status"))
        self.start("c", "c.py", "test_c.py", files=module("c", 1))
        back = f"kit-{(common.HERE / 'VERSION').read_text().strip()}-{self.first[:7]}"
        self.assertIn(f"batch {back}", self.deploy("--from", self.first))
        self.until(back, lambda: self.record(back, "gate") and self.record(back, "gate")["exit"] is not None)
        self.tick()
        self.merged(back)
        self.assertEqual(self.git("diff", "--stat", old, "main", "--", "tools", ".fake"), "")
        self.ready("c")
        self.review("c")
        self.merged("c")

    def test_the_kit_goes_out_in_one_commit_and_the_merged_work_stays(self):
        self.deployed()
        self.start("w", "w.py", "test_w.py", files=module("w", 1))
        self.ready("w")
        self.review("w")
        self.merged("w")
        self.start("o", "o.py", files={"o.py": "O = 1\n"})
        before = self.git("rev-parse", "main")
        self.assertIn("batches are open: o", self.deploy("--remove", code=1))
        self.kit("drop", "o", "--keep-branch", "going back")
        stub = ".fake/plugins/outside.js"
        self.put({"app.py": "def app():\n    return 1  # his own open edit\n",
                  stub: (self.top / stub).read_text(encoding="utf-8") + "// his\n"})
        self.deploy("--remove", code=1)
        self.assertEqual((self.git("rev-parse", "main"), self.world()["timer"]), (before, True))
        self.git("restore", stub)
        self.assertIn("in sync", self.kit("status"))
        self.assertIn("REMOVED", self.deploy("--remove"))
        self.assertEqual(self.git("rev-list", "--count", f"{before}..main"), "1")
        self.assertEqual(self.git("ls-files", "tools", ".fake"), "")
        self.assertIn("w.py", self.git("ls-files"))
        self.assertIn("his own open edit", (self.top / "app.py").read_text(encoding="utf-8"))
        hooks = [p.read_text(encoding="utf-8") for p in (self.top / ".git/hooks").glob("*") if not p.suffix]
        self.assertFalse([x for x in hooks if "tools/kit" in x] or self.world()["timer"])
        self.commit("His next commit, with no kit")


if __name__ == "__main__":
    unittest.main()
