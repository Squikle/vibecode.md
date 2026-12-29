"""`kit ask`: a question in, the owner's answer back to who asked. A scratch project with the fake engine."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

CORE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(CORE)]
import common  # noqa: E402
from branch import asks  # noqa: E402
from engine import fake  # noqa: E402
from view import ask  # noqa: E402

RUN = "import sys; sys.path.insert(0, sys.argv[1]); from view import ask; sys.exit(ask.main(sys.argv[2:]))"
AT = "2026-12-21T12:00:00"


def ways(*answers):
    return [x for answer in answers for x in ("--choice", f"{answer} = then it is {answer}")]


def so(pick):
    """The rest of a whole question: `pick` is what the asker took."""
    return [*(["--pick", pick, *ways("yes", "no")] if pick == "not done" else ways(pick, "something else")), "--holds", "none"]


class Ask(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.top = Path(temp.name).resolve()
        os.chdir(self.top)
        subprocess.run(["git", "init", "-q", "-b", "main"], check=True)
        self.put(".kit/kit.json", {"engine": "fake"})
        sessions = [{"id": sid, "role": "builder", "batch": batch, "title": title, "parent": None, "ours": True, "busy": False,
                     "waits": False, "idle_since": AT, "last": AT, "failed": None, "updated": AT, "closed": False}
                    for sid, batch, title in (("ses_kit1", "sign-in", "builder sign-in"), ("ses_9", None, "Coordinator"))]
        self.put(".work/kit/fake.json", {"sessions": sessions, "messages": {}})
        self.put(".work/sign-in/batch.json", {"id": "sign-in", "kind": "build", "plan": None, "title": "Keep me signed in", "branch": "sign-in",
                                              "base": None, "tree": None, "touch": [], "at": AT})

    def put(self, path, what):
        path = self.top / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(what), encoding="utf-8")

    def kit(self, *args, by="ses_kit1"):
        """What the command prints, or its refusal."""
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": by}), mock.patch.object(common, "detach") as self.started, contextlib.redirect_stdout(out):
            try:
                self.code = ask.main(["ask", *args])
            except common.Refused as e:
                self.refused = e.code
                return str(e)
        said, way, more = out.getvalue().strip().partition("\nIf the owner answers here in this chat, the coordinator runs: kit ask done ")
        self.assertTrue(not said.startswith("ASKED") or re.fullmatch(r'\d+ --words "<their words>"; another role sends it those words by `kit say coordinator`', more), more)
        return said

    def asks(self):
        return json.loads((self.top / ".work/kit/asks.json").read_text(encoding="utf-8"))

    def sent(self, sid="ses_kit1"):
        world = json.loads((self.top / ".work/kit/fake.json").read_text(encoding="utf-8"))
        return [m["text"] for m in world["messages"].get(sid, [])]

    def test_the_choice_stands_and_nobody_is_woken(self):
        self.assertEqual(self.kit("sign-in", "7 or\n 30 days?", *so("30")), "ASKED 1")
        one = self.asks()[0]
        self.assertEqual({k: one[k] for k in ("n", "batch", "by", "ask", "pick", "answer", "done")},
                         {"n": 1, "batch": "sign-in", "by": "ses_kit1", "ask": "7 or 30 days?", "pick": "30", "answer": None, "done": False})
        self.assertEqual(self.started.call_args[0][0][-2:], ["tick", "once"])       # the page shows it at once
        self.assertEqual(self.kit("done", "1"), "ANSWERED 1: choice stands, nothing is sent: the work did not wait and went on with it")
        self.assertEqual((self.started.call_count, self.asks()[0]["done"], self.sent()), (1, True, []))
        with mock.patch.dict(os.environ, {"KIT_TICK": "1"}):
            self.kit("-", "Which?", *so("this"))
        self.assertFalse(self.started.called)
        self.assertIn("closed already", self.kit("done", "1"))
        self.assertFalse(self.started.called)

    def test_other_words_reach_who_asked_once(self):
        self.kit("sign-in", "7 or 30 days?", *so("30"))
        self.put(".work/kit/fake.json", {**json.loads((self.top / ".work/kit/fake.json").read_text()), "guards": ["outside"]})
        for error in (OSError("no line"), RuntimeError("no line"), common.Refused("no line", "start it"), common.Held("no line", "wait", 3)):
            with self.subTest(type(error).__name__), mock.patch.object(common, "engine", side_effect=error):
                said = self.kit("done", "1", "--words", "seven days", by="ses_9")
                for fact in ("no line", "again", "nothing is stored", getattr(error, "fix", "")):
                    self.assertIn(fact, said)
        self.assertIn("was not sent", self.kit("done", "1", "--words", "seven days", by="ses_9"))
        self.assertFalse(self.asks()[0]["done"])                # so the same command works once the engine is back
        self.put(".work/kit/fake.json", {**json.loads((self.top / ".work/kit/fake.json").read_text()), "guards": []})
        before = self.asks()
        for _ in range(2):                                      # the second: sent, but it broke off before it was stored
            self.put(".work/kit/asks.json", before)
            self.assertEqual(self.kit("done", "1", "--words", "seven days", by="ses_9"), "ANSWERED 1: sent to Keep me signed in")
        self.assertEqual(self.asks()[0]["answer"], "seven days")
        self.assertEqual(len(self.sent()), 1)
        with mock.patch("engine.fake.sessions", side_effect=common.Refused("no line", "start it")):
            self.kit("-", "Which?", *so("this"))
            self.assertIn("ANSWERED 2: sent to", self.kit("done", "2", "--words", "that", by="ses_9"))      # sent is sent, with or without a name
        for part in ("7 or 30 days?", "seven days", '"30"'):
            self.assertIn(part, self.sent()[0])

    def test_choices_and_a_wait(self):
        three = (*ways("25%", "10%", "50%"), "--holds", "none")
        for argv, says in (((*ways("25%"), "--holds", "none"), "1 choices"), ((*three, *ways("a", "b")), "5 choices"), ((*three, "--pick", "7%"), "none of the choices"),
                           ((*three, "--choice", f"{'x' * 61} = y"), "61 characters"), ((*three, "--choice", f"x = {'y' * 121}"), "121 characters"), ((*ways("yes"), "--choice", ""), "does not say what happens then"), ((*three, "--wait", "0"), "--wait 0"), ((*so("not done"), "--wait", "5"), "leave --wait out"), ((), "0 choices")):
            self.assertIn(says, self.kit("sign-in", "How far?", *argv))
        self.assertEqual(self.kit("open"), "No question is open.")
        said = self.kit("sign-in", "How far?", *three, "--wait", "30")
        one = self.asks()[0]
        self.assertEqual((one["pick"], one["choices"]), ("25%", ["25%", "10%", "50%"]))
        self.assertTrue(said.startswith(f"ASKED 1\nUntil {one['until'][11:16]} ") and "none by then" in said, said)
        self.assertEqual(self.kit("-", "Blue?", *ways("yes", "no"), "--holds", "The first page", "--pick", "no", by="ses_9"), "ASKED 2")
        self.assertEqual(self.asks()[1]["choices"], ["no", "yes"])
        text = self.kit("open")
        for part in ('1. How far? (about "Keep me signed in")\n   25% (our pick) = then it is 25%\n   10% = then it is 10%\n   50% = then it is 50%\n   The work waits until ', 'then goes on with "25%". Waits for it: nothing\n   They type: "1 ok", "1 10%", "1 50%" or "1 and your words"',
                     '2. Blue?\n   no (our pick) = then it is no\n   yes = then it is yes\n   The work goes on with "no". Waits for it: The first page\n   They type: "2 ok", "2 yes" or "2 and your words"', "Ask those that hold up work now in one message", "and end your turn", "kit ask done <n>"):
            self.assertIn(part, text)
        self.kit("done", "1", "--words", "10%", by="ses_9")
        self.assertIn("You waited for it", self.sent()[0])
        self.put(".work/kit/asks.json", [{**one, "taken_at": one["at"]}])
        self.kit("done", "1", "--words", "50%", by="ses_9")
        self.assertIn('You went with "25%"', self.sent()[1])

    def test_a_question_says_what_each_answer_does_and_what_waits(self):
        whole = [*ways("Keep them", "Delete them"), "--holds", "none"]
        for argv, says in ((["--pick", "Keep them"], "0 choices"), (["--choice", "Keep them", *whole], '"Keep them" does not say what happens then'), (["--choice", "Keep them = ", *whole], "does not say what happens then"),
                           (whole[:-2], "nothing says what waits for the answer"), ([*whole[:-1], " "], "nothing says what waits"), ([*whole[:-1], "x" * 121], "121 characters"), (["--pick", "not done", "--holds", "none"], "0 choices"),
                           ([*whole[:-1], "sign-in"], 'says "sign-in"'), ([*ways("a"), "--choice", "b = the owner loses it", "--holds", "none"], 'says "the owner"')):
            with self.subTest(argv):
                said = self.kit("-", "Delete the old logs?", *argv)
                self.assertIn(says, said)
                if "says \"" not in said and "121" not in said:
                    self.assertEqual(self.refused, 2)
                    self.assertRegex(said, r'kit ask \S+ ".+\?" --choice ".+ = .+" --choice ".+ = .+" --holds "')      # a whole example
        self.assertFalse((self.top / ".work/kit/asks.json").exists())
        self.assertEqual(self.kit("-", "Delete the old logs?", *whole), "ASKED 1")
        self.assertEqual(self.kit("-", "And the new ones?", "--pick", "not done", *whole), "ASKED 2")
        one, two = self.asks()
        self.assertEqual((one["pick"], one["choices"], one["effects"]["Delete them"], one["holds"]), ("Keep them", ["Keep them", "Delete them"], "then it is Delete them", "none"))
        self.assertEqual((two["pick"], two["choices"]), ("not done", ["Keep them", "Delete them"]))
        self.assertIn('   Keep them = then it is Keep them\n   Delete them = then it is Delete them\n   It is not done until the owner answers. Waits for it: nothing\n   They type: "2 keep them", "2 delete them" or "2 and your words"', self.kit("open"))

    def test_a_question_with_no_list_of_answers(self):
        """They may name something themselves: nobody has to invent answers for them."""
        own, none = ("--own", "the name of another project = I build it there"), ("--holds", "none")
        for argv, says in ((ways("A new one"), "1 choices"), (own, "1 choices"), ((*ways("a", "b", "c", "d"), *own), "the likeliest three, and --own"), ((*ways("a", "b"), "--own", "a name"), "does not say what happens then"),
                           ((*ways("a", "b"), "--own", "a = I take it"), "is a choice already"), ((*ways("a"), *own, "--pick", "the name of another project"), "none of the choices")):
            with self.subTest(argv):
                said = self.kit("-", "Which project is it for?", *argv, *none)
                self.assertIn(says, said)
                self.assertTrue("none of the choices" in said or '--own "<what they name> = <what happens then>"' in said, said)
        self.assertEqual([self.kit("-", ask_, *argv, *own, *none) for ask_, argv in (("Which project is it for?", ways("The shop", f"The one with the {'long ' * 4}name")), ("And this?", ("--pick", "not done")))], ["ASKED 1", "ASKED 2"])
        self.kit("--again", "2", "And this one?", "--pick", "not done", "--choice", "the name of another project = a button now", *ways("b"), *none)
        self.assertNotIn("own", self.asks()[1])                                                # else that choice gets no button
        self.kit("--again", "2", "And this?", "--pick", "not done", *own, *none)
        self.kit("-", "Where shall it go?", *ways("Here"), "--own", "elsewhere = you name the place", *none)
        self.assertEqual(ask.parts(self.asks()[2])["say"], ["3 ok", "3 and your words"])      # by that name nothing would come back
        self.kit("done", "3", by="ses_9")
        text = self.kit("open")
        for part in ("   The shop (our pick) = then it is The shop\n", "   the name of another project = I build it there (in their own words)\n", '   They type: "1 ok" or "1 and your words"\n',
                     'And this?\n   the name of another project = I build it there (in their own words)\n   It is not done until the owner answers. Waits for it: nothing\n   They type: "2 and your words"\n'):
            self.assertIn(part, text)
        self.kit("done", "1", "--words", "the garden", by="ses_9")
        self.assertIn("the garden", self.sent()[0])
        self.kit("--again", "2", "For which one?", *ways("The shop", "The garden"), "--pick", "not done", *none)
        self.assertIn('They type: "2 the shop", "2 the garden" or "2 and your words"', self.kit("open"))

    def test_an_older_question_shows_as_before(self):
        self.put(".work/kit/asks.json", [{"n": n, "batch": None, "by": "x", "ask": "How far?", "pick": pick, "at": AT, "answer": None, "done": False, **more} for n, (pick, more) in enumerate((("25%", {"choices": ["25%", "10%"]}), ("30", {})), 1)])
        self.assertTrue(self.kit("open").startswith('1. How far?\n   25% | 10%\n   The work goes on with "25%"\n2. How far?\n   30\n   The work goes on with "30"\nAsk those'), self.kit("open"))

    def test_said_anew_it_keeps_its_number(self):
        world = json.loads((self.top / ".work/kit/fake.json").read_text(encoding="utf-8"))
        world["sessions"][1].update(role="coordinator", ours=False, updated=datetime.now().isoformat(timespec="seconds"))
        self.put(".work/kit/fake.json", world)
        page = self.top / "a 100% plan.md"
        page.write_text("x")
        self.kit("sign-in", "Rotate the refresh token?", *so("30"), "--open", "a 100% plan.md")
        before = self.asks()[0]
        self.assertEqual(before["open"], page.as_uri())
        for times in (1, 2):                                    # by whoever words it better: the answer goes to who asked
            self.assertEqual(self.kit("--again", "1", f"Stay signed in for 30 days, said {times} times?", *ways("Yes", "No"), "--holds", "The first page", by="ses_9"), "ASKED 1")
        now, = self.asks()
        self.assertEqual((now["again"], now["ask"], now["pick"], now["holds"]), (2, "Stay signed in for 30 days, said 2 times?", "Yes", "The first page"))
        self.assertEqual({k: now[k] for k in ("n", "batch", "by", "at", "open")}, {k: before[k] for k in ("n", "batch", "by", "at", "open")})
        said = self.sent("ses_9")
        self.assertIn(" 30 = then it is 30. something else = then it is something else.", said[0])      # so it can name them to the owner
        self.assertEqual(len(said), 1)                          # who words it anew in the owner's chat is not told by itself
        self.assertIn("More to read: file:///", self.kit("open"))
        for argv, says in ((["--again", "7", "Which?", *so("30")], "no question 7"), (["--again", "1", *so("30")], "kit ask --again <n>"), (["--again", "1", "sign-in", "Which?", *so("30")], "kit ask --again <n>"), (["--again", "1", "Which?", "--pick", "30"], "0 choices")):
            self.assertIn(says, self.kit(*argv))
        self.kit("done", "1", "--words", "no", by="ses_9")
        self.assertIn("said 2 times", self.sent()[0])
        self.assertIn("closed already", self.kit("--again", "1", "Which?", *so("30")))
        self.put(".work/kit/asks.json", [{**now, "done": False, "answer": "no", "reached": False, "why": "gone"}])
        self.assertIn("reached nobody", self.kit("--again", "1", "Which?", *so("30")))
        self.put(".work/kit/asks.json", [{**now, "pick": "not done", "done": False}])
        self.assertIn('--pick "not done"', self.kit("--again", "1", "Which?", *so("30")))
        self.assertEqual(self.kit("--again", "1", "Which?", *so("not done")), "ASKED 1")

    def test_of_two_open_chats_the_one_the_owner_wrote_to_last_hears_the_question(self):
        now = datetime.now()
        world = json.loads((self.top / ".work/kit/fake.json").read_text(encoding="utf-8"))
        ago = lambda hours: (now - timedelta(hours=hours)).isoformat(timespec="seconds")
        mine = {**world["sessions"][1], "role": "coordinator", "ours": False}
        world["sessions"] += [{**mine, "id": "ses_new", "updated": ago(1)}, {**mine, "id": "ses_old", "updated": ago(0)}]
        world["messages"] = {sid: [{"id": "m", "at": ago(hours), "who": "owner", "text": "Go on", "tools": [], "aborted": False, "failed": None}] for sid, hours in (("ses_new", 1), ("ses_old", 9))}
        self.put(".work/kit/fake.json", world)
        self.kit("sign-in", "Rotate the refresh token?", *so("30"))
        self.assertEqual([len(self.sent(sid)) for sid in ("ses_new", "ses_old")], [2, 1])

    def test_a_question_said_again_loses_no_wait_and_keeps_no_old_effect(self):
        self.kit("sign-in", "How far?", *so("25%"), "--wait", "30")
        until = self.asks()[0]["until"]
        for does, *argv in (("small cards", "sign-in", "How far?"), ("cards with no names", "--again", "1", "How small may it get?")):      # its asker still stands and waits
            with self.subTest(argv):
                self.kit(*argv, "--choice", f"25% = {does}", "--choice", "10% = dots", "--holds", f"a board of {does}")
                one, = self.asks()
                self.assertEqual((one["until"], one["effects"], one["holds"]), (until, {"25%": does, "10%": "dots"}, f"a board of {does}"))

    def test_the_link_of_a_question(self):
        (self.top / "folder").mkdir()
        for link, says in (("none.md", "no such file"), ("folder", "no such file"), ("javascript:alert(1)", "no such file"), ("//far.example/share/a.md", "another computer"), ("\\\\far.example\\share\\a.md", "another computer"), ("file://far.example/a.md", "no such file")):
            with self.subTest(link):
                self.assertIn(says, self.kit("-", "Which?", *so("30"), "--open", link))
        self.kit("-", "Which?", *so("30"), "--open", "https://x.example/a?b=1")
        self.assertEqual(self.asks()[0]["open"], "https://x.example/a?b=1")

    def test_every_way_to_answer_tells_who_waits_once_or_says_why_not(self):
        ahead, past = ((datetime.now() + timedelta(minutes=m)).isoformat(timespec="seconds") for m in (30, -30))
        over = {"id": "sign-in", "head": "a" * 40, "merge": "b" * 40, "at": "2026-12-21T12:30:00", "why": None, "as": "dropped"}
        one = {"n": 1, "batch": "sign-in", "by": "ses_kit1", "ask": "How far?", "pick": "25%", "at": AT, "answer": None, "done": False}
        for more, words, me, says, told in (
                ({"until": ahead}, None, "ses_9", "sent to Keep me signed in", '"25%". You waited for it: go on with that.'), ({"until": ahead}, "ok", "ses_9", "sent to", 'Your own choice was "25%"'),
                ({"until": past}, None, "ses_9", "nothing is sent: the wait ended at", None), ({"until": ahead, "taken_at": past}, None, "ses_9", "nothing is sent", None),
                ({}, None, "ses_9", "nothing is sent: the work did not wait", None), ({"pick": "not done"}, None, "ses_9", "stays not done", None),
                ({"until": ahead}, None, "ses_kit1", 'you asked it, go on with "25%"', None), ({"until": ahead, "by": "ses_gone"}, None, "ses_9", "is gone; fix:", None),
                ({"until": ahead, "closed": True}, None, "ses_9", "already dropped: nothing is sent", None)):
            with self.subTest(more, words=words, me=me):
                self.put(".work/kit/fake.json", {**json.loads((self.top / ".work/kit/fake.json").read_text()), "messages": {}})
                self.put(".work/kit/asks.json", [{**one, **more}])
                (self.top / ".work/sign-in/closed.json").unlink(missing_ok=True)
                if more.get("closed"):
                    self.put(".work/sign-in/closed.json", over)
                answer = ["done", "1", *(["--words", words] if words else [])]
                self.assertIn(says, self.kit(*answer, by=me))
                stands = "until" in more and more["until"] == ahead and not {"taken_at", "closed"} & set(more)     # it waited, so his "ok" is an answer
                self.assertEqual((self.asks()[0]["answer"], self.code), (words or ("25%" if stands else None), int("by" in more)))
                self.assertIn("reached nobody" if "by" in more else "closed already", self.kit(*answer, by=me))
                self.assertEqual(len(self.sent()), bool(told))
                self.assertIn(told or "", "".join(self.sent()))

    def test_a_wait_that_runs_out_between_sent_and_stored_blocks_no_answer(self):
        for words in ("10%", None):
            with self.subTest(words):
                self.put(".work/kit/fake.json", {**json.loads((self.top / ".work/kit/fake.json").read_text()), "messages": {}})
                self.put(".work/kit/asks.json", [])
                self.kit("sign-in", "How far?", *ways("25%", "10%"), "--holds", "none", "--wait", "30")
                before, answer = self.asks()[0], ["done", "1", *(["--words", words] if words else [])]
                self.kit(*answer, by="ses_9")
                self.put(".work/kit/asks.json", [{**before, "until": AT}])
                self.assertIn("ANSWERED 1", self.kit(*answer, by="ses_9"))
                self.assertTrue(self.asks()[0]["done"])
                self.assertTrue(all(f'"{words or "25%"}"' in x for x in self.sent()))

    def test_asked_again_it_waits_again(self):
        self.kit("sign-in", "How far?", *ways("a", "b"), "--holds", "none", "--wait", "5")
        self.put(".work/kit/asks.json", [{**self.asks()[0], "taken_at": AT}])
        self.kit("sign-in", "How far?", *ways("a", "b"), "--holds", "none", "--wait", "60")
        self.assertNotIn("taken_at", self.asks()[0])
        self.assertIn("The work waits until", self.kit("open"))

    def test_the_log_of_what_became_of_each_question(self):
        self.assertEqual(self.kit("log"), "Nothing was asked yet.")
        self.kit("sign-in", "How far?", *ways("25%", "10%"), "--holds", "none")
        self.kit("done", "1", "--words", "10%", by="ses_9")
        self.assertLess(abs(datetime.now() - datetime.fromisoformat(self.asks()[0]["closed_at"])), timedelta(minutes=1))
        one, at = self.asks()[0], "2026-12-21T12:30:00"
        ended = {"id": "sign-in", "head": "a" * 40, "merge": "b" * 40, "at": at, "why": None, "as": "dropped"}
        for n, (more, record, says) in enumerate((
                ({"closed_at": at}, None, '25% | 10%\n   asked 21 Dec 12:00. The owner: "10%", 21 Dec 12:30'), ({"answer": None, "closed_at": at}, None, 'Closed with no words: "25%" stands, 21 Dec 12:30'),
                ({"closed_at": None}, None, 'The owner: "10%"\n'), ({"done": False, "until": at}, None, 'No answer by 21 Dec 12:30: goes on by itself with "25%"'),
                ({"done": False}, "closed", "Never answered: its job was dropped 21 Dec 12:30"), ({"done": False}, "merged", 'went on by itself with "25%", its job merged 21 Dec 12:30'), ({"done": False}, None, "Open. The work goes on"))):
            with self.subTest(says):
                for kind in ("merged", "closed"):
                    (self.top / f".work/sign-in/{kind}.json").unlink(missing_ok=True)
                if record:
                    self.put(f".work/sign-in/{record}.json", ended)
                self.put(".work/kit/asks.json", [{**one, "at": AT, **more}])
                self.assertIn(says, self.kit("log"))
        self.put(".work/kit/asks.json", [{**one, "n": n} for n in range(1, 24)])
        self.assertTrue(self.kit("log").startswith("23. ") and "\n4. " in self.kit("log") and "\n3. " not in self.kit("log") and "and 3 older" in self.kit("log"))
        self.assertIn("\n1. ", self.kit("log", "all"))

    def test_where_his_words_go(self):
        over = {"id": "sign-in", "head": "a" * 40, "merge": "b" * 40, "at": AT, "why": None}
        cases = [  # (batch, who asked, record, says, messages): with none and another session's question, it is NOT DELIVERED and stays open
            ("sign-in", "ses_kit1", {"merged": over}, "Keep me signed in is already merged; fix: start a follow-up with the owner's words", 0),
            ("sign-in", "ses_kit1", {"merged": over, "closed": {**over, "as": "merged"}}, "is already merged; fix:", 0),
            ("sign-in", "ses_kit1", {"closed": {**over, "as": "dropped"}}, "is already dropped; fix:", 0),
            ("-", "ses_kit1", {}, "sent to builder sign-in", 1),
            ("sign-in", "ses_gone", {}, "is gone; fix: none needed: its builder gets these words when it starts", 0),
            ("-", "", {}, "is gone; fix:", 0),
            ("-", "ses_9", {}, "you asked it", 0),
        ]
        for n, (batch, by, records, says, messages) in enumerate(cases, 1):
            with self.subTest(says):
                for kind in ("merged", "closed"):
                    (self.top / f".work/sign-in/{kind}.json").unlink(missing_ok=True)
                    if kind in records:
                        self.put(f".work/sign-in/{kind}.json", records[kind])
                before = len(self.sent()) + len(self.sent("ses_9"))
                self.assertEqual(self.kit(batch, "Which?", *so("this"), by=by), f"ASKED {n}")
                self.assertIn(says, self.kit("done", str(n), "--words", "that", by="ses_9"))
                self.assertEqual(len(self.sent()) + len(self.sent("ses_9")) - before, messages)
                reached = bool(messages) or by == "ses_9"
                self.assertEqual((self.asks()[-1]["done"], self.asks()[-1]["answer"], self.code), (reached, "that", int(not reached)))
                if not reached:
                    self.assertTrue(self.kit("done", str(n), "--words", "that", by="ses_9").startswith(f"NOT DELIVERED {n}: "))
                    self.assertIn("this", self.kit("done", str(n), "--words", "This", by="ses_9") + self.asks()[-1]["pick"])      # the choice itself: nothing is left to do
                    self.assertEqual((self.asks()[-1]["done"], self.code), (True, 0))

    def test_words_that_reached_nobody_stay_until_a_job_has_them(self):
        ended = {"id": "sign-in", "head": "a" * 40, "merge": "b" * 40, "at": "2026-12-21T12:30:00", "why": None}
        one = {"n": 1, "batch": "sign-in", "by": "ses_kit1", "ask": "How far?", "pick": "25%", "at": AT, "answer": None, "done": False}
        self.put(".work/sign-in/merged.json", ended)
        self.put(".work/far-out/batch.json", {**json.loads((self.top / ".work/sign-in/batch.json").read_text()), "id": "far-out", "title": "Zoom to 10%", "branch": "far-out"})
        for job, says in (("far-out", "Now in job far-out"), ("-", "Now closed, no job has it")):
            with self.subTest(job):
                self.put(".work/kit/asks.json", [one])
                self.assertIn("no words of the owner's", self.kit("done", "1", "--job", job))
                self.kit("done", "1", "--words", "10%", by="ses_9")
                self.assertEqual(self.kit("open"), "No question is open.")
                self.assertRegex(self.kit("log"), r'The owner: "10%", .*It reached nobody: its job was already merged with "25%"\. Not delivered yet')
                for argv, why in (([], "reached nobody; fix: kit ask done 1 --job"), (["--job", "nope"], "nope is no job"), (["--job", "sign-in"], "sign-in is no job")):
                    self.assertIn(why, self.kit("done", "1", *argv))
                    self.assertFalse(self.asks()[0]["done"])
                self.assertIn("ANSWERED 1", self.kit("done", "1", "--job", job))
                self.assertIn(says, self.kit("log"))
                self.assertIn("closed already", self.kit("done", "1", "--job", job))

    def test_his_answer_to_a_builder_gets_a_number(self):
        """Whoever closes the question, and also when the builder's chat is gone."""
        sid = fake.session_id("builder", "sign-in")
        world = json.loads((self.top / ".work/kit/fake.json").read_text(encoding="utf-8"))
        world["sessions"].append({**world["sessions"][0], "id": sid})
        world["messages"][sid] = [{"id": "m", "at": datetime.now().isoformat(timespec="seconds"), "who": "owner", "text": "no, ten of them", "tools": [],
                                   "aborted": False, "failed": None}]
        self.put(".work/kit/fake.json", world)
        for n, (words, by, says) in enumerate((("seven days", "ses_9", "sent to Keep me signed in"), ("ten of them", sid, "act on these words; they are number 2 in"),
                                               ("five", "ses_9", "is gone; fix: none needed: its builder gets these words when it starts; they are number 3 in")), 1):
            with self.subTest(words):
                if n == 3:
                    world["sessions"].pop()
                    self.put(".work/kit/fake.json", world)
                self.kit("sign-in", f"How long, {n}?", *so("30"), by=sid)
                told = self.kit("done", str(n), "--words", words, by=by)
                self.assertIn(says, told)
                self.assertIn(f"Not done beside it: {2 if n == 1 else 1} ", told)
                self.assertIn(f'"{words}"', asks.read("sign-in")[n - 1]["text"])
                if n == 1:
                    self.assertIn("It is number 1 in", self.sent(sid)[-1])
        self.assertEqual([x["typed"] and x["typed"]["text"] for x in asks.read("sign-in")], [None, "no, ten of them", None])
        self.assertEqual(len(asks.open_("sign-in")), 3, "each wants its line in the report")

    def test_the_owners_chat_hears_of_a_question_and_of_a_new_choice(self):
        world = json.loads((self.top / ".work/kit/fake.json").read_text(encoding="utf-8"))
        world["sessions"][1].update(role="coordinator", ours=False, updated=datetime.now().isoformat(timespec="seconds"))     # listed for a day
        self.put(".work/kit/fake.json", world)
        for pick in ("30", "30", "7", "not done"):
            self.assertEqual(self.kit("sign-in", "7 or 30 days?", *so(pick)), "ASKED 1")
        said = self.sent("ses_9")
        self.assertEqual([re.findall(r'goes on with "(.*?)"|(not done) until', x) for x in said], [[("30", "")], [("7", "")], [("", "not done")]])
        self.assertIn('Question 1 about "Keep me signed in"', said[0])
        self.put(".work/sign-in/closed.json", {"id": "sign-in", "as": "dropped", "why": None, "left": None, "at": AT})
        self.kit("sign-in", "Keep the page?", *so("yes"))
        self.assertIn('"Keep me signed in", which is already dropped,', self.sent("ses_9").pop())
        self.kit("-", "Which?", *so("this"), by="ses_9")                       # its own question
        self.assertEqual(len(self.sent("ses_9")), 4)

    def test_numbers(self):
        first = [self.kit("-", q, *so("x")) for q in ("a?", "b?", "a?")]
        self.assertEqual(first, ["ASKED 1", "ASKED 2", "ASKED 1"])          # asked again by the same session: the same question
        self.kit("done", "1")
        self.assertEqual(self.kit("-", "c?", *so("x")), "ASKED 3")
        self.kit("done", "2"), self.kit("done", "3")
        self.assertEqual(self.kit("-", "d?", *so("x")), "ASKED 4")     # no number comes back, also when nothing is open

    def test_a_late_answer_changes_nothing(self):
        self.kit("sign-in", "7 or 30 days?", *so("30"))
        self.kit("done", "1", "--words", "14 days", by="ses_9")
        self.kit("-", "Delete 12 GB for good?", *so("not done"))
        before = self.asks(), self.sent()
        for late in (["--words", "7 days"], []):
            with self.subTest(late):
                said = self.kit("done", "1", *late, by="ses_9")
                for fact in ("question 1", "closed", "14 days", "open are 2"):
                    self.assertIn(fact, said)
                self.assertEqual((self.asks(), self.sent()), before)

    def test_two_answers_at_once_send_one(self):
        self.kit("sign-in", "7 or 30 days?", *so("30"))
        env = {**os.environ, "OPENCODE_SESSION_ID": "ses_9", "KIT_TICK": "1"}
        code = RUN.replace("sys.exit(ask.main(sys.argv[2:]))", "ask.main(sys.argv[2:])")
        runs = [subprocess.Popen([sys.executable, "-I", "-c", code, str(CORE), "ask", "done", "1", "--words", f"{i} days"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env) for i in range(4)]
        self.assertEqual(sum("ANSWERED" in r.communicate()[0] for r in runs), 1)
        self.assertEqual(len(self.sent()), 1)
        self.assertIn(self.asks()[0]["answer"], self.sent()[0])

    def test_the_owners_words_keep_their_lines(self):
        self.kit("sign-in", "7 or 30 days?", *so("30"))
        self.kit("done", "1", "--words", " one\ntwo\n- three ", by="ses_9")
        self.assertEqual(self.asks()[0]["answer"], "one\ntwo\n- three")
        self.assertIn("one\ntwo\n- three", self.sent()[0])

    def test_ten_at_once_get_ten_numbers(self):
        env = {**os.environ, "OPENCODE_SESSION_ID": "ses_kit1", "KIT_TICK": "1"}
        runs = [subprocess.Popen([sys.executable, "-I", "-c", RUN, str(CORE), "ask", "-", f"question {i}?", *so("x")],
                                 stdout=subprocess.PIPE, text=True, env=env) for i in range(10)]
        self.assertEqual(sorted(r.communicate()[0].splitlines()[0] for r in runs), sorted(f"ASKED {n}" for n in range(1, 11)))
        self.assertEqual(len(self.asks()), 10)

    def test_what_is_refused(self):
        cases = [(["sign-in", "7 or 30?"], 'where no choice is safe: --pick "not done"'), (["sign-in", "7 or 30?", "--pick", " "], "--pick"),
                 (["nope", "7 or 30?", *so("30")], "no batch nope"), (["-", " ", *so("30")], "no question"),
                 (["-", "x" * 200, *so("30")], "200 characters"), (["-", "Which?", "--pick", "x"], "0 choices"),
                 (["-", "Owner dropped it. Stop?", *so("x")], 'says "Owner"'), (["-", "May the owner see it?", *so("x")], 'as "you"'),
                 (["-", "Keep 1a2b3c4d?", *so("x")], 'says "1a2b3c4d"'), (["-", "Stop sign-in now?", *so("x")], 'says "sign-in"'),
                 (["done", "one"], "kit ask done <n>"), (["done", "4"], "no question 4"), ([], "kit ask <batch|->"),
                 (["-", "Which?", *so("x"), "--wait"], "--wait"), (["done", "4", "--words", ""], "an empty --words"), (["done", "4", "--job", " "], "an empty --words or --job"),
                 (["done", "4", "--words", "15%", "--job", "-"], "not allowed with")]
        for args, says in cases:
            with self.subTest(args):
                self.assertIn(says, self.kit(*args))
        self.assertFalse((self.top / ".work/kit/asks.json").exists())


if __name__ == "__main__":
    unittest.main()
