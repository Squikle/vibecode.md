"""Pins and notices: once for each thing, gone when it is settled, and nothing of anybody else's is touched."""
import json
import os
import shutil
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import busy_day as day  # noqa: E402
import shop  # noqa: E402
from view import facts, notice, now, pins  # noqa: E402

TOP, MS = Path("/garden"), 1000


def made(**more):
    return facts.collect(**day.facts(**more))


def item(tag, kind, text, by="kit", top=TOP, hours=1):
    return {tag: {"tag": tag, "kind": kind, "text": text, "messageID": f"{by}-1", "directory": str(top), "updated": (day.NOW - timedelta(hours=hours)).timestamp() * MS}}


class Plan(unittest.TestCase):
    def test_what_becomes_a_pin(self):
        got = pins.wanted(made())
        self.assertEqual({k: kind for k, (kind, _) in got.items()}, {
            **dict.fromkeys(("test-speed", "log-size", "old-board", "undo", "big-text", "keep-place"), "news"), "drag-boards": "bug",
            **dict.fromkeys(("question-1", "question-3", "ship"), "waits on you")})
        self.assertEqual(got["undo"][1], '"Undo" is in the project. Try: Move a card. Press `Ctrl+Z`: it jumps back')
        self.assertTrue(all(len(text) <= pins.SHOWN + 1 and "**" not in text and "\\" not in text for _, text in got.values()))
        owner = [day.batch("a", "A", "stopped", "13:50", stop={"why": "the owner stopped its builder"})]
        self.assertEqual(pins.wanted(made(batches=owner, asks=[])), {})

    def test_what_was_left_out_is_asked_before_the_ship(self):
        got = pins.wanted({**made(), "left_out": [{"row": "a-missing-1", "what": "the export", "why": "It is late.", "title": "Tables", "out": False}]})
        self.assertEqual(got["left-a-missing-1"], ("waits on you", 'Left out of Tables: the export. Do you want it? Say "a-missing-1 yes" or "a-missing-1 no". Until then nothing new goes on the server'))
        self.assertIn("First your yes or no", got["ship"][1])

    def test_what_is_written_closed_and_left_alone(self):
        want = {"undo": ("news", "U"), "ship": ("waits on you", "S")}
        both = {**item("shop.undo", "news", "U"), **item("shop.ship", "waits on you", "S")}
        old, wait, bug = item("shop.old", "news", "O", hours=30), item("shop.question-9", "waits on you", "Q"), item("shop.drag", "bug", "D")
        foreign = {**item("shop.a", "bug", "x", by="msg"), **item("shop.b", "bug", "x", top="/other"), **item("c", "waits on you", "x", by="msg")}
        def check(tag, by, items=both):
            return {tag: {"kind": items[tag]["kind"], "text": items[tag]["text"], "at": 1, **({"by": by} if by else {})}}
        new = [("shop.undo", "news", "U"), ("shop.ship", "waits on you", "S")]
        cases = (  # (what is there, its checks, is a record missing, written, closed, opened again)
            ({}, {}, False, new, [], []), (both, {}, False, [], [], []), ({**both, **foreign}, {}, False, [], [], []),
            ({**both, **old, **wait, **bug}, {}, False, [], ["shop.old", "shop.question-9", "shop.drag"], []),
            ({**both, **old, **wait, **bug}, {}, True, [], ["shop.old"], []),                       # what it waits for may only be unread
            ({**both, **item("shop.fresh", "news", "F")}, {}, False, [], [], []), ({**both, **item("shop.earlier", "news", "F")}, {}, False, [], ["shop.earlier"], []),
            (both, check("shop.ship", None), False, [], [], []), (both, check("shop.ship", "kit"), False, [], [], ["shop.ship"]),
            ({**both, **wait}, check("shop.question-9", None, wait), False, [], [], []),
            ({**both, **item("shop.undo", "bug", "it stood still")}, {}, False, new[:1], [], []),
            (both, check("shop.ship", "walk"), False, [], [], ["shop.ship"]), (both, check("shop.ship", "ai"), False, [], [], ["shop.ship"]), (both, check("shop.undo", "ai"), False, [], [], []))
        for items, checks, partial, *said in cases:
            with self.subTest(sorted(items), checks=checks, partial=partial):
                f = {"partial": partial, "now": day.NOW, "over": {"earlier": "Undo", None: "x"}, "batches": []}
                self.assertEqual(list(pins.plan(want, f, "shop", TOP, items, checks)), said)

    def test_a_question_that_is_settled_goes_though_another_record_is_bad(self):
        bad = [*day.BATCHES, OSError("damaged")]
        there = {**item("shop.question-1", "waits on you", "Question 1: Q"), **item("shop.zoom", "bug", '"Zoom" stands still')}
        for asks, gone in (([], ["shop.question-1"]), (OSError("no"), []), ([{"n": 1}], []), ([{**day.ASKS[0], "pick": 25}], [])):
            f = made(batches=bad, asks=asks)
            self.assertTrue(f["partial"])
            self.assertEqual(pins.plan({}, f, "shop", TOP, there, {})[1], gone, asks)

    def test_a_pin_made_without_a_chat_gets_one(self):
        there, want = item("shop.ship", "waits on you", "S"), {"ship": ("waits on you", "S")}
        for sid, chat, times in (("kit", "ses_1", 1), ("kit", None, 0), ("ses_0", "ses_1", 0)):
            there["shop.ship"]["sessionID"] = sid
            self.assertEqual(len(pins.plan(want, made(), "shop", TOP, there, {}, chat)[0]), times)
        there["shop.ship"]["sessionID"] = "kit"
        ticked = {"shop.ship": {"kind": "waits on you", "text": "S", "at": 1}}
        self.assertEqual(pins.plan(want, made(), "shop", TOP, there, ticked, "ses_1"), ([], [], []))

    def test_the_time_of_a_wait_stands_in_its_pin_and_stays(self):
        one = {**day.ASKS[0], "until": day.at("14:40")}
        for minutes in (0, 60):
            f = made(asks=[one], now=day.NOW + timedelta(minutes=minutes))
            self.assertEqual(pins.wanted(f)["question-1"][1], "Question 1 (until 14:40): How far can you zoom out: 25% or 10%?")

    def test_a_tag_is_nobody_elses(self):
        f, long = {"partial": False, "now": day.NOW, "over": {}, "batches": []}, "a-job-with-a-very-long-name-indeed-it-is"
        for what, items in ((long, {}), ("undo", item("my-shop.undo", "bug", "x", top="/other")), ("undo", item("my-shop.undo", "bug", "x", by="msg"))):
            (tag, *_), = pins.plan({what: ("news", "U")}, f, "My Shop", TOP, items, {})[0]
            self.assertRegex(tag, r"^(?=.{8,40}$)my-shop\.[a-z-]*-[0-9a-f]{6}$")
            again = pins.plan({what: ("news", "U")}, f, "My Shop", TOP, item(tag, "news", "U"), {})        # also once the other one is gone
            self.assertEqual(again, ([], [], []))

    def test_an_old_pin_of_an_agent_is_named(self):
        f = {"batches": [{"id": "undo", "merged_at": day.NOW - timedelta(hours=2)}, {"id": "zoom"}]}
        done = {"dones": [{"tag": "undo", "at": day.NOW.timestamp() * MS}]}
        for more, dones, named in (({}, None, True), ({"hours": 1}, None, False), ({"by": "kit"}, None, False), ({"top": "/garden-lanes/undo"}, None, True),
                                   ({"top": "/other"}, None, False), ({}, done, False), ({"kind": "waits on you"}, done, True), ({"tag": "zoom"}, None, False)):
            with self.subTest(more, dones=dones):
                items = item(**{"tag": "undo", "kind": "bug", "text": "it waits", "by": "msg", "hours": 3, **more})
                self.assertEqual(pins.settled(f, [TOP, "/garden-lanes/undo"], items, {}, dones), ["it waits"] * named)
                self.assertEqual(pins.settled(f, [TOP], items, {tag: {"kind": x["kind"], "text": x["text"]} for tag, x in items.items()}, dones), [])


class Told(shop.Shop):
    def test_the_plug_in_is_called_only_for_a_change(self):
        log, fake = self.top / "log", self.top / "pins.py"
        fake.write_text("import sys, json, pathlib\nwith open(pathlib.Path(__file__).with_name('log'), 'a', encoding='utf-8') as f:\n"
                        "    f.write(json.dumps([sys.argv[1:], sys.stdin.buffer.read().decode()]) + '\\n')\nsys.exit(2 if 'boom' in sys.argv else 0)\n")
        store, by = self.top / "store", [sys.executable, "-I", str(fake)]
        with mock.patch.dict(os.environ, {"NEWS_DATA": str(store)}):
            pins.update(made(), "shop", self.top, by, "ses_1")
            (argv, said), = map(json.loads, log.read_text(encoding="utf-8").splitlines())
            self.assertEqual((argv[:3], len(said.splitlines())), (["capture", "--session", "ses_1"], 10))
            self.assertIn('\U0001F4CC [shop.drag-boards] bug: "Drag a card to another board" stands still: the tests failed twice\n', said)
            wants = pins.wanted(made())
            self.put("store/items.json", {"items": {k: v for what, (kind, text) in wants.items() for k, v in item(f"shop.{what}", kind, text, top=self.top).items()}})
            log.unlink()
            pins.update(made(), "shop", self.top, by)
            self.assertFalse(log.exists())
            pins.update(made(asks=[]), "shop", self.top, by)
            self.assertEqual([json.loads(x)[0] for x in log.read_text(encoding="utf-8").splitlines()], [["close", f"shop.question-{n}", "--by", "kit"] for n in (3, 1)])
            self.assertRaises(OSError, pins.update, made(asks=[]), "shop", self.top, [*by, "boom"])
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.top)}):
            self.assertIsNone(pins.program())

    def test_the_real_plug_in(self):
        """What the kit writes is what the plug-in keeps: a second look writes nothing."""
        real, node = Path(__file__).resolve().parents[3] / "skills/vibecode/templates/opencode-global/plugins/news/pins.js", shutil.which("node")
        if not node or not real.is_file():
            self.skipTest("no node, or a copy of the kit without its plug-ins")
        store, by, runs, run = self.top / "store", [node, str(real)], [], pins._run
        long = [{**day.ASKS[0], "ask": f"**Which** of `these_two` <b> {'long words ' * 11}?", "choices": ["25%", "x" * 60, "y" * 60], "until": day.at("15:00")}, day.ASKS[2]]

        def look(**more):
            f = made(asks=long, **more)
            runs.clear()
            pins.update(f, "shop", self.top, by, "ses_1")
            return f, [x[0] if x[0] == "capture" else x[:2] for x in runs]

        def close(*who):
            run([*by, "close", "shop.question-1", *who])
        with mock.patch.dict(os.environ, {"NEWS_DATA": str(store)}), mock.patch.object(pins, "_run", lambda args, text="": (runs.append(args[2:]), run(args, text))):
            self.assertEqual(look()[1], ["capture"])
            before = (store / "items.json").read_bytes()
            self.assertEqual((look()[1], (store / "items.json").read_bytes()), ([], before))
            close("--by", "walk")                           # in some other chat: no answer came from there
            f, did = look()
            self.assertEqual((did, f["ticked"]), ([["reopen", "shop.question-1"]], {1}))
            close()                                         # he pressed it himself
            f, did = look()
            self.assertEqual((did, f["ticked"]), ([], {1}))
            self.assertIn("You ticked its pin off, but no answer came", now.page(f))

    def test_a_notice_comes_once_for_each_thing(self):
        told = []
        def tick(**more):
            told.clear()
            notice.update(made(**more), "shop", lambda *say: told.append(say))
            return [text for _, text in told]
        self.assertEqual(tick(), ["Question 3: Delete 12 GB of old logs for good?\nQuestion 1: How far can you zoom out: 25% or 10%?\nPut the finished jobs on the server? They are tested together, all green"])
        self.assertEqual((tick(), tick(asks=OSError("no")), tick()), ([], [], []))           # not to be read for a moment: not told anew
        self.assertEqual(tick(asks=[]), [])
        self.assertIn("Question 1", tick()[0])                                                # it was settled, and is asked again
        self.put(".kit/kit.json", {"engine": "fake", "notice": "off"})
        more = [*day.ASKS, {"n": 4, "batch": None, "ask": "Blue?", "pick": "yes", "done": False}]
        self.assertEqual(tick(asks=more), [])
        self.put(".kit/kit.json", {"engine": "fake"})
        self.assertEqual(tick(asks=more), [])                                                 # switched on again: no old things

    def test_it_is_silent_while_the_owners_window_tells(self):
        told, clock = [], datetime.now()
        for quiet, silent in ((timedelta(minutes=9), True), (timedelta(minutes=-1), False), (timedelta(days=400), False), ((clock.timestamp() + 540) * 1000, True), (clock.timestamp() + 540, True), ((clock.timestamp() - 60) * 1000, False), ("soon", False), (None, False)):
            with self.subTest(quiet):
                for name in ("noticed.json", "window.json"):
                    (self.top / ".work/kit" / name).unlink(missing_ok=True)
                self.put(".work/kit/window.json", {"form": 1, "quiet": (clock + quiet).isoformat() if isinstance(quiet, timedelta) else quiet})
                said = []
                for _ in range(3):                          # then it runs out, or the file breaks: what still waits is told, once
                    told.clear()
                    notice.update(made(), "shop", lambda *say: told.append(say))
                    said.append(len(told))
                    self.put(".work/kit/window.json", '{"form": 1, "qui')
                self.assertEqual(said, [0, 1, 0] if silent else [1, 0, 0])


if __name__ == "__main__":
    unittest.main()
