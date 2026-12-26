"""What the other parts tell: each agreed shape stands on the page, and a part that is not there or fails costs its own lines only."""
import contextlib
import json
import os
import re
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import busy_day as day  # noqa: E402
import shop  # noqa: E402
from view import data, facts, now, others, pins  # noqa: E402


def page(**more):
    return now.page(facts.collect(**day.facts(others={**day.OTHERS, **more})))


def section(text, name):
    return text.partition(f"\n## {name}\n")[2].partition("\n## ")[0]


class Shapes(unittest.TestCase):
    def test_each_shape_has_its_line(self):
        text = page()
        for name, *lines in (
                ("Moving", "Expected between 15:40 and 17:40. Last sign of life 14:18"),
                ("Who is at work", 'Builder**, "Dark theme for cards": since 13:40. Context 84,000 of 250,000 tokens (34%), $1.20, 96%'),
                ("Stuck", "2 failed, 03:10", "**Designer**, Card look: ended"),
                ("Next in the backlog", "**Share a board by a link**: can start. Its plan: 3 of 7 parts done", 'it waits for "Share a board by a link"', "not planned in detail yet"),
                ("Merged today: try it", "**Walked: step 2 failed**, Settings, Text size: no button of that name", "Walked: ok. Took 2 h 10 min, estimate 1.5 to 3 h", "took 40 min, estimate 30 to 45 min"),
                ("Noticed", 'the tests of "Faster start" hold it, since 13:10', "It was set aside until today: you were away", "Upkeep is due: lessons, ten jobs"),
                ("The rest", "12 more in the backlog", "Set aside until Thu 24 Dec: Python has an update (after the holidays)")):
            for line in lines:
                self.assertIn(line, section(text, name))
        for gone in ("Sharing", "docs", "dark-cards", "share-link", day.HEAD[:7]):      # at work still; due next week; ids
            self.assertNotIn(gone, text)
        self.assertEqual(text.count("Walked"), 2)           # one was walked in other code than what was merged

    def test_without_the_parts_there_is_no_line(self):
        bare = now.page(facts.collect(**day.facts()))
        self.assertEqual(now.page(facts.collect(**day.facts(others=dict.fromkeys(day.OTHERS)))), bare)
        for name in ("Who is at work", "Next in the backlog", "Noticed"):
            self.assertNotIn(name, bare)

    def test_a_part_that_fails_costs_its_own_lines_and_hides_nothing(self):
        whole = facts.collect(**day.facts(others=day.OTHERS))
        for key, value in day.OTHERS.items():
            for bad in (OSError("it broke"), "text", [{"x": 1}], {"x": 1}, [None]):
                with self.subTest(key, bad=bad):
                    got = facts.collect(**day.facts(others={**day.OTHERS, key: (lambda bid, bad=bad: bad) if key == "walk" else bad}))
                    text = now.page(got)
                    self.assertFalse(got["partial"])
                    self.assertEqual(section(text, "Waits on you"), section(now.page(whole), "Waits on you"))
                    if isinstance(bad, OSError) and key != "walk":
                        self.assertIn("it broke", section(text, "Stuck") + section(text, "The rest"))

    def test_a_row_of_who_is_at_work_that_cannot_be_read_is_not_nobody(self):
        for at_work, known in (([], []), (day.OTHERS["at_work"][:1], ["builder"]), ([{"x": 1}], None), ([*day.OTHERS["at_work"], None], None), (None, None), (OSError("x"), None)):
            with self.subTest(at_work):
                got = data.data(facts.collect(**day.facts(others={**day.OTHERS, "at_work": at_work})))["at_work"]
                self.assertEqual(got and [x["role"] for x in got], known)

    def test_words(self):
        noon = day.NOW
        for expected, says in (((-1, 1), ". Expected by 15:20"), ((-2, -1), ". Was expected by 13:20"), ((1, 1), ". Expected by 15:20"), ((1, 30), ". Expected between 15:20 and 22 Dec 20:20")):
            b = {"expected": tuple(noon + timedelta(hours=x) for x in expected)}
            self.assertEqual(now.due(b, {"now": noon}), says)
        for night, says in ((None, ""), ({"at": day.at("03:10"), "green": True, "reds": []}, "all passed, 03:10"), ({"at": day.at("03:10"), "green": False, "reds": []}, "they failed, 03:10"),
                            ({"at": day.at("03:10"), "green": False, "reds": 4}, "4 failed")):
            self.assertIn(says, page(night=night))
        for longer, said in (((120, 130), "120 to 130 h"), ((10.5, 12), "10.5 to 12 h"), ((0.5, 0.75), "30 to 45 min")):
            self.assertIn(f"estimate {said}", now.took({"took": (timedelta(hours=1), *longer)})[0])
        for spent, says in (((None, 0.5), "cost unknown, 50%"), ((0, None), "$0.00")):
            self.assertIn(says, page(at_work=[{**day.OTHERS["at_work"][0], "usd": spent[0], "cached": spent[1]}]))

    def test_a_walk_is_ok_only_when_it_says_so(self):
        done, left, red = ({"step": "a", "ok": x, "error": None, "picture": None} for x in (True, None, False))
        for verdict, why, steps, says in (
                (None, None, [done, left, left], "Walked: ok, but 2 of 3 steps were not walked"), (None, None, [left], None), (None, None, [], None), ("PASS", None, [done], "Walked: ok. "),
                ("PARTLY", "walked, but for: a", [done, left], "Walked, but for: a. "), ("PARTLY", None, [done], "Walked, but for: some of its steps"), ("PASS", None, [done, red], "**Walked: step 2 failed**"),
                ("FAIL", "the copy did not go: a port is held", [done], "**Walked: failed**, the copy did not go: a port is held"), ("FAIL", "the app did not start", [], "**Walked: failed**, the app did not start"),
                ("UNJUDGED", "no browser at the copy", [done], "Walked, but nobody could judge it: no browser at the copy"), ("CUT", "15 minutes", [done], None), ("YIELDED", "x", [done], None), ("SKIP", "x", [], None), ("NEWER", None, [done], None)):
            with self.subTest(verdict, steps=len(steps)):
                text = page(walk={"undo": {"head": day.HEAD, "at": day.at("11:32"), "steps": steps, **({"verdict": verdict, "why": why} if verdict else {})}}.get)
                self.assertIn(says, text) if says else self.assertNotIn("Walked", text)
                self.assertFalse(verdict == "PARTLY" and "Walked: ok" in text)

    def test_a_red_night_is_no_trouble_for_ever(self):
        for at, on, stuck, says in (("03:10", 0, True, "2 failed, 03:10"), ("03:10", "off", False, "They are switched off"), ("03:10", None, False, "switched off"), (None, 3, False, "2 failed, 14 Dec 03:10. No newer run")):
            night = {"at": day.at(at) if at else day.at("03:10", 14), "green": False, "reds": ["a", "b"]}
            text = now.page(facts.collect(**day.facts(others={**day.OTHERS, "night": night}, settings={**day.SETTINGS, "night": on})))
            self.assertEqual("tests of the night" in section(text, "Stuck"), stuck, (at, on))
            self.assertIn(says, section(text, "Stuck" if stuck else "The rest"))

    def test_a_question_says_what_else_there_is_and_who_waits(self):
        one = {"n": 1, "batch": None, "ask": "How far?", "pick": "25%", "done": False, "choices": ["25%", "10%", "50%"]}
        for more, says in (({}, "Went with **25%**. Or: 10%; 50%."), ({"until": day.at("15:30")}, "Waits for you until 15:30, then goes on with **25%**. Or: 10%; 50%."),
                           ({"until": day.at("14:00")}, "No answer by 14:00, so the work goes on with **25%**."), ({"until": day.at("14:10"), "taken_at": day.at("14:12")}, "Went with **25%** at 14:12."),
                           ({"pick": "not done", "choices": ["not done", "yes"]}, "It is **not done** until you say so. Or: yes.")):
            self.assertIn(says, now.page(facts.collect(**day.facts(asks=[{**one, **more}]))))

    def test_a_question_stands_whole_on_the_page_and_in_its_pin(self):
        """What each answer does, what waits for it, where more is to read and what to type: as `/whatsup` and `kit ask open` say it."""
        one = {"n": 1, "batch": None, "by": "x", "ask": "Delete the old_logs?", "pick": "Keep", "done": False, "at": day.at("14:00"), "choices": ["Keep", "Delete"],
               "effects": {"Keep": "nothing changes", "Delete": "2 GB are free."}, "holds": "the *look*", "open": "https://x.example/_(b)"}
        for more, stands, by, first in (({}, "Went with **Keep**", "", " (our pick)"), ({"until": day.at("15:30")}, "Waits for you until 15:30, then goes on with **Keep**", " (until 15:30)", " (our pick)"),
                                        ({"pick": "not done"}, "It is **not done** until you say so", "", "")):
            with self.subTest(more):
                f = facts.collect(**day.facts(asks=[{**one, **more}]))
                typed = ['"1 ok"'] * bool(first) + ['"1 keep"'] * (not first) + ['"1 delete"']
                self.assertIn("\n".join([r"- **Question 1: Delete the old\_logs?** Asked 14:00.", f"    - Keep{first} = nothing changes", "    - Delete = 2 GB are free.",
                                         rf"    - {stands}. Waits for it: the \*look\*", "    - [More to read](<https://x.example/_(b)>)", f"    - Say {', '.join(typed)} or \"1 and your words\"\n"]), now.page(f))
                self.assertEqual(pins.wanted(f)["question-1"][1], f"Question 1{by}: Delete the old_logs? Keep{first} = nothing changes. Delete = 2 GB are free. "
                                 f"{'' if first else 'It is not done until you say so. '}Waits for it: the *look*. More to read: https://x.example/_(b)")
        for long in ({"effects": {"Keep": "nothing changes " * 7, "Delete": "2 GB"}}, {"ask": "Delete the old logs " * 7 + "?", "until": day.at("15:30")}):       # half of it would hide what the last answer does
            pin = pins.wanted(facts.collect(**day.facts(asks=[{**one, **long}])))["question-1"][1]
            self.assertTrue(pin.startswith("Question 1") and pin.endswith("What each answer does: /whatsup or Now.md") and len(pin) <= pins.SHOWN and " = " not in pin, pin)

    def test_what_waits_is_said_also_where_no_answers_are(self):
        """A question that the kit asks by itself: the owner answers in their own words, and sees what stands still until then."""
        one = {"n": 1, "batch": None, "by": None, "ask": "Do the settings hold?", "pick": "not done", "done": False, "at": day.at("14:00"), "holds": "Every *chat* here"}
        for more, row, pin, told in (({}, r"It is **not done** until you say so. Waits for it: Every \*chat\* here.", "Question 1: Do the settings hold? Waits for it: Every *chat* here", "\n   not done\n   It is not done until the owner answers. Waits for it: Every *chat* here\n"),
                                     ({"pick": "yes", "choices": ["yes", "no"], "holds": "none"}, "Went with **yes**. Or: no. Waits for it: nothing.", "Question 1: Do the settings hold? (yes / no) Waits for it: nothing", '\n   yes | no\n   The work goes on with "yes". Waits for it: nothing\n')):
            with self.subTest(more):
                f = facts.collect(**day.facts(asks=[{**one, **more}]))
                self.assertIn(f"- **Question 1: Do the settings hold?** {row}\n", now.page(f))
                self.assertEqual(pins.wanted(f)["question-1"][1], pin)
                self.assertIn(told, data.told(data._plain(data.data(f))))
        long = pins.wanted(facts.collect(**day.facts(asks=[{**one, "holds": "Every chat of this project " * 6}])))["question-1"][1]
        self.assertTrue(long.startswith("Question 1") and long.endswith("… All of it: /whatsup or Now.md") and len(long) <= pins.SHOWN, long)

    def test_in_words_nothing_is_there_to_try_before_it_is_merged(self):
        for sessions, partial in (({}, False), ({"sessions": OSError("away")}, True)):
            f = facts.collect(**day.facts(**sessions))
            f["batches"] = [{**b, "try": b.get("try") or "Look at it"} for b in f["batches"]]
            said = data.told(data._plain(data.data(f)))
            self.assertIn("\nPut the finished jobs on the server? They are tested together, all green\n", said)      # what waits and is no question
            self.assertEqual("\nmaybe more: a record cannot be read\n" in said, partial)
            tries = said.partition("\nTO TRY (")[2].partition("\nAT WORK")[0]
            self.assertEqual([b["title"] for b in f["batches"] if f"\n{b['title']}: " in tries], [b["title"] for b in f["batches"] if b.get("merged_at")])

    def test_a_role_that_need_alone_started_is_shown_with_its_cost(self):
        why = "`share-link`, `print-2`, `new-look` wait for it; about $4.10, the middle of its last 8 here"
        one = {"role": "architect", "title": "Look", "by_role": "coordinator", "at": day.at("14:00"), "result": ".work/plan/p/a.md", "at_work": True, "newer": None}
        for alone, there in ((why, True), ("", False)):
            text = now.page(facts.collect(**day.facts(others={**day.OTHERS, "planning": [{**one, "alone": alone}]})))
            self.assertEqual('**Architect** began without your ask: "Share a board by a link", ' in text, there, text)
            self.assertEqual(", print-2, new-look wait for it; about \\$4.10, the middle of its last 8 here" in text, there)

    def test_who_waits_for_an_answer_is_not_stuck(self):
        one = {"n": 1, "batch": "a", "by": "ses_a_builder", "ask": "How far?", "pick": "25%", "at": day.at("14:00"), "done": False}
        idle = day.session("a", busy=False, last="14:01", idle="14:01")
        for more, says, head in (
                ({"until": day.at("15:10")}, "**A**: being built, since 13:00; waits for your answer until 15:10", "1 thing waits on you. No job moves: what is at work waits for your answer. 1 waits for your answer"),
                ({"until": day.at("14:18")}, "**A**: goes to its builder, since 14:18", "1 job moves"), ({"until": day.at("14:18"), "by": "ses_other"}, "its builder stopped 14:01", "1 stuck"),
                ({"until": day.at("15:10"), "done": True, "closed_at": day.at("14:19")}, "**A**: goes to its builder, since 14:19", "1 job moves")):
            with self.subTest(more):
                text = now.page(facts.collect(**day.facts(batches=[day.batch("a", "A", "building", "13:00")], queue={}, sessions=[idle], asks=[{**one, **more}])))
                self.assertIn(says, text)
                self.assertIn(head, text)
                self.assertEqual("## Stuck" in text, "stopped" in says)
        waiting = {**one, "until": day.at("15:10")}
        for more, asks, says in (({"closed": True}, waiting, "its builder stopped 14:01"),
                                 ({"failed": "no credit"}, waiting, "waits for your answer until 15:10. Its last turn failed 14:01: no credit")):
            with self.subTest(more):
                self.assertIn(says, now.page(facts.collect(**day.facts(batches=[day.batch("a", "A", "building", "13:00")], queue={}, sessions=[{**idle, **more}], asks=[asks]))))

    def test_each_field_for_a_program_stands_in_the_readme(self):
        """They are a promise to who reads `now.json`, so none comes or goes unseen."""
        def names(x, at=""):
            for key, value in x.items():
                for row in value if isinstance(value, list) and value and isinstance(value[0], dict) else [value]:
                    yield from names(row, f"{at}{key}.") if isinstance(row, dict) else [at + key]
        text = (Path(data.__file__).parent / "README.md").read_text(encoding="utf-8").partition("## `now.json`")[2]
        table = re.findall(r"^\| `([a-z_.]+)` \| `(.*?)` \|", text, re.M)
        self.assertEqual(sorted(set(names(data._plain(data.data(facts.collect(**day.facts(others=day.OTHERS)))))) - {"jobs.life"}), sorted(name for name, _ in table))
        for name, example in table:
            with self.subTest(name):
                json.loads(example)

    def test_an_answer_that_reached_nobody_stays_in_sight(self):
        one = {"n": 1, "batch": "undo", "by": "x", "ask": "How far?", "pick": "25%", "at": day.at("09:00"), "done": False, "answer": "10%", "reached": False, "why": 'its job was already merged with "25%"',
               "closed_at": day.at("14:10")}
        for more, there in (({}, True), ({"done": True, "job": "far"}, False), ({"done": True, "job": None}, False)):
            with self.subTest(more):
                f = facts.collect(**day.facts(asks=[{**one, **more}]))
                text = now.page(f)
                self.assertEqual('reached nobody**: "10%" to "How far?", as its job was already merged with "25%"' in section(text, "Stuck"), there)
                self.assertEqual("1 answer of yours reached nobody" in text, there)
                self.assertNotIn("Question 1", text)
                self.assertNotIn("question-1", pins.wanted(f))
        self.assertTrue(facts.unsettled({"id": "undo"}, [one], day.NOW))

    def test_the_question_somebody_waits_on_is_on_top_and_never_out_of_sight(self):
        def ask(n, **more):
            return {"n": n, "batch": None, "ask": f"Q{n}?", "pick": "a", "done": False, **more}
        asks = [*map(ask, range(1, 7)), ask(7, pick="not done"), ask(8, until=day.at("15:00")), ask(9, until=day.at("14:40"))]
        for some, order in ((asks, [9, 8, 7, 1, 2]), ([ask(n, until=day.at(f"{23 - n}:00")) for n in range(1, 8)], [7, 6, 5, 4, 3, 2, 1])):
            f = facts.collect(**day.facts(asks=some, others=day.OTHERS))
            rows = section(now.page(f), "Waits on you").splitlines()
            self.assertEqual([int(r.split(":")[0].split()[-1]) for r in rows if r.startswith("- **Question")], order)

    def test_no_key_gets_out(self):
        key = "ghp_" + "aB3dE6gH9jK2mN5pQ8sT1vW4yZ7bC0dF3hJ6"
        for made in (
                {"asks": [{"n": 1, "batch": None, "ask": f"Use {key}?", "pick": f"take {key}", "choices": [f"take {key}", "no"], "done": False}]},
                {"batches": [day.batch("a", f"Job {key}", "stopped", "13:50", stop={"why": f"cannot reach https://user:{key}@example.com/x"})]},
                {"others": {**day.OTHERS, "watch": [{"key": "x", "what": f"It says {key}", "since": None, "quiet_until": None, "why": None}]}},
                {"others": {**day.OTHERS, "walk": {"undo": {"head": day.HEAD, "at": day.at("11:32"), "verdict": "FAIL", "why": f"the page says {'x' * 100} {key}", "steps": []}}.get}},
                {"reports": lambda bid: f"## Try\n\nOpen the page with {key}\n"}):
            f = facts.collect(**day.facts(**made))
            f["old_pins"] = [f"of an agent {key}"]
            text = "\n".join([now.page(f), *(t for _, t in pins.wanted(f).values()), *(now.unmarked(t) for _, _, t in now.waits(f))])
            self.assertNotIn(key[4:16], text)
            self.assertIn("masked", text)

    def test_what_changes_with_each_step_is_no_news(self):
        for key, value, news in (("context", 99000, False), ("usd", 2.5, False), ("since", day.at("14:00"), True)):
            other = [{**day.OTHERS["at_work"][0], key: value}, day.OTHERS["at_work"][1]]
            self.assertEqual(now._news(page()) != now._news(page(at_work=other)), news, key)


class Gathered(shop.Shop):
    def test_nothing_is_there_yet(self):
        """No part; then each part, in a project without anything: that nobody plans is known then."""
        for there, planning in ((mock.patch.object(others, "_part", return_value=None), None), (contextlib.nullcontext(), [])):
            with self.subTest(planning=planning), there:
                got = others.gather([], [], day.NOW)
                self.assertEqual({k: v for k, v in got.items() if k != "walk"}, {**dict.fromkeys(set(got) - {"walk"}), "planning": planning})
                self.assertIsNone(got["walk"]("herbs"))

    def test_the_parts_are_asked(self):
        live, eta, planning, rows = ModuleType("tally.live"), ModuleType("tally.eta"), ModuleType("tick.rules.planning"), ModuleType("plan.rows")
        silent = {"id": "ses_1", "sure": False}
        live.live, eta.eta = mock.Mock(return_value=[1, silent, {**silent, "id": "ses_2"}, {"id": "ses_3", "sure": True}]), mock.Mock(side_effect=OSError("no"))
        self.put(".work/design/cards/a.html", "x")
        planning.open = lambda world: [{"role": "designer", "result": ".work/design/cards/", "by": world.sessions["ses_1"]["id"]}, {"role": "x", "result": "none.md"}]
        self.put(".work/plan/share/pass.md", "# Share\n\n**ROWS:** 1 `a`, 2 `b`, `c`, `gone`\n\n**PLANNED:** 1 `a` review=PLAN OK, see `d`\n")
        table = [SimpleNamespace(id=x, title=x and x.upper()) for x in ("a", "b", "busy", None, "e", "f", "g", "h")]
        rows.Backlog = lambda top: SimpleNamespace(raw="x", rows=table)
        rows.Now = lambda book: SimpleNamespace(open={x.id for x in book.rows}, said={"gone": "drop"}, over=lambda x: x == "c", why=lambda row: "why" * (row.id != "a"))
        with mock.patch.dict(sys.modules, {"tally.live": live, "tally.eta": eta, "tick.rules.planning": planning, "plan": ModuleType("plan"), "plan.rows": rows}):
            got = others.gather([{"id": "busy", "state": "building"}, {"id": "d", "state": "merged"}], [{"id": "ses_1"}, {"id": "ses_2", "busy": True}], day.NOW)
        self.assertEqual((got["at_work"], str(got["eta"]), eta.eta.call_args[0][0]), ([1, {**silent, "id": "ses_2"}, {"id": "ses_3", "sure": True}], "no", ["busy"]))
        self.assertEqual([bool(x["newer"]) for x in got["planning"]], [True, False])
        self.assertEqual([(x["id"], x["why"], x["plan"]) for x in got["next"]["rows"]], [("a", "", (2, 4)), ("b", "why", (2, 4)), (None, "why", None), ("e", "why", None), ("f", "why", None)])
        self.assertEqual(got["next"]["more"], 2)

    def test_the_parts_are_there_under_the_names_it_asks_for(self):
        """One that has another name would only leave its lines out, and nobody would see it."""
        for part, what in ("tally.live", "live"), ("tally.eta", "eta"), ("tick.rules.planning", "open"), ("plan.rows", "Backlog"), ("plan.rows", "Now"):
            with self.subTest(part, what=what):
                self.assertTrue(callable(getattr(others._part(part), what, None)))

    def test_the_first_estimate_stays(self):
        def job(state, **more):
            return {"id": "a", "state": state, "since": day.at("10:00"), "batch": {"at": day.at("09:00")}, "merged": None, "closed": None, **more}
        said, later = [{"id": "a", "low": 2, "high": 4, "from": "b"}], [{"id": "a", "low": 9, "high": 9, "from": "b"}]
        first = {"a": {"began": day.at("10:00"), "low": 2, "high": 4, "from": "b"}}
        for kept, state, eta, want in ((None, "queued", said, {}), (None, "building", said, first), (first, "checking", later, first), (first, "building", None, first),
                                       (None, "building", [{**said[0], "from": "the last 11 merges"}], {"a": {**first["a"], "from": "the last 11 merges"}}),
                                       ({"a": {**first["a"], "from": "the last 11 merges"}}, "checking", [{**later[0], "from": "the last 12 merges"}], {"a": {**first["a"], "from": "the last 11 merges"}}),
                                       (None, "checking", said, {"a": {**first["a"], "began": day.at("09:00")}}), ({}, "building", [{"id": "a", "low": None, "high": None}], {}),
                                       (first, "building", [{**later[0], "from": "builder"}], {"a": {**first["a"], "low": 9, "high": 9, "from": "builder"}})):
            with self.subTest(state, eta=eta):
                self.assertEqual(others.estimates(kept, [job(state)], eta, day.NOW), want)
        for clock, there in ((20, True), (18, False)):
            self.assertEqual(bool(others.estimates(first, [job("closed", merged={"at": day.at("12:00", clock)}, closed={})], None, day.NOW)), there)

    def test_what_was_stopped_stands_under_stuck_alone(self):
        self.put(".work/kit/watch.json", [{"key": key, "what": f"Seen: {key}", "since": None, "quiet_until": None, "why": None} for key in ("stopped-a", "main-red", "held-a-drop", "disk")])
        self.view()
        self.assertEqual([x in self.page() for x in ("Seen: stopped-a", "Seen: main-red", "Seen: held-a-drop", "Seen: disk")], [False, False, True, True])

    def test_kit_view_writes_them(self):
        self.batch("herbs", "Herb bed")
        self.world(shop.session("ses_kit1", batch="herbs", busy=True))
        self.put(".work/kit/night.json", {"head": "x", "at": shop.ago(hours=2), "green": False, "reds": ["a"]})
        self.put(".work/kit/watch.json", "{")
        live, eta = ModuleType("tally.live"), ModuleType("tally.eta")
        live.live, eta.eta = lambda: [], lambda ids: [{"id": x, "low": 30, "high": 40, "from": "a"} for x in ids]
        with mock.patch.dict(sys.modules, {"tally.live": live, "tally.eta": eta}):
            self.view()
        text = self.page()
        self.assertTrue("1 failed" in text and "watch.json" in text and "Expected between" in text and "Nothing waits on you" in text, text)
        self.assertEqual(json.loads((self.top / ".work/kit/estimates.json").read_text())["herbs"]["low"], 30)
        self.assertFalse(os.path.exists(self.top / ".work/kit/noticed.json"))       # nobody is there with the engine of the tests


if __name__ == "__main__":
    unittest.main()
