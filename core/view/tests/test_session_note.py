"""Records in, notes out; then the folder over several runs."""
import re
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import busy_day as day  # noqa: E402
from view import now, session_note  # noqa: E402

NONE = {"ready": None, "result": None, "conflict": None, "reviews": []}
FREE = {"in": 0, "cached": 0, "out": 0, "steps": 0}


def words(clock, text, who="agent", role="builder"):
    return role, {"at": day.at(clock), "who": who, "text": text}


def note(b, brief="", report="", asks=(), said=(), spent=FREE, facts=None, **records):
    b = {"batch": {"at": day.at("13:00")}, **b}
    return session_note.batch_text(b, now.facts(**day.facts(batches=[b], **(facts or {}))), brief, report, {**NONE, **records}, asks, said, spent)


def part(text, name):
    found = re.search(rf"^## {name}\n(.*?)(?=^\n|\Z)", text, re.M | re.S)
    return found[1].splitlines() if found else []


class Text(unittest.TestCase):
    def test_the_first_line_says_where_it_stands(self):
        after = {"merge": "m1", "at": day.at("13:30"), "after_error": "the vault is locked", "unreviewed": None}
        cases = [(("building",), {}, "Being built, since 13:30."), (("queued",), {}, "Starts in a few minutes."),
                 (("stopped",), {"stop": {"why": "2 red gates", "at": day.at("13:30")}}, "Stuck: the tests failed twice. The coordinator decides."),
                 (("asking",), {"asks": ["test_a"]}, "Waits for you: may it delete 1 old test."),
                 (("merged",), {"merged": {**after, "after_error": None}}, "Merged 21 Dec 13:30."),
                 (("merged",), {"merged": after}, "Merged 21 Dec 13:30, but a step after it failed: the vault is locked."),
                 (("closed",), {"closed": {"as": "dropped", "why": "not needed", "at": day.at("13:30", 19)}}, "Dropped 19 Dec 13:30: not needed.")]
        for (state,), more, says in cases:
            with self.subTest(says):
                self.assertEqual(note(day.batch("job", "The job", state, "13:30", **more)).splitlines()[0], f"**{says}**")

    def test_the_story_comes_from_the_records_in_order(self):
        merged = {"merge": "m1", "at": day.at("15:00"), "after_error": None, "unreviewed": "he said so"}
        reviews = [{"at": day.at("14:00"), "verdict": "changes"}, {"at": day.at("14:40"), "verdict": "ready"}]
        green = {"verdict": "GREEN", "at": now.stamp(day.at("14:35")).timestamp()}
        text = note(day.batch("job", "The job", "merged", "15:00", merged=merged), ready={"at": day.at("14:20"), "round": 2}, result=green,
                    conflict={"at": day.at("14:10")}, reviews=reviews)
        self.assertEqual(part(text, "What happened"), [
            "- 21 Dec 13:00: asked for", "- 21 Dec 14:00: the review found something to fix", "- 21 Dec 14:10: clashed with a job that merged first",
            "- 21 Dec 14:20: built, round 2", "- 21 Dec 14:35: the tests passed", "- 21 Dec 14:40: the review found nothing to fix",
            "- 21 Dec 15:00: merged without a review"])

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
        self.assertEqual(part(text, "Questions"), ["- **Question 1, open:** 7 or 30? Went with 30", "- Red? You said: blue", "- Big? yes stands"])
        self.assertEqual([re.sub(r", .*:\*\*", ":", x) for x in part(text, "Last words")],
                         ["- **Builder: Step 1", "- **Builder: Step 2", "- **Builder: Step 3", "- **Reviewer: Fine.", "- **You: no, blue"])
        self.assertIn("Cost so far: 1.2M tokens read, 1.2M of them cheap ones from the cache, 900 written, in 1 request.", text)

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
        self.live = Path(temp.name) / "live" / "sessions"

    def run_with(self, *notes):
        """(changed, trouble) for [(key, title, text, old)]; a text that is an error is raised."""
        def make(text):
            if isinstance(text, Exception):
                raise text
            return text + "\n"

        def write(path, text):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
        return session_note.update(self.live, [(key, title, old, lambda t=text: make(t)) for key, title, text, old in notes], write)

    def files(self):
        """{name: first line}, `old/` too."""
        return {p.relative_to(self.live).with_suffix("").as_posix(): p.read_text(encoding="utf-8").split("\n")[0] for p in self.live.rglob("*.md")}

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
                 ("f", "con", "6", False), ("g", "50% [x] #1.", "7", False)]
        wanted = {"His": "mine", "Same": "1", "Same (b)": "2", "His (c)": "3", "Отмена": "4", "e": "5", "f": "6", "50% x 1": "7"}
        for changed in (7, 0):
            self.assertEqual(self.run_with(*notes), (changed, []))
            self.assertEqual(self.files(), wanted)

    def test_what_he_typed_into_a_note_is_kept(self):
        self.run_with(("a", "Undo", "1", False))
        path = self.live / "Undo.md"
        path.write_bytes(path.read_bytes().replace(b"1\n", b"1 and my remark\r\n", 1))
        self.assertEqual(self.run_with(("a", "Undo", "2", False)), (1, []))
        self.assertEqual(self.files(), {"Undo": "2", "Undo (your copy)": "1 and my remark"})
        self.assertEqual(self.run_with(("a", "Undo", "2", False)), (0, []))

    def test_one_bad_note_costs_no_other(self):
        changed, trouble = self.run_with(("a", "A", ValueError("no key 'at'"), False), ("b", "B", "2", False))
        self.assertEqual((changed, self.files()), (1, {"B": "2"}))
        self.assertEqual(trouble, ['the note on "A": no key \'at\''])

    def test_a_day_after_it_closed_a_note_goes(self):
        closed = {"closed": {"at": day.at("14:20", 20)}}
        for minutes, gone in ((-1, False), (0, True)):
            self.assertEqual(session_note.moved_out(closed, day.NOW + timedelta(minutes=minutes)), gone)
        self.assertFalse(session_note.moved_out({"closed": None}, day.NOW))


if __name__ == "__main__":
    unittest.main()
