"""`kit habits` over an invented project: a small database of the coding tool and a log of refusals."""
import contextlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import common
from habits import again, calls, cli, doubt, errors, look, owner, shell, waste

NOW = int(time.time())
HOUR, DAY = 3600, 86400
KIT_PARTS = ("lookup", "find", "pack", "plan", "tally", "branch")
FILES = ["src/engine/a.py", "src/ui/b.ts", "src/c.py", "src/own.py", "src/engine/util.py", "web/src/engine/util.py",
         "docs/DECISIONS.md", "docs/specs/x.md", "docs/workflow/lane-brief.md", "docs/BACKLOG.md", "README.md"]


def setUpModule():
    global EMPTY
    EMPTY = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    unittest.addModuleCleanup(EMPTY.cleanup)
    for name in FILES:
        path = Path(EMPTY.name, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x\n")
    for argv in (["init", "-q", "-b", "main"], ["config", "core.autocrlf", "false"], ["config", "maintenance.auto", "false"], ["add", "."], ["-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
        subprocess.run(["git", *argv], cwd=EMPTY.name, check=True)


def do(name, out="", error=None, code=0, **given):
    return name, given, out, error, code


def sh(command, out="", code=0):
    return do("shell", out, None, code, command=command)


def call(name, given, out="", error=None, code=0, step="m1"):
    text = next((str(given[k]) for k in ("command", "path", "pattern", "prompt") if given.get(k)), "")
    return calls.Call(0, step, name, given, text, calls.Out(out), error is not None, error or "", code)


class World(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=None if common.WIN else "/tmp")  # the one of macOS is long and looks like a key
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.top = Path(temp.name).resolve()
        self.main = self.top / "pro ject"
        shutil.copytree(EMPTY.name, self.main)
        os.chdir(self.main)
        (self.top / "data/opencode").mkdir(parents=True)
        self.db = sqlite3.connect(self.top / "data/opencode/opencode.db")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            create table session_v2 (id, parent_id, directory, title, metadata, agent, time_created, time_updated, time_busy, time_idle,
                tokens_input, tokens_output, tokens_reasoning, tokens_cache_read, tokens_cache_write);
            create table session_message (id, session_id, type, seq, time_created, time_updated, data);
            create table session_part (message_id, session_id, ordinal, type, time_created, time_updated, data);""")
        self.there = mock.Mock(side_effect=lambda part: part is None or part in KIT_PARTS)  # the parts a branch may not have yet
        for patch in (mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.top / "data")}), mock.patch.object(waste, "there", self.there)):
            patch.start()
            self.addCleanup(patch.stop)
        self.seq = 0

    def chat(self, sid, role, *steps, told=("Do the job.",), said=(), parent="root", age=HOUR):
        """`steps`: one call, or a list of calls that went in one step."""
        self.db.execute("insert into session_v2 values (?,?,?,?,null,?,?,?,?,?,0,0,0,0,0)",
                        (sid, parent, str(self.main), f"The {sid}", role, *((NOW - age) * 1000,) * 4))
        for text in told:
            self.message(sid, "user", age, {"text": text, "files": [], "agents": []})  # as the input box writes it
        for step in steps:
            mid = self.message(sid, "assistant", age, {"model": {"providerID": "p", "id": "m"}, "tokens": {
                "input": 10, "output": 5, "reasoning": 0, "cache": {"read": 1000 * self.seq, "write": 0}}})
            for i, (name, given, out, error, code) in enumerate(step if isinstance(step, list) else [step]):
                self.part(mid, sid, i, age, "tool", {"name": name, "state": {
                    "status": "error" if error else "completed", "input": given, "content": [{"type": "text", "text": out}],
                    "error": {"message": error} if error else None, "metadata": {"exit": code}}})
        for text in said:
            self.part(self.message(sid, "assistant", age, {}), sid, 0, age, "text", {"text": text})
        self.db.commit()

    def message(self, sid, kind, age, data):
        self.seq += 1
        at = (NOW - age) * 1000 + self.seq
        self.db.execute("insert into session_message values (?,?,?,?,?,?,?)", (f"m{self.seq}", sid, kind, self.seq, at, at, json.dumps(data)))
        return f"m{self.seq}"

    def part(self, mid, sid, i, age, kind, data):
        at = (NOW - age) * 1000 + self.seq
        self.db.execute("insert into session_part values (?,?,?,?,?,?,?)", (mid, sid, i, kind, at, at, json.dumps(data)))

    def refusals(self, *rows):
        """[(rule, minutes until it passed or None)]"""
        path = self.main / ".work/kit/refused.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps({"at": datetime.fromtimestamp(NOW - HOUR + i).isoformat(), "role": "builder", "session": f"s{i % 3}", "rule": rule,
                                            "tool": "shell", "what": "0123456789ab", "passed_after": after}) + "\n" for i, (rule, after) in enumerate(rows)))

    def habits(self, *argv, now=NOW, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = cli.main(["habits", *argv], now=now)
        self.assertEqual(got, code, out.getvalue())
        return out.getvalue()


class Findings(World):
    def test_three_wastes_and_two_that_only_look_so(self):
        for i in range(3):
            self.chat(f"b{i}", "builder", *[sh(f"Start-Sleep {n + 1}; git status --short") for n in range(3)])
            self.chat(f"r{i}", "reviewer", sh("python .kit/core/kit.py gate run", "5 passed"), do("read", "x" * 25_000, path="src/engine/a.py"))
        for i in range(5):  # looks so, is none: a test that sleeps, and long files read by the lines
            self.chat(f"x{i}", "builder", do("edit", path="src/c.py"), sh("python -m pytest -q -k 'Start-Sleep 5'", "FAILED test_a - AssertionError: assert 1 == 2", 1),
                      do("read", "x" * 25_000, path="src/engine/a.py", offset=1, limit=400))
        got = [x for x in self.habits().splitlines() if not x.endswith(tuple(again.DO.values()))]  # the chores of these chats have a test of their own
        self.assertEqual(len(got), 3, got)
        self.assertEqual([[w in line for w in ("sleeps", "test runs", "long files")].index(True) for line in sorted(got)], [0, 2, 1], got)
        self.assertIn("- builder: 9 x sleeps between looks, in 3 chats, e.g. \"Start-Sleep 1\" in b0. Do: start it in the background", "\n".join(got))

    def test_a_line_comes_once_until_it_grows(self):
        for i in range(3):
            self.chat(f"b{i}", "builder", *[sh(f"sleep {n + 1}") for n in range(3)])
        self.assertIn("9 x sleeps", self.habits())
        self.assertEqual(self.habits(), "1 told before and not grown: `kit habits --all`\n")
        self.assertIn("9 x sleeps", self.habits("--all"))
        self.assertNotIn("sleeps", self.habits("--since", "14d"))  # as many in more days is no growth
        self.chat("b9", "builder", *[sh(f"sleep {n + 1}") for n in range(9)])
        self.assertIn(f"18 x sleeps between looks, in 4 chats (told on {time.strftime('%m-%d', time.localtime(NOW))} with 9 in 7 days)", self.habits())
        self.assertIn("told before", self.habits())

    def test_at_most_ten_lines_and_the_rest_comes_next(self):
        for i in range(5):
            self.chat(f"b{i}", "builder", *[sh(f"tool{n}", f"fatal: {'abcdefghijkl'[n] * 9} is wrong", 1) for n in range(12)])
        first, second = self.habits().splitlines(), self.habits().splitlines()
        self.assertEqual((len(first), first[-1]), (10, "4 more: `kit habits` again"))  # twelve errors, and no call of `kit`
        self.assertEqual((len(second), second[-1]), (5, "9 told before and not grown: `kit habits --all`"))
        self.assertFalse(set(first) & set(second))

    def test_nothing_says_none(self):
        self.assertEqual(self.habits(), "none\n")
        for word, want in (("routines", "none: nothing"), ("refusals", "none: no guard"), ("doubt", "none: no code"), ("reads", "none: no chat")):
            with self.subTest(word):
                self.assertTrue(self.habits(word).startswith(want))

    def test_the_owner_is_told_a_number_and_an_agent_has_no_role(self):
        for i in range(3):
            self.chat(f"g{i}", "general", sh("git status"))
            self.chat(f"c{i}", "coordinator", sh("git status"), said=[f"Merged 21{i}, more to come."], parent=None)
        got = self.habits()
        self.assertIn("a caller: 3 x agents started without a role", got)
        self.assertIn('coordinator: 3 x texts to the owner that name a thing only by its number or short name, in 3 chats, e.g. "Merged 210, more to come."', got)

    def test_a_role_that_never_calls_the_kit(self):
        for i in range(3):
            self.chat(f"b{i}", "builder", [sh(f"git log {n}") for n in range(10)])
        self.assertIn("builder: 3 x not one call of `kit`", self.habits())
        self.chat("b3", "builder", [sh(f"python .kit/core/kit.py ready x{n}") for n in range(10)])
        self.assertNotIn("not one call", self.habits("--all"))

    def test_one_chat_with_where_its_tokens_went(self):
        self.chat("ses_long1", "builder", sh("Get-Content big.log", "x" * 8000), *[sh(f"sleep {n + 1}") for n in range(3)])
        got = self.habits("chat", "ses_long1")
        for part in ("ses_long1, builder: The ses_long1", "4 requests. Context: 1k at first", "logs  ", "- 6k tokens, 8k characters, logs: Get-Content big.log", "3 x sleeps between looks"):
            self.assertIn(part, got)
        with self.assertRaises(common.Refused):
            self.habits("chat", "ses_none")

    def test_a_chat_that_wasted_nothing_is_no_find(self):
        self.chat("ses_well", "coordinator", sh("git status"))
        self.chat("ses_long1", "builder", *[sh(f"sleep {n + 1}") for n in range(3)])
        self.assertIn("nothing stands out", self.habits("chat", "ses_well"))
        self.assertEqual(self.habits("chat", "ses_well", "--finds").strip(), "none")

    def test_the_finds_fit_into_the_message_of_the_tick(self):
        """It passes on so many lines, and the finds stood behind the table: the coordinator paid for a message without one."""
        from tick import run
        self.chat("ses_long1", "coordinator", *[sh(f"sleep {n + 1}") for n in range(6)])
        lines = [x for x in self.habits("chat", "ses_long1", "--finds").splitlines() if x.strip()]
        self.assertIn("6 x sleeps between looks", "\n".join(lines[:run.LINES]))
        self.assertLessEqual({*lines}, {*self.habits("chat", "ses_long1").splitlines()})

    def test_what_a_role_reads(self):
        big = "x" * 40_960
        self.chat("b", "builder", *[do("read", big, path=str(self.main / "src/engine/a.py"))] * 2, do("read", "y" * 2048, path="AGENTS.md"), *[sh("git status")] * 8)
        got = " ".join(self.habits("reads").split())
        self.assertIn("| builder | 1 | 82 | 2 | src/engine/a.py 80, AGENTS.md 2 |", got)
        self.assertIn("| code: src/engine | 80 | 2 | 2 | 80 | 1 | 40 |", got)

    def test_arguments(self):
        for argv in (["chat"], ["routines", "x"], ["--role", "builder"], ["doubt", "--all"], ["--top", "0"], ["nope"]):
            with self.subTest(argv), self.assertRaises(common.Refused):
                self.habits(*argv)
        self.assertIn("kit habits routines", self.habits("--help"))


class Refusals(World):
    def test_a_rule_that_is_passed_soon_is_a_fault_of_the_kit(self):
        self.refusals(*[("git-guard: a", 0)] + [("git-guard: a", 3)] * 4 + [("git-guard: a", None)], *[("role-guard: b", None)] * 6, *[("role-guard: c", 40)] * 6)
        got = self.habits("refusals")
        self.assertEqual([(x.split("|")[1].strip(), x.split("|")[2].strip(), x.split("|")[3].strip(), "WRONG?" in x) for x in got.splitlines()[2:5]],
                         [("git-guard: a", "6", "5", True), ("role-guard: b", "6", "0", False), ("role-guard: c", "6", "0", False)])
        line = self.habits()
        self.assertEqual(line.count("\n"), 1)
        self.assertIn('- the kit: 6 x refusals, 5 of them passed within 15 minutes, in 3 chats, e.g. "git-guard: a". Do: a fault of the kit', line)
        self.assertIn("told before", self.habits())

    def test_a_broken_line_is_counted_not_read(self):
        self.refusals(("git-guard: a", 1))
        with open(self.main / ".work/kit/refused.jsonl", "a") as f:
            f.write('{"at": "2026\n[]\n')
        self.assertIn("2 lines of .work/kit/refused.jsonl cannot be read", self.habits("refusals"))


class Routines(World):
    def test_three_times_by_hand_and_the_dearest_first(self):
        for i in range(3):
            self.chat(f"c{i}", "coordinator", sh(f"git worktree list; Get-Content .work/job-{i}/report.md", "x" * 5000), sh(f"git fetch; git status --short {i}"),
                      *[sh("npm run lint; npm run build")] * (i < 2), sh("python .kit/core/kit.py batch"))
        got = again.again("agents", now=NOW)
        self.assertEqual([(x["what"], x["times"], x["chats"]) for x in got],
                         [("git worktree + Get-Content + .work/<job>/report.md", 3, 3), ("git fetch + git status", 3, 3)])
        self.assertIn("job-0/report.md", got[0]["example"])
        self.assertIn("| git worktree", self.habits("routines"))

    def test_the_three_dearest_are_told_by_themselves_once_a_day(self):
        chores = [f"git {word} --all; git status --short" for word in ("worktree", "fetch", "branch", "tag", "remote")]

        def more(times, *some):
            for n in some:
                self.chat(f"c{self.seq}", "coordinator", *[sh(chores[n], "x" * (5000 - 900 * n))] * times)

        def told(**when):
            return {line.partition(" x ")[2].partition(",")[0] for line in self.habits(**when).splitlines() if line.endswith(tuple(again.DO.values()))}
        more(3, 1, 2, 3, 4)
        self.assertEqual(told(), {"git fetch + git status", "git branch + git status", "git tag + git status"})
        self.assertIn("Do: one script or one command for it", self.habits("--all"))
        self.assertEqual(told(), set())
        more(3, 0)
        with mock.patch.object(again, "again", side_effect=AssertionError("a look at them takes most of a minute")):
            self.assertEqual(told(now=NOW + 20 * HOUR), set())
        self.assertEqual(told(now=NOW + 25 * HOUR), {"git worktree + git status"})
        more(9, 1)
        self.assertEqual(told(now=NOW + 50 * HOUR), {"git fetch + git status"}, "it grew")

    def test_what_else_comes_back(self):
        for i in range(3):
            self.chat(f"b{i}", "builder", *[sh(f"function Cut($x) {{ $x }}; Cut {n}") for n in range(4)], do("read", "x" * 100, path="docs/BACKLOG.md"),
                      sh("python tools/report.py all", "x" * 9000), do("subagent", agent="helper", prompt=f"Follow docs/helper.md for job {i}."))
        self.assertEqual({(x["what"], x["times"], x["kind"]) for x in again.again("agents", now=NOW)}, {
            ("function cut", 12, "function"), ("read docs/BACKLOG.md", 3, "read"), ("tools/report.py all", 3, "long answer"), ("start helper: docs/helper.md", 3, "start")})

    def test_what_the_owner_asks_again(self):
        asks = ["Show me the open jobs", "show me open jobs please", "can you show the open jobs?", "Make the button blue", "make a button red", "[watch] show the open jobs"]
        self.chat("c", "coordinator", told=asks, parent=None)
        self.chat("b", "builder", told=["Show me the open jobs"] * 4)  # an agent's words are not the owner's
        got = again.again("owner", now=NOW)
        self.assertEqual([(x["what"], x["times"], x["example"]) for x in got], [("Show me the open jobs", 3, "can you show the open jobs?")])
        with self.assertRaises(ValueError):
            again.again("nobody")


class Doubt(World):
    def test_a_place_that_two_doubt(self):
        lane = "Follow docs/workflow/lane-brief.md."
        mine = str(self.top / "pro ject-wt/lane1/src/engine/a.py")
        self.chat("d1", "builder", do("read", path=mine, offset=100, limit=40), do("read", path="D:/other/zzz.py"),
                  do("read", path=str(self.top / "pro ject-wt/lane1/docs/DECISIONS.md")), told=[lane])
        self.chat("d2", "builder", do("grep", pattern="clamp", path="src/engine/a.py"), sh("git blame -L 120,130 -- src/engine/a.py"), told=[lane])
        self.chat("d3", "builder", sh("Select-String -Path src/ui/b.ts -Pattern hop; git grep -e hop -- docs/specs"), told=[lane],
                  said=["Done.\n\ndoubt: `src/engine/a.py:120` | why the double clamp?\n- doubt: src/ui/b.ts:7 is it used?\nI doubt: this is no place"])
        # its own job, too long ago, no reason, and a role whose work it is
        self.chat("d4", "builder", do("read", path="src/own.py"), do("read", path="docs/specs/x.md"), do("read", path="src/ui/b.ts"),
                  do("grep", pattern="hop", path="docs/specs"), do("edit", path="src/ui/b.ts"), told=[lane, "Build x: fix src/own.py, the spec is docs/specs/x.md."])
        self.chat("d5", "builder", do("read", path="src/c.py"), *[sh(f"python tools/x.py {i}") for i in range(5)], do("read", path="docs/DECISIONS.md"),
                  told=[lane, "doubt: src/c.py:3 | quoted, no report"])
        self.chat("d6", "builder", do("read", path="src/c.py"), do("read", path="docs/BACKLOG.md"), do("read", path="src/c.py"), do("grep", pattern="hop", path="docs"))
        self.chat("rev", "reviewer", do("read", path="src/ui/b.ts"), do("read", path="docs/DECISIONS.md"))
        got = self.habits("doubt").splitlines()
        self.assertEqual([x.strip() for x in got[3].strip("|").split("|")], ["src/engine/a.py", "3", "1", "2", "100-139, 120-130, 120", "why the double clamp?"])
        self.assertEqual(len(got), 4, got)  # `b.ts` was doubted in one chat only
        self.assertIn("A job for the architect", got[0])

    def test_a_path_from_anywhere(self):
        files = doubt.Files(FILES)
        for path, want in (("C:\\Wt\\L\\Web\\Src\\Engine\\util.py", "web/src/engine/util.py"), ("/x/src/engine/util.py", "src/engine/util.py"), ("util.py", None),
                           ("b.ts", "src/ui/b.ts"), ("engine/a.py:12", "src/engine/a.py"), ("D:/other/zzz.py", None), ("", None)):
            with self.subTest(path):
                self.assertEqual(files.find(path), want)
        self.assertEqual(files.find("D:\\w\\docs", "dirs"), "docs")
        some = [call("shell", {"command": x}) for x in ("git log -L 5,9:src/engine/a.py", "git blame -L 5,+4 src/engine/a.py", "Get-Content src/engine/a.py > src/c.py")]
        self.assertEqual(doubt._events(some, files)[0], [(1, "blame", "src/engine/a.py", "5-9"), (2, "blame", "src/engine/a.py", "5-8")])


class Rules(World):
    def test_which_rule_a_call_meets(self):
        long, code = "word " * 301, "Do it:\n```py\nx\n```"
        for role, name, given, out, want in (
                ("builder", "shell", {"command": "git grep -n 'def main' -- src"}, "", {"find-code"}),
                ("builder", "shell", {"command": "rg \"class Tree\""}, "", {"find-code"}),
                ("builder", "shell", {"command": "git grep -n 'def main' -- src/engine/a.py"}, "", set()),  # one file: no search for it
                ("builder", "shell", {"command": "git grep -n 'def main'; git grep -n clamp -- src"}, "", set()),  # the second has no better way
                ("builder", "shell", {"command": "Select-String -Path docs/*.md -Pattern hop"}, "", {"find-docs"}),
                ("builder", "shell", {"command": "git commit -m 'git grep def main'"}, "", set()),
                ("reviewer", "shell", {"command": "git diff main...work | head -500"}, "", {"whole-change"}),
                ("reviewer", "shell", {"command": "git diff --stat main...work"}, "", set()),
                ("reviewer", "shell", {"command": "git diff main...work -- --stat"}, "", set()),
                ("builder", "shell", {"command": "git diff main...work"}, "", set()),  # a reviewer's rule
                ("coordinator", "shell", {"command": "foreach ($w in $all) { git -C $w log -1 --oneline }"}, "", {"job-list"}),
                ("coordinator", "shell", {"command": "sqlite3 opencode.db .tables"}, "", {"into-chats"}),
                ("coordinator", "shell", {"command": "Add-Content docs/BACKLOG.md '- new'"}, "", {"plan-by-hand"}),
                ("designer", "shell", {"command": "python -m unittest discover"}, "", {"raw-tests"}),
                ("coordinator", "subagent", {"prompt": long}, "", {"long-message"}),
                ("coordinator", "subagent", {"prompt": code}, "", {"how-message"}),
                ("builder", "read", {"path": "C:/t/opencode/tool-output/x"}, "x" * 13_000, {"own-output"}),
                ("reviewer", "read", {"path": ".work/x/pack.md"}, "x" * 30_000, set()),
                ("builder", "shell", {"command": "type x"}, "x" * 15_000, {"big"})):
            with self.subTest(role=role, given=str(given)[:60]):
                self.assertEqual(set(waste.hits(role, [call(name, given, out)])), want)
        self.there.side_effect = lambda part: part is None  # what the kit does not have is no advice
        self.assertEqual(waste.hits("builder", [call("shell", {"command": "git grep -n 'def main' -- src"})]), {})

    def test_what_only_many_calls_show(self):
        look_up = lambda n, out: call("shell", {"command": f"git grep -n word{n} -- src"}, out, step=f"m{n}")  # noqa: E731
        for name, some, want in (
                ("five that could go at once", [look_up(n, "src/a.py:1:x") for n in range(6)], {"one-by-one": 5}),
                ("each led to the next", [look_up(n, f"see word{n + 1}") for n in range(6)], {}),
                ("each a try after a miss", [look_up(n, "") for n in range(6)], {}),
                ("in one step", [look_up(n, "src/a.py:1:x")._replace(step="m") for n in range(6)], {}),
                ("by hand", [look_up(n, "")._replace(step="m") for n in range(15)], {"lookups": 15}),
                ("steps of one", [call("edit", {"path": f"{n}"}, step=f"m{n}") for n in range(20)], {"one-call": 20}),
                ("the same", [call("shell", {"command": "npm run build"})] * 3 + [call("write", {"path": "a"})] * 3, {"same-command": 3, "rewrites": 3}),
                ("wrong twice", [call("edit", {"path": "a"}, error="no 1"), call("edit", {"path": "a"}, error="no 2")], {"same-error": 2}),
                ("a folder each time", [call("shell", {"command": f"cd 'a b'; tool {n}"}, step="m") for n in range(10)], {"cd": 10}),
                ("a guard", [call("edit", {"path": "a"}, error="gate: not yours")] * 2, {})):
            with self.subTest(name):
                self.assertEqual({k: n for k, (n, _) in waste.hits("builder", some).items()}, want)

    def test_errors(self):
        """The name of the trap, the line without what differs, or nothing."""
        for command, out, code, want in (
                ("git grep -n x -A3", "fatal: unable to resolve revision: -A3", 128, "trap:git grep, options behind the pattern"),
                ("rg x", "rg: The term 'rg' is not recognized as a name of a cmdlet", 1, "trap:ripgrep is missing"),
                ("git log | head -3", "head: The term 'head' is not recognized as a name of a cmdlet", 0, "trap:a command that PowerShell does not have"),
                ("git log", "head: The term 'head' is not recognized as a name of a cmdlet", 0, None),
                ("cat a/b", "cat: a/b: No such file or directory", 1, "trap:a guessed path"),
                ("make", "fatal: job 17 at C:\\x\\y.c lost 0a1b2c3d", 2, "error:fatal: job N at <path> lost <sha>"),
                ("pytest", "E   ValueError: 3", 1, None), ("run", "ValueError: 3", 0, None),
                ("git log", "fatal: x", 0, None), ("Get-Content x", "12: raise ValueError: no", 1, None)):
            with self.subTest(command):
                self.assertEqual(next((x[0] for x in errors.of([call("shell", {"command": command}, out, code=code)])), None), want)
        broken = "\x1b[31mGet-Item: \x1b[0m\nLine |\n   1 |  Get-Item x\n     | Cannot find path 'C:\\x'\n     | because it does not exist."
        self.assertEqual(errors.of([call("shell", {"command": "Get-Item x"}, broken, code=1)])[0][3], "Cannot find path 'C:\\x' because it does not exist.")

    def test_a_shell_line(self):
        self.assertEqual(shell.commands("a 'x; y' | b; foreach ($i in 1) { c; d | e }\nf && g"),
                         [["a 'x; y'", "b"], ["foreach ($i in 1) { c; d | e }"], ["f"], ["g"]])
        for stage, want in (("git -C 'a b' grep -n -e one -e two -- src docs/", ("|", ["src", "docs"])), ("Select-String -Path a.md,b.md -Pattern 'x y'", ("x y", ["a.md", "b.md"])),
                            ("$x = rg -g '*.py' word", ("word", [])), ("findstr /s /i word *.md", ("word", ["*.md"])), ("git log", None)):
            with self.subTest(stage):
                self.assertEqual(shell.search(stage), want)
        for path in (self.main / "src/a.py", self.top / "pro ject-wt/lane/src/a.py", "./src/a.py", "src\\a.py"):
            self.assertEqual(shell.inside(path), "src/a.py")

    def test_what_is_said_by_number(self):
        for text, want in (("Merged 212.", True), ("Row 7 is next.", True), ("`small-job` waits on you.", True), ("The menu job, \"make it blue\" (212), is in.", False),
                           ("It took 212 ms, 340 tests passed.", False), ("over 300 of the 512 chats", False), ("See src/a.py:212 and 2026-12-01.", False), ("`npm` runs.", False)):
            with self.subTest(text):
                self.assertEqual(owner.by_number(text), want)

    def test_a_secret_is_hidden(self):
        self.assertNotIn("hunter2hunter2", calls.short("curl -H 'password: hunter2hunter2' x"))
        said, key, bot = "password: hunter2hunter2", "q7Hd9sKe2Lw8Zx4Vb6Nm1Tf3", "123456789:" + "AAabcdefghijklmnopqrstuvwxyzabcdefg"
        again = [do("shell", "", "no", command="curl https://x.example/" + "a" * 36 + "?q=gh" + "p_" + "Zebra1" * 6)] * 3 + [do("shell", "", "no", command=f"curl -H 'Authorization: Bearer {key}' https://x.example/a")] * 3
        named = [sh(f"curl https://x.example/file/bot{bot}/a.json; git status"), do("read", "x" * 90_000, path=f"src/gh" + "p_" + "Zebra1" * 6 + "/a.md")]
        for i in range(5):
            self.chat(f"b{i}", "builder", sh(f"login '{said}'; sleep 1", f"fatal: no login with {said}", 1), do("subagent", agent="helper", prompt=f"{said}, log in"),
                      *[sh(f"sleep {n}; login '{said}'") for n in range(8)], *again, *named,
                      said=[f"doubt: `{said.replace(' ', '')}` | {said}", "doubt: `password:83749201` | why", f"doubt: `src/c.py` | {said}"])
        self.db.execute("update session_v2 set title = ?", (said,))
        self.db.commit()
        for argv in ([], ["--all"], ["routines"], ["doubt"], ["reads"], ["chat", "b0"]):
            with self.subTest(argv):
                got = self.habits(*argv)
                self.assertFalse(got.startswith("none"), got)
                self.assertNotRegex(got, "hunter2|Hd|abcdefgh|Zebra|83749201")
        kept = (self.main / ".work/kit/habits.json").read_text(encoding="utf-8")
        self.assertIn("error:", kept)
        self.assertNotRegex(kept, "hunter|Hd|abcdefgh|Zebra")  # its digits are counted away

    def test_no_way_out_shows_a_key(self):
        """One invented login of each kind, at every place where a chat holds a text, through all that this part prints, saves, hands
        on or refuses; `pad` lets each cut of a text fall into it. Four letters of one are too many."""
        key = "gh" + "p_" + "Zebr1a" * 6
        kinds = {"a key": key, "NAME=value": "DB_PASSWORD=Quag77xyz", "a header": "Authorization: Bearer Okap1Hd9sKe2Lw8Zx4Vb6Nm1", "a url": "https://bob:Tapi55zzz@h.example/x.json",
                 "JSON": '{"password": "Bong88w9w"}', "the next line": "password:\nDugo66q7q", "a cut key": key[:16] + "\n     | " + key[16:], "a key cut before its digit": "gh" + "p_ZebrAbZebrCd\n     | " + "Zebr1a" * 4, "a colour in it": key[:12] + "[31m" + key[12:], "a PIN": "Kennwort: Quag77x",
                 "a cut header": "Bearer Okap1Hd9sKe2Lw8Zx4\n     | Okap1Vb6Nm1Tf3",
                 "a name of a file": f"src/{key}.py", "a password as a file": "PASSWORD=Quag77.json"}
        for kind, text in kinds.items():
            for pad in (0, 52, 62, 82, 580, 3990):
                for name in ("session_v2", "session_message", "session_part"):
                    self.db.execute(f"delete from {name}")
                (self.main / ".work/kit/habits.json").unlink(missing_ok=True)
                filler = f"{('see ' * 1000)[:pad - 1]} " * bool(pad)
                said, wide = filler + text, " " * pad + text  # blanks go when a text is made one line: then it stands before the cut
                for i in range(5):
                    wrong = [do("shell", "", x, command=x) for x in (said, wide) for _ in range(3)]
                    broken = "Line |\n   1 |  x\n     | " + f"Cannot find path '{filler}' {text}"
                    self.chat(f"b{i}", "builder", *wrong, sh(said, f"fatal: {text}\nfatal: {said}", 1), sh("Get-Item x", broken, 1), *[sh(f"sleep {n}; curl -s '{said}'") for n in range(3)],
                              *[sh(f"git status; cat a{n}.json; curl {text}") for n in range(3)], *[do("read", "x" * 25_000, path=x) for x in (said, text) for _ in range(3)], *[do("write", path=text)] * 3,
                              *[do("subagent", agent=text, prompt=x + " ```x``` ") for x in (said, wide, f"C:/x/{text}/y.md")], do("grep", pattern=text), do(text, "", text, path="a"),
                              sh(f"function f{{ {text} }}"), told=(said,), said=[f"doubt: `src/c.py:3` | {said}", f"doubt: `{text}` | x", f"doubt: {text} | x", f"Row 7: {said}", f"doubt: `x/{text}:83` | x"])
                    self.chat(f"o{i}", text, sh("a"), do("question", questions=[{"question": f"Row 7? {said}", "options": [{"label": text}]}]), told=(f"{text} please the menu blue",), parent=None,
                              said=[f"Row 7: {text}"])
                self.db.execute("update session_v2 set title = ? || id", (said,))
                self.db.commit()
                got = {"again": json.dumps([again.again(who, 7, NOW) for who in ("agents", "owner")]), "findings": json.dumps(look.findings((NOW - 7 * DAY) * 1000, NOW))}
                for argv in ([], ["--all"], ["routines", "--top", "99"], ["doubt"], ["reads"], ["chat", "b0"], ["chat", "o0"]):
                    got[" ".join(argv)] = self.habits(*argv)
                with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(common.Refused) as no:
                    self.habits("chat", "nobody")
                got |= {"refused": f"{no.exception}{err.getvalue()}", "saved": (self.main / ".work/kit/habits.json").read_text(encoding="utf-8")}
                for where, out in got.items():
                    with self.subTest(kind=kind, pad=pad, where=where):
                        self.assertNotRegex(out, "(?i)Zebr|ebr.a|Quag|Okap|Tapi|Bong|Dugo")
                self.assertIn("<masked>", got["--all"])

    def test_there_is_one_door(self):
        """A new line of this part cannot forget to hide: only `calls.py` reads a text of a chat, and hands on none that is not clean."""
        for path in sorted(Path(calls.__file__).parent.glob("*.py")):
            with self.subTest(path.name):
                other = re.findall(r"\.execute\(|json_extract|\bread\.chats\(|\.messages\(|\._raw|engine\(\)", path.read_text(encoding="utf-8"))
                self.assertEqual(bool(other), path.name == "calls.py", other)
        self.assertEqual((calls.joined(["at DB_PASS", "WORD=Quag77xyz", "and"]), calls.joined(["no", "key"])), ("at DB_PASSWORD=<masked>", "no key"))  # broken in the name
        given = {"pin": 83749201, "tokens": 120000, "key": 5000, "secret": True, "Kennwort": "gnu"}
        self.assertEqual(calls.clean(given), {**given, "pin": calls.GONE, "Kennwort": calls.GONE})
        self.assertEqual(calls.hide("rate(total[5m]) and x[10m]"), "rate(total[5m]) and x[10m]")
        self.assertNotIn("hunter2", f"{calls.Out('password: hunter2')} {calls.Out('password: hunter2')!r} {[calls.Out('password: hunter2')]}")

    def test_the_rate_counts(self):
        told = {"a": {"at": NOW, "times": 10, "days": 7}}
        for times, days, want in ((19, 7, 0), (20, 7, 1), (3, 1, 1), (2, 1, 0)):
            with self.subTest(times=times, days=days):
                self.assertEqual(len(look.fresh([{"key": "a", "times": times}], days, told)), want)


if __name__ == "__main__":
    unittest.main()
