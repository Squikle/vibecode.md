"""The parts together: batches from `kit deploy` to merged, and the ways it goes wrong that no part sees alone."""
import json
import os
import signal
import unittest
from datetime import datetime

import common
from project import MERGES, PARTS, Project, TEST


def module(name, value):
    """A file and its test."""
    return {f"{name}.py": f"def {name}():\n    return {value}\n", f"test_{name}.py": TEST.format(name, value)}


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

    def test_red_gates_merge_nothing_and_two_in_a_row_stop_the_batch(self):
        self.deployed()
        self.start("r", "app.py", files={"app.py": "def app():\n    return 2\n"})
        head = self.ready("r", ends="red")
        self.assertIn(f"head {head[:8]}: GATE RED", self.told("builder", "r")[-1])
        before = self.git("rev-parse", "main")
        self.assertIn("gate:", self.kit("merge", "r", "--head", head, code=1 if MERGES else 2))
        self.review("r")  # the reviewer had begun: its "ready" outweighs no red gate
        self.assertEqual((self.state("r"), self.git("rev-parse", "main")), ("red", before))
        self.commit("Break it another way", {"app.py": "def app():\n    return 3\n"}, cwd=self.lane("r"))
        self.ready("r", ends="stopped")
        self.assertEqual(sum("Batch r stopped: 2 red gates in a row" in x for x in self.told("coordinator")), 1)
        self.assertIn("**Title r**", self.page().split("## Stuck")[1])
        self.commit("Repair it", {"app.py": "def app():\n    return 0 + 1\n"}, cwd=self.lane("r"))
        self.ready("r")
        self.review("r", "changes")
        self.assertIn("review-2", self.told("builder", "r")[-1])
        self.commit("As the review says", {"app.py": "def app():\n    return 1 + 0\n"}, cwd=self.lane("r"))
        self.ready("r")
        self.review("r")
        self.merged("r")

    def test_batches_at_once_one_dropped_while_its_gate_runs(self):
        self.deployed()
        slow = {"test_slow.py": "import time, unittest\n\n\nclass T(unittest.TestCase):\n    def test(self):\n        time.sleep(100)\n"}
        self.start("x", "x.py", "test_x.py", files=module("x", 1))
        self.start("y", "y.py", "test_slow.py", files={**module("y", 1), **slow})
        self.assertIn("QUEUED z: behind y", self.start("z", "y.py"))
        self.put({".work/y/report.md": self.report()})
        self.kit("ready", "y", cwd=self.lane("y"))
        head = self.record("y", "ready")["head"]
        self.until("y's gate", lambda: "$ unit" in (common.read(self.top / f".work/ci/{head[:8]}/gate.log") or ""))
        self.put({".work/x/report.md": self.report()})
        self.kit("ready", "x", cwd=self.lane("x"))  # one gate at a time: this one waits for y's
        self.assertEqual((self.state("x"), self.state("y")), ("checking", "checking"))
        self.assertIn("kit gate cancel", self.kit("drop", "y", "--keep-branch", "not wanted", code=3))
        self.kit("gate", "cancel", head)
        self.until("the end of y's gate", lambda: self.record("y", "gate")["exit"] is not None)
        lane = self.lane("y")
        self.kit("drop", "y", "--keep-branch", "not wanted")
        self.tick()
        self.assertFalse(lane.exists(), "y's lane stands")
        self.assertIn("NOT MERGED, kept on branch y: not wanted", self.kit("batch"))
        self.assertTrue(self.session("builder", "y")["closed"])
        self.assertIn("kit ready z", self.told("builder", "z")[0])
        self.commit("Work of z", module("y", 5), cwd=self.lane("z"))
        self.until("x's gate", lambda: self.record("x", "gate")["exit"] is not None)
        self.ready("z")
        self.review("x")
        self.review("z")
        self.merged("x", "z")

    def test_a_tick_killed_in_the_middle_does_each_thing_once(self):
        self.deployed()
        self.start("k", "k.py", "test_k.py", files=module("k", 1))
        self.kit("tick", "mode", "start", "off")
        self.ready("k")
        self.assertIsNone(self.session("reviewer", "k"))
        with common.lock("state"):
            pass
        state = self.top / ".work/kit/state.json"
        record = common.read(state)
        common.write(state, {**record, "mode": {"all": "live"}})
        one = self.detached("tick", "once")
        self.until("the reviewer", lambda: self.session("reviewer", "k"))
        one.kill()
        one.wait()
        self.quiet()
        self.tick()
        self.assertEqual(len(self.told("reviewer", "k")), 1)
        self.assertEqual(self.told("coordinator"), [])
        self.review("k")
        self.merged("k")

    def test_a_gate_killed_or_cancelled_in_the_middle_runs_again(self):
        self.deployed()
        slow = "import time, unittest\n\n\nclass T(unittest.TestCase):\n    def test(self):\n        time.sleep(8)\n"
        self.start("g", "test_slow.py", files={"test_slow.py": slow})
        self.put({".work/g/report.md": self.report()})
        self.kit("ready", "g", cwd=self.lane("g"))
        head = self.record("g", "ready")["head"]
        log = self.top / f".work/ci/{head[:8]}/gate.log"
        self.until("g's gate", lambda: "$ unit" in (common.read(log) or ""))
        first = self.record("g", "gate")["pid"]
        os.kill(first, signal.SIGTERM if common.WIN else signal.SIGKILL)  # the wrapper alone: the gate below it lives
        self.until("its end", lambda: not common.locked(f"check-g-{head[:8]}"))
        self.tick()
        self.until("another wrapper", lambda: self.record("g", "gate")["pid"] != first)
        self.until("g's gate", lambda: self.record("g", "gate")["exit"] is not None)
        self.tick()
        self.assertEqual(self.record("g", "gate")["exit"], 0, self.log())
        self.assertEqual(self.told("coordinator"), [])
        head = self.commit("More", {"g.txt": "g\n"}, cwd=self.lane("g"))
        self.kit("ready", "g", cwd=self.lane("g"))
        self.until("g's gate", lambda: "$ unit" in (common.read(self.top / f".work/ci/{head[:8]}/gate.log") or ""))
        self.kit("gate", "cancel", head)
        self.until("its end", lambda: self.record("g", "gate")["exit"] is not None)
        self.tick()
        self.until("g's gate", lambda: self.record("g", "gate")["exit"] == 0)
        self.tick()
        self.assertEqual(self.state("g"), "checking", self.log())
        self.review("g")
        self.merged("g")

    def test_a_removed_test_waits_for_the_owner_s_own_words(self):
        self.deployed()
        self.start("d", "test_app.py", files={"test_app.py": TEST.format("app", 1).replace("test_app", "test_other")})
        self.put({".work/d/report.md": self.report()})
        self.assertIn("test_app", self.kit("ready", "d", cwd=self.lane("d"), code=1))
        gone = self.record("d", "level")["tests_gone"]
        self.assertEqual(len(gone), 1)
        self.ready("d", f"- {gone[0]} -> none: it says nothing")
        self.review("d")
        self.assertEqual(self.state("d"), "asking", self.log())
        self.assertEqual(sum("kit owner yes tests-d" in x for x in self.told("coordinator")), 1)
        self.assertIn("**Title d**", self.page().split("## Moving")[0])
        yes = ("owner", "yes", "tests-d", "--words", "yes, take that test out")
        self.kit(*yes, code=1)
        self.world(lambda w: w["messages"].setdefault("ses_chat", []).append(
            {"id": "msg_his", "at": datetime.now().isoformat(timespec="seconds"), "who": "owner", "text": yes[-1], "tools": [],
             "aborted": False, "failed": None}))
        self.kit(*yes)
        self.tick()
        self.merged("d")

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
