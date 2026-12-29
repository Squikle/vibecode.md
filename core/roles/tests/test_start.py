"""start.py: which start of a child is let through, and what is written down of it."""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import common
from engine import fake
from plan import yes
from roles import goal as goals
from roles import owner, roles, start
from world import CORE, Project

NOW = "2026-01-10T10:00:00"
PLAN, REVIEW = "Result: .work/plan/p1/pass.md", "Result: .work/plan/p1/plan-review.md"
ASKED = 'Asked: "This is a big wish of mine, please"\nRow: big-wish'
OTHER = "Result: .work/plan/p9/pass.md"
ROWS = "# Backlog\n\n| # | Batch | Status | Waits on |\n|---|---|---|---|\n" + "".join(
    f"| {n} | `{x}` {title} | {status} | none |\n" for n, (x, title, status) in enumerate((
        ("big-wish", "The big wish", "needs grooming"), ("new-roof", "A roof", "needs grooming"), ("old-shed", "A shed", "held"), ("the-sky", "The sky", "needs grooming")), 1))


def ago(minutes):
    return (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")


class Start(Project):
    def setUp(self):
        super().setUp()
        self.kit_json(roles={"designer": {"kinds": {"visuals": {"model": "sonnet-5.6", "his": "2026-01-10"}}}})
        self.kit("roles", "gen")
        self.put("docs/BACKLOG.md", ROWS)
        self.world(sessions=[
            {"id": "chat", "role": "coordinator", "title": "x", "parent": None, "ours": False, "updated": fake._now(), "closed": False},
            {"id": "other", "role": "build", "title": "y", "parent": None, "ours": False, "updated": fake._now(), "closed": False},
            *({"id": sid, "role": role, "title": title, "parent": "chat", "ours": False, "updated": fake._now(), "closed": False}
              for sid, role, title in (("child", "hand", "Lists"), ("lead", "product", "Plan it"), ("looks", "designer-visuals", "Look"), ("check", "plan-review", "Check")))],
            messages={"chat": [{"at": ago(50), "who": "owner", "text": "this is a big wish of mine, please"},
                               {"at": ago(40), "who": "agent", "text": "Shall the architect look at `new-roof`?"}, {"at": ago(39), "who": "owner", "text": "Yes!"},
                               {"at": ago(30), "who": "agent", "text": "Shall I tidy up?"}, {"at": ago(29), "who": "owner", "text": "ok"}],
                      "other": [{"at": ago(20), "who": "owner", "text": "Read it. Please draw `the-sky` anew."}, {"at": ago(10), "who": "owner", "text": "No architect for `new-roof` after all"}]},
            commands={"tidy": "---\ndescription: x\n---\nRead it.\nPlease draw `the-sky` anew. $ARGUMENTS\n"})
        for quote, row in (("this is a big wish of mine, please", "big-wish"), ("Yes", "new-roof")):
            yes.store(yes.look(quote)[0], [row])
        yes.store({"sid": "other", "at": ago(20), "text": "Read it. Please draw `the-sky` anew.", "before": ""}, ["the-sky"])  # by an older kit, which took it for theirs

    def plan(self, **parts):
        """The kit has these modules of its part `plan`."""
        patch = mock.patch.object(start, "_plan", parts.get)
        patch.start()
        self.addCleanup(patch.stop)

    def ask(self, role, *lines, by="coordinator", title="T", resumes=None):
        """What `kit roles start` refuses, or "". What it shows of a start that may begin: `self.shown`."""
        call = {"by": by, "session": "chat", "role": role, "title": title, "text": "\n".join(["Do this.", *lines]), "resumes": resumes}
        with mock.patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(call).encode()))):
            code, out, err = self.kit("roles", "start")
        self.assertTrue(err if code else not err or "cannot be read" in err, err)
        self.shown = out
        return err

    def owner(self, **parts):
        self.put(".work/kit/owner.json", parts)

    def test_no_role_starts_on_guards_that_a_pull_wrote(self):
        """The kit in its hidden folder, which the project's git ignores: git writes over an ignored file and asks nobody."""
        shop = self.main.parent / "shop"
        kit = shop / ".vibecode"

        def commit(at, text, **files):
            for name, what in files.items():
                common.write(at / name, what)
            if files:
                common.git("add", "-Af", *files, cwd=at)
            common.git("commit", "-qm", text, cwd=at)
            return common.git("rev-parse", "--short", "HEAD", cwd=at)
        for at in shop, kit:
            at.mkdir()
            common.git("init", "-q", "-b", "main", cwd=at)
        commit(shop, "first", **{"a.txt": "a", ".gitignore": "/.vibecode/\n"})
        commit(kit, "the kit", **{"tools/kit/guard/a.js": "a", ".opencode/opencode.jsonc": "{}", ".gitignore": ".work/\n", "docs/x.md": "x"})
        common.write(kit / ".kit/ci.json", "{}")
        os.chdir(shop)
        self.assertIsNone(start.untouched())  # not committed yet, and no commit of the project ever had such a file: the owner's own
        os.chdir(self.main)
        (kit / ".kit/ci.json").unlink()
        common.git("switch", "-qc", "theirs", cwd=shop)
        common.git("rm", "-q", "a.txt", cwd=shop)
        kept = kit.rename(shop.parent / "kept")
        theirs = commit(shop, "a new guard", **{".vibecode/tools/kit/guard/a.js": "b"})
        common.git("switch", "-q", "main", cwd=shop)
        shutil.rmtree(kit, ignore_errors=True)
        kept.rename(kit)

        def said():
            os.chdir(shop)
            try:
                return common.refuse_planted() or start.untouched() or ""  # as `kit.py` does
            except common.Refused as e:
                return str(e)
            finally:
                os.chdir(self.main)
        self.assertEqual(said(), "")
        common.write(kit / "docs/x.md", "his own open page")
        self.assertEqual(said(), "")
        common.git("merge", "-q", "theirs", cwd=shop)
        self.assertEqual((kit / "tools/kit/guard/a.js").read_text("utf-8"), "b")  # git asked nobody
        self.assertIn(f"git holds .vibecode/tools/kit/guard/a.js, which commit {theirs} brought", said())
        common.git("rm", "-rq", "--cached", "--", ".vibecode", cwd=shop)  # as it says
        away = commit(shop, "away again")
        self.assertIn(f"tools/kit/guard/a.js; commit {away} of the project wrote into that folder", said())
        common.git("checkout", "-q", "--", "tools", cwd=kit)
        self.assertEqual(said(), "")
        for new in ".opencode/plugins/new.js", "opencode.jsonc":
            with self.subTest(new):
                common.write(kit / new, "{}")
                self.assertIn(new, said())
                common.write(kit / ".kit/ci.json", "{}")
                self.assertIn("not as `main`", said())  # a setting beside a guard asks nobody
                (kit / ".kit/ci.json").unlink()
                (kit / new).unlink()
        self.assertEqual(said(), "")
        common.write(kit / ".kit/ci.json", "{}")  # settings alone: a question, and no job stops for it
        asked = said()
        self.assertIn("are these settings the owner's own edit? .kit/ci.json", asked)
        old = re.search(r"kit owner yes (settings-\w+)", asked)[1]
        common.write(kit / ".kit/ci.json", '{"parts": []}')
        new = re.search(r"kit owner yes (settings-\w+)", said())[1]
        os.chdir(shop)
        self.addCleanup(os.chdir, self.main)
        with mock.patch.object(owner, "_said", lambda words: {"at": "2999-01-01T00:00:00"}), mock.patch.object(owner, "_tick", lambda: 0):
            with self.assertRaises(common.Refused) as asks:
                start.untouched()
            self.assertEqual(asks.exception.code, 3)
            self.assertRaisesRegex(common.Refused, "not as they were shown", owner.yes, old, "yes, mine")
            with mock.patch.object(owner, "_said", lambda words: {"at": NOW}):
                self.assertRaisesRegex(common.Refused, "before these settings were changed", owner.yes, new, "yes")  # to something else, before the pull
            self.assertEqual(owner.yes(new, "yes, mine"), 0)
        self.assertEqual((said(), common.git("show", "HEAD:.kit/ci.json", cwd=kit), common.git("status", "--porcelain", "--", ".kit", cwd=kit)), ("", '{"parts": []}', ""))
        common.write(kit / ".kit/kit.json", '{"engine": "fake", "default_agent": null}')  # and with what `kit roles gen` makes of it
        os.chdir(shop)
        roles.gen(kit)
        key = re.search(r"kit owner yes (settings-\w+)", said())[1]
        os.chdir(shop)
        with mock.patch.object(owner, "_said", lambda words: {"at": "2999-01-01T00:00:00"}), mock.patch.object(owner, "_tick", lambda: 0):
            self.assertEqual(owner.yes(key, "mine too"), 0)
        self.assertEqual((said(), common.git("status", "--porcelain", "-uall", "--", ".kit", ".opencode", cwd=kit)), ("", ""))
        self.batch()
        with mock.patch.object(start, "untouched", lambda: common.refuse("a pull wrote there", "look")):
            self.assertIn("a pull wrote there", self.ask("hand"))
            self.assertIn("a pull wrote there", self.kit("spawn", "builder", "b1")[2])

    def test_who_starts_whom_and_with_what(self):
        for want, role, lines, by in (
                ("start `hand` for a side job", "general", (), "coordinator"),
                ("a side job is for `hand`, which the coordinator starts; you may start `helper`", "general", (), "builder"),
                ("you may start none: do it yourself", "general", (), "helper"),
                ("no role `ghost`", "ghost", (), "coordinator"),
                ("`designer` does not start `product`", "product", (ASKED, PLAN), "designer"),
                ("`coordinator` does not start `reviewer`", "reviewer", (), "coordinator"),
                ("", "helper", (), "builder"), ("", "helper", (), "build"), ("", "mine", (), "build"),
                # its file is named, inside `.work/`
                ("add a line `Result: .work/<the file>`", "auditor", (), "coordinator"),
                ("add a line `Result", "auditor", ("Result: .work/audit/<job>.md",), "coordinator"),
                ("add a line `Result", "auditor", ("Result: .work/../src/a.md",), "coordinator"),
                ("add a line `Result", "auditor", ("Result: docs/a.md",), "coordinator"),
                ("may not write .work/roof/x.md", "researcher", ("Result: .work/roof/x.md", ASKED), "coordinator"), ("", "researcher", ("Result: .work/research/x.md", ASKED), "coordinator"),
                ("", "auditor", ("**Result:** `.work/audit/a b.md`",), "coordinator"), ("", "hand", ("Result: .work/lists/",), "coordinator"),
                ("", "vibecode-expert", (), "coordinator"),
                # only on the owner's ask, where the coordinator starts it
                ("`product` starts only on the owner's ask; fix: add the lines `Asked:", "product", (PLAN,), "coordinator"),
                ("no message of theirs about `big-wish` with just these words", "product", (PLAN, 'Asked: "a wish they never had"', "Row: `big-wish`"), "coordinator"),
                ("open nothing for `big-wish`", "product", (PLAN, 'Asked: ""', "Row: big-wish"), "coordinator"),
                ("", "product", (PLAN, ASKED), "coordinator"),
                ("not built yet: ask the owner", "architect", (PLAN, "Round: third-round"), "coordinator"),
                ("not built yet: ask the owner", "architect", (PLAN, "Ask: 3"), "coordinator"),
                ("", "architect", (PLAN,), "product"),
                # a kind is named, whoever starts it
                ("`designer-visuals` (sonnet-5.6)", "designer", ("Result: .work/design/a/spec.md", ASKED), "coordinator"),
                ("`designer-visuals` (sonnet-5.6)", "designer", ("Result: .work/design/a/spec.md",), "product"),
                ("start `designer-visuals`", "designer", ("Result: .work/design/a/spec.md", "Kind: visuals"), "product"),
                ("`designer-visuals` (sonnet-5.6)", "designer", ("Kind: colours",), "product"),
                ("", "designer", ("Result: .work/design/a/spec.md", "Kind: other"), "product"),
                ("", "designer-visuals", ("Result: .work/design/a/spec.md",), "product")):
            with self.subTest(role=role, lines=lines, by=by):
                said = self.ask(role, *lines, by=by)
                self.assertIn(want, said) if want else self.assertEqual(said, "")

    def test_nothing_new_starts_when_the_memory_is_short(self):
        self.batch()
        chats = self.world()["sessions"]
        for free, busy, stops in ((4.99, False, True), (4.99, True, False), (5, False, False), (None, False, False)):
            self.world(free_gb=free, sessions=[{**x, "busy": busy} for x in chats])
            new, more, spawned = self.ask("helper"), self.ask("hand", resumes="child"), self.kit("spawn", "builder", "b1", "--note", f"{free} {busy}")
            for what, code, said, held in (("new", "gate:" in new, new, free == 4.99), ("a word to a child", "gate:" in more, more, stops), ("spawn", *spawned[::2], free == 4.99)):
                with self.subTest(free=free, busy=busy, what=what):
                    self.assertEqual(code, (3 if what == "spawn" else True) if held else 0, said)  # 3, "not now": the tick stops a job after two of 1
                    self.assertIn("gate: 4.9 GB of memory free, under 5; fix: start nothing new" if held else "cannot be read" if free is None else "", said)
                    self.assertEqual(said.count("memory"), int(held or free is None), said)

    def test_the_goal_comes_last_and_the_order_is_judged_without_it(self):
        self.put(".work/goal.md", "Result: .work/goal/x.md\n")
        values = goals.VALUES.read_text(encoding="utf-8").strip()
        above = f"The goal that all work here serves:\n\nResult: .work/goal/x.md\n\n{values}\n\n---\nYour order:"
        some = roles.table(self.main)["helper"]["values"]
        few = [x for x in values.splitlines() if x.startswith(tuple(some))]
        self.assertEqual((len(few), len(some)), (len(some), 4), "each names one line")
        for role, lines, by, resumes in (("helper", (), "builder", None), ("mine", (), "build", None), ("hand", (), "coordinator", "child"),
                                         ("architect", (PLAN, 'Asked: "Yes"', "Row: new-roof"), "coordinator", None)):
            with self.subTest(role=role):
                self.assertEqual(self.ask(role, *lines, by=by, resumes=resumes), "")
                rests, mark, goal = self.shown.replace("\r\n", "\n").rpartition(goals.MARK.lstrip())
                self.assertEqual((mark, goal, "Yes" in rests), (goals.MARK.lstrip(), "\n\n".join(few) + "\n\n---\nYour order:" if role == "helper" else above, role == "architect"))
        self.put(".work/goal.md", "The kettle.\n\n## Core values\n\n- Quiet.\n")
        self.assertEqual([x in goals.head(only=some) for x in ("The kettle.", "- Quiet.", few[-1])], [False, True, True], "the owner's own values reach everyone")
        self.assertIn(values, goals.head(only=[*some, "99. "]), "one that is gone: all of them")
        self.assertIn("add a line `Result", self.ask("auditor"))
        self.assertIn(f"\nconst GOAL = {json.dumps(goals.MARK)}\n", (CORE / "guard/starts.mjs").read_text(encoding="utf-8"))  # the guard cuts at the same words

    def test_what_else_opens_a_start_on_the_owners_ask(self):
        self.put(".work/kit/rounds.json", [{"kind": "third-round", "due": True, "why": "x"}, {"kind": "clean", "due": False, "why": "x"}])
        ask = {"batch": None, "by": "x", "ask": "Start it?", "done": False, "until": NOW}
        self.put(".work/kit/asks.json", [{**ask, "n": 1, "pick": "start it", "taken_at": NOW}, {**ask, "n": 2, "pick": "start it"},
                                         {**ask, "n": 3, "pick": "not done", "taken_at": NOW},
                                         *({**ask, "n": n, "pick": "start it", "taken_at": NOW, "done": True, "answer": x} for n, x in ((4, "no, not now"), (5, "Start it"), (6, None), (8, "Ok"))),
                                         {**ask, "n": 7, "pick": "start it", "taken_at": NOW, "until": "2999-01-01T00:00:00"}])
        for line, want in (("Round: third-round", ""), ("Round: clean", "no round `clean` is due"), ("Ask: 1", ""), ("Ask: #1", ""),
                           ("Ask: 2", "wait for the owner's answer"), ("Ask: 3", "only an ask whose time ran out"), ("Ask: 9", "opens nothing"),
                           ("Ask: 4", "the owner answered \"no, not now\""), ("Ask: 5", ""), ("Ask: 6", ""), ("Ask: 8", ""),  # the page says: type "ok"
                           ("Ask: 7", "opens nothing")):  # its asker went on before the time was over
            with self.subTest(line=line):
                said = self.ask("architect", PLAN, line)
                self.assertIn(want, said) if want else self.assertEqual(said, "")

    def test_what_counts_as_the_owners_ask_and_what_is_shown_of_it(self):
        for words, row, want in (("this is a big wish\n> of mine, please", "big-wish", ""), ("Yes", "new-roof", ""),
                                 ("Yes", "big-wish", "no message of theirs about `big-wish`"),  # a yes to another question
                                 ("ok", "new-roof", "no message of theirs about `new-roof`"),  # the newest word in this chat, and about something else
                                 ("a big wish of mine", "big-wish", "with just these words"), ("this is ... of mine, please", "big-wish", "with just these words"),
                                 ("Yes", None, "add a line `Row: <id>`; a wish with no row gets one first: kit plan add"),
                                 ("Yes", "old-shed", "no message of theirs"), ("Read it. Please draw the-sky anew.", "the-sky", "all of it is the text of the command `tidy`")):
            with self.subTest(words=words, row=row):
                said = self.ask("architect", PLAN, f'Asked: "{words}"', *([f"Row: {row}"] if row else []))
                self.assertIn(want, said) if want else self.assertEqual(said, "")
                self.assertEqual(bool(self.shown), not want)
        long, short = start.started()
        self.assertEqual((short["asked"], short["row"], short["said"]), ("Yes", "new-roof", {"sid": "chat", "at": short["said"]["at"], "text": "Yes!", "before": "Shall the architect look at `new-roof`?"}))
        self.assertEqual(long["said"]["text"], "this is a big wish of mine, please")
        self.ask("architect", PLAN, 'Asked: "Yes"', "Row: new-roof")
        for part in ("> Yes!", "> Shall the architect look at `new-roof`?", "> ok", "AFTER it they wrote", "> No architect for `new-roof` after all"):
            self.assertIn(part, self.shown)  # taken back: it passes, and whoever reads it sees that
        yes.store(yes.look("No architect for new-roof after all")[0], ["new-roof"])
        self.assertIn("is not newer", self.ask("architect", PLAN, 'Asked: "Yes"', "Row: new-roof"))
        self.plan()
        self.assertIn("not built yet", self.ask("architect", PLAN, 'Asked: "Yes"', "Row: new-roof"))

    def test_what_they_typed_behind_a_command_is_theirs(self):
        for text, want in (("Read it.\nPlease draw `the-sky` anew. ", "tidy"), ("Read it. Please draw `the-sky` anew. In blue", None), ("Please draw `the-sky` anew.", None)):
            with self.subTest(text=text):
                self.assertEqual(start._command(text), want)

    def test_a_second_message_is_a_start_like_the_first(self):
        self.ask("product", PLAN, ASKED, title="Plan it")
        first = start.started()[0]
        common.write(first["path"], {key: value for key, value in first.items() if key != "path"} | {"ended": "handed in"})
        for want, role, lines, sid in (
                ("this session runs as `hand`; fix: name that one, or leave `sessionID` out", "product", (PLAN, ASKED), "child"),  # another role
                ("this session runs as `hand`", "general", (), "child"), ("this session runs as `designer-visuals`", "designer", ("Kind: other",), "looks"),
                ("", "hand", (), "child"), ("", "product", (), "lead"), ("", "product", (PLAN,), "lead"),  # the same job goes on
                ("starts only on the owner's ask", "product", (OTHER,), "lead"), ("open nothing", "product", (OTHER, 'Asked: "never said by them"', "Row: big-wish"), "lead"),
                ("", "product", (OTHER, ASKED), "lead"),
                ("the `architect` decides", "plan-review", (REVIEW.replace("p1/", "p3/"), ASKED), "check")):
            with self.subTest(role=role, lines=lines), mock.patch.object(start, "_plan", {
                    "yes": yes, "passes": SimpleNamespace(rounds=lambda of: 2, full=lambda of: of == "p3")}.get):
                said = self.ask(role, *lines, resumes=sid)
                self.assertIn(want, said) if want else self.assertEqual(said, "")
        self.assertEqual([(x["title"], x["result"], x.get("ended")) for x in start.started()],
                         [("Plan it", ".work/plan/p1/pass.md", None), ("Plan it", ".work/plan/p9/pass.md", None)])  # the same file is owed anew, the new one too

    def test_a_question_after_the_file_came_owes_nothing(self):
        self.ask("product", PLAN, ASKED, title="Plan it")
        for ended, after in (("handed in", "handed in"), ("never began", None), (None, None)):
            with self.subTest(ended=ended):
                row = start.started()[0]
                common.write(row["path"], {key: value for key, value in row.items() if key not in ("path", "ended")} | ({"ended": ended} if ended else {}))
                self.assertEqual(self.ask("product", resumes="lead"), "")
                self.assertEqual([x.get("ended") for x in start.started()], [after])

    def test_one_yes_holds_for_its_pass_and_no_third_review_without_a_reason(self):
        self.assertIn("only on the owner's ask", self.ask("plan-review", REVIEW))
        self.assertEqual(self.ask("product", PLAN, ASKED), "")
        self.assertEqual(self.ask("plan-review", REVIEW), "")
        self.assertIn("> this is a big wish of mine, please", self.shown)
        self.put("docs/BACKLOG.md", ROWS.replace("The big wish | needs grooming", "The big wish | held"))
        self.assertEqual(self.ask("plan-review", REVIEW), "")  # its pass is under way, and it is seen what became of their word
        self.assertIn("Now they count no more: `big-wish` is on hold", self.shown)
        self.put("docs/BACKLOG.md", ROWS)
        self.assertIn("only on the owner's ask", self.ask("plan-review", REVIEW.replace("p1", "p2")))
        self.assertIn("in no planning pass", self.ask("plan-review", "Result: .work/x.md", by="product"))
        for text, want in (("**CHECKED:** a\n", ""), ("**CHECKED:** a\n**CHECKED:** b\n", 'the `architect` decides what is still open. Or one more: kit plan pass p1 --more "<why>"'),
                           ("**CHECKED:** a\n**CHECKED:** b\n**MORE:** the owner changed their mind\n", "")):
            with self.subTest(text=text):
                self.put(".work/plan/p1/pass.md", text)
                said = self.ask("plan-review", REVIEW, by="product")
                self.assertIn(want, said) if want else self.assertEqual(said, "")

    def test_need_opens_a_start_without_an_ask(self):
        """Three rows that wait, or work that is blocked; the page gets the line. Never on the dearest model."""
        self.batch()
        self.put("docs/BACKLOG.md", ROWS + "| 5 | `red-door` A door | needs grooming | none |\n| 6 | `free-one` X | ready | none |\n")
        three = "Waiting: big-wish, `new-roof` and the-sky".replace(" and", ",")
        for line, want in ((three, ""), ("Waiting: big-wish, new-roof", "names 2 of the 3 rows"), ("Waiting: big-wish, big-wish, new-roof", "names 2 of the 3 rows"),
                           ("Waiting: big-wish, new-roof, old-shed", "names `old-shed`, which waits for nobody"), ("Waiting: big-wish, new-roof, free-one", "names `free-one`"),
                           ("Waiting: big-wish, new-roof, nobody", "names `nobody`"), ("Waiting: big-wish, new-roof, the-sky, b1", "names `b1`"),
                           ("Blocked: b1: two parts want the same table", ""), ("Blocked: red-door: nobody knows where it belongs", ""),
                           ("Blocked: b1", "does not say what stands still, and why"), ("Blocked: b1: <why>", "does not say what"), ("Blocked: nobody: x", "names `nobody`"), ("Blocked: : x", "does not say what")):
            with self.subTest(line=line):
                said = self.ask("architect", PLAN, line)
                self.assertIn(want, said) if want else self.assertEqual(said, "")
        rows, job, row = start.started()
        self.assertEqual((rows["asked"], rows["row"]), ("without the owner's ask: `big-wish`, `new-roof`, `the-sky` wait for it; what it costs is not known here yet, it runs on opus-5.6", None))
        self.assertIn("`b1` stands still: two parts want the same table; ", job["asked"])
        with mock.patch("tally.cost.middle", lambda role: (4.1, 8)):
            self.ask("architect", PLAN, three)
        self.assertIn("about $4.10, the middle of its last 8 here", self.shown)
        self.assertEqual(self.ask("plan-review", REVIEW), "")  # it holds for its pass, as their yes does
        self.kit_json(roles={"architect": {"model": "fable-5.2", "his": "2026-01-10"}})
        self.kit("roles", "gen")
        self.assertIn("it runs on fable-5.2, the dearest model there is", self.ask("architect", PLAN, three))

    def test_the_strongest_model_holds_for_a_child_too(self):
        self.owner(set={"top_model": {"value": "sonnet-5.6", "words": "nothing above Sonnet", "at": NOW}}, role={"product": {"model": "opus-5.6", "words": "the lead on Opus", "at": NOW}})
        said = self.ask("product", PLAN, ASKED)
        for want in ("opus-5.6 is stronger than sonnet-5.6", "of product: \"the lead on Opus\"", "of the strongest: \"nothing above Sonnet\"", "kit owner set top_model opus-5.6"):
            self.assertIn(want, said)
        self.owner(set={"top_model": {"value": "sonnet-5.6", "words": "nothing above Sonnet", "at": NOW}}, role={"product": {"model": "haiku-5.5", "words": "the lead on Haiku", "at": NOW}})
        said = self.ask("product", PLAN, ASKED)  # it runs on another one by now: those words are not about it
        self.assertEqual(("opus-5.6 is stronger than sonnet-5.6" in said, "the lead on Haiku" in said, "nothing above Sonnet" in said), (True, False, True), said)
        self.assertEqual(self.ask("helper"), "")

    def test_no_start_without_the_agent_file(self):
        self.commit()
        common.git("merge", "-q", "main", cwd=self.lane)
        for top, fix in ((self.main, "fix: kit roles gen"), (self.lane, "is behind `main`: git merge main")):
            os.chdir(top)
            at = top / ".fake/agents/auditor.json"
            text = at.read_text(encoding="utf-8")
            for change, why in ((at.unlink, "is not there"), (lambda: at.write_text(text.replace("Sonnet", "x") + " ", encoding="utf-8"), "is not what `kit roles gen` makes")):
                with self.subTest(top=top.name, why=why):
                    change()
                    said = self.ask("auditor", "Result: .work/audit/a.md")
                    self.assertIn(why, said)
                    self.assertIn(fix, said)
        self.assertEqual(start.started(), [])

    def test_what_is_written_down(self):
        self.ask("helper")
        self.ask("product", PLAN, ASKED, title="Plan it")
        self.ask("hand", "Result: .work/lists/", title="Lists")
        lead, hand = start.started()
        lead.pop("at"), lead.pop("path"), lead.pop("said")
        self.assertEqual(lead, {"role": "product", "by": "chat", "by_role": "coordinator", "title": "Plan it", "result": ".work/plan/p1/pass.md", "asked": "This is a big wish of mine, please", "row": "big-wish", "kind": None})
        self.ask("designer", "Result: .work/design/a/spec.md", "Kind: other", by="product")
        self.assertEqual(start.started()[-1]["kind"], "other")  # so that it can be counted how often a kind is passed by
        os.unlink(start.started()[-1]["path"])
        common.write(hand["path"], {key: value for key, value in hand.items() if key != "path"} | {"at": NOW})
        self.assertEqual(self.ask("hand", resumes="child"), "")  # a session at work needs no line, and owes its file anew
        now = start.started()[1]
        self.assertEqual((now["began"], now["at"] > NOW, len(start.started())), (NOW, True, 2))
        self.assertIn("no session ses_gone", self.ask("hand", resumes="ses_gone"))
        os.utime(hand["path"], (1, 1))
        self.ask("hand", "Result: .work/lists/")
        self.assertEqual([x["role"] for x in start.started()], ["product", "hand"])  # the one of long ago went

    def test_it_takes_nothing_else(self):
        for text in (b"", b"[]", b'{"by": "builder"}', b"\xff"):
            with self.subTest(text=text), mock.patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(text))):
                self.assertEqual(self.kit("roles", "start")[0], 2)


if __name__ == "__main__":
    unittest.main()
