"""`kit view` over a scratch project with the fake engine: from files to files."""
import contextlib
import io
import json
import os
import re
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
import common  # noqa: E402
from branch import state, steps  # noqa: E402
from shop import Shop, ago, said, session  # noqa: E402
from view import cli, files, now  # noqa: E402


FORMS = {"crlf": lambda b: b.replace(b"\n", b"\r\n"), "bom": lambda b: b"\xef\xbb\xbf" + b, "no line end": lambda b: b[:-1],
         "all three": lambda b: b"\xef\xbb\xbf" + b.replace(b"\n", b"\r\n")[:-2]}        # what an editor or a sync tool makes of a file


class View(Shop):
    def test_a_new_project_gets_a_page_that_says_what_to_do_first(self):
        for what, setting, fake in (("no commit, no session", "fake", {}), ("the coding tool is off", "fake", {"away": True}), ("no such engine", "nope", {})):
            with self.subTest(what):
                self.put(".kit/kit.json", {"engine": setting})
                self.world(**fake)
                self.assertEqual(self.view(), 0)
                self.assertIn("## Start here", self.page())
                self.assertIn("garden shop", self.page())
                self.assertEqual("## Stuck" in self.page(), what != "no commit, no session")
        self.assertNotIn(".work/vault/live", self.git("status", "--porcelain", "-uall"))     # nobody had to ignore `.work/` first
        self.batch("herbs", "A herb page")
        self.view()
        self.assertNotIn("Start here", self.page())

    def test_notes_once_and_only_what_is_new(self):
        self.commit()
        self.batch("herbs", "A herb page"), self.batch("shed", "Paint the shed", tree=None)
        self.put(".work/herbs/brief.md", "# Herbs\n\nShow our herbs.\n")
        self.put(".work/kit/asks.json", [{"n": 1, "batch": "herbs", "by": "ses_kit1", "ask": "By name?", "pick": "yes", "at": ago(hours=1), "answer": None, "done": False}])
        chat = session("ses_1", "coordinator", title="What we build")
        build = session("ses_kit1", batch="herbs")
        self.world(build, chat, session("ses_2", "builder", title="Not a talk"),
                   messages={"ses_kit1": [said("Planted."), said("Batch herbs is red", "code")], "ses_1": [said("Herbs, please.", "owner")]},
                   spend={"ses_kit1": {"model": "x", "in": 5, "cached": 6, "out": 7, "steps": 8}})
        self.assertEqual((self.view(), self.view()), (3, 0))
        notes = self.notes()
        self.assertEqual(set(notes), {"A herb page", "Paint the shed", "What we build"})
        for fact in ("Show our herbs.", "By name?", "Planted.", "8 requests"):
            self.assertIn(fact, notes["A herb page"])
        self.assertNotIn("is red", notes["A herb page"])
        self.assertIn("Herbs, please.", notes["What we build"])
        for fact in ("A herb page", "Paint the shed", "Question 1"):
            self.assertIn(fact, self.page())
        self.world(build, chat, away=True)
        self.put(".work/herbs/closed.json", {"id": "herbs", "as": "dropped", "why": "no garden", "left": None, "at": ago(minutes=1)})
        self.view()                                             # the engine is off: only where a job stands is told anew
        self.assertEqual({name: text.split("\n")[1:-2] for name, text in self.notes().items()}, {name: text.split("\n")[1:-2] for name, text in notes.items()})
        self.assertIn("no garden", self.notes()["A herb page"].split("\n")[0])
        self.assertNotIn("sign of life", self.notes()["Paint the shed"])

    def test_what_waits_for_the_coordinator_stands_on_the_page_while_it_waits(self):
        self.commit()
        chat = session("ses_mine", "coordinator")
        for queued, want in (({"ses_mine": [{"by": "reviewer", "at": ago(minutes=4)}, {"by": "watch", "at": ago(minutes=1)}], "ses_other": [{"by": "x", "at": ago(minutes=9)}]}, "Waiting for the coordinator: 2, the oldest since 4 minutes (reviewer, watch)"),
                             ({"ses_other": [{"by": "x", "at": ago(minutes=9)}]}, None), ({"ses_mine": [{"by": "x"}]}, "what waits for the coordinator cannot be read"),
                             ({"ses_mine": None}, "what waits for the coordinator cannot be read")):
            with self.subTest(queued):
                self.world(chat, queued=queued)
                self.view()
                self.assertIn(want, self.page()) if want else self.assertNotIn("for the coordinator:", self.page())

    def test_a_stand_in_stands_beside_the_job(self):
        self.commit()
        self.batch("herbs", "A herb page")
        self.world(session("ses_kit1", batch="herbs", busy=True, last=ago(minutes=1)))
        self.put(".work/kit/standin.json", {"ses_kit1": {"role": "builder", "batch": "herbs", "says": "`p/a` is not there, using `p/b`"}})
        self.view()
        self.assertIn("Its model `p/a` is not there, using `p/b`", self.page())
    def test_a_note_stays_until_its_questions_are_settled(self):
        """The answer to a job that ended is written nowhere else."""
        tip = self.commit()
        self.batch("herbs", "A herb page", at=ago(hours=52))
        self.put(".work/herbs/merged.json", {"id": "herbs", "head": tip, "merge": tip, "by": "kit", "unreviewed": None, "after_error": None, "at": ago(hours=50)})
        self.put(".work/herbs/closed.json", {"id": "herbs", "as": "merged", "why": None, "left": None, "at": ago(hours=50)})
        ask = {"n": 1, "batch": "herbs", "by": None, "ask": "By name?", "pick": "yes", "answer": None, "done": False}
        self.world(session("ses_kit1", batch="herbs", last=ago(hours=51)), messages={"ses_kit1": [said("Planted.")]})
        does = {"choices": ["yes", "no"], "effects": {"yes": "sorted by name.", "no": "as now"}, "holds": "none"}
        for more, says, where in (({"at": ago(hours=60), **does}, "Went on without your answer: yes = sorted by name", "A herb page"), ({"at": ago(hours=2)}, "open", "A herb page"),
                                  ({"at": ago(hours=60), "answer": "by colour", "done": True}, "by colour", "old/A herb page")):
            with self.subTest(says):
                self.put(".work/kit/asks.json", ["no question", {**ask, **more}])
                self.view()
                self.assertEqual([*self.notes()], [where])
                self.assertIn(says, self.notes()[where])
                self.assertIn("Planted.", self.notes()[where])              # also when it is written for the last time

    def test_what_the_page_knows_is_there_for_a_program(self):
        path = self.top / ".work/kit/now.json"
        self.commit()

        def there():
            return json.loads(path.read_text(encoding="utf-8"))
        talks = [session("ses_old", "coordinator", last=ago(hours=2)), session("ses_mine", "coordinator"), session("ses_shut", "coordinator", last=ago(minutes=0)) | {"closed": True}]
        self.world(session("ses_kit1", batch="a", busy=True), *talks)
        self.batch("a", "Zoom, password: hunter2x9", goal="boards")
        self.view()
        first = there()
        job = first["jobs"][0]
        self.assertEqual((first["form"], job["id"], job["goal"], job["state"], job["life"]["kind"]), (1, "a", "boards", "building", "works"))
        self.assertNotIn("hunter2x9", path.read_text(encoding="utf-8"))
        self.assertEqual((first["chat"], first["folder"]), ("ses_mine", self.top.as_posix()))
        self.assertIsNone(first["at_work"])                     # no part tells who is at work: that is not "nobody"
        path.write_text(json.dumps({**first, "at": "2026-12-20T09:00:00"}), encoding="utf-8")
        self.put(".work/kit/main-gate.json", "{")
        self.view()
        self.assertGreater(there()["at"], "2026-12-20T09:00:00")  # nothing else is new, and it still says when the kit looked
        main = there()["main"]
        self.assertIn("main-gate.json", main["stop"])
        self.assertEqual(([main[k] for k in ("red", "lost", "ship_error", "ready")], first["whole"], there()["whole"]), ([None] * 4, True, False))
        (self.top / ".work/kit/main-gate.json").unlink()
        self.put(".work/kit/asks.json", [{"n": 1, "batch": "a", "by": "ses_kit1", "ask": "How far?", "pick": "25%", "done": False}])
        self.view()
        self.assertEqual([(q["n"], q["batch"], q["stands"]) for q in there()["questions"]], [(1, "a", "open")])
        self.put(".work/kit/asks.json", [{"n": 1, "batch": "a", "by": "ses_kit1", "ask": "How far?", "pick": "25%", "done": False, "answer": "10%", "reached": False, "why": "gone"}])
        self.view()
        self.assertEqual([(q["n"], q["batch"], q["stands"], q["others"]) for q in there()["questions"]], [(1, "a", "lost", None)])
        whole = {**there(), "at": None}
        for broken in ("{", "[]", ""):
            path.write_text(broken, encoding="utf-8")
            self.view()
            self.assertEqual({**there(), "at": None}, whole)
        path.unlink()
        path.mkdir()                                        # it cannot be written: the page stands, and says so
        self.view()
        self.assertIn("now.json cannot be written", self.page())

    def test_the_same_in_words_for_who_has_no_window(self):
        self.world(session("ses_kit1", batch="a", busy=True))
        self.batch("a", "Zoom, password: hunter2x9")
        ask = {"n": 1, "batch": "a", "by": "ses_kit1", "ask": "How far?", "pick": "25%", "at": f"{datetime.now():%Y-%m-%d}T00:01:00", "done": False, "answer": None}
        self.put(".work/kit/asks.json", [{**ask, "choices": ["25%", "10%"], "effects": {"25%": "small cards", "10%": "dots, password: hunter2x9"}, "holds": "the board", "open": "https://x.example/a"},
                                         {**ask, "n": 2, "pick": "30"}, {**ask, "n": 3, "pick": "not done", "choices": ["yes", "no"], "effects": {"yes": "gone", "no": "kept"}, "holds": "none"}])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["view", "--print"]), 0)
        said = out.getvalue()
        for part in ('ON YOU (3)\n3. How far?', '1. How far? (about "Zoom, password: ', ' asked 00:01\n   25% (our pick) = small cards\n   10% = dots, password: ',
                     '   The work goes on with "25%". Waits for it: the board\n   More to read: https://x.example/a\n   They type: "1 ok", "1 10%" or "1 and your words"\n', ' asked 00:01\n   30\n   The work goes on with "30"\n',
                     '   yes = gone\n   no = kept\n   It is not done until the owner answers. Waits for it: nothing\n   They type: "3 yes", "3 no" or "3 and your words"\n', "\nTO TRY (0)\nAT WORK (nobody knows)\nJOBS THAT WAIT (0)\n", "\nPAGE "):
            self.assertIn(part, said)
        self.assertNotIn("hunter2x9", said)
        one = next(q for q in json.loads((self.top / ".work/kit/now.json").read_text(encoding="utf-8"))["questions"] if q["n"] == 1)
        self.assertEqual([one[k] for k in ("by", "holds", "open", "again", "say")], ["ses_kit1", "the board", "https://x.example/a", 0, ["1 ok", "1 10%", "1 and your words"]])
        with self.assertRaisesRegex(common.Refused, "kit view --print"):
            cli.main(["view", "--all"])

    def test_each_step_of_a_job_goes_into_the_trace_once(self):
        """With the time its record has, however late the look; what went wrong in between costs no other line."""
        path, now = self.top / ".work/kit/events.jsonl", self.top / ".work/kit/now.json"

        def steps():
            lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.endswith("}")]
            return [(x["from"], x["to"], x["why"]) for x in {x["id"]: x for x in lines}.values()], lines
        stop = {"mark": "-", "state": "queued", "at": ago(minutes=9)}
        self.commit()
        self.world()
        self.view()
        self.batch("zoom", "Zoom", tree=None)
        self.view(), self.view()
        asked = json.loads((self.top / ".work/zoom/batch.json").read_text())["at"]
        [first] = steps()[1]
        self.assertEqual((first["about"], first["from"], first["to"], first["project"]), (["job:zoom"], None, "queued", "garden shop"))
        self.assertEqual(datetime.fromisoformat(first["time"]), datetime.fromisoformat(asked).astimezone())
        self.assertRegex(first["time"], r"[+-]\d\d:\d\d$")
        with path.open("ab") as file:
            file.write(b'{"id": "e-')                       # one was killed in the middle of a line
        self.put(".work/kit/state.json", {"stopped": {"zoom": {**stop, "why": "password: hunter2x9"}}})
        self.view(), self.view()
        self.assertEqual([x["why"] for x in steps()[1]][1:], ["password: <masked>"])
        self.assertNotIn("hunter2x9", path.read_text(encoding="utf-8"))
        self.put(".work/kit/state.json", {})
        self.view()                                         # back where it stood: not at the time it first came there
        self.assertGreater(steps()[1][-1]["time"], steps()[1][-2]["time"])
        self.put(".work/zoom/closed.json", {"as": "dropped", "at": ago(), "why": "no need, password: hunter2x9"})
        self.view(), self.view()
        self.assertEqual([x[:2] for x in steps()[0]], [(None, "queued"), ("queued", "stopped"), ("stopped", "queued"), ("queued", None)])
        self.assertTrue(steps()[0][-1][2].startswith("no need, "))
        self.assertNotIn("hunter2x9", path.read_text(encoding="utf-8"))     # straight from the record, not by way of the page
        self.batch("ink", "Ink")
        self.put(".work/ink/ready.json", {"id": "ink", "base": "a" * 40, "head": "f" * 40, "round": 1, "at": ago()})
        self.view()
        self.assertEqual([steps()[1][-1][k] for k in ("about", "to", "commit")], [["job:ink", "role:reviewer"], "checking", "f" * 40])
        path.unlink()
        path.mkdir()                                        # no line can be written: the look goes on, and says so
        self.batch("pan", "Pan", tree=None)
        self.view()
        self.assertIn("the trace misses a line, state of job:", self.page())
        self.assertIn("the trace misses a line, state of job:pan", now.read_text(encoding="utf-8"))

    def test_a_step_that_is_written_down_gets_no_second_line(self):
        """Whatever its `why` holds, and also when the computer has moved to another zone since. The queue is reckoned once for all that are new."""
        path = self.top / ".work/kit/events.jsonl"
        self.commit()
        self.world()
        for bid in ("a", "b", "c"):
            self.batch(bid, bid, tree=None)
        with mock.patch.object(state, "queue", wraps=state.queue) as queue:
            self.assertEqual((steps.note(), queue.call_count), ([], 1))
        self.put(".work/a/closed.json", {"as": "dropped", "at": ago(), "why": "one\u2028two\u0085three"})
        self.assertEqual((steps.note(), steps.note()), ([], []))
        lines = [json.loads(x) for x in path.read_bytes().splitlines()]
        self.assertEqual([(x["about"][0], x["to"]) for x in lines], [("job:a", "queued"), ("job:b", "queued"), ("job:c", "queued"), ("job:a", None)])
        self.assertEqual(lines[-1]["why"], "one\u2028two\u0085three")
        for zone in ("+14:00", "-12:00"):
            path.write_text("".join(json.dumps({**x, "time": x["time"][:19] + zone}) + "\n" for x in lines), encoding="utf-8")
            steps.note()
            self.assertEqual(path.read_bytes().count(b"\n"), len(lines), zone)

    def test_a_time_in_which_nobody_looked_is_in_the_trace_once(self):
        """Seen by the look, with no job that went on, or by a command that came before it."""
        path = self.top / ".work/kit/events.jsonl"
        gaps = lambda: [x for x in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if x["kind"] == "gap"]
        self.commit()
        self.world()
        self.batch("a", "Zoom", tree=None)
        self.view()
        self.assertEqual(gaps(), [])                        # the first look of all
        for name, minutes, first in (("short", 14, self.view), ("the look", 180, self.view), ("a command", 120, steps.note)):
            with self.subTest(name):
                before, at = len(gaps()), ago(minutes=minutes)
                self.put(".work/kit/now.json", {"form": 1, "at": at})
                first()
                new = gaps()[before:]
                self.assertEqual([(x["about"], x["from"], x["to"]) for x in new],
                                 [(["kit:look"], None, "nobody looked"), (["kit:look"], "nobody looked", None)] if minutes > 15 else [])
                if new:
                    self.assertEqual(new[0]["time"][:19], at)
                    self.assertLess(datetime.now().astimezone() - datetime.fromisoformat(new[1]["time"]), timedelta(minutes=1))
                steps.note(), self.view(), self.view()
                self.assertEqual(len(gaps()), before + len(new))
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")        # killed between the two
        self.put(".work/kit/now.json", {"form": 1, "at": at})
        self.view()
        self.assertEqual((gaps()[-1]["to"], len({x["id"] for x in gaps() if x["to"]})), (None, 2))      # its begin, written twice, is one

    def test_a_merged_job_ends_as_closed_and_one_older_than_the_trace_has_no_line(self):
        self.commit()
        self.world()
        self.batch("old", "Pan", tree=None)
        self.put(".work/old/closed.json", {"as": "dropped", "at": ago(days=2), "why": None})
        self.batch("a", "Zoom", tree=None)
        self.put(".work/a/merged.json", {"head": "f" * 40, "merge": "e" * 40, "at": ago(minutes=9), "unreviewed": "no reviewer came", "after_error": None})
        self.view()
        self.put(".work/a/closed.json", {"as": "merged", "at": ago(minutes=5), "why": None})
        self.view()
        lines = [json.loads(x) for x in (self.top / ".work/kit/events.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([[x[k] for k in ("about", "from", "to", "why")] for x in lines],
                         [[["job:a"], None, "merged", "no reviewer came"], [["job:a"], "merged", "closed", None]])

    def test_a_damaged_record_is_named_and_the_page_stands(self):
        self.commit()
        damage = [(".work/herbs/batch.json", "{"), (".work/herbs/batch.json", {"id": "herbs"}), (".work/herbs/closed.json", "{"), (".work/kit/asks.json", "{"),
                  (".work/kit/main-gate.json", {"head": "x"}), (".work/herbs/review-1.json", "[]"), (".work/kit/state.json", "{")]
        for path, bad in damage:
            with self.subTest(path, bad=bad):
                self.batch("herbs", "A herb page"), self.batch("shed", "Paint the shed")
                tip = self.git("rev-parse", "HEAD")
                self.git("branch", "-f", "herbs", tip)
                self.put(".work/herbs/ready.json", {"id": "herbs", "base": tip, "head": tip, "round": 1, "at": ago(minutes=1)})
                self.put(path, bad)
                self.view()
                self.assertIn(Path(path).name, self.page().split("## Stuck")[1])
                self.assertNotIn("Nothing waits", self.page())
                self.assertIn("**Paint the shed**", self.page())
                self.assertIn("Paint the shed", self.notes())
                (self.top / path).unlink()

    def test_settings_that_cannot_be_read_leave_no_old_page(self):
        """Neither with a folder of the owner's for it nor without one, nor where the broken file itself named the folder."""
        for where, says in ((None, {}), (None, {"vault": "pages"}), ("notes", {})):
            with self.subTest(where, says=says):
                self.put(".kit/kit.json", {"engine": "fake", **says})
                if where:
                    self.repo(where, git=False)
                page = lambda: (self.top / says["vault"] / "live/Now.md").read_text(encoding="utf-8") if says else self.page()
                self.view()
                self.assertNotIn("kit.json", page())
                self.put(".kit/kit.json", "{")
                self.view()
                self.assertIn("kit.json is not valid JSON", page().split("## Stuck")[1])

    def test_the_last_chat_is_known_after_a_weekend(self):
        """The kit reads the sessions of one day, so on Monday `vibecode` opened an empty chat again."""
        self.commit()
        for more, want in (({}, "ses_mine"), ({"closed": True}, None)):
            with self.subTest(more):
                self.world(session("ses_mine", "coordinator", last=ago(hours=60)) | more)
                self.view()
                self.assertEqual(json.loads((self.top / ".work/kit/now.json").read_text(encoding="utf-8"))["chat"], want)

    def test_of_two_open_chats_the_page_names_the_one_the_owner_wrote_to_last(self):
        """`vibecode` opens that one. The old one moves by what the kit sends it and by its children."""
        two = session("ses_new", "coordinator", last=ago(hours=1)), session("ses_old", "coordinator")
        wrote = {"ses_new": [{**said("Go on", "owner"), "at": ago(hours=1)}], "ses_old": [{**said("Begin", "owner"), "at": ago(hours=9)}, said("A job came back", "code")]}
        for name, messages, want in (("the old one moved later", wrote, "ses_new"), ("they wrote in none: the one that moved last", {}, "ses_old")):
            with self.subTest(name):
                self.world(*two, messages=messages)
                self.view()
                self.assertEqual(json.loads((self.top / ".work/kit/now.json").read_text(encoding="utf-8"))["chat"], want)

    def test_a_push_that_nobody_checks_for_a_private_mail_is_named(self):
        """With husky git runs its hooks, not the kit's, and only a log said so."""
        ours, says = "#!/bin/sh\n# vibecode-main-guard: x\nmails=$(x)\n", "a private mail address can go out"
        self.assertIn("mails=$(", (common.HERE / "guard/main_hook.mjs").read_text(encoding="utf-8"))
        self.commit()
        for mails, folder, hooks, named in (
                ("noreply", None, {".git/hooks/pre-push": ours}, False), ("noreply", None, {".git/hooks/pre-push": "#!/bin/sh\nlint\n"}, True),
                ("noreply", None, {".git/hooks/pre-push": "#!/bin/sh\n# vibecode-main-guard: x\n"}, True),  # the older kit's: the same mark, no such check
                ("noreply", ".husky/_", {".git/hooks/pre-push": ours, ".husky/_/pre-push": "#!/bin/sh\n"}, True), ("any", ".husky/_", {}, False),
                ("noreply", ".husky/_", {".husky/pre-push": ours}, False), ("noreply", "none", {}, True),
                ("noreply", "../all", {".git/hooks/pre-push": ours, "../all/pre-push": "#!/bin/sh\n"}, True)):  # one folder for all their projects: the kit writes nothing there
            with self.subTest(mails=mails, folder=folder, hooks=hooks):
                self.put(".kit/kit.json", {"engine": "fake", "mails": mails})
                self.git("config", "core.hooksPath", folder or ".git/hooks")
                for path, text in hooks.items():
                    self.put(path, text)
                self.view()
                stuck = self.page().partition("## Stuck")[2]
                self.assertEqual(says in stuck, named, stuck[:400])

    def test_the_chat_before_goes_a_day_after_its_last_message(self):
        def talk(sid, title, **age):
            return session(sid, "coordinator", title=title, last=ago(**age))
        steps = [([talk("ses_1", "First", hours=2)], {"First"}), ([], {"First"}),       # a quiet day moves nothing
                 ([talk("ses_1", "First", hours=2), talk("ses_2", "Second", hours=1)], {"First", "Second"}),
                 ([talk("ses_1", "First", hours=23), talk("ses_2", "Second", hours=1), talk("ses_3", "Closed", minutes=1) | {"closed": True}], {"First", "Second"}),
                 ([talk("ses_2", "Second", hours=1)], {"old/First", "Second"})]
        self.batch("herbs", "A herb page", at=ago(hours=1))
        for step, (sessions, names) in enumerate(steps):
            with self.subTest(step):
                self.world(*sessions, messages={"ses_1": [said("one")], "ses_2": [said("two")]})
                self.view()
                self.assertEqual(set(self.notes()) - {"A herb page"}, names)
                self.assertTrue(all("one" in text for name, text in self.notes().items() if "First" in name))

    def test_what_is_tested_together_can_ship(self):
        shipped = self.commit()
        merged = self.commit()
        self.batch("herbs", "A herb page")
        self.put(".work/herbs/merged.json", {"id": "herbs", "head": merged, "merge": merged, "by": "kit", "unreviewed": None, "after_error": None, "at": ago(minutes=5)})
        self.put(".work/kit/main-gate.json", {"id": "main", "head": merged, "base": shipped, "at": ago(minutes=3), "exit": 0, "line": "", "shipped": None, "ship_error": None,
                                              "done": [{"head": merged, "base": shipped, "verdict": "GREEN", "at": ago(minutes=2)}]})
        self.view()
        self.assertNotIn("**Put", self.page())
        self.assertIn("no remote", self.page())
        self.git("update-ref", "refs/remotes/origin/main", shipped)
        self.view()
        self.assertIn("**Put 1", self.page())
        self.assertNotIn("no remote", self.page())

    def test_another_vault(self):
        away, repo = self.top.with_name("notes"), self.top.with_name("notes in git")
        repo.mkdir()
        self.git("init", "-q", at=repo)
        for vault in (away, repo):
            with self.subTest(vault.name):
                self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(vault)}}})
                self.view()
                self.assertTrue((vault / "live/Now.md").is_file())
        self.assertEqual(self.git("status", "--porcelain", "-uall", at=repo), "")
        self.assertFalse((away / "live/.gitignore").exists())
        (self.top / "file").write_text("x")
        self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(self.top / "file")}}})
        with self.assertRaises(common.Refused) as e:
            self.view()
        self.assertIn("kit owner set vault", e.exception.fix)

    def repo(self, name, rules=None, git=True):
        """A vault of the owner's, `rules` in its first `.gitignore`."""
        vault = self.top.with_name(name)
        self.live = vault / "live"
        (self.live / "sessions").mkdir(parents=True)
        if git:
            self.git("init", "-q", at=vault)
        if rules:
            self.put(vault / ".gitignore", rules)
        self.put(".work/kit/owner.json", {"set": {"vault": {"value": str(vault)}}})
        return vault

    def seen(self, vault):
        """The files the next `git add -A` would take, and those it has."""
        return {line[3:].strip('"') for line in self.git("-c", "core.quotepath=off", "status", "--porcelain", "-uall", at=vault).splitlines()} | {
            line for line in self.git("ls-files", at=vault).splitlines()}

    def kept(self):
        return [p.read_bytes() for p in sorted((self.top / ".work/kit/kept").glob("*"))]

    def test_what_the_owner_wrote_is_never_lost(self):
        self.repo("notes", git=False)
        now, note = self.live / "Now.md", self.live / "sessions/A herb page.md"
        self.batch("herbs", "A herb page")
        for n, text in enumerate((b"# My own plan\r\ncall mum", b"", b"\xff\xfe no text", lambda b: b + b"MY NOTE", lambda b: b"MY NOTE\n" + b,
                                  lambda b: b.replace(b"builder", b"MY NOTE"), lambda b: b.replace(b"\n", b"\r\n") + b"MY NOTE\r\n")):
            for path in (now, note) if n > 2 else (now,):
                text_there = text(path.read_bytes()) if n > 2 else text
                path.write_bytes(text_there)
                told = re.findall(r"KEPT .*: (.*\.md)", self.view(out=True))
                self.assertEqual([Path(p).read_bytes() for p in told], [text_there])
                self.assertIn(f"`{told[0]}`", self.page().split("## ")[0])
                self.assertNotIn(b"MY NOTE", now.read_bytes() + note.read_bytes())
                self.assertIn("**A herb page**", self.page())
        self.assertEqual(len(self.kept()), 11)
        self.assertNotIn("KEPT", self.view(out=True))              # nothing new of the owner's
        self.assertEqual({p.name for p in self.live.rglob("*")}, {"Now.md", "sessions", note.name})
        self.assertIn(told[0], self.page())                         # said until they took the texts away
        for path in (self.top / ".work/kit/kept").iterdir():
            path.unlink()
        self.view()
        self.assertNotIn("is kept in", self.page())

    def test_the_page_of_the_kit_before_this_one_is_taken_over_without_a_word(self):
        head, now = '---\ntags:\n  - "shop/now"\n---\n# Now\n', self.live / "Now.md"
        table = (head + "_state of 2026-12-15 02:44 \u00b7 built 2026-12-22 00:15 from the coordinator's checkpoint \u00b7 1 job_\n\n"
                 "| State | Job | Batch | Now | Since | Seen | Next |\n|---|---|---|---|---|---|---|\n| gate | A \\| b | herbs | x | 1 | 2 | |\n")
        stub = head + "\nThe coordinator's jobs show here once `tools/vault/vault_now.py` has run (`tools/vault/README.md`).\n"
        for old in (table, table + "\n- couldn't read row 7\n", stub):
            for his in ("", "call mum\n", "| call mum | | | | | | |\n"):
                with self.subTest(old[60:90], his=his):
                    now.parent.mkdir(parents=True, exist_ok=True)
                    now.write_bytes((old + his).encode())
                    self.assertEqual("KEPT" in self.view(out=True), bool(his))
                    self.assertEqual("is kept in" in self.page(), bool(his))
                    for path in (self.top / ".work/kit/kept").glob("*"):
                        path.unlink()
        for name, form in FORMS.items():
            for old in (table, stub, files.seal("Now", "Good until then.\n\n- a job\n")):
                for his in ("", "call mum\n"):
                    with self.subTest(old[60:90], form=name, his=his):
                        shelf, data = files.Shelf(self.live, self.top / name), form((old + his).encode())
                        now.write_bytes(data)
                        shelf.rescue(now)
                        self.assertEqual([p.read_bytes() for p in shelf.kept], [data] if his else [])

    def test_other_line_ends_are_no_words_of_the_owners(self):
        self.batch("herbs", "A herb page")
        for away in (False, True):                          # away: a note keeps what it has, and is sealed anew with it
            for name, form in FORMS.items():
                with self.subTest(name, away=away):
                    self.world(away=away)
                    self.view()
                    for path in (self.live / "Now.md", self.live / "sessions/A herb page.md"):
                        path.write_bytes(form(files.lines(path.read_bytes())))
                    self.batch("herbs", "A herb page", tree=None if name in ("crlf", "no line end") else "C:/none")    # news for both files
                    self.assertNotIn("KEPT", self.view(out=True) + self.view(out=True))
        self.assertEqual(self.kept(), [])

    def test_a_job_from_the_line_is_built_since_its_lane_stands(self):
        lane, began = self.top.parent / "lane", datetime.now() - timedelta(minutes=3)
        lane.mkdir()
        self.batch("herbs", "A herb page", tree=lane.as_posix(), at=ago(hours=2))
        (lane / ".git").write_text("gitdir: x")
        os.utime(lane / ".git", (began.timestamp(),) * 2)
        for sessions in ([session("ses_kit1", batch="herbs", busy=True)], []):     # with none it would be stuck after 5 minutes
            with self.subTest(sessions=len(sessions)):
                self.world(*sessions)
                self.view()
                self.assertRegex(self.page().split("## Moving")[-1], f"A herb page.*since {now.when(began, datetime.now())}")
                self.assertIn(f"since {now.when(began)}", self.notes()["A herb page"].splitlines()[0])

    def test_an_older_report_that_names_the_lane_says_that_it_is_gone(self):
        lane, tip = self.top.parent / "my shop-wt" / "herbs", self.commit()
        self.world()
        self.batch("herbs", "A herb page", tree=lane.as_posix())
        self.put(".work/herbs/report.md", f"## What changed\n- it\n\n## Try\nOpen `{lane.as_posix()}/a.html`\n")
        self.view()
        self.assertNotIn("folder is gone", self.notes()["A herb page"])
        self.put(".work/herbs/merged.json", {"id": "herbs", "head": tip, "merge": tip, "by": "kit", "unreviewed": None, "after_error": None,
                                                 "at": ago(minutes=1)})
        self.view()
        for text in (self.page(), self.notes()["A herb page"]):
            self.assertIn("/a.html` (That folder is gone since the merge", text)
        self.put(".work/herbs/report.md", "## What changed\n- it\n\n## Try\nOpen `a.html`\n")
        self.view()
        for text in (self.page(), self.notes()["A herb page"]):
            self.assertIn("Open `a.html`\n", text)

    def test_a_kept_text_that_git_would_store_is_told(self):
        for rule, told in (("x\n", True), (".work/\n", False)):
            self.put(".gitignore", rule)
            self.live.mkdir(parents=True, exist_ok=True)
            (self.live / "Now.md").write_bytes(rule.encode())
            self.assertEqual("add .work/ to .gitignore" in self.view(out=True), told)
            self.assertEqual("add `.work/` to `.gitignore`" in self.page(), told)

    def test_what_the_owner_saves_while_the_page_is_written_is_kept(self):
        self.view()
        real, now = common.write, self.live / "Now.md"

        def write(path, what):
            if Path(path) == now:
                now.write_bytes(b"typed just now")
            real(path, what)
        self.batch("herbs", "A herb page")
        with mock.patch.object(common, "write", write):
            self.assertIn("KEPT", self.view(out=True))
        self.assertIn("**A herb page**", self.page())
        self.assertEqual(self.kept(), [b"typed just now"])

    def test_a_kept_text_is_on_the_disk_before_the_page_is_written_over(self):
        self.view()
        now, text, steps, sync, real = self.live / "Now.md", b"typed" * 999, [], os.fsync, common.write
        now.write_bytes(text)
        with mock.patch.object(os, "fsync", lambda fd: steps.append(os.fstat(fd).st_size) or sync(fd)), \
                mock.patch.object(common, "write", lambda path, what: steps.append(Path(path).name) or real(path, what)):
            self.view()
        self.assertIn(len(text), steps[:steps.index("Now.md")])

    def test_git_never_sees_the_kits_files_whatever_happens_to_the_rules(self):
        """The page and `sessions/` are the kit's; all else is the owner's, a copy of the page too."""
        self.batch("old", "Long done", at=ago(hours=60)), self.batch("herbs", "Paint [the] shed")
        self.world(session("ses_1", "coordinator", title="Plan"), messages={"ses_1": [said("My private words", "owner")]})
        cases = [(None, None), ("Now.md\n", None), ("live/*.md\n!later.md\n", None), ("live/sessions/Paint*\n", None),
                 ("live/\n", lambda v: self.put(v / ".gitignore", "x\n")), (None, lambda v: (v / "live/.gitignore").unlink()), ("git init", lambda v: self.git("init", "-q", at=v))]
        for n, (rules, change) in enumerate(cases):
            with self.subTest(rules, n=n):
                (self.top / ".work/old/closed.json").unlink(missing_ok=True)
                vault = self.repo(f"vault {n}", None if rules == "git init" else rules, git=rules != "git init")
                self.view()
                self.put(".work/old/closed.json", {"id": "old", "as": "dropped", "why": None, "left": None, "at": ago(hours=50)})
                self.view()
                self.assertEqual(set(self.notes()), {"old/Long done", "Paint the shed", "Plan"})
                for copy in ("Now 1.md", "archive/Monday.md"):
                    self.put(self.live / copy, self.page())
                if change:
                    change(vault)
                    self.assertLessEqual({"live/Now.md", "live/sessions/old/Long done.md", "live/sessions/Plan.md"}, self.seen(vault))
                    (self.live / "Now.md").write_bytes(b"MY NOTE\n" + (self.live / "Now.md").read_bytes())
                self.assertEqual((self.view(), self.view()), (0, 0))        # no note has anything new
                self.assertEqual(self.seen(vault) - {".gitignore"}, {"live/archive/Monday.md"} | ({"live/Now 1.md"} if "*.md" not in (rules or "") else set()))
                self.assertNotIn("MY NOTE", self.page())

    def test_a_folder_of_notes_the_owner_renamed_is_theirs(self):
        self.batch("herbs", "A herb page")
        self.view()
        (self.live / "sessions").rename(self.live / "my notes")
        before = (self.live / "my notes/A herb page.md").read_bytes()
        self.batch("herbs", "Another title")
        self.view()
        self.assertEqual(set(self.notes()), {"Another title"})
        self.assertEqual([(p.name, p.read_bytes()) for p in (self.live / "my notes").iterdir()], [("A herb page.md", before)])

    def test_what_git_stores_already(self):
        self.batch("herbs", "A herb page")
        vault = self.repo("stored")
        self.view()
        self.git("add", "-f", "live/sessions/A herb page.md", at=vault)
        self.view()
        self.assertIn("git rm", self.page().split("## Stuck")[1])     # named, and the page stands
        self.git("add", "-f", "live/Now.md", at=vault)
        with self.assertRaises(common.Refused) as e:
            self.view()
        self.assertIn("git rm --cached Now.md", e.exception.fix)
        self.git("rm", "-q", "--cached", "live/Now.md", "live/sessions/A herb page.md", at=vault)
        self.view()
        self.assertNotIn("git rm", self.page())

    def test_a_note_in_old_counts_like_an_open_one(self):
        self.batch("herbs", "A herb page")
        for n, (own, rules) in enumerate(((None, None), ("/Now.md\n/sessions/*.md\n.*.????????.tmp\n", None), (None, "live/*.md\nlive/sessions/*.md\n*.tmp\n"))):
            with self.subTest(own=own, rules=rules):
                vault = self.repo(f"old {n}", rules, git=n > 0)
                old = "sessions/old/Plan.md"
                self.put(self.live / old, files.seal("ses_1", "**You:** MY NOTE\n"))
                if own:                                             # refused with the lines, and those are enough
                    self.put(self.live / ".gitignore", own)
                    with self.assertRaises(common.Refused) as e:
                        self.view()
                    self.put(self.live / ".gitignore", "\n".join(re.findall("`(.+?)`", e.exception.fix)))
                elif not rules:                                     # a tool stored the whole folder: named until it is out
                    self.put(self.live / "sessions/Mine.md", "the owner's own")
                    self.git("init", "-q", at=vault), self.git("add", "-A", at=vault)
                    self.view()
                    self.assertIn(f'git rm --cached "{old}"', self.page())
                    self.assertNotIn("Mine", self.page())
                    self.git("rm", "-q", "--cached", old, at=self.live)
                self.view()
                self.assertNotIn(f"live/{old}", self.seen(vault))
                self.assertNotIn("git rm", self.page())

    def test_git_is_asked_as_often_for_many_notes(self):
        real, asked = files.Shelf._git, []
        for n in (1, 9):
            for i in range(n):
                self.batch(f"job-{i}", f"Job {i}")
            self.repo(f"many {n}")
            for again in (["check-ignore"], []):                    # the first run writes the list and looks again
                asked.clear()
                with mock.patch.object(files.Shelf, "_git", lambda *a: asked.append(a[1]) or real(*a)):
                    self.view()
                self.assertEqual(asked, ["check-ignore", "ls-files", *again])

    def test_a_list_of_the_owners_own_is_not_touched(self):
        vault = self.repo("repo")
        self.put(self.live / ".gitignore", "tmp/\n")
        (self.live / "Now.md").write_bytes(b"mine")
        with self.assertRaises(common.Refused) as e:
            self.view()
        self.assertEqual(((self.live / ".gitignore").read_text(), (self.live / "Now.md").read_bytes(), self.kept()), ("tmp/\n", b"mine", []))
        self.put(self.live / ".gitignore", "\n".join(re.findall("`(.+?)`", e.exception.fix)))       # what it says to do is enough, for good
        self.batch("herbs", "A herb page")
        self.view()
        for n in range(1, 4):
            self.put(self.live / f"Now {n}.md", self.page())
            for path in (self.live / "Now.md", self.live / "sessions/A herb page.md"):
                path.write_bytes(b"MY NOTE %d\n" % n + path.read_bytes())
            self.put(".work/kit/asks.json", [{"n": n, "batch": None, "by": None, "ask": "Still?", "pick": "yes", "at": ago(hours=1), "answer": None, "done": False}])
            self.view(), self.view()
            self.assertIn(f"Question {n}", self.page())
            self.assertEqual(len(self.kept()), 1 + 2 * n)
            self.assertEqual(self.seen(vault), {"live/.gitignore", *(f"live/Now {i}.md" for i in range(1, n + 1))})

    def test_how_the_command_and_the_chat_are_named(self):
        table = {"roles": {"lead": {"default": True}, "builder": {}}}
        kit = self.top / "tools/kit/kit.py"
        with mock.patch.object(common, "kit_cmd", return_value=["py", "-I", "-X", "utf8", str(kit)]), mock.patch("engine.fake.OWN", {"generated": [".agents/"]}):
            self.view()
            self.assertIn("-X utf8 tools/kit/kit.py tick once`", self.page())
            self.assertNotIn("with the agent", self.page())
            for own, name in ((table["roles"], "lead"), ({}, "coordinator")):
                self.put(".kit/kit.json", {"engine": "fake", "roles": own})
                self.put(f".agents/{name}.md", "x")
                self.view()
                self.assertIn(f"with the agent `{name}`", self.page())


if __name__ == "__main__":
    unittest.main()
