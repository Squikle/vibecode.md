"""What goes wrong between the parts, and that no part sees alone: a red gate, a batch dropped, a tick or a gate killed, a
test removed."""
import os
import signal
import unittest
from datetime import datetime

import common
from project import MERGES, module, Project, TEST


class Wrong(Project):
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


if __name__ == "__main__":
    unittest.main()
