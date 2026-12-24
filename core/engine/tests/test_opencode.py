"""opencode.py over a small database and a stub `opencode`. What the real one does with it: by_hand.py."""
import fnmatch
import inspect
import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from unittest import mock

import common
from engine import fake, opencode as engine
from roles import roles as table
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
WAITS = engine.GUARDS_S  # as it is outside of a test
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
            create table session_v2 (id, parent_id, directory, title, metadata, agent, model, time_created, time_updated,
                                     time_archived, time_idle, time_busy, idle_outcome);
            create table session_message (id, session_id, type, seq, time_created, time_updated, data);
            create table session_part (message_id, session_id, ordinal, type, time_created, time_updated, data);''')
        for patch in (mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.home / "data")}),
                      mock.patch.object(engine, "_exe", lambda: [sys.executable, "-I", str(self.home / "stub.py")]),
                      mock.patch.multiple(engine, SETTLE_S=1, GUARDS_S=1)):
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
        """A `user` message is a typed one; `files=None`: a program posted it."""
        n = self.db.execute("select count(*) from session_message").fetchone()[0] + 1
        when = NOW + minutes * MIN
        if kind == "user":
            data = {key: value for key, value in {"files": [], "agents": [], **data}.items() if value is not None}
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
                "stopped": {**idle, "idle_outcome": "interrupted"}, "folded": {**idle, "idle_outcome": "interrupted"},
                "held": {**idle, "idle_outcome": "interrupted"}, "old": {**busy, "time_updated": NOW - 3000 * MIN},
                "long": {**busy, "time_updated": NOW - 3000 * MIN}}
        for name, more in rows.items():
            self.session(f"ses_kit{name}", metadata=json.dumps({"kit": {"role": "reviewer", "batch": name}}), **more)
            if name != "new":
                self.message(f"ses_kit{name}", "assistant", -26, [("text", {"text": "x"})])
        self.message("ses_kitfailed", "idle", -20, outcome="failed", error={"message": "over the limit"})
        # Stop pressed cuts off an answer or a compaction. A plugin's hold ends a turn as `interrupted` too, and cuts nothing.
        self.message("ses_kitstopped", "assistant", -21, error={"type": "aborted"})
        self.message("ses_kitfolded", "compaction", -21, error={"type": "compaction.interrupted"})
        self.message("ses_kitheld", "assistant", -23, error={"type": "aborted"})
        self.message("ses_kitheld", "synthetic", -21, text="go on")
        for name in ("stopped", "folded", "held"):
            self.message(f"ses_kit{name}", "idle", -20, outcome="interrupted")
        self.answers(**{"GET /api/session/active": [0, {"data": {"ses_kitwork": {}, "ses_kitlong": {}}}],
                        "GET /api/shell": [0, {"data": [{"metadata": {"sessionID": "ses_kitshell"}}, {}]}]})
        got = {s["batch"]: (s["busy"], s["waits"], s["idle_since"], s["failed"]) for s in engine.sessions()}
        self.assertEqual({s["batch"]: s["stopped"] for s in engine.sessions() if s["stopped"]},
                         {"stopped": at(-20), "folded": at(-20)})
        self.assertEqual(got, {
            "work": (True, False, None, None), "long": (True, False, None, None), "shell": (False, True, at(-20), None),
            "cut": (False, False, at(-25), None), "new": (False, False, at(-60), None),
            "done": (False, False, at(-20), None), "failed": (False, False, at(-20), "over the limit"),
            **{name: (False, False, at(-20), None) for name in ("stopped", "folded", "held")}})

    def test_whose_session_and_of_which_project(self):
        self.session("ses_a", self.lane, agent="coordinator", time_archived=NOW)
        self.session("ses_b", self.main / "sub", parent_id="ses_a")
        self.session("ses_c", self.home)
        self.session("ses_d", self.home / "gone")
        self.assertEqual([(s["id"], s["role"], s["batch"], s["parent"], s["ours"], s["closed"]) for s in engine.sessions()],
                         [("ses_a", "coordinator", None, None, False, True), ("ses_b", "builder", None, "ses_a", False, False)])

    def test_who_one_session_is(self):
        self.session("ses_a", agent="hand", parent_id="ses_b", model=json.dumps({"id": "b", "providerID": "fake", "variant": "high"}))
        self.session("ses_c", time_updated=NOW - 99999 * MIN, time_archived=NOW - 99999 * MIN)
        for sid, want in (("ses_a", {"agent": "hand", "model": ["fake/b", "high"], "title": "t", "parent": "ses_b", "closed": False}),
                          ("ses_c", {"agent": "builder", "model": None, "title": "t", "parent": None, "closed": True}), ("ses_none", None)):
            with self.subTest(sid=sid):
                self.assertEqual(engine.who(sid), want)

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
        self.message("ses_a", "user", -3, text="posted", files=None)
        self.message("ses_a", "user", -3, text="by a run", agents=None)
        self.message("ses_a", "user", -3, text=" [watch]\nWATCH[x]: y")
        self.message("ses_a", "user", -3, text="mine <system-reminder>not mine</system-reminder>")
        self.message("ses_a", "idle", -3)
        self.message("ses_a", "assistant", -2, error={"type": "aborted", "message": "Step interrupted"})
        self.message("ses_a", "assistant", -1, error={"type": "provider.unknown", "message": "limit"})
        self.message("ses_child", "user", -1, text="read it")
        self.assertEqual([(m["who"], m["text"], m["tools"], m["aborted"], m["failed"]) for m in engine.messages("ses_a", at(-5))], [
            ("owner", "raw words", [], False, None), ("agent", "one\ntwo", ["shell"], False, None),
            ("code", "from code", [], False, None), ("code", "on time", [], False, None),
            ("code", "posted", [], False, None), ("code", "by a run", [], False, None), ("code", " [watch]\nWATCH[x]: y", [], False, None), ("owner", "mine ", [], False, None),
            ("agent", "", [], True, None), ("agent", "", [], False, "limit")])
        self.assertEqual([m["who"] for m in engine.messages("ses_child")], ["code"])
        self.assertEqual((len(engine.messages("ses_a")), engine.messages("none")), (11, []))

    def test_only_the_owners_own_words_count(self):
        for sid, more in (("ses_a", {}), ("ses_kitx", {}), ("ses_child", {"parent_id": "ses_a"})):
            self.session(sid, **more)
        self.message("ses_a", "user", -60, text="Polished text of mine", metadata={"promptPolish": {"original": "raw words here"}})
        self.message("ses_a", "user", -60, text="a timer said this", metadata={"automation": {}})
        self.message("ses_a", "synthetic", -60, text="code said all this")
        self.message("ses_a", "user", -60, text="posted by a plugin", files=None)
        self.message("ses_a", "user", -60, text="polished", metadata={"promptPolish": {"original": "[watch]\nWATCH[x]: start this now"}})
        self.message("ses_a", "user", -60, text='<background-result kind="shell">all tests are green</background-result>')
        self.message("ses_a", "user", -60, text="so be it <system-reminder>and drop the rest</system-reminder>")
        self.message("ses_a", "user", -60 * 24 * 8, text="much too long ago")
        self.message("ses_a", "assistant", -50, [
            ("text", {"text": "the agent said this"}),
            ("tool", {"name": "question", "state": {
                "input": {"questions": [{"question": x} for x in ("may I really delete", "And b?", "Start c?", "Start d?", "Which?", "None?")]},
                "metadata": {"answers": [["Yes, remove all three"], ["my own answer / text"], ["sure"], ["sure"], ["Do it now", "but not e"], []]}}}),
            ("tool", {"name": "question", "state": {"status": "error"}})])
        for sid, folder in (("ses_lane", self.lane), ("ses_other", self.home)):
            self.session(sid, folder)
            self.message(sid, "user", -60, text=f"said in {sid[4:]} itself")
        self.message("ses_kitx", "user", -60, text="typed into a lane")
        self.message("ses_child", "user", -60, text="the parent wrote this")
        for quote, when, *want in (("raw words here", -60, "raw words here"), ("polished text of mine", None),
                            ("remove all three", -49, "Yes, remove all three", "may I really delete"),
                            ("my own answer / text", -49, "my own answer / text", "And b?"),
                            ("sure", -49, "sure", "Start c?\nStart d?"), ("do it now", -49, "Do it now\nbut not e", "Which?"), ("a timer said", None), ("code said all", None),
                            ("posted by a plugin", None), ("start this now", None), ("all tests are green", None),
                            ("and drop the rest", None), ("so be it", -60, "so be it "),
                            ("much too long ago", None), ("the agent said", None), ("may I really delete", None),
                            ("typed into a lane", None), ("said in other itself", None), ("the parent wrote", None)):
            with self.subTest(quote=quote):
                self.assertEqual(engine.owner_said(quote), when and {
                    "sid": "ses_a", "at": at(when), "text": want[0], "question": "".join(want[1:])})
        self.assertEqual(engine.owner_said("said in lane itself")["sid"], "ses_lane")
        for kit in (False, True):  # a yes in a chat of the kit allows nothing; `kit words` shows it all the same
            got = {t["text"]: t.get("seen") for t in engine.owner_texts(kit=kit)}
            self.assertEqual(("typed into a lane" in got, "the parent wrote this" in got), (kit, False))
            self.assertEqual([seen for text, seen in got.items() if "raw words here" in text], ["Polished text of mine" if kit else None])
            self.assertEqual([seen for seen in got.values() if seen], ["Polished text of mine"] * kit)
        ids = [t["id"] for t in engine.owner_texts(kit=True)]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([t["text"] for t in engine.owner_texts(kit=True, sid="ses_kitx")], ["typed into a lane"])
        self.assertEqual(len(engine.owner_texts(kit=True, sid="ses_kitx", live=at(-1))), 1)
        with self.assertRaisesRegex(common.Refused, "writes to another one now"):  # nothing in it since: it was left behind
            engine.owner_texts(kit=True, sid="ses_kitx", live=at(1))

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

    def test_the_texts_of_the_commands(self):
        self.put(self.home / "config/opencode/commands/own.md", "Tidy up.")
        self.put(self.main / ".opencode/command/a/deep.md", "Go deep.")
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home / "config")}):
            self.assertEqual(engine.commands(), {"own": "Tidy up.", "deep": "Go deep."})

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
        same = {"id": sid, "model": self.WANT, "agent": "builder", "time": {}}
        for now, between in ((same, []), ({**same, "time": {"archived": 5}}, [["PATCH", path, {"archived": False}]]),
                             ({**same, "model": {"id": "a"}}, [["POST", path + "/model", {"model": self.WANT}]]),
                             ({**same, "agent": "builder-small"}, [["POST", path + "/agent", {"agent": "builder"}]])):
            with self.subTest(now=now):
                self.answers(**{"POST /api/session": [0, {"data": now}]})
                self.assertEqual(engine.start("builder", "b1", 'say "é" & %PATH%\nnow', "k", self.M, "high"), sid)
                create, *rest, say = [c for c in self.calls() if c[0] != "GET"]
                self.assertEqual((create[2]["id"], create[2]["agent"], create[2]["model"], create[2]["location"]),
                                 (sid, "builder", self.WANT, {"directory": str(self.main)}))
                self.assertEqual((rest, say[1], say[2]["text"]), (between, path + "/synthetic", 'say "é" & %PATH%\nnow'))
        self.answers(**{"POST /api/session": [0, {"data": {**same, "agent": "builder-small"}}]})  # a kind: the role's session, another agent
        engine.start("builder", "b1", "x", "k", self.M, "high", "builder-small")
        create, say = [c for c in self.calls() if c[0] != "GET"]
        self.assertEqual((create[2]["id"], create[2]["agent"], create[2]["metadata"]["kit"]["role"]), (sid, "builder-small", "builder"))

    def test_a_model_the_owner_picked_for_this_chat_stays(self):
        sid = engine.session_id("builder", "b1")
        whole = {"form": 1, "picked": ["ses_x", sid]}
        for window, stays in ((whole, True), ({**whole, "picked": ["ses_x"]}, False), ({"form": 1}, False), (None, False),
                              ({**whole, "form": 2}, True), ({**whole, "picked": 5}, True), ([], True), ("", True), (json.dumps(whole)[:-9], True)):     # nobody knows
            with self.subTest(window):
                path = self.main / ".work/kit/window.json"
                path.unlink(missing_ok=True) if window is None else self.put(path, window if isinstance(window, str) else json.dumps(window))
                self.answers(**{"POST /api/session": [0, {"data": {"id": sid, "model": {"id": "his"}, "time": {}}}]})
                engine.start("builder", "b1", "go on", "k", self.M, "high")
                self.assertEqual([c[1] for c in self.calls() if c[1].endswith("/model")], [] if stays else [f"/api/session/{sid}/model"])
                self.assertTrue(self.calls()[-1][1].endswith("/synthetic"))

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
        git, out, wall = ("git-guard", "active"), ("outside", "active"), ("key-wall", "active")
        for answer, gone in ((there(git, out, wall), []), (there(git, out), ["key-wall"]),
                             (there(git, wall), ["outside"]), ([0, {"data": [{"id": "outside"}, {}]}], ["git-guard", "outside", "key-wall"]), (there(git, ("outside", "failed"), wall), ["outside"]),
                             (there(("git-guard-refusing", "active"), out, wall), ["git-guard"]),
                             ([0, {"data": [{"state": {"status": "failed"}}]}], ["git-guard", "outside", "key-wall"])):
            with self.subTest(gone=gone, answer=answer):
                self.answers(**{"GET /api/plugin": answer})
                self.assertEqual(engine.guards(), gone)
        for shown, gone in (([], []), ([{"name": "init"}, {"name": "outside-refusing"}], ["outside"])):  # its `setup` threw
            with self.subTest(shown=shown):
                self.answers(**{"GET /api/command": [0, {"data": shown}]})
                self.assertEqual(engine.guards(), gone)
        with mock.patch.object(engine, "GUARDS_S", 0):
            for more, gone in (([], ["home-out"]), ([("home-out", "active")], [])):
                self.answers(**{"GET /api/plugin": there(git, out, wall, *more)})
                self.assertEqual((engine.guards(["home-out"]), engine.guards()), (gone, []))
        self.assertGreater(WAITS, 13)
        with mock.patch.object(engine, "GUARDS_S", 8):  # just after a start of the server, and past what the list of models waits
            self.answers(**{"GET /api/plugin": [*[there()] * 4, there(git), there(git, out, wall)]})
            self.assertEqual(engine.guards(), [])
        for act in (lambda: engine.send("ses_a", "x", "k"), lambda: engine.start("a", "b", "x", "k", self.M, "high")):
            self.answers(**{"GET /api/plugin": there(git, wall)})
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

    def test_any_timer_rests_and_goes_on(self):
        path = "/api/experimental/automation"
        rows = [{"id": "aut_1", "name": "a", "status": "active", "directory": "/x", "action": {"type": "shell", "command": "ls"}},
                {"id": "aut_2", "status": "active", "action": {"type": "prompt", "prompt": "hello"}},
                {"id": "aut_3", "name": "c", "status": "paused", "action": {}}, {"id": "aut_4", "name": "d", "status": "done"}]
        self.answers(**{f"GET {path}": [0, {"data": rows}]})
        self.assertEqual(engine.timers(), [{"id": "aut_1", "name": "a", "kind": "command", "said": "ls", "folder": "/x"},
                                           {"id": "aut_2", "name": "aut_2", "kind": "message", "said": "hello", "folder": ""}])
        for now, on, there, writes in (("active", False, True, ["pause"]), ("paused", False, True, []), ("paused", True, True, ["resume"]),
                                       ("active", True, True, []), ("done", True, True, []), (None, True, False, [])):
            with self.subTest(now=now, on=on):
                self.answers(**{f"GET {path}/aut_1": [0, {"data": {"status": now}}] if now else [1, '{"_tag": "AutomationNotFoundError"}'],
                                **{f"POST {path}/aut_1/{x}": [0, ""] for x in ("pause", "resume")}})
                self.assertEqual(engine.timer_turn("aut_1", on), there)
                self.assertEqual([c[1].rpartition("/")[2] for c in self.calls() if c[0] != "GET"], writes)

    def test_when_the_owner_was_last_here(self):
        for sid, more in (("ses_a", {}), ("ses_kid", {"parent_id": "ses_a"}), (engine.OURS + "x", {}), ("ses_far", {"folder": self.home})):
            self.session(sid, **more)
        self.assertEqual(engine.chat_times(), [NOW / 1000])


class Agents(World):
    def test_what_each_role_may_do(self):
        roles = {"builder": {"may_spawn": ["reader", "expert"], "deny": ["question", {"shell": "npm ci", "why": "x"}], "text": "Build."},
                 "reviewer": {"edit": [".work/**"], "color": "#ff6b6b"}, "reader": {"edit": []},
                 "expert": {"edit": [".work/**"], "chat": True}}
        os.chdir(self.lane)
        self.assertEqual(engine.write_agents(roles), [f".opencode/agents/{name}.md" for name in roles])
        rules = {}
        for name in roles:
            head, _, body = common.read(self.lane / f".opencode/agents/{name}.md")[4:].partition("\n---\n")
            self.assertTrue(body.startswith("## This role, every turn\n"))
            self.assertNotIn("model:", head)
            self.assertEqual([x for x in head.splitlines() if x.startswith("color")], ['color: "#ff6b6b"'] * (name == "reviewer"))
            self.assertIn(f"mode: {({'reader': 'subagent', 'expert': 'all'}).get(name, 'primary')}\n", head)
            rules[name] = [json.loads(line[4:]) for line in head.splitlines() if line.startswith("  - ")]
        self.assertTrue(body.strip())
        for role, action, resource, want in (
                ("builder", "shell", "npm ci", "allow"), ("builder", "anything", "x", "allow"), ("builder", "edit", "a/b", "allow"),
                ("builder", "external_directory", "/x/*", "allow"), ("builder", "read", "a/.env", "deny"),
                ("builder", "read", "auth.json", "deny"), ("builder", "read", "/h/.credentials.json", "deny"),
                *(("builder", "read", x, "deny") for x in (".netrc", "/h/_netrc", "/h/.git-credentials", "/h/.config/gh/hosts.yml", "C:/h/AppData/Roaming/GitHub CLI/hosts.yml",
                                                           "/h/.config/glab-cli/config.yml", "/h/.docker/config.json", "/h/.aws/credentials", "/h/.ssh/id_ed25519", "~/.npmrc")),
                *(("builder", "read", x, "allow") for x in (".npmrc", "web/.npmrc", "/p/x/.vibecode/jobs/b1/web/.npmrc", "docker/config.json", "hosts.yml", "app/config.yml", "src/credentials", "/h/.ssh/id_ed25519.pub")),
                *((role, "read", x, "deny") for role in roles for x in ("/h/.kube/config", "C:\\h\\.ssh\\config".replace("\\", "/"), ".mcp.json", "/x/server.pem", "/x/private.key", "C:/x/ENV~1", ".env::$DATA", "/h/.zsh_history", "/x/secrets.txt")),
                *(("builder", "read", x, "allow") for x in (".env.example", "/x/certifi/cacert.pem", "docs/ssh.md", "/x/environment.py", "src/auth.ts")),
                ("builder", "read", "a.py", "allow"), ("builder", "read", "src/oauth.json", "allow"), ("builder", "skill", "x", "deny"), ("builder", "execute", "x", "deny"),
                ("builder", "classify", "x", "deny"), ("builder", "server_tool", "x", "deny"),
                ("builder", "question", "x", "deny"), ("reviewer", "question", "x", "allow"),
                ("builder", "subagent", "reader", "allow"), ("builder", "subagent", "general", "deny"),
                ("reviewer", "subagent", "reader", "deny"), ("builder", "edit", "/p/x/.vibecode/jobs/b1", "deny"),
                ("builder", "edit", "/p/x/.vibecode/jobs/b1/a.py", "allow"), ("reviewer", "edit", "/p/x/.vibecode/jobs/b1", "deny"),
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

    def test_the_settings_of_the_chats_in_the_hidden_folder(self):
        """The kit's guards by name and nothing else, also none of the owner's own; the addresses are his. With the real one: a project's file
        that names each of these otherwise changes nothing."""
        his, top = self.home / "config", self.main / ".vibecode"
        self.put(his / "opencode/opencode.jsonc", '{"providers": { // his\n "here": {"settings": {"baseURL": "http://a//b",}}, /* x */ "signed": {}},}')
        self.put(self.main / "opencode.json", '{"providers": {"here": {"settings": {"baseURL": "http://x"}}, "signed": {"settings": {"baseURL": "http://y"}}}}')
        ids = {"g": "openai/gpt-6.2-sol", "m": "google/gemini-4-pro", "p": "x/google/gemini-3.1-pro", "k": "xai/grok-4.5", "none": "x/no-number"}
        own = {**{name: {"id": id_, "rank": 1} for name, id_ in ids.items()}, "own": {"id": "x/own", "rank": 1, "input": 100}}
        with mock.patch.object(common, "HOME", top), mock.patch.dict(os.environ, XDG_CONFIG_HOME=str(his)), \
                mock.patch.object(table, "_own", return_value=own):
            wall, said = engine.wall(), engine.elsewhere()
        may = {x["resource"] for x in wall["policies"] if x["effect"] == "allow"}
        self.assertEqual(wall["policies"][0], {"action": "plugin.use", "resource": "*", "effect": "deny"})  # the last that fits counts
        self.assertIn({"action": "mcp.use", "resource": "*", "effect": "deny"}, wall["policies"])
        self.assertLessEqual(set(engine.GUARDS), set(wall["plugins"]))
        self.assertEqual(may, {str(top / ".opencode/plugins" / x) for x in (*(f"{name}.js" for name in wall["plugins"]), "vibecode-mark/*")})
        self.assertEqual(wall["providers"].pop("here"), {"settings": {"baseURL": "http://a//b"}})
        self.assertEqual(wall["compaction"], {"auto": True, "buffer": "30%"})
        self.assertEqual(wall["tool_output"], {})  # it takes the owner's own away
        left = lambda limit: (n := min(limit.get("context", 10**9), limit["input"])) - round(n * .3)  # OpenCode's own sum
        cut = {f"{name}/{model}": left(says["limit"])
               for name, one in wall["providers"].items() for model, says in one["models"].items()}
        self.assertEqual(cut, {**{f"claude-agent/claude-{x}": 350_000 for x in ("fable-5-2", "opus-5-6", "sonnet-5-6")}, "claude-agent/haiku": 95_000,
                               "openai/gpt-6.2-sol": 245_000, "google/gemini-4-pro": 250_000, "x/google/gemini-3.1-pro": 190_000, "xai/grok-4.5": 170_000, "x/own": 70})
        self.assertEqual([x.split(",")[0] for x in said], ["the project's settings send the provider signed to http://y"])

    def test_the_owners_own_things_stay_out_until_one_line_names_them(self):
        his, top = self.home / "config", self.main / ".vibecode"
        for path in ("plugins/news.js", "plugins/bar/index.ts", "plugins/notes.md", "skills/tidy/SKILL.md", "AGENTS.md"):
            self.put(his / "opencode" / path, "x\n")
        self.put(self.home / ".claude/skills/deep/SKILL.md", "x\n")
        self.put(his / "opencode/opencode.json", '{"plugins": ["-opencode.x", "*", "pack@1.2.3", {"package": "@some/auth@2", "options": {}}, "../tools/own"], "mcp": {"servers": {"files": {}}}}')
        self.put(his / "opencode/opencode.jsonc", '{"plugin": [["old", {}]], "mcp": {"my server": {"type": "local"}, "timeout": 5}}')
        everything = {"plug-ins": ["bar", "news", "pack", "@some/auth", "own", "old"], "skills": ["tidy", "deep"], "tool servers": ["files", "my server"], "rules": ["rules"]}
        got = lambda *out: {kind: left for kind, some in everything.items() if (left := [x for x in some if x not in out])}
        own = str((his / "tools/own").resolve())
        with mock.patch.object(common, "HOME", top), mock.patch.dict(os.environ, XDG_CONFIG_HOME=str(his)), mock.patch.object(Path, "home", return_value=self.home):
            for back in ([], ["news", "files", "tidy", "rules"], ["pack", "@some/auth", "own", "my server"]):
                with self.subTest(back):
                    self.put(top / ".kit/kit.json", json.dumps({"let_in": back}))
                    self.assertEqual(engine.left_out(), got(*back))
                    wall, rules = engine.wall()["policies"], engine._rules({}, [])
                    may = lambda action, what: [x["effect"] for x in wall if x["action"] == action and fnmatch.fnmatchcase(what, x["resource"])][-1]
                    for action, name, what in (("plugin.use", "news", str(his / "opencode/plugins/news.js")), ("plugin.use", "bar", str(his / "opencode/plugins/bar/index.ts")),
                                               ("plugin.use", "pack", "pack"), ("plugin.use", "@some/auth", "@some/auth"), ("plugin.use", "own", own), ("plugin.use", "own", "../tools/own"),
                                               ("mcp.use", "files", "files"), ("mcp.use", "my server", "my server"), ("mcp.use", "other", "other")):
                        self.assertEqual(may(action, what), "allow" if name in back else "deny", name)
                    self.assertEqual([x[1] for x in rules if x[0] == "skill"][1:], back)
                    self.assertEqual([(x, "*", "allow") in rules for x in ("files_*", "my_server_*")], [x in back for x in ("files", "my server")])

    def test_a_model_that_only_our_limit_names_is_not_there(self):
        top = self.main / ".vibecode"
        row = lambda id_, name=None, context=200_000: {"providerID": id_.split("/")[0], "id": id_.split("/")[1], "name": name or id_.split("/")[1], "limit": {"context": context}, "variants": []}
        names = lambda *ids: {"providers": {name: {"models": {x.split("/")[1]: {} for x in ids if x.startswith(name + "/")}} for name in {x.split("/")[0] for x in ids}}}
        config = [{"path": str(self.home / "opencode.json"), "info": names("x/his")}, {"path": str(top / ".opencode/opencode.jsonc"), "info": names(
            "claude-agent/big", "claude-agent/haiku", "x/his", "x/gone", "x/known", "x/local")}]
        rows = [row("claude-agent/big", context=1_000_000), row("x/his"), row("x/gone"), row("x/known", "Known"), row("x/local", context=64_000)]
        there = {"x/his", "x/known", "x/local"}
        for name, haiku, want in (("signed in", "Claude Haiku", there | {"claude-agent/big", "claude-agent/haiku"}), ("not signed in", None, there)):
            with self.subTest(name), mock.patch.object(common, "HOME", top), mock.patch.object(common, "place", return_value=self.main), \
                    mock.patch.object(common, "HERE", top / "tools/kit"):
                self.answers(**{"GET /api/config": [0, config], "GET /api/model": [0, [*rows, row("claude-agent/haiku", haiku)]]})
                self.assertEqual(set(engine.models()), want)

    def test_before_the_kit_is_in_its_claude_models_count_once_the_owner_is_signed_in(self):
        """An OpenCode without settings of the owner's own lists no `claude-opus-5-6`: the look and the first deploy refused every project there."""
        row = lambda id_: {"providerID": id_.split("/")[0], "id": id_.split("/")[1], "limit": {"input": 7}, "variants": []}
        ours = {one["id"] for one in table._kit("models").values()}
        for name, there, want in (("signed in", ["claude-agent/haiku", "claude-agent/opus", "x/y"], ours | {"claude-agent/opus", "x/y"}), ("not signed in", ["x/y"], {"x/y"})):
            with self.subTest(name):
                self.answers(**{"GET /api/model": [0, [row(x) for x in there]]})
                got = engine.models()
                self.assertEqual((set(got), got.get("claude-agent/haiku", {}).get("input")), (want, 7 if name == "signed in" else None))  # what is listed wins
                self.assertEqual(table.faults({"builder": {"model": "opus-5.6", "effort": "high"}}, table._kit("models"))[0] == [], name == "signed in")
                with mock.patch.object(common, "HERE", self.main / "tools/kit"):   # it is in: only what is listed
                    self.assertEqual(set(engine.models()), {*there})

    def test_how_deep_children_start_children(self):
        """The last settings file with an `experimental` holds as a whole, so nothing of another one may be hidden by it."""
        home, mine = self.home / "opencode.json", self.main / ".opencode/opencode.json"
        for name, there, rows, before, after, why in (
                ("nothing is set", None, [], 2, '{\n  "experimental": {\n    "subagent_depth": 3\n  }\n}\n', ""),
                ("other settings stay", '{\n    "model": "a/b"\n}', [(mine, {})], 2, '{\n    "model": "a/b",\n    "experimental": {\n        "subagent_depth": 3\n    }\n}\n', ""),
                ("beside the project's own", '{"experimental": {"x": 1}}', [(home, {"experimental": {"subagent_depth": 9}}), (mine, {"experimental": {"x": 1}})], 2,
                 '{\n  "experimental": {\n    "x": 1,\n    "subagent_depth": 3\n  }\n}\n', ""),
                ("the owner's own is deep enough", None, [(home, {"experimental": {"subagent_depth": 3}})], 3, None, ""),
                ("deeper", '{"experimental": {"subagent_depth": 5}}', [(mine, {"experimental": {"subagent_depth": 5}})], 5, '{"experimental": {"subagent_depth": 5}}', ""),
                ("the owner's own would be hidden", None, [(home, {"experimental": {"x": 1}})], 2, None, "would hide them"),
                ("comments", '{} // mine', [(mine, {})], 2, '{} // mine', "no plain JSON")):
            with self.subTest(name):
                mine.unlink(missing_ok=True)
                if there is not None:
                    self.put(mine, there)
                self.answers(**{"GET /api/config": [0, [{"type": "document", "path": str(at), "info": info} for at, info in rows] + [{"type": "directory", "path": "x"}]]})
                self.assertEqual(engine.depth(), before)
                if why:
                    with self.assertRaisesRegex(common.Refused, why):
                        engine.deepen(3)
                else:
                    self.assertEqual(engine.deepen(3), ".opencode/opencode.json" if before < 3 else None)
                self.assertEqual(mine.read_text(encoding="utf-8") if mine.is_file() else None, after)
        self.answers(**{"GET /api/config": [1, "no server"]})
        self.assertIsNone(engine.depth())

    def test_the_fake_offers_the_same_functions(self):
        for name in ("sessions", "messages", "session_id", "who", "start", "send", "close", "write_agents", "owner_said", "commands",
                     "models", "depth", "deepen", "guards", "timer", "timer_off", "older_jobs", "timers", "timer_turn", "chat_times", "spend", "foreign_agents", "check"):
            with self.subTest(name=name):
                self.assertEqual(inspect.signature(getattr(engine, name)), inspect.signature(getattr(fake, name)))
        self.assertEqual(engine.session_id("builder", "b1"), fake.session_id("builder", "b1"))
        self.assertEqual(set(engine.OWN), set(fake.OWN))
