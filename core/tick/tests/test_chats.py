"""chats.py in the made world: who is kept warm and how often, and what a chat over the owner's `context` is told."""
import contextlib
import io
import unittest
from types import SimpleNamespace
from unittest import mock

import common
import tick
from tick import facts
from warm import cli, look
from world import World, ago

OPUS = "claude-agent/claude-opus-5-6"


class Chats(World):
    def setUp(self):
        super().setUp()
        self.put("kit/state.json", {"last_ok": ago(1), "mode": {"all": "off", "chats": "live"}})
        self.sizes, self.full, self.cold = {}, None, False
        self.old_began, self.new_began = ago(120), ago(6)
        self.limit = SimpleNamespace(pacer=lambda: True, known=lambda now: self.full is not None, stops=lambda now: "95 % of the weekly usage limit is gone" if self.full else None)
        self.full = False
        for patch in (mock.patch.object(tick, "limit", self.limit, create=True), mock.patch.object(look, "last", self.last)):
            patch.start()
            self.addCleanup(patch.stop)

    def anew(self):
        self.doCleanups()  # else a message counts twice
        self.setUp()

    def last(self, engine, sids):
        """`sizes`: {title: (tokens, minutes since its last request, the model)}."""
        rows = {self.session(title)["id"]: row for title, row in self.sizes.items()}
        return {sid: {"context": rows[sid][0], "at": facts.seconds(ago(rows[sid][1])), "model": (*rows[sid], OPUS)[2], "cold": self.cold} for sid in sids if sid in rows}

    def pings(self):
        return [x for x in self.tick()[0] if look.PING in x]

    def say(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["warm", *args])
        return code, out.getvalue().strip()

    def test_who_is_pinged(self):
        for name, state, session, size, settings, want in (
                ("in review", "checking", {}, (150_000, 46), {}, 1), ("not yet", "checking", {}, (150_000, 44), {}, 0),
                ("too near to the hour", "checking", {}, (150_000, 56), {}, 0), ("cold", "checking", {}, (150_000, 61), {}, 0),
                ("merged", "merged", {}, (150_000, 46), {}, 0), ("closed", "closed", {}, (150_000, 46), {}, 0), ("mergeable: nothing comes", "mergeable", {}, (150_000, 46), {}, 0),
                ("building", "building", {}, (150_000, 46), {}, 0), ("a lost gate", "gate-lost", {}, (150_000, 46), {}, 0),
                ("at work", "checking", {"busy": True}, (150_000, 46), {}, 0), ("a command of its own runs", "checking", {"waits": True}, (150_000, 46), {}, 0),
                ("the owner stopped it", "checking", {"stopped": ago(46)}, (150_000, 46), {}, 0), ("it broke off", "checking", {"failed": "limit"}, (150_000, 46), {}, 0),
                ("closed chat", "checking", {"closed": True}, (150_000, 46), {}, 0), ("no number", "checking", {}, None, {}, 0),
                ("just compacted", "checking", {}, (None, 46), {}, 0), ("not measured", "checking", {}, (150_000, 46, "openai/gpt"), {}, 0),
                ("the same model of another provider", "checking", {}, (150_000, 46, "openrouter/claude-opus-5-6"), {}, 0),
                ("no price", "checking", {}, (150_000, 46, "claude-agent/mine"), {}, 0), ("switched off", "checking", {}, (150_000, 46), {"warm": "off"}, 0),
                ("the limit", "checking", {}, (150_000, 46), {"full": True}, 0), ("no number of the limit", "checking", {}, (150_000, 46), {"full": None}, 0)):
            with self.subTest(name):
                self.anew()
                self.full = settings.pop("full", False)
                self.settings(settings)
                self.batch("a", state, since=50)
                self.sessions({"builder a": {"idle": 46, **session}})
                self.sizes = {"builder a": size} if size else {}
                self.assertEqual(len(self.pings()), want)
                if want:
                    self.assertEqual(self.pings(), [])  # its answer is not in yet

    def test_a_stopped_batch_and_a_part_that_is_not_there(self):
        self.batch("a", "checking", since=50)
        self.sessions({"builder a": {"idle": 46}})
        self.sizes = {"builder a": (150_000, 46)}
        self.put("kit/state.json", {**self.read("kit/state.json"), "stopped": {"a": {"mark": "<a2>", "state": "checking", "why": "x", "at": ago(1)}}})
        self.assertEqual(self.pings(), [])
        with mock.patch.dict("sys.modules", {"tick.limit": None}), mock.patch.object(tick, "limit", create=True):
            del tick.limit
            self.assertIn("nobody here knows", look.limited(0))
            tick.limit = None

    def test_never_more_than_the_sum_and_none_after_the_merge(self):
        most = 6  # of this model at this size; `warm/tests/test_warm.py` has the sum of the others
        self.batch("a", "checking", since=50)
        self.sizes, sent = {"builder a": (150_000, 46, "claude-agent/haiku")}, 0
        for _ in range(most + 2):
            self.sessions({"builder a": {"idle": 46}})
            sent += len(self.pings())
            self.age(46)
        self.assertEqual(sent, most)
        self.assertIn(f"LEFT a, its builder: {most} pings went out", self.say("--why", "a")[1].splitlines()[0])
        self.anew()
        self.batch("a", "checking", since=50)
        self.sessions({"builder a": {"idle": 46}})
        self.sizes = {"builder a": (150_000, 46)}
        self.assertEqual(len(self.pings()), 1)
        self.age(46)
        self.batch("a", "merged")
        self.sessions({"builder a": {"idle": 46}})
        self.assertEqual(self.pings(), [])

    def test_a_ping_that_paid_for_all_is_the_last(self):
        self.batch("a", "checking", since=50)
        self.sizes, self.cold = {"builder a": (150_000, 46)}, True
        for want in (1, 0):  # the first look sees a cold answer of the builder's own: that says nothing of a ping
            self.sessions({"builder a": {"idle": 46}})
            self.assertEqual(len(self.pings()), want)
            self.age(46)
        self.assertIn("paid for the whole chat anew", self.say("--why", "a")[1])

    def test_a_ping_that_failed_is_not_blamed_for_a_cold_answer(self):
        self.batch("a", "checking", since=50)
        self.sessions({"builder a": {"idle": 46}})
        self.sizes, self.cold = {"builder a": (150_000, 46)}, True  # the builder's own last answer was cold
        with mock.patch("engine.fake.send", side_effect=common.Refused("no server", "x")):
            self.tick()
        self.assertEqual(len(self.pings()), 1)

    def test_a_ping_that_fails_stops_no_job(self):
        self.put("kit/state.json", {"last_ok": ago(1), "mode": {"all": "off", "chats": "live", "breaker": "live"}})
        self.batch("a", "checking", since=50)
        self.sessions({"builder a": {"idle": 46}})
        self.sizes = {"builder a": (150_000, 46)}
        with mock.patch("engine.fake.send", side_effect=common.Refused("no server", "x")):
            for _ in range(3):
                self.tick()
        state = self.read("kit/state.json")
        self.assertEqual(([act["tries"] for key, act in state["acts"].items() if ":ping-" in key], state["stopped"]), ([2], {}))
        self.assertIn("LEFT a, its builder: two pings failed", self.say("--why", "a")[1])  # and promises no third

    def test_no_ping_is_promised_without_the_clock(self):
        for state, want in (({"last_ok": ago(1), "mode": {}}, "tick mode chats live"), ({"last_ok": ago(60), "mode": {"all": "live"}}, "the clock does not run"),
                            ({"last_ok": ago(1), "mode": {"all": "live"}}, "KEPT a")):
            with self.subTest(want):
                self.batch("a", "checking", since=50)
                self.sessions({"builder a": {"idle": 46}})
                self.sizes = {"builder a": (150_000, 46)}
                self.put("kit/state.json", state)
                self.assertIn(want, self.say("--why", "a")[1])

    def test_a_chat_that_is_not_shortened_is_named_once(self):
        named = lambda: [x for x in self.tick()[0] if "was not shortened" in x]
        for size, idle, want in ((419_000, 1, 0), (421_000, 11, 0), (421_000, 1, 1)):  # not to a coordinator that rests
            self.sessions({"coordinator": {"idle": idle}})
            self.sizes = {"coordinator": (size, 1)}
            self.assertEqual(len(named()), want)
        self.assertEqual(named(), [])
        self.settings({"context": 200_000})  # another line, once more
        self.assertEqual((len(named()), len(named())), (1, 0))

    def test_a_long_chat_is_told_once(self):
        told = lambda: [x for x in self.tick()[0] if "over the owner's `context`" in x]
        for name, title, session, size, settings, want in (
                ("just under", "coordinator", {}, 350_000, {}, 0), ("over", "coordinator", {}, 351_000, {}, 1), ("the owner's number", "coordinator", {}, 91_000, {"context": 90_000}, 1),
                ("a builder at work", "builder a", {"busy": True}, 351_000, {}, 1), ("one that rests", "builder a", {}, 351_000, {}, 0),
                ("a chat of his that rests", "coordinator", {"idle": 11}, 351_000, {}, 0), ("closed", "coordinator", {"closed": True}, 351_000, {}, 0),
                ("no role of the kit", "general", {}, 351_000, {}, 0), ("no number", "coordinator", {}, None, {}, 0)):
            with self.subTest(name):
                self.anew()
                self.settings(settings)
                self.sessions({title: session})
                self.sizes = {title: (size, 1)}
                first = told()
                self.assertEqual((len(first), "tell the owner to open a new chat" in "".join(first)), (want, bool(want) and title == "coordinator"))
                self.assertEqual(["hand it in as your brief says" in x for x in first], [title == "builder a"] * want)  # no other chat could take the job over
                self.assertEqual([look.WAY in x for x in first], [title != "builder a"] * want)  # who asks and ends its turn stands still
                self.assertEqual((told(), told()), ([], []))
        self.anew()
        self.sessions({"coordinator": {}})
        for size, want in ((351_000, 1), (None, 0), (351_000, 1)):  # small again by a compaction, then long anew
            self.sizes = {"coordinator": (size, 1)}
            self.assertEqual(len(told()), want)

    def two(self, old=None, new=None, job=None, **more):
        """Two open coordinator chats: the owner wrote in `old` 60 minutes ago, and by accident in `new` 5 minutes ago.
        `job`: the chat that started `a`; "terminal": none did; None: its record is an older one, which says nothing of it."""
        self.sessions({"old": {"role": "coordinator", "idle": 55, "began": self.old_began, "messages": [["owner", 60, "go"]], **(old or {})},
                       "new": {"role": "coordinator", "idle": 4, "began": self.new_began, "messages": [["owner", 5, "go"]], **(new or {})}, **more})
        if job:
            self.put("a/batch.json", {**self.read("a/batch.json"), "chat": None if job == "terminal" else self.session(job)["id"]})

    def lines(self):
        """What `Now.md` has to say of it."""
        return [act["what"] for key, act in self.read("kit/state.json")["acts"].items() if key.endswith(":two:page")]

    def test_two_coordinator_chats_at_work_are_told_of_each_other_once(self):
        """The owner's words: "what if i accidentally run another one? it means old one gets news and new ones what executes the work don't?\""""
        self.batch("a", "building")
        self.two(job="old")
        said = self.tick()[0]
        self.assertEqual([x.split(":")[0] for x in said], ["to old", "to new"])
        for text, words in zip(said, (["this one", '"new"', "go there", "a, still open", "Start nothing new"], ["this one", '"old"', "come to you", "a, still open", "Do not start that work again"])):
            for word in (*words, "Say it to the owner now", "close the other"):
                self.assertIn(word, text)
        (line,) = self.lines()
        for word in ('"new"', '"old"', "a, still open", "close the other"):
            self.assertIn(word, line)
        self.assertEqual((self.tick()[0], self.lines()), ([], [line]))
        self.two(old={"messages": [["owner", 60, "go"], ["owner", 1, "here, please"]]}, job="old")  # back in the old one, and the new one has no work
        self.assertEqual((self.tick()[0], self.lines()), ([], []))
        self.two(job="old")
        self.assertEqual((self.tick()[0], self.lines()), ([], [line]), "the page says it again, no chat is woken again")
        self.two(old={"closed": True}, job="old")
        self.assertEqual((self.tick()[0], self.lines()), ([], []))

    def test_when_two_open_coordinator_chats_are_no_conflict(self):
        kid = {"hand": {"role": "hand", "parent": "old", "busy": True}}
        for name, state, how, want in (
                ("the old one only stands open", "building", {"job": "terminal"}, 0), ("it works", "building", {"old": {"busy": True}, "job": "terminal"}, 2), ("a child of it works", "building", {**kid, "job": "terminal"}, 2),
                ("its command runs", "building", {"old": {"waits": True}, "job": "terminal"}, 2), ("its job", "building", {"job": "old"}, 2), ("the job of the one with the news", "building", {"job": "new"}, 0),
                ("a job that its child started", "building", {"hand": {"role": "hand", "parent": "old"}, "job": "hand"}, 2),
                ("its job is in", "merged", {"job": "old"}, 0), ("its job was closed", "closed", {"job": "old"}, 0),
                ("the old one is closed", "building", {"old": {"closed": True}, "job": "old"}, 0),
                ("the new one works, and they wrote last in the old one", "building", {"old": {"messages": [["owner", 1, "go"]]}, "new": {"busy": True}, "job": "terminal"}, 2),
                ("an older record: nobody knows who started it", "building", {}, 2), ("the same, from before the old chat began", "building", {"since": 130}, 0)):
            with self.subTest(name):
                self.anew()
                self.batch("a", state, since=how.pop("since", 60))
                self.two(**how)
                said = self.tick()[0]
                self.assertEqual((len(said), len(self.lines())), (want, want // 2), said)
                self.assertEqual(["perhaps a, still open (no record says which chat started it)" in x for x in said], [name.startswith("an older")] * want)

    def test_a_full_chat_that_goes_over_to_a_new_one_is_no_conflict(self):
        for name, messages, want in (("told to end", [], 0), ("the owner lets it go on", [["owner", 1.5, "go"], ["agent", 1, 'Owner yes: "go on here please"']], 2)):
            with self.subTest(name):
                self.anew()
                self.batch("a", "building")
                self.sizes = {"old": (351_000, 1)}
                self.sessions({"old": {"role": "coordinator", "busy": True}})
                self.assertEqual(len(self.tick()[0]), 1)  # told that it is full
                self.age(3)
                with mock.patch.object(common.engine(), "owner_said", lambda words: {"at": ago(1.2)}):
                    self.two(old={"busy": True, "messages": [["owner", 60, "go"], *messages]}, new={"messages": [["owner", 0.5, "go"]]}, job="old")
                    self.assertEqual((len(self.tick()[0]), len(self.lines())), (want, want // 2))

    def test_what_the_guard_is_answered(self):
        chat, late = "ses_coordinator", "2099-01-01T00:00:00"
        self.sessions({"coordinator": {}})
        self.sizes = {"coordinator": (351_000, 1)}
        self.assertEqual(self.say("--check", chat), (0, ""))  # nobody told it yet
        self.tick()
        for name, size, messages, want in (
                ("over", 351_000, [], "FULL: "), ("small again", 90_000, [], ""), ("no number", None, [], ""),
                ("a quote of what he said since", 351_000, [("owner", late, "yes, go on here please"), ("agent", late, 'Fine.\nOwner yes: "go on here please"')], "FREE"),
                ("he said it before", 351_000, [("owner", ago(60), "yes, go on here please"), ("agent", late, 'Owner yes: "go on here please"')], "FULL: "),
                ("he never said it", 351_000, [("agent", late, 'Owner yes: "go on here please"')], "FULL: "),
                ("the empty form", 351_000, [("agent", late, look.WAY), ("code", late, look.WAY)], "FULL: "),
                ("his own line", 351_000, [("owner", late, 'Owner yes: "go on"')], "FREE")):
            with self.subTest(name):
                self.sizes = {"coordinator": (size, 1)}
                world = self.read("kit/fake.json")
                world["messages"] = {chat: [{"id": str(i), "at": at, "who": who, "text": text, "tools": [], "aborted": False, "failed": None} for i, (who, at, text) in enumerate(messages)]}
                self.put("kit/fake.json", world)
                code, said = self.say("--check", chat)
                self.assertEqual((said[:6], code), (want, int(want == "FULL: ")))

    def test_a_job_is_sent_to_no_owner(self):
        self.batch("a", "building")
        self.sessions({"builder a": {"busy": True}})
        self.sizes = {"builder a": (351_000, 1)}
        self.tick()
        code, said = self.say("--check", self.session("builder a")["id"])
        self.assertEqual((said[:6], code, "ask them" in said, said.endswith("goes through the shell.")), ("FULL: ", 1, False, True))

    def test_the_command(self):
        self.batch("a", "checking", since=50)
        self.batch("b", "merged")
        self.sessions({"coordinator": {}, "builder a": {"idle": 20}, "architect": {"idle": 90, "parent": "coordinator"}})
        self.sizes = {"coordinator": (360_000, 1), "builder a": (150_000, 20), "architect": (100_000, 90)}
        with mock.patch.object(look, "spent", lambda *_: (3, 0.09, 1.0)):
            said = self.say()[1]
        self.assertRegex(said, r"(?s)KEPT a, its builder: the next ping is due at .*150k tokens, stands still for (19|20) minutes; 3 pings so far: \$0\.090, 100% read .*cold start: \$0\.75")
        self.assertIn("360k tokens, past the 350k of `context`", said)
        self.assertNotIn("architect", said)
        self.assertIn("COLD, stands still for ", self.say("--role", "architect")[1])
        self.assertIn("LEFT b, its builder: no work is coming: it is merged", self.say("--why", "b")[1])
        for args in (("--why", "none"), ("x",)):
            self.assertRaises(common.Refused, self.say, *args)


if __name__ == "__main__":
    unittest.main()