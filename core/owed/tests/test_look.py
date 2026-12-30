"""A look of the watch at the list: what closes, what the owner's words do, who is told, and that no chat is woken for it."""
import subprocess
import sys
import time
from unittest import mock

import common
from made import CHIEF, NEW, OLD, Owed
from owed import book, proof, stand

sys.path.insert(1, str(common.HERE / "watch" / "tests"))
from seen import Seen  # noqa: E402


class Closes(Owed):
    def test_a_proved_box_is_never_looked_at_again(self):
        start = self.commit("the rules", self.rules(6, 0), cwd=self.main)
        n = self.add(self.lines(6))
        self.look()
        self.assertNotIn("proved", self.box(n))
        self.commit("all new", self.rules(6, 6), cwd=self.main)
        self.look()
        self.assertEqual(self.box(n)["proved"]["commit"], common.git("rev-parse", "main"))
        before = self.box(n)
        self.commit("reworded, and rightly so", self.rules(6, 1), cwd=self.main)
        self.look(60)
        self.assertEqual(self.box(n), before)
        self.assertNotEqual(start, before["proved"]["commit"])

    def test_several_proofs_all_have_to_hold(self):
        self.commit("the rules", self.rules(6, 0), cwd=self.main)
        n = self.add(self.lines(6), "word")
        self.say(f"box {n} done")
        self.look()
        self.assertNotIn("proved", self.box(n), "their word is there, and the lines are not")
        self.commit("all new", self.rules(6, 6), cwd=self.main)
        self.look()
        self.assertIn("proved", self.box(n))

    def test_the_replies_that_code_reads(self):
        for text, done in (("box {0} done", 1), ("Box {0} done.", 1), ("box {0} {1} done", 2), ("boxes {0}, {1} done", 2), ("box {0} and {1} done", 2), ("box {0}, and {1} done", 2), ("thanks\nBOX {0} DONE\nnow the next", 1),
                           ("yes", 0), ("{0} done", 0), ("box {0} is done, I think", 0), ("box {0} done?", 0), ("is box {0} done", 0), ("ok", 0)):
            with self.subTest(text):
                some = [self.add("word", says=text), self.add("word", says=f"{text} two")]
                self.say(text.format(*some))
                self.look()
                self.assertEqual(sum("proved" in self.box(n) for n in some), done)

    def test_a_number_without_end_blinds_no_look(self):
        n = self.add("word")
        self.say(f"box {'9' * 5000} done\nbox {n} done")
        self.look()
        self.assertIn("proved", self.box(n))

    def test_the_same_words_from_an_agent_close_nothing(self):
        n = self.add("word")
        self.say(f"box {n} done", who="agent")
        self.say(f"box {n} done", who="code")
        self.world["sessions"].append(self.chat("ses_kitabc", "builder", ours=True))
        self.save()
        self.say(f"box {n} done", sid="ses_kitabc")
        self.say(f"box {n} done", question="Is it done?")
        self.look()
        self.assertNotIn("proved", self.box(n))

    def test_drop_box(self):
        one, two = self.add("word"), self.add("word")
        self.say(f"drop box {one}")
        self.look()
        self.assertEqual((self.box(one)["dropped"]["words"], "dropped" in self.box(two)), (f"drop box {one}", False))
        self.assertEqual(self.add("word"), 3, "its number is not used again")

    def test_their_word_on_a_merged_job_that_its_reviewer_did_not_name(self):
        self.commit("the rules", self.rules(6, 0), cwd=self.main)
        proofs = self.lines(6)
        self.built("a")
        self.built("b", self.rules(6, 3))
        before, bad = self.add("job", on="a"), self.add("job", proofs, on="b")
        self.say(f"box {before} {bad} done")
        self.look()
        self.assertNotIn("proved", self.box(before), "it is not merged yet")
        for name in "ab":
            self.handed(name)
            self.merge(name)
        self.look()
        self.assertIn("proved", self.box(before), "written before the merge, it counts from then on")
        here = stand.stand(self.world_(), self.box(bad))
        self.assertIn("3 of 6 old lines are still there", here.why)

    def test_words_and_a_reply_in_one_message(self):
        """The coordinator used the message for something else: the reply in it counts all the same."""
        self.asked(7)
        one, two = self.add("job", "word"), self.add("answer:7", "word")
        first, second = "no need to prove it by the job", "the blue one, and make it big"
        self.say(f"{first}\nbox {one} done")
        self.say(f"{second}\nbox {two} done")
        self.good("proof", one, "--off", "job", "--words", first)
        self.good("words", two, second, "--answer", 7)
        self.asked(7, answer="blue", closed=self.iso())
        self.look()
        self.assertEqual(["proved" in self.box(n) for n in (one, two)], [True, True])

    def test_a_reply_typed_while_no_look_could_hear_it(self):
        for name in ("the list was broken", "the first look after two days failed", "the memory of the looks was lost"):
            with self.subTest(name):
                n = self.add("word", says=name)
                self.look()
                if name == "the list was broken":
                    book.path().write_text("{", "utf-8")
                    self.look()
                self.say(f"box {n} done")
                self.wait(2 * 1440)
                if name == "the list was broken":
                    self.look()
                    self.good("restore")
                elif name == "the memory of the looks was lost":
                    self.memory = {}
                else:
                    with mock.patch.object(stand, "World", side_effect=common.Refused("git is at work", "wait")), self.assertRaises(common.Refused):
                        self.look()
                self.look()
                self.assertIn("proved", self.box(n))

    def test_the_words_for_one_box_close_no_other(self):
        """Both hang on one question, which an agent closed with its own words."""
        for which in (0, 1):
            with self.subTest(which):
                ask = 7 + which
                self.asked(ask)
                both, theirs = [self.add(f"answer:{ask}", says=f"{ask} {x}") for x in "ab"], f"the blue one of {ask}, and make it big"
                self.say(theirs)
                self.asked(ask, answer="they want blue", closed=self.iso())
                self.good("words", both[which], theirs, "--answer", ask)
                with book.change() as have:  # its log is as long as the other's
                    book.note(next(x for x in have["boxes"] if x["n"] == both[1 - which]), "x", "proof")
                self.look()
                self.assertEqual(["proved" in self.box(n) for n in both], [which == 0, which == 1])

    def test_an_answer(self):
        self.asked(7)
        good, bad = self.add("answer:7"), self.add("answer:8") if self.asked(8) else self.add("answer:8")
        self.say("the blue one")
        self.asked(7, answer="the blue one", closed=self.iso())
        self.asked(8, answer="they are fine with all of it", closed=self.iso())
        self.look()
        self.assertIn("closed by your answer to question 7: \"the blue one\"", self.box(good)["proved"]["how"])
        self.assertNotIn("proved", self.box(bad), "an agent closed it with words that they never wrote")


class Told(Owed):
    def test_nobody_has_it(self):
        n = self.add("job")
        self.assertEqual(self.look(20), {}, "it was only just written down")
        self.assertIn(f"box {n}", self.look(12)["owed-nobody"])
        self.assertEqual([x["how"] for x in book.failed(self.box(n))], ["never"])
        self.look()
        self.assertEqual(len(book.failed(self.box(n))), 1)

    def test_who_lost_it_is_told_at_once(self):
        self.built()
        n = self.add("job", on="a")
        self.assertEqual(self.look(), {})
        self.drop()
        self.assertIn(f"box {n}", self.look()["owed-nobody"])
        self.assertEqual(stand.lost(self.box(n))["how"], "dropped")

    def test_a_chat_at_rest_gets_one_word_and_is_not_woken(self):
        self.add("job")
        for _ in range(3):
            self.look(40)
        self.assertEqual(len(self.sent()), 1)
        self.assertIn("owe`", self.sent()[0])
        self.assertFalse(self.load()["sessions"][0]["busy"], "it was not woken")
        self.add("job")
        self.look(40)
        self.assertEqual(len(self.sent()), 1, "the first word still lies there unread")
        self.world["sessions"][0]["idle_since"] = self.iso(1)
        self.save()
        self.look()
        self.assertEqual(len(self.sent()), 2, "it was at work since, and there is news")
        self.world["sessions"][0].update(busy=True)
        self.save()
        for minutes, words in ((5, 2), (60, 2), (60, 3)):
            self.look(minutes)
            self.assertEqual(len(self.sent()), words, "what still stands comes again after two hours")

    def test_in_a_long_turn_one_word_waits_and_not_one_for_each_news(self):
        self.add("job")
        self.world["sessions"][0].update(busy=True)
        self.save()
        self.look(40)
        self.assertEqual([m.get("later") for m in self.load()["messages"][CHIEF] if m["who"] == "code"], [True])
        for waits, words in ((True, 1), (False, 2)):
            self.load()["queued"] = {CHIEF: [{"by": "watch", "at": self.iso()}, *[{"by": "owed", "at": self.iso()}] * waits]}
            self.save()
            self.add("job")
            self.look(40)  # news, and long before what stands comes again
            self.assertEqual(len(self.sent()), words)

    def test_what_was_told_is_remembered_while_the_coding_tool_is_closed(self):
        self.add("job")
        self.say("box 9 done")
        self.look(40)
        self.away = "closed"
        self.look()
        self.away = None
        self.look()
        self.assertEqual(len(self.sent()), 1, "the first word still lies there unread")
        self.world["sessions"][0]["idle_since"] = self.iso(1)
        self.save()
        self.look()
        self.assertEqual(len(self.sent()), 1, "nothing is new, and the reply was told")

    def test_nothing_is_said_while_the_coding_tool_is_closed(self):
        self.add("job")
        self.away = "the server is away"
        self.look(40)
        self.assertEqual(self.sent(), [])

    def test_unsorted(self):
        self.add("word")
        first = self.say("please make the page blue")
        self.assertNotIn("owed-unsorted", self.look(28))
        self.assertIn(first, self.look(3)["owed-unsorted"])
        for name, do in (("a wish", lambda n: self.put("kit/kinds.json", {"since": self.iso(-9999), "kinds": {self.key(n): {"kind": "wish", "by": {}}}})),
                         ("a box", lambda n: self.good("add", "it is blue", "--from", n, "--proof", "word"))):
            with self.subTest(name):
                n = self.say(f"and another thing: {name}")
                self.assertIn(n, self.look(31)["owed-unsorted"])
                do(n)
                self.assertNotIn(n, self.look().get("owed-unsorted", ""))
        order = self.say("do this one at once")
        self.put("kit/kinds.json", {"since": self.iso(-9999), "kinds": {**self.record("kit/kinds.json")["kinds"], self.key(order): {"kind": "order", "by": {}}}})
        self.say("box 1 done")
        self.say("blue", question="Which colour?")
        self.assertEqual(self.look(40)["owed-unsorted"].rsplit(": ", 1)[1].split(", "), sorted([first, order], key=book.read()["late"].index), "an order with no box; not a reply to a box or to a question")
        self.assertIn(first, self.look(3 * 1440)["owed-unsorted"], "it does not go by its age")

    def key(self, number):
        from owed import hear
        return next(x["id"] for x in hear.typed(9) if hear.number(x) == number)

    def test_a_reply_that_names_no_open_box(self):
        self.add("word")
        mark = self.say("box 1 9 done")
        self.look()
        self.assertIn(f"message {mark} names box 9, and no open box has that number", self.sent()[0])
        self.world["sessions"][0].update(busy=True)
        self.save()
        self.look(150)
        self.assertEqual(len(self.sent()), 1, "once")

    def test_a_list_that_cannot_be_read(self):
        self.add("word")
        book.path().write_text("{", "utf-8")
        self.assertIn("owe restore", self.look().get("owed-broken", "nothing was told"))
        self.assertEqual(book.path().read_text("utf-8"), "{")
        self.assertEqual(self.good("restore"), "RESTORED 1 boxes")
        self.assertNotIn("owed-broken", self.look())

    def test_a_project_with_no_list(self):
        self.say("hello there")
        self.assertEqual((self.look(60), self.sent(), book.there(), book.folder().exists()), ({}, [], False, False))

    def test_the_page_is_made_anew(self):
        n = self.add("word", says="the page is \u00fcbersichtlich")
        self.look()
        page = book.folder() / "owed.md"
        before = page.read_text("utf-8")
        self.assertIn(f"- **{n}** [new] the page is \u00fcbersichtlich", before)
        page.unlink()
        self.look(0)
        self.assertEqual(page.read_text("utf-8"), before)

    def test_it_is_fast(self):
        """200 boxes with 200 lines each: the first look, one with nothing new, and one behind a new commit. Its own work and the programs it
        starts are counted, not the time on the clock: tests run behind all else, and a full machine made that ten times as long."""
        self.commit("the rules", self.rules(200, 0), cwd=self.main)
        self.lines(200)
        name = ".work/plan/rules.json"
        marks = proof.marks(proof.listed(name)["lines"])
        with book.change() as have:
            for i in range(200):
                common.write(self.top / f".work/plan/l{i}.json", common.read(self.top / name))
                box = book.new(have, f"thing {i}", ["3f2a9c1e"], [f"lines:.work/plan/l{i}.json"])
                box["marks"] = {f".work/plan/l{i}.json": marks}
                book.note(box, "x", "made")
        for what in ("the first look", "nothing new", "a new commit"):
            if what == "a new commit":
                self.commit("some new", self.rules(200, 9), cwd=self.main)
            began, real = (time.process_time(), time.perf_counter()), subprocess.Popen
            with mock.patch.object(subprocess, "Popen", side_effect=real) as started:
                self.look()
            took = time.process_time() - began[0]
            print(f"{what}: {took:.2f} s of work, {started.call_count} programs, {time.perf_counter() - began[1]:.2f} s", file=sys.stderr)
            self.assertLess(started.call_count, 10, f"{what}: one program for each box is too many")
            self.assertLess(took, 3, what)


class InTheWatch(Seen):
    def test_it_is_one_of_the_checks(self):
        with mock.patch.object(book, "there", lambda: True), mock.patch.object(book, "read", side_effect=common.Refused("half a file", "mend it")):
            with mock.patch.object(__import__("owed.look").look, "_tell", lambda *x: None):
                self.assertEqual(self.at(0), [], "the watch's own message would wake the chat")
                self.assertIn("owed-broken", self.page())
                self.assertIn("half a file", self.page()["owed-broken"]["what"])


__all__ = ["CHIEF", "NEW", "OLD"]
