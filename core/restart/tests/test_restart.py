"""`kit restart` over a made-up OpenCode, killed at every step. What the real one does with cut sessions: by_hand.py."""
import contextlib
import io
import json
import os
import sqlite3
import sys
import types
from pathlib import Path
from unittest import mock

CORE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(CORE), str(CORE / "engine/tests")]
import kit  # noqa: E402
kit.PARTS.setdefault("restart", "restart")
kit.built()
import common  # noqa: E402
import selftest  # noqa: E402
from engine import opencode as engine  # noqa: E402
from restart import cli, restart, tool  # noqa: E402
from scratch import Project  # noqa: E402

YES = {"sid": "ses_owner", "at": "2030-01-01T10:00:00", "text": "restart it now"}


class Killed(BaseException):
    """The process ends here. No `except` of the code may see it."""


class Clock:
    now = 1_900_000_000.0

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, seconds):
        self.now += seconds


class OpenCode:
    """`takes`: the cut turns it takes up by itself. `up`: what of `restart` and `start` brings a server up."""

    def __init__(self, clock, sessions, takes=(), up=("restart",), stays=False):
        self.clock, self.sessions, self.takes, self.up, self.stays = clock, sessions, takes, up, stays
        self.id, self.starts, self.said, self.turns, self.calls, self.kill_at = "first", [], {}, {}, 0, 0
        self.roles, self.deaf, self.cuts = {"ses_boss": "coordinator"}, set(), 0
        self.hangs = False  # its process is there, and it says nothing
        self.ended = set()  # commands that ended between the list and the cut

    def step(self):
        self.calls += 1
        if self.calls == self.kill_at:
            raise Killed

    def server(self):
        self.step()
        return self.id

    def answers(self):
        return bool(self.id)

    def lives(self):
        return self.id or ("first" if self.hangs else None)

    def role(self, sid):
        return self.roles.get(sid)

    def cut(self):
        self.cuts += 1
        self.step()
        return [dict(x) for x in self.sessions]

    def _go(self, how):
        self.starts.append(how)
        if self.stays:
            return "it cannot stop"
        self.id = None
        self.step()  # between the end of the old one and the start of the new one
        if how in self.up:
            self.id = f"server {len(self.starts)}"
            self.turns = {sid: self.clock.time() * 1000 + 1 for sid in self.takes}
        self.step()
        return "" if self.id else "Error: port is taken\n    at x (y.js:1) {\n}"

    def restart(self):
        return self._go("restart")

    def start(self):
        return self._go("start")

    def went_on(self, sid, since, works):
        return self.turns.get(sid, 0) > since

    def hit(self, sid, calls, late):
        return [what for what in calls.values() if what not in self.ended]

    def tell(self, sid, text, key):
        self.step()
        if sid in self.deaf:
            common.refuse("guard not loaded: main-guard", "kit status")
        if self.said.setdefault((sid, key), text) != text:
            common.refuse(f"key {key!r} was sent with another text", "a new key")
        self.turns.setdefault(sid, self.clock.time() * 1000 + 1)  # it wakes the session
        self.step()  # it is said, and not yet written down
        return True


def one(sid, works="", jobs=(), project="here", role="builder", closed=False, stopped=False):
    return {"id": sid, "project": project, "role": role, "title": sid[4:], "closed": closed, "stopped": stopped, "works": works, "jobs": list(jobs), "calls": {x: x for x in [works, *jobs] if x.startswith("shell")}}


BOSS = one("ses_boss", "shell `kit restart`", role="coordinator")
TURN, WAITS, STUCK = one("ses_turn", "shell `make`", ["shell `serve`"]), one("ses_waits", jobs=["shell `test all`"], project="other"), one("ses_stuck", "an answer")


class Restart(Project):
    def setUp(self):
        super().setUp()
        self.clock, self.shown = Clock(), []
        for patch in (mock.patch.object(restart, "time", self.clock), mock.patch.object(restart, "show", self.shown.append),
                      mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": "ses_boss"})):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, tool, words="restart it", minutes=2, dry=False, off=False, found=YES):
        """Its code, what it printed, and the commands it started."""
        out, asked = io.StringIO(), mock.Mock(owner_said=lambda words, days: found)
        with contextlib.redirect_stdout(out), mock.patch.object(common, "engine", lambda: asked), mock.patch.object(common, "detach") as begun:
            try:
                code = restart.ask(minutes, words, dry, off, tool)
            except common.Refused as e:
                code = e.code
                print(e)
        return code, out.getvalue(), [c.args[0][-2:] for c in begun.call_args_list]

    def job(self, tool):
        with contextlib.redirect_stdout(io.StringIO()):
            return restart.job(tool)

    def kept(self, name="restart.json"):
        return common.read(restart._file(name))

    def told(self, tool):
        return sorted(sid for sid, _ in tool.said)

    def test_killed_at_any_step_and_run_again(self):
        for up in (("restart",), ("start",)):
            at, whole = 0, False
            while not whole:
                at += 1
                restart._file().unlink(missing_ok=True)
                tool = OpenCode(self.clock, [BOSS, TURN, WAITS, STUCK], takes=["ses_turn", "ses_boss"], up=up)
                self.assertEqual(self.ask(tool)[0], 0)
                tool.calls, tool.kill_at = 0, at
                try:
                    self.job(tool)
                    whole = True
                except Killed:
                    if not tool.id:  # nobody can ask in a chat before they started it
                        tool.id, tool.turns = "the owner's", {sid: self.clock.time() * 1000 + 1 for sid in tool.takes}
                    self.assertEqual(self.ask(tool)[2], [["restart", "--job"]])
                    self.job(tool)
                with self.subTest(up=up, killed_at=at):
                    self.assertEqual((self.kept()["stage"], tool.starts.count("restart")), ("done", 1))
                    self.assertNotIn("NOT TOLD", "".join(tool.said.values()))
                    self.assertEqual(self.told(tool), ["ses_boss", "ses_stuck", "ses_turn", "ses_waits"])  # each once: a second text of one key is refused
                    self.assertEqual(self.job(tool), 0)
                    self.assertEqual(len(tool.said), 4)
            self.assertGreater(at, 9)

    def test_who_is_told_what(self):
        tool = OpenCode(self.clock, [BOSS, TURN, WAITS, STUCK, one("ses_shut", jobs=["shell `x`"], closed=True), one("ses_halt", jobs=["shell `z`"], stopped=True), one("ses_deaf", jobs=["shell `y`"]), one("ses_left", "shell `gate`")], takes=["ses_turn"])
        tool.deaf = {"ses_deaf"}
        self.ask(tool)
        self.assertEqual(self.job(tool), 0)
        said = {sid: text for (sid, _), text in tool.said.items()}
        for sid, there, not_there in (("ses_waits", ["shell `test all`", "start again"], ["your turn"]), ("ses_stuck", ["cut your turn"], ["may still run"]),
                                      ("ses_left", ["cut shell `gate`", "may still run"], []),
                                      ("ses_turn", ["shell `make`, shell `serve`", "may still run"], ["your turn"]),
                                      ("ses_boss", ["here: builder \"turn\" (ses_turn): went on by itself, told what may still run", "other: builder \"waits\" (ses_waits): told",
                                                    "(ses_shut): closed, not told", "(ses_halt): stopped by the owner, not told", "(ses_deaf): NOT TOLD: guard not loaded"], ["(ses_boss)"])):
            with self.subTest(sid=sid):
                self.assertEqual([x for x in there if x not in said[sid]] + [x for x in not_there if x in said[sid]], [])
        self.assertEqual(sorted(said), ["ses_boss", "ses_left", "ses_stuck", "ses_turn", "ses_waits"])

    def test_a_command_that_had_ended_before_the_cut(self):
        for ended, ses_turn, ses_waits in (({"shell `make`"}, "shell `serve`", None), ({"shell `make`", "shell `serve`"}, None, None), ({"shell `test all`"}, "shell `make`, shell `serve`", None),
                                           (set(), "shell `make`, shell `serve`", "shell `test all`")):
            with self.subTest(ended=ended):
                restart._file().unlink(missing_ok=True)
                tool = OpenCode(self.clock, [BOSS, TURN, WAITS], takes=["ses_turn"])
                tool.ended = ended | ({"shell `test all`"} if ses_waits is None else set())
                self.ask(tool), self.job(tool)
                said = {sid: text.partition("It cut ")[2].partition(". ")[0] or None for (sid, _), text in tool.said.items()}
                self.assertEqual((said.get("ses_turn"), said.get("ses_waits")), (ses_turn, ses_waits))
                self.assertIn("(ses_waits): " + ("told" if ses_waits else "its command had ended before"), "".join(tool.said.values()))

    def test_called_off(self):
        tool, begun = OpenCode(self.clock, [WAITS]), self.clock.now
        self.assertIn("no restart waits", self.ask(tool, None, off=True)[1])
        self.ask(tool, minutes=30)
        sleep = self.clock.sleep
        self.clock.sleep = lambda seconds: (sleep(seconds), self.clock.now - begun > 60 and self.kept()["stage"] == "asked" and self.ask(tool, None, off=True))
        self.assertEqual((self.job(tool), self.kept()["stage"], tool.starts, tool.said), (0, "off", [], {}))
        self.assertLess(self.clock.now - begun, 70)
        self.assertIn("one yes is one restart", self.ask(tool)[1])  # nor does the old yes bring it back
        self.clock.sleep = sleep
        self.ask(tool, found={**YES, "at": "2030-01-01T11:00:00"})
        self.job(tool)
        self.assertIn("no restart waits", self.ask(tool, None, off=True)[1])
        for stage in restart.UNDONE:
            common.write(restart._file(), {**self.kept(), "stage": stage})
            self.assertIn("too late", self.ask(tool, None, off=True)[1])
            self.assertEqual(self.kept()["stage"], stage)
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": "ses_lane"}):
            self.assertIn("the coordinator's", self.ask(tool, None, off=True)[1])

    def test_nobody_can_be_told(self):
        tool = OpenCode(self.clock, [BOSS, WAITS])
        tool.deaf = {"ses_boss", "ses_waits"}  # a guard of the project does not stand
        self.ask(tool)
        self.assertEqual((self.job(tool), self.kept()["stage"], len(self.shown)), (1, "failed", 1))
        self.assertIn("(ses_waits): NOT TOLD", restart._file("restart-failed.txt").read_text(encoding="utf-8"))
        tool.deaf = set()
        self.ask(tool)
        self.assertEqual((self.job(tool), self.kept()["stage"], tool.starts, self.told(tool)), (0, "done", ["restart"], ["ses_boss", "ses_waits"]))

    def test_a_look_at_the_server_fails(self):
        half = lambda: common.refuse("service.json is not valid JSON", "x")
        def locked():
            raise PermissionError("opencode.exe is being replaced")
        for at, fails in ((1, lambda: None), (1, half), (2, half), (2, locked)):
            with self.subTest(at=at, fails=fails):
                restart._file().unlink(missing_ok=True)
                tool = OpenCode(self.clock, [BOSS, WAITS])
                self.ask(tool)
                looks, real = [], tool.server
                tool.server = lambda: looks.append(1) or (fails() if len(looks) == at else real())
                self.assertEqual((self.job(tool), tool.starts, self.told(tool)), (0, ["restart"], ["ses_boss", "ses_waits"]))
        self.ask(tool, found={**YES, "at": "2030-01-01T11:00:00"})
        tool.restart = lambda: common.refuse("no `opencode` on the path", "x")
        with self.assertRaises(common.Refused):
            self.job(tool)
        self.assertEqual(len(self.shown), 1)
        begun, tool.restart = self.clock.now, types.MethodType(OpenCode.restart, tool)
        self.assertIn("restarts at", self.ask(tool, minutes=30)[1])  # nothing was cut: a new one, not at once
        self.assertEqual((self.job(tool), self.kept()["since"] / 1000 - begun >= 1800), (0, True))

    def test_it_does_not_come_up(self):
        for up, stays, shown, told in (((), False, 1, []), ((), True, 0, ["ses_boss"])):
            with self.subTest(stays=stays):
                restart._file().unlink(missing_ok=True)
                self.shown.clear()
                tool = OpenCode(self.clock, [BOSS, WAITS], up=up, stays=stays)
                self.ask(tool)
                self.assertEqual(self.job(tool), 1)
                text = restart._file("restart-failed.txt").read_text(encoding="utf-8")
                self.assertEqual((tool.starts, len(self.shown), self.told(tool), self.kept()["stage"]), (["restart", "start"], shown, told, "not cut" if stays else "failed"))
                self.assertIn("it cannot stop" if stays else "port is taken", text)
                self.assertNotIn("y.js", text)
                self.assertEqual("opencode service start" in text and "ses_waits" in text, not stays)
        begun, tool.stays, tool.up = self.clock.now, False, ("restart",)
        self.assertIn("restarts at", self.ask(tool, minutes=30)[1])  # it ran on: this is a new one, not at once
        self.assertEqual(self.job(tool), 0)
        self.assertGreaterEqual(self.kept()["since"] / 1000 - begun, 1800)
        restart._file().unlink()
        tool = OpenCode(self.clock, [BOSS, WAITS], up=())
        self.ask(tool), self.job(tool)
        tool.id = "the owner's"  # they started it
        self.assertIn("was not finished", self.ask(tool)[1])
        self.assertEqual((self.job(tool), tool.starts, self.told(tool)), (0, ["restart", "start"], ["ses_boss", "ses_waits"]))
        self.assertFalse(restart._file("restart-failed.txt").exists())

    def test_one_that_hangs_is_not_called_cut_or_ended(self):
        """`opencode service status` says "stopped" of it. The owner read "does not come up again", a list of who was cut, and a command that ends it with all its chats."""
        for new in False, True:
            with self.subTest("the new one hangs" if new else "the old one hangs before the cut"):
                restart._file().unlink(missing_ok=True)
                tool = OpenCode(self.clock, [BOSS, WAITS])
                self.ask(tool)
                go = tool._go

                def hang(how):
                    if how == "start":
                        return "it runs and does not answer, so no other one was started"
                    go(how)
                    return hung()

                def hung():
                    was, tool.id, tool.hangs = tool.id, None, True
                    tool.lives = lambda: was
                    return ""
                tool._go = hang
                if not new:
                    hung()
                self.assertEqual(self.job(tool), 1)
                text = restart._file("restart-failed.txt").read_text(encoding="utf-8")
                self.assertEqual((tool.starts, self.kept()["stage"]), (["restart"] * new, "failed" if new else "not cut"), text)
                self.assertEqual(("was not restarted" in text, "Cut:" in text, "come up again" in text), (not new, new, False), text)
                self.assertNotIn("In a terminal: opencode service start", text)

    def test_refused(self):
        for me, role, words, found, server, code, why in (
                ("ses_lane", "builder", "yes", YES, "first", 1, "is the coordinator's, and this is builder"),
                ("ses_new", None, "yes", YES, "first", 1, "a chat nobody knows"),
                ("ses_boss", "coordinator", None, YES, "first", 2, "needs the owner's words"),
                ("ses_boss", "coordinator", "yes", None, "first", 1, "did not write 'yes'"),
                ("ses_boss", "coordinator", "yes", YES, None, 2, "does not answer")):
            with self.subTest(why=why), mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": me}):
                tool = OpenCode(self.clock, [WAITS])
                tool.roles, tool.id = {me: role}, server
                got = self.ask(tool, words, found=found)
                self.assertEqual((got[0], why in got[1], got[2], self.kept()), (code, True, [], None))
                self.assertTrue(server or not tool.cuts)  # the question itself would start a server
        for hangs, words in ((True, "it runs and is slow or hangs; fix: wait and try again"), (False, "none runs; fix: `opencode service start` starts one")):  # which would end a slow one
            with self.subTest(hangs=hangs):
                tool = OpenCode(self.clock, [WAITS])
                tool.id, tool.hangs = None, hangs
                for more in ({"dry": True}, {}):
                    said = self.ask(tool, None if more else "yes", **more)[1]
                    self.assertEqual((words in said, "service start" in said), (True, not hangs), said)
        tool = OpenCode(self.clock, [WAITS])
        with common.lock("restart"):
            self.assertEqual(self.ask(tool)[::2], (3, []))
        self.ask(tool), self.job(tool)
        self.assertIn("one yes is one restart", self.ask(tool)[1])
        self.assertEqual(self.ask(tool, found={**YES, "at": "2030-01-01T11:00:00"})[0], 0)

    def test_dry(self):
        tool = OpenCode(self.clock, [WAITS, BOSS, TURN])
        code, said, begun = self.ask(tool, None, dry=True)
        self.assertEqual((code, begun, tool.starts, tool.said, self.kept()), (0, [], [], {}, None))
        self.assertEqual(said.splitlines(), ["cuts 2 at work and 2 in the background", "here:", '  coordinator "boss" (ses_boss), this chat',
            '  builder "turn" (ses_turn): at work: shell `make`; in the background: shell `serve`', "other:", '  builder "waits" (ses_waits): in the background: shell `test all`'])

    def test_waits_and_takes_the_list_anew(self):
        tool, begun = OpenCode(self.clock, [WAITS]), self.clock.now
        self.ask(tool, minutes=30)
        tool.sessions = [STUCK]
        self.job(tool)
        self.assertGreaterEqual(self.kept()["since"] / 1000 - begun, 1800)
        self.assertEqual(self.told(tool), ["ses_boss", "ses_stuck"])

    def test_the_arguments(self):
        for args, want in ((["--in", "5", "--words", "x"], (5, "x", False, False)), (["--dry"], (2, None, True, False)), (["--off"], (2, None, False, True)), (["--in", "0"], None), (["--in", "121"], None), (["--yes"], None), (["--wor", "x"], None)):
            with self.subTest(args=args), mock.patch.object(restart, "ask", return_value=0) as asked:
                try:
                    cli.main(["restart", *args])
                except common.Refused:
                    pass
                self.assertEqual(asked.call_args and asked.call_args.args, want)


class Tool(Project):
    def setUp(self):
        super().setUp()
        self.home, self.active = self.main.with_name("home"), {}
        self.put(self.home / "opencode/opencode.db", "")
        self.db = sqlite3.connect(self.home / "opencode/opencode.db")
        self.addCleanup(self.db.close)
        self.db.executescript("""create table session_v2 (id, directory, title, agent, metadata, time_created, time_archived, time_busy, time_idle, idle_outcome);
            create table job (id, session_id, kind, title, status, time_created); create table session_inbox (session_id, payload);
            create table session_message (session_id, type, data, seq); create table session_part (session_id, type, call_id, data, time_created, time_updated);""")
        for patch in (mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.home), "XDG_STATE_HOME": str(self.home), "OPENCODE_SESSION_ID": "x", "AI_AGENT": "x", "CLAUDE_AGENT_SDK_VERSION": "x", "OPENCODE_CONFIG": "kept"}),
                      mock.patch.object(engine, "_api", lambda *_: self.active), mock.patch.object(engine, "_exe", lambda: ["opencode"])):
            patch.start()
            self.addCleanup(patch.stop)

    def test_what_is_cut(self):
        kit_role, hidden = json.dumps({"kit": {"role": "reviewer"}}), self.home / "other/.vibecode"
        (hidden / ".git").mkdir(parents=True)  # a project whose agents stand in the hidden folder has its own name
        self.db.executemany("insert into session_v2 values (?,?,?,?,?,?,?,?,?,null)", [
            ("ses_tool", str(self.lane), "a", "builder", kit_role, 1, None, 5, None), ("ses_text", str(self.main), "b", None, None, 2, None, 5, None),
            ("ses_idle", str(self.main), "c", None, None, 3, None, 5, 9), ("ses_waits", str(self.home / "gone"), "d", "coordinator", None, 4, 7, 5, 9),
            ("ses_parent", str(self.main), "e", None, None, 5, None, 5, 9), ("ses_guest", str(hidden), "f", "builder", None, 6, None, 5, None)])
        self.db.executemany("insert into job values (?,?,?,?,?,?)", [("sh_1", "ses_waits", "shell", "serve\nmore", "running", 1), ("sh_2", "ses_idle", "shell", "x", "completed", 1),
                                                                    ("ses_1", "ses_parent", "subagent", "look", "running", 1)])
        self.db.execute("insert into session_message values ('ses_text', 'assistant', ?, 1)", (json.dumps({"agent": "plan"}),))
        for call, name, status, given in (("c1", "shell", "running", {"command": "x" * 400}), ("c2", "shell", "completed", {"command": "old"}), ("c3", "webfetch", "running", {"url": "u"})):
            self.db.execute("insert into session_part values ('ses_tool', 'tool', ?, ?, 1, 1)", (call, json.dumps({"name": name, "state": {"status": status, "input": given}})))
        for sid, error in ("ses_stop", "aborted"), ("ses_held", "x"):  # the owner pressed stop; a plug-in held the turn back
            self.db.execute("insert into session_v2 values (?, ?, 'g', 'builder', null, 7, null, 5, 9, 'interrupted')", (sid, str(self.main)))
            self.db.execute("insert into job values (?, ?, 'shell', 'z', 'running', 1)", (f"sh_{sid}", sid))
            self.db.executemany("insert into session_message values (?, ?, ?, ?)", [(sid, "assistant", json.dumps({"error": {"type": error}}), 1), (sid, "idle", "{}", 2)])
        self.db.commit()
        self.active = {"ses_tool": {}, "ses_text": {}, "ses_guest": {}}
        here, gone = self.main.name, "gone" if selftest.loose(self.home) else common.root(self.home).name
        long = f"shell `{'x' * 300}...`"
        self.assertEqual([x["id"] for x in tool.cut() if x["stopped"]], ["ses_stop"])
        self.assertEqual(sorted((x["id"], x["project"], x["role"], x["closed"], x["works"], x["jobs"], x["calls"]) for x in tool.cut() if x["title"] != "g"), [
            ("ses_guest", "other", "builder", False, "an answer", [], {}), ("ses_text", here, "plan", False, "an answer", [], {}), ("ses_tool", here, "reviewer", False, f"{long}, webfetch `u`", [], {"c1": long}),
            ("ses_waits", gone, "coordinator", True, "", ["shell `serve`"], {"sh_1": "shell `serve`"})])
        self.assertEqual([tool.role(x) for x in ("ses_tool", "ses_idle", "ses_none")], ["reviewer", "?", None])

    def test_who_went_on(self):
        rows = {"new": (20, None, True, True), "ended": (5, 9, False, True), "hangs": (5, None, False, False), "again": (5, 3, False, False), "given_up": (5, 12, False, False)}
        self.db.executemany("insert into session_v2 (id, time_busy, time_idle, idle_outcome) values (?,?,?,?)", [(k, *v[:2], "failed" if k == "given_up" else "succeeded") for k, v in rows.items()])
        self.db.commit()
        for sid, (_, _, turn, on) in rows.items():
            with self.subTest(sid=sid):
                self.assertEqual((tool.went_on(sid, 10, ""), tool.went_on(sid, 10, "x")), (turn, on))

    def test_which_commands_were_cut(self):
        result = '<background-result kind="shell" id="{}" state="{}" command="x">'
        aborted, failed = {"status": "error", "error": {"type": "aborted"}}, {"status": "error", "error": {"type": "unknown"}}
        for call, state in (("c_runs", {"status": "running"}), ("c_cut", aborted), ("c_done", {"status": "completed"}), ("c_failed", failed)):
            self.db.execute("insert into session_part values ('s', 'tool', ?, ?, 1, 1)", (call, json.dumps({"state": state})))
        self.db.execute("insert into session_inbox values ('s', ?)", (json.dumps({"text": result.format("sh_cut", "cancelled")}),))
        for call, state in (("sh_done", "completed"), ("sh_told", "cancelled")):
            self.db.execute("insert into session_message values ('s', 'synthetic', ?, 1)", (json.dumps({"text": result.format(call, state)}),))
        self.db.commit()
        for call, soon, late in (("c_runs", True, True), ("c_cut", True, True), ("c_done", False, False), ("c_failed", False, False), ("sh_cut", True, True), ("sh_told", True, True),
                                 ("sh_done", False, False), ("sh_not_said_yet", None, True)):
            with self.subTest(call=call):
                self.assertEqual([tool.hit("s", {call: "x"}, x) for x in (False, True)], [x if x is None else ["x"] * x for x in (soon, late)])

    def test_the_server(self):
        self.put(self.home / "opencode/service.json", '{"id": "abc", "password": "x"}')
        for code, said, want in ((0, "http://127.0.0.1:1", "abc"), (0, "stopped", None), (1, "http://127.0.0.1:1", None)):
            with self.subTest(said=said), mock.patch.object(common, "run", return_value=types.SimpleNamespace(returncode=code, stdout=said, stderr="")) as ran:
                self.assertEqual(tool.server(), want)
                env = ran.call_args.kwargs["env"]
                self.assertEqual(({*tool.SHELL_MARKS} & {*env}, env["OPENCODE_CONFIG"]), (set(), "kept"))

    def test_none_is_started_beside_a_slow_one(self):
        for pid, starts in ((os.getpid(), 0), (None, 1)):
            self.put(self.home / "opencode/service.json", json.dumps({"id": "abc", "pid": pid}))
            with self.subTest(pid=pid), mock.patch.object(common, "run", return_value=types.SimpleNamespace(returncode=0, stdout="started", stderr="")) as ran:
                self.assertEqual((tool.start() == "started", ran.call_count), (bool(starts), starts))
