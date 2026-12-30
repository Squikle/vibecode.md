"""The tick with the real commands: each act once, whatever fails, waits or gets killed. The rules: test_tick.py."""
import contextlib
import os
import re
import subprocess
import time
import unittest
from unittest import mock

import common
import selftest
from project import GATES, KIT, MERGES, REPORT, Project, commit
from tick import limit
from world import ago

KILLS = ((0, False), (1, True), (3, False))  # how many acts had begun; the tick alone
WAITS = (0, 0.6, 1.3)  # seconds after a merge had begun

WAIT = ": > 'WORK/landing'; " + selftest.waits("WORK/slow")
HOLDS = {  # where the git of a merge stands still: (the state of a change of refs, that change), or while it writes files
    "it writes the ref": ("prepared", "[1-9a-f][0-9a-f]* refs/kit/merging"), "landing": ("committed", "[1-9a-f][0-9a-f]* refs/kit/merging"),
    "files": None, "the old place": ("prepared", " ORIG_HEAD"), "main": ("prepared", " refs/heads/main"),
    "main has moved": ("committed", " refs/heads/main"), "it deletes the ref": ("prepared", " 00* refs/kit/merging")}

ITS_OWN = '''

_living = living


def living(*args, **more):
    """Of the real list, the gits of this test: each writes into a file of its own in `gits` from its start on, before it can lock anything, and there
    that it has ended."""
    def ours(pid):
        return any('"event":"atexit"' not in common.read(x) for x in (common.work() / "gits").glob(f"*-P{pid:08x}*"))
    return {pid: line for pid, line in _living(*args, **more).items() if ours(pid)}
'''  # for `branch/gits.py`: the kit waits for any git of the computer, as it should, and a test would hang on what else runs there


def so(pick):
    """The rest of a whole question to the owner."""
    return "--choice", f"{pick} = it stays so", "--choice", "the other = it is built anew", "--holds", "none"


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

    def test_the_close_of_a_merged_job_tells_of_a_commit_that_only_its_folder_knew(self):
        self.start("x")
        self.built("x")
        lone = commit(self.wt / "x", "alone", {"x/alone.txt": "hours of work"})
        common.git("reset", "-q", "--hard", "HEAD~", cwd=self.wt / "x")
        self.session("builder", "x", busy=False)
        self.merged("x")
        self.mode(ship="off")
        self.assertEqual(self.tick(), ["close:x", "close:-:x"])
        said = [x for x in self._sent("ses_his") if x.startswith("Merged: x")]
        self.assertEqual((len(said), lone[:12] in said[0], "/.work/kit/kept/x.bundle" in said[0], (self.wt / "x").exists()), (1, True, True, False), said)

    def test_a_finding_that_is_the_owner_s_choice_holds_nothing_up(self):
        """2026-12-22: the review's one finding was a choice of the owner's. The builder asked with a pick, wrote it into its
        report and ran `kit ready` with no new commit. That said READY and nothing came of it: the batch stood for 37 minutes
        with three behind it, and nobody heard of it."""
        def says(verdict, text):
            self.put("x/found.md", text + "\nLooked at: all\nNot looked at: nothing")
            self.kit("review", "x", "--head", head, "--verdict", verdict, "--file", self.work / "x" / "found.md")
            self.session("reviewer", "x", busy=False)
        self.mode(ship="off", close="off", merge="off")
        self.start("x", "same/")
        self.start("y", "same/")
        head = self.built("x")
        self.session("builder", "x", busy=False)
        self.assertEqual(self.tick(), ["start:x:reviewer"])
        says("changes", "1. must fix: 500 looks like 400 here")
        self.assertEqual(self.tick(), ["route:x:changes:1"])
        self.assertIn("review 1 asks for changes", self.kit("ready", "x", code=1))  # nothing new: no READY
        self.kit("ask", "x", "Keep 500, which looks like 400 here?", *so("keep 500"))
        self.put("x/report.md", REPORT + "Finding 1 is the owner's choice: question 1, my pick is 500\n")
        self.assertIn("READY FOR REVIEW x", self.kit("ready", "x"))
        self.session("builder", "x", busy=False)
        self.assertEqual([self.state("x"), self.tick(), self.tick()], ["checking", ["start:x:reviewer:2"], []])
        self.assertIn("The report is new since review 1", self.said(self.session("reviewer", "x")["id"])[1])
        says("ready", "the pick is sound")
        self.assertEqual([self.state("x"), self.read("x/ready.json")["round"], self.stopped()], ["mergeable", 2, {}])
        self.assertEqual(len([x for x in (self.work / "calls").iterdir() if x.read_text("utf-8").startswith("gate")]), 1)

    def test_a_question_and_its_answer_need_no_act(self):
        self.start("x")
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": ""}):          # asked in no chat: nobody to send the answer to
            for _ in range(2):
                self.assertIn("ASKED 1", self.kit("ask", "x", "Red or blue?", *so("red")))
            self.assertEqual(self.tick(), [])
            self.assertIn("NOT DELIVERED 1", self.kit("ask", "done", "1", "--words", "blue", code=1))
        self.assertIn("ANSWERED 1", self.kit("ask", "done", "1", "--job", "x"))
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": self.session("builder", "x")["id"]}):
            self.assertIn("ASKED 2", self.kit("ask", "x", "Big or small?", *so("big")))
        self.assertIn("ANSWERED 2", self.kit("ask", "done", "2", "--words", "small"))
        self.assertIn('"small"', self.said(self.session("builder", "x")["id"])[-1])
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
                    world = self.read("kit/fake.json")
                    self.put("kit/fake.json", {**world, "sessions": [{**s, "last": s["last"] and ago(0)} for s in world["sessions"]]})  # an agent that is silent for so long is told of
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
        head = self.merged("x")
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

    def test_short_memory_stops_no_job(self):
        """However long it lasts: the start is asked for again at each tick, and begins once there is room."""
        def memory(gb):
            self.put("kit/fake.json", {**self.read("kit/fake.json"), "free_gb": gb})
        self.mode(ship="off", close="off")
        self.start("x", "same/")
        self.start("y", "same/")
        self.merged("x")
        self.kit("drop", "x")
        memory(3)
        self.assertEqual([self.tick() for _ in range(4)], [["open:y:- not now"]] * 4)
        self.assertEqual([self.stopped(), self.said()], [{}, []])
        memory(24)
        self.assertEqual([self.tick(), self.stopped()], [["open:y:-"], {}])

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
                what, seen_to = re.search(r"problem: \[kit-roles-\w+\] (.+)\n(What still stands comes again every 2 hours\. .+)", told).groups()
                self.assertIn(what, self.read("kit/state.json")["last_error"])
                self.assertIn("kit watch quiet <key>", seen_to)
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
                         [[], {}, [], ["Merged: x (x)"], limit.UNKNOWN])  # there is no pacer here
        self.assertIn("BATCH main green", self.kit("batch", "main"))
        self.assertEqual(common.git("log", "--format=%s", "main").splitlines().count("x"), 1)


class Killed(Project):
    def setUp(self):
        super().setUp()
        at = f"{KIT}/branch/gits.py"
        commit(self.top, "only the gits of this test", {at: common.read(self.top / at) + ITS_OWN})
        self.gits = self.work / "gits"
        self.gits.mkdir()
        own = mock.patch.dict(os.environ, {"GIT_TRACE2_EVENT": str(self.gits)})  # all that the test starts has it
        own.start()
        self.addCleanup(own.stop)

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
        if alone == "but git":
            ask = ["powershell", "-NoProfile", "-Command", 'Get-CimInstance Win32_Process | % { "$($_.ProcessId) $($_.ParentProcessId) $($_.Name)" }']
            rows = [x.split(None, 2) for x in common.run(ask if common.WIN else ["ps", "-axo", "pid=,ppid=,comm="], 60).stdout.splitlines()]
            for pid in pids:
                pids += [int(x[0]) for x in rows if int(x[1]) == pid and "python" in x[2].lower()]
            for pid in pids[1:]:
                with contextlib.suppress(OSError):  # it has just ended
                    os.kill(pid, 9)
        elif not alone and common.WIN:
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

    def held(self, at):
        """The next git that comes to that place stands still there until `slow` is gone."""
        self.put("slow", "")
        wait = WAIT.replace("WORK", self.work.as_posix())
        if HOLDS[at]:
            hook = self.tree / ".git" / "hooks" / "reference-transaction"
            common.write(hook, f"#!/bin/sh\nif [ \"$1\" = {HOLDS[at][0]} ] && grep -q '{HOLDS[at][1]}$'; then\n{wait}\nfi\n")
            hook.chmod(0o755)
        else:
            common.write(self.tree / ".git" / "info" / "attributes", "x/* filter=slow\n")
            common.git("config", "filter.slow.smudge", f"{wait}; cat")

    def judged(self):
        """`x` is to be merged into a file that is there, beside his unsaved work."""
        commit(self.tree, "old", {"x/x.txt": "old\n", "his.txt": "old\n"})
        self.start("x")
        head = self.built("x")
        self.review("x", head)
        common.write(self.tree / "his.txt", "his\n")
        common.write(self.tree / "staged.txt", "his\n")
        common.git("add", "staged.txt")
        return head

    def whole(self, head):
        """`main`, the index and the files are as before the merge or as after it, and his work is as it was."""
        landed = common.git("rev-parse", "main:x/x.txt") == common.git("rev-parse", f"{head}:x/x.txt")
        self.assertEqual([common.git("status", "--porcelain").splitlines(), (self.tree / "x/x.txt").read_text(), (self.tree / "his.txt").read_text()],
                         [[" M his.txt", "A  staged.txt"], "x\n" if landed else "old\n", "his\n"])
        return landed

    def locks(self):
        found = (os.path.join(at, x) for at, _, some in os.walk(self.tree / ".git") for x in some)  # a git may be at work in it
        return sorted(os.path.relpath(x, self.tree).replace(os.sep, "/") for x in found if x.endswith(".lock"))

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
        with common.lock("merge"):  # its merge has to say "not now", and `kit drop` needs none of this: it was closed, and nobody came back for the rest
            self.assertEqual([self.tick(), self.tick(), self.state("x"), self.read("hook.txt")], [["merge:x not now"]] * 2 + ["merged", None])
        self.assertEqual(self.tick(), ["merge:x", "close:x", "close:-:x"])
        self.assertEqual([self.read("hook.txt"), self.read("x/merged.json")["after_error"]], ["x", None])

    @unittest.skipUnless(MERGES, "kit merge is not there")
    def test_a_tick_killed_while_it_merges(self):
        """One merge, whether it died before it, in it, or before the record of it; also where git had locked something. The next
        tick does it, or says for what it waits: a git of the killed one may be at work just then."""
        for after in (*WAITS, *HOLDS):
            with self.subTest(after=after):
                self.doCleanups()
                self.setUp()
                head = self.judged()
                if after in HOLDS:
                    self.held(after)
                one = self.go()
                if after in HOLDS:
                    self.until((self.work / "landing").is_file)
                else:
                    self.until(lambda: self.acts() or one.poll() is not None)
                    time.sleep(after)
                self.kill(one)
                if after in HOLDS and (HOLDS[after] or [""])[0] != "committed":
                    self.assertTrue(self.locks())
                self.put("slow", None)
                for _ in range(12):
                    did = self.tick()
                    self.assertFalse([x for x in did if "failed" in x], self.acts())
                    if not (waits := [x for x in did if "not now" in x]):
                        break
                self.assertEqual([waits, self.whole(head), self.locks()], [[], True, []], self.acts())
                self.done_with(head)

    @selftest.by_itself
    @unittest.skipUnless(MERGES, "kit merge is not there")
    def test_a_lock_that_stays_beside_a_git_of_another_project(self):
        """Nobody can say whose the lock is while any git of this machine lives that was there before it was seen. The batch was
        closed all the same, with its branch and the lock left for good."""
        head = self.judged()
        self.held("it deletes the ref")
        one = self.go()
        self.until((self.work / "landing").is_file)
        self.kill(one)
        self.put("slow", None)
        there, other = self.locks(), subprocess.Popen(["git", "hash-object", "--stdin", "--path=elsewhere"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
        try:
            self.until(lambda: any("--path=elsewhere" in common.read(x) for x in self.gits.iterdir()))
            did = self.tick()  # `kit merge` may still have its own end to come to, and waits for the same git
            self.assertEqual([did[-1], "close:x" in did, self.locks(), self.state("x")], ["merge:x not now", False, there, "merged"])
            self.kit("drop", "x", code=3)  # the tick asks for no close yet: that one refuses beside the lock too, whoever asks
            self.assertEqual([self.locks(), self.state("x")], [there, "merged"])
        finally:
            other.communicate(b"")
        self.assertEqual([self.tick()[-2:], self.locks()], [["close:x", "close:-:x"], []])
        self.done_with(head)

    def done_with(self, head, told=()):
        last = [self.tick() for _ in range(3)][-1]
        self.assertEqual([last, self.stopped(), self.news(), self.said(), self.state("x")], [[], {}, ["Merged: x (x)"], [*told], "closed"])
        self.assertEqual(common.git("log", "--format=%s", "main").splitlines().count("x"), 1)
        self.assertEqual([self.read("x/merged.json")[k] for k in ("head", "by")], [head, "kit"])
        self.assertEqual([self.whole(head), (self.wt / "x").exists()], [True, False])

    @selftest.by_itself
    @unittest.skipUnless(MERGES, "kit merge is not there")
    def test_a_tick_killed_whose_git_lives_on(self):
        """However old its locks look, no tick takes them, and none fails: it goes on once that git has ended."""
        for at in "it writes the ref", "files", "main":
            with self.subTest(at):
                self.doCleanups()
                self.setUp()
                head = self.judged()
                self.held(at)
                one = self.go()
                self.until((self.work / "landing").is_file)
                self.kill(one, "but git")
                there = self.locks()
                self.assertTrue(there)
                for name in there:
                    os.utime(self.tree / name, (1, 1))
                self.assertEqual([self.tick(), self.locks()], [["merge:x not now"], there], self.acts())
                self.assertRegex(next(v["what"] for k, v in self.acts().items() if k.startswith("merge:x")), r"process \d+.*(rm \"|kill \d+)")
                self.age(16)
                self.tick()
                told, = self.said()
                self.assertEqual((" rm \"" in told or " kill " in told, "commit it" in told), (True, False), told)
                self.put("slow", None)
                self.until(lambda: not self.locks())
                self.until(lambda: "merge:x" in self.tick())
                self.done_with(head, [told])


del Project
if __name__ == "__main__":
    unittest.main()