"""The list as the owner reads it: its groups, how much of it a day shows, and when there is none."""
import common
from made import Owed
from owed import book, hear, page

ROWS = """| # | Batch | Status | Their yes |
|---|---|---|---|
| 1 | `row-one` A page | ready | 12-26: "yes" |
| 2 | `row-two` B page | ready | 12-26: "yes, for later" |
| 3 | `row-three` C page | held | 12-26: "yes" |
| 4 | `row-four` D page | ready | none |
| 5 | `row-five` E page | ready | |
| 6 | `row-six` F page | ready | 12-26: "yes" |
"""


class Page(Owed):
    def day(self):
        return self.good("--day")

    def test_the_whole_list(self):
        """Each group with its number, the text of all of them in one column."""
        self.built("a")
        self.asked(4)
        self.add("job", on="a", says="results wait until the coordinator is done")
        self.add("word", on="ask:4", says="two old branches: the command for them")
        self.add("job", says="a page of what you know, " + "with a long name " * 9)
        self.wait(60 * 50)
        self.add("word", says="just now")
        self.look()
        text = self.good()
        self.assertIn("WHAT YOU ARE OWED     1 nobody has \u00b7 0 not sure \u00b7 1 wait for you \u00b7 1 at work    = 3", text)
        rows = text.splitlines()
        for want in ("  1 [open 2 days]   results wait until", "  2 [open 2 days]   two old branches", "how: it never had anybody", "plan: being worked out", "cause: not found yet", "question 4: question number 4?"):
            self.assertIn(want, text)
        items = [x for x in rows if x.startswith(" ")]
        self.assertTrue(all(len(x) <= page.WIDE for x in items), items)
        self.assertTrue(all(x[page.INDENT - 1] == " " and x[page.INDENT] != " " for x in items), items)
        self.assertIn("JUST WRITTEN DOWN", text)
        self.assertLess(text.index("NOBODY HAS IT"), text.index("WAITS FOR YOU"))

    def test_a_list_that_is_pasted_back_is_no_reply(self):
        """Wherever a line breaks: nothing that is printed reads like the owner's own `box 4 done`."""
        self.built("a")
        self.handed("a")
        self.merge("a")
        for k in range(4, 60):
            self.add("job", says=f"thing {k} " + "x" * k + " box 1 done drop box 2", on="a", more=("--seen", ("on the page " + "abcdefg " * 9)[:k].strip()))
        text = self.good()
        self.assertEqual(hear.orders(text), [])
        self.assertIn("Write: box 1 done", " ".join(text.split()))
        self.look()
        self.assertEqual(hear.orders((book.folder() / "owed.md").read_text("utf-8")), [])

    def test_rows_that_have_their_yes_are_counted(self):
        common.write(self.top / "docs/BACKLOG.md", ROWS)
        n = self.add("job", on="row-six")
        text = self.good()
        self.assertIn("In the plan, with their turn: 2 \u00b7 approved for later: 1 \u00b7 you have it since yesterday: 0", text)
        self.assertNotIn(f"  {n} [", text)
        self.assertIn(f"**{n}**", page.whole(self.world_(), book.read()))

    def test_you_have_it(self):
        n = self.add("word")
        self.say(f"box {n} done")
        self.look()
        text = self.good()
        self.assertIn(f"[you have it since {page.stand.day(self.iso())}]", text)
        self.assertIn(f"closed by your words: \"box {n} done\"", text)
        self.assertIn("you have it since yesterday: 1", text)
        self.wait(25 * 60)
        self.assertNotIn("closed by your words", self.good())

    def test_three_days_then_one_line(self):
        self.asked(4)
        self.add("job", says="nobody took this")
        self.add("word", on="ask:4", says="they left this open")
        for day in range(1, 13):
            self.wait(1440)
            self.look()
            text = self.day()
            with self.subTest(day=day):
                self.assertIn("nobody took this", text)
                self.assertEqual("they left this open" in text, day <= 3 or day == 10, text)
                self.assertEqual("1 older one you left open" in text, not (day <= 3 or day == 10), text)
        self.assertIn("they left this open", self.good(), "the whole list has all of it")
        self.good("to", 2, "ask:4", "--plan", "something new about it")
        self.assertIn("they left this open", self.day())

    def test_five_a_group(self):
        for i in range(7):
            self.add("job", says=f"thing number {i}")
        self.wait(60)
        self.look()
        self.assertIn("and 2 more", self.day())
        self.assertNotIn("thing number 5", self.day())
        self.assertIn("thing number 6", self.good())

    def test_the_list_of_the_day_is_due_once_after_noon(self):
        self.add("job")
        self.wait(60)
        self.assertNotIn("owed-day", self.look())
        self.wait(180)
        self.assertIn("owed-day", self.look())
        self.good()
        self.assertIn("owed-day", self.look(), "the whole list is not the one of the day")
        self.day()
        self.assertNotIn("owed-day", self.look())
        self.assertIn("owed-day", self.look(1440))

    def test_nothing_new_and_nothing_stuck_is_no_list(self):
        self.built("a")
        self.add("job", on="a")
        self.wait(300)
        self.assertIn("owed-day", self.look(), "it is new today")
        self.assertNotIn("owed-day", self.look(2 * 1440))

    def test_no_list_at_all(self):
        self.assertIn("There is no list here yet", self.good())
        self.assertFalse(book.path().exists())

    def test_the_numbers_of_the_first_days(self):
        n = self.add("job")
        self.built("a")
        self.look(40)
        self.good("to", n, "a")
        self.look()
        self.look(1440)
        text = self.good("--log")
        self.assertRegex(text, r"looks on \d{4}-\d\d-\d\d: 2, ")
        self.assertRegex(text, rf"box {n}, .*it never had anybody; ended .*: handed to a")
        self.assertIn("words sent to the coordinator: 1", text)
