"""opencode.py over a small database and a stub `opencode`. What the real one does with it: by_hand.py."""
import fnmatch
import inspect
import json
import os
import sqlite3
import sys
import time
from unittest import mock

import common
from engine import fake, opencode as engine
from scratch import Project, git

EXE = engine._exe
# Answers what answers.json says for "<method> <path without the query>": [exit code, text], or a list of those by turn.
STUB = '''import json, pathlib, sys
here = pathlib.Path(__file__).parent
method, path, *more = sys.argv[2:]
calls = here / "calls.json"
done = json.loads(calls.read_text()) if calls.is_file() else []
answers = json.loads((here / "answers.json").read_text()).get(f"{method} {path.partition('?')[0]}", [0, {"data": {}}])
turn = sum(c[:2] == [method, path] for c in done)
code, out = answers if isinstance(answers[0], int) else answers[min(turn, len(answers) - 1)]
calls.write_text(json.dumps(done + [[method, path, json.loads(more[1]) if more else None]]))
print(out if isinstance(out, str) else json.dumps(out))
sys.exit(code)
'''
NOW = int(time.time()) * 1000
MIN = 60_000


def at(minutes):
    return engine._iso(NOW + minutes * MIN)


class World(Project):
    def setUp(self):
        super().setUp()
        self.home = self.main.with_name("ho me")
        self.put(self.home / "stub.py", STUB)
        (self.home / "data/opencode").mkdir(parents=True)
        self.db = sqlite3.connect(self.home / "data/opencode/opencode.db")
        self.addCleanup(self.db.close)
        self.db.executescript('''
            create table session_v2 (id, parent_id, directory, title, metadata, agent, time_created, time_updated,
                                     time_archived, time_idle, time_busy, idle_outcome);
            create table session_message (id, session_id, type, seq, time_created, time_updated, data);
            create table session_part (message_id, session_id, ordinal, type, time_created, time_updated, data);''')
        for patch in (mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.home / "data")}),
                      mock.patch.object(engine, "_exe", lambda: [sys.executable, "-I", str(self.home / "stub.py")]),
                      mock.patch.object(engine, "SETTLE_S", 1)):
            patch.start()
            self.addCleanup(patch.stop)
        self.answers()

    def answers(self, **more):
        there = [{"id": name, "state": {"status": "active"}} for name in engine.GUARDS]
        common.write(self.home / "answers.json", {"GET /api/plugin": [0, {"data": there}], **more})
        (self.home / "calls.json").unlink(missing_ok=True)

    def calls(self):
        return common.read(self.home / "calls.json") or []

    def session(self, sid, folder=None, **more):
        row = {"id": sid, "directory": str(folder or self.main), "title": "t", "agent": "builder",
               "time_created": NOW - 60 * MIN, "time_updated": NOW, **more}
        self.db.execute(f"insert into session_v2 ({', '.join(row)}) values ({', '.join('?' * len(row))})", [*row.values()])
        self.db.commit()

    def message(self, sid, kind, minutes, parts=(), **data):
        n = self.db.execute("select count(*) from session_message").fetchone()[0] + 1
        when = NOW + minutes * MIN
        self.db.execute("insert into session_message values (?, ?, ?, ?, ?, ?, ?)",
                        (f"m{n}", sid, kind, n, when, when, json.dumps(data)))
        for i, (type_, part) in enumerate(parts):
            self.db.execute("insert into session_part values (?, ?, ?, ?, ?, ?, ?)",
                            (f"m{n}", sid, i, type_, when, when + MIN, json.dumps(part)))
        self.db.commit()


class Reads(World):
    def test_the_states_of_a_session(self):
        busy, idle = {"time_busy": NOW - 30 * MIN}, {"time_busy": NOW - 30 * MIN, "time_idle": NOW - 20 * MIN}
        rows = {"work": busy, "shell": {**idle, "idle_outcome": "succeeded"}, "cut": busy, "new": {},
                "done": {**idle, "idle_outcome": "succeeded"}, "failed": {**idle, "idle_outcome": "failed"},
                "stopped": {**idle, "idle_outcome": "interrupted"}, "old": {**busy, "time_updated": NOW - 3000 * MIN},
                "long": {**busy, "time_updated": NOW - 3000 * MIN}}
        for name, more in rows.items():
            self.session(f"ses_kit{name}", metadata=json.dumps({"kit": {"role": "reviewer", "batch": name}}), **more)
            if name != "new":
                self.message(f"ses_kit{name}", "assistant", -26, [("text", {"text": "x"})])
        self.message("ses_kitfailed", "idle", -20, outcome="failed", error={"message": "over the limit"})
        self.answers(**{"GET /api/session/active": [0, {"data": {"ses_kitwork": {}, "ses_kitlong": {}}}],
                        "GET /api/shell": [0, {"data": [{"metadata": {"sessionID": "ses_kitshell"}}, {}]}]})
        got = {s["batch"]: (s["busy"], s["waits"], s["idle_since"], s["failed"]) for s in engine.sessions()}
        self.assertEqual(got, {
            "work": (True, False, None, None), "long": (True, False, None, None), "shell": (False, True, at(-20), None),
            "cut": (False, False, at(-25), None), "new": (False, False, at(-60), None),
            "done": (False, False, at(-20), None), "failed": (False, False, at(-20), "over the limit"),
            "stopped": (False, False, at(-20), None)})

    def test_whose_session_and_of_which_project(self):
        self.session("ses_a", self.lane, agent="coordinator", time_archived=NOW)
        self.session("ses_b", self.main / "sub", parent_id="ses_a")
        self.session("ses_c", self.home)
        self.session("ses_d", self.home / "gone")
        self.assertEqual([(s["id"], s["role"], s["batch"], s["parent"], s["ours"], s["closed"]) for s in engine.sessions()],
                         [("ses_a", "coordinator", None, None, False, True), ("ses_b", "builder", None, "ses_a", False, False)])

    def test_every_chat_of_this_project_and_no_other(self):
        gone, top = self.main.with_name(self.main.name + "-wt") / "b1", self.main.parent
        rows = ((engine.OURS + "a", self.lane, None, True), ("ses_old", self.main / "sub", None, True),
                ("ses_gone", gone, None, True), ("ses_home", self.home, "ses_old", True), ("ses_deep", top, "ses_home", True),
                ("ses_other", top / "other", None, False), ("ses_otherkid", top / "other", "ses_old", False),
                ("ses_nowhere", self.home, None, False), ("ses_lost", top / "old-wt/x", "ses_old", False),
                ("ses_lostkid", self.home, "ses_lost", False), ("ses_far", top / "old-wt/x", None, False))
        (top / "other").mkdir()
        git(top / "other", "init", "-q")
        for sid, folder, parent, _ in rows:
            self.session(sid, folder, parent_id=parent, time_updated=NOW - 99999 * MIN)
        with engine.database() as db:
            got, lost = engine.chats(db)
            self.assertRaisesRegex(sqlite3.OperationalError, "readonly", db.execute, "delete from session_v2")
        self.assertEqual(({c["id"] for c in got}, lost), ({sid for sid, *_, ours in rows if ours}, 2))
        self.assertEqual(got[0], {"id": engine.OURS + "a", "parent": None, "folder": str(self.lane), "title": "t",
                                  "ours": True, "role": "builder"})
        self.assertEqual(engine._iso(engine.ms(at(-5))), at(-5))
        self.assertEqual((engine._db, engine._ms), (engine.database, engine.ms))  # `core/find/` still uses these

    def test_who_said_what(self):
        self.session("ses_a")
        self.session("ses_child", parent_id="ses_a")
        self.message("ses_a", "user", -9, text="old")
        self.message("ses_a", "user", -5, text="Polished.", metadata={"promptPolish": {"original": "raw words"}})
        self.message("ses_a", "assistant", -4, [("text", {"text": "one"}), ("tool", {"name": "shell"}),
                                                ("reasoning", {"text": "hm"}), ("text", {"text": "two"})])
        self.message("ses_a", "synthetic", -3, text="from code")
        self.message("ses_a", "user", -3, text="on time", metadata={"automation": {}})
        self.message("ses_a", "idle", -3)
        self.message("ses_a", "assistant", -2, error={"type": "aborted", "message": "Step interrupted"})
        self.message("ses_a", "assistant", -1, error={"type": "provider.unknown", "message": "limit"})
        self.message("ses_child", "user", -1, text="read it")
        self.assertEqual([(m["who"], m["text"], m["tools"], m["aborted"], m["failed"]) for m in engine.messages("ses_a", at(-5))], [
            ("owner", "raw words", [], False, None), ("agent", "one\ntwo", ["shell"], False, None),
            ("code", "from code", [], False, None), ("code", "on time", [], False, None),
            ("agent", "", [], True, None), ("agent", "", [], False, "limit")])
        self.assertEqual([m["who"] for m in engine.messages("ses_child")], ["code"])
        self.assertEqual((len(engine.messages("ses_a")), engine.messages("none")), (7, []))

    def test_only_the_owners_own_words_count(self):
        for sid, more in (("ses_a", {}), ("ses_kitx", {}), ("ses_child", {"parent_id": "ses_a"})):
            self.session(sid, **more)
        self.message("ses_a", "user", -60, text="Polished text of mine", metadata={"promptPolish": {"original": "raw words here"}})
        self.message("ses_a", "user", -60, text="a timer said this", metadata={"automation": {}})
        self.message("ses_a", "synthetic", -60, text="code said all this")
        self.message("ses_a", "user", -60 * 24 * 8, text="much too long ago")
        self.message("ses_a", "assistant", -50, [
            ("text", {"text": "the agent said this"}),
            ("tool", {"name": "question", "state": {"input": {"questions": [{"question": "may I really delete"}]},
                                                    "metadata": {"answers": [["Yes, remove all three"], ["my own answer / text"]]}}}),
            ("tool", {"name": "question", "state": {"status": "error"}})])
        for sid, folder in (("ses_lane", self.lane), ("ses_other", self.home)):
            self.session(sid, folder)
            self.message(sid, "user", -60, text=f"said in {sid[4:]} itself")
        self.message("ses_kitx", "user", -60, text="typed into a lane")
        self.message("ses_child", "user", -60, text="the parent wrote this")
        for quote, when, *text in (("raw words here", -60, "raw words here"), ("polished text of mine", None),
                            ("remove all three", -49, "Yes, remove all three"),
                            ("my own answer / text", -49, "my own answer / text"), ("a timer said", None), ("code said all", None),
                            ("much too long ago", None), ("the agent said", None), ("may I really delete", None),
                            ("typed into a lane", None), ("said in other itself", None), ("the parent wrote", None)):
            with self.subTest(quote=quote):
                self.assertEqual(engine.owner_said(quote), when and {"sid": "ses_a", "at": at(when), "text": text[0]})
        self.assertEqual(engine.owner_said("said in lane itself")["sid"], "ses_lane")

    def test_what_a_session_cost(self):
        def tokens(*n):
            return {"input": n[0], "output": n[1], "reasoning": n[2], "cache": {"read": n[3], "write": n[4]}}
        a, b = ({"providerID": "p", "id": name, "variant": "high"} for name in "ab")
        self.message("ses_a", "assistant", -9, model=a, tokens=tokens(1, 20, 300, 4000, 50000))
        self.message("ses_a", "compaction", -8, model=b, tokens=tokens(2, 30, 400, 5000, 60000))
        self.message("ses_a", "assistant", -7, model=b, tokens=tokens(3, 0, 0, 0, 0))
        self.message("ses_a", "assistant", -6, model=b, error={"type": "aborted"})  # cut off: it has no tokens
        self.message("ses_a", "user", -5, text="x")
        self.message("ses_b", "assistant", -9, model=a, tokens=tokens(7, 7, 7, 7, 7))
        for sid, until, want in (("ses_a", None, ("p/b", 110006, 9000, 750, 3)), ("ses_a", at(-8), ("p/a", 110003, 9000, 750, 1)),
                                 ("ses_a", at(-9), ("p/a", 50001, 4000, 320, 1)), ("none", None, (None, 0, 0, 0, 0))):
            with self.subTest(sid=sid, until=until):
                self.assertEqual(tuple(engine.spend(sid, until).values()), want)

    def test_an_old_opencode_is_refused(self):
        for said, old in (("2.6.6", False), ("2.4.1", False), ("2.4.0", True), ("1.17.9", True), ("", True)):
            done = mock.Mock(stdout=said + "\n")
            with self.subTest(said=said), mock.patch.object(common, "run", return_value=done):
                self.assertRaises(common.Refused, engine.check) if old else engine.check()

    def test_the_database_is_only_read(self):
        with engine._db() as db, self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
            db.execute("delete from session_v2")

    def test_no_database_is_a_refusal_and_a_relative_data_home_is_dropped(self):
        for home in (str(self.home / "none"), "data"):
            os.chdir(self.home)
            with self.subTest(home=home), mock.patch.dict(os.environ, {"XDG_DATA_HOME": home}):
                with self.assertRaisesRegex(common.Refused, "no OpenCode database"):
                    os.chdir(self.main) if home != "data" else None
                    engine.messages("ses_a")


class Calls(World):
    M = "fake/b"
    WANT = {"providerID": "fake", "id": "b", "variant": "high"}

    def test_start_says_it_once_and_mends_what_differs(self):
        sid, path = engine.session_id("builder", "b1"), f"/api/session/{engine.session_id('builder', 'b1')}"
        same = {"id": sid, "model": self.WANT, "time": {}}
        for now, between in ((same, []), ({**same, "time": {"archived": 5}}, [["PATCH", path, {"archived": False}]]),
                             ({**same, "model": {"id": "a"}}, [["POST", path + "/model", {"model": self.WANT}]])):
            with self.subTest(now=now):
                self.answers(**{"POST /api/session": [0, {"data": now}]})
                self.assertEqual(engine.start("builder", "b1", 'say "é" & %PATH%\nnow', "k", self.M, "high"), sid)
                create, *rest, say = [c for c in self.calls() if c[0] != "GET"]
                self.assertEqual((create[2]["id"], create[2]["agent"], create[2]["model"], create[2]["location"]),
                                 (sid, "builder", self.WANT, {"directory": str(self.main)}))
                self.assertEqual((rest, say[1], say[2]["text"]), (between, path + "/synthetic", 'say "é" & %PATH%\nnow'))

    def test_one_key_is_one_message(self):
        ids = []
        for sid, key in (("ses_a", "k"), ("ses_a", "k"), ("ses_a", "k2"), ("ses_b", "k")):
            self.answers()
            self.assertTrue(engine.send(sid, "x", key))
            ids.append(self.calls()[-1][2]["id"])
        self.assertEqual((ids[0] == ids[1], len(set(ids))), (True, 3))
        self.answers(**{"POST /api/session/ses_a/synthetic": [0, {"data": {"payload": {"text": "the first"}}}]})
        self.assertTrue(engine.send("ses_a", "the first", "k"))
        with self.assertRaises(common.Refused):
            engine.send("ses_a", "another", "k")
        self.assertEqual(self.calls()[-1][2]["id"], ids[0])  # else the server would take it as a second message

    def test_a_launcher_that_is_a_batch_file_is_never_run(self):
        # `cmd.exe` would run what stands behind a `&` in a message and fill in a `%NAME%`.
        npm, behind = self.home / "npm", "node_modules/@opencode/cli/bin/opencode.exe"
        self.put(npm / behind, "")
        for win, found, want in ((True, npm / "opencode.cmd", npm / behind), (True, npm / "OPENCODE.CMD", npm / behind),
                                 (True, self.home / "opencode.cmd", None), (True, self.home / "opencode.BAT", None),
                                 (True, self.home / "opencode.exe", self.home / "opencode.exe"),
                                 (False, self.home / "opencode", self.home / "opencode"), (True, None, None)):
            with self.subTest(found=found), mock.patch.object(common, "WIN", win), \
                    mock.patch.object(engine.shutil, "which", return_value=found and str(found)):
                if want:
                    self.assertEqual(EXE(), [str(want)])
                else:
                    with self.assertRaisesRegex(common.Refused, "^gate: .*opencode.*; fix: .+") as no:
                        EXE()
                    self.assertEqual(no.exception.code, 2)

    def test_a_call_that_hangs_ends(self):
        with mock.patch.object(common, "run", return_value=mock.Mock(returncode=124, stdout="", stderr="stopped")) as run:
            self.assertRaises(common.Refused, engine.close, "ses_a")
        self.assertLessEqual(run.call_args.args[1], 60)

    def test_what_comes_back_wrong(self):
        gone = {"_tag": "SessionNotFoundError", "message": "x"}
        for answer, want in (([1, gone], False), ([0, gone], False), ([0, ""], True), ([0, {"_tag": "BadRequest"}], None),
                             ([1, "Unable to connect"], None), ([0, "<html>"], None)):
            self.answers(**{"PATCH /api/session/ses_a": answer})
            for act in (lambda: engine.send("ses_a", "x", "k"), lambda: engine.close("ses_a")):
                with self.subTest(answer=answer):
                    if want is None:
                        self.assertRaises(common.Refused, act)
                    else:
                        self.assertEqual(act(), want)
        self.answers(**{"POST /api/session/ses_a/synthetic": [1, gone]})  # gone after it was brought back
        self.assertRaises(common.Refused, engine.send, "ses_a", "x", "k")
        self.answers(**{"GET /api/session/active": [1, "Unable to connect"]})
        self.assertRaises(common.Refused, engine.sessions)

    def test_a_guard_counts_only_active_and_by_its_own_name(self):
        def there(*rows):
            return [0, {"data": [{"id": name, "state": {"status": status}} for name, status in rows]}]
        git, out = ("git-guard", "active"), ("outside", "active")
        for answer, gone in ((there(git, out), []), ([there(), there(git), there(git, out)], []),
                             (there(git), ["outside"]), ([0, {"data": [{"id": "outside"}, {}]}], ["git-guard", "outside"]), (there(git, ("outside", "failed")), ["outside"]),
                             (there(("git-guard-refusing", "active"), out), ["git-guard"]),
                             ([0, {"data": [{"state": {"status": "failed"}}]}], ["git-guard", "outside"])):
            with self.subTest(gone=gone, answer=answer):
                self.answers(**{"GET /api/plugin": answer})
                self.assertEqual(engine.guards(), gone)
        for shown, gone in (([], []), ([{"name": "init"}, {"name": "outside-refusing"}], ["outside"])):  # its `setup` threw
            with self.subTest(shown=shown):
                self.answers(**{"GET /api/command": [0, {"data": shown}]})
                self.assertEqual(engine.guards(), gone)
        for act in (lambda: engine.send("ses_a", "x", "k"), lambda: engine.start("a", "b", "x", "k", self.M, "high")):
            self.answers(**{"GET /api/plugin": there(git)})
            with self.assertRaisesRegex(common.Refused, "guard not loaded: outside"):
                act()
            self.assertEqual({c[0] for c in self.calls()}, {"GET"})

    def test_the_models_or_none(self):
        listed = {"data": [{"providerID": "p", "id": "a/b", "limit": {"input": 5}, "variants": [{"id": "low"}, {"id": "high"}]},
                           {"providerID": "p", "id": "c", "variants": []}, {"providerID": "p", "id": "d"}]}
        models = {"p/a/b": {"input": 5, "efforts": ["low", "high", "default"]}, "p/c": {"input": None, "efforts": ["default"]},
                  "p/d": {"input": None, "efforts": None}}
        for answer, want in (([0, listed], models), ([[0, {"data": []}], [0, listed]], models), ([1, "no"], None),
                             ([0, {"data": []}], None), ([0, {"data": None}], None)):
            with self.subTest(want=want):
                self.answers(**{"GET /api/model": answer})
                self.assertEqual(engine.models(), want)

    def test_one_timer(self):
        path = "/api/experimental/automation"
        self.answers(**{f"GET {path}": [0, {"data": [{"id": "aut_0", "name": "another"}, {"id": "aut_9"}]}],
                        f"POST {path}": [0, {"data": {"id": "aut_1"}}]})
        self.assertEqual(engine.timer(), "aut_1")
        made = self.calls()[-1][2]
        self.assertIn("tick", made["action"]["command"])
        for command, writes in ((made["action"]["command"], []), ("old", [["PATCH", f"{path}/aut_1"]])):
            with self.subTest(command=command[:9]):
                old = {**made, "id": "aut_1", "action": {"type": "shell", "command": command}}
                self.answers(**{f"GET {path}": [0, {"data": [old]}]})
                self.assertEqual((engine.timer(), [c[:2] for c in self.calls()[1:]]), ("aut_1", writes))
        chat = f"/api/session/{engine.session_id('timer', '')}"
        gone, there = [1, '{"_tag": "SessionNotFoundError"}'], [0, {"data": {"id": "x"}}]
        old, other = [{**made, "id": "aut_1"}, {**made, "id": "aut_2"}], {"id": "aut_0", "name": "kit-tick 00000000"}
        for timers, session, dry, off, writes in (
                (old, there, False, True, [f"{path}/aut_1", f"{path}/aut_2", chat]), (old, there, True, True, []),
                ([], gone, False, False, []), ([], there, False, True, [chat]), (old[:1], gone, False, True, [f"{path}/aut_1"])):
            with self.subTest(timers=len(timers), session=session[0], dry=dry):
                self.answers(**{f"GET {path}": [0, {"data": [other, *timers]}], f"GET {chat}": session,
                                **{f"DELETE {x}": [0, ""] for x in (f"{path}/aut_1", f"{path}/aut_2", chat)}})
                self.assertEqual(engine.timer_off(dry), off)
                self.assertEqual([c[:2] for c in self.calls() if c[0] != "GET"], [["DELETE", x] for x in writes])

    def test_only_the_timers_of_the_older_kit_here(self):
        path, here, wt = "/api/experimental/automation", self.main.as_posix(), self.lane.as_posix()

        def job(name, command, folder=here, **more):
            return {"name": name, "directory": folder, "action": {"type": "shell", "command": command}, **more}
        call = '& "C:/py thon/python.exe" -I -X utf8 "{}/tools/jobs/jobs.py" run {}'.format
        win = sys.platform == "win32"
        rows = (("its job", job("demo-1a:watchdog", call(here, "watchdog")), True),
                ("without quotes", job("demo-1a:watchdog", call(here, "watchdog").replace("py thon", "python").replace('"', "")), True),
                ("other slashes", job("demo-1a:watchdog", call(here.replace("/", "\\"), "watchdog")), True),
                ("another case", job("demo-1a:watchdog", call(here.upper(), "watchdog")), win),
                ("its alarm that waits", job("demo-1a-alert:watchdog", "", action={"type": "prompt"}), True),
                ("a folder that starts the same", job("demo-1a:watchdog", call(here + "-2", "watchdog")), False),
                ("a folder in it", job("demo-1a:watchdog", call(here + "/sub", "watchdog")), False),
                ("the folder above", job("demo-1a:watchdog", call(self.main.parent.as_posix(), "watchdog")), False),
                ("a worktree", job("demo-1a:watchdog", call(wt, "watchdog"), wt), False),
                ("the alarm of another folder", job("demo-1a-alert:watchdog", "", here + "-2", action={"type": "prompt"}), False),
                ("his own timer that calls it", job("my watchdog", call(here, "watchdog")), None),
                ("his own, with more behind", job("demo-1a:watchdog", call(here, "watchdog") + "; echo done"), None),
                ("his own, with more before", job("demo-1a:export", "& C:/bin/backup.ps1; python " + call(here, "export").partition('" ')[2]), None),
                ("his own that only names the file", job("history", f'git -C "{here}" log -1 -- "{here}/tools/jobs/jobs.py"'), None),
                ("his own script", job("demo-1a:mine", f"python {here}/tools/mine.py"), False),
                ("this kit's", job("kit-tick 12345678", f"python {here}/tools/kit/kit.py tick once"), False),
                ("one without a command", {"name": "demo-1a:watchdog"}, False))
        for what, row, ours in rows:
            for off in (False, True):
                with self.subTest(what=what, off=off):
                    self.answers(**{f"GET {path}": [0, {"data": [{"id": "aut_0", "name": None}, {**row, "id": "aut_1"}]}]})
                    self.assertEqual(engine.older_jobs("demo-1a:", off), ([row["name"]] * bool(ours), [row["name"]] * (ours is None)))
                    self.assertEqual([c[:2] for c in self.calls()[1:]], [["DELETE", f"{path}/aut_1"]] * bool(ours and off))
        self.answers(**{f"GET {path}": [0, {"data": [{**rows[0][1], "id": "aut_1"}]}]})
        self.assertEqual(engine.older_jobs("", True), ([], [rows[0][1]["name"]]))  # that kit was never told how its timers are named

    def test_when_the_owner_was_last_here(self):
        for sid, more in (("ses_a", {}), ("ses_kid", {"parent_id": "ses_a"}), (engine.OURS + "x", {}), ("ses_far", {"folder": self.home})):
            self.session(sid, **more)
        self.assertEqual(engine.chat_times(), [NOW / 1000])


class Agents(World):
    def test_what_each_role_may_do(self):
        roles = {"builder": {"may_spawn": ["reader"], "deny": ["question", {"shell": "npm ci", "why": "x"}], "text": "Build."},
                 "reviewer": {"edit": [".work/**"]}, "reader": {"edit": []}}
        os.chdir(self.lane)
        self.assertEqual(engine.write_agents(roles), [f".opencode/agents/{name}.md" for name in roles])
        rules = {}
        for name in roles:
            head, _, body = common.read(self.lane / f".opencode/agents/{name}.md")[4:].partition("\n---\n")
            self.assertTrue(body.startswith("## This role, every turn\n"))
            self.assertNotIn("model:", head)
            self.assertIn(f"mode: {'subagent' if name == 'reader' else 'primary'}\n", head)
            rules[name] = [json.loads(line[4:]) for line in head.splitlines() if line.startswith("  - ")]
        self.assertTrue(body.strip())
        for role, action, resource, want in (
                ("builder", "shell", "npm ci", "allow"), ("builder", "anything", "x", "allow"), ("builder", "edit", "a/b", "allow"),
                ("builder", "external_directory", "/x/*", "allow"), ("builder", "read", "a/.env", "deny"),
                ("builder", "read", "auth.json", "deny"), ("builder", "read", "/h/.credentials.json", "deny"),
                ("builder", "read", "a.py", "allow"), ("builder", "read", "src/oauth.json", "allow"), ("builder", "skill", "x", "deny"), ("builder", "execute", "x", "deny"),
                ("builder", "classify", "x", "deny"), ("builder", "server_tool", "x", "deny"),
                ("builder", "question", "x", "deny"), ("reviewer", "question", "x", "allow"),
                ("builder", "subagent", "reader", "allow"), ("builder", "subagent", "general", "deny"),
                ("reviewer", "subagent", "reader", "deny"), ("builder", "edit", "/p/x-wt/b1", "deny"),
                ("builder", "edit", "/p/x-wt/b1/a.py", "allow"), ("reviewer", "edit", "/p/x-wt/b1", "deny"),
                ("reviewer", "edit", ".work/b1/r.md", "allow"), ("reviewer", "edit", "/p/x/.work/b1/r.md", "allow"),
                ("reviewer", "edit", "a.py", "deny"), ("reader", "edit", ".work/a", "deny")):
            with self.subTest(role=role, action=action, resource=resource):
                fits = [r["effect"] for r in rules[role] if fnmatch.fnmatchcase(action, r["action"])
                        and fnmatch.fnmatchcase(resource, r["resource"])]
                self.assertEqual(fits[-1], want)
        his = self.lane / ".opencode/agents/mine.md"
        his.write_bytes(b"---\ndescription: \xff\n---\n")  # in an encoding of his own
        self.assertEqual(engine.foreign_agents([*roles, "mine", "none"]), [".opencode/agents/mine.md"])
        with self.assertRaisesRegex(common.Refused, "in its way: .opencode/agents/mine.md"):
            engine.write_agents({"mine": {"text": "x"}})
        self.assertIn(b"\xff", his.read_bytes())
        with self.assertRaises(common.Refused):
            engine.write_agents({"builder": {"may_spawn": ["nobody"]}})

    def test_the_fake_offers_the_same_functions(self):
        for name in ("sessions", "messages", "session_id", "start", "send", "close", "write_agents", "owner_said",
                     "models", "guards", "timer", "timer_off", "older_jobs", "chat_times", "spend", "foreign_agents", "check"):
            with self.subTest(name=name):
                self.assertEqual(inspect.signature(getattr(engine, name)), inspect.signature(getattr(fake, name)))
        self.assertEqual(engine.session_id("builder", "b1"), fake.session_id("builder", "b1"))
        self.assertEqual(set(engine.OWN), set(fake.OWN))
