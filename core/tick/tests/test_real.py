"""The tick with the real commands: each act once, whatever fails, waits or gets killed. The rules: test_tick.py."""
import subprocess
import unittest

import common
from project import MERGES, Project

KILLS = ((0, False), (1, False), (1, True), (2, True), (3, False))  # how many acts had begun; the tick alone


class Real(Project):
    def test_batches_go_from_the_queue_to_their_end(self):
        self.put("kit/owner.json", {"set": {"builders": {"value": 1, "words": "one", "at": "2026-12-21T20:00:00"}}})
        self.assertIn("STARTED x", self.start("x"))
        self.assertIn("QUEUED y: no free slot", self.start("y"))
        self.assertEqual(self.tick(), [])
        head = self.built("x")
        self.assertEqual(self.tick(), ["open:y:-", "start:x:reviewer"])  # `x` waits for its review: its slot is free
        self.assertTrue(self.session("builder", "y")["busy"])
        self.assertEqual(self.tick(), [])
        self.put("x/found.md", "good")
        self.kit("review", "x", "--head", head, "--verdict", "ready", "--file", self.work / "x" / "found.md")
        self.session("reviewer", "x", busy=False)
        self.session("builder", "x", busy=False)
        if MERGES:
            self.mode()
            self.assertEqual(self.tick(), ["merge:x", "ship:main", "close:x"])
        else:
            self.merged("x")
            self.mode()
            self.assertEqual(self.tick(), ["ship:main", "close:x"])
        self.assertEqual((self.state("x"), (self.wt / "x").exists(), self.session("reviewer", "x")["closed"]),
                         ("closed", False, True))
        self.until(lambda: self.read("kit/main-gate.json")["exit"] == 0)
        self.assertEqual([self.tick(), self.tick()], [[], []])
        self.assertEqual([self.stopped(), self.said()], [{}, []])

    def test_a_question_and_its_answer_need_no_act(self):
        self.start("x")
        for _ in range(2):
            self.assertIn("ASKED 1", self.kit("ask", "x", "Red or blue?", "--pick", "red"))
        self.assertEqual(self.tick(), [])
        self.assertIn("ANSWERED 1", self.kit("ask", "done", "1", "--words", "blue"))
        self.assertEqual([self.tick(), self.stopped()], [[], {}])

    def test_a_command_run_again_changes_nothing(self):
        """What a tick does that was killed before it wrote down the act: each command of an act, and `ready`."""
        self.start("x")
        head = self.built("x")
        self.start("y")
        for argv in (["start", "y"], ["ready", "x"], ["check", "x"], ["drop", "x"], ["tick", "once"]):
            with self.subTest(argv):
                if argv[0] == "drop":
                    self.merged("x")
                    self.kit(*argv)
                before = self.everything()
                self.kit(*argv, code=0)
                self.assertEqual({k: v for k, v in self.everything().items() if v != before.get(k)}, {})
        self.assertEqual(head, self.read("x/merged.json")["head"])

    def test_an_act_that_fails_twice_is_told_once_and_left_alone(self):
        """It goes on once its cause is gone and the coordinator resumes it."""
        def queued():
            self.start("x", "same/")
            self.start("y", "same/")
            self.merged("x")
            self.kit("drop", "x")
            common.write(self.wt / "y" / "his.txt", "his")
            return "y", "open:y:-", "is in the way", lambda: (self.wt / "y" / "his.txt").unlink(), "building"

        def unsaved():
            self.start("x")
            self.merged("x")
            common.write(self.wt / "x" / "new.txt", "new")
            self.session("builder", "x", busy=False)
            return "x", "close:x", "new.txt", lambda: (self.wt / "x" / "new.txt").unlink(), "closed"

        def spawn():
            self.start("x")
            self.built("x")
            self.put("stub.json", {"spawn reviewer x": {"exit": 1, "say": "gate: no such model; fix: name one"}})
            return "x", "start:x:reviewer", "no such model", lambda: self.put("stub.json", None), "checking"
        for made in (queued, unsaved, spawn):
            with self.subTest(made.__name__):
                self.doCleanups()
                self.setUp()
                name, key, why, repair, then = made()
                self.assertEqual([self.tick(), self.tick()], [[f"{key} failed"]] * 2)
                self.assertEqual(self.tick()[0].split(":")[:2], ["breaker", name])
                before = self.everything()
                for minutes in (5, 60):
                    self.age(minutes)
                    self.put("kit/fake.json", self.read("kit/fake.json"))
                    self.assertEqual(self.tick(), [])
                told, = self.said()
                self.assertIn(why, told)
                self.assertIn(f"Decide: kit batch {name}", told)
                self.assertEqual(before["refs"], self.everything()["refs"])
                self.assertEqual(self.state(name), "stopped")
                repair()
                self.kit("tick", "resume", name)
                self.assertIn(key, self.tick())
                self.assertEqual([self.state(name), self.stopped()], [then, {}])

    def test_not_now_is_no_failure(self):
        """`kit drop` waits for the gate of that head: told once after 15 minutes, never stopped, done when it is over."""
        self.start("x")
        head = self.merged("x") and common.git("rev-parse", "x")
        self.session("builder", "x", busy=False)
        with common.lock(f"check-x-{head[:8]}"):
            self.assertEqual([self.tick(), self.tick()], [["close:x not now"]] * 2)
            self.age(16)
            self.assertEqual(len(self.tick()), 2)
            self.age(60)
            self.assertEqual([self.tick(), self.stopped()], [["close:x not now"], {}])
            told, = self.said()
            self.assertIn("gate of x runs", told)
        self.assertEqual([self.tick(), self.state("x"), self.tick()], [["close:x"], "closed", []])

    def test_a_builder_that_did_not_start_is_not_forgotten(self):
        self.put("stub.json", {"spawn builder y": {"exit": 1, "say": "gate: no guard; fix: restart"}})
        self.start("x", "same/")
        self.start("y", "same/")
        self.merged("x")
        self.kit("drop", "x")
        self.assertEqual([self.tick(), self.state("y")], [["open:y:- failed"], "building"])
        self.assertEqual(self.tick(), [])
        self.put("stub.json", None)
        self.age(16)
        self.assertEqual([self.tick(), bool(self.session("builder", "y"))], [["idle:y:building"], True])


class Killed(Project):
    def due(self):
        """Three acts at once: `x` is merged, `y` waited for its path, `z` wants a review."""
        self.start("z")
        self.built("z")
        self.start("x", "same/")
        self.start("y", "same/")
        self.merged("x")
        self.session("builder", "x", busy=False)

    def done(self):
        """However it got there: each thing is there once, and nothing is left to do."""
        for _ in range(4):
            last = self.tick()
        self.assertEqual([last, self.stopped(), self.said()], [[], {}, []])
        self.assertEqual([self.state(x) for x in "xyz"], ["closed", "building", "checking"])
        self.assertEqual([(self.wt / x).is_dir() for x in "xyz"], [False, True, True])
        for role, batch in (("builder", "y"), ("reviewer", "z")):
            self.assertEqual(len(self.said(self.session(role, batch)["id"])), 1, role)

    def go(self, **more):
        return subprocess.Popen([str(x) for x in self.argv("tick", "once")], cwd=self.top, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", **more)

    def test_ticks_at_once_do_each_act_once(self):
        self.due()
        for one in [self.go() for _ in range(4)]:
            out, _ = one.communicate(timeout=120)
            self.assertEqual(one.returncode, 0, out)
        self.done()
        log = [x.split(" ")[1] for x in self.read("kit/tick.log").splitlines()]
        self.assertEqual(len(log), len(set(log)), log)

    def test_a_tick_killed_after_an_act_and_before_its_record(self):
        """The spawned session has its message, and the command that sent it still runs when the tick dies."""
        self.due()
        self.put("slow", "reviewer")
        one = self.go()
        self.until(lambda: self.session("reviewer", "z"))
        one.kill()
        one.communicate()
        self.put("slow", None)
        self.assertFalse(next(v for k, v in self.acts().items() if k.startswith("start:z:"))["done"])
        self.done()

    def test_a_tick_killed_at_any_time(self):
        """With the command it runs, or alone: that command then ends its work beside the next tick."""
        for begun, alone in KILLS:
            with self.subTest(begun=begun, alone=alone):
                self.doCleanups()
                self.setUp()
                self.due()
                one = self.go()
                self.until(lambda: len(self.acts()) >= begun or one.poll() is not None)
                if alone:
                    one.kill()
                else:
                    common._kill_tree(one)
                one.communicate()
                self.done()


del Project
if __name__ == "__main__":
    unittest.main()