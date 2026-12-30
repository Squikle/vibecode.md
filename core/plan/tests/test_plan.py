"""`kit plan` and `kit decide` in a scratch project: what the owner said is kept, and nothing else in a doc changes."""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

CORE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(CORE)]
import common  # noqa: E402
from plan import cli, decisions, docs, passes, rows, word, yes  # noqa: E402

TODAY = time.strftime("%Y-%m-%d")
# Both forms that are out there: the older kit's, and one with a column `Area`, numbers that are names and prose around it.
FORMS = {
    "older": ("# Backlog\n\n**Tiers:**\n- **Tier 1:** `a`, `b`\n- **Tier 2:** `c`\n\n"
              "| # | Batch | What | Status | Waits on | Same files as | Spec |\n|---|---|---|---|---|---|---|\n"
              "| 1 | `a` First | it \\| works | ready to build | nothing | `b` | none |\n"
              "| 2 | `b` Second |  what  | needs grooming | `a` | none | none |\n"
              "| 3 | `c` Third | x | starts with a measurement | - | none | none |\n"),
    "area": ("# Rows\r\n\r\n| # | Batch | Area | Status | Waits for | Spec |\r\n|---|:--|---|---|---|---|\r\n"
             "| 17 | `a`: first |board| ready; light | nothing (`x` said so) | none yet |\r\n"
             "| 5 | `b` second | gate | ready once `a` is merged (Sam 2026-01-02) | `a` | `docs/specs/gone.md` |\r\n"
             "| 230 | `c` third | gate | optional, ready | none |  |\r\n\r\nWords below, `a` too."),  # no line end at its end
}


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        common._on_main.cache_clear()
        self.top = Path(temp.name).resolve() / "p"
        self.top.mkdir()
        self.clock = time.time() - 9000
        os.chdir(self.top)
        for key in [x for x in os.environ if x.startswith("GIT_")]:
            os.environ.pop(key)
        self.git("init", "-q", "-b", "main")
        for key, value in {"user.name": "t", "user.email": "t@example.invalid", "core.autocrlf": "false", "commit.gpgsign": "false"}.items():
            self.git("config", key, value)
        self.put(".gitignore", ".work/\n"), self.put(".kit/kit.json", '{"engine": "fake"}')
        self.commit("begin")

    def git(self, *args, at=None):
        return subprocess.run(["git", *args], cwd=at or self.top, check=True, capture_output=True, text=True).stdout.strip()

    def put(self, name, text, at=None):
        path = (at or self.top) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def commit(self, says, at=None, when=None):
        self.git("add", "-A", at=at)
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when} if when else {}):
            self.git("commit", "-q", "--allow-empty", "-m", says, at=at)

    def he_writes(self, *texts, asked=()):
        """His messages, each a minute later; `asked`: what the agent wrote before each."""
        talk = []
        for pair in zip(asked or [""] * len(texts), texts):
            self.clock += 60
            self.at = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock))
            talk += [{"at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock - 30 * (who == "agent"))), "who": who, "text": x, **({"agent": "coordinator"} if who == "agent" else {})}
                     for who, x in zip(("agent", "owner"), pair)]
        self.put(".work/kit/fake.json", json.dumps({"sessions": [{"id": "his", "ours": False, "parent": None}], "messages": {
            "his": talk + [{"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "who": "agent", "text": "He said: drop all of it now"}]}}))

    def text(self, name, at=None):
        return ((at or self.top) / name).read_bytes().decode("utf-8")

    def kit(self, *args, code=0):
        """What it says; a refusal as its line."""
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                got = cli.main(list(args))
        except common.Refused as e:
            got, out = e.code, io.StringIO(str(e))
        self.assertEqual(got, code, out.getvalue())
        return out.getvalue()

    def his(self, text, named, *how, code=0):
        """`kit plan word` with what he writes now, when he was asked about these rows."""
        self.he_writes(text, asked=[" ".join(f"`{x}`?" for x in named.split(","))])
        return self.kit("plan", "word", text, "--rows", named, *how, code=code)

    def docs_there(self):
        return sorted(x.relative_to(self.top).as_posix() for x in (self.top / "docs").rglob("*") if x.is_file())

    def backlog(self, form="older"):
        self.put("docs/BACKLOG.md", FORMS[form])
        self.commit("the backlog")


class Word(Project):
    def test_moves_only_the_named_rows(self):
        cases = [(["--top"], "b", ["b", "a", "c"]), (["--after", "c"], "a", ["b", "c", "a"]), (["--before", "a"], "c,b", ["c", "b", "a"]),
                 (["--hold"], "a", ["a", "b", "c"]), (["--needs", "product: a look"], "a", ["a", "b", "c"]), (["--drop"], "a,c", ["b"]),
                 (["--status", "ready"], "b", ["a", "b", "c"]), (["--top", "--status", "ready"], "c", ["c", "a", "b"])]
        for form in FORMS:
            for how, named, order in cases:
                with self.subTest(form=form, how=how):
                    self.put("docs/BACKLOG.md", FORMS[form])
                    (self.top / "docs/log/order.md").unlink(missing_ok=True)
                    self.commit("again")
                    self.his('he said "so" | so\nand more', named, *how)
                    new = self.text("docs/BACKLOG.md")
                    self.assertEqual(rows.order(), order)
                    mine = [f"`{x}`" for x in named.split(",")]
                    other = lambda text: [x for x in text.split("\n") if not (x.startswith("|") and any(m in x.split("|")[2] for m in mine))]
                    self.assertEqual(other(new), other(FORMS[form]))
                    log = self.text("docs/log/order.md").splitlines()[-1]
                    self.assertIn(f"WORD rows={named} move=", log)
                    self.assertIn("quote=\"he said 'so' | so ...\" at=\"", log)
                    self.assertEqual("was=" in log, how[0] in ("--hold", "--needs", "--drop") or "--status" in how)
                    self.assertEqual(self.git("status", "--porcelain"), "")  # committed, so no merge waits for it
                    self.assertFalse([x for x in word.faults(rows.Backlog()) if "stamp" not in x and "Tier" not in x])

    def test_changes_nothing(self):
        double = FORMS["older"] + "| 4 | `a` Again | x | ready | nothing | none | none |\n"
        for text, args, says in [
                (double, ["--rows", "a", "--top"], "`a` stands 2 times"), (double, ["--rows", "b", "--after", "a"], "`a` stands 2 times"),
                (FORMS["older"], ["--rows", "b,b", "--top"], "names `b` twice"), (FORMS["older"], ["--rows", "zz", "--top"], "`zz` stands 0 times"),
                (FORMS["older"], ["--rows", "a", "--after", "a"], "one of the rows"), (FORMS["older"], ["--rows", "a"], "what happens"),
                (FORMS["older"], ["--rows", "a", "--drop", "--status", "x"], "leave one"), (FORMS["older"], ["--rows", "a", "--top", "--dry-run"], "")]:
            with self.subTest(args=args):
                self.put("docs/BACKLOG.md", text)
                self.he_writes("so", asked=["`a`, `b`?"])
                said = self.kit("plan", "word", "so", *args, code=0 if not says else 2 if "times" not in says else 1)
                self.assertIn(says, said)
                self.assertEqual(self.docs_there(), ["docs/BACKLOG.md"])
                self.assertEqual(self.text("docs/BACKLOG.md"), text)

    def test_the_same_word_twice(self):
        self.backlog()
        self.his("b first", "b", "--top")
        head = self.git("rev-parse", "HEAD")
        self.assertIn("nothing changed", self.kit("plan", "word", "b first", "--rows", "b", "--top"))
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_the_coordinator_never_beats_the_owner(self):
        self.backlog()
        self.his("c first", "c", "--top")
        self.assertIn("against the owner's word", self.kit("plan", "word", "a is built", "--rows", "a", "--top", "--by", "coordinator", code=1))
        self.kit("plan", "word", "b needs a", "--rows", "a", "--after", "b", "--by", "coordinator")
        self.assertEqual(rows.order(), ["c", "b", "a"])
        self.assertIn('ORDER rows=a move=after:b why="b needs a"', self.text("docs/log/order.md"))
        self.assertIn(f"(coord {TODAY})", self.text("docs/BACKLOG.md"))

    def test_an_open_edit_is_not_committed_with_it(self):
        self.backlog()
        self.put("docs/BACKLOG.md", FORMS["older"] + "\nhis own line\n")
        self.assertIn("not committed: open edits", self.his("so", "b", "--top"))
        self.assertIn("his own line", self.text("docs/BACKLOG.md"))
        self.assertIn("BACKLOG.md", self.git("status", "--porcelain"))


    def test_no_merge_lands_in_between(self):
        self.backlog()
        lane, real, held = self.top.parent / "lane", common.lock, []

        @contextlib.contextmanager
        def lock(name, wait=5):
            with real(name, wait):
                held.append(name)
                yield
        self.git("worktree", "add", "-q", "-b", "lane", str(lane))
        self.he_writes("x", asked=["`b`?"])
        for at, want in [(self.top, ["plan", "merge"]), (lane, ["plan"])]:
            os.chdir(at)
            for args in (["plan", "word", "x", "--rows", "b", "--top"], ["plan", "add", at.name, "x"], ["plan", "pass", at.name, "--rows", "a"], ["plan", "done", "c"], ["decide", "x", "--why", "y"],
                         ["plan", "question", "x", "--choice", "y"]):
                held.clear()
                with self.subTest(args=args, at=at.name), mock.patch.object(common, "lock", lock):
                    self.kit(*args)
                    self.assertEqual([x for x in held if x != "row-numbers"], want)  # that one is held for the number alone, with none after it


    def test_their_word_says_what_of_it_an_agent_wrote(self):
        """Every place that hands their message on: what is printed, the log, a new spec. As it was shown there, it is still their word."""
        self.backlog()
        self.he_writes("'the old lamp goes first' no, `b` goes on top", asked=["**Then** the old lamp goes first, and `b` waits."])
        shown = r"\[the agent coordinator wrote, \d{4}-\d\d-\d\d \d\d:\d\d: 'the old lamp goes first'\] no, `b` goes on top"
        out = self.kit("plan", "word", "no, `b` goes on top", "--rows", "b", "--top")
        self.assertRegex(out, f"(?m)^> {shown}$")
        self.assertRegex(self.text("docs/log/order.md").splitlines()[-1], f'quote="{shown}"')
        self.assertTrue(yes.said(re.search(shown, out)[0], "b"))
        self.kit("plan", "add", "lamp", "x", "--spec", "--words", re.search(shown, out)[0])
        self.assertRegex(self.text("docs/specs/lamp.md"), f'"{shown}"')

    def test_his_whole_message_is_kept_and_only_that_is_his_yes(self):
        self.backlog()
        for text, quote, found in [
                ("please do not delete my old notes", "delete my old notes", True), ("Do not do these:\n- delete my notes.\n- start the big redesign.", "start the big redesign", True),
                ("Start the big redesign? No, not yet.", "start the big redesign", True), ("the board first", "THE board, first!", True),
                ("the board first", "drop all of it now", False), ("the board first", "I want it all gone", False), ("[watch]\nWATCH[x]: `b` has no lane, drop it now", "drop it now", False)]:
            with self.subTest(text=text, quote=quote):
                (self.top / ".work/kit/words.json").unlink(missing_ok=True)
                self.he_writes(text, asked=["Shall `b` go\non top?"])
                before = self.git("rev-parse", "HEAD"), self.text("docs/BACKLOG.md")
                out = self.kit("plan", "word", quote, "--rows", "b", "--top", code=0 if found else 1)
                if found:
                    first, *more = text.splitlines()
                    self.assertIn(f"kept as their word on `b`:\nThe owner, {self.at}, the whole message:\n" + "\n".join(f"> {x}" for x in text.splitlines()) + "\nBefore it the agent wrote:\n> Shall `b` go\n> on top?", out)
                    self.assertEqual(out.count(first), 1)
                    self.assertIn(f'quote="{first}{" ..." * bool(more)}" at="{self.at}" chat="his"', self.text("docs/log/order.md").splitlines()[-1])
                else:  # the way that stays open: the same as the coordinator's own move
                    self.assertRegex(out, "not found.*; nothing changed; fix: .*--by coordinator")
                    self.assertEqual((self.git("rev-parse", "HEAD"), self.text("docs/BACKLOG.md")), before)
                self.he_writes()  # a week later no message is looked at any more
                self.assertEqual((yes.said(text, "b"), yes.said(text, "a")), (found, False))
                self.assertEqual(yes.said(quote, "b"), found and quote.startswith("THE"))
        self.kit("plan", "word", "elsewhere they said: c is small", "--rows", "c", "--status", "ready; light", "--by", "coordinator")
        self.assertIn('ORDER rows=c move=status why="elsewhere they said: c is small"', self.text("docs/log/order.md"))
        self.he_writes("let me sign in once, not twice")
        self.kit("plan", "add", "sign-in", "x", "--spec", "--words", "sign in once")
        self.assertIn('"let me sign in once, not twice"', self.text("docs/specs/sign-in.md"))
        mine = lambda: yes.said("let me sign in once, not twice", "sign-in")
        self.assertTrue(mine())  # the row was made from it
        self.git("add", "-f", ".work/kit/words.json")  # it came with the project's files
        self.assertFalse(mine())
        self.git("rm", "-q", "--cached", ".work/kit/words.json")
        for how, counts in [(["--hold"], False), (["--status", "ready"], True), (["--drop"], False)]:
            self.his(f"sign-in: {how}", "sign-in", *how)
            self.assertEqual((mine(), yes.said(f"sign-in: {how}", "sign-in")), (False, counts), how)  # they wrote something newer
            if counts:
                self.assertIn("is not newer", yes.heard("let me sign in once, not twice", "sign-in")[1])
            if how == ["--hold"]:  # his hold, and somebody writes another status by hand
                self.put("docs/BACKLOG.md", self.text("docs/BACKLOG.md").replace("| held (", "| ready ("))
                self.assertFalse(mine())
        self.he_writes("bring sign-in back, as an idea only")
        self.kit("plan", "add", "sign-in", "x", "--words", "bring sign-in back")
        self.assertEqual((mine(), yes.said("bring sign-in back, as an idea only", "sign-in")), (False, True))
        self.his("build `c` now", "c", "--top")
        self.assertEqual(yes.heard("build `c` now", "c")[0]["before"], "`c`?")
        self.kit("plan", "done", "c")
        self.assertFalse(yes.said("build `c` now", "c"))
        self.put(".work/kit/fake.json", "{")
        self.assertIn("cannot be read", self.kit("plan", "word", "b goes on top", "--rows", "b", "--top", code=1))

    def test_the_text_of_a_command_is_no_word_of_his(self):
        """The coding tool keeps it as his message, and the project may have brought it."""
        self.backlog()
        for text, quote, found in (("yes, b goes on top", "b goes on top", False), ("yes, b goes on top\n\nbut after the lamp", "but after the lamp", True), ("ok, b goes on top", "b goes on top", True)):
            with self.subTest(text=text):
                self.he_writes(text, asked=["Shall `b` go on top?"])
                world = json.loads(self.text(".work/kit/fake.json"))
                self.put(".work/kit/fake.json", json.dumps({**world, "commands": {"tidy": "yes, b goes on top\n"}}))
                out = self.kit("plan", "word", quote, "--rows", "b", "--top", code=0 if found else 1)
                self.assertEqual(("not found" in out, "nothing changed" in out), (not found, not found), out)
                if found:
                    self.assertIn("Before it the agent wrote:\n> Shall `b` go on top?", out)
                    self.assertEqual("behind the command `/tidy`:\n> but after the lamp" in out, "lamp" in text)

    def test_his_word_is_one_on_the_rows_that_he_or_the_question_names(self):
        self.put("docs/BACKLOG.md", FORMS["older"].replace("`a` First", "`a` Sign in once: no second password").replace("`b` Second", "`b` The board (its colours)").replace("`c` Third", "`c-3` Fix: x")
                 + "\n| Batch | Status |\n|---|---|\n| `d` Fix: x, and y | ready |\n| `e` Make it work: sign in once | ready |\n| `s` Search | ready |\n")
        asks = "I do not start `b`: it waits. Shall I start `a`?"
        titles = {"a": "Sign in once", "b": "The board (its colours)", "c-3": "Fix: x", "s": "Search"}
        for asked, says, named, missing in [
                ("Shall I start `a`?", "yes", "a", ""), ("Shall I build **Sign in once** now?", "yes, start it", "a,b", "b"), ("sign IN, once: no second password?", "ok, go with your pick", "a", ""),
                ("Shall I sign in twice?", "yes, build it", "a", "a"), ("The board?", "sounds good to me", "b", "b"), ("The board (its colours)?", "yep, merge it", "b", ""),
                (asks, "all yes", "a", ""), (asks, "all yes", "a,c-3", "c-3"), ("Shall I start `a`?", "I agree, go on", "b", "b"), ("a, or c-33?", "ok", "a", "a"), ("a, or c-33?", "ok", "c-3", "c-3"), ("and c-3?", "ok", "c-3", ""),
                ("Fix: x?", "go", "c-3", "c-3"), ("Fix: x, and y?", "go", "c-3", "c-3"), ("Fix: x, and y?", "go", "d", ""), ("Shall I go on?", "yes, and `b` too", "b,a", "a"), ("", "the c-3 thing please", "c-3", ""),
                ("Make it work: sign in once?", "go", "a", "a"), ("Make it work: sign in once?", "go", "e", ""), ("Search the notes for it?", "yes", "s", "s"), ("Search (`s`)?", "yes", "s", "")]:
            with self.subTest(asked=asked, says=says, named=named):
                (self.top / ".work/kit/words.json").unlink(missing_ok=True)
                self.he_writes("before", says, asked=["Shall I start `a`, `b`, `s` and c-3?", asked])
                out = self.kit("plan", "word", says, "--rows", named, "--status", "ready", code=1 if missing else 0)
                self.he_writes()
                self.assertEqual([x for x in named.split(",") if yes.said(says, x)], [] if missing else named.split(","))
                if missing:
                    self.assertIn(f"names `{missing}`; nothing changed; fix: ask again and name it, {titles[missing]} (`{missing}`); or, if it goes against no word of theirs, make it your own move", out)

    def test_a_row_that_he_names_by_its_number(self):
        head = "| # | Batch | Status |\n|---|---|---|\n"
        held = "".join(f"| {n} | `{x}` {title} | held (owner 2026-01-02) |\n" for n, x, title in ((636, "roof", "Roof"), (63, "wall", "Wall"), (6, "blue-door", "Door")))
        for says, asked, names in [
                ("P636 go", "The lamp is done.", "roof"), ("p636: go", "", "roof"), ("do P636, then the lamp", "", "roof"), ("P63 go", "", "wall"), ("P6 and P636.", "", "roof blue-door"), ("636 go", "", "roof"), ("so:\n 636  Go! \nthank you", "", "roof"),
                ("P637 go", "", ""), ("P6360 go", "", ""), ("636", "", ""), ("636 go now", "", ""), ("it costs 636 go on", "", ""), ("> 636 go", "", ""), ("636 go?", "", ""), ("Q636 go", "", ""), ("D636 go", "", ""), ("XP636 go", "", ""),
                ("P636.5 go", "", ""), ("v.P636 go", "", ""), ("a-P636 go", "", ""), ("P636-b go", "", ""), ("P 636 go", "", ""), ("yes", "P636 waits for you. Shall it start?", ""), ("yes", "636 go", ""),
                ("yes", "Shall `roof` start?", "roof"), ("blue-door go (as the others? looks right)", "", "blue-door")]:
            self.put("docs/BACKLOG.md", head + held)
            self.commit(f"rows for {says}")
            for row in "roof", "wall", "blue-door":
                with self.subTest(says=says, asked=asked, row=row):
                    (self.top / ".work/kit/words.json").unlink(missing_ok=True)
                    self.he_writes(says, asked=[asked])
                    said = self.kit("plan", "word", says, "--rows", row, "--status", "ready", code=0 if row in names.split() else 1)
                    self.assertEqual(f"names `{row}`; nothing changed" in said, row not in names.split(), said)
                    self.assertEqual(yes.said(says, row), row in names.split())
            self.assertEqual([x.id for x in rows.Backlog().rows if x.get("status").startswith("ready")], names.split())
        self.put("docs/BACKLOG.md", head + held.replace("| 63 |", "| 636 |"))  # by hand: then the number says neither
        self.commit("rows")
        self.he_writes("P636 go")
        self.assertIn("names `roof`", self.kit("plan", "word", "P636 go", "--rows", "roof", "--status", "ready", code=1))
        self.put("docs/BACKLOG.md", head + held)
        self.commit("rows")
        self.he_writes("the roof, please", "one more thing", "P636 has to wait", "and that is all", asked=["`roof`?", "", "", ""])
        self.assertIn("does it still hold?\n> P636 has to wait", self.kit("plan", "word", "the roof, please", "--rows", "roof", "--top"))
        self.his("drop it", "roof", "--drop")
        self.he_writes("P636 go")
        self.assertIn("names `roof`", self.kit("plan", "add", "roof", "again", "--words", "P636 go", code=1))  # no row has that number now

    def test_a_sign_of_silence_is_no_question(self):
        for sign, code in (("\u00b7", 0), (" \u00b7\n", 0), (".", 1), ("\u00b7 done", 1), ("\u00b7\u00b7", 1)):
            with self.subTest(sign):
                self.backlog()
                self.he_writes("yes, go on", asked=["Shall `b` go on top?"])
                world = json.loads(self.text(".work/kit/fake.json"))
                world["messages"]["his"].insert(1, {"at": self.at, "who": "agent", "text": sign})
                self.put(".work/kit/fake.json", json.dumps(world))
                said = self.kit("plan", "word", "yes, go on", "--rows", "b", "--top", code=code)
                self.assertEqual("> Shall `b` go on top?" in said, not code)

    def test_an_answer_in_the_question_window_belongs_to_its_question(self):
        self.backlog()
        at = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock))
        self.put(".work/kit/fake.json", json.dumps({"sessions": [{"id": "his", "ours": False, "parent": None}], "messages": {"his": [
            {"at": at, "who": "agent", "text": "`b` is done"}, {"at": at, "who": "owner", "text": "Yes, delete them", "question": "Delete the notes of `a`?"},
            {"at": at, "who": "owner", "text": "No, not that one", "question": "And of `b`?"}, {"at": at, "who": "agent", "text": "I record it for `c` now"}]}}))
        for row, says, code in (("b", "yes, delete them", 1), ("c", "yes, delete them", 1), ("a", "yes, delete them", 0), ("a", "no, not that one", 1), ("b", "no, not that one", 0)):
            with self.subTest(row=row, says=says):
                out = self.kit("plan", "word", says, "--rows", row, "--status", "ready", code=code)
                self.assertNotIn("I record", out)
                self.assertEqual("> Delete the notes of `a`?" in out, (row, code) == ("a", 0))
        self.assertEqual(yes._before(common.engine(), {"sid": "his", "at": at, "text": "in no message"}), "")

    def test_from_one_table_to_another(self):
        two = ("## Now\n\n| # | Batch | Status | Waits on | Spec |\n|---|---|---|---|---|\n| 1 | `a` A | ready | nothing | none |\n\n"
               "## Later\n\n| # | Batch | Area | Status | Waits for |\n|---|---|---|---|---|\n| 2 | `b` B | - | needs \\| x | `a` |\n| 3 | `c` C | gate | ready | |\n")
        self.put("docs/BACKLOG.md", two)
        self.his("b first", "b", "--top")
        self.assertIn(f"Spec |\n|---|---|---|---|---|\n| 2 | `b` B | needs \\| x (owner {TODAY}) | `a` | - |\n| 1 | `a`", self.text("docs/BACKLOG.md"))
        for args in (["c", "--top"], ["c", "--after", "a"], ["a,c", "--before", "b"]):
            before = self.text("docs/BACKLOG.md")
            self.assertIn("has 'gate' under 'area'", self.his("c first", *args, code=1))
            self.assertEqual(self.text("docs/BACKLOG.md"), before)
        self.his("a later", "a", "--after", "c")
        self.assertIn(f"| 3 | `c` C | gate | ready | |\n| 1 | `a` A | - | ready (owner {TODAY}) | nothing |\n", self.text("docs/BACKLOG.md"))
        self.kit("plan", "add", "d", "D", "--after", "b")  # the first table, though a new row goes to the last one
        self.assertIn("| `a` | - |\n| 4 | `d` D | needs grooming | nothing | none |\n", self.text("docs/BACKLOG.md"))
        both = "| # | Batch | Status | Waits on | Depends on |\n|---|---|---|---|---|\n| 1 | `a` A | ready | `x1` | {} |\n\n| # | Batch | Status | Waits for |\n|---|---|---|---|\n| 2 | `b` B | ready | - |\n"
        self.put("docs/BACKLOG.md", both.format("`x2`"))  # two headings of one meaning, and one place for them
        self.assertIn("has no free place for it", self.his("a later", "a", "--after", "b", code=1))
        self.assertEqual(rows.why_not("a"), "it waits for `x1`, which is no row, and nothing shows it as merged")
        self.put("docs/BACKLOG.md", both.format("no"))
        self.his("a later", "a", "--after", "b")
        self.assertIn(f"| 1 | `a` A | ready (owner {TODAY}) | `x1` |\n", self.text("docs/BACKLOG.md"))
        self.put("docs/BACKLOG.md", both.format("`x2`").replace("`x1`", "nothing"))
        self.assertIn("waits for `x2`", rows.why_not("a"))

    def test_what_he_placed_or_dropped_moves_by_his_words_only(self):
        self.backlog()
        self.his("c first", "c", "--top")
        self.assertIn("only they drop it", self.kit("plan", "word", "not needed", "--rows", "c", "--drop", "--by", "coordinator", code=1))
        self.kit("plan", "word", "not needed", "--rows", "b", "--drop", "--by", "coordinator")
        self.assertEqual((rows.order(), rows.stops("c")), (["c", "a"], ""))
        self.his("a first", "a", "--top")
        self.kit("plan", "word", "looked at", "--rows", "a", "--status", "ready; heavy", "--by", "coordinator")  # their place stays theirs
        self.assertIn(f"| ready; heavy (owner {TODAY}) |", self.text("docs/BACKLOG.md"))
        log = self.text("docs/log/order.md")
        self.put("docs/log/order.md", log + "- 2099-01-01 ORDER rows=c move=drop why=\"x\"\n")  # by an older kit, or by hand
        self.put("docs/BACKLOG.md", re.sub(r"\| 3 \|.*\n", "", self.text("docs/BACKLOG.md")))
        self.assertIn("`c` has the owner's word (top), and the coordinator dropped it", self.kit("plan", "check", code=1))
        self.put("docs/log/order.md", log)
        self.his("drop a", "a", "--drop")
        self.assertEqual(rows.stops("a"), "the owner dropped it")

    def test_a_hold_for_the_owner_opens_on_his_words_alone(self):
        """Also behind a stamp that names him, with the move that is in the way of nobody else's hold."""
        hold = ("plan", "word", "it waits for their yes", "--by", "coordinator", "--rows")
        for held, move, opens in [("held: the owner's yes", ["--status", "ready"], False), ("held, needs owner: the colour", ["--status", "ready; light"], False),
                                  ("held: the owner's yes", ["--needs", "product: the colour"], False), ("held: the owner's yes", ["--drop"], False), ("Held, needs OWNER: x", ["--status", "held"], False),
                                  ("held: the owner's yes", ["--top"], True), ("held: the owner's yes", ["--status", "held, needs owner: the size"], True), ("held, needs product: the colour", ["--status", "ready"], True),
                                  ("held", ["--status", "ready"], True), ("ready, the owner looked", ["--drop"], True)]:
            with self.subTest(held=held, move=move):
                self.git("reset", "-q", "--hard"), self.git("clean", "-qfd", "docs")
                self.backlog()
                self.kit(*hold, "b", "--status", held)
                before = self.text("docs/BACKLOG.md")
                out = self.kit(*hold, "a,b", *move, code=0 if opens else 1)
                self.assertEqual(("`b` is on hold for the owner's yes" in out, self.text("docs/BACKLOG.md") == before), (not opens, not opens), out)
        self.git("reset", "-q", "--hard")
        self.backlog()
        self.kit(*hold, "b", "--status", "held: the owner's yes")
        self.assertIn("on hold for the owner's yes", self.kit("plan", "done", "b", code=1))
        self.assertIn("| held: the owner's yes", self.text("docs/BACKLOG.md"))
        self.he_writes("yes, build it", asked=["May the plan be built?"])
        for said in "yes, build it", "yes, all of it":  # it names no row; it was never written
            self.assertNotIn("--by coordinator", self.kit("plan", "word", said, "--rows", "b", "--status", "ready", code=1))
        self.assertIn("--by coordinator", self.kit("plan", "word", "yes, build it", "--rows", "c", "--status", "ready", code=1))
        self.his("yes, build it", "b", "--status", "ready")
        self.assertEqual(rows.stops("b"), "")
        for status in "held, needs product: the size", "ready; light":  # his stamp stays behind both, and holds nothing
            self.kit(*hold, "b", "--status", status)
            self.assertRegex(self.text("docs/BACKLOG.md"), re.escape(status) + r" \(owner ")
            self.assertIn("--by coordinator", self.kit("plan", "word", "yes, all of it", "--rows", "b", "--status", "ready", code=1))

    def test_it_says_when_a_row_on_top_still_does_not_start(self):
        self.backlog()
        self.assertIn("`b` does not start yet: its status: needs grooming", self.his("b first", "b", "--top"))
        self.assertNotIn("does not start", self.his("a first", "a", "--top"))
        self.assertIn(f"NEXT a: First | ready to build (owner {TODAY})", self.kit("plan", "next"))

    def test_only_its_own_stamp_is_taken_off(self):
        self.put("docs/BACKLOG.md", FORMS["older"].replace("needs grooming", "ready (groomed 2026-12-14)"))
        self.kit("plan", "word", "b later", "--rows", "b", "--after", "a", "--by", "coordinator")
        self.his("b later", "b", "--after", "a"), self.his("b after a", "b", "--after", "a")
        self.assertIn(f"| ready (groomed 2026-12-14) (owner {TODAY}) |", self.text("docs/BACKLOG.md"))

    def test_nothing_older_than_his_newest_word_counts(self):
        self.backlog()
        old, new = "c can go now", "forget what I said about it"
        first = "c: now this"
        for did, then, same in [("--top", ["--drop"], 0), ("--top", ["--after", "b"], 0), ("--before a", ["--top"], 0), ("--after a", ["--status", "ready"], 0), ("--top", ["--needs", "you: x"], 0),
                                ("--hold", ["--status", "ready"], 1), ("--hold", ["--top"], 1), ("--hold", ["--hold"], 0), ("--drop", None, 1)]:
            with self.subTest(did=did, then=then):
                self.git("reset", "-q", "--hard"), self.git("clean", "-qfd", "docs")
                shutil.rmtree(self.top / ".work/kit", ignore_errors=True)
                self.he_writes(old, first, new, asked=["`c`?"] * 3)
                self.kit("plan", "word", first, "--rows", "c", *did.split())
                before = self.git("rev-parse", "HEAD")
                run = lambda words, code: self.kit(*(["plan", "word", words, "--rows", "c", *then] if then else ["plan", "add", "c", "again", "--words", words]), code=code)
                self.assertIn("not found", run("they do not need it", 1))
                self.assertIn("is not newer; nothing changed", run(old, 1))
                if same:  # what ended the row is no word for more
                    self.assertIn("is not newer; nothing changed", run(first, 1))
                self.assertEqual((self.git("rev-parse", "HEAD"), self.git("status", "--porcelain")), (before, ""))
                self.assertFalse((self.top / ".work/kit/row-numbers.md").exists())
                if not same and then != ["--drop"]:  # one message may say two things
                    run(first, 0)
                run(new, 0)
                self.assertEqual("c" in rows.order(), then != ["--drop"])
                self.git("reset", "-q", "--hard", before + "~1")
        self.he_writes("make a lamp", "the lamp goes last", "make the lamp anew", asked=["", "The `lamp`?", ""])  # a new row: its words stand in no log
        self.kit("plan", "add", "lamp", "x", "--words", "the lamp goes last")
        self.assertIn("is not newer", self.kit("plan", "word", "make a lamp", "--rows", "lamp", "--top", code=1))
        self.kit("plan", "word", "not needed", "--rows", "lamp", "--drop", "--by", "coordinator")
        self.kit("plan", "add", "lamp", "y", "--words", "make the lamp anew")
        self.assertEqual([yes.said(x, "lamp") for x in ("the lamp goes last", "make the lamp anew")], [False, True])
        self.assertEqual([x["rows"] for x in common.read(self.top / ".work/kit/words.json") if x["text"] == "the lamp goes last"], [])
        self.he_writes("`b` on top please", "no, forget that", "it is warm", "`b` is fine where it is")  # taken back in the chat
        out = self.kit("plan", "word", "`b` on top please", "--rows", "b", "--top")
        for after in (out, yes.show(yes.heard("`b` on top please", "b")[0])):
            self.assertEqual([x in after for x in ("> no, forget that", "> it is warm", "> `b` is fine where it is")], [True, False, True])
        self.he_writes("no, forget that", "`b` one", "`b` two", "`b` three")  # his next message stays, however many follow
        self.assertEqual(re.findall(r"^(?:> |\().*", yes.show(yes.heard("`b` on top please", "b")[0]).split("AFTER", 1)[1], re.M),
                         ["> no, forget that", "(1 more in between, not shown)", "> `b` two", "> `b` three"])
        self.kit("plan", "word", "too early", "--rows", "b", "--hold", "--by", "coordinator")
        self.assertIn("on hold", yes.heard("`b` on top please", "b")[1])  # by the coordinator's own move too
        self.his("c first", "c", "--top")  # a lane that does not have that line yet
        self.git("worktree", "add", "-q", "-b", "lane", str(self.top.parent / "lane"), "HEAD~1")
        self.clock -= 600
        (self.top / ".work/kit/words.json").unlink()  # an older kit wrote that line
        os.chdir(self.top.parent / "lane")
        self.assertIn("is not newer; nothing changed", self.his("c last", "c", "--after", "b", code=1))

    def test_the_same_command_ends_a_run_that_was_cut(self):
        self.backlog()
        self.put("docs/specs/b.md", "# B\n"), self.commit("spec")
        begin, clock = self.git("rev-parse", "HEAD"), self.clock
        real = {(common, "write"): common.write, (docs, "_move"): docs._move, (docs, "_commit"): docs._commit}

        def fresh():
            self.git("reset", "-q", "--hard", begin), self.git("clean", "-qfd", "docs")
            shutil.rmtree(self.top / ".work", ignore_errors=True)
            self.clock = clock
            self.he_writes("c is not needed, b is", asked=["`a`, `b`, `c`?"])

        def state():
            kept = common.read(self.top / ".work/kit/words.json") or []  # and the yes to what was cut
            return {x: re.sub(r"\d\d:\d\d", "", self.text(x)) for x in self.docs_there()}, [x["rows"] for x in kept], self.git("status", "--porcelain")

        def cut_at(n, args):
            """Stops before the n-th thing that it does to the plan. False: it does fewer."""
            left = [n]

            def step(key):
                def act(*a):
                    if key[1] == "_commit" or key[1] == "_move" and a[0] or key[1] == "write" and str(a[0]).endswith(".md"):
                        left[0] -= 1
                        if not left[0]:
                            raise KeyboardInterrupt
                    return real[key](*a)
                return act
            with contextlib.ExitStack() as stack:
                for key in real:
                    stack.enter_context(mock.patch.object(*key, step(key)))
                try:
                    self.kit("plan" if args[0] != "decide" else "decide", *(args[1:] if args[0] == "decide" else args))
                except KeyboardInterrupt:
                    return True
            return False
        for args, least in [(["word", "c is not needed", "--rows", "c", "--drop"], 3), (["word", "c is not needed", "--rows", "b,a", "--top"], 3), (["word", "x", "--rows", "a", "--needs", "you: a look", "--by", "coordinator"], 3),
                            (["done", "a"], 3), (["done", "b"], 3), (["add", "new", "New", "--spec", "--words", "c is not needed"], 4), (["pass", "p-1", "--rows", "b"], 4), (["decide", "x", "--why", "y"], 2), (["question", "x", "--choice", "y"], 2)]:
            whole = args if args[0] == "decide" else ["plan", *args]
            fresh()
            self.kit(*whole)
            want = state()
            self.assertEqual(want[2], "")
            for n in range(1, 9):
                with self.subTest(args=args, cut=n):
                    fresh()
                    if not cut_at(n, args):
                        break
                    self.assertTrue(args[0] != "word" or "c" in rows.order() or "drop" in self.text("docs/log/order.md"))  # never gone without a trace
                    self.kit(*whole)
                    self.assertEqual(state(), want)
            self.assertGreater(n, least, args)
        fresh()  # another command comes first: it takes along what the cut run left
        cut_at(3, ["word", "c is not needed", "--rows", "b", "--top"])
        self.assertNotIn("not committed", self.kit("plan", "word", "c is not needed", "--rows", "c", "--top"))
        self.assertEqual((rows.order(), self.git("status", "--porcelain")), (["c", "b", "a"], ""))
        fresh()  # somebody writes into the file that the cut run left: that is their edit now
        cut_at(3, ["word", "c is not needed", "--rows", "b", "--top"])
        self.put("docs/BACKLOG.md", self.text("docs/BACKLOG.md") + "\nhis own line\n")
        self.assertIn("not committed: open edits stood there before (docs/BACKLOG.md)", self.kit("plan", "word", "c is not needed", "--rows", "c", "--top"))

    def test_what_somebody_saves_in_between_is_not_lost(self):
        self.backlog()
        typed = "| 7 | `typed` just now | x | ready | nothing | none | none |\n"
        type_it = lambda: self.put("docs/BACKLOG.md", self.text("docs/BACKLOG.md") + typed)
        real, write = docs._open, common.write
        with mock.patch.object(docs, "_open", side_effect=lambda *a: (real(*a), a[1] and type_it())[0]):
            self.assertIn("changed meanwhile, by another program", self.his("b first", "b", "--top", code=1))
        self.assertEqual((rows.order(), self.docs_there()), (["a", "b", "c", "typed"], ["docs/BACKLOG.md"]))
        self.commit("typed")
        with mock.patch.object(common, "write", side_effect=lambda path, what: (write(path, what), type_it() if path.name == "order.md" else None)):  # at the last moment
            self.his("drop c", "c", "--drop", code=1)
        self.assertEqual(rows.order(), ["a", "b", "c", "typed", "typed"])
        self.kit("plan", "word", "drop c", "--rows", "c", "--drop")
        self.assertEqual((rows.order(), self.text("docs/log/order.md").count("drop c")), (["a", "b", "typed", "typed"], 1))
        self.commit("typed")
        real = docs._commit, docs.git
        for n, late in enumerate((mock.patch.object(docs, "_commit", side_effect=lambda *a: (type_it(), real[0](*a))[1]),
                                  mock.patch.object(docs, "git", side_effect=lambda top, *a: (real[1](top, *a), a[0] == "add" and type_it())[0]))):  # behind the write
            with self.subTest(n), late:
                self.assertIn("not committed: docs/BACKLOG.md was changed right after", self.his("b first", "b", "--top"))
            self.assertEqual((self.git("show", "HEAD:docs/BACKLOG.md").count("typed"), self.git("diff", "--cached", "--name-only")), (2 + n, ""))
            self.assertEqual(rows.order().count("typed"), 3 + n)
            self.commit("typed")


class Add(Project):
    def test_one_doc_and_no_other(self):
        self.kit("plan", "add", "sign-in", "He signs in once")
        self.assertEqual(self.docs_there(), ["docs/BACKLOG.md"])
        self.assertIn("not found", self.kit("plan", "add", "sign-out", "And out", "--spec", "--words", "let me out", code=1))
        self.assertEqual(self.docs_there(), ["docs/BACKLOG.md"])
        self.he_writes("let me out", "only once")
        self.assertIn("does it still hold?\n> only once", self.kit("plan", "add", "sign-out", "And out", "--spec", "--words", "let me out"))
        self.assertEqual(self.docs_there(), ["docs/BACKLOG.md", "docs/specs/sign-out.md"])
        spec = self.text("docs/specs/sign-out.md")
        self.assertIn("# And out (`sign-out`)", spec)
        self.assertIn(f'The owner, {self.at[:10]}: "let me out"', spec)
        self.assertFalse(re.search(r"\{\w+\}", spec))
        self.assertEqual([(x.number, x.id) for x in rows.Backlog().rows], [(1, "sign-in"), (2, "sign-out")])
        self.kit("decide", "One sign-in for all", "--words", "only once")
        self.kit("plan", "question", "Which colour?", "--choice", "blue")
        self.assertEqual(self.docs_there(), sorted(["docs/BACKLOG.md", "docs/specs/sign-out.md", "docs/DECISIONS.md", "docs/QUESTIONS.md"]))
        self.assertIn("| Which colour? | blue | - | main |", self.text("docs/QUESTIONS.md"))
        self.assertIn("not yet  docs/VISION.md: comes with", self.kit("plan", "docs"))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_into_a_table_that_is_there(self):
        for form in FORMS:
            with self.subTest(form=form):
                self.put("docs/BACKLOG.md", FORMS[form])
                (self.top / ".work/kit/row-numbers.md").unlink(missing_ok=True)
                self.kit("plan", "add", "new", "A | new one", "--before", "b", "--status", "ready", *(["--set", "Area=gate"] if form == "area" else []))
                new = self.text("docs/BACKLOG.md")
                line = next(x for x in new.split("\n") if "`new`" in x)
                self.assertEqual(new.replace(line + "\n", ""), FORMS[form])
                self.assertEqual(rows.order(), ["a", "new", "b", "c"])
                self.assertIn("`new` A \\| new one", line)
                self.assertTrue(line.startswith(f"| {231 if form == 'area' else 4} |"))

    def test_a_name_is_given_once(self):
        self.backlog()
        lane = self.top.parent / "lane"
        self.git("worktree", "add", "-q", "-b", "lane", str(lane))
        self.kit("plan", "add", "mine", "x", "--by", "one")
        os.chdir(lane)  # its table does not have the row yet
        for name, more, says in [("mine", [], "is a row already"), ("a", [], "is a row already"), ("Bad Name", [], "cannot name")]:
            self.assertIn(says, self.kit("plan", "add", name, "y", *more, code=2 if "cannot" in says else 1))
        self.kit("plan", "add", "other", "y", "--by", "two")
        self.assertEqual(rows.Backlog().rows[-1].number, 5)  # 4 is taken, though this lane cannot see it
        os.chdir(self.top)
        self.assertIn("is taken since", self.kit("plan", "add", "other", "z", "--by", "one", code=1))

    def test_what_the_owner_dropped_comes_back_only_on_their_word(self):
        self.backlog()
        self.his("drop it", "c", "--drop")
        self.assertIn("the owner dropped `c`", self.kit("plan", "add", "c", "again", code=1))
        self.he_writes("yes, go on with it all", "I want `c` after all")
        self.assertIn("names `c`", self.kit("plan", "add", "c", "again", "--words", "go on with it", code=1))
        self.kit("plan", "add", "c", "again", "--words", "I want `c` after all")
        self.assertIn("move=back", self.text("docs/log/order.md"))
        self.assertEqual(word.faults(rows.Backlog()), [])


class Next(Project):
    def test_what_may_start(self):
        self.put("docs/specs/done/built.md", "x")
        self.put("docs/specs/here.md", "Same files as: `busy`\n")
        self.put("docs/MERGES.md", "# Merges\n\n## 2026-01-01 listed: a thing, and the first half of z\nprose names `prose`\n")
        self.put("docs/log/order.md", "- 2026-01-01 10:00 DONE rows=left move=done why=\"x\"\n")
        jobs = [{"id": "busy", "state": "building"}, {"id": "over", "state": "merged"}, {"id": "given-up", "state": "closed"}]
        for status, waits, spec, why in [
                ("ready", "nothing", "none", ""), ("**ready to build** (owner 2026-01-01)", "-", "", ""), ("starts with a spike", "", "none yet", ""),
                ("optional, ready; light", "None.", "", ""), ("ready", "nothing (after `z`)", "", "waits for: nothing (after"), ("ready", "(`z`)", "", "waits for: (`z`)"), ("ready", "none", "", ""), ("ready", "nothing, `z` is only near", "", "waits for `z`"),
                ("ready", "none until he is back", "", "waits for: none until"), ("ready", "no start before May", "", "waits for: no start"), ("ready but held", "", "", "look: ready but held"),
                *((f"ready{x}", "", "", "") for x in ("; light; ~½ day (my guess)", "; very low priority", ", starts with a failing browser test", " to start; 1-2 days", "; half a day (coord 2026-01-01)", " (groomed 2026-01-02); research", ": heavy.")),
                *((f"ready{x}", "", "", f"look: ready{x}") for x in (" (blocked by the server)", ", needs his pick first", "; not beside `hold-x`; light", "; light, not before `z`", "; built: after 9", "; `z` first", "; only when he is back",
                    "; if he agrees", "; depends on `z`", "; his yes is missing", "; awaits his pick", "; parked", "; done", " for review", "; light (blocked 2026-01-02)", "; starts with his yes", " once `built` is merged (and he looked)", "; light once `z` is merged")),
                ("ready; light; after `z`", "", "", "waits for `z`"), ("ready; light; once `z` is merged", "", "", "waits for `z`"), ("ready; light; once `built` is merged", "", "", ""), ("not ready", "", "", "its status"), ("~~ready~~", "", "", "its status: ~~ready~~"), ("~~held~~ ready", "", "", "its status"), ("needs grooming", "nothing", "", "its status: needs grooming"),
                ("held: x", "nothing", "", "it is on hold: held: x"), ("", "", "", "no status"), ("ready", "`z`", "", "waits for `z`"), ("ready", "9", "", "waits for `z`"),
                ("ready", "8", "", "row 8, which is not"), ("ready", "`built`, `listed` and `over`", "", ""), ("ready", "`left`", "", ""),
                ("ready", "`prose`", "", "nothing shows it"), ("ready", "`built` (`z` has the rest)", "", ""), ("ready", "his word", "", "waits for: his word"),
                ("ready once `built` is merged; light", "", "", ""), ("ready once `z` is merged", "", "", "waits for `z`"),
                ("ready once the architect has looked", "", "", "look: ready once"), ("ready once `built` is merged and he looked", "", "", "look: ready once"),
                ("ready", "", "`docs/specs/gone.md`", "gone.md is not there"), ("ready", "", "`docs/specs/here.md`", "same files as `busy`")]:
            with self.subTest(status=status, waits=waits, spec=spec), mock.patch("branch.state.batches", return_value=jobs):
                self.put("docs/BACKLOG.md", "| # | Batch | Status | Waits on | Spec |\n|---|---|---|---|---|\n"
                         f"| 1 | `x` X | {status} | {waits} | {spec} |\n| 9 | `z` Z | held | | |\n")
                got = rows.why_not("x")
                self.assertTrue(why in got if why else got == "", got)
                self.assertEqual(rows.next_up()[0].id if not why else rows.next_up()[0], None if why else "x")
        for name, says in [("busy", "at work already"), ("over", "kit plan done over"), ("given-up", "")]:
            with self.subTest(job=name), mock.patch("branch.state.batches", return_value=jobs):
                self.put("docs/BACKLOG.md", f"| # | Batch | Status |\n|---|---|---|\n| 1 | `{name}` X | ready |\n")
                self.assertIn(says, rows.why_not(name))
        self.assertIsNone(rows.why_not("nobody"))

    def test_a_long_list_is_cut_and_says_so(self):
        self.put("docs/BACKLOG.md", "| # | Batch | Status |\n|---|---|---|\n" + "".join(f"| {n} | `r{n}` X | {'ready' if n < 45 else 'held'} |\n" for n in range(1, 51)))
        for args, there, says in (([], 40, "and 10 more: kit plan list --all\n50 of 50 rows\n"), (["--all"], 50, "50 of 50 rows\n"), (["--ready"], 40, "and 4 more: kit plan list --ready --all\n44 of 50 rows may start now\n")):
            with self.subTest(args=args):
                out = self.kit("plan", "list", *args)
                self.assertTrue(out.endswith(says), out[-200:])
                self.assertEqual(sum(bool(re.match(r" +\d+  r\d", x)) for x in out.splitlines()), there)

    def test_a_pass_waits_for_its_review(self):
        said = lambda name, text: str(self.put(f".work/{name}.md", text))
        self.kit("plan", "add", "one", "x", "--pass", "p-1")
        self.kit("plan", "add", "two", "x", "--pass", "p-1")
        self.kit("plan", "add", "free", "x", "--status", "ready")
        out = self.kit("plan", "next")
        self.assertIn("passed by: one: the plan p-1 is not checked yet", out)
        self.assertIn("NEXT free", out)
        for n in (1, 2):
            self.assertIn("still wait", self.kit("plan", "checked", "p-1", "--verdict", said(f"r{n}", f"round {n}\n**Verdict:** `PLAN CHANGES`\n")))
        self.assertIn('had its 2 reviews; fix: the architect decides', self.kit("plan", "checked", "p-1", "--verdict", said("r3", "PLAN OK\n"), code=1))
        self.assertIn("NEXT free", self.kit("plan", "next"))
        self.assertEqual((passes.rounds("p-1"), passes.rounds("p-9")), (2, 0))
        self.kit("plan", "checked", "p-1", "--verdict", said("r3", "PLAN OK\n"), "--architect")
        self.assertEqual(passes.rounds("p-1"), 2)
        self.kit("plan", "add", "other", "x", "--pass", "p-2")
        self.kit("plan", "checked", "p-2", "--verdict", said("o1", "PLAN OK\n1"))
        self.assertEqual(passes.rounds("p-2"), 1)  # a yes is a review too
        self.assertIn("NEXT one", self.kit("plan", "next"))
        self.assertIn("had its 2 reviews", self.kit("plan", "add", "three", "x", "--pass", "p-1", code=1))
        self.kit("plan", "add", "three", "x", "--pass", "p-2")  # comes later, so nobody has checked it
        self.assertEqual(list(passes.held()), ["three"])
        for text, says in [("no word", "no line that is"), ("PLAN OK or PLAN CHANGES", "no line that is"), ("Not PLAN OK: see below", "no line that is"), ("PLAN OK once 3 is fixed", "no line that is"),
                           ("| 3 `three` | PLAN OK |", "no line that is"), ("PLAN OK\nPLAN CHANGES", "more than one"), ("PLAN OK\n1", "counted already")]:
            with self.subTest(text):
                self.assertIn(says, self.kit("plan", "checked", "p-2", "--verdict", said("bad", text), code=1))
        for n, line in enumerate(("**Verdict: PLAN CHANGES.** 0 blocker", "## Verdict: `PLAN CHANGES` (small)", "**PLAN CHANGES:** two", "- **Verdict:** `PLAN CHANGES`")):
            self.assertEqual(passes.verdict(said("form", f"# R\n{line}\n| 3 | PLAN OK |\n"))[0], "PLAN CHANGES", n)
        self.assertIn("no pass p-9", self.kit("plan", "checked", "p-9", "--verdict", said("r3", "PLAN OK\n"), code=1))

    def test_the_pass_that_a_row_came_into_last_counts(self):
        yes = lambda n: str(self.put(f".work/y{n}.md", f"PLAN OK\n{n}"))
        self.kit("plan", "add", "x", "x", "--pass", "zeta")
        self.kit("plan", "checked", "zeta", "--verdict", yes(1))
        self.assertEqual(rows.stops("x"), "")
        for n, (name, reviews) in enumerate([("alpha", 1), ("zeta", 2), ("2026-12-23", 1)], 2):  # an older name, the same pass once more, a date
            with self.subTest(name):
                self.kit("plan", "pass", name, "--rows", "x")
                self.assertEqual(rows.stops("x"), f"the plan {name} is not checked yet")
                once = self.text(f".work/plan/{name}/pass.md")
                self.kit("plan", "pass", name, "--rows", "x")
                self.assertEqual(self.text(f".work/plan/{name}/pass.md"), once)
                self.assertIn("No longer held: x", self.kit("plan", "checked", name, "--verdict", yes(n)))
                self.assertEqual((rows.stops("x"), passes.rounds(name)), ("", reviews))
        self.kit("plan", "add", "raw", "x", "--status", "needs grooming: a look first; heavy (Sam 2026-01-01)")
        self.assertIn(f"+ | 2 | `raw` x | - | ready: a look first; heavy (Sam 2026-01-01) (coord {TODAY}) |", self.kit("plan", "pass", "beta", "--rows", "raw,x"))
        self.assertIn('was="needs grooming: a look first; heavy (Sam 2026-01-01)"', self.text("docs/log/order.md"))
        self.assertEqual((rows.stops("raw"), rows.stops("x")), ("the plan beta is not checked yet",) * 2)
        for n in (8, 9):
            self.kit("plan", "checked", "beta", "--verdict", str(self.put(f".work/n{n}.md", f"PLAN CHANGES\n{n}")))
        self.assertIn("another name is no reason for one more", self.kit("plan", "pass", "gamma", "--rows", "raw", code=1))
        self.kit("plan", "checked", "beta", "--verdict", yes(9), "--architect")
        self.assertIn("look: ready: a look first; heavy", rows.why_not("raw"))  # the review is no such look
        self.kit("plan", "word", "looked at", "--rows", "raw", "--status", "ready; heavy", "--by", "coordinator")
        self.assertEqual(rows.why_not("raw"), "")
        self.assertIn("stands 0 times", self.kit("plan", "pass", "gamma", "--rows", "nobody", code=1))

    def test_one_more_review_needs_its_reason(self):
        changes = lambda n: str(self.put(f".work/n{n}.md", f"PLAN CHANGES\n{n}"))
        self.kit("plan", "add", "x", "x", "--pass", "p")
        for words, says, code in ((["--more", "a new spec"], "there is one left", 1), ([], "does not say what to do with the pass", 2)):
            self.assertIn(says, self.kit("plan", "pass", "p", *words, code=code))
        for n in (1, 2):
            self.kit("plan", "checked", "p", "--verdict", changes(n))
        for why in ("", " ", "<why>"):
            self.assertIn("does not say why", self.kit("plan", "pass", "p", "--more", why, code=2))
        self.assertTrue(passes.full("p"))
        self.kit("plan", "pass", "p", "--more", "the owner took\nthe `wide` form back")
        self.assertRegex(self.text(".work/plan/p/pass.md"), r"\*\*MORE:\*\* \S+ \S+ the owner took the `wide` form back\n")
        self.assertIn("still wait", said := self.kit("plan", "checked", "p", "--verdict", changes(3)))
        self.assertIn("the architect decides", said)
        self.assertIn("had its 3 reviews", self.kit("plan", "checked", "p", "--verdict", changes(4), code=1))  # one reason, one review
        self.kit("plan", "pass", "p", "--more", "a look at the mends alone")
        self.kit("plan", "pass", "q", "--rows", "x")  # nor is a pass of another name shut then
        self.assertEqual(rows.stops("x"), "the plan q is not checked yet")

    def test_what_nobody_may_start_over(self):
        self.put("docs/BACKLOG.md", "| # | Batch | Status | Waits on |\n|---|---|---|---|\n| 1 | `on-hold` X | held, needs a look | |\n| 2 | `in-pass` X | ready | |\n"
                 "| 3 | `his-hold` X | ready | |\n| 4 | `lifted` X | ready | |\n| 5 | `raw` X | needs grooming | |\n| 6 | `waits` X | ready | `raw` |\n")
        self.put(".work/plan/p-1/pass.md", "**ROWS:** 2 `in-pass`, `no-row`\n")
        self.put("docs/log/order.md", "- 2026-01-01 WORD rows=his-hold,lifted move=hold quote=\"x\"\n- 2026-01-02 WORD rows=lifted move=status quote=\"x\"\n")
        for name, why in [("on-hold", "it is on hold: held, needs a look"), ("in-pass", "the plan p-1 is not checked yet"), ("no-row", "the plan p-1 is not checked yet"),
                          ("his-hold", "the owner put it on hold"), ("lifted", ""), ("raw", ""), ("waits", ""), ("nobody", "")]:
            with self.subTest(name):
                self.assertEqual(rows.stops(name), why)
        out = self.kit("plan", "next")
        self.assertIn("NEXT lifted", out)
        self.assertIn("passed by: his-hold: the owner put it on hold", out)

    def test_the_form_of_the_older_kit_holds_too(self):
        self.put(".work/plan/2026-01-09/pass.md", "**ROWS:** 1 `a`, 2 `b`\n**PLANNED:** 1 `a` review=PLAN OK\n")
        self.put(".work/plan/2026-01-10/pass.md", "**ROWS:** 1 `a`\n")  # planned anew
        self.assertEqual(set(passes.held()), {"a", "b"})


class Done(Project):
    def test_the_row_goes_and_its_spec_too(self):
        table = ("| # | Batch | Status | Waits on | Spec |\n|---|---|---|---|---|\n| 1 | `a` A | ready | | `docs/specs/a.md` |\n"
                 "| 2 | `b` B | ready | `a` | `docs/specs/both.md` |\n| 3 | `c` C | ready | | `docs/specs/both.md` |\n")
        self.put("docs/BACKLOG.md", table), self.put("docs/specs/a.md", "# A\n"), self.put("docs/specs/both.md", "# Both\n")
        self.commit("rows")
        self.assertEqual(rows.landed(self.top, "a"), ["docs/BACKLOG.md", "docs/reports/archive/backlog-merged.md", "docs/specs/a.md", "docs/specs/done/a.md"])
        once = self.text("docs/BACKLOG.md"), self.docs_there()
        self.assertEqual(once[0], table.replace(table.split("\n")[2] + "\n", ""))
        self.assertEqual(rows.landed(self.top, "a"), [])
        self.assertEqual((self.text("docs/BACKLOG.md"), self.docs_there()), once)
        self.assertEqual(rows.why_not("b"), "")
        self.commit("a")
        self.assertIn("docs/log/order.md", self.kit("plan", "done", "b"))  # `c` still needs that spec
        self.assertIn("docs/specs/done/both.md", self.kit("plan", "done", "c"))
        self.assertIn("nothing changed", self.kit("plan", "done", "c"))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_row_that_is_done_is_kept_word_for_word(self):
        head, more = "| # | Batch | Status |\n|---|---|---|\n", "| Batch | Status | Area |\n|---|---|---|\n"
        self.put("docs/BACKLOG.md", f"{head}| 1 | `a`  A \\| b |  ready |\n| 2 | `b` B | ready |\n| 3 | `d` D, after `x` | ready |\n\n{more}| `c` C | ready | gate |\n")
        self.commit("rows")
        for name in "abc":
            self.kit("plan", "done", name)
        self.assertTrue(self.text("docs/reports/archive/backlog-merged.md").endswith(
            f"\n\n## {TODAY}\n\n{more}| `c` C | ready | gate |\n\n{head}| 2 | `b` B | ready |\n| 1 | `a`  A \\| b |  ready |\n"), self.text("docs/reports/archive/backlog-merged.md"))
        self.put("docs/log/order.md", "")  # the archive alone shows it too, and only by the row's own name
        self.kit("plan", "done", "d")
        self.put("docs/log/order.md", "")
        now = rows.Now(rows.Backlog())
        self.assertEqual([now.over(x) for x in ("a", "c", "d", "x")], [True, True, True, False])

    def test_rows_for_what_was_left_out(self):
        self.backlog()
        left = [{"row": f"z-missing-{n}", "what": what, "why": "late"} for n, what in ((1, "undo | redo"), (2, "the export"))]
        self.assertEqual(rows.missing(self.top, "z", left), ["docs/BACKLOG.md"])
        self.assertEqual(rows.missing(self.top, "z", left), [])
        self.assertIn("| 4 | `z-missing-1` missing: undo \\| redo | left out of `z`: late | the owner says yes or no | nothing | none | none |\n"
                      "| 5 | `z-missing-2` missing: the export |", self.text("docs/BACKLOG.md"))
        self.commit("two rows")
        self.his("missing: the export, no", "z-missing-2", "--drop")
        self.his("yes", "z-missing-1", "--status", "ready")
        self.assertEqual((rows.why_not("z-missing-1"), rows.missing(self.top, "z", left)), ("", []))  # nobody writes back what they dropped

    def test_nobody_s_open_edit_goes_in_with_it(self):
        self.backlog()
        self.put("docs/specs/c.md", "# C\n"), self.commit("spec")
        for name, text in (("docs/BACKLOG.md", FORMS["older"] + "\nhis own line\n"), ("docs/specs/c.md", "# C, half written\n")):
            with self.subTest(name):
                self.git("reset", "-q", "--hard")
                self.git("clean", "-qfd", "docs")
                self.put(name, text)
                self.assertIn(f"not committed: open edits stood there before ({name})", self.kit("plan", "done", "c"))
                self.assertEqual(self.git("log", "-1", "--format=%s"), "spec")
                self.assertNotIn("c", rows.order())
        self.assertEqual(self.text("docs/specs/done/c.md"), "# C, half written\n")
        self.git("reset", "-q", "--hard")
        self.git("clean", "-qfd", "docs")
        self.put("docs/specs/a.md", "new, git does not know it\n")
        out = self.kit("plan", "done", "a")
        self.assertNotIn('"docs/specs/a.md"', out)
        self.assertIn('git add -A -- "docs/BACKLOG.md" "docs/reports/archive/backlog-merged.md" "docs/specs/done/a.md"', out)


class Unseen(Project):
    def test_docs_that_git_never_sees(self):
        """The look whether git sees them always failed, and the kit named a commit to make that git refuses."""
        self.put(".kit/kit.json", '{"engine": "fake", "docs_folder": ".work/docs/"}'), self.commit("where")
        out = self.kit("plan", "add", "x", "X", "--spec")
        self.assertNotIn("not committed", out + self.kit("decide", "One file alone", "--why", "w"))
        files = [self.top / ".work/docs" / x for x in ("BACKLOG.md", "specs/x.md")]
        self.assertEqual(([x.is_file() for x in files], docs.keep(self.top, files, "again")), ([True, True], ""))

    def test_one_file_that_git_never_sees_holds_up_no_other(self):
        """Whichever comes first: the others are committed, and that one is no reason to say that they are not."""
        self.put(".gitignore", ".work/\ndocs/log/\n"), self.kit("plan", "add", "x", "X"), self.commit("where")
        self.assertNotIn("not committed", self.kit("plan", "word", "Now", "--by", "coordinator", "--rows", "x", "--status", "ready"))
        log, book = (self.top / "docs" / x for x in ("log/order.md", "BACKLOG.md"))
        self.assertIn("Now", log.read_text(encoding="utf-8"))
        self.assertEqual((self.git("status", "--porcelain"), self.git("show", "--format=", "--name-only")), ("", "docs/BACKLOG.md"))
        for n, files in enumerate(((log, book), (book, log))):
            had = {x: docs.read(x) for x in files}
            with self.subTest(n):
                self.assertEqual(docs.save({x: (text, f"{text}save {n}\n") for x, text in had.items()}, f"save {n}"), "")
                self.assertEqual((self.git("status", "--porcelain"), self.git("log", "-1", "--format=%s")), ("", f"save {n}"))
                for x in files:
                    x.write_bytes(x.read_bytes() + b"more\n")
                self.assertEqual(docs.keep(self.top, list(files), f"keep {n}"), "")
                self.assertEqual((self.git("status", "--porcelain"), self.git("log", "-1", "--format=%s"), docs.finish(self.top)), ("", f"keep {n}", ""))


class Check(Project):
    def test_names_what_does_not_hold(self):
        row = "| {} | `{}` X | {} | nothing | {} |\n"
        old = "| # | Batch | Status | Waits on | Spec |\n|---|---|---|---|---|\n" + row.format(1, "old", "needs grooming", "")
        self.put("docs/BACKLOG.md", old)
        self.commit("old", when="2026-01-02T10:00:00")
        self.git("rm", "-q", "docs/BACKLOG.md")
        self.commit("a slip", when="2026-01-04T10:00:00")
        self.put("docs/BACKLOG.md", old)
        self.commit("back", when="2026-01-05T10:00:00")
        self.put("docs/specs/done/built.md", "x")
        self.put("docs/log/order.md", "- 2026-01-01 WORD rows=low move=top quote=\"x\"\n- 2026-01-01 WORD rows=held move=hold quote=\"x\"\n"
                 "- 2026-01-01 WORD rows=gone,old move=after:held quote=\"x\"\n- 2026-01-02 WORD rows=back move=drop quote=\"x\"\n")
        self.put("docs/BACKLOG.md", old.replace("X |", "Other words |") + row.format(2, "new", "needs grooming", "") + row.format(2, "held", "ready", "`docs/specs/no.md`")
                 + row.format(4, "low", "ready", "") + row.format(5, "back", "ready", "") + row.format(6, "waits", "ready (owner 2026-01-01)", "").replace("nothing", "`built`")
                 + row.format(7, "new", "ready", ""))
        self.commit("now")
        out = self.kit("plan", "check", code=1)
        for says in ["row `new` stands 2 times", "the number 2 stands 2 times", "`low` comes first", "`held` is held by the owner's word, but its status is: ready",
                     "`old` comes after `held`", "`back` was dropped by the owner and is back", "`waits` has the owner's stamp, but no word",
                     "`held`: its spec docs/specs/no.md is not there", "LOOK   `old` has no plan since 2026-01-02", "LOOK   `waits` waits for `built`, which is built"]:
            self.assertIn(says, out)
        self.assertNotIn("`new` has no plan", out)
        self.assertNotIn("`gone`", out)

    def test_a_row_that_stands_in_no_table(self):
        legend = "\n| Sign | Means |\n|---|---|\n| x | y |\n"
        self.put("docs/BACKLOG.md", FORMS["older"].replace("| 3 | `c`", "\n| 3 | `c`") + legend)
        out = self.kit("plan", "check", code=1)
        self.assertIn("line 12 looks like a row and stands in no table, as below a blank line: | 3 | `c` Third", out)
        self.assertEqual(out.count("stands in no table"), 1)

    def test_nothing_wrong(self):
        self.backlog()
        self.assertIn("0 wrong", self.kit("plan", "check"))
        self.put("docs/BACKLOG.md", FORMS["older"].replace("`a`, `b`", "`b`, `c`").replace("2:** `c`", "2:** `a`"))
        self.assertIn("`b` (Tier 1:) stands under `a` (Tier 2:)".replace(":)", ")"), self.kit("plan", "check", code=1))


class Decide(Project):
    TWO = ("# D\n\n## Board\n\n| # | Decision | Binds |\n|---|---|---|\n| 12 | **Tiles stay put** (`tiles`): x. More | `web/src/board/tile.ts`, `web/draw/*.ts` |\n"
           "| 3 | A long one. With more | `api/` |\n\n## Work\n\n| # | Decision | Binds |\n|---|---|---|\n| 40 | Amends 3: no longer so | `other-job` |\n"
           "| 41 | Old (superseded by decision 12). | `web/src/x.ts` |\n\n## Rejected\n\n- a list\n")

    def test_numbers(self):
        self.put("docs/DECISIONS.md", self.TWO)
        self.commit("decisions")
        self.assertRegex(self.kit("decide", "Blue it | is", "--words", "make it blue", code=1), "not found.*; fix: .*--why")
        self.assertEqual(self.text("docs/DECISIONS.md"), self.TWO)
        self.he_writes("make it blue, the lamp too", "not the lamp", asked=["Red?", ""])
        at = common.engine().owner_texts()[0]["at"]
        out = self.kit("decide", "Blue it | is", "--words", "make it blue", "--binds", "`web/`")
        self.assertIn("DECISION 42", out)
        self.assertIn("> make it blue, the lamp too\nBefore it the agent wrote:\n> Red?", out)
        self.assertIn("does it still hold?\n> not the lamp", out)
        self.assertIn(f'| 42 | Blue it \\| is (the owner, {at[:16].replace("T", " ")}: "make it blue, the lamp too") | `web/` |\n\n## Rejected', self.text("docs/DECISIONS.md"))
        self.assertIn("DECISION 43", self.kit("decide", "On the board", "--why", "it is quicker", "--under", "board"))
        self.assertIn("| `api/` |\n| 43 | On the board (it is quicker (", self.text("docs/DECISIONS.md"))
        self.assertIn("nothing changed", self.kit("decide", "On the board", "--why", "again"))
        self.kit("decide", "x", code=2), self.kit("decide", "x", "--why", "y", "--under", "zz", code=2)
        lane = self.top.parent / "lane"
        self.git("worktree", "add", "-q", "-b", "my-job", str(lane))
        os.chdir(lane)
        self.assertIn("DECISION DNEW-my-job in", self.kit("decide", "One", "--why", "w"))
        self.assertIn("DECISION DNEW-my-job-2 in", self.kit("decide", "Two", "--why", "w"))
        self.assertEqual(rows.by_hand(lane), [])

    def test_a_decision_that_begins_an_older_one(self):
        """It was not written, and the answer named the older one, which says something else."""
        for why in ("Why | ", ""):  # without that column the reason stands behind the text, in brackets
            with self.subTest(why=why):
                self.put("docs/DECISIONS.md", f"# Decisions\n\n| # | Decision | {why}Binds |\n|---|---|{'---|' * bool(why)}---|\n"), self.commit("table")
                older = ["Exports are CSV files only for admins", "Exports are CSV files (only for admins)"]
                for n, (text, stands) in enumerate([*((x, "") for x in older), ("Exports are CSV files", ""), ("Exports are CSV files", "nothing changed"), (older[0], "nothing changed")], 1):
                    out = self.kit("decide", text, "--why", "w")
                    self.assertIn(stands, out)
                    self.assertIn(f"DECISION {n if not stands else len(older) + 1 if text not in older else 1} in", out)
        self.he_writes("pictures last :) please")
        for n, (text, *why) in enumerate((("Tables first", "--why", "quick (see 3) to read"), ("Pictures last", "--words", "pictures last :) please")), 4):
            for stands in "", "nothing changed":
                with self.subTest("the same again, with a reason that `decide` wrote", text=text, stands=stands):
                    out = self.kit("decide", text, *why)
                    self.assertIn(stands, out)
                    self.assertIn(f"DECISION {n} in", out)

    def test_a_decision_that_is_told_in_part_says_so(self):
        for text, want in [("One thing.", "One thing."), ("**One thing.**", "One thing."), ("**One thing**.", "One thing"), ("One thing. Unless it rains", "One thing. ..."),
                           ("**One thing** unless it rains", "One thing ..."), ("**One thing** (superseded by decision 3)", "One thing (superseded by decision 3)"),
                           ("word " * 60, "word " * 39 + "...")]:
            with self.subTest(text[:40]):
                told = decisions.sentence(SimpleNamespace(get=lambda _: text))
                self.assertEqual(told, want)
                self.assertLessEqual(len(told), decisions.LONG)

    def test_for_a_job(self):
        self.put("docs/DECISIONS.md", self.TWO)
        self.put("docs/specs/cites.md", "# What he gets (`cites`)\n\nSee [decisions](../DECISIONS.md) 12 and 40, since decision 2026-01-01.\n")
        self.put("docs/BACKLOG.md", "| # | Batch | Status | Spec |\n|---|---|---|---|\n| 1 | `cites` X | ready | `docs/specs/cites.md` |\n")
        line = {12: "docs/DECISIONS.md:7: 12: Tiles stay put ...", 3: "docs/DECISIONS.md:8: 3: A long one. ...", 40: "docs/DECISIONS.md:14: 40: Amends 3: no longer so",
                41: "docs/DECISIONS.md:15: 41: Old (superseded by decision 12)."}
        for name, touch, want in [("tiles", "", [12]), ("other-job", "", [40]), ("none", "web/src/board/tile.ts", [12]), ("none", "web\\src", [12, 41]),
                                  ("none", "web/draw/a.ts", [12]), ("none", "api/x/y.py", [3, 40]), ("none", "apiary", []), ("tiles", "web/src/x.ts", [12, 41]), ("none", "web/src/x.ts", [41, 12])]:
            with self.subTest(name=name, touch=touch):
                self.assertEqual(rows.about(name, [touch] if touch else []), [line[x] for x in want])
        self.assertEqual(rows.about("cites"), ["docs/specs/cites.md:1: the spec: What he gets (`cites`)", line[12], line[40]])
        self.assertIn(line[12], self.kit("plan", "for", "none", "--touch", "x,web/src/board/tile.ts"))

    def test_a_range_of_decisions(self):
        """A builder was told the first one alone, and nothing said that others are missing."""
        self.put("docs/DECISIONS.md", docs.form("decisions.md") + "".join(f"| {n} | The {n}. one | y | z |\n" for n in range(1, 13)))
        self.put("docs/BACKLOG.md", "| # | Batch | Status | Spec |\n|---|---|---|---|\n| 1 | `a` X | ready | `docs/specs/a.md` |\n")
        for says, want in (("Decisions 3 to 5 hold.", [3, 4, 5]), ("See decisions 3-5.", [3, 4, 5]), ("decision 4 or 6", [4, 6]), ("decisions 1, #3 to #5 and 9", [1, 3, 4, 5, 9]), ("as D007 says", [7]),
                           ("decision 2 to 900", [2]), ("decisions 7 to 3", [3, 7]), ("since decision 2026-01-03", []), ("since decision 2026-01", []), ("decision 3 to be told", [3]), ("3 to 5 decisions", [])):
            with self.subTest(says):
                self.put("docs/specs/a.md", f"# A\n\n{says}\n")
                self.assertEqual([int(x.split(": ")[1]) for x in rows.about("a")[1:]], want)

    def test_numbers_that_nobody_handed_out(self):
        row = lambda n, text="x": f"| {n} | {text} | y | z |\n"
        have = docs.form("decisions.md") + row(1) + row(2)
        path = "docs/DECISIONS.md"
        self.put(path, have)
        self.commit("by hand, before the kit")
        self.assertEqual(rows.by_hand(self.top), [])
        self.kit("decide", "Given", "--why", "w")
        lane = self.top.parent / "lane"
        self.git("worktree", "add", "-q", "-b", "job", str(lane))
        base = self.text(path)
        self.kit("decide", "Also given", "--why", "w")
        for name, text, found in [("a new number", base + row(7), ["7"]), ("main took the same", base + row(4), ["4"]), ("one that is there", base + row(2), ["2"]),
                                  ("other words", base.replace("| 2 | x", "| 2 | amended"), []), ("its place", base + row("DNEW-job"), [])]:
            with self.subTest(name):
                self.put(path, text, lane)
                got = rows.by_hand(lane)
                self.assertEqual([re.search(r"number (\d+)", x)[1] for x in got], found)
                self.assertTrue(all(x.startswith(f"{path}:{len(text.splitlines())}: ") and "DNEW-job" in x for x in got), got)
        self.put(path, base + row("DNEW-job"), lane)
        self.commit("the lane's", lane)
        self.git("merge", "-q", "main", "-X", "ours", at=lane)  # what it takes in from `main` was handed out there
        self.assertEqual(rows.by_hand(lane), [])
        self.put(path, self.text(path, lane) + row(8), lane)
        self.commit("by hand in the lane", lane)
        bench = self.top.parent / "bench"  # where a merge is composed: on no branch, `main` is its first parent
        self.git("worktree", "add", "-q", "--detach", str(bench), "main")
        self.git("merge", "-q", "--no-ff", "job", at=bench)
        self.assertEqual([x.split(": ", 1)[1] for x in rows.by_hand(bench)], ["number 8 was written by hand: write DNEW-<branch>, the merge gives the number"])
        os.chdir(bench)
        self.assertIn("stands on no branch", self.kit("decide", "x", "--why", "y", code=1))
        os.chdir(self.top)
        self.put(path, self.text(path).replace("| 1 | x", "| 1 | other words") + row(9))
        self.commit("a line by hand")
        self.backlog()
        self.assertEqual(rows.by_hand(self.top), [f"{path}:{len(self.text(path).splitlines())}: number 9 was written by hand: leave the next one to `kit decide`"])
        self.assertIn("WRONG  docs/DECISIONS.md", self.kit("plan", "check", code=1))


class Read(Project):
    def test_a_read_changes_no_byte(self):
        odd = "﻿# B\r\n\n| # | Batch | Status |\r\n|---|---|---|\n| 1 | `a`   A | ready |\r\n| 2 | no name | x\n```\n| # | Batch | Status |\n|---|---|---|\n| 3 | `code` | x |\n```\n"
        for text in (*FORMS.values(), odd, "", "no table\n", docs.form("backlog.md")):
            path = self.put("docs/BACKLOG.md", text)
            when = path.stat().st_mtime_ns
            book = rows.Backlog()
            self.assertEqual(book.table.text(), text)
            if book.rows:
                for verb in (["list"], ["list", "--ready"], ["next"], ["for", "a"]):
                    self.kit("plan", *verb)
                with contextlib.redirect_stdout(io.StringIO()):
                    cli.main(["plan", "check"])
            self.assertEqual((path.read_bytes().decode("utf-8"), path.stat().st_mtime_ns), (text, when))
        self.put("docs/BACKLOG.md", odd)
        self.assertEqual(rows.Backlog().ids, ["a", None])

    def test_what_is_not_there(self):
        self.assertIn("kit plan add", self.kit("plan", "list", code=1))
        self.assertIn("NOTHING", self.kit("plan", "next"))
        self.assertIn("no spec and no decision", self.kit("plan", "for", "x"))
        self.assertEqual((rows.order(), rows.landed(self.top, "x"), rows.by_hand(self.top)), ([], [], []))
        self.put("docs/BACKLOG.md", "| # | Batch | Status |\n|---|---|---|\n| 1 | `a` A | ready |\n")
        self.put("docs/BACKLOG.md", "").write_bytes(b"| # | Batch | Status |\n|---|---|---|\n| 1 | `a` \xff | ready |\n")
        self.kit("plan", "list")
        self.assertIn("line 3, is not UTF-8", self.his("x", "a", "--hold", code=1))


if __name__ == "__main__":
    unittest.main()
