"""planning.py: a role that ended without its file is told of once, and one that works or handed in is not."""
import os
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import common
from roles import roles, start
from tick import facts
from tick.rules import planning
from world import World, ago

PASS = ".work/plan/p1/pass.md"


def session(sid, role="product", parent="chat", idle=10, began=60, **more):
    """It stands still for `idle` minutes; None: at work."""
    at = None if idle is None else ago(idle)
    return {"id": sid, "role": role, "title": "Plan it", "parent": parent, "ours": False, "busy": idle is None, "waits": False, "idle_since": at,
            "last": at or ago(0), "began": ago(began), "failed": None, "stopped": None, "updated": at or ago(0), "closed": False, **more}


class Planning(World):
    def setUp(self):
        super().setUp()
        self.table, self.known, self.shut = roles.table(common.main_checkout()), {"chat"}, False

    def look(self, *sessions, older=(), acts=None, **more):
        """[(who is told, the text)] of one look."""
        engine = SimpleNamespace(who=lambda sid: {"agent": "x", "closed": self.shut} if sid in self.known else None,
                                 sessions=lambda hours: [*sessions, *(s for s in older if time.time() - facts.seconds(s["updated"]) < hours * 3600)])
        self.b = SimpleNamespace(sessions={s["id"]: s for s in sessions}, roles=self.table, acts=acts or {}, engine=engine, now=time.time(), **{"away": None, "gap": False, **more})
        found = planning.look(self.b, engine, time.time())
        self.keys = [x["key"] for x in found]
        return [(act[1] if act[0] == "send" else "coordinator", act[-1]) for act in (x["act"] for x in found)]

    def record(self, began=60, role="product", result=PASS, **more):
        shape = {"at": ago(began), "role": role, "by": "chat", "by_role": "coordinator", "title": "Plan it", "result": result, "asked": None, **more}
        self.put("kit/started/20260110T100000-product.json", shape)

    def file(self, minutes, name=PASS):
        self.put(name.removeprefix(".work/"), "x")
        os.utime(self.tree / name, (time.time() - 60 * minutes,) * 2)

    def test_who_is_told_of_what(self):
        limit = {"failed": "usage limit reached"}
        for name, sessions, file, want in (
                ("ended", [session("a")], None, "`product` \"Plan it\" ended, and .work/plan/p1/pass.md is not there"),
                ("its session is named", [session("a")], None, "`sessionID` a"),
                ("failed", [session("a", failed="no such model")], None, "broke off: no such model"),
                ("stopped", [session("a", stopped=ago(10))], None, "was stopped"),
                ("only an old file", [session("a")], 90, "is older than its start"),
                ("handed in", [session("a")], 20, None),
                ("at work", [session("a", idle=None)], None, None),
                ("it waits on a command", [session("a", waits=True)], None, None),
                ("it ended a moment ago", [session("a", idle=1)], None, None),
                ("its own child works", [session("a"), session("b", "pregroomer", "a", idle=None)], None, None),
                ("its own child ended", [session("a"), session("b", "pregroomer", "a")], None, "`product` \"Plan it\" ended"),
                ("at a used-up limit", [session("a", **limit)], None, None),
                ("its own child stands at one", [session("a"), session("b", "pregroomer", "a", **limit)], None, None),
                ("so many tokens a minute", [session("a", failed="rate limit: 4000 tokens per minute")], None, None),
                ("a limit that does not pass", [session("a", failed="input exceeds the context limit")], None, "broke off: input exceeds the context limit"),
                ("the limit is long gone", [session("a", idle=400, **limit)], None, "broke off: usage limit reached"),
                ("the nearest of two", [session("a", began=300), session("b", began=59, idle=None)], None, None),
                ("another one's", [session("a", parent="other"), session("b", "hand"), session("c", title="x")], None, None)):
            with self.subTest(name):
                self.setUp()
                self.record(began=500 if name.startswith("the limit") else 60)
                if file:
                    self.file(file)
                said = self.look(*sessions)
                self.assertEqual([who for who, _ in said], ["chat"] * bool(want))
                self.assertIn(want or "", said[0][1] if want else "")

    def test_it_is_settled_once(self):
        self.record()
        self.file(20)
        self.assertEqual(self.look(session("a")), [])
        self.assertEqual(start.started()[0]["ended"], "handed in")
        os.unlink(self.tree / PASS)
        self.assertEqual(self.look(session("a")), [])  # what became of the file is no news
        self.record()
        self.assertEqual(self.look(), [])
        self.assertEqual(start.started()[0]["ended"], "never began")
        self.record(began=1)
        self.assertEqual((self.look(), start.started()[0].get("ended")), ([], None))  # its session is not listed yet

    def test_who_writes_such_a_record_once_more_holds_its_lock(self):
        """Both read it first: without the lock the second one writes over what the first has just said."""
        self.record(), self.file(20)
        write, seen = common.write, []

        def looked(path, what):
            if path.parent == start._folder():
                seen.append((what.get("ended"), common.locked("started")))
            write(path, what)
        with mock.patch.object(common, "write", looked):
            self.look(session("a"))
            start._again(start.started())
        self.assertEqual(seen, [("handed in", True), (None, True)])
        gone = start.started()[0]
        gone["path"].unlink()
        planning._settle(gone, "handed in")  # swept away since the look: it does not come back
        self.assertEqual(start.started(), [])

    def test_a_second_message_in_the_same_moment_is_still_owed(self):
        """The coordinator wrote to that session after the look had read the record: the file is owed anew, and the tick marked it as handed in."""
        for file, sessions in ((True, [session("a")]), (False, [])):
            with self.subTest(file=file):
                self.record()
                if file:
                    self.file(20)
                read, once = start.started, [start._again]

                def late():
                    rows = read()
                    if once:
                        once.pop()(rows)
                    return rows
                with mock.patch.object(start, "started", late):
                    self.look(*sessions)
                self.assertIsNone(start.started()[0].get("ended"))

    def test_after_days_and_with_nobody_there(self):
        self.record(began=4000)
        old = session("a", idle=3900, began=4000)
        self.assertEqual([who for who, _ in self.look(older=[old])], ["chat"])
        self.assertEqual(self.look(older=[old], gap=True), [])
        self.assertEqual(self.look(older=[old], away="closed"), [])
        for self.shut, days, want in ((False, 0, "chat"), (True, 0, "coordinator"), (True, 3, "coordinator")):  # a chat they closed stays closed
            with self.subTest(closed=self.shut, days=days):
                chat = session("chat", "coordinator", None, closed=self.shut)
                self.assertEqual([who for who, _ in self.look(*[chat][days:], older=[old])], [want])
        self.known = set()
        self.assertEqual([who for who, _ in self.look(older=[old])], ["coordinator"])
        self.assertEqual(len(self.keys[0].split(":")), 3)

    def test_a_chat_that_the_owner_opened(self):
        self.file(20)
        own = session("a", parent=None)
        for sessions, want in (([own], 1), ([session("a", parent=None, idle=None)], 0), ([session("a", parent=None, began=15)], 0),
                               ([session("a", "auditor", None)], 0), ([session("a", parent=None, ours=True)], 0),
                               ([own, session("b", parent=None, began=30)], 1)):
            with self.subTest(sessions=sessions):
                said = self.look(*sessions)
                self.assertEqual([who for who, _ in said], ["coordinator"] * want)
        self.assertIn("planning:b:", self.keys[0])  # the one that was begun last
        self.file(20, ".work/design/a/review.md")
        self.assertIn(".work/design/a/review.md: read it", self.look(session("d", "designer", None))[0][1])
        self.record()
        self.assertEqual(self.look(own), [])  # a started role's file

    def test_the_page_and_the_tick(self):
        self.record()
        self.look(session("a", idle=None))
        self.assertEqual([(x["role"], x["title"], x["result"], x["at_work"]) for x in planning.open(self.b)], [("product", "Plan it", PASS, True)])
        chat = session("chat", "coordinator", None, idle=None)
        self.put("kit/fake.json", {"sessions": [chat, session("a")], "messages": {}})
        first, second = (self.tick()[0] for _ in range(2))
        self.assertEqual([len([x for x in calls if "is not there" in x]) for calls in (first, second)], [1, 0])
        self.put("kit/state.json", {"last_ok": ago(1), "mode": {"all": "live"}})
        heard, new = [], session("new", "coordinator", None, idle=None)
        for more in ([], [], [new], [new]):  # their chat is closed, and no coordinator is there: the next one that opens hears it
            self.put("kit/fake.json", {"sessions": [{**chat, "closed": True}, session("a"), *more], "messages": {}})
            heard.append(len([x for x in self.tick()[0] if "is not there" in x]))
            self.assertTrue(self.read("kit/fake.json")["sessions"][0]["closed"])
        self.assertEqual(heard, [0, 0, 1, 0])


if __name__ == "__main__":
    unittest.main()
