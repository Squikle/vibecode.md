"""say.py: one message from an agent into the chat of another one."""
import datetime
import os
from unittest import mock

import common
from scratch import Working


def chat(sid, role, title, rests=0, **more):
    """A chat that is at work, or rests for so many minutes."""
    now = datetime.datetime.now()
    since = (now - datetime.timedelta(minutes=rests)).isoformat(timespec="seconds")
    return {"id": sid, "role": role, "title": title, "parent": "ses_lead", "ours": False, "busy": not rests, "waits": False,
            "idle_since": since if rests else None, "stopped": None, "failed": None, "last": since, "updated": now.isoformat(timespec="seconds"), "closed": False, **more}


TEAM = [chat("ses_lead", "coordinator", "The day", parent=None), chat("ses_me", "builder", "builder kettle"),
        chat("ses_plan", "architect", "Where the lid goes", 58), chat("ses_old", "architect", "Where the spout goes", 300),
        chat("ses_r1", "reviewer", "reviewer kettle", 1), chat("ses_r2", "reviewer", "reviewer kettle-2"),
        chat("ses_kind", "designer-look", "Colours"), chat("ses_cold", "librarian", "Shorter docs", 62),
        chat("ses_shut", "auditor", "Is it good", 1, closed=True), chat("ses_help", "helper", "Count the cups"),
        chat("ses_own", "build", "Their own chat", parent=None),
        chat("ses_stop", "researcher", "Bring it in", 2, stopped="2026-01-10T10:00:00"), chat("ses_fail", "hand", "Wash the cups", 2, failed="limit reached")]


class Say(Working):
    def setUp(self):
        super().setUp()
        config = common.read(self.top / ".kit/kit.json")
        common.write(self.top / ".kit/kit.json", {**config, "roles": {"designer": {"kinds": {"look": {"model": "sonnet-5.6", "his": "2026-01-10"}}}}})
        self.world()

    def world(self, **more):
        self.put("kit/fake.json", {"sessions": TEAM, **more})

    def say(self, to, text="Does the lid open?", by="ses_me", *more):
        """(exit code, what it said, {who got something: the texts})"""
        self.world()
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": by}):
            code, said = self.kit("say", to, text, *more)
        return code, said, {sid: [m["text"] for m in got] for sid, got in self.record("kit/fake.json").get("messages", {}).items()}

    def test_one_agent_gets_it_with_who_says_it_and_how_to_answer(self):
        want = r"\[builder ses_me, an agent, \d\d:\d\d\. Answer: kit say ses_me '<text>'\]\nDoes the lid open\?"
        for to, sid in (("architect", "ses_plan"),  # the one that rests for long is not in its way
                        ("Architect", "ses_plan"), ("the lid", None), ("lid", "ses_plan"), ("kettle", None), ("reviewer kettle", "ses_r1"),
                        ("kettle-2", "ses_r2"), ("designer", "ses_kind"), ("designer-look", "ses_kind"), ("coordinator", "ses_lead"),
                        ("ses_r2", "ses_r2"), ("ses_pl", "ses_plan"), ("ses_col", "ses_cold"), ("ses_own", "ses_own"), ("ses_cold", "ses_cold")):  # an answer reaches also a chat of the owner's own, and one that rests for long
            with self.subTest(to=to):
                code, said, got = self.say(to)
                if to == "kettle":  # not the sender, and not `kettle-2`
                    sid = "ses_r1"
                if to == "the lid":
                    sid = "ses_plan"
                self.assertEqual((code, [*got]), (0, [sid]), said)
                self.assertRegex(got[sid][0], rf"\A{want}\Z")
                self.assertRegex(said, rf"^SAID to \S+ \".+\" {sid}\. ")
        self.assertTrue(self.say("ses_me", by="ses_plan")[2]["ses_me"][0].startswith("[architect ses_plan, an agent, "))

    def test_an_id_that_begins_as_another_one_is_given_whole(self):
        twins = [chat(f"ses_kit12345{x}", "builder", f"builder {x}") for x in "ab"]
        with mock.patch(f"{__name__}.TEAM", TEAM + twins):
            self.assertIn("Answer: kit say ses_kit12345a '", self.say("lid", by="ses_kit12345a")[2]["ses_plan"][0])
            code, said, got = self.say("ses_kit12345")
            self.assertEqual((code, got, "2 fit" in said), (1, {}, True), said)

    def test_what_needs_no_answer_wakes_nobody(self):
        for to, sid, words in (("lid", "ses_plan", "It waits for their next turn"), ("kettle-2", "ses_r2", "before their next step")):
            code, said, got = self.say(to, "The lid is in.", "ses_me", "--fyi")
            self.assertRegex(got[sid][0], r"\A\[builder ses_me, an agent, \d\d:\d\d\]\nThe lid is in\.\Z")
            self.assertEqual((code, words in said), (0, True), said)
            self.assertEqual(next(s["busy"] for s in common.engine().sessions() if s["id"] == sid), sid == "ses_r2")
        for to, words in (("ses_cold", "leave out --fyi"), ("ses_col", "leave out --fyi"), ("librarian", "ask who started you"), ("ses_stop", "stopped by the owner")):  # it might never be read
            code, said, got = self.say(to, "The lid is in.", "ses_me", "--fyi")
            self.assertEqual((code, got, words in said), (1, {}, True), said)

    def test_what_goes_to_the_coordinator_waits_until_its_turn_has_ended(self):
        kept = lambda sid: [(m.get("later", False), m["by"]) for m in self.record("kit/fake.json")["messages"][sid]]
        for to, more, waits in (("coordinator", (), True), ("coordinator", ("--fyi",), True), ("kettle-2", (), False)):
            with self.subTest(to=to, more=more):
                sid, (code, said, _) = {"coordinator": "ses_lead"}.get(to, "ses_r2"), self.say(to, "URGENT: the lid is off", "ses_me", *more)
                self.assertEqual((code, kept(sid), "once that turn has ended" in said), (0, [(waits, "builder")], waits), said)
                self.assertNotIn("before their next step", said)
        self.put("one-at-a-time.off", "")
        self.assertIn("before their next step", self.say("coordinator", "x", "ses_me", "--fyi")[1])
        self.assertEqual(kept("ses_lead"), [(False, "builder")])

    def test_the_sender_hears_how_to_end(self):
        self.assertIn("end with the one word: said. A result your starter waits for still goes", self.say("lid")[1])
        self.assertIn("Your final answer goes there too", self.say("ses_lead")[1])

    def test_a_send_that_breaks_off_is_not_called_unsent(self):
        with mock.patch.object(common.engine(), "send", side_effect=common.Refused("stopped after 60 s", "is OpenCode running?", 2)):
            code, said, _ = self.say("lid")
        self.assertEqual((code, "not known whether it reached architect" in said, "stopped after 60 s" in said, "before you say it again" in said), (2, True, True, True), said)

    def test_nothing_is_sent_where_it_is_not_clear_or_dear(self):
        for to, by, code, words in (
                ("reviewer", "ses_me", 1, ("2 fit", "ses_r1", "ses_r2")),
                ("librarian", "ses_me", 1, ("rests for over 60 minutes",)),
                ("researcher", "ses_me", 1, ("stopped by the owner",)), ("ses_stop", "ses_me", 1, ("stopped by the owner",)), ("hand", "ses_me", 1, ("broke off: limit reached",)),
                ("integrator", "ses_me", 1, ("no other agent fits", "ses_plan")), ("helper", "ses_me", 1, ("no other agent fits",)),  # it cannot answer
                ("build", "ses_me", 1, ("no other agent fits",)), ("auditor", "ses_me", 1, ("no other agent fits",)),
                ("ses_me", "ses_me", 1, ("no other agent fits",)), ("architect", "ses_gone", 1, ("who says it is not known",)),
                ("architect", "", 1, ("who says it is not known",)), (" ", "ses_me", 2, ("nothing to say",))):
            with self.subTest(to=to, by=by):
                got = self.say(to, by=by)
                self.assertEqual((got[0], got[2]), (code, {}), got[1])
                for word in words:
                    self.assertIn(word, got[1])
                for sid in ("ses_old", "ses_cold", "ses_stop", "ses_fail"):  # an id would invite a way round
                    self.assertNotIn(sid, got[1])
        self.assertEqual(self.say("architect", " ")[0], 2)
        with mock.patch.object(common.engine(), "who", return_value={"agent": "builder"}):  # it knows the chats of every project
            self.assertEqual(self.say("architect", by="ses_far")[::2], (1, {}))

    def test_the_same_words_twice_come_twice_and_short_memory_wakes_nobody(self):
        self.world()
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": "ses_me"}):
            self.assertEqual([self.kit("say", "ses_r2", "Done?")[0] for _ in range(2)], [0, 0])
            self.assertEqual(len(common.engine().messages("ses_r2")), 2)
            self.world(free_gb=4)
            code, said = self.kit("say", "architect", "Done?")
            self.assertEqual((code, "of memory free" in said), (3, True), said)  # 3: "not now"
            self.assertEqual(self.kit("say", "ses_r2", "Done?")[0], 0)  # that one is awake already
