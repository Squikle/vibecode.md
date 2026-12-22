"""Records in, `Now.md` out: which section a job lands in, which facts its row carries, what is counted. No wording."""
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import busy_day as day  # noqa: E402
from view import facts, files, now  # noqa: E402
from view.try_it import try_line  # noqa: E402

GREEN = {"verdict": "GREEN"}
MAYBE = "At least"                      # the bold line, when a record that cannot be read may hide what waits on the owner
ALONE = {"tick": {"mode": {"all": "live"}}, "asks": [], "queue": {}, "main": {**day.MAIN, "shipped": None}}   # only the batches given
RED = {"main": {**ALONE["main"], "red": "x"}}
UNREAD = {"main": {**ALONE["main"], "stop": {"why": "C:/p/.work/kit/main-gate.json: no key done", "at": day.at("13:00")}, "lost": True}}


def text(**more):
    return now.page(facts.collect(**day.facts(**more)))


def alone(*batches, **more):
    return text(**{**ALONE, "batches": list(batches), **more})


def section(page, name):
    """The rows of the section whose heading starts with `name`."""
    part = re.search(rf"^## {name}[^\n]*\n(.*?)(?=^## |\Z)", page, re.M | re.S)
    return [line for line in part[1].splitlines() if line.startswith("- ")] if part else []


def where(page):
    """{title: section} of every job row but those under The rest."""
    return {title: name for name in ("Waits", "Moving", "Stuck", "In line", "Merged") for row in section(page, name)
            for title in re.findall(r"^- \*\*(.*?)\*\*", row)}


def head(page):
    """The numbers of the bold line, in order."""
    return [int(n) for n in re.findall(r"\d+", page.split("\n")[2])]


def job(state, **more):
    return day.batch("the-job", "The job", state, "13:30", **more)


def merged(**more):
    return {"merge": "m1", "at": day.at("13:29"), "after_error": None, "unreviewed": None, **more}


def acts(key, at, what):
    return {"tick": {"mode": {"all": "live"}, "acts": {key: {"at": at, "not_now": at, "what": what}}}}


def held(clock):
    return acts(f"merge:the-job:{day.HEAD}", day.at(clock), "NOT NOW the-job: docs/plan.md has an open edit")


def zoned(clock, hours):
    """That local clock, written in a zone `hours` ahead of the local one."""
    at = now.stamp(day.at(clock)).astimezone()
    return at.astimezone(timezone(at.utcoffset() + timedelta(hours=hours))).isoformat()


def without(record, key):
    return {k: v for k, v in record.items() if k != key}


class Page(unittest.TestCase):
    def test_the_busy_day(self):
        page = text()
        self.assertEqual(head(page), [4, 3, 1, 3, 5, 3])            # wait, move, stuck, in line, merged, to try
        rows = {"Waits": ["Remove the old board", "Question 1", "Question 3", "Ship 4"], "Moving": ["Zoom", "Faster", "Dark"],
                "Stuck": ["Drag"], "In line": ["Copy", "Card colours", "Export"], "Merged today": ["The board opens", "Bigger", "Undo"]}
        for name, starts in rows.items():
            with self.subTest(name):
                self.assertEqual([r[4:4 + len(s)] for r, s in zip(section(page, name), starts, strict=True)], starts)
        self.assertEqual(re.findall(r"^## (\w+)", page, re.M), ["Waits", "Moving", "Stuck", "In", "Merged", "The"])
        self.assertNotIn("Search by date", page)                     # merged yesterday

    def test_no_id_no_sha_and_no_folder_reaches_the_page(self):
        batches = [*day.BATCHES, day.batch("ticket", "Ticket 1234567 fix", "building", "13:00")]
        cases = [(f"route: old-board at {day.HEAD[:12]} failed in ses_kit0a1b", '"Remove the old board view"', ["old-board", day.HEAD[:7], "ses_"]),
                 ("route: undo failed", '"Undo"', ["undo"]), ("merge of ticket failed", '"Ticket 1234567 fix"', ["of ticket"]),
                 ("C:/pro ject/.work/undo/merged.json: no key 'at'", 'merged.json of "Undo"', ["pro ject", ".work"])]
        for error, says, never in cases:
            with self.subTest(error):
                page = text(batches=batches, tick={**day.TICK, "last_error": error})
                self.assertIn(says, page)
                for word in never + [b["id"] for b in day.BATCHES if "-" in b["id"]] + ["test_old_grid"]:
                    self.assertNotIn(word, page)

    def test_each_state_lands_in_its_section_with_its_facts(self):
        full, by_hand = {"queue": {"the-job": "no free slot of 4"}}, {"tick": {"mode": {"all": "live", "merge": "off", "open": "off"}}}
        behind = {"queue": {"the-job": "behind undo: both touch web/"}, "batches": [day.done("undo", "Undo", "09:00", "m1", day=20), job("queued")]}
        cases = [
            *((state, {}, {}, "Moving", [says, "13:30"]) for state, says in now.MOVING.items()),
            ("checking", {"review_owed": True}, {}, "Moving", [now.CHECKING[True, True], "13:30"]),
            ("checking", {}, {}, "Moving", [now.CHECKING[True, False]]),
            ("checking", {"review_owed": True, "result": GREEN}, {}, "Moving", [now.CHECKING[False, True]]),
            ("queued", {}, {}, "In line", []), ("queued", {}, by_hand, "In line", ["coordinator"]), ("queued", {}, {"disk_gb": 12.4}, "In line", ["12 GB"]),
            ("queued", {}, full, "In line", ["4"]), ("queued", {}, behind, "In line", ['"Undo"']),
            ("mergeable", {}, {}, "In line", []), ("mergeable", {}, by_hand, "In line", ["coordinator"]), ("mergeable", {}, RED, "In line", ["main version"]),
            ("mergeable", {}, held("13:50"), "In line", ["13:50", "docs/plan.md"]), ("mergeable", {}, held("13:10"), "Waits", ["13:10", "docs/plan.md"]),
            ("asking", {"asks": ["test_a"]}, {}, "Waits", ["1 "]), ("red", {"asks": ["test_a", "test_b"]}, {}, "Waits", ["2 "]),
            ("stopped", {"stop": {"why": "2 red gates"}}, {}, "Stuck", [now.STOPS["2 red gates"], "13:30"]),
            ("stopped", {"stop": {"why": f"kit merge the-job failed at {day.HEAD}"}}, {}, "Stuck", ['"The job"']),
            ("merged", {"merged": merged(after_error="the vault is locked")}, {}, "Stuck", ["the vault is locked"]),
            ("mergeable", {}, UNREAD, "In line", ["record of the main version"]),
        ]
        seen = set()
        for state, batch, more, name, says in cases:
            with self.subTest(state, says=says):
                rows = [r for r in section(alone(job(state, **batch), **more), name) if "**The job**" in r]
                self.assertEqual(len(rows), 1)
                for fact in says:
                    self.assertIn(fact, rows[0])
                self.assertNotIn(rows[0], seen)                      # each case reads differently
                seen.add(rows[0])

    def test_what_is_wrong_with_the_main_version(self):
        lost, off = {"main": {**ALONE["main"], "lost": True}}, {"tick": {"mode": {}}}
        told = {"tick": {**ALONE["tick"], "stopped": {"main": {"why": "its gate was lost twice"}}}}
        cases = [({}, None), (RED, "tests fail"), (UNREAD, "main-gate.json"), (lost, "by itself"), ({**lost, **off}, "coordinator"), ({**lost, **told}, "lost twice")]
        for given, says in cases:
            with self.subTest(says):
                rows = section(alone(job("building"), **given), "Stuck")
                self.assertEqual([says in r and "main version" in r for r in rows], [True] if says else [])

    def test_a_job_whose_end_cannot_be_read(self):
        for more, told, shown in (({}, 1, False), ({"merged": merged()}, 1, True), ({"since": day.at("13:30", 19)}, 0, False),
                                  ({"closed": {"as": "merged", "why": None, "at": day.at("13:30")}}, 1, True)):
            with self.subTest(more):
                page = alone({**job("closed", closed={}), **more})
                self.assertEqual((len(section(page, "Stuck")), "The job" in page.partition("## Merged")[2]), (told, shown))

    def test_what_the_tick_says_already_is_not_said_again(self):
        page = alone(tick={**ALONE["tick"], "last_error": "the sessions cannot be read: no line"}, sessions=OSError("no line"))
        self.assertEqual(len(section(page, "Stuck")), 1)

    def test_a_quiet_day_says_why_nothing_moves(self):
        cases = [([], {}, "Start here"), ([day.done("old", "Old", "09:00", "m9", day=20)], {}, "coordinator"), ([job("queued")], {"disk_gb": 5}, "5 GB"), ([job("stopped", stop={"why": "x"})], {}, ""), ([job("mergeable")], RED, ""),
                 ([job("mergeable")], {}, ""), ([job("asking", asks=["test_a"])], {}, "")]
        heads = [alone(*batches, **more).split("\n")[2] for batches, more, _ in cases]
        self.assertEqual(len(set(heads)), len(cases))
        for line, (_, _, fact) in zip(heads, cases):
            self.assertIn(fact, line)

    def test_what_ships(self):
        cases = [({}, "hand", 4, 1), ({"running": True}, "hand", 4, 1), ({"red": "x"}, "hand", None, 5), ({}, "auto", None, 5), ({}, None, None, 5),
                 ({"covered": "main"}, "hand", 5, None), ({"shipped": None}, "hand", None, None)]
        for main, ship, ready, waiting in cases:
            with self.subTest(main=main, ship=ship):
                page = text(main={**day.MAIN, **main}, settings={**day.SETTINGS, "ship": ship})
                self.assertEqual(re.findall(r"^- \*\*Ship (\d+)", page, re.M), [str(ready)] if ready else [])
                self.assertEqual(re.findall(r"^(\d+) finished jobs? (?:is|are) not", page, re.M), [str(waiting)] if waiting else [])

    def test_only_a_sign_of_life_makes_a_job_move(self):
        def s(**more):
            return [day.session("the-job", **more)]
        ended = {"busy": False, "last": "13:58", "idle": "14:00"}
        helper = day.session("x", batch=None, role=None, parent="ses_the-job_builder")

        def woken(rule, clock, done=True):
            return {"tick": {"acts": {f"{rule}:the-job:{day.HEAD}": {"at": day.at(clock), "done": done}}}}
        both = {"batches": [job("checking", review_owed=True)]}
        cases = [  # (the sessions, more, where the job stands, what its row says, does it move)
            (s(), {}, "Moving", now.MOVING["building"], True), (s(last="13:11"), {}, "Moving", "13:11", True),
            (s(last="13:10"), {}, "Moving", "13:10", False), (s(last="09:00"), {}, "Moving", "09:00", False),
            (s(busy=False, waits=True, last="13:00"), {}, "Moving", "13:00", False),
            (s(**ended), {}, "Stuck", "14:00", False), (s(**ended, failed="credit balance too low"), {}, "Stuck", "credit balance too low", False),
            ([*s(**ended), helper], {}, "Moving", now.MOVING["building"], True),
            ([*s(**ended), day.session("the-job", id="ses_newer")], {}, "Moving", now.MOVING["building"], True),
            (s(busy=False, last="13:20", idle="13:20"), {}, "Stuck", "13:30", False), (s(busy=False, last="13:20", idle="13:20"), {"now": day.NOW.replace(hour=13, minute=33)}, "Moving", "13:30", True),
            ([], {}, "Stuck", "13:30", False), ([], {"batches": [job("building", batch={"spawn": False})]}, "Moving", "13:30", False),
            (OSError("away"), {}, "Moving", "13:30", False),
            ([], woken("start", "14:18"), "Moving", "14:18", True), ([], woken("start", "14:10"), "Stuck", "14:10", False), ([], woken("start", "14:18", done=False), "Stuck", "13:30", False),
            (s(**ended, failed="credit balance too low"), woken("idle", "14:18"), "Moving", "14:18", True), (s(**ended), woken("route", "14:01"), "Stuck", "14:01", False),
            (s(**ended, failed="credit balance too low"), woken("idle", "14:10"), "Stuck", "credit balance too low", False),
            ([day.session("the-job", "reviewer")], both, "Moving", now.CHECKING[True, True], True), (s(), both, "Stuck", "13:30", False),
        ]
        for mode in ("live", "off"):
            for sessions, more, name, says, moves in cases:
                with self.subTest(says, name=name, sessions=sessions, mode=mode):
                    page = text(**{**ALONE, "batches": [job("building")], "sessions": sessions, **more, "tick": {"mode": {"all": mode}, **more.get("tick", {})}})
                    self.assertEqual(where(page)["The job"], name)
                    self.assertTrue(any(says in r for r in section(page, name)), section(page, name))
                    self.assertEqual("1 job moves" in page, moves)
                    self.assertEqual(now.MOVING["building"] in page, moves and says == now.MOVING["building"] or says == "13:11")

    def test_tests_that_broke_off_move_only_when_somebody_starts_them(self):
        for mode, name in (("live", "Moving"), ("off", "Stuck")):
            self.assertEqual(where(alone(job("gate-lost"), tick={"mode": {"all": mode}}))["The job"], name)

    def test_a_message_with_no_reply_stays_until_a_reply_or_a_day(self):
        def reply(clock, who="agent", text="Here.", tools=()):
            return [{"at": day.at(clock), "who": who, "text": text, "tools": list(tools)}]
        cases = [("13:58", [], True), ("13:58", reply("14:10"), False), ("13:58", reply("14:10", "owner"), True), ("13:58", reply("14:10", text=" ", tools=["shell"]), True), ("13:58", reply("14:10", text="", tools=["question"]), False),
                 ("13:58", reply("13:50"), True), ("13:58", OSError("away"), True)]
        for at, said, stays in [*((day.at(c), s, x) for c, s, x in cases), (day.at("14:19", 20), [], False), (day.at("14:21", 20), [], True)]:
            def messages(sid, since=None):
                self.assertEqual((sid, since), ("ses_1", at))
                if isinstance(said, Exception):
                    raise said
                return said
            with self.subTest(at, said=said):
                page = alone(messages=messages, **acts("silent:ses_1:msg_1:page", at, "No reply to your message of 13:56 in Coordinator: it failed"))
                self.assertEqual([("13:56" in r) for r in section(page, "Waits")], [True] if stays else [])
        self.assertEqual(section(alone(**acts("silent:ses_1:msg_1", day.at("14:00"), "reminded of 13:56")), "Waits"), [])

    def test_a_bad_time_costs_no_row_and_no_page(self):
        cases = [(since, "13:12") for since in ("2026-12-21T13:12:00", zoned("13:12", 0), zoned("13:12", 3), zoned("13:12", -5).replace(":00-", "-"),
                                                zoned("13:12", 1).replace("+0", "+0"))] + [(None, "None"), ("yesterday", "yesterday"), ("2026-13-41T99:00:00", "2026-13")]
        for since, fact in cases:
            with self.subTest(since):
                page = text(batches=[*day.BATCHES, {**job("building"), "since": since}])
                self.assertEqual(where(page)["The job"], "Moving")
                self.assertIn(fact, page)
                self.assertEqual(len(section(page, "Stuck")), 2 if fact != "13:12" else 1)
        for key, record in (("closed", {"as": "merged", "why": None}), ("merged", merged())):
            for at, shown in ((zoned("12:00", 2), True), ("noon", False)):
                with self.subTest(key, at=at):
                    batch = {**day.done("the-job", "The job", "12:00", "m9"), key: {**record, "at": at}}
                    page = text(batches=[*day.BATCHES, batch])
                    self.assertEqual("The job" in page.split("## Merged")[1], shown)
                    self.assertEqual([f"{key}.json" in r and "The job" in r for r in section(page, "Stuck")], [False] if shown else [False, True])

    def test_the_date_line_never_makes_an_old_page_look_fresh(self):
        cases = [(day.at("14:19"), "14:34"), (zoned("14:19", 1), "14:34"), (zoned("14:19", -1), "14:34"), (day.at("16:00"), "14:20"), ("soon", "14:20"), (None, "14:20")]    # with no good tick: when it was made
        for last_ok, until in cases:
            with self.subTest(last_ok):
                self.assertEqual(re.findall(r"\d\d:\d\d", text(tick={**day.TICK, "last_ok": last_ok}).split("\n")[0]), [until])

    def test_a_bad_record_costs_only_its_own_rows(self):
        def locked(*_):
            raise OSError("report.md is locked")
        ask, broken = day.ASKS[0], ValueError("C:/p/.work/kit/state.json is not valid JSON")
        whole, good = where(text()), day.at_work(day.BATCHES)
        self.assertNotIn(MAYBE, text())
        cases = [  # (what is given, what Stuck names, titles that go); each page says that something may wait on the owner
            ({"batches": [*day.BATCHES, job("merged", merged=without(merged(), "after_error"))]}, r"after\_error", []),
            ({"batches": [*day.BATCHES, job("stopped", stop=None)]}, "The job", []),
            ({"batches": [*day.BATCHES, job("stopped", stop={"why": "ready.json: no key at", "state": "stopped"})]}, "ready.json", []),
            ({"batches": [*day.BATCHES, ValueError("C:/p/.work/x/batch.json is not valid JSON")]}, "batch.json", []),
            ({"asks": [without(ask, "pick"), *day.ASKS[1:]]}, "pick", ["Question 1"]),
            ({"asks": ValueError("asks.json is not valid JSON")}, "asks.json", ["Question 1", "Question 3"]),
            ({"asks": [{**ask, "pick": 25}, *day.ASKS[1:]]}, "question 1", ["Question 1"]),                 # read, but no row can be made of it
            ({"batches": [*day.BATCHES, job("asking", asks=5)]}, "The job", []),
            ({"asks": {}}, "asks.json", ["Question 1", "Question 3"]),
            ({"sessions": [*good, without(good[0], "last")]}, "last", []), ({"sessions": OSError("server away")}, "server away", []),
            ({"tick": broken}, "state.json", []), ({"tick": {**day.TICK, "acts": []}}, "acts", []),
            ({"queue": broken}, "state.json", []), ({"settings": broken}, "settings", ["Ship 4"]),
            ({"main": broken}, "main version", ["Ship 4"]), ({"commits": locked}, "shipped", ["Ship 4"]),
            ({"main": {**day.MAIN, "shipped": None, "stop": UNREAD["main"]["stop"]}}, "main-gate.json", ["Ship 4"]),
            ({"reports": locked}, "report.md", ["The board opens where you left it", "Bigger text", "Undo"]),
        ]
        for given, named, gone in cases:
            with self.subTest(named, given=list(given)):
                page = text(**given)
                self.assertTrue(any(named in r for r in section(page, "Stuck")), section(page, "Stuck"))
                left = [re.match(r"Question \d|Ship \d|.*", title)[0] for title in where(page)]
                self.assertEqual([t for t in (re.match(r"Question \d|Ship \d|.*", title)[0] for title in whole) if t not in left], gone)
                self.assertIn(MAYBE, page.split("\n")[2])
        self.assertEqual(where(text(batches=ValueError("x"))).keys() & {"Undo", "Copy a card"}, set())

    def test_a_title_reads_as_it_was_written(self):
        cases = [("_init_ `x` ~~z~~ &lt; sep \\", r"\_init\_ \`x\` \~\~z\~\~ \&lt; sep \\"), ("a*b [[c]] #d <e> $f$ ==g== 50%% h", r"a\*b \[\[c\]\] \#d \<e\> \$f\$ \=\=g\=\= 50% h"),
                 ("a %%% b %%%%%", "a % b %")]
        for title, shown in cases:
            with self.subTest(title):
                page = alone(day.batch("a-job", title, "building", "13:00"), asks=[{**day.ASKS[0], "ask": title, "pick": title}])
                self.assertEqual(page.count(f"**{shown}**"), 2)          # the job and the pick
                self.assertIn(f": {shown}**", page)                      # the question

    def test_the_example_answer_never_says_ok_to_what_is_not_done(self):
        for asks, shown in ((day.ASKS, ["1 ok", "1"]), (day.ASKS[2:], ["3"]), ([], [])):
            with self.subTest(shown):
                self.assertEqual(re.findall(r"`(\d+(?: ok)?)`", alone(asks=asks)), shown)

    def test_long_lists_fold_and_nothing_is_lost(self):
        page = alone(*(day.batch(f"job-{i}", f"Job {i}", "building", "13:00") for i in range(8)))
        self.assertEqual(len(section(page, "Moving")), now.ROWS + 1)
        self.assertEqual([f"**Job {i}**" in page for i in range(8)], [True] * 8)
        self.assertEqual(head(page), [8])

    def test_today_lasts_until_six(self):
        for hours, seen in ((2, [1]), (6.9, [1]), (7.1, [])):
            with self.subTest(hours):
                at = day.NOW.replace(hour=23, minute=0) + timedelta(hours=hours)
                self.assertEqual(head(alone(day.done("a", "A", "23:00", "m1"), now=at)), seen)

    def test_a_dropped_job_is_named_with_its_reason(self):
        page = alone(job("closed", closed={"as": "dropped", "why": "another idea", "at": day.at("13:30")}))
        self.assertTrue(any("The job" in r and "another idea" in r for r in section(page, "The rest")))
        self.assertEqual(where(page), {})

    def test_the_try_line(self):
        cases = [("## Try\n\nPress `Ctrl+Z`\n\n## Next\nx", "Press `Ctrl+Z`"), ("## Try on the app\n1. Open it.\n2. Drag a card\n", "Open it. Drag a card"),
                 ("## Try\nTry spec: none (no visible change)", None), ("## Try\nNothing to see", None), ("## Try\n\n## Removed tests\n- a", None),
                 ("no heading", None), ("## Try\nSee `a_b` and a_b, `c", r"See `a_b` and a\_b, c"),
                 ("## Try\nOpen the board\nand drag a card.\n\n```sh\nnpm run dev\n```\n", "Open the board and drag a card. `npm run dev`")]
        for report, says in cases:
            with self.subTest(report):
                self.assertEqual(try_line(report, "report.md"), says)

    def test_a_step_that_does_not_fit_is_left_out_whole_and_the_report_named(self):
        long, block = "`" + "npm run dev -- " * 20 + "`", "```js\nlet a = 1;\nshow(a);\n```"
        for steps, shown in ((("Open it.", long, "Close it."), ["Open it."]), ((long,), []), (("Open it.", "Paste this:\n\n   " + block), ["Open it."]),
                             (("One.", "Two.", "Three.", "Four."), ["One.", "Two.", "Three."])):
            with self.subTest(shown=shown, of=len(steps)):
                line = try_line("## Try\n" + "\n".join(f"{n}. {s}" for n, s in enumerate(steps, 1)), ".work/x/report.md")
                self.assertTrue(line.startswith(" ".join(shown)) and line.endswith("`.work/x/report.md`"), line)
                self.assertFalse([s for s in steps[len(shown):] if s[:9] in line], line)

    def test_dates_of_other_days_carry_the_day(self):
        for back, says in ((0, "14:20"), (1, "Sun 14:20"), (20, "1 Dec 14:20")):
            with self.subTest(back):
                self.assertEqual(now.when(day.NOW - timedelta(days=back), day.NOW), says)

    def test_seconds_since_1970_are_a_time_too(self):
        self.assertEqual(now.stamp(day.NOW.timestamp()), day.NOW)
        for odd in (True, float("inf"), 12345, -1, [], {}, ""):
            self.assertIsNone(now.stamp(odd))
        self.assertIsNone(datetime.now().tzinfo or now.stamp(zoned("13:12", 2)).tzinfo)


class Save(unittest.TestCase):
    def test_only_news_is_written_and_a_lone_date_waits_five_minutes(self):
        page = text()
        newer = page.replace("14:34", "14:36")
        self.assertNotEqual(page, newer)
        steps = [(0, page, True), (60, page, False), (4, newer, False), (5, newer, True), (1, newer + "- more\n", True), (-30, page + "- more\n", True)]
        alive = page.replace("Last sign of life 14:18", "Last sign of life 14:20")
        self.assertNotEqual(alive, page)
        steps += [(0, page, True), (4, alive, False), (5, alive, True)]
        with tempfile.TemporaryDirectory() as folder:
            path, shelf = Path(folder) / "Now.md", files.Shelf(folder, Path(folder) / "kept")
            for minutes, body, says in steps:                       # -30: the file is dated ahead of the clock
                with self.subTest(minutes=minutes, says=says):
                    if path.exists():
                        os.utime(path, (day.NOW.timestamp(),) * 2)
                    self.assertEqual(now.save(path, body, shelf, day.NOW + timedelta(minutes=minutes)), says)
                    self.assertEqual(files.body_of(path.read_bytes()) == body, says or minutes == 60)
        self.assertEqual(shelf.kept, [])


if __name__ == "__main__":
    unittest.main()
