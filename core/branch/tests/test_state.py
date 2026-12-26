"""state.py on a scratch project: records and git in, states out. The main tree and the main checkout are two folders,
and every look comes from a lane."""
import contextlib
import itertools
import json
import os
import shutil
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import common
from branch import state, steps
from scratch import DAY, HERE, Project

NOW = datetime.fromisoformat(f"{DAY}21:10:00").timestamp()
OTHER = "0" * 40


def at(clock: str) -> float:
    return datetime.fromisoformat(DAY + clock).timestamp()


class Looked(Project):
    def setUp(self):
        super().setUp()
        common.git("worktree", "add", "-q", "-b", "a", self.wt / "a", "main")
        os.chdir(self.wt / "a")
        self.old, self.head = self.commit("one"), self.commit("two")


class Batch(Looked):
    """One batch `a` whose records all say yes; a case changes some of them."""

    def result(self, kind="green", clock="21:05:00", **more) -> dict:
        real = json.loads((HERE / f"gate-{kind}.json").read_text(encoding="utf-8"))
        return {**real, "sha": self.head, "since": common.git("merge-base", "main", self.head), "at": at(clock), **more}

    def gate(self, exit=None, clock="21:00:05", **more) -> dict:
        return {"id": "a", "head": self.head, "base": None, "pid": 1, "at": DAY + clock, "exit": exit, "line": "", **more}

    def ready(self, **more) -> dict:
        return {"id": "a", "base": self.shas[4], "head": self.head, "round": 1, "at": f"{DAY}21:00:00", **more}

    def test_a_base_that_moved_loses_no_gate(self):
        """What it was cut from is in `main` now: `kit merge` stops it, and no new gate would change that."""
        base = common.git("merge-base", "main", self.head)
        self.put(f"ci/{self.head[:8]}.json", self.result())
        common.git("update-ref", "refs/heads/main", self.old)
        self.assertTrue(state.counted(self.head, base=state.based(self.ready(base=base), self.head)))
        self.assertIsNone(state.counted(self.head, base=state.based(self.ready(base=self.old), self.head)))

    def review(self, verdict="ready", n=1, **more) -> dict:
        return {"id": "a", "n": n, "head": self.head, "level": "full", "verdict": verdict, "file": f"review-{n}.md",
                "at": f"{DAY}21:06:00", **more}

    def conflict(self, **more) -> dict:
        return {"id": "a", "head": self.head, "main": self.shas[4], "files": ["a/x"], "at": f"{DAY}21:07:00", **more}

    def level(self, level="full") -> dict:
        return {"head": self.head, "level": level, "fixed": False, "why": [], "tests_edited": [], "tests_gone": [],
                "raised": None, "lowered": None}

    def look(self, held=False, now=NOW, **records) -> dict:
        shutil.rmtree(self.work, ignore_errors=True)
        self.batch("a", **records.pop("batch", {}))
        ci = records.pop("result", self.result())
        self.put(f"ci/{self.head[:8]}.json", ci)
        self.put("kit/state.json", {"stopped": records.pop("state", {})})
        for name, what in {"ready": self.ready(), "gate": self.gate(0), "level": self.level(), "review-1": self.review(),
                           **records}.items():
            self.put(f"a/{name}.json", what)
        with common.lock(f"check-a-{self.head[:8]}") if held else contextlib.nullcontext():
            return state.of("a", now)

    def test_each_line(self):
        merged = {"id": "a", "head": self.head, "merge": self.shas[4], "at": f"{DAY}21:08:00"}
        closed = {"id": "a", "as": "dropped", "why": "x", "left": None, "at": f"{DAY}21:09:00"}
        past = self.ready(head=self.old)
        red, first = self.result("red"), self.at_s(self.ready()["at"])
        stop = {"a": {"mark": self.head, "state": "red", "why": "x", "at": f"{DAY}21:09:00"}}
        cases = [
            ("all said yes", {}, "mergeable"),
            ("closed wins over merged", {"closed": closed, "merged": merged}, "closed"),
            ("closed wins over a stop", {"closed": closed, "result": red, "state": stop}, "closed"),
            ("merged wins over a conflict", {"merged": merged, "conflict": self.conflict()}, "merged"),
            ("no lane yet", {"batch": {"tree": None, "base": None}, "ready": None}, "queued"),
            ("not ready yet", {"ready": None}, "building"),
            ("the branch moved on", {"ready": past, "conflict": self.conflict(head=self.old)}, "building"),
            ("the branch was deleted by hand", {"batch": {"branch": "gone"}}, "mergeable"),
            ("a conflict of another head", {"conflict": self.conflict(head=OTHER)}, "mergeable"),
            ("known reds pass", {"result": self.result(verdict="KNOWN-RED")}, "mergeable"),
            ("the precheck refused", {"result": None, "gate": self.gate(6)}, "red"),
            ("an old red, gated again", {"result": red, "gate": self.gate(clock="21:06:00"), "held": True}, "checking"),
            ("an old red, that second gate held", {"result": red, "gate": self.gate(3, "21:06:00")}, "gate-lost"),
            ("passed, its wrapper killed", {"gate": self.gate()}, "mergeable"),
            ("passed, a second gate running", {"gate": self.gate(clock="21:06:00"), "held": True}, "mergeable"),
            ("ended with no result", {"result": None, "gate": self.gate(1)}, "gate-lost"),
            ("killed", {"result": None, "gate": self.gate()}, "gate-lost"),
            ("an ERROR", {"result": self.result(verdict="ERROR"), "gate": self.gate(1)}, "gate-lost"),
            ("a hand-picked run", {"result": self.result(mode="parts")}, "gate-lost"),
            ("a run over its last commit alone", {"result": self.result(since=self.old)}, "gate-lost"),
            ("the same, and red", {"result": self.result("red", since=self.old)}, "red"),
            ("a review from another base", {"review-1": self.review(base=self.old)}, "checking"),
            ("a review from this one", {"review-1": self.review(base=self.shas[4])}, "mergeable"),
            ("a result of a sha that starts the same", {"result": self.result(sha=self.head[:8] + OTHER[8:])},
             "gate-lost"),
            ("a gate of another head", {"result": None, "gate": self.gate(0, head=OTHER)}, "gate-lost"),
            ("no gate after 119 s", {"result": None, "gate": None, "now": first + 119}, "checking"),
            ("no gate after 120 s", {"result": None, "gate": None, "now": first + 120}, "gate-lost"),
            ("a review of another head", {"review-1": self.review(head=OTHER)}, "checking"),
            ("the newest review counts: 10 after 9", {"review-9": self.review("changes", 9),
                                                      "review-10": self.review(n=10)}, "mergeable"),
            ("the newest review counts: a dispute lost", {"review-2": self.review("changes", 2)}, "changes"),
            ("quick needs no review", {"level": self.level("quick"), "review-1": None}, "mergeable"),
            ("quick, with fixed files", {"level": {**self.level("quick"), "fixed": True}, "review-1": None}, "checking"),
            ("quick, but the reviewer spoke", {"level": self.level("quick"), "review-1": self.review("changes")},
             "changes"),
            ("a review the builder answered", {"ready": self.ready(answers=1), "review-1": self.review("changes")}, "checking"),
            ("answered at level quick", {"ready": self.ready(answers=1), "review-1": self.review("changes"),
                                         "level": self.level("quick")}, "checking"),
            ("the answer was not enough", {"ready": self.ready(answers=1), "review-1": self.review("changes"),
                                           "review-2": self.review("changes", 2)}, "changes"),
            ("the answer was enough", {"ready": self.ready(answers=1), "review-1": self.review("changes"),
                                       "review-2": self.review(n=2)}, "mergeable"),
            ("no level is a review owed", {"level": None, "review-1": None}, "checking"),
            ("an older kit waited for his yes", {"ready": self.ready(needs_yes=["t1"], asked_at=f"{DAY}21:00:00")}, "mergeable"),
            ("and had stopped it there", {"ready": self.ready(needs_yes=["t1"]), "state": {"a": {**stop["a"], "state": "asking"}}},
             "mergeable"),
            ("the report was changed after the review", {"ready": self.ready(report="0")}, "building"),
            ("the same with a red gate", {"ready": self.ready(report="0"), "result": red}, "red"),
            ("red by hand, no gate on record", {"result": red, "gate": None}, "red"),
            ("stopped here", {"result": red, "state": stop}, "stopped"),
            ("a stop of another commit", {"result": red, "state": {"a": {**stop["a"], "mark": OTHER}}}, "red"),
            ("a stop of another state", {"state": stop}, "mergeable"),
            ("merged by hand after a stop", {"merged": merged, "state": stop}, "merged"),
        ]
        for name, records, want in cases:
            with self.subTest(name):
                self.assertEqual(self.look(**records)["state"], want)

    @staticmethod
    def at_s(iso: str) -> float:
        return datetime.fromisoformat(iso).timestamp()

    def test_each_combination_takes_the_first_line(self):
        order = ["conflict", "red", "changes", "gate-lost", "checking", "mergeable"]
        gates = {"mergeable": {}, "red": {"result": self.result("red"), "gate": self.gate(1)},
                 "gate-lost": {"result": None, "gate": self.gate(1)}, "checking": {"result": None, "gate": self.gate(),
                                                                                  "held": True}}
        reviews = {"mergeable": {}, "changes": {"review-1": self.review("changes")}, "checking": {"review-1": None}}
        conflicts = {"mergeable": {}, "conflict": {"conflict": self.conflict()}}
        for names in itertools.product(gates, reviews, conflicts):
            with self.subTest(names):
                records = {k: v for part, n in zip((gates, reviews, conflicts), names) for k, v in part[n].items()}
                self.assertEqual(self.look(**records)["state"], min(names, key=order.index))

    def test_each_step_says_why_the_job_stands_there(self):
        said = {"id": "a", "head": self.head, "merge": self.shas[4], "at": f"{DAY}21:08:00"}
        for records, to, why in (({"gate": self.gate(1, line="2 of 40 failed"), "result": self.result("red")}, "red", "2 of 40 failed"),
                                 ({"review-1": self.review(verdict="changes")}, "changes", "review-1.md"), ({"conflict": self.conflict()}, "conflict", "a/x"),
                                 ({}, "mergeable", None), ({"merged": {**said, "unreviewed": "nobody came", "after_error": None}}, "merged", "nobody came")):
            with self.subTest(to):
                self.look(**records)
                self.assertEqual(steps.note(), [])
                one = json.loads((self.work / "kit/events.jsonl").read_text(encoding="utf-8"))
                self.assertEqual((one["to"], one["why"], one["commit"]), (to, why, self.head))
        self.look()
        self.put("kit/asks.json", [{"n": 1, "batch": "a", "ask": "How far?", "answer": "10%", "unheard": True, "closed_at": f"{DAY}21:09:00"}])
        self.assertEqual([x["why"] for x in steps._new(state.batches())], ['the owner answered "How far?" with "10%"'])

    def test_a_wait_for_the_provider_begins_and_ends_in_the_trace(self):
        """Each row: the minutes since when and until when, what else the chat's file says, the lines that come: from, to, minutes ago."""
        path, chat = self.work / "kit/events.jsonl", common.engine().session_id("builder", "a")
        ago = lambda minutes: int(time.time() - 60 * minutes) * 1000 + 700
        said = lambda kind: [x for x in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if x["kind"] == kind]
        rec = lambda since, until, **more: {"chat": chat, "provider": "acme", "model": "m", "case": "limit", "says": "x", "since": ago(since), "until": ago(until), **more}
        acme, other = "provider:acme", "provider:other"
        self.look(ready=None)
        for file in rec(40, -60), rec(40, 20):                # its turn ended, and nobody took the file away: over when it asked
            self.put(f"kit/waits/{chat}.json", file)
            steps.note()
        self.assertEqual([round((time.time() - datetime.fromisoformat(x["time"]).timestamp()) / 60) for x in said("wait")], [40, 20])
        path.unlink()
        for name, file, want in [
                ("too short to count", rec(3, -60), []),
                ("40 minutes", rec(40, -60), [(None, acme, 40)]),
                ("a second look", rec(40, -60), []),
                ("it asks again just now", rec(40, 1), []),
                ("half a file", '{"chat": "', []),
                ("no time in it", {**rec(40, -60), "since": None}, []),
                ("another wall there, just now", rec(2, -60, case="away"), []),
                ("and for a while", rec(10, -60, case="away"), [(acme, acme, 10)]),
                ("no credit ends the chat", {**rec(1, 0, case="no-credit"), "until": None}, [(acme, None, 0)]),
                ("still", {**rec(9, 0, case="no-credit"), "until": None}, []),
                ("it waits again: not before the last end", rec(40, -60, case="busy"), [(None, acme, 0)]),
                ("its turn ended, and nobody took the file away", rec(40, 20, case="busy"), [(acme, None, 0)]),
                ("still there", rec(400, 380), []),
                ("over before it counted", rec(7, 3), []),
                ("elsewhere", rec(40, -60, provider="other"), [(None, other, 0)]),
                ("the file is gone", None, [(other, None, 0)]),
                ("waits", rec(40, -60), [(None, acme, 0)])]:
            with self.subTest(name):
                before = len(said("wait")) if path.is_file() else 0
                self.put(f"kit/waits/{chat}.json", None if file is None else file)
                self.batch(f"b{before}", tree=None)
                self.assertEqual(steps.note(), [])
                self.assertIn(f"job:b{before}", [x["about"][0] for x in said("state")])      # whatever the file is like
                new = said("wait")[before:]
                self.assertEqual([(x["from"], x["to"]) for x in new], [x[:2] for x in want])
                for x, (_, to, minutes) in zip(new, want):
                    self.assertEqual((x["about"], x["why"] is None), (["job:a", f"chat:{chat}"], to is None))
                    self.assertAlmostEqual(datetime.fromisoformat(x["time"]).timestamp(), time.time() - 60 * minutes, delta=20)
        whole = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        there = lambda x: datetime.fromisoformat(x["time"]).astimezone(timezone(timedelta(hours=-11))).isoformat()
        path.write_text("".join(json.dumps({**x, "time": there(x)} if x["kind"] == "wait" else x) + "\n" for x in whole), encoding="utf-8")
        self.assertEqual(steps._new(state.batches()), [])     # the computer has moved to another zone
        self.put("a/merged.json", {"id": "a", "head": self.head, "merge": self.shas[4], "at": f"{DAY}21:08:00", "unreviewed": None, "after_error": None})
        self.assertEqual(steps.note(), [])
        self.assertEqual((len(said("wait")), said("wait")[-1]["to"]), (len([x for x in whole if x["kind"] == "wait"]) + 1, None))      # the job owes nothing any more

    def test_a_wait_ends_by_the_file_of_its_own_chat(self):
        """The reviewer's file of an earlier round still lies there when the builder, who waited, hands in."""
        ago = lambda minutes: int(time.time() - 60 * minutes) * 1000
        self.look(ready=None)
        for role, since, until in ("builder", 40, -60), ("reviewer", 500, 490):
            self.put(f"kit/waits/{common.engine().session_id(role, 'a')}.json", {"provider": "acme", "case": "limit", "since": ago(since), "until": ago(until)})
        self.assertEqual(steps.note(), [])
        self.put("a/ready.json", self.ready()), self.put("a/review-1.json", None)
        self.assertEqual((state.of("a")["owes"][0], steps.note()), ("reviewer", []))
        began, over = [x for x in map(json.loads, (self.work / "kit/events.jsonl").read_text(encoding="utf-8").splitlines()) if x["kind"] == "wait"]
        self.assertEqual((began["to"], over["to"]), ("provider:acme", None))
        self.assertAlmostEqual(datetime.fromisoformat(over["time"]).timestamp(), time.time(), delta=20)

    def test_who_owes_what_and_the_mark(self):
        builder, ready = "builder", "kit ready a"
        review = f"kit review a --head {self.head} --verdict ready|changes --file <review.md>"
        stop = {"a": {"mark": "-", "state": "queued", "why": "x", "at": f"{DAY}21:09:00"}}
        os.utime(self.wt / "a/.git", (at("20:30:00"),) * 2)  # its lane was made half an hour after it was asked for
        for name, records, owes, mark, since in [
                ("building", {"ready": None}, (builder, ready), self.head, "20:30:00"),
                ("its lane was there before", {"ready": None, "batch": {"at": f"{DAY}20:45:00"}}, (builder, ready), self.head, "20:45:00"),
                ("no lane there", {"ready": None, "batch": {"tree": (self.wt / "none").as_posix()}}, (builder, ready), "-", "20:00:00"),
                ("no worktree: each git command there moves the time of `.git`", {"ready": None, "batch": {"tree": self.tree.as_posix()}},
                 (builder, ready), "-", "20:00:00"),
                ("moved on", {"ready": self.ready(head=self.old)}, (builder, ready), self.head, None),
                ("red", {"result": self.result("red")}, (builder, ready), self.head, "21:05:00"),
                ("changes", {"review-1": self.review("changes")}, (builder, ready), self.head, "21:06:00"),
                ("review owed", {"review-1": None}, ("reviewer", review), self.head, "21:00:00"),
                ("only the gate is open", {"result": None, "gate": self.gate(), "held": True}, None, self.head,
                 "21:00:00"),
                ("mergeable", {}, None, self.head, "21:06:00"),
                ("queued, stopped", {"batch": {"tree": None, "branch": "none"}, "state": stop}, None, "-", "21:09:00")]:
            with self.subTest(name):
                got = self.look(**records)
                self.assertEqual((got["owes"], got["mark"]), (owes, mark))
                if since:
                    self.assertEqual(got["since"], DAY + since)

    def raw(self, path: str, text: str) -> None:
        (self.work / path).parent.mkdir(parents=True, exist_ok=True)
        (self.work / path).write_bytes(text.encode("utf-8"))

    def test_a_broken_record_stops_its_batch_alone(self):
        """Each row: the file, its text, what the batch reads as. The batch beside it reads as ever."""
        self.assertEqual((state.of("a"), state.batches()), (None, []))
        ready = json.dumps({k: v for k, v in self.ready().items() if k != "round"})
        self.batch("a")
        whole = common.read(self.work / "a/batch.json")
        for name, path, text, want, why in [
                ("cut off", "a/batch.json", '{"id": "a", "ti', "stopped", "not valid JSON"),
                ("cut inside a letter", "a/ready.json", '{"id": "\udcc3', "stopped", "ready.json"),
                ("no time to sort by", "a/batch.json", '{"id": "a"}', "stopped", "at"),
                ("empty", "a/review-1.json", "", "stopped", "not valid JSON"),
                ("a list", "a/review-2.json", "[]", "stopped", "no object"),
                ("a key is missing", "a/ready.json", ready, "stopped", "round"),
                ("a value of another kind", "a/ready.json", json.dumps(self.ready(round="5")), "stopped", "round"),
                ("no branch's name", "a/batch.json", json.dumps({**whole, "branch": ["a"]}), "stopped", "branch"),
                ("no list of paths", "a/batch.json", json.dumps({**whole, "touch": None}), "stopped", "touch"),
                ("a path that is none", "a/batch.json", json.dumps({**whole, "touch": [1]}), "stopped", "touch"),
                ("no time", "a/ready.json", json.dumps(self.ready(at="soon")), "stopped", "soon"),
                ("an answer to no review", "a/ready.json", json.dumps(self.ready(answers="x")), "stopped", "answers"),
                ("a result cut off, its gate dead", f"ci/{self.head[:8]}.json", '{"sha": "', "stopped", "not valid JSON"),
                ("a record nobody reads now", "a/review-1.md.json", "{", "mergeable", None)]:
            with self.subTest(name):
                self.look()
                self.batch("b", tree=None, at=f"{DAY}21:00:00")
                (self.work / path).parent.mkdir(parents=True, exist_ok=True)
                (self.work / path).write_bytes(text.encode("utf-8", "surrogateescape"))
                rows = {b["id"]: b for b in state.batches(NOW)}
                self.assertEqual({k: v["state"] for k, v in rows.items()}, {"a": want, "b": "queued"})
                self.assertEqual(rows["a"]["owes"], None)
                if want == "stopped":
                    self.assertIn(Path(path).name, rows["a"]["stop"]["why"])
                    self.assertIn(why, rows["a"]["stop"]["why"])
                    datetime.fromisoformat(rows["a"]["since"])
                self.assertIsNone(state.queue()["b"])

    def test_a_batch_that_lost_its_batch_json(self):
        """It is named as stopped, by its folder. A folder with none of the kit's records is no batch."""
        self.put("notes/report.md", "x"), self.put("notes/other.json", {}), self.put("ci/12345678.json", {})
        for kind in ("ready", "gate", "level", "conflict", "merged", "review-1"):
            with self.subTest(kind):
                self.put(f"lost/{kind}.json", {})
                got = {b["id"]: b for b in state.batches(NOW)}
                self.assertEqual({k: b["state"] for k, b in got.items()}, {"lost": "stopped"})
                self.assertIn("lost its batch.json", got["lost"]["stop"]["why"])
                self.assertIn("lost", Path(got["lost"]["stop"]["why"].split(": ")[0]).name)
                self.assertEqual((state.of("lost")["state"], state.of("notes"), state.queue()), ("stopped", None, {}))
                self.put(f"lost/{kind}.json", None)
        self.put("lost/closed.json", {"id": "lost", "as": "merged", "why": None, "left": None, "at": f"{DAY}21:09:00"})
        self.assertEqual([b["state"] for b in state.batches(NOW)], ["closed"])

    def test_unreadable_stops_stop_each_open_batch(self):
        """Nobody knows which one was stopped, so none goes on."""
        self.look()
        self.batch("b", closed=None)
        self.put("b/closed.json", {"id": "b", "as": "merged", "why": None, "left": None, "at": f"{DAY}21:09:00"})
        for text in ("{", '{"stopped": []}', '{"stopped": {"a": {"mark": 1}}}'):
            with self.subTest(text):
                self.raw("kit/state.json", text)
                got = {b["id"]: b for b in state.batches(NOW)}
                self.assertEqual({k: b["state"] for k, b in got.items()}, {"a": "stopped", "b": "closed"})
                self.assertIn("state.json", got["a"]["stop"]["why"])

    def test_a_broken_record_of_a_closed_batch_changes_nothing(self):
        closed = {"id": "a", "as": "merged", "why": None, "left": None, "at": f"{DAY}21:09:00"}
        for path in ("batch.json", "merged.json", "ready.json", "closed.json"):
            with self.subTest(path):
                self.look(closed=closed)
                self.raw(f"a/{path}", "{")
                self.assertEqual([b["state"] for b in state.batches(NOW)], ["closed"])

    def test_a_write_in_progress_stops_nothing(self):
        """The gate writes its result in place. While its lock is held half a file is no result yet; else a second look
        finds it whole."""
        path = f"ci/{self.head[:8]}.json"
        self.look(gate=self.gate())
        self.raw(path, '{"sha": "')
        with common.lock(f"check-a-{self.head[:8]}"):
            self.assertEqual(state.of("a", NOW)["state"], "checking")
        wait = mock.Mock(side_effect=lambda _: self.put(path, self.result()))
        with mock.patch.object(state, "time", mock.Mock(wraps=time, sleep=wait)):  # only state's: `Popen.wait` sleeps too
            self.assertEqual(state.of("a", NOW)["state"], "mergeable")
        wait.assert_called_once()


class Queue(Looked):
    def test_who_may_start(self):
        """Each row: the slots, the batches from old to new as (id, runs?, touch, more), what waits behind what."""
        run, wait = True, False
        for name, slots, rows, want in [
                ("one free slot, in order", 1, [("b", wait, "b"), ("c", wait, "c"), ("d", wait, "d")],
                 {"b": None, "c": "slot", "d": "slot"}),
                ("a builder at work fills it", 1, [("b", run, "b"), ("c", wait, "c")], {"c": "slot"}),
                ("one that waits for its gate does not", 1, [("b", run, "b", "checking"), ("c", wait, "c")], {"c": None}),
                ("a batch without a builder does not", 1, [("b", run, "b", "no-spawn"), ("c", wait, "c")], {"c": None}),
                ("a stopped one does not", 1, [("b", run, "b", "stopped"), ("c", wait, "c")], {"c": None}),
                ("an overlap with one that runs", 4, [("b", run, "src/x"), ("c", wait, "src/x/y.py")], {"c": "b"}),
                ("still while its gate runs", 4, [("b", run, "src", "checking"), ("c", wait, "src")], {"c": "b"}),
                ("no more once it is merged", 4, [("b", run, "src", "merged"), ("c", wait, "src")], {"c": None}),
                ("an overlap with an older queued one", 1, [("b", run, "b"), ("c", wait, "src"), ("d", wait, "src/x")],
                 {"c": "slot", "d": "c"}),
                ("a later one passes one that waits", 4, [("b", run, "src"), ("c", wait, "src"), ("d", wait, "docs")],
                 {"c": "b", "d": None}),
                ("what waits behind a stopped one holds up nobody", 4, [
                    ("b", run, "src", "stopped"), ("c", wait, "src", "docs"), ("d", wait, "docs/x")], {"c": "b", "d": None}),
                ("whole names, any case, both slashes", 4, [("b", run, "Src/a"), ("c", wait, "src/ab"),
                                                            ("d", wait, ".\\src\\A\\")], {"c": None, "d": "b"}),
                ("the whole project", 4, [("b", run, "."), ("c", wait, "src")], {"c": "b"})]:
            with self.subTest(name):
                shutil.rmtree(self.work, ignore_errors=True)
                self.put("kit/owner.json", {"set": {"builders": {"value": slots}}})
                for n, (batch, runs, touch, *more) in enumerate(rows):
                    self.batch(batch, touch=[touch, *({"docs"} & {*more})], at=f"{DAY}20:0{n}:00", **({} if runs else {"tree": None}),
                               **({"spawn": False} if "no-spawn" in more else {}))
                    if "checking" in more:
                        self.put(f"{batch}/ready.json", {"base": self.old, "head": self.head, "round": 1,
                                                         "at": datetime.now().isoformat()})
                    if "stopped" in more:
                        self.put("kit/state.json", {"stopped": {batch: {
                            "mark": "-", "state": "building", "why": "x", "at": "x"}}})
                    if "merged" in more:
                        self.put(f"{batch}/merged.json", {"head": self.head, "merge": self.shas[4],
                                                          "at": f"{DAY}21:00:00"})
                got = state.queue()
                self.assertEqual({k: v and ("slot" if "slot" in v else v.split()[1].rstrip(":")) for k, v in got.items()},
                                 want)
                self.assertEqual([k for k in "abcd" if state.startable(k)], [k for k, v in want.items() if not v])


class Main(Looked):
    def test_red_covered_lost_running(self):
        s = self.shas
        ok = lambda n, base: {"head": s[n], "base": base if base is None else s[base], "verdict": "GREEN", "at": "x"}
        bad = lambda n, base: {**ok(n, base), "verdict": "NEW-RED"}
        for name, origin, done, more, want in [
                ("no gate yet", 0, None, {}, {"red": None, "covered": s[0], "shipped": s[0], "lost": False}),
                ("no gate, no remote", None, None, {}, {"covered": None, "shipped": None}),
                ("passed gates in a chain", 0, [ok(1, 0), ok(3, 1)], {}, {"covered": s[3], "red": None, "shipped": s[0]}),
                ("a gap is not covered", 0, [ok(1, 0), ok(3, 2)], {}, {"covered": s[1]}),
                ("a red is a gap until a gate from below it", 0, [ok(1, 0), bad(2, 0), ok(3, 0)], {},
                 {"covered": s[3], "red": None}),
                ("a later one written first", 0, [ok(3, 1), ok(1, 0)], {}, {"covered": s[3]}),
                ("the newest is red", 0, [ok(1, 0), bad(3, 0)], {}, {"covered": s[1], "red": s[3]}),
                ("pushed past the gates", 3, [ok(1, 0), ok(2, 0)], {}, {"covered": s[3], "shipped": s[3]}),
                ("no remote: from the oldest passed one", None, [bad(0, None), ok(1, 0), ok(2, 1)], {},
                 {"covered": s[2], "shipped": None}),
                ("a commit beside main covers nothing of it", 1, [{**ok(3, 0), "base": self.head}], {}, {"covered": s[1]}),
                ("ended with no result", 0, [ok(1, 0)], {"head": s[3], "exit": 1}, {"lost": True, "running": False}),
                ("killed", 0, [ok(1, 0)], {"head": s[3], "exit": None}, {"lost": True, "running": False}),
                ("runs", 0, [ok(1, 0)], {"head": s[3], "exit": None, "held": True}, {"lost": False, "running": True}),
                ("the push failed", 0, [ok(1, 0)], {"ship_error": "refused"}, {"ship_error": "refused", "lost": False})]:
            with self.subTest(name):
                shutil.rmtree(self.work, ignore_errors=True)
                ref = "refs/remotes/origin/main"
                common.git("update-ref", *([ref, s[origin]] if origin is not None else ["-d", ref]))
                held = more.pop("held", False)
                if done is not None:
                    self.put("kit/main-gate.json", {
                        "id": "main", "head": done[-1]["head"], "base": s[0], "pid": 1, "at": f"{DAY}21:00:00", "exit": 0,
                        "line": "", "shipped": None, "ship_error": None, "done": done, **more})
                with common.lock(f"check-main-{s[3][:8]}") if held else contextlib.nullcontext():
                    got = state.main()
                self.assertEqual({k: got[k] for k in want}, want)
                self.assertIsNone(got["stop"])

    def test_a_broken_record(self):
        done = json.dumps({"head": "x", "at": f"{DAY}21:00:00", "exit": 0, "ship_error": None, "done": [1]})
        for text in ('{"head": "', "[]", '{"head": "x"}', done):
            with self.subTest(text):
                (self.work / "kit").mkdir(parents=True, exist_ok=True)
                (self.work / "kit/main-gate.json").write_text(text, encoding="utf-8")
                got = state.main()
                self.assertIn("main-gate.json", got["stop"]["why"])
                self.assertEqual((got["red"], got["lost"], got["head"]), (None, True, self.shas[4]))


if __name__ == "__main__":
    unittest.main()
