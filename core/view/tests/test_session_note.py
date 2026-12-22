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
    return session_note.batch_text(b, facts.collect(**day.facts(batches=[b], **(given or {}))), brief, report, {**NONE, **records}, asks, said, spent)


def part(text, name):
    found = re.search(rf"^## {name}\n(.*?)(?=^\n|\Z)", text, re.M | re.S)
    return found[1].splitlines() if found else []


class Text(unittest.TestCase):
    def test_the_first_line_says_where_it_stands(self):
        after = {"merge": "m1", "at": day.at("13:30"), "after_error": None, "unreviewed": None}
        cases = [("building", {}, [now.MOVING["building"][1:], "since 21 Dec 13:30", "life 21 Dec 14:18"]), ("queued", {}, []),
                 ("stopped", {"stop": {"why": "2 red gates", "at": day.at("13:30")}}, [now.STOPS["2 red gates"]]), ("asking", {"asks": ["test_a"]}, ["1 "]),
                 ("merged", {"merged": after}, ["21 Dec 13:30"]), ("merged", {"merged": {**after, "after_error": "the vault is locked"}}, ["21 Dec 13:30", "the vault is locked"]),
                 ("closed", {"closed": {"as": "dropped", "why": "not needed", "at": day.at("13:30", 19)}}, ["19 Dec 13:30", "not needed"]),
                 ("closed", {"closed": {}, "batch": None}, ["21 Dec 13:30"]), ("stopped", {"batch": None}, ["Stuck"])]   # damaged records
        lines = [note(day.batch("job", "The job", state, "13:30", **more)).splitlines()[0] for state, more, _ in cases]
        self.assertEqual(len(set(lines)), len(cases))
        for line, (state, _, says) in zip(lines, cases):
            for fact in says:
                with self.subTest(state, fact=fact):
                    self.assertIn(fact, line)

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
        self.assertIn("**Try it:** Press `Ctrl+Z`\n", text)
        for row, says in zip(part(text, "Questions"), (["1", "7 or 30?", "30"], ["Red?", "blue"], ["Big?", "yes"]), strict=True):
            for fact in says:
                self.assertIn(fact, row)
        self.assertEqual([re.sub(r", .*:\*\*", ":", x) for x in part(text, "Last words")],
                         ["- **Builder: Step 1", "- **Builder: Step 2", "- **Builder: Step 3", "- **Reviewer: Fine.", "- **You: no, blue"])
        self.assertEqual(re.findall(r"1\.2M|900|\b1 request\b", text.splitlines()[-1]), ["1.2M", "1.2M", "900", "1 request"])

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
