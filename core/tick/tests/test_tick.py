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
from world import HERE, World, ago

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
    def state(self, **more):
        self.put("kit/state.json", {**self.read("kit/state.json"), **more})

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

    def test_a_message_that_never_arrives_is_tried_twice_and_then_stands_on_the_page(self):
        self.batch("a", "asking")
        self.sessions({"coordinator": {}})
        tries, errors = [], []
        with mock.patch.object(fake, "send", lambda sid, text, key: tries.append(text)):
            for _ in range(5):
                self.tick()
                errors.append(self.read("kit/state.json")["last_error"])
        self.assertEqual(len(tries), 2, tries)
        self.assertIn("test_old", errors[-1])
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


class Reds(unittest.TestCase):
    def test_one_test_red_on_two_machines_is_named_once_with_both_logs(self):
        result = json.loads((HERE / "gate-red.json").read_text(encoding="utf-8"))
        result["parts"].append({**result["parts"][0], "log": ".work/ci/x/second.log"})
        with mock.patch.object(common, "main_tree", lambda: HERE):
            tests, logs = facts.reds(result)
        self.assertEqual((tests, len(logs)), (["unit"], 2))


class RealCommand(unittest.TestCase):
    def test_the_line_and_the_mark_of_a_command(self):
        """`kit` runs the command itself: its refusal or last line, its code, and `KIT_TICK` set."""
        for body, wanted in (
                ("print('x'); print('MERGED a', os.environ['KIT_TICK'])", (0, "MERGED a 1")),
                ("print('NOT NOW a: y'); print('noise', file=sys.stderr); sys.exit(3)", (3, "NOT NOW a: y")),
                ("print('gate: no; fix: z', file=sys.stderr); sys.exit(1)", (1, "gate: no; fix: z")),
                ("print('QUEUED a: y'); print('noise', file=sys.stderr)", (0, "QUEUED a: y")),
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
