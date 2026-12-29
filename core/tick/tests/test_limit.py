"""limit.py by a made clock: from which percent on nothing new starts and until when, and what holds without a number."""
import contextlib
import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

import common
from tick import facts, limit, run
from world import World, ago

LIMITED = run.limited  # `World` takes it away for all other tests
NOW = time.mktime((2026, 12, 23, 12, 0, 0, 0, 0, -1))
PACER = "import json, sys, time; print(json.dumps({'ok': True, 'at': time.time(), 'usage': {'h5': {'pct': 96, 'reset': None}}, 'args': sys.argv[1:]}))"


def said(h5=0, d7=0, mode="GO", at=NOW, until=NOW + 7200, why="5 h +12 vs its line", **scoped):
    return json.dumps({"ok": True, "at": at, "mode": mode, "why": why,
                       "usage": {"h5": {"pct": h5, "reset": until}, "d7": {"pct": d7, "reset": NOW + 3 * 86400}, "scoped": scoped}}) + "\n"


class Limit(World):
    def own(self, **values):
        self.put("kit/owner.json", {"set": {key: {"value": value} for key, value in values.items()}})

    def answer(self, text):
        common.write(self.work / "kit/limit.txt", text)

    def test_from_which_percent_on_nothing_new_starts(self):
        five, week = "96 % of the 5-hour usage limit is gone, so nothing new starts until 14:00;", "of the weekly usage limit is gone, so nothing new starts until 2026-12-26 12:00;"
        slow = "too fast (5 h +12 vs its line), so nothing new starts until the pacer allows it again, at the latest 14:00;"
        for name, text, own, want in (
                ("94 %", said(94.9), {}, None), ("95 %", said(95), {}, "95 % of the 5-hour"), ("until when", said(96.4), {}, five),
                ("the week", said(3, 97), {}, week), ("both: the later end", said(99, 97), {}, week),
                ("his number", said(80), {"stop_at": 80}, "80 %"), ("his number is higher", said(96), {"stop_at": 97}, None),
                ("its window has begun anew", said(99, until=NOW - 1), {}, None),
                ("too fast, and he did not ask", said(50, mode="SLOW"), {}, None), ("too fast", said(50, mode="SLOW"), {"pace": "on"}, slow),
                ("in good time", said(50, mode="EASE"), {"pace": "on"}, None),
                ("no number", "", {}, None), ("no answer for an hour", said(94, at=NOW - 3600), {}, None),
                ("no answer for an hour, and it was full then", said(99, at=NOW - 3600), {}, "99 % of the 5-hour usage limit is gone (the newest number is of 11:00), so nothing new starts until 14:00; what runs goes on to its end. If your account shows that the limit is free again, delete .work/kit/limit.txt"),
                ("no answer for an hour, and nobody knows its end", said(99, at=NOW - 3600, until=None), {}, None),
                ("the clock was set back a year", said(99, 99, at=NOW + 9e6, until=NOW + 9e6), {"stop_at": 99}, "99 % of the weekly"),
                ("it says no end", said(96, until=None), {}, "until its window begins anew;"),
                ("the week is too fast", said(50, mode="SLOW", why="week +12 vs its line"), {"pace": "on"}, "at the latest 2026-12-26 12:00;"),
                ("the builders' own model", said(5, 50, Opus=97), {}, "97 % of the weekly Opus usage limit is gone, so nothing new starts until its window begins anew;"),
                ("another model", said(5, 50, Fable=97), {}, None), ("a model with no number", said(5, 50, Opus=None), {}, None),
                ("a window without a number", '{"ok": true, "at": %d, "usage": {"h5": {}, "d7": {"pct": null}}}' % NOW, {}, None),
                ("the newest one failed", said(96) + '{"ok": false, "why": "usage HTTP 429"}\n{"ok', {}, five),
                ("one that is no answer", "[1]\n" + '{"ok": true, "at": 1}\n', {}, None)):
            with self.subTest(name):
                self.own(**own)
                self.answer(text)
                got = limit.stops(NOW)
                self.assertIn(want, got) if want else self.assertIsNone(got)
                self.assertEqual(limit.known(NOW), name not in ("no number", "no answer for an hour", "one that is no answer", "no answer for an hour, and nobody knows its end", "a window without a number"))

    def test_what_waits_goes_on_waiting_and_what_runs_goes_on(self):
        self.answer(said(96, at=time.time(), until=time.time() + 600))
        self.batch("x", state="queued")
        self.batch("a", state="checking")
        self.assertEqual(self.tick()[0], ["kit spawn reviewer a"])
        self.answer(said(94, at=time.time()))
        self.assertEqual(self.tick()[0], ["kit start x"])

    def test_a_full_number_that_nobody_renews_is_let_go_as_the_page_says(self):
        self.own(stop_at=100)
        self.answer(said(3, 100, at=time.time() - 86400).replace(str(NOW + 3 * 86400), str(time.time() + 86400)))
        self.batch("x", state="queued")
        self.assertEqual(self.tick()[0], [])
        (self.work / "kit/limit.txt").unlink()
        self.assertEqual(self.tick()[0], ["kit start x"])

    def test_a_number_that_cannot_be_read_stops_no_other_rule(self):
        self.batch("a", state="checking")
        with mock.patch.object(run, "limited", LIMITED), mock.patch.object(limit, "ask", side_effect=OSError("the disk is full")):
            self.assertIn("kit spawn reviewer a", self.tick()[0])
        self.assertIn("the usage limit cannot be read: OSError: the disk is full", self.read("kit/state.json")["last_error"])

    def test_the_page_says_it_and_that_there_is_no_number_once(self):
        with mock.patch.object(run, "limited", LIMITED):
            says = lambda: (self.tick(), self.read("kit/state.json")["last_error"])[1]
            self.assertEqual((says(), says()), (limit.UNKNOWN,) * 2)
            self.age(25 * 60)
            self.assertIsNone(says())
            self.answer(said(96, at=time.time(), until=time.time() + 600))
            self.assertIn("96 % of the 5-hour", says())
            self.answer("")
            self.assertEqual(says(), limit.UNKNOWN)  # it was known in between

    def test_the_pacer_is_asked_in_the_background_and_not_at_each_tick(self):
        config = self.work / "config"
        file = config / "opencode/plugins/pacer/pacer.py"
        common.write(file, PACER)
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config), "XDG_STATE_HOME": str(config)}):
            self.assertFalse(limit.ask(time.time()))  # another coding tool
            self.settings({"engine": "opencode"})
            now = time.time()
            with mock.patch.dict(os.environ, {"TEMP": str(common.home()), "XDG_STATE_HOME": str(common.home().with_name("the owner's"))}):
                self.assertFalse(limit.ask(now))  # a copy in the temp folder: the pacer asks the owner's own OpenCode
            with mock.patch.object(common, "write", side_effect=common.Refused("it is held", "wait")):  # by one that hangs
                self.assertFalse(limit.ask(now))
            self.assertEqual((limit.ask(now), limit.ask(now + 60)), (True, False))
            common.write(self.work / "kit/limit.txt", "")
            self.assertIn("being asked", limit.stops())
            self.assertIsNone(limit.stops(time.time() + 90))
            os.utime(self.work / "kit/limit.txt", (1, 1))
            self.assertTrue(limit.ask(time.time()))
            end = now + 30
            while not limit.known(time.time()) and time.time() < end:
                time.sleep(0.05)
            self.assertIn("96 %", limit.stops())
            self.assertIn('"args": ["status", "--json"]', common.read(self.work / "kit/limit.txt"))
            self.assertTrue(limit.ask(time.time() + limit.ASK_S))
            self.assertIn("96 %", limit.stops())  # the old answer holds until the next one is there
            while len(common.read(self.work / "kit/limit.txt").splitlines()) < 2 and time.time() < end:
                time.sleep(0.05)  # else it writes into the next test
