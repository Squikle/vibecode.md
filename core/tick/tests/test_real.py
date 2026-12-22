"""The tick with the real commands: each act once, whatever fails, waits or gets killed. The rules: test_tick.py."""
import contextlib
import os
import subprocess
import time
import unittest

import common
from project import GATES, MERGES, REPORT, Project, commit

KILLS = ((0, False), (1, True), (3, False))  # how many acts had begun; the tick alone
WAITS = (0, 0.6, 1.3)  # seconds after a merge had begun

LANDING = """#!/bin/sh
if [ "$1" = committed ] && grep -q ' refs/kit/merging$'; then
    : > 'WORK/landing'
    while [ -f 'WORK/slow' ]; do sleep 0.1; done
fi
"""  # git waits once the merge is composed and before it lands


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
        self.review("x", head)
        self.session("reviewer", "x", busy=False)
        if MERGES:
            self.mode()
            self.assertEqual(self.tick(), ["merge:x", "ship:main", "close:x", "close:-:x"])
        else:
            self.merged("x")
            self.mode()
            self.assertEqual(self.tick(), ["ship:main", "close:x", "close:-:x"])
        self.assertEqual((self.state("x"), (self.wt / "x").exists(), self.session("reviewer", "x")["closed"]),
                         ("closed", False, True))
        self.until(lambda: self.read("kit/main-gate.json")["exit"] == 0)
        self.assertEqual([self.tick(), self.tick()], [[], []])
        self.assertEqual([self.stopped(), self.said(), self.news()], [{}, [], ["Merged: x (x)"]])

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
                if argv[0] in ("drop", "tick"):  # that tick tells of the merge
                    self.kit(*argv)
                before = self.everything()
                self.kit(*argv, code=0)
                self.assertEqual({k: v for k, v in self.everything().items() if v != before.get(k)}, {})
        self.assertEqual(head, self.read("x/merged.json")["head"])

    def test_an_act_that_fails_twice_is_told_once_and_left_alone(self):
        """It goes on once its cause is gone and the coordinator resumes it."""
        def queued():
            self.mode(ship="off", close="off")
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
        self.assertEqual([self.tick(), self.state("x"), self.tick()], [["close:x", "close:-:x"], "closed", []])

    def test_a_table_of_roles_that_is_refused_stops_no_batch(self):
        for name, over in (("reviewer", {"edit": ["x/"]}), ("notes", {"model": "opus-5.6", "edit": [], "on": "checking"})):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                self.start("x")
                self.built("x")
                common.write(self.top / ".kit" / "kit.json", {"engine": "fake", "roles": {name: over}})
                self.assertEqual([self.tick() for _ in range(4)], [["error:-:roles"], [], [], []])
                told, = self.said()
                self.assertIn(f"{name}: a project cannot set", told)
                self.assertIn(told.split("problem: ")[1], self.read("kit/state.json")["last_error"])
                self.assertEqual([self.stopped(), self.state("x")], [{}, "checking"])
                common.write(self.top / ".kit" / "kit.json", {"engine": "fake"})
                self.assertEqual([self.tick(), self.tick()], [["start:x:reviewer"], []])

    def test_a_builder_that_did_not_start_is_not_forgotten(self):
        self.mode(ship="off", close="off")
        self.put("stub.json", {"spawn builder y": {"exit": 1, "say": "gate: no guard; fix: restart"}})
        self.start("x", "same/")
        self.start("y", "same/")
        self.merged("x")
        self.kit("drop", "x")
        self.assertEqual([self.tick(), self.state("y")], [["open:y:- failed"], "building"])
        self.assertEqual(self.tick(), ["open:y:- failed"])
        self.assertEqual([len(self.tick()), self.tick(), self.stopped()], [1, [], {"y": "building"}])
        self.assertIn("builder did not start: gate: no guard", self.said()[0])
        self.put("stub.json", None)
        self.kit("tick", "resume", "y")
        self.assertEqual([self.tick(), bool(self.session("builder", "y")), self.tick()], [["open:y:-"], True, []])


@unittest.skipUnless(MERGES and GATES, "kit merge or the gate is not there")
class Whole(Project):
    gate = True

    def test_from_ask_to_merged_with_no_tick_by_hand(self):
        """The real gate, `kit merge` and all. The sessions do their part; every step between is the tick's."""
        self.mode()
        self.kit("start", "x", "--title", "x", "--brief", self.work / "brief.md", "--touch", "x/,red.txt", wakes=True)
        self.put("x/report.md", REPORT)
        commit(self.wt / "x", "red", {"x/x.txt": "x\n", "red.txt": ""})
        self.kit("ready", "x", wakes=True)
        builder = self.session("builder", "x")["id"]
        self.until(lambda: self.said(builder)[1:], 120)
        self.assertIn("GATE RED. Read ", self.said(builder)[1])
        self.session("reviewer", "x", busy=False)  # it gave up on the head that is red
        (self.wt / "x" / "red.txt").unlink()
        head = commit(self.wt / "x", "green")
        self.kit("ready", "x", wakes=True)
        self.until(lambda: self.said(self.session("reviewer", "x")["id"])[1:], 120)  # one a head
        self.session("reviewer", "x", busy=False)
        self.review("x", head, wakes=True)
        self.until(lambda: self.state("x") == "closed", 180)
        self.until(lambda: (self.read("kit/main-gate.json") or {}).get("exit") == 0, 180)
        self.until(lambda: self.tick() == [])  # a tick of the last command may still run
        self.assertEqual([self.tick(), self.stopped(), self.said(), self.news(), self.read("kit/state.json")["last_error"]],
                         [[], {}, [], ["Merged: x (x)"], None])
        self.assertIn("BATCH main green", self.kit("batch", "main"))
        self.assertEqual(len(common.git("rev-list", "--merges", "main").splitlines()), 1)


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
        self.assertEqual([last, self.stopped(), self.said(), self.news()], [[], {}, [], ["Merged: x (x)"]])
        self.assertEqual([self.state(x) for x in "xyz"], ["closed", "building", "checking"])
        self.assertEqual([(self.wt / x).is_dir() for x in "xyz"], [False, True, True])
        for role, batch in (("builder", "y"), ("reviewer", "z")):
            self.assertEqual(len(self.said(self.session(role, batch)["id"])), 1, role)

    def go(self, **more):
        return subprocess.Popen([str(x) for x in self.argv("tick", "once")], cwd=self.top, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", **more)

    def kill(self, one, alone=False):
        """The tick, and unless `alone` every command it runs: but on Windows each of them has a group of its own."""
        pids = [one.pid]
        if not alone and common.WIN:
            common._kill_tree(one)
        elif not alone:
            rows = [x.split() for x in common.run(["ps", "-axo", "pid=,ppid="], 10).stdout.splitlines()]
            for pid in pids:
                pids += [int(child) for child, parent in rows if int(parent) == pid]
        for pid in () if common.WIN else pids:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, 9)
        one.kill()
        one.communicate()

    def later(self):
        """The merge that was cut off is as old as `kit merge` wants it: its commit, and a lock that its git left."""
        from branch import land
        at = int(time.time()) - land.OVER_S - 1
        if common.git("for-each-ref", land.REF):
            text, *of = common.git("log", "-1", "--format=%s%n%T%n%P", land.REF).split("\n")
            tree, parents = of[0], of[1].split()
            older = common.run(["git", "commit-tree", tree, *(x for one in parents for x in ("-p", one)), "-m", text], 60,
                               env={**os.environ, "GIT_COMMITTER_DATE": f"@{at} +0000"}).stdout.strip()
            common.git("update-ref", land.REF, older)
        with contextlib.suppress(FileNotFoundError):
            os.utime(self.top / ".git" / "index.lock", (at, at))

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
        self.kill(one, alone=True)
        self.put("slow", None)
        self.assertFalse(next(v for k, v in self.acts().items() if k.startswith("start:z:"))["done"])
        self.done()

    def test_a_tick_killed_while_it_tells_of_a_merge(self):
        """The same words once, though one more batch has merged by the next tick: that one has a message of its own."""
        def merge(*names):
            for name in names:
                self.start(name)
                self.merged(name)
                self.session("builder", name, busy=False)
        for at in ("before sending", "sent"):
            with self.subTest(at):
                self.doCleanups()
                self.setUp()
                merge("x", "y")
                self.put("slow", at)
                one = self.go()
                self.until(self.news if at == "sent" else lambda: any(k.startswith("close:-:") for k in self.acts()))
                self.kill(one, alone=True)
                self.put("slow", None)
                merge("z")
                last = [self.tick() for _ in range(3)][-1]
                self.assertEqual([last, self.news(), self.said()], [[], ["Merged: x (x), y (y)", "Merged: z (z)"], []])

    def test_a_tick_killed_while_it_starts_a_builder(self):
        """The lane stands and nobody works in it: the next tick goes on, not the reminder 15 minutes later."""
        self.due()
        self.put("slow", "before builder")
        one = self.go()
        self.until(lambda: self.state("y") == "building")
        self.kill(one)
        self.put("slow", None)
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
                self.kill(one, alone)
                self.done()

    @unittest.skipUnless(MERGES, "kit merge is not there")
    def test_a_tick_killed_in_the_project_s_own_after_merge(self):
        """`main` has the merge and the record is written: what the project does after it is still owed."""
        hook = "import pathlib, time\ndef after_merge(batch):\n    while pathlib.Path('.work/slow').is_file():\n" \
               "        time.sleep(0.05)\n    pathlib.Path('.work/hook.txt').write_text(batch['id'])\n"
        commit(self.top, "a hook", {".kit/profile.py": hook})
        self.start("x")
        self.review("x", self.built("x"))
        self.put("slow", "")
        one = self.go()
        self.until(lambda: self.read("x/merged.json"))
        self.kill(one)
        self.put("slow", None)
        self.assertEqual(self.tick(), ["merge:x", "close:x", "close:-:x"])
        self.assertEqual([self.read("hook.txt"), self.read("x/merged.json")["after_error"]], ["x", None])

    @unittest.skipUnless(MERGES, "kit merge is not there")
    def test_a_tick_killed_while_it_merges(self):
        """One merge, whether it died before it, in it, or before the record of it. Cut off just before git lands it, it
        is asked again until no git can be at work any more."""
        for after in (*WAITS, "landing"):
            with self.subTest(after=after):
                self.doCleanups()
                self.setUp()
                self.start("x")
                head = self.built("x")
                self.review("x", head)
                if after == "landing":
                    self.put("slow", "")
                    hook = self.top / ".git" / "hooks" / "reference-transaction"
                    common.write(hook, LANDING.replace("WORK", self.work.as_posix()))
                    hook.chmod(0o755)
                one = self.go()
                if after == "landing":
                    self.until((self.work / "landing").is_file)
                else:
                    self.until(lambda: self.acts() or one.poll() is not None)
                    time.sleep(after)
                self.kill(one)
                self.put("slow", None)
                first = [self.tick(), self.tick()]
                if (held := self.state("x") == "mergeable") or after == "landing":
                    self.assertEqual([held, first, self.stopped(), self.news()], [True, [["merge:x not now"]] * 2, {}, []])
                    self.assertEqual(common.git("rev-list", "--merges", "main"), "")
                    self.later()
                last = [self.tick() for _ in range(3)][-1]
                self.assertEqual([last, self.stopped(), self.news(), self.state("x")], [[], {}, ["Merged: x (x)"], "closed"])
                self.assertEqual(len(common.git("rev-list", "--merges", "main").splitlines()), 1)
                self.assertEqual([self.read("x/merged.json")[k] for k in ("head", "by")], [head, "kit"])
                self.assertEqual(common.git("status", "--porcelain"), "")


del Project
if __name__ == "__main__":
    unittest.main()