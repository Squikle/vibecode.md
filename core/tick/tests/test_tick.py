"""The rules, as cases (cases.json: records and sessions in, acts out), and what holds for every rule: an act is done
once, a killed tick does it later, one broken rule stops only itself."""
import contextlib
import importlib
import io
import json
import os
import sys
import time
import types
import unittest
from unittest import mock

import common
from engine import fake
from tick import cli, facts, run
from roles import roles
from tick.rules import close
from watch import cli as watch_cli, noted
from world import HERE, World, age, ago

CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))


class Cases(World):
    def test_cases(self):
        for case in CASES:
            with self.subTest(case["name"]):
                self.doCleanups()
                self.setUp()
                for n, step in enumerate(case["steps"]):
                    self.step(f"{case['name']}, step {n + 1}", step)

    def step(self, name, step):
        if "age" in step:
            self.age(step["age"])
        for batch, how in step.get("batches", {}).items():
            self.batch(batch, **how)
        if "tip" in step:
            self.ref("heads/a", step["tip"])
        if "mode" in step:
            state = self.read("kit/state.json")
            self.put("kit/state.json", {**state, "mode": {**state["mode"], **step["mode"]}})
        if "settings" in step:
            self.settings(step["settings"])
        if "origin" in step:
            self.ref("remotes/origin/main", step["origin"])
        if "main" in step:
            self.main(step["main"])
        if "red" in step:
            red = json.loads((HERE / "gate-red.json").read_text(encoding="utf-8"))
            self.put(f"ci/{step['red'][:-1]}:8>.json", {**red, "sha": step["red"]})
            self.main({"done": [{"head": step["red"], "base": "<m1>", "verdict": "NEW-RED", "at": "-1m"}]})
        for path, what in step.get("put", {}).items():
            self.put(path, what)
        if "drop" in step:
            self.put(step["drop"], None)
        if "sessions" in step:
            self.sessions(step["sessions"])
        if "away" in step:
            self.put("kit/fake.json", {**self.read("kit/fake.json"), "away": step["away"]})
        if "gap" in step:
            self.put("kit/state.json", {**self.read("kit/state.json"), "last_ok": ago(step["gap"])})
        if "resume" in step:
            with contextlib.redirect_stdout(io.StringIO()):
                run.resume(step["resume"])
        self.answers = step.get("answers", self.answers)
        self.free = step.get("free", self.free)
        hold = common.lock(self.fill(step["hold"])) if "hold" in step else contextlib.nullcontext()
        with hold:
            calls, out = self.tick()
        wanted = self.fill(step["acts"])
        same = len(calls) == len(wanted) and all(self.fits(w, c) for w, c in zip(wanted, calls))
        self.assertTrue(same, f"{name}\nwanted {wanted}\ngot    {json.dumps(calls, indent=1)}\n{out}")
        state = self.read("kit/state.json")
        if "stopped" in step:
            self.assertEqual({k: v["state"] for k, v in state["stopped"].items()}, step["stopped"], name)
        if "page" in step:
            pages = [a["what"] for k, a in state["acts"].items() if k.endswith(":page")]
            self.assertEqual(len(pages), step["page"], (name, pages))
        if "error" in step or not self.answers:
            wanted = step.get("error")
            self.assertTrue(wanted in state["last_error"] if wanted and state["last_error"] else wanted == state["last_error"],
                            (name, state["last_error"]))

    @staticmethod
    def fits(wanted, call):
        if wanted.startswith("kit "):
            return call.startswith(wanted)
        who, text = wanted.split(": ", 1)
        return call.startswith(f"{who}: ") and text in call


class Ticks(World):
    def test_what_was_sent_to_the_builder_wakes_it(self):
        """It was told a moment ago and has not begun yet: no second word before its quarter of an hour is over."""
        self.batch("a", state="red", since=20)
        self.sessions({"builder a": {"idle": 40}})
        self.assertIn("GATE RED", self.tick()[0][0])
        for later, said in (3, []), (13, ["kit spawn builder a --note Batch a is still red"]):
            self.sessions({"builder a": {"idle": 60}})
            self.age(later)
            self.assertEqual([x.partition(". ")[0] for x in self.tick()[0]], said)

    def test_only_who_owes_the_step_was_woken_for_it(self):
        """The builder corrected its report after the hand-in and ended its turn. The start of the reviewer, or its reminder, counted as
        a waking of the builder, and the reviewed job stood still for a quarter of an hour (a real run, 2026-12-25)."""
        for reminded in (False, True):
            with self.subTest(reminded=reminded):
                self.doCleanups()
                self.setUp()
                self.batch("a", state="checking", since=20)
                self.assertEqual(self.tick()[0], ["kit spawn reviewer a"])
                self.sessions({"builder a": {"idle": 40}, "reviewer a": {"idle": 16}})
                if reminded:
                    self.age(16)
                    self.assertIn("still checking", self.tick()[0][0])
                self.batch("a", state="mergeable", since=40, ready={"report": "as it was handed in"})
                self.put("a/report.md", "one number corrected")
                os.utime(self.work / "a/report.md", (time.time() - 40 * 60,) * 2)
                self.age(3)
                calls = self.tick()[0]
                self.assertEqual([x.partition(". ")[0] for x in calls], ["kit spawn builder a --note Batch a is still building"])

    def test_the_first_tick_says_from_when_the_owners_words_count(self):
        """A project's first shortening may come weeks later: what was open by then is not too old for it."""
        path = common.work() / "kit/kinds.json"
        path.unlink(missing_ok=True)
        self.tick()
        since = common.read(path)["since"]
        self.assertLess(abs((time.time() - facts.seconds(since)) / 86400 - 7), .1)
        older = {**common.read(path), "since": "2026-01-02T10:00:00"}
        common.write(path, older)
        self.tick()
        self.assertEqual(common.read(path), older)

    def test_settings_that_keep_the_chats_shut_ask_once_on_the_page(self):
        world, asks = self.read("kit/fake.json"), lambda: [(a["done"], a["pick"], a["batch"]) for a in common.read(self.work / "kit/asks.json") or []]
        self.tick()
        self.assertEqual(asks(), [])
        self.put("kit/fake.json", {**world, "away": True, "unasked": [["a/opencode.json", [["shell", "x", "1"]]]]})
        for _ in range(3):
            self.assertEqual(self.tick()[0], [])  # nothing starts, and no chat is written to
            self.assertEqual(asks(), [(False, "not done", None)])
            self.assertEqual([a.get("holds") for a in common.read(self.work / "kit/asks.json")], ["Every chat of this project"])
        self.put("kit/fake.json", world)
        self.tick(), self.tick()
        self.assertEqual(asks(), [(True, "not done", None)])

    def state(self, **more):
        self.put("kit/state.json", {**self.read("kit/state.json"), **more})

    def test_who_waits_for_the_owner_is_left_alone_until_its_time(self):
        """Also for the longest wait, a day. Then it is reminded once more, whatever came before the question, and stopped only after that."""
        def mark():
            asks = self.read("kit/asks.json") if (self.work / "kit/asks.json").read_text(encoding="utf-8") != "{" else []
            return "".join(c for c in asks[0]["until"] if c.isdigit()) if asks else "-"

        def tick(idle=None, passed=0):
            if passed:                                      # the keys of a reminder and of the pick name that time too, so they move along
                old, state = mark(), self.work / "kit/state.json"
                self.age(passed)
                state.write_text(state.read_text(encoding="utf-8").replace(f"{old}\"", f"{mark()}\""), encoding="utf-8")
            if idle is not None:                            # else a day later the engine lists neither of them
                self.sessions({"coordinator": {}, "builder a": {"idle": idle}})
            return [c.partition(" --note")[0].partition(" stands")[0] for c in self.tick()[0]]
        reminded, stopped = ["kit spawn builder a"], ["to coordinator: Batch a stopped: still building, and its builder"]
        for wait, before, ends in ((30, False, "alone"), (30, True, "alone"), (1440, False, "alone"), (1440, True, "alone"), (60, True, "answered"), (60, False, "damaged")):
            with self.subTest(wait=wait, before=before, ends=ends):
                self.batch("a", "building", since=60)
                self.state(acts={}, stopped={})
                self.put("kit/asks.json", None)
                if before:
                    self.assertEqual(tick(idle=2), reminded)
                one = {"n": 1, "batch": "a", "by": fake.session_id("builder", "a"), "ask": "How far?", "pick": "x", "at": ago(3), "until": ago(-wait), "answer": None, "done": False}
                self.put("kit/asks.json", [one])
                self.assertEqual([tick(idle=2), tick(idle=22, passed=20)], [[], []])
                if ends == "alone":
                    self.assertEqual(tick(passed=wait - 25), [])            # five minutes before its time
                    self.assertEqual([x[:39] for x in tick(idle=wait, passed=7)], ["to builder a: No answer to question 1 of"[:39]])  # rule `ask`
                    self.assertEqual(tick(idle=3, passed=5), reminded)
                elif ends == "answered":
                    self.put("kit/asks.json", [{**self.read("kit/asks.json")[0], "done": True, "closed_at": ago(0)}])
                    self.assertEqual(tick(), [])                            # the answer has only just gone to its chat
                    self.assertEqual(tick(idle=3, passed=5), reminded)
                else:
                    (self.work / "kit/asks.json").write_text("{", encoding="utf-8")
                    self.assertEqual((tick(), self.code), (reminded, 0))
                self.assertEqual((tick(idle=0), self.read("kit/state.json")["stopped"]), ([], {}))
                self.assertEqual(tick(idle=3, passed=5), stopped)

    def test_an_open_question_hides_only_who_waits_for_it(self):
        one = {"n": 1, "batch": "a", "by": fake.session_id("builder", "a"), "ask": "How far?", "pick": "x", "at": ago(50), "until": ago(-900), "answer": None, "done": False}
        for name, more, builder, alone in (("it waits", {}, {"idle": 40}, True), ("its chat is closed", {}, {"idle": 40, "closed": True}, False), ("its chat is gone", {}, None, False),
                                           ("about a job that is merged", {"batch": "m"}, {"idle": 40}, False),
                                           ("a far year breaks no rule", {"until": "9999-12-31T23:59:59"}, {"idle": 40}, True)):
            with self.subTest(name):
                self.batch("m", "closed", since=45, head="<m2>")
                self.batch("a", "building", since=60)
                self.state(acts={}, stopped={})
                self.put("kit/asks.json", [{**one, **more}])
                self.sessions({"coordinator": {}, **({"builder a": builder} if builder else {})})
                self.assertEqual([c.partition(" --note")[0] for c in self.tick()[0] if "builder a" in c], [] if alone else ["kit spawn builder a"])
                self.assertIsNone(self.read("kit/state.json")["last_error"])
        for state in ("red", "changes"):                    # it asked, handed in, and is told what to mend: that ends its wait
            with self.subTest(state):
                self.batch("a", state, since=60)
                self.state(acts={}, stopped={})
                self.put("kit/asks.json", [one])
                for passed, does in ((0, "to builder a"), (40, "kit spawn builder a")):
                    self.sessions({"coordinator": {}, "builder a": {"idle": 1}})
                    self.age(passed) if passed else None
                    self.assertEqual([c[:len(does)] for c in self.tick()[0] if "builder a" in c], [does])
        self.batch("a", "building", since=60)
        self.state(acts={}, stopped={"a": {"mark": self.sha["a2"], "state": "building", "why": "x", "at": ago(5)}})
        self.put("kit/asks.json", [one])
        with contextlib.redirect_stdout(io.StringIO()):
            run.resume("a")
        self.assertIn("taken_at", self.read("kit/asks.json")[0])

    def test_a_tick_killed_after_it_saved_the_key_acts_later(self):
        self.batch("a", "mergeable")
        with mock.patch.object(run.Tick, "do", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.tick()
        key = f"merge:a:{self.sha['a2']}"
        self.assertFalse(self.read("kit/state.json")["acts"][key]["done"])
        self.assertEqual(len(self.tick()[0]), 1)
        self.assertTrue(self.read("kit/state.json")["acts"][key]["done"])

    def test_a_message_killed_on_its_way_arrives_once(self):
        self.batch("a", "red")
        self.sessions({"builder a": {}})
        do = run.Tick.do

        def killed(*args):
            do(*args)
            raise KeyboardInterrupt
        with mock.patch.object(run.Tick, "do", killed), self.assertRaises(KeyboardInterrupt):
            self.tick()
        with mock.patch.object(facts, "reds", return_value=([], ["another.log"])):  # and in other words by now
            self.tick()
        self.assertEqual([len(m) for m in self.read("kit/fake.json")["messages"].values()], [1])
        self.assertEqual([act["done"] for act in self.read("kit/state.json")["acts"].values()], [True])

    def test_only_a_broken_main_goes_into_a_turn_of_the_coordinator(self):
        self.sessions({"coordinator": {"busy": True}, "builder a": {}})
        chief, builder = "ses_coordinator", fake.session_id("builder", "a")
        for key, to, waits in (
                ("breaker:main:<a2>:red:1", chief, False), ("breaker:main:unread:record", chief, True), ("breaker:main:<a2>:lost", chief, True), ("breaker:main:-:not-now", chief, True),
                ("breaker:a:<a2>:red:7", chief, True), ("breaker:a:<a2>:idle", chief, True), ("watch:main-red:1", chief, True), ("error:-:breaker:main:<a2>:red:1", chief, True), ("route:a:<a2>:red:7", builder, False)):
            with self.subTest(key):
                key = self.fill(key)
                b = types.SimpleNamespace(engine=fake, chat=chief)
                self.assertEqual(run.Tick().do(b, ("send", to, key), f"{key}@{ago(0)}", "main is broken, urgent"), (0, ""))
                last = self.read("kit/fake.json")["messages"][to][-1]
                self.assertEqual((last.get("later", False), last["by"]), (waits, key.split(":")[0]))

    def test_that_nothing_can_be_made_to_wait_is_a_problem_of_the_kit(self):
        self.sessions({"coordinator": {"busy": True}})
        tick, b = run.Tick(), types.SimpleNamespace(engine=fake, chat="ses_coordinator")
        self.assertEqual((tick.do(b, ("tell", "x"), "watch:x:1@1", "x"), tick.errors), ((0, ""), {}))
        with mock.patch.object(fake, "who", side_effect=common.Refused("no database", "x")):
            self.assertEqual(tick.do(b, ("tell", "y"), "watch:x:2@1", "y"), (0, ""))
        self.assertIn("no database", tick.errors["error:-:later"])
        self.assertEqual(len(self.read("kit/fake.json")["messages"]["ses_coordinator"]), 2)

    def test_the_rules_themselves_say_which_is_which(self):
        self.batch("a", "gate-lost")
        self.put("kit/state.json", {**self.read("kit/state.json"), "acts": {self.fill("regate:a:<a2>"): {"at": ago(5), "done": True, "tries": 1, "not_now": None, "what": "x", "state": "gate-lost"}}})
        red = json.loads((HERE / "gate-red.json").read_text(encoding="utf-8"))
        self.put("ci/<m2:8>.json", {**red, "sha": "<m2>"})
        self.main({"done": [{"head": "<m2>", "base": "<m1>", "verdict": "NEW-RED", "at": "-1m"}]})
        self.tick()
        got = {m["text"].split(" at ")[0].split(":")[0]: m.get("later", False) for m in self.read("kit/fake.json")["messages"]["ses_coordinator"]}
        self.assertEqual(got, {"main is red": False, "Batch a stopped": True})

    def test_a_second_tick_leaves_a_note_and_the_running_one_looks_again(self):
        note = self.work / "kit" / "again"
        seen, full_look = [], run.Tick.full_look

        def look(tick):
            seen.append(1)
            if len(seen) == 1:
                common.write(note, "")  # written while the first pass runs
            return full_look(tick)
        with mock.patch.object(run.Tick, "full_look", look):
            self.tick()
        self.assertEqual((len(seen), note.exists()), (2, False))
        self.batch("a", "mergeable")
        with common.lock("tick"):
            calls, out = self.tick()
        self.assertEqual((calls, out.split()[1], self.code, note.exists()), ([], "busy:", 0, True))
        for late, handed in ((run.ROUNDS - 1, 0), (run.ROUNDS, 1)):  # rounds at whose end another note comes
            with self.subTest(late=late):
                ends, tick = iter([True] * late), run._tick

                def round_(again):
                    code = tick(again)
                    if next(ends, False):
                        common.write(note, "")
                    return code
                with mock.patch.object(run, "_tick", round_), mock.patch.object(run, "_again") as fresh:
                    self.tick()
                self.assertEqual((fresh.call_count, note.exists()), (handed, bool(handed)))

    def test_a_broken_rule_stops_only_itself_and_is_told_once(self):
        self.batch("a", "mergeable")
        self.sessions({"coordinator": {}})
        broken = types.SimpleNamespace(look=mock.Mock(side_effect=ZeroDivisionError("x")))
        with mock.patch.dict(sys.modules, {"tick.rules.route": broken}):
            first, second = self.tick()[0], self.tick()[0]
        self.assertEqual([c.split(":")[0] for c in first], [f"kit merge a --head {self.sha['a2']}", "to coordinator"])
        self.assertEqual(second, [])
        state = self.read("kit/state.json")
        self.assertIn("rule route: ZeroDivisionError", state["last_error"])
        self.assertGreaterEqual(state["last_ok"], ago(0.5))

    def test_a_problem_of_the_kit_is_told_again_until_it_is_over_or_quiet(self):
        """By the tick itself, for the rule that broke may be the watch. All that still stand are in one message."""
        self.sessions({"coordinator": {}})
        copy, follow = "the copy of the notes came to nothing 3 times in a row", []

        def said(minutes):
            got = []
            for step in [20] * (minutes // 20) + [minutes % 20]:  # an error is a new one after an hour in which no tick saw it
                age(self.work, step)
                got += self.tick()[0]
            return [x.removeprefix("to coordinator: ") for x in got]
        broken = types.SimpleNamespace(look=mock.Mock(side_effect=ZeroDivisionError("DB_PASSWORD=Zebr1aGnu4")))
        due = mock.Mock(return_value=copy)
        with mock.patch.object(run.backup, "due", due), mock.patch.object(run.follow, "due", lambda: follow), mock.patch.dict(sys.modules, {"tick.rules.watch": broken}):
            self.state(mode={"all": "live"})
            first = said(0)
            self.assertEqual(sorted(x.split("[")[0] + x.split("] ")[1].split(":")[0].split("\n")[0] for x in first), [f"The kit has a problem: {x}" for x in ("rule watch", copy)])
            self.assertNotIn("Zebr", str(first) + "".join(x.read_text(encoding="utf-8") for x in (self.work / "kit").iterdir() if x.is_file()))
            key, = {x.split("[")[1].split("]")[0] for x in first if copy in x}
            self.assertEqual([said(60), said(50)], [[], []])
            again, = said(20)
            self.assertRegex(again, rf"^The kit still has a problem:\n- \[kit-.*\n- \[kit-.*\nWhat still stands comes again every 2 hours. Seen to: kit watch quiet <key>")
            follow.append(("notes", "no room"))
            self.assertEqual([len(said(60)), said(40)], [1, []])
            with contextlib.redirect_stdout(io.StringIO()):
                watch_cli.main(["watch", "quiet", key, "--until", "+5d", "--why", "the disk of the copies is away"])
            again, = said(20)
            self.assertEqual((again.count("- [kit-"), key in again), (2, False))  # the new one with it, though it was told an hour ago
            follow.clear()
            with mock.patch.dict(sys.modules, {"tick.rules.watch": types.SimpleNamespace(look=lambda *_: [])}):
                self.assertEqual([said(140), said(140)], [[], []])
                age(self.work, 600), self.state(last_ok=ago(600))  # the machine slept, and a mark holds all the same
                self.assertEqual([self.tick()[0], said(130)], [[], []])
                due.return_value = None
                self.assertEqual(said(80), [])
                noted.change(lambda s: s["quiet"][0].update(at="2026-01-01T00:00"))  # it was marked long before this one began
                due.return_value = copy
                self.assertIn(copy, *said(0))
                due.return_value = None
                self.assertEqual([said(140), self.read("kit/state.json")["last_error"]], [[], None])

    def test_a_message_that_never_arrives_is_tried_twice_and_then_stands_on_the_page(self):
        self.batch("a", "mergeable")
        (self.work / "a/ready.json").write_text("{", encoding="utf-8")
        self.sessions({"coordinator": {}})
        tries, errors = [], []
        with mock.patch.object(fake, "send", lambda sid, text, key, **_: tries.append(text)):
            for _ in range(5):
                self.tick()
                errors.append(self.read("kit/state.json")["last_error"])
        self.assertEqual(len(tries), 2, tries)
        self.assertIn("ready.json", errors[-1])
        self.batch("a", "mergeable")
        self.tick()
        self.assertIsNone(self.read("kit/state.json")["last_error"])

    def test_a_line_of_the_page_changes_with_its_words(self):
        """At midnight "23:10" becomes a time of yesterday."""
        words = ["message of 23:10", "message of 2026-12-21 23:10"]
        rule = types.SimpleNamespace(look=lambda *_: [{"key": "silent:s:m:page", "what": words[0], "act": None}])
        with mock.patch.dict(sys.modules, {"tick.rules.silent": rule}):
            for word in list(words):
                self.tick()
                self.assertEqual(self.read("kit/state.json")["acts"]["silent:s:m:page"]["what"], word)
                words.pop(0) if words[1:] else None

    def test_a_look_that_fails_is_told_and_the_tick_does_not_call_itself_well(self):
        self.sessions({"coordinator": {}})
        before = self.read("kit/state.json")["last_ok"]
        with mock.patch.object(facts.state, "batches", side_effect=OSError("disk")):
            calls, _ = self.tick()
        self.assertEqual((len(calls), self.code), (1, 2))
        self.assertIn("OSError: disk", calls[0])
        self.assertEqual(self.read("kit/state.json")["last_ok"], before)

    def test_queued_batches_are_judged_by_the_records_already_read(self):
        """Ten queued ones cost ten more readings of everything once: 14 s."""
        for n in range(3):
            self.batch(f"q{n}", "queued", since=9 - n)
        b = facts.fill(facts.look(run._record(), time.time()))
        with mock.patch.object(facts.state, "batches", side_effect=AssertionError("read again")):
            items = importlib.import_module("tick.rules.open").look(b, b.engine, b.now)
        self.assertEqual([item["act"][2] for item in items], ["q0", "q1", "q2"])

    def test_no_rule_is_live_before_someone_says_so(self):
        self.batch("a", "mergeable")
        self.state(mode={})
        self.assertEqual(self.tick()[0], [])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["tick", "mode", "merge", "live"]), 0)
        self.assertEqual(len(self.tick()[0]), 1)
        self.assertEqual([run.mode("merge"), run.mode("open")], ["live", "off"])

    def test_a_closed_batch_leaves_no_key_but_that_it_was_told(self):
        self.batch("a", "merged", since=20)
        self.answers = {"drop": (0, "DROPPED a", {"a/closed.json": {"id": "a", "as": "merged", "at": "-0m"}})}
        self.assertEqual(self.tick()[0][0], "kit drop a")
        self.assertEqual(list(self.read("kit/state.json")["acts"]), [f"close:-:a:{self.sha['a2']}"])
        self.age(3000)
        self.assertEqual([self.tick()[0], self.read("kit/state.json")["acts"]], [[], {}])

    def test_a_message_of_merges_that_was_given_up(self):
        """The others that stood in it are told by the next one, once."""
        for name, head in (("x", "<a1>"), ("y", "<a0>")):
            self.batch(name, "closed", 5, head=head)
        with mock.patch.object(common.engine(), "send", lambda *_, **__: False):
            self.tick(), self.tick()
        said = [self.tick()[0] for _ in range(3)]
        self.assertEqual([len(x) for x in said], [1, 0, 0], said)
        self.assertIn("Merged: y (y)", said[0][0])

    def test_a_table_of_roles_that_kit_spawn_refuses_is_told_once_and_stops_nothing(self):
        """Else each batch fails twice at its next session and stops. All goes on by itself once the file is right."""
        kits = {name: common.read(roles.HERE / name) for name in ("roles.json", "models.json")}
        alone = {"roles": {k: {**v, "default": False} for k, v in kits["roles.json"]["roles"].items()}}
        mine = {"model": "opus-5.6", "edit": [".work/**"], "on": "checking"}
        for kit, project, why, told in (
                (None, {}, "roles.json", 0), ("{", {}, "roles.json", 0), ({"reviewer": {}}, {}, "roles.json", 0),
                ({"roles": {"reviewer": 1}}, {}, "roles.json", 0), (alone, {}, "default", 0),
                (kits["roles.json"], {"roles": ["judge"]}, "kit.json", 1),
                (kits["roles.json"], {"roles": {"reviewer": {"edit": ["x/"]}}}, 'cannot set "edit"', 1),
                (kits["roles.json"], {"roles": {"notes": mine}}, "notes: a project cannot set on", 1)):
            with self.subTest(why, project=project), mock.patch.object(roles, "HERE", self.work / "roles"):
                self.batch("a", "checking")
                self.batch("b", "queued")
                self.sessions({"coordinator": {}})
                for name, what in {**kits, "roles.json": kit}.items():
                    self.put(f"roles/{name}", what)
                self.settings(project)
                self.state(acts={}, last_error=None)
                with self.assertRaises(common.Refused) as no:
                    roles.table(self.checkout)
                self.answers = {"status": (1, f"gate: kit roles gen: {no.exception}; fix: repair it")}  # it reads them too
                calls = []
                for _ in range(4):
                    calls += self.tick()[0]
                    self.assertEqual(self.read("kit/state.json")["last_error"], f"the table of roles cannot be used: {no.exception}")
                    self.age(20)
                self.assertEqual([why in call and call.startswith("to coordinator: ") for call in calls], [True] * told)
                self.assertEqual(self.read("kit/state.json")["stopped"], {})
                self.answers = {}
                self.put("roles/roles.json", kits["roles.json"])
                self.settings({"roles": {"reviewer": {"deny": ["websearch"]}}})
                self.assertEqual(self.tick()[0], ["kit start b", "kit spawn reviewer a"])
                self.assertIsNone(self.read("kit/state.json")["last_error"])

    def test_wrong_words_are_refused(self):
        for argv, code in ((["tick"], 2), (["tick", "once", "x"], 2), (["tick", "mode", "merge", "shadow"], 2),
                           (["tick", "mode", "nothing", "live"], 2), (["tick", "resume", "a"], 1)):
            with self.subTest(argv), self.assertRaises(common.Refused) as refused:
                cli.main(argv)
            self.assertEqual(refused.exception.code, code)


class Days(unittest.TestCase):
    """A time alone reads as one of today."""
    SENT = "2026-12-21T23:10:00"

    def seen(self, now, acts):
        b = facts.Batches({"acts": acts, "stopped": {}}, facts.seconds(now))
        b.sessions = {"s": {"id": "s", "title": "x", "ours": False, "parent": None, "closed": False, "busy": False,
                            "idle_since": self.SENT, "failed": None}}
        b.engine = types.SimpleNamespace(messages=lambda sid, since: [
            {"id": "m", "at": self.SENT, "who": "owner", "text": "?", "tools": [], "aborted": False, "failed": None}])
        return importlib.import_module("tick.rules.silent").look(b, b.engine, b.now)

    def test_a_message_of_another_day_is_named_with_its_date(self):
        told = {"silent:s:m": {"at": self.SENT, "done": True, "tries": 1, "not_now": None, "what": ""}}
        for now, acts, said in (("2026-12-21T23:20:00", {}, "message at 23:10 got"),
                                ("2026-12-22T00:05:00", {}, "message at 2026-12-21 23:10 got"),
                                ("2026-12-21T23:59:00", told, "message of 23:10 in"),
                                ("2026-12-22T09:00:00", told, "message of 2026-12-21 23:10 in")):
            with self.subTest(now):
                item, = self.seen(now, acts)
                self.assertIn(said, item["act"][2] if item["act"] else item["what"])

    def test_so_is_a_wait_since_another_day(self):
        wait = {"at": self.SENT, "done": False, "tries": 0, "not_now": self.SENT, "what": "a file is open", "state": "merged"}
        b = facts.Batches({"acts": {"close:a:x": wait}, "stopped": {}}, facts.seconds("2026-12-22T00:05:00"))
        b.append({"id": "a", "mark": "x", "state": "merged"})
        self.assertIn("since 2026-12-21 23:10:", next(iter(facts.held(b).values()))[1])

    def test_the_end_of_a_merge_that_waits_is_named_and_holds_its_close_while_a_tick_comes_back_for_it(self):
        begun = {"at": self.SENT, "done": False, "tries": 0, "not_now": self.SENT, "what": "a git is at work", "state": "merged"}
        for name, mode, act, owed, closes, named in (
                ("it said not now", "live", begun, "after_merge has not ended", False, True), ("the tick died in it", "live", {**begun, "not_now": None}, "after_merge has not ended", False, False),
                ("done, its hook failed", "live", {**begun, "done": True, "not_now": None}, "after_merge: OSError: x", True, False), ("nothing is owed", "live", begun, None, True, True),
                ("given up", "live", {**begun, "tries": 2, "not_now": None}, "after_merge has not ended", True, False), ("the owner's own", "live", None, "after_merge has not ended", True, False),
                ("the rule is off", "off", begun, "after_merge has not ended", True, True)):
            with self.subTest(name), mock.patch.object(run, "mode", lambda rule: mode):
                b = facts.Batches({"acts": {"merge:a:x": act} if act else {}, "stopped": {}}, facts.seconds("2026-12-22T00:05:00"))
                b.append({"id": "a", "mark": "x", "state": "merged", "head": "x", "merged": {"at": self.SENT, "after_error": owed}})
                self.assertEqual([[x["key"] for x in close._due(b, b.now)], [*facts.held(b)]], [["close:a:x"] * closes, ["breaker:a:x:not-now-merge"] * named])

    def test_commit_it_is_said_only_where_there_is_something_to_commit(self):
        for why, said in (("open edits in m: x", True), ("open edits in m: x. Only line ends differ in y", True),
                          ("only line ends differ in y", False), ("git is at work in m", False)):
            with self.subTest(why):
                act = {"at": self.SENT, "done": False, "tries": 0, "not_now": self.SENT, "what": f"NOT NOW a: {why}", "state": "mergeable"}
                b = facts.Batches({"acts": {"merge:a:x": act}, "stopped": {}}, facts.seconds("2026-12-22T00:05:00"))
                b.append({"id": "a", "mark": "x", "state": "mergeable"})
                with mock.patch.object(facts, "may_merge", lambda *_: True):
                    self.assertEqual("commit it" in facts.held(b)["breaker:main:-:not-now"][1], said)


class Reds(unittest.TestCase):
    def test_one_test_red_on_two_machines_is_named_once_with_both_logs(self):
        result = json.loads((HERE / "gate-red.json").read_text(encoding="utf-8"))
        result["parts"].append({**result["parts"][0], "log": ".work/ci/x/second.log"})
        with mock.patch.object(common, "home", lambda: HERE):
            tests, logs = facts.reds(result)
        self.assertEqual((tests, len(logs)), (["unit"], 2))


class Merged(World):
    def test_a_long_list_of_removed_tests_fits_into_one_command(self):
        """300 whys in each of 4 batches, and 100 wishes; none hides that another one lost tests too."""
        now, long = time.time(), "\u0436" * 200
        b = facts.Batches({"acts": {}, "stopped": {}}, now)
        b += [{"id": x, "mark": "1", "title": f"Title {x}", "state": "closed", "since": facts.iso(now), "batch": None,
               "closed": {"as": "merged"}, "merged": {"untested": [f"{n} {long}" for n in range(300)], "notes": [long * 2] * 5}} for x in "abcd"]
        for x in "abcd":
            common.write(self.work / x / "unread.json", {"head": "1", "error": long, "words": long})
            common.write(self.work / x / "asks.md", "".join(f"## {n}. 2026-01-02 10:00\n\n> {long}\n\n" for n in range(1, 101)))
            common.write(self.work / x / "report.md", "## Asked\n" + "".join(f"- {n}: {'went on' if n > 50 else f'not done because {long}'}\n" for n in range(1, 101)))
        text = close.look(b, None, now)[0]["what"]
        self.assertLess(len(json.dumps(text)), 24000)
        self.assertIn("10 more under notes in the closed.json of each", text)
        self.assertEqual([text.count(f"{more} more in .work/{x}/asks.md") for x, more in (("a", 45), ("b", 48), ("c", 50), ("d", 50))], [2] * 4)
        for x, more in ("a", 295), ("b", 295), ("c", 300), ("d", 300):
            self.assertRegex(text, f"Title {x}: .*{more} more in .work/{x}/closed.json")

    def test_no_wish_that_was_not_done_goes_in_unsaid(self):
        now = time.time()
        b = facts.Batches({"acts": {}, "stopped": {}}, now)
        b += [{"id": "a", "mark": "1", "title": "Title a", "state": "closed", "since": facts.iso(now), "batch": None, "closed": {"as": "merged"}, "merged": {}}]
        common.write(self.work / "a/asks.md", "".join(f"## {n}. 2026-01-02 10:00{by}\n\n> {text}\n\n" for n, by, text in (
            (1, "", "Paint it"), (2, "", "Shut it"), (3, ", replaced by 4", "In red"), (4, "", "In blue"), (5, "", "Good, go on"), (6, "", "Good, " * 30 + "and make it blue"))))
        common.write(self.work / "a/unread.json", {"head": "1", "error": "the data moved", "words": "the owner: nothing more"})
        common.write(self.work / "a/report.md", "## Asked\n- 1, 4: done, x\n- 2: not done because it rains\n- 5, 6: went on\n")
        text = close.look(b, None, now)[0]["what"]
        self.assertIn("not done, and why. Title a: Shut it: not done because it rains; In red: replaced by 4 The builder took", text)
        self.assertRegex(text, r'it is not done\. Title a: "Good, go on"; "Good, [^"]*\.\.\." \(whole: number 6 in asks\.md\) Merged though')
        self.assertTrue(text.endswith("instead was said: Title a: the owner: nothing more (the data moved)"), text)
        self.assertNotIn("Paint it", text)
        common.write(self.work / "a/batch.json", {"id": "a", "title": "Title a", "branch": "a", "base": None, "tree": None, "touch": [], "at": ago(9)})
        chats = {role: fake.session_id(role, "a") for role in ("builder", "reviewer")}
        common.write(self.work / "kit/fake.json", {"commands": {"kit": "Look around."}, "sessions": [
            {"id": sid, "role": role, "batch": "a", "title": "t", "parent": None, "ours": True, "busy": False, "updated": ago(1)} for role, sid in chats.items()],
            "messages": {sid: [{"id": f"{role}{i}", "at": ago(minutes), "who": "owner", "text": text, "tools": []} for i, (minutes, text) in enumerate(
                ((20, "An older job"), (5, "Look around."), (4, f"Told to the {role}")))] for role, sid in chats.items()}})
        text = close.look(b, None, now)[0]["what"]
        self.assertIn('chat of the job; does one ask for something, it is not done. Title a: to its reviewer: "Told to the reviewer"; "Good, go on"', text)
        for other in ("An older job", "Look around", "to its builder"):  # what the builder was told has a number
            self.assertNotIn(other, text)
        world = common.read(self.work / "kit/fake.json")
        world["messages"][chats["reviewer"]][-1]["text"] = f"The key is sk-ant-{'api03-Zk3Qv9xT7bLm2Rw8Yp5Nc4Hd6Jf1Gs0'}. " + "Good, " * 20 + "and make it blue"
        common.write(self.work / "kit/fake.json", world)
        common.write(self.work / "a/unread.json", {"head": "2", "error": "x", "words": "of another commit"})
        text = close.look(b, None, now)[0]["what"]
        self.assertRegex(text, r'to its reviewer: "The key is <masked>[^"]*\.\.\." \(whole: `kit words a`\)')
        self.assertNotIn("of another commit", text)
        with mock.patch.object(fake, "owner_texts", side_effect=OSError("the data moved")):
            self.assertIn("typed into its other chats cannot be read (the data moved)", close.look(b, None, now)[0]["what"])

    def test_a_long_note_keeps_what_to_do(self):
        now = time.time()
        b = facts.Batches({"acts": {}, "stopped": {}}, now)
        b.append({"id": "a", "mark": "1", "title": "A", "state": "closed", "since": facts.iso(now), "batch": None, "closed": {"as": "merged"},
                  "merged": {"notes": ["its docs: Refused: " + "long " * 100 + "; once that is mended: kit merge a"]}})
        text = close.look(b, None, now)[0]["what"].partition("left to you: ")[2]
        self.assertRegex(text, r"^A: its docs: Refused: .*\.\.\..*; once that is mended: kit merge a$")
        self.assertEqual(len(text), 2 * close.WIDTHS[0])


class RealCommand(unittest.TestCase):
    def test_the_line_and_the_mark_of_a_command(self):
        """`kit` runs the command itself: its refusal or last line, its code, and `KIT_TICK` set."""
        for body, wanted in (
                ("print('x'); print('MERGED a', os.environ['KIT_TICK'])", (0, "MERGED a 1")),
                ("print('NOT NOW a: y'); print('noise', file=sys.stderr); sys.exit(3)", (3, "NOT NOW a: y")),
                ("print('gate: no; fix: z', file=sys.stderr); sys.exit(1)", (1, "gate: no; fix: z")),
                ("print('QUEUED a: y'); print('noise', file=sys.stderr)", (0, "QUEUED a: y")),
                ("print('KIT edited: x'); print('KIT the coding tool is closed: y'); print('KIT clock never ran since z: y'); sys.exit(1)", (1, "KIT edited: x")),
                ("sys.exit(2)", (2, "exit 2"))):
            with self.subTest(body), mock.patch.object(common, "kit_cmd", lambda: [
                    sys.executable, "-I", "-c", f"import os, sys\n{body}"]), \
                    mock.patch.object(common, "main_checkout", os.getcwd):
                self.assertEqual(run.kit(["check"]), wanted)

    def test_status_and_view_run_in_the_ticks_own_process_and_cannot_end_it(self):
        def ends(e):
            os.chdir(HERE.parent)
            raise e
        here = os.getcwd()
        for body, wanted in (
                (lambda argv: print("KIT edited: x") or 1, (1, "KIT edited: x")),
                (lambda argv: print("ok"), (0, "ok")),
                (lambda argv: ends(SystemExit(2)), (2, "SystemExit: 2")),
                (lambda argv: ends(ImportError("no part")), (2, "ImportError: no part")),
                (None, (2, "AttributeError: "))):
            with self.subTest(wanted), mock.patch.dict(sys.modules, {
                    "kit": types.SimpleNamespace(**({"main": body} if body else {}))}), \
                    mock.patch.object(common, "run", side_effect=AssertionError("a process")):
                code, line = run.kit(["view"])
                self.assertEqual((code, line[:len(wanted[1])], os.getcwd()), (*wanted, here))


del World  # else unittest runs the fixture as a test of its own
