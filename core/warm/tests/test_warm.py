"""look.py on a small database as the coding tool has it: how long and how old a chat is, its price, what the pings cost, and the
hint for a cold one."""
import contextlib
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from warm import cli, look

OPUS, HAIKU = "claude-agent/claude-opus-5-6", "claude-agent/haiku"
NOW = time.time()


def turn(ago, read=0, write=0, new=0, out=0, model=OPUS, kind="assistant", **more):
    """A request that ended `ago` minutes ago; `out` None: it has no number yet."""
    at, (provider, _, name) = int((NOW - ago * 60) * 1000), model.partition("/")
    return kind, at - 5000, {"time": {"completed": at}, "model": {"providerID": provider, "id": name}, **more, **(
        {} if out is None else {"tokens": {"input": new, "output": out, "reasoning": 0, "cache": {"read": read, "write": write}}})}


def said(ago, text, kind="synthetic"):
    return kind, int((NOW - ago * 60) * 1000), {"text": text}


class Warm(unittest.TestCase):
    def setUp(self):
        """A project with no models or roles of its own, wherever this file runs."""
        top = tempfile.TemporaryDirectory()
        self.addCleanup(top.cleanup)
        patch = mock.patch("common.main_checkout", lambda *_: Path(top.name))
        patch.start()
        self.addCleanup(patch.stop)

    def engine(self, **chats):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        db.execute("create table session_message (session_id, seq, type, time_created, data)")
        db.executemany("insert into session_message values (?, ?, ?, ?, ?)", [
            (sid, n, kind, at, json.dumps(data)) for sid, rows in chats.items() for n, (kind, at, data) in enumerate(rows)])
        return SimpleNamespace(database=lambda: contextlib.nullcontext(db), chats=lambda db: ([{"id": sid} for sid in chats], 0),
                               who=lambda sid: {"agent": "architect", "title": "x", "parent": "p"} if sid in chats else None)

    def test_how_long_and_how_old(self):
        for name, rows, want in (
                ("the newest one counts", [turn(90, read=9000), turn(5, read=100_000, write=49_000, new=1000)], (150_000, 5)),
                ("one that runs has no number", [turn(30, read=100_000), turn(5, out=None)], (100_000, 30)),
                ("a compaction since", [turn(30, read=200_000), turn(5, read=200_000, kind="compaction")], (None, 5)),
                ("a request after it", [turn(30, read=200_000), turn(9, kind="compaction"), turn(5, read=20_000)], (20_000, 5)),
                ("no request", [said(1, "hi")], None), ("a chat with nothing", [], None)):
            with self.subTest(name):
                got = look.last(self.engine(a=rows), ["a"]).get("a")
                self.assertEqual(got and (got["context"], round((NOW - got["at"]) / 60), got["model"]), want and (*want, OPUS))
        self.assertEqual(look.last(SimpleNamespace(), ["a"]), {})  # another coding tool
        for row, cold in ((turn(5, read=90_000, write=9000), False), (turn(5, read=9000, write=90_000), True)):
            self.assertIs(look.last(self.engine(a=[row]), ["a"])["a"]["cold"], cold)

    def test_the_sum(self):
        for model, size, want in ((OPUS, 250_000, 10), (OPUS, 15_000, 2), (OPUS, 0, 0), (HAIKU, 50_000, 4), (HAIKU, 150_000, 6), ("x/claude-opus-5-6", 250_000, 10),
                                  ("claude-agent/mine", 1, None)):
            with self.subTest(model):
                row = look.price(model, size)
                self.assertEqual(row and look.worth(row, size), want)
        self.assertEqual([look.price(HAIKU, n)["read"] for n in (100_000, 100_001)], [0.01, 0.05])

    def test_what_the_pings_cost(self):
        ping = said(40, f"{look.PING}: x")
        got = look.spent(self.engine(a=[turn(90, write=100_000), ping, turn(39, read=100_000, out=10), said(20, "a fix"), turn(19, read=100_000), ping,
                                        turn(1, read=60_000, write=40_000)]), "a")
        self.assertEqual((got[0], round(got[1], 4), got[2]), (2, 0.0202 + 0.212, 0.8))
        self.assertEqual(look.spent(self.engine(a=[turn(1)]), "a"), (0, 0, 0))

    def test_a_cold_chat_shows_both_prices(self):
        engine = self.engine(old=[turn(61, read=200_000)], warm=[turn(59, read=200_000)], small=[turn(90, read=40_000)], other=[turn(90, read=200_000, model="local/x")],
                             ses_kit1=[turn(90, read=200_000)], days=[turn(3000, read=200_000)])
        with mock.patch("common.engine", lambda: engine):
            for sid, want in (("old", 1), ("days", 1), ("warm", 0), ("small", 0), ("other", 0), ("ses_kit1", 0), ("gone", 0)):
                with self.subTest(sid):
                    text = look.hint(sid)
                    self.assertEqual((text[:6], cli.answer(text)), ("COLD: ", 1) if want else ("", 0))
            self.assertRegex(look.hint("old"), r"200k tokens anew, about \$1\.00\. A new one pays for its rules, about \$0\.0\d")

    def test_after_how_long_it_is_cold(self):
        found = look.times(self.engine(a=[turn(200, read=50_000), turn(150, read=50_000), turn(80, write=50_000), turn(40, read=50_000), turn(39, read=1000)]))
        self.assertEqual(found, {("claude-agent", 45, 55): [0, 1], ("claude-agent", 60, 70): [1, 1], ("claude-agent", 30, 45): [0, 1]})


if __name__ == "__main__":
    unittest.main()