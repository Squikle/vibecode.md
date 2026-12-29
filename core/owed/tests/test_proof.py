"""The proofs: a list of wordings against a commit, the reviewer's line, the owner's answer."""
from pathlib import Path
from unittest import mock

import common
from made import NEW, OLD, Owed
from owed import proof


class Lines(Owed):
    def setUp(self):
        super().setUp()
        self.commit("rules", {**self.rules(5, 0), "docs/a.md": "the first page has \u201ccurly\u201d words\n  over two lines \u2014 so\n"}, cwd=self.main)
        self.texts = proof.Texts()

    def filed(self, lines, start=None, had=()):
        common.write(self.top / ".work/x.json", {"from": start or common.git("rev-parse", "main"), "lines": lines})
        return proof.filed(proof.Texts(), ".work/x.json", lambda of: common.git("rev-parse", "main"), had)

    def count(self, text, lines):
        head = self.commit("next", {"rules.md": text}, cwd=self.main)
        return self.texts.count(None, head, lines)

    def test_every_fault_of_a_list_is_named_at_once(self):
        with self.assertRaises(common.Refused) as no:
            self.filed([{"file": "rules.md", "old": "too short"}, {"file": "../x.md", "old": OLD[0]}, {"file": "rules.md"}, {"file": "rules.md", "new": "something with ... left out"},
                        {"file": ".vibecode/docs/x.md", "new": NEW[0]}])
        for word in ("line 1: old is under", "line 2 names no file", "line 3 has neither", "line 4: new has words left out", "two repositories"):
            self.assertIn(word, str(no.exception))
        for name, lines, start, word in (("a slip in the old words", [{"file": "rules.md", "old": OLD[0].replace("old", "odl")}, {"file": "no.md", "old": OLD[1]}], None, "line 2: no.md had no"),
                                         ("a commit nobody knows", [{"file": "rules.md", "old": OLD[0]}], "0" * 40, "no commit of main"),
                                         ("no commit at all", [{"file": "rules.md", "old": OLD[0]}], "--all", "no commit of main")):
            with self.subTest(name), self.assertRaises(common.Refused) as no:
                self.filed(lines, start)
            self.assertIn(word, str(no.exception))

    def test_a_list_on_another_computer_is_refused_before_anybody_asks_that_one(self):
        for name in ("\\\\host\\share\\a.json", "//host/share/a.json", "\\/host/a.json"):
            with self.subTest(name), mock.patch.object(Path, "resolve", autospec=True, side_effect=lambda x, *_: x) as looked:
                with self.assertRaises(common.Refused) as no:
                    proof.listed(name)
                self.assertIn("lies outside", str(no.exception))
                self.assertEqual([x.args[0] for x in looked.call_args_list if "host" in str(x.args[0])], [])

    def test_a_wording_gone_since_the_list_was_written_is_a_proof(self):
        start = common.git("rev-parse", "main")
        self.commit("newer", self.rules(5, 5), cwd=self.main)
        self.assertEqual(len(self.filed([{"file": "rules.md", "old": OLD[0], "new": NEW[0]}], start)), 1)

    def test_blanks_quotes_and_dashes_do_not_count(self):
        self.assertEqual(len(self.filed([{"file": "docs/a.md", "old": "has \"curly\" words over two   lines - so"}, {"file": "docs/", "old": "the first page has"}])), 2)

    def test_what_still_stands(self):
        rows = [{"file": "rules.md", "old": "ask the owner first", "new": "ask the owner first and wait"}]
        for name, text, want in (("the new one holds the old words", "ask the owner first and wait", (0, 0)), ("both stand", "ask the owner first and wait. Else ask the owner first", (1, 0)),
                                 ("only the old", "ask the owner first", (1, 1)), ("neither", "nothing of it here", (0, 1)), ("an empty file", "", (0, 1))):
            with self.subTest(name):
                got = self.count(text, rows)
                self.assertEqual((got.old, got.new, got.olds, got.news), (*want, 1, 1))
        inside = [{"file": "rules.md", "old": "never ask the owner first", "new": "ask the owner first"}]
        self.assertEqual(self.count("never ask the owner first", inside).old, 1, "the new words are a piece of the old ones, which still stand")
        self.assertEqual(self.count("x", [{"file": "gone.md", "old": OLD[0]}])[:2], (0, 1))

    def test_says_how_many(self):
        self.commit("half", self.rules(5, 2), cwd=self.main)
        rows = [{"file": "rules.md", "old": OLD[i], "new": NEW[i]} for i in range(5)]
        self.assertIn("3 of 5 old lines are still there: rules.md: \"" + OLD[2], proof.says(self.texts.count(None, common.git("rev-parse", "main"), rows)))

    def test_a_file_that_moved(self):
        rows = [{"file": "rules.md", "old": OLD[0], "new": NEW[0]}]
        start = common.git("rev-parse", "main")
        had, moved = self.filed(rows), [{**rows[0], "file": "new/rules.md"}]
        with self.assertRaises(common.Refused) as no:  # the old file is still there: a wrong path would tick the box
            self.filed(moved, start, had)
        self.assertIn("is still there", str(no.exception))
        self.commit("moved", {"rules.md": None, "new/rules.md": self.rules(5, 5)["rules.md"]}, cwd=self.main)
        now = self.filed(moved, start, had)
        self.assertEqual((proof.lost(had, now), now[0][1]), (0, "new/rules.md"))
        self.assertEqual(proof.lost(had, self.filed([{"file": "rules.md", "old": OLD[1]}], start)), 1)

    def test_the_same_wording_in_two_files(self):
        rows = [{"file": f, "old": OLD[0], "new": NEW[0]} for f in ("rules.md", "two.md")]
        self.commit("a second file", {"two.md": self.rules(5, 0)["rules.md"]}, cwd=self.main)
        start = common.git("rev-parse", "main")
        had, more = self.filed(rows), {"file": "rules.md", "old": OLD[1]}
        now = self.filed([*rows, more], start, had)
        self.assertEqual((proof.lost(had, now), len(now)), (0, 3))
        with self.assertRaises(common.Refused) as no:  # one of the two moved to a third file, and its old file is still there
            self.filed([rows[0], {**rows[1], "file": "three.md"}], start, had)
        self.assertIn("two.md is still there", str(no.exception))

    def test_one_moved_and_one_stayed(self):
        """In both orders: the line that stayed does not take the place of the one that moved."""
        rows = [{"file": f, "old": OLD[0], "new": NEW[0]} for f in ("rules.md", "two.md")]
        self.commit("a second file", {"two.md": self.rules(5, 0)["rules.md"]}, cwd=self.main)
        start = common.git("rev-parse", "main")
        had, now = self.filed(rows), [rows[0], {**rows[1], "file": "new/two.md"}]
        self.commit("one moved", {"two.md": None, "new/two.md": self.rules(5, 5)["rules.md"]}, cwd=self.main)
        for some in (now, now[::-1]):
            with self.subTest(some[0]["file"]):
                self.assertEqual({x[1] for x in self.filed(some, start, had)}, {"rules.md", "new/two.md"})


class Words(Owed):
    def test_the_line_for_a_box(self):
        for text, want in (("- box 7: done, on the first page", "on the first page"), ("* **Box 7**: Done, there", "there"), ("- box 7: done, <where>", ""), ("- box 7: done, <where", ""),
                           ("> - box 7: done, on the first page", ""), ("- box 17: done, there", ""), ("box 7: done, there", ""), ("- box 7: done,", ""), ("", ""),
                           ("text\n  - box 7: done, \u00fcber dem Titel\nmore", "\u00fcber dem Titel")):
            with self.subTest(text):
                self.assertEqual(proof.line(7, text), want)

    def test_an_answer_is_what_they_wrote_while_it_was_open(self):
        self.asked(3)
        self.wait(1)
        self.say("Well, a few things first.\nblue\nAnd thank you for the rest of it")
        ask, box = {"n": 3, "done": True, "at": self.iso(-2), "closed_at": self.iso()}, {"log": []}
        typed = lambda since: common.engine().owner_texts(9, kit=True)
        self.wait(5)
        self.say("green")
        for name, answer, want in (("a line among others", "blue", "blue"), ("an agent wrote it", "red please, at once", None), ("typed after the question was closed", "green", None), ("nothing", "", None)):
            with self.subTest(name):
                self.assertEqual((proof.answered(box, {**ask, "answer": answer}, typed) or {}).get("text"), want)
        self.assertIsNone(proof.answered(box, {**ask, "answer": "blue", "done": False}, typed))
