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

    def say(self, to, text="Does the lid open?", by="ses_me"):
        """(exit code, what it said, {who got something: the texts})"""
        self.world()
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": by}):
            code, said = self.kit("say", to, text)
        return code, said, {sid: [m["text"] for m in got] for sid, got in self.record("kit/fake.json").get("messages", {}).items()}

    def test_one_agent_gets_it_with_who_says_it_and_how_to_answer(self):
        want = ("From: builder, another agent, not the owner\nDoes the lid open?\n\n"
                "Your reply here does not reach that agent. If it asks something, answer by running `kit say ses_me '<answer>'`, with no apostrophe in the answer.")
        for to, sid in (("architect", "ses_plan"),  # the one that rests for long is not in its way
                        ("Architect", "ses_plan"), ("the lid", None), ("lid", "ses_plan"), ("kettle", None), ("reviewer kettle", "ses_r1"),
                        ("kettle-2", "ses_r2"), ("designer", "ses_kind"), ("designer-look", "ses_kind"), ("coordinator", "ses_lead"),
                        ("ses_r2", "ses_r2"), ("ses_own", "ses_own"), ("ses_cold", "ses_cold")):  # an answer reaches also a chat of the owner's own, and one that rests for long
            with self.subTest(to=to):
                code, said, got = self.say(to)
                if to == "kettle":  # not the sender, and not `kettle-2`
                    sid = "ses_r1"
                if to == "the lid":
                    sid = "ses_plan"
                self.assertEqual((code, got), (0, {sid: [want]}), said)
                self.assertRegex(said, rf"^SAID to \S+ \".+\" {sid}\. ")
        self.assertEqual(self.say("ses_me", by="ses_plan")[2]["ses_me"][0].split("\n")[0], "From: architect, another agent, not the owner")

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
