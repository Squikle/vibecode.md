"""The parts together: batches from `kit deploy` to merged, and a newer kit over a running batch and back. What goes wrong on the
way: test_wrong.py."""
import json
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
        self.commit("Add a", {**module("a", 2), ".kit/ci.json": json.dumps(PARTS)}, cwd=self.lane("a"))
        head = self.ready("a")
        self.assertIn("GREEN", self.record("a", "gate")["line"])
        self.assertEqual(self.record("a", "level")["level"], "full")
        self.assertIn(f"kit review a --head {head}", self.told("reviewer", "a")[0])
        self.review("a")
        self.merged("a")
        self.assertTrue(self.session("builder", "a")["closed"] and self.session("reviewer", "a")["closed"])
        self.until("main's gate", lambda: "BATCH main green" in self.kit("batch"))
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.git("rev-parse", "main"))  # he ships by hand
        self.kit("gate", "ship", self.git("rev-parse", "main"))
        self.assertEqual(self.git("rev-parse", "main", cwd=self.remote), self.git("rev-parse", "main"))
        self.assertIn("Nothing waits on you", self.page())

    def test_a_deploy_over_a_running_batch_and_the_way_back(self):
        self.deployed()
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
        self.assertEqual(self.git("diff", self.git("rev-list", "--max-parents=0", "main"), "main", "--", "tools"), "")
        self.ready("c")
        self.review("c")
        self.merged("c")


if __name__ == "__main__":
    unittest.main()
