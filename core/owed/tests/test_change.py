"""The commands of the coordinator: what they refuse, and that none of them ticks a box."""
import os
from unittest import mock

import common
from made import CHIEF, Owed
from owed import book, stand

KEY = "ghp_" + "a1B2" * 9


class Base(Owed):
    def setUp(self):
        super().setUp()
        self.commit("the rules", self.rules(6, 0), cwd=self.main)

    def plan(self, *names):
        common.write(self.top / "docs/BACKLOG.md", "| # | Batch | Status |\n|---|---|---|\n" + "".join(f"| {i} | `{x}` A page | ready |\n" for i, x in enumerate(names, 1)))


class Add(Base):
    def test_only_the_coordinators_own_chat(self):
        n = self.add("word")
        self.world["sessions"] += [self.chat("ses_kitb", "builder", ours=True), self.chat("ses_child", "coordinator", parent="ses_coordinator")]
        self.save()
        for sid in ("ses_kitb", "ses_child", "ses_nobody", ""):
            with self.subTest(sid), mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": sid}):
                self.no("only the coordinator", "drop", n, "--words", "a thing")
                self.no("only the coordinator", "add", "x", "--from", "3f2a9c1e", "--proof", "word")
                self.assertIn("a thing they said yes to", self.good())

    def test_what_is_no_box(self):
        number = self.say("yes, all of it")
        for word, argv in (("no message of the owner", ("a", "--from", "00000000", "--proof", "word")), ("no message that it comes from", ("a", "--proof", "word")),
                           ("nothing says what proves it", ("a", "--from", number)), ("is no proof", ("a", "--from", number, "--proof", "done")), ("is no proof", ("a", "--from", number, "--proof", "answer:x")),
                           ("no statement", (" ", "--from", number, "--proof", "word")), ("no question has the number", ("a", "--from", number, "--proof", "answer:9")),
                           ("no job and no row", ("a", "--from", number, "--proof", "word", "--on", "nothing")), ("no open question 9", ("a", "--from", number, "--proof", "word", "--on", "ask:9")),
                           ("unrecognized", ("a", "--from", number, "--proof", "word", "--done")), ("outside", ("a", "--from", number, "--proof", "lines:../../x.json"))):
            with self.subTest(argv):
                self.no(word, "add", *argv)

    def test_an_answer_alone_proves_no_work(self):
        self.asked(3)
        self.plan("row-one")
        number = self.say("yes, all of it")
        self.no("does not prove that it was done", "add", "a", "--from", number, "--proof", "answer:3", "--on", "row-one")
        self.good("add", "a", "--from", number, "--proof", "answer:3", "word", "--on", "row-one")
        self.good("add", "b", "--from", number, "--proof", "answer:3", "--on", "ask:3")

    def test_the_boxes_of_the_same_message_are_shown(self):
        number = self.say("all four")
        self.good("add", "the first", "--from", number, "--proof", "word")
        self.assertIn("of the same message: box 1: the first", self.good("add", "the second", "--from", number, "--proof", "word"))
        self.no("says just that", "add", "the  first", "--from", number, "--proof", "word")

    def test_a_promise_needs_no_message(self):
        self.good("add", "a page of what you know", "--promised", "--proof", "word")
        self.assertIn("(promised to you)", self.good())

    def test_a_key_is_masked_everywhere(self):
        number = self.say(f"use {KEY} for it")
        self.good("add", f"it runs with {KEY}", "--from", number, "--proof", "word")
        self.look()
        for file in [book.path(), *(x for x in book.folder().rglob("*") if x.is_file())]:
            self.assertNotIn(KEY, file.read_text("utf-8"), file)
        self.assertNotIn(KEY, self.good())

    def test_a_job_that_is_handed_in_or_merged_already(self):
        self.commit("more rules", {"more.md": self.rules(6, 0)["rules.md"]}, cwd=self.main)
        proof, more = self.lines(6), self.lines(6, "more", "more.md")
        self.built("a", self.rules(6, 6))
        self.built("b", {"more.md": self.rules(6, 2)["rules.md"]})
        self.start("c")
        self.start("d")
        self.drop("d")
        lines, others, plain = self.add(proof), self.add(more), self.add("job")
        self.handed("a"), self.handed("b")
        for merged in (False, True):
            if merged:
                self.merge("a")
                self.merge("b")
            with self.subTest(merged=merged):
                word = "merged" if merged else "handed in"
                self.no(f"b is {word} without it: 4 of 6 old lines", "to", others, "b")
                self.no("4 of 6", "to", others, "b", "--seen", "on its page")
                self.no("nothing says where one sees this", "to", plain, "a")
                self.no("d is not open either", "to", plain, "a", "--or", "d")
                self.no("was dropped", "to", plain, "d")
                self.good("to", lines, "a")
                self.good("to", plain, "a", "--seen", "on the first page")
                self.assertEqual(self.group(plain), stand.SURE if merged else stand.WORK, "a claim closes nothing")
                self.assertEqual(self.box(plain)["claim"]["where"], "on the first page")
                self.assertEqual("said on" in stand.stand(self.world_(), self.box(plain)).why, merged)
                self.good("to", plain, "a", "--or", "c")
                self.good("to", plain, "c")

    def test_where_one_sees_it_is_kept_or_refused(self):
        self.built("a")
        n, lines = self.add("job", on="a"), self.add(self.lines(6))
        self.no("not handed in yet", "to", n, "a", "--seen", "on the first page")
        self.handed("a")
        self.good("to", n, "a", "--seen", "on the first page")
        self.assertEqual(self.box(n)["claim"]["where"], "on the first page")
        self.no("without it", "to", lines, "a", "--seen", "on the first page")

    def test_a_claim_ends_with_its_job(self):
        """Else the owner is sent to the place of a job that has it no more."""
        self.built("a")
        self.built("c")
        n = self.add("job", on="a")
        self.handed("a")
        self.good("to", n, "a", "--seen", "on the page of a")
        self.good("to", n, "c")
        self.handed("c")
        self.merge("c")
        self.assertNotIn("on the page of a", " ".join(self.good().split()))
        self.good("to", n, "c", "--seen", "on the page of c")
        self.assertIn("on the page of c", " ".join(self.good().split()))
        self.assertEqual([(x["where"], x["chat"]) for x in self.box(n)["log"] if x["what"] == "claim"], [("on the page of a", CHIEF), ("on the page of c", CHIEF)], "who said what stays")


class Load(Base):
    def file(self, *boxes):
        common.write(self.work / "first.json", list(boxes))
        return self.work / "first.json"

    def test_all_or_none_and_every_fault_is_named(self):
        number, proof = self.say("yes, all"), self.lines(6)
        good = {"says": "a", "from": [number], "proof": ["word"], "plan": "tomorrow", "price": "$2"}
        code, text = self.owe("load", self.file(good, {"says": "b", "from": ["00000000"], "proof": ["word"]}, {**good, "proved": True}, {**good, "says": 7}, {**good, "says": "c", "proof": ["lines:no.json"]}))
        self.assertNotEqual(code, 0)
        for word in ("entry 2: no message", "entry 3: it has proved", "entry 4:", "entry 5: no list of lines"):
            self.assertIn(word, text)
        self.assertFalse(book.path().exists())
        self.assertIn("LOADED 2 boxes, 1 to 2", self.good("load", self.file(good, {**good, "says": "b", "proof": [proof]})))

    def test_one_that_was_lost_before_there_was_a_list(self):
        self.plan("row-one")
        self.built("a", self.rules(6, 1))
        self.handed()
        number = self.say("yes, all")
        self.good("load", self.file({"says": "a", "from": [number], "proof": [self.lines(6)], "had": "a"}))
        self.wait(90)
        self.look()
        self.assertEqual([x["how"] for x in book.failed(self.box(1))], ["handed"])
        self.no("had somebody and lost them", "to", 1, "row-one")


class Lost(Base):
    """What had somebody and lost them comes to the owner once, and nothing goes on before their answer."""

    def setUp(self):
        super().setUp()
        self.plan("row-one", "row-two")
        for name in "ab":
            self.start(name)
        self.n = self.add("job", on="a")
        self.drop("a")
        self.look()

    def ask(self, n, **more):
        self.asked(n, **more)
        return ("to", self.n, f"ask:{n}", "--plan", "one more job", "--price", "$3")

    def test_one_question_then_their_answer(self):
        for name in ("row-one", "b"):
            self.no("had somebody and lost them (the job that had it was dropped)", "to", self.n, name)
        self.no("no plan or no price", *self.ask(1)[:3])
        self.asked(2, pick="yes")
        self.no("goes on by itself", "to", self.n, "ask:2", "--plan", "x", "--price", "y")
        self.asked(3, at=self.iso(-600))
        self.no("older than the loss", "to", self.n, "ask:3", "--plan", "x", "--price", "y")
        self.good(*self.ask(1))
        self.assertEqual(self.group(self.n), stand.YOU)
        self.no("still open", *self.ask(4))
        self.look(600)
        self.assertEqual(self.group(self.n), stand.YOU)
        self.no("no answer of the owner", "to", self.n, "b")
        self.asked(1, answer="they are fine with it", closed=self.iso())
        self.no("no answer of the owner", "to", self.n, "b")
        self.say("bring it back please")
        self.good("words", self.n, "bring it back please", "--answer", 1)
        self.look()
        self.assertNotIn("proved", self.box(self.n), "their answer to a question says of nothing that it is done")
        self.good("to", self.n, "b")
        self.assertEqual(self.group(self.n), stand.WORK)
        self.drop("b")
        self.look()
        self.assertEqual(len(book.failed(self.box(self.n))), 2)
        self.no("no answer of the owner", "to", self.n, "row-one")
        self.good(*self.ask(5))

    def test_every_way_to_a_question_is_checked(self):
        """The one behind `--or`, and the one in a file for `load`."""
        self.asked(5, pick="yes")
        self.no("goes on by itself", "to", self.n, "ask:99", "--or", "ask:5", "--plan", "x", "--price", "y")
        self.asked(6)
        self.no("no plan or no price", "to", self.n, "ask:99", "--or", "ask:6")
        good = {"says": "x", "from": [self.say("yes, all of it")], "proof": ["word"], "had": "a", "on": "ask:6", "plan": "one more job", "price": "$3"}
        for word, change in (("goes on by itself", {"on": "ask:5"}), ("goes on by itself", {"on": "ask:99", "or": "ask:5"}), ("no plan or no price", {"price": ""}), ("so the owner is asked first", {"on": "b"})):
            with self.subTest(change):
                common.write(self.work / "first.json", [{**good, **change}])
                self.no(word, "load", self.work / "first.json")
        common.write(self.work / "first.json", [good])
        self.good("load", self.work / "first.json")
        self.good("to", self.n, "ask:99", "--or", "ask:6", "--plan", "x", "--price", "y")

    def test_answered_and_taken_up_by_nobody(self):
        self.good(*self.ask(1))
        self.look(60)
        self.say("yes, do that")
        self.asked(1, answer="yes, do that", closed=self.iso())
        self.assertNotIn("owed-nobody", self.look(1))
        self.assertIn(f"box {self.n}", self.look(32)["owed-nobody"])
        self.good("to", self.n, "row-one")
        self.assertEqual(self.group(self.n), stand.PLAN)

    def test_a_loss_that_no_look_has_seen_yet(self):
        n = self.add("job", on="b")
        self.drop("b")
        self.no("had somebody and lost them", "to", n, "row-one")

    def test_a_list_that_cannot_be_told_ends_no_loss(self):
        proof = self.lines(6)
        self.built("c", self.rules(6, 1))
        n = self.add(proof, on="c")
        self.handed("c")
        self.look()
        self.no("had somebody and lost them", "to", n, "row-one")
        self.lines(5)
        self.look()
        self.assertEqual(self.group(n), stand.SURE)
        self.no("had somebody and lost them", "to", n, "row-one")

    def test_what_lets_it_happen(self):
        self.assertIn("cause: not found yet", self.good())
        self.no("no row", "cause", self.n, "nothing")
        self.good("cause", self.n, "row-two")
        self.assertIn("cause: \"", self.good())


class Prove(Base):
    def test_more_is_free_and_less_needs_their_words(self):
        proof, again = self.lines(6), "you may leave two of them out"
        n = self.add(proof, "word")
        self.good("proof", n, "job")
        self.no("stays theirs", "proof", n, "--off", "word", "--words", "yes, do it")
        self.no("job comes off", "proof", n, "--off", "job")
        self.lines(4)
        self.no("2 wordings are gone", "proof", n, proof)
        self.no("the owner wrote no", "proof", n, proof, "--words", again)
        self.say(again)
        self.good("proof", n, proof, "--words", again)
        self.assertEqual(len(self.box(n)["marks"][proof[6:]]), 4)
        self.assertIn(f"what proves it changed on {stand.day(self.iso())}, by your words \"{again}\"", " ".join(self.good().split()))
        self.no("no proof job", "proof", self.add("word"), "--off", "job")
        self.lines(6)
        self.good("proof", n, proof)

    def test_the_last_one_stays(self):
        n = self.add("job")
        self.say("no need to prove it")
        self.no("nothing would prove", "proof", n, "--off", "job", "--words", "no need to prove it")


class Words(Base):
    def test_their_own_words_for_it(self):
        self.say("the page is great now, before there was a box")
        n = self.add("word")
        self.no("the owner wrote no", "words", n, "the page is great now, before there was a box")
        self.no("the owner wrote no", "words", n, "nobody ever typed this sentence")
        self.say("yes")
        self.no("answered something else", "words", n, "yes")
        self.say("the page is great now")
        self.good("words", n, "the page is great now")
        self.look()
        self.assertEqual(self.box(n)["proved"]["how"], "closed by your words: \"the page is great now\"")
        self.no("is closed since", "words", n, "the page is great now")

    def test_drop(self):
        self.say("forget about that one page")
        n = self.add("word")
        self.no("by the owner's words alone", "drop", n)
        self.no("the owner wrote no", "drop", n, "--words", "forget about that one page")
        self.say("forget about that one page")
        self.good("drop", n, "--words", "forget about that one page")
        self.assertIn("by your words: \"forget about that one page\"", self.good())
        other = self.add("word")
        self.say("**That** page is almost ready.", who="agent")
        self.say("'That page is almost ready' forget it")
        self.good("drop", other, "--words", "'That page is almost ready' forget it")
        self.assertRegex(self.box(other)["dropped"]["words"], r"^\[the agent coordinator wrote, [\d :-]+: 'That page is almost ready'\] forget it$")
        self.assertEqual((self.box(n)["log"][-1]["what"], self.box(n)["log"][-1]["chat"]), ("dropped", CHIEF), "each change is kept with its chat")
        self.no("no box has the number 9", "drop", 9, "--words", "x")

    def test_no_command_and_no_option_ticks(self):
        n = self.add("word")
        for argv in (("done", n), ("tick", n), ("--done", n), ("to", n, "done"), ("proof", n, "--proved")):
            with self.subTest(argv):
                self.assertNotEqual(self.owe(*argv)[0], 0)
        self.assertNotIn("proved", self.box(n))
