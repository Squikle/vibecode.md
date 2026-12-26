"""Records in, notes out: facts and their order, no wording. Then the folder over several runs."""
import re
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import busy_day as day  # noqa: E402
from view import facts, files, now, session_note  # noqa: E402

NONE = {"ready": None, "result": None, "conflict": None, "reviews": []}
FREE = {"in": 0, "cached": 0, "out": 0, "steps": 0}


def words(clock, text, who="agent", role="builder"):
    return role, {"at": day.at(clock), "who": who, "text": text}


def note(b, brief="", report="", asks=(), said=(), spent=FREE, given=None, **records):
    b = {"batch": {"at": day.at("13:00")}, **b}
    return session_note.batch_text(b, facts.collect(**day.facts(**{"batches": [b], **(given or {})})), brief, report, {**NONE, **records}, asks, said, spent)


def part(text, name):
    found = re.search(rf"^## {name}\n(.*?)(?=^\n|\Z)", text, re.M | re.S)
    return found[1].splitlines() if found else []


class Text(unittest.TestCase):
    def test_the_first_line_says_where_it_stands(self):
        after = {"merge": "m1", "at": day.at("13:30"), "after_error": None, "unreviewed": None}
        cases = [("building", {}, [now.MOVING["building"][1:], "since 21 Dec 13:30", "life 21 Dec 14:18"]), ("queued", {}, []),
                 ("stopped", {"stop": {"why": "2 red gates", "at": day.at("13:30")}}, [now.STOPS["2 red gates"], "The coordinator decides"]),
                 ("stopped", {"stop": {"why": "the owner stopped its reviewer", "at": day.at("13:30")}}, [now.STOPS[now.OWNERS] + "."]),
                 ("merged", {"merged": after}, ["21 Dec 13:30"]), ("merged", {"merged": {**after, "after_error": "the vault is locked"}}, ["21 Dec 13:30", "the vault is locked"]),
                 ("closed", {"closed": {"as": "dropped", "why": "not needed", "at": day.at("13:30", 19)}}, ["19 Dec 13:30", "not needed"]),
                 ("closed", {"closed": {}, "batch": None}, ["21 Dec 13:30"]), ("stopped", {"batch": None}, ["Stuck"])]   # damaged records
        lines = [note(day.batch("job", "The job", state, "13:30", **more)).splitlines()[0] for state, more, _ in cases]
        self.assertEqual(len(set(lines)), len(cases))
        for line, (state, _, says) in zip(lines, cases):
            for fact in says:
                with self.subTest(state, fact=fact):
                    self.assertIn(fact, line)

    def test_a_finished_job_waits_for_whom_the_page_names(self):
        for ship, says in (("request", f"`git push origin {day.HEAD[:12]}:refs/heads/job`, then a merge request"), ("hand", "until the coordinator merges it")):
            with self.subTest(ship):
                b, given = day.batch("job", "The job", "mergeable", "13:30"), {"tick": {"mode": {"merge": "off"}}, "main": day.MAIN, "settings": {**day.SETTINGS, "ship": ship}}
                line = note(b, given=given).splitlines()[0].strip("*.")
                self.assertIn(says, line)
                self.assertIn(line[1:], now.page(facts.collect(**day.facts(batches=[b], **given))))

    def test_what_a_note_says_stays_true_when_nobody_writes_it_anew(self):
        ended = {"busy": False, "last": "09:00", "idle": "09:00"}
        for state, sessions in (("building", [day.session("job")]), ("building", [day.session("job", last="09:00")]), ("building", [day.session("job", **ended)]),
                                ("building", OSError("away")), ("building", []), ("red", [day.session("job", failed="x", **ended)]), ("queued", []), ("mergeable", [])):
            with self.subTest(state, sessions=sessions):
                line = note(day.batch("job", "The job", state, "08:30"), given={"sessions": sessions, "queue": {}}).splitlines()[0]
                self.assertNotRegex(line, r"\b(ago|minutes)\b|\bmin\b|(?<!Dec )\d\d:\d\d")

    def test_the_story_comes_from_the_records_in_order(self):
        merged = {"merge": "m1", "at": day.at("15:00"), "after_error": None, "unreviewed": "no reviewer today"}
        reviews = [{"at": day.at("14:00"), "verdict": "changes"}, {"at": day.at("14:40"), "verdict": "ready"}]
        green = {"verdict": "GREEN", "at": facts.stamp(day.at("14:35")).timestamp()}
        text = note(day.batch("job", "The job", "merged", "15:00", merged=merged), ready={"at": day.at("14:20"), "round": 2}, result=green,
                    conflict={"at": day.at("14:10")}, reviews=reviews)
        rows = part(text, "What happened")
        self.assertEqual([r[2:14] for r in rows], [f"21 Dec {clock}" for clock in ("13:00", "14:00", "14:10", "14:20", "14:35", "14:40", "15:00")])
        for row, fact in ((1, "review"), (3, "2"), (4, "tests"), (5, "review"), (6, "review")):
            self.assertIn(fact, rows[row])
        self.assertNotEqual(rows[1][15:], rows[5][15:])

    def test_what_the_session_leaves_behind(self):
        report = "## What changed\n- `web/undo.ts`: **undo**\n  for cards\n- b\n\n## Try\nPress `Ctrl+Z`\n"
        asks = [{"n": 1, "ask": "7 or 30?", "pick": "30", "answer": None, "done": False}, {"n": 2, "ask": "Red?", "pick": "no", "answer": "blue", "done": True},
                {"n": 3, "ask": "Big?", "pick": "yes", "answer": None, "done": True}]
        said = [words("14:00", f"Step {i}") for i in range(4)] + [words("14:09", "no, blue", "owner"), words("14:08", "Fine.", role="reviewer"),
                                                                  words("14:10", "Batch job is red", "code"), words("14:11", " ")]
        text = note(day.batch("job", "The job", "building", "13:30"), "# Undo\n\nMake undo work.\nMore.", report, asks, said,
                    {"in": 20_000, "cached": 1_180_000, "out": 900, "steps": 1})
        self.assertIn("**The job:** Make undo work.\n", text)
        self.assertEqual(part(text, "What was done"), ["- `web/undo.ts`: undo for cards", "- b"])
        self.assertIn("**Try it, once it is merged:** Press `Ctrl+Z`\n", text)
        for state, more, says in (("merged", {"merged": {"at": day.at("14:12"), "after_error": None, "unreviewed": None}}, "**Try it:** Press `Ctrl+Z`\n"), ("closed", {}, None)):
            with self.subTest(state):
                later = note(day.batch("job", "The job", state, "13:30", **more), report=report)
                self.assertTrue(says in later if says else "Try it" not in later, later)
        for row, says in zip(part(text, "Questions"), (["1", "7 or 30?", "30"], ["Red?", "blue"], ["Big?", "yes"]), strict=True):
            for fact in says:
                self.assertIn(fact, row)
        self.assertEqual([re.sub(r", .*:\*\*", ":", x) for x in part(text, "Last words")],
                         ["- **Builder: Step 1", "- **Builder: Step 2", "- **Builder: Step 3", "- **Reviewer: Fine.", "- **You: no, blue"])
        self.assertEqual(re.findall(r"1\.2M|900|\b1 request\b", text.splitlines()[-1]), ["1.2M", "1.2M", "900", "1 request"])

    def test_a_drawing_stays_a_drawing(self):
        rows = "```\nold: A --> B\n\n- new: A --> *C* --> B\n```"
        seen = rows.split("\n")
        for block, says in ((rows, seen), (rows.replace("```\nold", "```text\nold"), seen), ("  " + rows.replace("\n", "\n  "), seen),
                            ("```js\na()\n\nb()\n```", None), ("```\n" + "x\n" * 16 + "```", None),
                            ("```\n" + "x\n" * 15 + "```", ["```", *"x" * 15, "```"]), *[(f"```\na\n{row}\nb\n```", None) for row in ("````", "\t```", "a\r```")],
                            ("```\n" + "x" * 101 + "\n```", None),
                            ("```\n<!-- kit job 0 -->\n```", None), ("```\nno end", None)):
            with self.subTest(block):
                text = note(day.batch("job", "The job", "building", "13:30"), report=f"## What changed\n- By C now:\n{block}\n\n## Try\nPress `S`\n")
                got = text.partition("## What was done\n")[2].partition("\n\n**Try it")[0].split("\n")
                self.assertEqual(got, ["- By C now:", *says] if says else ["- By C now: (code)"])
        with self.subTest("a key in it"):
            key = "ghp_" + "Zebr1aQuokka" * 3
            text = note(day.batch("job", "The job", "building", "13:30"), report=f"## What changed\n- By C now:\n```\nold: A --> B\nC: {key}\nD\n```\n")
            self.assertNotIn(key, text)
            self.assertRegex(text, r"(?m)^```\nold: A --> B\nC: .*\nD\n```$")
        two = f"## What changed\n- a\n```js\nx\n```\n- b\n{rows}\n- c\n\n## Try\nPress `S`\n"
        text = note(day.batch("job", "The job", "building", "13:30"), report=two)
        self.assertIn("\n".join(["- a (code)", "- b", rows, "- c"]), text)
        for mark in ("- ", "2. ", "  * "):                                  # a block that starts in a point
            report = f"## What changed\n- a\n{mark}```js\nx\n  ```\n- middle\n\n{rows}\n"
            with self.subTest(mark):
                self.assertIn("\n".join(["- middle", rows]), note(day.batch("job", "The job", "building", "13:30"), report=report))

    def test_an_answer_that_reached_nobody_says_so(self):
        one = {"n": 1, "batch": "a", "ask": "Red or blue?", "pick": "red", "answer": "blue", "done": False, "reached": False, "why": 'its job was already merged with "red"', "closed_at": day.at("14:10")}
        for more, says in (({}, "Not delivered yet"), ({"done": True, "job": "blue-one"}, "Now in job blue-one"), ({"done": True, "job": None}, "Closed, no job has it")):
            row = part(note(day.done("a", "A", "13:30", "m1"), asks=[{**one, **more}]), "Questions")[0]
            self.assertIn(f'blue. It reached nobody: its job was already merged with "red". {says}', row)

    def test_a_question_ends_with_its_job(self):
        done, gone = day.done("job", "The job", "13:30", "m1"), {"as": "dropped", "why": None, "at": day.at("13:30")}
        rows = []
        for b, pick in ((day.batch("job", "The job", "building", "13:30"), "red"), (done, "red"), ({**done, "merged": None, "closed": gone}, "red"), (done, "not done")):
            rows += part(note(b, asks=[{"n": 1, "ask": "Red or blue?", "pick": pick, "answer": None, "done": False}]), "Questions")
        self.assertEqual(["open:" in r for r in rows], [True, False, False, True], rows)
        self.assertEqual(["without your answer: red" in r for r in rows], [False, True, False, False], rows)
        self.assertIn("not done** until", rows[3])
        for more, says in (({"until": day.at("14:10")}, "No answer by 21 Dec 14:10, so the work goes on with **red**"), ({"until": "2099-01-01T10:00:00"}, "Waits for you until 1 Jan 10:00"),
                           ({"done": True, "answer": "blue", "closed_at": day.at("14:00")}, "You said, 21 Dec 14:00: blue"), ({"done": True, "closed_at": day.at("14:00")}, "red stands, closed 21 Dec 14:00")):
            b = day.batch("job", "The job", "building", "13:30")
            self.assertIn(says, part(note(b, asks=[{"n": 1, "ask": "Red or blue?", "pick": "red", "answer": None, "done": False, **more}]), "Questions")[0])
        self.assertEqual(["Question 1" in r for r in rows[:2]], [True, True], rows)         # from the sixth on, it is answered by the number here

    def test_a_second_go_with_the_same_title(self):
        new = day.done("sort2", "By name", "13:30", "m2", batch={"at": day.at("13:10"), "replaces": "sort"})
        for date in (21, 20):                                               # of yesterday: no row of the page any more
            old = day.done("sort", "By name", "13:00", "m1", day=date)
            tries = [re.search(r"Try it:\*\* (.*)", note(b, report="## What changed\n- it\n\n## Try\nPress `S`\n", given={"batches": [old, new]}))[1] for b in (old, new)]
            self.assertEqual(tries, ["replaced by By name", "Press `S`"], date)

    def test_a_silent_session_still_has_its_story(self):
        text = note(day.batch("job", "The job", "building", "13:30"))
        self.assertEqual(re.findall(r"^## (.*)", text, re.M), ["What happened"])
        self.assertNotIn("Cost", text)

    def test_one_line_of_a_message(self):
        cases = [("# Done\n\n- **a** is `x*y`\n- b", "Done a is `x*y` b"), ("Run:\n```\nrm x\n```\nthen b", "Run: (code) then b"),
                 ("One sentence here. " * 3, "One sentence here. One sentence here. …"), ("word " * 20, "word word word word word word word word…"),
                 ("50 %% off, $a and $b, #tag [[x]]", r"50 % off, \$a and \$b, \#tag \[\[x\]\]"), ("this is cut in `some long code that goes on`", "this is cut in some long code that goes…")]
        for text, says in cases:
            with self.subTest(text):
                self.assertEqual(session_note.short(text, 40 if len(text) > 36 else 300), says)


class Files(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.live, self.away = Path(temp.name) / "live" / "sessions", Path(temp.name) / "kept"

    def run_with(self, *notes):
        """(changed, trouble) for [(key, title, text, old)]; a text that is an error is raised."""
        def make(text):
            if isinstance(text, Exception):
                raise text
            return text + "\n"
        self.live.parent.mkdir(parents=True, exist_ok=True)
        return session_note.update(self.live, [(key, title, old, lambda t=text: make(t)) for key, title, text, old in notes], files.Shelf(self.live.parent, self.away))

    def files(self):
        """{name: first line}, `old/` too."""
        return {p.relative_to(self.live).with_suffix("").as_posix(): p.read_text(encoding="utf-8").split("\n")[0] for p in self.live.rglob("*.md")}

    def kept(self):
        return [p.read_text(encoding="utf-8").splitlines()[0] for p in self.away.glob("*.md")]

    def test_a_note_lives_changes_its_name_and_moves_to_old_once(self):
        steps = [(("undo", "Undo", "a", False), 1, {"Undo": "a"}), (("undo", "Undo", "a", False), 0, {"Undo": "a"}), (("undo", "Undo", "b", False), 1, {"Undo": "b"}),
                 (("undo", "Undo: cards", "b", False), 1, {"Undo cards": "b"}), (("undo", "Undo: cards", "c", True), 1, {"old/Undo cards": "c"}),
                 (("undo", "Undo: cards", AssertionError("not read again"), True), 0, {"old/Undo cards": "c"}),
                 (("undo-2", "Undo: cards", "d", False), 1, {"old/Undo cards": "c", "Undo cards": "d"}),
                 (("undo-2", "Undo: cards", "d", True), 1, {"old/Undo cards": "c", "old/Undo cards (undo-2)": "d"})]
        for step, changed, files in steps:
            with self.subTest(step):
                self.assertEqual(self.run_with(step), (changed, []))
                self.assertEqual(self.files(), files)

    def test_names(self):
        self.live.mkdir(parents=True)
        (self.live / "His.md").write_text("mine", encoding="utf-8")
        notes = [("a", "Same", "1", False), ("b", "Same", "2", False), ("c", "His", "3", False), ("d", "Отмена", "4", False), ("e", "???", "5", False),
                 ("f", "con", "6", False), ("h", "COM¹", "8", False), ("i", "conin$.x", "9", False), ("g", "50% [x] #1.", "7", False)]
        wanted = {"His": "mine", "Same": "1", "Same (b)": "2", "His (c)": "3", "Отмена": "4", "e": "5", "f": "6", "h": "8", "i": "9", "50% x 1": "7"}
        for changed in (9, 0):
            self.assertEqual(self.run_with(*notes), (changed, []))
            self.assertEqual(self.files(), wanted)

    def test_no_key_leads_out_of_the_folder(self):
        self.live.mkdir(parents=True)
        (self.live / "His.md").write_text("mine", encoding="utf-8")
        for key in ("bad/../../../escape", "..\\..\\escape", str(self.live.parents[1] / "x"), "..", "a b", "%%", "a --> b"):
            for title in ("", "His"):
                for old in (False, True):
                    with self.subTest(key, title=title, old=old):
                        self.assertEqual(self.run_with((key, title, "x", old)), (1, []))
                        self.assertEqual(self.run_with((key, title, "x", old)), (0, []))
        top = self.live.parents[1]
        self.assertEqual({p.parent.relative_to(top).as_posix() for p in top.rglob("*") if p.is_file()}, {"live/sessions", "live/sessions/old"})
        for path in self.live.rglob("*.md"):
            self.assertIn(path.read_text(encoding="utf-8").count("-->"), (0, 1))    # a second would end the hidden line early
        self.assertEqual((self.live / "His.md").read_text(encoding="utf-8"), "mine")

    def test_a_title_that_changes_only_its_case(self):
        self.run_with(("a", "Login", "1", False))
        self.assertEqual(self.run_with(("a", "LOGIN", "1", False)), (1, []))
        self.assertEqual([p.name for p in self.live.glob("*.md")], ["LOGIN.md"])

    def test_what_the_owner_typed_into_a_note_is_kept(self):
        self.run_with(("a", "Undo", "1", False))
        path = self.live / "Undo.md"
        path.write_bytes(path.read_bytes().replace(b"1\n", b"1 and my remark\r\n", 1))
        self.assertEqual(self.run_with(("a", "Undo", "2", False)), (1, []))
        self.assertEqual((self.files(), self.kept()), ({"Undo": "2"}, ["1 and my remark"]))
        self.assertEqual(self.run_with(("a", "Undo", "2", False)), (0, []))
        path.write_bytes(b"3\n" + path.read_bytes())             # typed into, and its job is named anew before the next run
        self.assertEqual(self.run_with(("a", "Redo", "2", False)), (1, []))
        self.assertEqual((self.files(), sorted(self.kept())), ({"Redo": "2"}, ["1 and my remark", "3"]))
        (self.live / "Zoo.md").write_bytes((self.live / "Redo.md").read_bytes())        # a copy of theirs stays as it is
        self.assertEqual(self.run_with(("a", "Redo", "4", False)), (1, []))
        self.assertEqual(self.files(), {"Redo": "4", "Zoo": "2"})

    def test_one_bad_note_costs_no_other(self):
        changed, trouble = self.run_with(("a", "A", ValueError("no key 'at'"), False), ("b", "B", "2", False))
        self.assertEqual((changed, self.files()), (1, {"B": "2"}))
        self.assertEqual(trouble, ['the note on "A": no key \'at\''])

    def test_a_day_after_it_closed_a_note_goes(self):
        for closed in ({"at": day.at("14:20", 20)}, {}):        # {}: closed.json is damaged, `since` is when it was written
            for minutes, gone in ((-1, False), (0, True)):
                b = {"state": "closed", "closed": closed, "since": day.at("14:20", 20)}
                self.assertEqual(session_note.moved_out(b, day.NOW + timedelta(minutes=minutes)), gone)
        self.assertFalse(session_note.moved_out({"state": "building", "closed": None}, day.NOW))


if __name__ == "__main__":
    unittest.main()
