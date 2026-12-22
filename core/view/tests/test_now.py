"""Records in, `Now.md` out."""
import os
import re
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import busy_day as day  # noqa: E402
from view import now  # noqa: E402

GREEN = {"verdict": "GREEN"}
ALONE = {"tick": {}, "asks": [], "queue": {}, "main": {**day.MAIN, "shipped": None}}     # nothing but the batches given


def text(**more):
    return now.page(now.facts(**day.facts(**more)))


def alone(*batches, **more):
    return text(**{**ALONE, "batches": list(batches), **more})


def section(page, name):
    """The rows of the section whose heading starts with `name`."""
    part = re.search(rf"^## {name}[^\n]*\n(.*?)(?=^## |\Z)", page, re.M | re.S)
    return [line for line in part[1].splitlines() if line.startswith("- ")] if part else []


def job(state, **more):
    return day.batch("the-job", "The job", state, "13:30", **more)


def held(clock):
    return {"tick": {"acts": {f"merge:the-job:{day.HEAD}": {"not_now": day.at(clock), "what": "NOT NOW the-job: docs/plan.md has an open edit"}}}}


class Page(unittest.TestCase):
    def test_the_busy_day(self):
        page = text()
        self.assertIn("**4 things wait on you. 3 jobs move, 1 stuck, 3 in line. 5 merged today, 3 of them you can try.**", page)
        rows = {"Waits on you": ["Remove the old board", "Question 1", "Question 3", "Ship 4"], "Moving": ["Zoom", "Faster", "Dark"],
                "Stuck": ["Drag"], "In line": ["Copy", "Card colours", "Export"], "Merged today": ["The board opens", "Bigger", "Undo"]}
        for name, starts in rows.items():
            with self.subTest(name):
                self.assertEqual([r[4:4 + len(s)] for r, s in zip(section(page, name), starts, strict=True)], starts)
        self.assertEqual(re.findall(r"^## (\w+)", page, re.M), ["Waits", "Moving", "Stuck", "In", "Merged", "The"])
        self.assertNotIn("Search by date", page)                     # merged yesterday

    def test_no_id_and_no_sha_anywhere(self):
        page = text(tick={**day.TICK, "last_error": f"route: old-board at {day.HEAD[:12]} failed in ses_kit0a1b"})
        self.assertIn('"Remove the old board view" failed in a session', page)
        for word in [b["id"] for b in day.BATCHES if "-" in b["id"]] + ["ses_", day.HEAD[:7], "test_old_grid"]:
            with self.subTest(word):
                self.assertNotIn(word, page)

    def test_each_state_says_what_happens_next(self):
        red = {"main": {**ALONE["main"], "red": "x"}}
        cases = [
            ("building", {}, {}, "Moving", "being built, since 13:30"),
            ("red", {}, {}, "Moving", "the tests failed, being fixed"),
            ("changes", {}, {}, "Moving", "the review found something, being fixed"),
            ("conflict", {}, {}, "Moving", "clashes with a job that merged first"),
            ("gate-lost", {}, {}, "Moving", "they start again"),
            ("checking", {"review_owed": True}, {}, "Moving", "side by side"),
            ("checking", {}, {}, "Moving", "the tests still run"),
            ("checking", {"review_owed": True, "result": GREEN}, {}, "Moving", "the review still runs"),
            ("queued", {}, {}, "In line", "starts in a few minutes"),
            ("queued", {}, {"disk_gb": 12.4}, "In line", "only 12 GB of disk left"),
            ("queued", {}, {"queue": {"the-job": "no free slot of 4"}}, "In line", "when a builder is free, all 4 are busy"),
            ("mergeable", {}, {}, "In line", "goes in by itself"),
            ("mergeable", {}, red, "In line", "once the tests of the main version pass"),
            ("mergeable", {}, held("13:50"), "In line", "held up since 13:50: docs/plan.md has an open edit"),
            ("mergeable", {}, held("13:10"), "Waits on you", "cannot go in since 13:10"),
            ("asking", {"asks": ["test_a"]}, {}, "Waits on you", "may it delete 1 old test? It stands still"),
            ("red", {"asks": ["test_a", "test_b"]}, {}, "Waits on you", "may it delete 2 old tests? Needed before"),
            ("stopped", {"stop": {"why": "2 red gates"}}, {}, "Stuck", "the tests failed twice"),
            ("stopped", {"stop": {"why": f"kit merge the-job failed at {day.HEAD}"}}, {}, "Stuck", 'kit merge "The job" failed, since'),
        ]
        for state, batch, more, name, says in cases:
            with self.subTest(state, says=says):
                rows = section(alone(job(state, **batch), **more), name)
                self.assertEqual(len(rows), 1)
                self.assertIn(says, rows[0])

    def test_a_quiet_day_says_why_nothing_moves(self):
        cases = [([], {}, "no job is open"), ([job("queued")], {"disk_gb": 5}, "only 5 GB of disk left"),
                 ([job("stopped", stop={"why": "x"})], {}, "what is open is stuck"),
                 ([job("mergeable")], {"main": {**ALONE["main"], "red": "x"}}, "the tests of the main version fail"),
                 ([job("asking", asks=["test_a"])], {}, "the open job waits for your answer")]
        for batches, more, says in cases:
            with self.subTest(says):
                self.assertIn(f"No job moves: {says}", alone(*batches, **more))
        self.assertIn("**Nothing waits on you.", alone())

    def test_what_ships(self):
        cases = [({}, "hand", "**Ship 4 finished jobs?**", "1 finished job is not ready to ship: the test of everything together comes next"),
                 ({"running": True}, "hand", "**Ship 4", "runs now"),
                 ({"red": "x"}, "hand", None, "5 finished jobs are not ready to ship: the tests fail"),
                 ({}, "auto", None, "5 finished jobs"),
                 ({"shipped": None}, "hand", None, None)]
        for main, ship, asks, says in cases:
            with self.subTest(main=main, ship=ship):
                page = text(main={**day.MAIN, **main}, settings={**day.SETTINGS, "ship": ship})
                self.assertEqual("Say `ship it`" in page, bool(asks))
                self.assertIn(asks or "", page)
                self.assertEqual("not ready to ship" in page, bool(says))
                self.assertIn(says or "", page)

    def test_what_he_must_not_miss(self):
        busy = [{"batch": "dark-cards", "busy": True, "last": day.at("12:30")}, {"batch": "fast-start", "busy": True, "last": day.at("14:00")}]
        self.assertEqual(["No sign of life since 12:30" in r for r in section(text(sessions=busy), "Moving")], [False, False, True])
        said = "No reply to your message of 13:58 in Coordinator: the turn failed"
        acts = {"silent:ses_1:msg_1": {"what": said}, "silent:ses_1:msg_2": {"what": "told again"}}
        rows = section(alone(tick={"acts": acts}), "Waits on you")
        self.assertEqual(len(rows), 1)
        self.assertIn(said, rows[0])
        merged = {"merge": "m1", "at": day.at("13:29"), "after_error": "the vault is locked", "unreviewed": None}
        stuck = [({"batches": [job("merged", merged=merged)]}, "a step after it failed: the vault is locked"),
                 ({"sessions": OSError("server away")}, "the sessions cannot be seen: server away"),
                 ({"batches": ValueError("batch.json is not valid JSON")}, "batch.json is not valid JSON"),
                 ({"tick": {"stopped": {"main": {"why": "its ship failed twice"}}}}, "its ship failed twice")]
        for more, says in stuck:
            with self.subTest(says):
                self.assertIn(says, section(text(**{**ALONE, "batches": [], **more}), "Stuck")[0])
        self.assertIn("No job moves: the records cannot be read", text(batches=ValueError("x")))

    def test_long_lists_fold_and_nothing_is_lost(self):
        page = alone(*(day.batch(f"job-{i}", f"Job {i}", "building", "13:00") for i in range(8)))
        self.assertEqual(len(section(page, "Moving")), now.ROWS + 1)
        self.assertEqual([f"**Job {i}**" in page for i in range(8)], [True] * 8)
        self.assertIn("8 jobs move", page)

    def test_today_lasts_until_six(self):
        for hours, seen in ((2, True), (6.9, True), (7.1, False)):
            with self.subTest(hours):
                at = day.NOW.replace(hour=23, minute=0) + timedelta(hours=hours)
                self.assertEqual("1 merged today" in alone(day.done("a", "A", "23:00", "m1"), now=at), seen)

    def test_a_dropped_job_is_named_with_its_reason(self):
        gone = job("closed", closed={"as": "dropped", "why": "he changed his mind", "at": day.at("13:30")})
        self.assertIn("- Dropped today: The job (he changed his mind)", alone(gone))

    def test_the_try_line(self):
        cases = [("## Try\n\nPress Undo\n\n## Next\nx", "Press Undo"), ("## Try on the app\n1. Open it.\n2. Drag a card\n", "Open it. Drag a card"),
                 ("## Try\nTry spec: none (no visible change)", None), ("## Try\nNothing to see", None), ("## Try\n\n## Removed tests\n- a", None),
                 ("no heading", None), ("## Try\nNotice the <b> tag", r"Notice the \<b\> tag")]
        for report, says in cases:
            with self.subTest(report):
                self.assertEqual(now.try_line(report), says)

    def test_dates_of_other_days_carry_the_day(self):
        for back, says in ((0, "14:20"), (1, "Sun 14:20"), (20, "1 Dec 14:20")):
            with self.subTest(back):
                self.assertEqual(now.when(day.NOW - timedelta(days=back), day.NOW), says)


class Save(unittest.TestCase):
    def test_only_news_is_written_and_a_lone_date_waits_five_minutes(self):
        page = text()
        newer = page.replace("14:34", "14:36")
        self.assertNotEqual(page, newer)
        steps = [(0, page, True), (60, page, False), (4, newer, False), (5, newer, True), (1, newer + "- more\n", True)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Now.md"
            for minutes, body, says in steps:
                with self.subTest(minutes=minutes, says=says):
                    if path.exists():
                        os.utime(path, (day.NOW.timestamp(),) * 2)
                    wrote = now.save(path, body, lambda p, t: p.write_bytes(t.encode("utf-8")), day.NOW + timedelta(minutes=minutes))
                    self.assertEqual(wrote, says)
                    self.assertEqual(path.read_bytes() == body.encode("utf-8"), says or minutes == 60)


if __name__ == "__main__":
    unittest.main()
