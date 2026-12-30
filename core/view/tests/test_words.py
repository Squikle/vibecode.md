"""`kit words`: the owner's words of a week, whole and as typed, and where the files say each stands."""
import contextlib
import io
import json
import os
import re
import threading
import unittest
from datetime import datetime, timedelta
from unittest import mock

from shop import Shop, ago, said, session
import common
from engine import fake
from roles import goal as goals
from roles import roles
from view import cli, words

SHOWN = "## What changed\n\n## Asked\n- 1: done, `a.txt`\n"
LONG = "The shed gets a shelf for each of the tools that hang on the wall today.\n\n" + "It is dry in there and there is room. " * 12 + "And the last word is blue."
PATIENT = 600  # seconds for the reading: how fast the computer is, is not what these tests are about
HANGS = 60  # seconds until a call that hangs answers after all: who waits for it is caught
WAIT = words.WAIT  # as the program has it, setUp changes it


class Words(Shop):
    def setUp(self):
        super().setUp()
        patient = mock.patch.object(words, "WAIT", PATIENT)
        patient.start()
        self.addCleanup(patient.stop)
        at = lambda minutes, text, who="owner": {**said(text, who), "at": ago(minutes=minutes)}
        head = lambda minutes: f"# x\n\n## 1. {ago(minutes=minutes)[:16].replace('T', ' ')}\n\n"
        self.put(".work/lamp/brief.md", "They said: let the lamp by the door burn all night long.\n")
        self.put(".work/kettle/brief.md", "Boil.\n")
        self.put(".work/kettle/asks.md", head(69) + "> Give the kettle a second handle on the left.\n")
        self.put(".work/fence/brief.md", "Paint the old fence behind the house dark green\n")
        self.put(".work/fence/asks.md", head(57) + "The owner typed, 2026-01-02 09:59:\n\n> and a gate\n")
        self.put("docs/BACKLOG.md", "| 1 | `gate` | oil the squeaking garden gate before the winter comes |\n")
        self.put("docs/specs/done/roof.md", "> the roof needs new tiles on the north side\n")
        for bid in ("lamp", "kettle", "fence"):
            self.batch(bid, bid.title())
        self.batch("pond", "Pond", tree=None)
        self.put(".work/pond/asks.md", "# x\n\n## 1. 2026-01-02 10:00\n\nIn the coordinator's words:\n\n> Fish go in too.\n\nThe owner typed, 2026-01-02 09:59:\n\n> fish pls\n")
        self.put(".work/fence/merged.json", {"id": "fence", "head": "x", "merge": "x", "by": "kit", "unreviewed": None, "after_error": None, "at": ago(minutes=5)})
        self.kettle, self.fence = (fake.session_id("builder", x) for x in ("kettle", "fence"))
        self.world(session("ses_c", "coordinator"), session("ses_o", "helper", title="Help"), session(self.kettle, "builder", "kettle"),
                   session(self.fence, "builder", "fence"), session("ses_child", "coordinator", parent="ses_c"),
                   commands={"kit": "Start the kit now and look around."},
                   messages={"ses_c": [at(90, "Start the kit now and look around. Really."), at(85, "Start the kit now and look around."),
                                       at(80, "Let the lamp by the door burn all night long. And buy some fresh bread for the birds."),
                                       at(70, "Give the kettle a second handle on the left."), at(60, "Paint the old fence behind the house dark green"),
                                       at(50, "Oil the squeaking garden gate before the winter comes"), at(40, "The roof needs new tiles on the north side"), at(38, LONG),
                                       at(35, "no, green"), at(30, "On it.", "agent"), at(3, "The door squeaks too. My key is sk-ant-" + "api03-Zk3Qv9xT7bLm2Rw8Yp5Nc4Hd6Jf1Gs0")],
                             "ses_o": [at(20, "Words for another role in its own chat")], self.kettle: [at(10, "No icons.")], "ses_child": [at(9, "Read that file")]})

    def words(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["words", *args]), 0)
        return out.getvalue()

    def hanging(self):
        """(a call that gives no answer while the test runs, an event: it was made, an event: somebody waited until it answered)."""
        over, made, waited_out = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(over.set)

        def call(_):
            made.set()
            if not over.wait(HANGS):
                waited_out.set()
        return call, made, waited_out

    def blocks(self, *args):
        """[(its head without the time, the text, [where it stands])]"""
        out = []
        for block in re.split(r"(?m)^## (?=\d{4}-\d\d-\d\d \d\d:\d\d, to )", self.words(*args))[1:]:
            head, *lines = block.splitlines()
            out.append((head[21:], "\n".join(x[1:].removeprefix(" ") for x in lines if x.startswith(">")), [x[2:] for x in lines if x.startswith("- ")]))
        return out

    def test_all_of_them_whole_and_the_newest_first(self):
        want = [("The door squeaks too. My key is <masked>", ["no word from you since", "in no file"]), ("No icons.", ["no word from you since", "number 2 of job kettle ("]),
                ("Words for another role in its own chat", ["no word from you since", "in no file"]), ("no, green", ["too short to look up"]), (LONG, ["in no file"]),
                ("The roof needs new tiles on the north side", ["specs/done/roof.md"]), ("Oil the squeaking garden gate before the winter comes", ["planned, BACKLOG.md"]),
                ("Paint the old fence behind the house dark green", ["job fence (merged), and no word from you since"]),
                ("Give the kettle a second handle on the left.", ["number 1 of job kettle ("]),
                ("Let the lamp by the door burn all night long. And buy some fresh bread for the birds.", ["job lamp (", 'in no file: "And buy some fresh bread for the birds."']),
                ("Really.", ["too short to look up"]), ("and a gate", ["number 1 of job fence (merged), never answered"]), ("Fish go in too.", ["number 1 of job pond ("])]
        got = self.blocks()
        self.assertEqual([x[1] for x in got], [x[0] for x in want])
        for (_, text, stands), (_, notes) in zip(got, want):
            with self.subTest(text[:40]):
                self.assertEqual((len(stands), [x for x, line in zip(notes, stands) if not line.startswith(x)]), (len(notes), []), stands)
        self.assertEqual(got[2][0], '"Help"')
        self.assertIn("its builder has not answered yet", got[8][2][0])
        self.put(".work/kettle/report.md", SHOWN)
        self.assertIn("its report says \"done, `a.txt`\"", self.blocks()[8][2][0])

    def test_what_they_quote_of_an_agent_is_shown_as_the_agents(self):
        world, text = fake._load(), "'You know this from GitHub' yes, and paint the garden shed bright red"
        world["messages"]["ses_c"] += [{**said("**Merge train:** You know this from [GitHub](https://example.com)."), "at": ago(minutes=2)}, {**said(text, "owner"), "at": ago(minutes=1)}]
        world["messages"][self.kettle] += [{**said("I made the handle out of wood."), "at": ago(minutes=2)}, {**said("'I made the handle out of wood' why?", "owner"), "at": ago(minutes=1)}]
        self.put(".work/kit/fake.json", world)
        by = lambda who, quote: f"[the agent {who} wrote, {world['messages']['ses_c'][-2]['at'][:16].replace('T', ' ')}: {quote}]"
        shown = by("coordinator", "'You know this from GitHub'") + " yes, and paint the garden shed bright red"
        for args in ([], ["--open"], ["--open", "shed"], ["--after", "ses_c"]):
            with self.subTest(args):
                self.assertIn(shown, self.words(*args))
        asked = by("builder", "'I made the handle out of wood'") + " why?"
        self.assertIn(f"> {asked}\n", (self.top / ".work/kettle/asks.md").read_text(encoding="utf-8"))
        self.assertEqual([x[1] for x in self.blocks("kettle")].count(asked), 1)  # the file has it as shown, and it is one message all the same
        number = words._short(next(x["id"] for x in words._said(1) if x["text"] == text))
        self.put("docs/BACKLOG.md", f"| 1 | `shed` | {shown} ({number}) |\n")  # somebody copied it as it was shown
        self.assertIn("its place has each sentence", self.words("--kind", "wish", number))

    def test_all_that_is_on_one_job(self):
        passed = "in the coordinator's words"
        for job, want in (("kettle", [("No icons.", ""), ("Give the kettle a second handle on the left.", passed), ("Give the kettle a second handle on the left.", "")]),
                          ("fence", [("Paint the old fence behind the house dark green", ""), ("and a gate", "")]), ("pond", [("Fish go in too.", passed)])):
            with self.subTest(job):
                got = self.blocks(job)
                self.assertEqual([(text, passed if head.endswith(passed) else "") for head, text, _ in got], want)
        self.assertIn("number 1 of job fence (merged), never answered, and the job is merged", self.words("fence"))
        self.put(".work/kit/asks.json", [{"n": 1, "batch": "lamp", "by": "x", "ask": "Warm light?", "pick": "yes", "answer": "a cold one", "done": True, "at": ago(minutes=2)}])
        self.assertEqual([x[1] for x in self.blocks("lamp")][0], "a cold one")

    def test_an_old_job_has_the_words_of_its_time(self):
        self.batch("lamp", "Lamp", at=ago(days=10))
        world, text = fake._load(), "Let the lamp by the door burn all night long."
        world["messages"]["ses_c"] = [{**said(text, "owner"), "at": ago(days=9)}]
        self.put(".work/kit/fake.json", world)
        self.assertEqual([x[1] for x in self.blocks("lamp")], [text])

    def test_a_number_has_the_time_it_was_typed(self):
        self.words()
        typed = [m["at"][:16].replace("T", " ") for m in fake._load()["messages"][self.kettle]]
        self.assertIn(f"\n## 2. {typed[0]}\n", (self.top / ".work/kettle/asks.md").read_text(encoding="utf-8"))

    def test_a_wish_is_over_when_it_is_done_and_not_by_age(self):
        why = 'its report says "not done because the wood is wet"'
        self.batch("fence", "Fence", at=ago(days=10))
        self.put(".work/fence/report.md", "## Asked\n- 1: not done because the wood is wet\n")
        for days in (2, 8):
            with self.subTest(days=days):
                self.put(".work/fence/merged.json", {"id": "fence", "head": "x", "merge": "x", "by": "kit", "unreviewed": None, "after_error": None, "at": ago(days=days)})
                self.assertEqual(f'"and a gate" -> number 1 of job fence (merged), {why}' in self.words("--after", "ses_c"), True)
                self.assertIn(("and a gate", [f"number 1 of job fence (merged), {why}"]), [x[1:] for x in self.blocks()])

    def test_what_is_said_again_after_the_merge_is_a_new_wish(self):
        text, world = "The gate by the road still jumps open when I push it", fake._load()
        self.put(".work/fence/asks.md", f"# x\n\n## 1. {ago(minutes=60)[:16].replace('T', ' ')}\n\nThe owner typed, {ago(minutes=60)[:16].replace('T', ' ')}:\n\n> {text}\n")
        self.put(".work/fence/report.md", "## Asked\n- 1: done, gate.js\n")
        self.put(".work/fence/merged.json", {"id": "fence", "head": "x", "merge": "x", "by": "kit", "unreviewed": None, "after_error": None, "at": ago(minutes=50)})
        world["messages"]["ses_c"] = [{**said(words_, who), "at": ago(minutes=m)} for m, who, words_ in (
            (60, "owner", text), (40, "agent", "It is merged."), (10, "owner", text), (9, "agent", "I look."))]
        self.put(".work/kit/fake.json", world)
        self.assertEqual(self.words("--after", "ses_c").count(f'"{text}" -> in no file'), 1)
        for name in ("docs/DECISIONS.md", ".work/LESSONS.md"):  # the first saying is in it, and it was written just now for another reason
            self.put(name, f"> {text}\n")
            with self.subTest(name):
                self.assertEqual(self.words("--after", "ses_c").count(f'"{text}" -> {name.split("/")[1]}, and they said it before too'), 1)
                self.assertIn((text, [name.split("/")[1], "number 1 of job fence (merged), its report says \"done, gate.js\""]), [(x[1], sorted(x[2])) for x in self.blocks()])
            (self.top / name).unlink()

    def test_a_shortened_child_gets_its_order_word_for_word(self):
        order = lambda text: said(goals.head(text) + text, "code")
        first, more, second = "Look at the roof.\nResult: .work/roof/x.md", "Also the  *gutter*.", "Now the door.\n**Result:** `.work/door/x.md`"
        shortened = said(goals.head(then="\n---\n") + "Your chat was shortened. " + first, "code")
        for texts, want in (([order(more)], more), ([order(first), said("On it."), order(more), shortened], f"{first}\n\n{more}"),
                            ([order(first), order(more), order(second), order(more)], f"{second}\n\n{more}"),
                            ([order("y" * 9000), order(more)], "y" * 9000 + f"\n\n{more}"),
                            ([order(first), order("y" * 20000), order("z" * 20000), order(more)],
                             f"{first}\n\n(1 older messages behind this one are left out: ask who started you for them.)\n\n{'z' * 20000}\n\n{more}")):
            with self.subTest(want[:60]):
                self.world(session("ses_kid", "helper", parent="ses_c"), messages={"ses_kid": texts})
                self.assertEqual(self.words("--after", "ses_kid").partition("\n---\n")[2],
                                 f"Your chat was shortened. What you were told to do, word for word, the newest last:\n\n{want}\n")
        self.put(".work/goal.md", "The kettle is light.")
        few = goals.head(then="", only=roles.table(self.top)["helper"]["values"]).strip()
        self.assertEqual([x in few for x in ("The kettle", "\n9. ", "\n1. ")], [False, True, False])
        self.assertEqual((self.words("--first", "helper").strip(), self.words("--after", "ses_kid").partition("\n---\n")[0].strip()), (few, few), "a small reader, also after a cut")

    def test_what_a_shortened_chat_is_told(self):
        work, values = self.top / ".work/kettle", goals.VALUES.read_text(encoding="utf-8").strip()
        for sid, want in ((self.kettle, f"Your chat was shortened. Before the next step read again, whole: {work / 'brief.md'}, {work / 'asks.md'}.\n"
                                        'What the owner typed in this chat, the newest first:\n- TIME: "No icons." -> no word from you since\n'),
                          ("ses_o", 'Your chat was shortened.\nWhat the owner typed in this chat, the newest first:\n- TIME: "Words for another role in its own chat" -> no word from you since\n'),
                          (self.fence, ""), ("ses_child", ""), ("ses_gone", "")):
            for goal in "", "The kettle is light.", "The kettle is red.":  # as the file has it at that moment
                with self.subTest(want[:60], sid=sid, goal=goal):
                    self.put(".work/goal.md", goal)
                    top = goals.head(then="\n---\n", only=roles.table(self.top)["helper"]["values"]) if sid == "ses_o" else (  # a helper's
                        f"The goal that all work here serves:\n\n{goal}\n\n" if goal else "") + f"{values}\n\n---\n"
                    told = "" if sid == "ses_gone" else top + (want or "Your chat was shortened.\n")
                    self.assertEqual(re.sub(r"(?m)^- \d\d-\d\d \d\d:\d\d", "- TIME", self.words("--after", sid)), told)
        self.assertTrue(self.words("--after", "ses_c").startswith("The goal that all work here serves:\n\nThe kettle is red.\n\n" + values + "\n\n---\nYour chat was shortened. What the owner said"))
        self.put(".work/goal.md", "x" * 40000)
        long = self.words("--after", "ses_child")
        self.assertIn(f"(Cut here. All of it: {self.top / '.work/goal.md'})", long)
        self.assertLess(len(long), 30400 + len(values), "a goal by mistake as large as this does not fill the chat after each cut")
        (self.top / ".work/goal.md").unlink()
        text = self.words("--after", "ses_c")
        self.assertIn("\n---\nYour chat was shortened. What the owner said", text)
        for some in ("fresh bread", "no, green", "And the last word is blue."):
            self.assertIn(some, text)
        for some in ("The roof needs new tiles", "Paint the old fence"):
            self.assertIn(some, text, "a job that is merged and a built spec only quote it: nobody said that it is done")
            number = re.search(rf'([0-9a-f]{{8}}): "{some}', text)[1]
            for chat in ("ses_c", "ses_o"):
                self.kind(chat, "done", number, "--why", f"{chat} saw it on the house")
        self.assertNotIn("The roof needs", self.words("--after", "ses_c"), "it is built, and they were told")
        world = fake._load()
        world["messages"]["ses_c"] += [{**said("and a gate", "owner"), "at": ago(minutes=58)}, {**said("The fence is merged."), "at": ago(minutes=1)}]
        self.put(".work/kit/fake.json", world)
        now = self.words("--after", "ses_c")
        self.assertNotIn("Paint the old fence", now, "it is merged, and they were told")
        self.assertIn('"and a gate" -> number 1 of job fence (merged), never answered, and the job is merged', now)
        self.put(".work/kit/fake.json", {**world, "messages": {**world["messages"], "ses_c": world["messages"]["ses_c"][:-1]}})
        with mock.patch.object(words, "MOST", 500):
            short = self.words("--after", "ses_c").partition("\n---\n")[2].splitlines()[1:]
        self.assertLessEqual(sum(len(x) + 1 for x in short if not x.startswith("(")), 500)
        self.assertLess(sum(len(x) + 1 for x in short), 1900)
        self.assertIn("The door squeaks too", "\n".join(short))
        search = common.typed("kit words --open")
        self.assertIn(f" of 10 open messages are here. Search the others, `{search} <words of theirs>`, before you", short[0])
        self.assertRegex(short[0], r"^\(\d of 10 .* ALL of them stand whole, by kind, in .*open-words\.md\.\)$")
        self.assertIn("what they asked, not whether it is done", self.filed())
        with mock.patch.object(words, "_said", side_effect=OSError("locked")):
            self.assertIn(f"Before the next step run `{search}`", self.words("--after", "ses_c"))
        self.assertIn("And the last word is blue.", self.filed(), "what has no room stands there whole")

    def filed(self, name="open-words.md"):
        return " ".join((self.top / ".work/kit" / name).read_text(encoding="utf-8").split())

    def day(self, *texts, answered=True, window=1_000_000):
        """The coordinator's chat with these messages, one a minute, and no wish that is left of a job."""
        for bid in ("kettle", "fence", "pond"):
            (self.top / f".work/{bid}/asks.md").unlink(missing_ok=True)
        n = len(texts)
        chat = [{**said(text, "owner"), "at": ago(minutes=n - i + 5)} for i, text in enumerate(texts)] + [{**said("I have it."), "at": ago(minutes=1)}] * answered
        self.world(session("ses_c", "coordinator", model="m/x"), messages={"ses_c": chat}, models={"m/x": {"input": window, "efforts": []}})

    def later(self, days):
        """As if so many days had passed."""
        back = lambda at: (datetime.fromisoformat(at) - timedelta(days=days)).isoformat(timespec="seconds")
        world, path = fake._load(), self.top / ".work/kit/kinds.json"
        world["messages"]["ses_c"] = [{**m, "at": back(m["at"])} for m in world["messages"]["ses_c"]]
        self.put(".work/kit/fake.json", world)
        if path.is_file():
            book = json.loads(path.read_text(encoding="utf-8"))
            self.put(".work/kit/kinds.json", {**book, "since": back(book["since"])})

    def told(self):
        """{number: (its kind, its text, where it stands)}, and the lines before them."""
        own = self.words("--after", "ses_c").partition("\n---\n")[2]
        parts = re.split(r"(?m)^- \d\d-\d\d \d\d:\d\d ([0-9a-f]{8})(?:, (\w+))?: ", own)
        rows = zip(parts[1::3], parts[2::3], parts[3::3])
        out = {}
        for number, kind, rest in rows:
            text, _, notes = rest.rstrip("\n").rpartition('" -> ') if '" -> ' in rest else (rest.rstrip("\n")[:-1], "", "")
            out[number] = kind or "", text[1:].replace("\n  ", "\n"), notes
        return out, parts[0]

    def kind(self, chat, *args, says=None):
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": chat}):
            if says is None:
                return self.words("--kind", *args)
            with self.assertRaisesRegex(common.Refused, says):
                cli.main(["words", "--kind", *args])

    def test_nothing_open_leaves_unseen_and_the_chat_starts_small(self):
        texts = [f"Shelf {i} of the shop needs its own label number {i}" + " and one more line on it" * (20 if i % 18 == 0 else 0) for i in range(1000)]
        for window, most in ((32_000, 8640), (50_000, 13500), (200_000, 40000), (1_000_000, 40000), (None, 13500)):
            self.day(*texts, window=window)
            for days in (0, 1, 30):
                with self.subTest(window=window, days=days):
                    self.later(days)
                    (rows, top), file = self.told(), self.filed()
                    self.assertEqual(sum(f'"{x}"' not in file for x in texts), 0, "of 1,000 that are open, so many are in no file")
                    self.assertEqual([x[1] for x in rows.values() if x[1] not in texts], [], "whole or not at all")
                    lines = self.words("--after", "ses_c").partition("\n---\n")[2]
                    self.assertLessEqual(len(lines), most + 1800)
                    self.assertGreater(len(lines), most * .9)
                    self.assertIn(texts[-1], lines, "the newest first")
                    self.assertIn(f"({len(rows)} of 1000 open messages are here.", top)
                    self.assertIn(f"ALL of them stand whole, by kind, in {self.top / '.work/kit/open-words.md'}", top)
                    self.assertIn(f"({1000 - len(rows)} THAT NOBODY PLACED ARE NOT HERE", top)
        self.day("Say it. " * 9000)
        rows, top = self.told()
        self.assertEqual((rows, "(0 of 1 open" in top), ({}, True), "one that is too long for any chat")
        self.assertLess(max(map(len, (self.top / ".work/kit/open-words.md").read_text(encoding="utf-8").splitlines())), 1100, "an agent's reader cuts a longer line")
        self.day("Say it. " * 9000, answered=False)
        self.assertRegex(self.told()[1], r"NOT ANSWERED YET and with no room here: [0-9a-f]{8}\.")
        self.day(*(f"Shelf {i} needs its own label " + "and one more line on it " * 60 for i in range(60)), answered=False)
        rows, top = self.told()
        self.assertRegex(top, rf"NOT ANSWERED YET and with no room here: ([0-9a-f]{{8}}, ){{8}}[0-9a-f]{{8}} and {60 - len(rows) - 9} more\.")

    def test_which_come_first_when_there_is_no_room_for_all(self):
        texts = [f"{what} number {i} is about the shop and its shelves" for what in ("Loose", "Rule", "Rest", "Newest") for i in range(10)]
        self.day(*texts)
        number = {text: n for n, (_, text, _) in self.told()[0].items()}
        self.kind("ses_p", "principle", *(number[x] for x in texts if x.startswith("Rule")))
        self.kind("ses_p", "order", *(number[x] for x in texts if x.startswith("Rest")))
        room = 2 * sum(len(x) + 1 for x in self.words("--open", "Newest").splitlines()[1:])  # half of it is just enough for these ten
        shown = lambda: sorted({x[1].split()[0] for x in self.told()[0].values()})
        with mock.patch.object(words, "MOST", room):
            self.assertEqual((shown(), "NOBODY PLACED" in self.told()[1]), (["Loose", "Newest"], False), "nothing else holds those that nobody placed")
            self.put("docs/specs/a.md", "".join(f"- {number[x]}\n" for x in texts if x.startswith("Loose")))
            self.assertEqual(shown(), ["Newest", "Rule"], "the docs have the number of each loose one, so what stands for good comes first")
        with mock.patch.object(words, "MOST", 90000):
            self.assertEqual(shown(), ["Loose", "Newest", "Rest", "Rule"])

    def test_the_kinds_of_a_long_day(self):
        """The shape of a real list of 373: so many of each kind, 21 of them longer than 400 characters. With room for all of them."""
        room = mock.patch.object(words, "MOST", 90000)
        room.start()
        self.addCleanup(room.stop)
        shape = {"order": 76, "principle": 64, "complaint": 71, "question": 15, "yes": 22, "wish": 98, "done": 27}
        kinds = [kind for kind, n in shape.items() for _ in range(n)]
        kinds = [kinds[i * 100 % 373] for i in range(373)]  # mixed
        texts = ["yes to all" if kind == "yes" else f"Shelf {i} of the shop needs its own label number {i}" + ".\n\nAnd one more line on it" * (20 if i % 18 == 0 else 0)
                 for i, kind in enumerate(kinds)]
        self.day(*texts)
        rows, top = self.told()
        self.assertEqual(sorted(x[1] for x in rows.values()), sorted(x for x in texts if x != "yes to all"), "with no kind named each is there, whole")
        self.assertIn("(351 have no kind yet.", top)
        self.assertIn("(22 closed since this was last told.", top)
        number = {text: n for n, (_, text, _) in rows.items()}
        by = {kind: [number[t] for t, k in zip(texts, kinds) if k == kind] for kind in shape if kind != "yes"}
        self.put("docs/specs/shop.md", "".join(f"- {number[t]} \"{' '.join(t.split())}\"\n" for t, k in zip(texts, kinds) if k == "wish"))
        for kind, ns in by.items():
            for chat in ("ses_c", "ses_p")[:1 + (kind == "done")]:
                self.kind(chat, kind, *ns, *(["--why", f"{chat} looked at the shelf"] if kind == "done" else []))
        stay = sorted(t for t, k in zip(texts, kinds) if k not in ("yes", "wish", "done"))
        for days in (0, 1, 30):
            with self.subTest(days=days):
                self.later(days)
                (rows, top), file, closed = self.told(), self.filed(), self.words("--closed")
                self.assertEqual(sorted(x[1] for x in rows.values()), stay)
                self.assertIn("(226 of 324 open", top)
                self.assertIn("(98 of them are wishes for the product", top)
                self.assertEqual("(27 closed since" in top, not days, "told once")
                for n in by["wish"]:
                    self.assertIn(n, file)
                self.assertEqual((sum(n in closed for n in by["done"]), closed.count("a yes, and you answered since")), (27, 22), "each that closed, with its why")
        self.assertIn("principle: 64", self.filed())

    def test_only_two_chats_that_looked_close_a_message(self):
        texts = "The labels of the shelves should all be blue. Delete no picture of mine", "Never paint a shelf without asking me", "Why is the shop shut on a Monday morning"
        self.day(*texts)
        for page in ("docs/DECISIONS.md", ".work/LESSONS.md", "docs/ROADMAP.md", "docs/specs/done/a.md"):
            self.put(page, "\n".join(texts))
        rows, _ = self.told()
        self.assertEqual([x[1] for x in rows.values()], [*reversed(texts)], "a page that quotes them says of nothing that it is done")
        why, rule, wish = rows
        self.kind("ses_p", "done", why, says="nothing shows that it is done")
        self.kind("ses_p", "wish", "0" * 8, says="no message of the owner has the number 0{8}")
        for line, lacks in (("Labels", "its number stands in no page"), (f"- {wish}, {rule}", "lacks \"The labels"), (f"- {texts[0]}\n- {wish}", "lacks \"The labels"),
                            (f"- {wish} \"The labels of the shelves should all be blue.\"", "lacks \"Delete no picture of mine\"")):
            with self.subTest(line):
                self.put("docs/specs/app.md", line)
                self.assertIn(lacks, self.kind("ses_p", "wish", wish))
                self.assertIn(lacks, self.told()[0][wish][2])
        self.put("docs/specs/app.md", f"- {wish}: \"The labels of the shelves should all be blue\"\n- {wish}: delete no picture of mine")
        self.assertIn("is not told of it", self.kind("ses_p", "wish", wish))
        self.kind("ses_p", "done", why, "--why", "told at noon"), self.kind("ses_p", "principle", rule)
        self.kind("ses_r", "done", why, "--why", "Told at noon!", says="another chat said just that")
        self.kind("ses_p", "done", why, "--why", "I told them at noon")
        self.kind("", "done", why, "--why", "by hand, in no chat")
        rows, top = self.told()
        self.assertEqual([x[0] for x in rows.values()], ["done", "principle"], "one chat, twice, and nobody's: it is open")
        self.assertIn("I told them at noon", rows[why][2])
        self.assertIn(texts[0], self.filed(), "a wish that has its place is open, only not in the chat")
        self.kind("ses_r", "done", why, "--why", "the answer stands in the chat")
        rows, top = self.told()
        self.assertEqual(([*rows], "(1 closed since" in top), ([rule], True))
        self.assertIn('done: "I told them at noon"', self.words("--closed"))
        self.put("docs/specs/app.md", f"- {wish}: labels")
        self.assertIn(wish, self.told()[0], "it went from its row, so it is back")
        self.assertEqual((self.words("--open", "MONDAY"), self.words("--open", "blue", "picture").count(wish)), ("Nothing with these words that the owner said is open. They may have said it in other words\n", 1))
        self.kind("ses_p", "order", why)
        self.assertEqual(self.told()[0][why][0], "order", "a newer kind takes the place of the old one")
        self.put(".work/kit/kinds.json", "{")
        rows, top = self.told()
        self.assertEqual((len(rows), "kinds.json cannot be used" in top), (3, True))

    def test_an_open_message_is_found_with_some_of_its_words(self):
        """An agent asks in its own words, often in one phrase, and "nothing" reads as "they never said it"."""
        want = "Each shop moves to the new shelves on its own, we only hand it a list of the changes"
        self.day(want, *(f"Lamp {i} of the shop is warm" for i in range(20)), "The new list is blue")
        for asked in (["move shops to new shelves guide"], ["moving", "shop", "handover", "list"], ["CHANGE"], [next(n for n, x in self.told()[0].items() if x[1] == want)]):
            with self.subTest(asked):
                self.assertIn(want, self.words("--open", *asked).splitlines()[1])
        found = self.words("--open", "shop lamp").splitlines()
        self.assertEqual((found[0], len(found)), ("(10 of the 21 open messages that hold any of these words, the best first. What they said in other words is not among them.)", 11))
        self.assertEqual(self.words("--open", "bicycle"), "Nothing with these words that the owner said is open. They may have said it in other words\n")

    def test_the_end_of_a_job_that_quotes_them_closes_nothing(self):
        text = "Paint the old fence behind the house dark green"
        for end in ("merged", "dropped"):
            self.batch("fence", "Fence", at=ago(hours=1))
            self.day(text)
            (self.top / ".work/fence/merged.json").unlink(missing_ok=True)
            self.put(".work/fence/closed.json", {"id": "fence", "as": end, "why": None, "left": None, "at": ago(minutes=2)})
            (number,) = self.told()[0]
            for kind in ("order", "question", "complaint", "principle"):
                with self.subTest(end=end, kind=kind):
                    self.kind("ses_p", kind, number)
                    self.assertIn(number, self.told()[0])
        for chat in ("ses_p", "ses_r"):
            self.kind(chat, "done", number, "--why", f"{chat} saw it green")
        self.assertEqual(self.told()[0], {})

    def test_a_number_that_a_report_answered_is_closed_but_no_rule(self):
        self.day("Never paint a shelf without asking me")
        (number,) = self.told()[0]
        self.put(".work/lamp/asks.md", f"# x\n\n## 1. {ago(minutes=5)[:16].replace('T', ' ')}\n\n> Never paint a shelf without asking me\n")
        self.put(".work/lamp/report.md", "## Asked\n- 1: done, a.txt\n")
        self.put(".work/lamp/merged.json", {"id": "lamp", "head": "x", "merge": "x", "by": "kit", "unreviewed": None, "after_error": None, "at": ago(minutes=3)})
        self.assertEqual(self.told()[0], {})
        self.assertIn('its report says "done, a.txt"', self.words("--closed"))
        self.kind("ses_p", "principle", number)
        self.assertIn(number, self.told()[0])

    def test_one_chat_that_calls_a_rule_done_does_not_close_it(self):
        """A merged job's report answered its number, so only its kind keeps it: "done" from one chat must not take that away."""
        text = "Never throw away one of my pictures"
        for kind, by, stays in (("principle", ["ses_p"], 1), ("complaint", ["ses_p"], 1), ("principle", ["ses_p", "ses_p"], 1),
                                ("principle", [""], 1), ("principle", ["ses_p", "ses_q"], 0), ("order", [], 0)):
            with self.subTest(kind, by=by):
                (self.top / ".work/kit/kinds.json").unlink(missing_ok=True)
                self.day(text)
                self.put(".work/lamp/asks.md", f"# x\n\n## 1. {ago(minutes=5)[:16].replace('T', ' ')}\n\n> {text}\n")
                self.put(".work/lamp/report.md", "## Asked\n- 1: done, door.txt\n")
                self.put(".work/lamp/closed.json", {"id": "lamp", "as": "merged", "why": None, "left": None, "at": ago(minutes=3)})
                number, = [n for n in re.findall(r"\b[0-9a-f]{8}\b", self.words("--closed") + self.words("--open"))][:1]
                self.kind("ses_o", kind, number)
                for k, sid in enumerate(by):
                    self.kind(sid, "done", number, "--why", f"saw it in place number {k}")
                self.assertEqual(len(self.told()[0]), stays)

    def test_a_report_of_a_job_that_was_dropped_answers_nothing(self):
        """Its work never went in. One that asked for nothing new stays closed."""
        text = "Paint the garden door dark blue"
        for end, said_, stays in (("merged", "done, door.txt", 0), ("dropped", "done, door.txt", 1), ("dropped", "went on", 0), ("dropped", "not done because it rains", 1)):
            for typed in (True, False):  # False: known in the coordinator's words only
                with self.subTest(end, says=said_, typed=typed):
                    self.day(*[text] * typed)
                    self.put(".work/lamp/asks.md", f"# x\n\n## 1. {ago(minutes=5)[:16].replace('T', ' ')}\n\n> {text}\n")
                    self.put(".work/lamp/report.md", f"## Asked\n- 1: {said_}\n")
                    self.put(".work/lamp/closed.json", {"id": "lamp", "as": end, "why": None, "left": None, "at": ago(minutes=3)})
                    self.assertEqual([x[1] for x in self.told()[0].values()], [text] * stays)

    def test_a_number_closes_only_what_was_given_to_the_job(self):
        """Three wishes in one message, one of them given to a job: its "done" says nothing of the others."""
        at, blue, rest = (lambda m: ago(minutes=m)[:16].replace("T", " ")), "Paint the garden door dark blue.", " And never throw away one of my pictures. Hm."
        self.put(".work/lamp/report.md", "## Asked\n- 1: done, door.txt\n")
        self.put(".work/lamp/merged.json", {"id": "lamp", "head": "x", "merge": "x", "by": "kit", "unreviewed": None, "after_error": None, "at": ago(minutes=3)})
        for given, typed, stays in ((blue, blue + rest, True), ("The door is to be blue, see page 3.", blue + rest, True), (blue + rest, blue + rest, False), ("The door is to be blue, see page 3.", "Blue door pls", False),
                                    (blue, f"Yes! {blue}", False), (blue, f"{blue} No plastic.", True), (blue, "paint the garden door dark blue and never throw away my pictures", True)):
            with self.subTest(given, typed=typed):
                self.day(typed)
                self.put(".work/lamp/asks.md", f"# x\n\n## 1. {at(5)}\n\nIn the coordinator's words:\n\n> {given}\n\nThe owner typed, {at(6)}:\n\n> {typed}\n")
                self.assertEqual([x[1] for x in self.told()[0].values()], [typed] * stays)

    def test_a_chat_that_no_order_began_gets_the_goal_and_the_values_alone(self):
        self.put(".work/goal.md", "The kettle is light.")
        for agent, want in (("coordinator", True), ("product", True), ("build", False), ("mine", False), ("", False)):  # an empty name is no "what did the owner say this week"
            with self.subTest(agent):
                self.assertEqual(self.words("--first", agent).strip(), goals.head(then="").strip() if want else "")

    def test_the_goal_comes_whatever_is_wrong_with_the_rest(self):
        self.put(".work/goal.md", "The kettle is light.")
        hangs, made, _ = self.hanging()
        for what, wrong, wait in (("OSError: database is locked", mock.Mock(side_effect=OSError("database is locked")), PATIENT), ("not done in 0.2 s", hangs, .2)):
            with self.subTest(what), mock.patch.object(words, "_said", wrong), mock.patch.object(words, "WAIT", wait):
                now = self.words("--after", "ses_c")
                self.assertTrue(wrong is not hangs or made.wait(HANGS), "one that comes late would read, and write, once the stand-in is gone")
                self.assertIn("The kettle is light.", now)
                self.assertIn(f"NOT READ: what you were told to do, or what the owner said and is still open ({what})", now)
                self.assertNotIn("open-words", now)
        kit, its, day = self.top / ".work/kit", f"open-words-{words._short('ses_o')}.md", datetime(2026, 1, 2, 9, 59).timestamp()
        for name in ("open-words.md", its):
            self.put(f".work/kit/{name}", "x")
            os.utime(kit / name, (day, day))
        for chat, name, whom in (("ses_c", "open-words.md", "to the coordinator"), ("ses_o", its, "in this chat"), (self.kettle, "open-words.md", "to the coordinator")):
            with self.subTest(chat), mock.patch.object(words, "_said", side_effect=OSError("locked")):
                self.assertIn(f"{kit / name}, what they said {whom} as it stood on 2026-01-02 09:59; nothing newer is in it.", self.words("--after", chat))

    def test_a_server_that_does_not_answer_costs_no_words(self):
        self.day("Paint the door")
        self.assertLess(words.ASK, WAIT, "the server may take all the time there is for the words")
        hangs, made, waited_out = self.hanging()
        with mock.patch.object(fake, "window", hangs), mock.patch.object(words, "ASK", .1):
            self.assertEqual([x[1] for x in self.told()[0].values()], ["Paint the door"])
            self.assertTrue(made.wait(HANGS), "nobody asked the server")
        self.assertFalse(waited_out.is_set(), "the words came only once the server had answered")

    def test_another_chat_gets_only_what_is_open(self):
        self.day()
        self.world(session("ses_c", "coordinator"), session("ses_o", "helper"), messages={"ses_o": [{**said(x, "owner"), "at": ago(minutes=9)} for x in ("yes to all", "Leave the door open")] + [said("It is.")]})
        self.assertEqual(re.findall(r'(?m)^- .{11}: "(.*?)"', self.words("--after", "ses_o")), ["Leave the door open"])
        texts = [f"Shelf {i} of the shop needs its own label number {i}" for i in range(400)]
        self.world(session("ses_o", "helper", model="m/x"), models={"m/x": {"input": 50_000, "efforts": []}},
                   messages={"ses_o": [{**said(x, "owner"), "at": ago(minutes=9)} for x in texts] + [said("It is.")]})
        now = self.words("--after", "ses_o").partition("\n---\n")[2]
        self.assertLess(len(now), 13500 + 400)
        path = re.search(r"\(\d+ of 400 are here\. ALL of them, whole: .*(open-words-[0-9a-f]{8}\.md)\.", now)[1]
        self.assertEqual([x for x in texts if f'"{x}"' not in self.filed(path)], [])
        for chat, want in (("ses_o", 1), ("ses_p", 0)):
            with self.subTest(chat), mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": chat}):
                self.assertEqual(self.words("--open", texts[0]).count(texts[0]), want, "the text after a cut sends a chat to this command")

    def test_an_answered_yes_is_closed(self):
        for text, answered, stays in (("yes", True, False), ("Yes to all!", True, False), ("ok, go ahead please", True, False), ("yes", False, True), ("no, green", True, True),
                                      ("yes, but green", True, True), ("yes to all. Paint the door", True, True), ("to all", True, True), ("sure?", True, True), ("a cold one", True, True)):
            with self.subTest(text, answered=answered):
                self.day(text, answered=answered)
                self.assertEqual([x[1] for x in self.told()[0].values()], [text] * stays)
        ask = {"n": 1, "batch": "lamp", "by": "x", "ask": "Warm light?", "pick": "yes", "answer": "a cold one", "at": ago(minutes=9), "closed_at": ago(minutes=2)}
        for done, more, stays in ((True, {}, False), (False, {}, True), (True, {"reached": False}, True)):
            with self.subTest(done=done, **more):
                self.put(".work/kit/asks.json", [{**ask, "done": done, **more}])
                self.assertEqual(len(self.told()[0]), stays)
        for answer, stays in (("Blue. And from now on never buy plastic shelves again", True), ("A lamp that is warm and stands beside the door", False)):
            with self.subTest(answer):
                self.day(answer)
                self.put(".work/kit/asks.json", [{**ask, "done": True, "answer": answer, "choices": ["None", "A lamp that is warm and stands beside the door"]}])
                self.assertEqual(len(self.told()[0]), stays, "words of their own beside the choice may order something")


if __name__ == "__main__":
    unittest.main()
