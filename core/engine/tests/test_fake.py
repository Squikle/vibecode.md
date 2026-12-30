"""fake.py and said.py: what the other parts build against."""
import contextlib
import datetime
import io
import sqlite3
import unittest
from unittest import mock

import common
from engine import fake, said, turns
from scratch import Project

NOW = datetime.datetime(2026, 1, 10, 12, 0)
TEXTS = [{"sid": "s1", "at": "2026-01-10T11:00:00", "text": "Yes, delete them!"},
         {"sid": "s2", "at": "2026-01-08T10:00:00", "text": "Up to 4 builders; ship it by hand / or not."},
         {"sid": "s3", "at": "2026-01-10T09:00:00", "text": "ship it"},
         {"sid": "s4", "at": "2026-01-07T09:00:00", "text": "go on"},
         {"sid": "s5", "at": "2026-01-06T09:00:00", "text": "yeah those old tsts can go, i dont ned them annymore"},
         {"sid": "s6", "at": "2026-01-06T10:00:00", "text": "no, do not remove the search tests. You may merge."},
         {"sid": "s7", "at": "2026-01-06T08:00:00", "text": "keep the old search tests"},
         {"sid": "s8", "at": "2026-01-10T11:30:00", "text": "yes"},
         {"sid": "s9", "at": "2026-01-05T08:00:00", "text": "Keep the old search tests"}]


class Said(Project):
    def test_a_quote_is_found_only_where_it_stands(self):
        for quote, sid in (("yes delete THEM", "s1"), ("up to 4   builders", "s2"), ("up to 4 ... ship it by hand", "s2"),
                           ("up to 4 builders / ship it by", "s2"), ("up to 5 builders", None),
                           ("up to 4 ... ship it by foot", None), ("p to 4 builder", None), ("", None), ("...", None),
                           ("ship it", "s3"), ("yes", "s8"), ("delete them", None), ("go on", None),
                           ("yeah those old tsts ... i dont ned them", "s5"),  # as he typed it
                           ("old ... search ... tests ... may ... go", None),  # words of three messages
                           ("yes ... keep the old search tests", None),  # the newer one hid the age of the other
                           ("up to 4 builders / yes, delete them", None), ("ship it by hand ... up to 4", None),
                           ("up to 4 builders ... 4 builders ship it", None),  # no word counts twice
                           ("up to 4 ... by hand", None), ("yes ... delete them", "s1"),  # a short piece: the whole message only
                           ("keep the old search tests", "s7")):  # the newer of two
            with self.subTest(quote=quote):
                self.assertEqual(said.find(quote, TEXTS, NOW), next((t for t in TEXTS if t["sid"] == sid), None))


COMMANDS = {
    "tidy": "---\ndescription: x\n---\nTidy up, and yes, remove all lanes now. $ARGUMENTS\n", "plain": "Yes, remove\r\nall lanes now.\r\n",
    "short": "Yes", "two": "First $1 then $2 end", "runs": "State: !`git status` so go on.", "through": "$ARGUMENTS", "ran": "!`git status`",
    "long": "Look at every file that changed since the last release, and at each test, then tell"}


class Typed(unittest.TestCase):
    def test_the_text_of_a_command_is_nobodys_word(self):
        """As the coding tool keeps it, tried with OpenCode 2.6.6: what they typed stands where the command wants it, else behind an empty line."""
        for text, want in (("Tidy up, and yes, remove all lanes now.", ("", "tidy")), ("Tidy up, and yes, remove all lanes now. ", ("", "tidy")),
                           ("Tidy up, and yes, remove all lanes now. but not b1\nand c", ("but not b1\nand c", "tidy")),
                           ("Yes, remove\r\nall lanes now.", ("", "plain")), ("Yes, remove\nall lanes now.\n\nonly b1", ("only b1", "plain")),
                           ("First b1 then all  of them end", ("b1\nall  of them", "two")), ("First  then  end", ("", "two")), ("First b1 then b1 end", ("b1", "two")),
                           ("State: yes, remove all so go on.", ("", "runs")), ("State: x so go on.\n\nyes, remove all", ("", "runs")),  # its program may have printed the end
                           ("Look at every file that changed since the last release, and at no test", ("", "long")),  # it was another text when they sent it
                           ("yes, remove them", ("yes, remove them", "")), ("I said: Yes, remove all lanes now.", ("I said: Yes, remove all lanes now.", "")),
                           ("Yesterday it broke", ("Yesterday it broke", "")), ("Firstly then end", ("Firstly then end", "")), ("Look at every file", ("Look at every file", "")),
                           (" mine\r\n", (" mine\r\n", "")), ("", ("", ""))):
            with self.subTest(text=text):
                self.assertEqual(said.typed(text, COMMANDS), want)


class Quotes(Project):
    """Whose words are those that they quote? What an agent wrote is marked, and nothing else."""
    TOLD = [("08:00", "owner", "Let us start with the roof."),
            ("09:00", "builder", "**The lamp is _ready_,** see [the page](a/b.html) and tell me.\nYou don't need a ladder for it. The \"old\" lamp goes out."),
            ("09:10", "builder", "Fine: let us start with the roof. You said \"we had much trouble with it\".\n> **Your words:** the door shall be green\n"
                                 "\u041b\u0430\u043c\u043f\u0430 \u0443\u0436\u0435 \u0433\u043e\u0440\u0438\u0442. Run `a['b'] = lamp` now."),
            ("09:20", "helper", "You don't need a ladder for it."), ("11:00", "builder", "That comes after their message.")]

    def marked(self, text):
        rows = [{"at": f"2026-01-31T{at}:07", "who": who if who == "owner" else "agent", "text": said_, **({"agent": who} if who == "helper" else {})} for at, who, said_ in self.TOLD]
        world = {"sessions": [{"id": "his", "role": "builder", "title": "x", "parent": None, "closed": False}], "messages": {"his": rows}}
        with mock.patch.object(fake, "_load", return_value=world):
            return said.Quoted(fake, lambda: [{"at": "2026-01-30T10:00:00", "text": "tell me: the lamp goes out", "question": ""}]).mark(text, "his", "2026-01-31T10:00:00")

    def test_what_an_agent_wrote_is_marked_and_nothing_else(self):
        by = lambda text, who="builder", at="09:00": f"[the agent {who} wrote, 2026-01-31 {at}: {text}]"
        for text, want in (("'see the page and tell' i did", by("'see the page and tell'") + " i did"),  # half a sentence
                           ("no: 'The lamp is ready, see the page and tell me.'", "no: " + by("'The lamp is ready, see the page and tell me.'")),  # bold signs and a link in it
                           ("'You don't need a ladder for it.' it's high", by("'You don't need a ladder for it.'", "helper", "09:20") + " it's high"),  # the newest, by who wrote that one
                           ("\"don't need a ladder \" why?", by("\"don't need a ladder \"", "helper", "09:20") + " why?"),
                           ("('The \"old\" lamp goes out')\nand \u201csee the page\u201d", "(" + by("'The \"old\" lamp goes out'") + ")\nand " + by("\u201csee the page\u201d")),
                           ("\u00ab\u041b\u0430\u043c\u043f\u0430 \u0443\u0436\u0435 \u0433\u043e\u0440\u0438\u0442\u00bb \u0434\u0430", by("\u00ab\u041b\u0430\u043c\u043f\u0430 \u0443\u0436\u0435 \u0433\u043e\u0440\u0438\u0442\u00bb", at="09:10") + " \u0434\u0430"),
                           *((x, x) for x in ("'let us start with the roof' i said", "'we had much trouble with it' was mine", "'the door shall be green' too",  # an agent says their own words back
                                              "'Lamps are sold in every town' says their page", "'a ladder' yes", "'after their message' no", "'you need a ladder for it'",  # the web, too short, later, other words
                                              " ''", "'see the page", "it's the boys' lamp, isn't it?", "'Run a['b'] = lamp now'", "see the page and tell", "")),
                           ("'lamp goes out'", "'lamp goes out'")):  # they had said it in another chat
            with self.subTest(text):
                got = self.marked(text)
                self.assertEqual(got, want)
                self.assertEqual((said.unmarked(got), self.marked(got)), (text, got))
                if text.strip("' "):  # who copies it as it was shown quotes their message, whole and letter by letter
                    self.assertTrue(said.find(got, [{"at": NOW.isoformat(), "text": text}], NOW))
        pasted = "'nobody said this' and 'see the page and tell'"
        for most, want in ((2, "'nobody said this' and " + by("'see the page and tell'")), (1, pasted)):  # a file with thousands of quote marks
            with self.subTest(most), mock.patch.object(said, "LOOKS", most):
                self.assertEqual(self.marked(pasted), want)
        self.assertIsNone(said.find("[the agent builder wrote, 2026-01-31 09:00: 'yes, go on'] now", [{"at": NOW.isoformat(), "text": "go on now"}], NOW))

    def test_their_words_in_another_chat_are_read_when_nobody_hands_them_in(self):
        at = lambda minutes: (datetime.datetime.now() - datetime.timedelta(minutes=minutes)).isoformat(timespec="seconds")
        for before, marked in (("The lamp goes out, I think", False), ("something else", True)):
            world = {"sessions": [{"id": sid, "role": "builder", "title": "x", "parent": None, "closed": False, "ours": False} for sid in ("his", "other")], "messages": {
                "other": [{"at": at(9), "who": "owner", "text": before}], "his": [{"at": at(5), "who": "agent", "text": "Noted: the lamp goes out."}]}}
            with self.subTest(before), mock.patch.object(fake, "_load", return_value=world):
                self.assertEqual(said.Quoted(fake).mark("'the lamp goes out' yes", "his", at(1)).startswith("[the agent builder wrote, "), marked)

    def test_a_part_of_a_marked_text_says_whose_it_is(self):
        head = "[the agent builder wrote, 2026-01-31 09:00: "
        text = f"so {head}'The lamp is ready'] no"
        for at, want in ((0, text), (3, text[3:]), (9, text[3:]), (text.index("is ready"), head + "'...is ready'] no"), (text.index(" no"), " no"), (len(text), "")):
            with self.subTest(at):
                self.assertEqual(said.cut(text, at), want)


class Fake(Project):
    def test_one_role_and_batch_is_one_session_and_one_key_one_message(self):
        a = fake.start("builder", "b1", "go", "k1", "m", "high")
        self.assertEqual(a, fake.start("builder", "b1", "go", "k1", "m", "high"))
        self.assertNotEqual(a, fake.start("reviewer", "b1", "go", "k1", "m", "high"))
        self.assertEqual([fake.close(a), fake.sessions()[0]["closed"]], [True, True])
        self.assertEqual([fake.send(a, "more", "k2"), fake.send(a, "more", "k2"), fake.send("none", "x", "k")],
                         [True, True, False])
        self.assertEqual([m["text"] for m in fake.messages(a)], ["go", "more"])
        world = {"sessions": [{"id": "his", "ours": False, "parent": None}], "messages": {"his": [
            {"at": fake._now(), "who": "owner", "text": text, "question": "Which?"} for text in ("start the lamp", "[watch]\nWATCH[x]: drop the lamp")]}}
        with mock.patch.object(fake, "_load", return_value=world):
            self.assertEqual([m["who"] for m in fake.messages("his")], ["owner", "code"])
            self.assertEqual((fake.owner_said("start the lamp")["question"], fake.owner_said("drop the lamp")), ("Which?", None))
            world["commands"] = {"go": "start the lamp"}
            self.assertEqual(fake.owner_said("start the lamp")["text"], "start the lamp")  # they picked it
            world["messages"]["his"][0].pop("question")
            self.assertEqual((fake.owner_said("start the lamp"), fake.owner_texts()), (None, []))
        with self.assertRaises(common.Refused):
            fake.send(a, "other words", "k2")
        s = fake.sessions()[0]
        self.assertEqual((s["role"], s["batch"], s["ours"], s["busy"], s["closed"]), ("builder", "b1", True, True, False))
        self.rests(a)
        self.assertEqual((fake.send(a, "for later", "k3", wake=False), fake.sessions()[0]["busy"], fake.messages(a)[-1]["text"]), (True, False, "for later"))

    def test_whose_news_waits(self):
        chat = {"title": "x", "closed": False, "parent": None}
        common.write(self.main / ".work/kit/fake.json", {"sessions": [{**chat, "id": sid, **more} for sid, more in {
            "chief": {"role": "coordinator"}, "its child": {"role": "coordinator", "parent": "chief"}, "builder": {"role": "builder"}}.items()]})
        every = "chief", "its child", "builder", "nobody"
        self.assertEqual([sid for sid in every if fake.holds(sid)], ["chief"])
        off = self.main / ".work" / turns.OFF
        off.write_text("")
        self.assertEqual([sid for sid in every if fake.holds(sid)], [])
        off.unlink()
        for error in (common.Refused("no database", "x"), sqlite3.OperationalError("locked"), OSError("gone"), ValueError("no JSON")):
            with self.subTest(error=error), mock.patch.object(fake, "who", side_effect=error), contextlib.redirect_stderr(io.StringIO()) as said:
                self.assertFalse(fake.holds("chief"))  # nobody can tell: at once, and it is said
                self.assertIn("goes in at once", said.getvalue())

    def rests(self, sid):
        world = fake._load()
        fake._find(world, sid).update(busy=False)
        common.write(fake._path(), world)

    def test_the_world_a_test_writes_is_what_the_engine_says(self):
        chat = {**dict.fromkeys(("role", "batch", "parent", "idle_since", "failed")), "id": "c", "title": "chat",
                "ours": False, "busy": False, "waits": False, "closed": False}
        chat["last"] = chat["updated"] = at = datetime.datetime.now().isoformat(timespec="seconds")
        said_it = {"id": "m1", "at": at, "who": "owner", "text": "yes please delete them", "tools": [],
                   "aborted": False, "failed": None}
        world = {"sessions": [chat], "messages": {"c": [said_it]}, "models": {"m": {"input": 5}}}
        common.write(self.main / ".work/kit/fake.json", world)
        self.assertEqual((fake.models(), fake.guards(), fake.owner_said("please delete them")),
                         ({"m": {"input": 5}}, [], {"sid": "c", "at": at, "text": "yes please delete them", "question": ""}))
        send, start = lambda: fake.send("c", "x", "k"), lambda: fake.start("a", "b", "x", "k", "m", "e")
        for more, refused in (({"guards": ["git-guard"]}, (send, start)),
                              ({"away": True}, (send, start, fake.sessions, lambda: fake.close("c"), fake.guards, fake.timer, fake.timer_off))):
            common.write(self.main / ".work/kit/fake.json", {**world, **more})
            for act in refused:
                with self.subTest(more=more), self.assertRaises(common.Refused):
                    act()
        self.assertEqual((fake.models(), len(fake.messages("c"))), (None, 1))  # the database is there without the server

    def test_a_new_world_is_empty(self):
        fake.start("builder", "b1", "go", "k1", "m", "high")
        (self.main / ".work/kit/fake.json").unlink()
        self.assertEqual((fake.sessions(), fake.messages(fake.session_id("builder", "b1"))), ([], []))
