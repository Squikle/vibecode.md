"""`kit words`: the owner's words of a week, whole and as typed, and where the files say each stands."""
import contextlib
import io
import re
import unittest
from unittest import mock

from shop import Shop, ago, said, session
from engine import fake
from roles import goal as goals
from view import cli, words

SHOWN = "## What changed\n\n## Asked\n- 1: done, `a.txt`\n"
LONG = "The shed gets a shelf for each of the tools that hang on the wall today.\n\n" + "It is dry in there and there is room. " * 12 + "And the last word is blue."


class Words(Shop):
    def setUp(self):
        super().setUp()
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
        for days, told in ((2, True), (8, False)):
            with self.subTest(days=days):
                self.put(".work/fence/merged.json", {"id": "fence", "head": "x", "merge": "x", "by": "kit", "unreviewed": None, "after_error": None, "at": ago(days=days)})
                self.assertEqual(f'"and a gate" -> number 1 of job fence (merged), {why}' in self.words("--after", "ses_c"), told)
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

    def test_what_a_shortened_chat_is_told(self):
        work, values = self.top / ".work/kettle", goals.VALUES.read_text(encoding="utf-8").strip()
        for sid, want in ((self.kettle, f"Your chat was shortened. Before the next step read again, whole: {work / 'brief.md'}, {work / 'asks.md'}.\n"
                                        'What the owner typed in this chat, the newest first:\n- TIME: "No icons." -> no word from you since\n'),
                          ("ses_o", 'Your chat was shortened.\nWhat the owner typed in this chat, the newest first:\n- TIME: "Words for another role in its own chat" -> no word from you since\n'),
                          (self.fence, ""), ("ses_child", ""), ("ses_gone", "")):
            for goal in "", "The kettle is light.", "The kettle is red.":  # as the file has it at that moment
                with self.subTest(want[:60], sid=sid, goal=goal):
                    self.put(".work/goal.md", goal)
                    told = "" if sid == "ses_gone" else (f"The goal that all work here serves:\n\n{goal}\n\n" if goal else "") + f"{values}\n\n---\n" + (want or "Your chat was shortened.\n")
                    self.assertEqual(re.sub(r"(?m)^- \d\d-\d\d \d\d:\d\d", "- TIME", self.words("--after", sid)), told)
        self.assertTrue(self.words("--after", "ses_c").startswith("The goal that all work here serves:\n\nThe kettle is red.\n\n" + values + "\n\n---\nYour chat was shortened. What the owner said"))
        self.put(".work/goal.md", "x" * 40000)
        long = self.words("--after", "ses_child")
        self.assertIn(f"(Cut here. All of it: {self.top / '.work/goal.md'})", long)
        self.assertLess(len(long), 30400 + len(values), "a goal by mistake as large as this does not fill the chat after each cut")
        (self.top / ".work/goal.md").unlink()
        text = self.words("--after", "ses_c")
        self.assertIn("\n---\nYour chat was shortened. What the owner said", text)
        for some in ("fresh bread", "no, green", "(whole: `kit words`)"):
            self.assertIn(some, text)
        self.assertNotIn("The roof needs", text, "it is built, and they were told")
        world = fake._load()
        world["messages"]["ses_c"] += [{**said("and a gate", "owner"), "at": ago(minutes=58)}, {**said("The fence is merged."), "at": ago(minutes=1)}]
        self.put(".work/kit/fake.json", world)
        now = self.words("--after", "ses_c")
        self.assertNotIn("Paint the old fence", now, "it is merged, and they were told")
        self.assertIn('"and a gate" -> number 1 of job fence (merged), never answered, and the job is merged', now)
        self.put(".work/kit/fake.json", {**world, "messages": {**world["messages"], "ses_c": world["messages"]["ses_c"][:-1]}})
        with mock.patch.object(words, "MOST", 500):
            short = self.words("--after", "ses_c").partition("\n---\n")[2].splitlines()[1:]
        self.assertLess(sum(len(x) + 1 for x in short), 600)
        self.assertIn("The door squeaks too", "\n".join(short))
        self.assertRegex(short[-1], r"^\d more: `kit words`$")


if __name__ == "__main__":
    unittest.main()
