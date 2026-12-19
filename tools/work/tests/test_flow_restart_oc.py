"""`restart_oc.py`: `flow.py restart-oc` starts a detached child, or schedules a one-time job (`SCHEDULE`); its
`--run` restarts OpenCode, names the gate PIDs lost and the sessions cut, tells each live lane, each cut session and
the coordinator, and runs `UNSCHEDULE` last. Fakes only: no test restarts, starts or schedules anything.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import datetime
import io
import json
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import kit_tree

sys.path.insert(0, str(kit_tree.WORK))
import restart_oc  # noqa: E402

NOW = time.mktime((2026, 12, 3, 14, 0, 30, 0, 0, -1))
BUSY = (("ses_a", "builder", "Lane: a", "shell `lk.py test x`"), ("ses_top", "build", "Owner's", "a model turn"))
SCHEDULE = ["at-once", "--in={sec}", "--name={task}", "--when={at}", "{run}"]
UNSCHEDULE = ["at-remove", "{task}"]


class Fake:
    """Every outside call of `restart_oc` that acts, recorded in `calls`."""

    def __init__(self, restart=0, up_after=1, before=(1, 2, 3), after=(1, 3), coordinator="ses_coord",
                 lanes=(("ses_a", "block a"), ("ses_b", "block b")), fail=(), busy=BUSY, child=(0, "4242")):
        self.calls, self.restart, self.up_after, self.fail = [], restart, up_after, set(fail)
        self.snaps, self.lane_list, self.coord, self.polls = [list(before), list(after)], lanes, coordinator, 0
        self.busy_list, self.t, self.child = busy, NOW, child

    def call(self, argv):
        self.calls.append(("call", argv))
        return 0, ""

    def detach(self, argv):
        self.calls.append(("detach", argv))
        return self.child

    def oc(self, *args):
        self.calls.append(("oc", " ".join(args)))
        if args == ("service", "restart"):
            return self.restart, "" if self.restart == 0 else "boom"
        self.polls += 1
        return (0, "http://127.0.0.1:4096") if self.polls >= self.up_after else (1, "not running")

    def gates(self):
        self.calls.append(("gates",))
        return self.snaps.pop(0)

    def busy(self):
        return None if self.busy_list is None else list(self.busy_list)

    def lanes(self, msg):
        self.calls.append(("lanes", msg))
        return list(self.lane_list)

    def send(self, sid, text):
        self.calls.append(("send", sid, text))
        return sid not in self.fail, "" if sid not in self.fail else "error"

    def coordinator(self):
        return self.coord

    def sleep(self, s):
        self.t += s

    def now(self):
        return self.t


def kinds(fake):
    return [c[0] if c[0] != "oc" else c[1] for c in fake.calls]


def sent(fake):
    return {c[1]: c[2] for c in fake.calls if c[0] == "send"}


def tool(name, status, **args):
    return json.dumps({"type": "tool", "name": name, "state": {"status": status, "input": args}})


class RestartOc(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="restart-oc-"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        for name, value in (("SCHEDULE", SCHEDULE), ("UNSCHEDULE", UNSCHEDULE)):
            patch = mock.patch.object(restart_oc, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def main(self, argv, fake):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = restart_oc.main(argv, fake, self.tmp)
        return code, out.getvalue(), err.getvalue()

    def log(self):
        return (self.tmp / "flow" / "restart-oc.log").read_text(encoding="utf-8")

    def test_schedule_names_the_busy_sessions_it_will_cut(self):
        for argv, schedules in ((["--in", "3"], True), (["--in", "3", "--dry"], False)):
            with self.subTest(argv=argv):
                fake = Fake()
                code, out, _ = self.main(argv, fake)
                self.assertEqual(code, 0)
                self.assertIn("will cut: builder ses_a Lane: a: shell `lk.py test x`", out)
                self.assertIn("will cut: build ses_top Owner's", out)
                self.assertEqual(("restarts OpenCode at 14:03" in out, "at-once --in=180" in out),
                                 (schedules, not schedules))
                self.assertEqual(len(fake.calls), int(schedules))
                if schedules:
                    (kind, argv_), = fake.calls
                    self.assertEqual(argv_[:4], ["at-once", "--in=180", f"--name={restart_oc.TASK}",
                                                 "--when=2026-12-03T14:03:30"])
                    self.assertEqual(argv_[4:6], [restart_oc.python(), "-I"])
                    self.assertEqual((Path(argv_[-2]).name, argv_[-1]), ("restart_oc.py", "--run"))

    def test_run_inside_an_item_is_its_line_quoted_for_the_os(self):
        at, run = datetime.datetime(2026, 12, 3, 14, 3), ["-I", "-X", "utf8", str(Path(restart_oc.__file__)), "--run"]
        argv = restart_oc.job(["sh", "-c", "echo {run} | at now + {min} minutes"], at, 3, win=False)
        word = argv[2].removeprefix("echo ").removesuffix(" | at now + 3 minutes")
        self.assertEqual(argv[:2], ["sh", "-c"])
        self.assertEqual(shlex.split(shlex.split(word)[0]), [sys.executable] + run)
        with mock.patch.object(restart_oc.sys, "executable", r"C:\Py 3\python.exe"):
            argv = restart_oc.job(["schtasks", "/Create", "/F", "/SC", "ONCE", "/TN", "{task}", "/ST", "{hhmm}",
                                   "/TR", "{line}", "x={run}"], at, 3, win=True)
        line = subprocess.list2cmdline([r"C:\Py 3\python.exe"] + run)
        self.assertEqual(argv[6:], [restart_oc.TASK, "/ST", "14:03", "/TR", line,
                                    "x=" + subprocess.list2cmdline([line])])
        self.assertTrue(line.startswith('"C:\\Py 3\\python.exe" -I'))

    def test_the_job_runs_on_pythonw_on_windows_when_there_is_one(self):
        exe = self.tmp / "python.exe"
        for win, has_w, want in ((True, True, "pythonw.exe"), (True, False, "python.exe"), (False, True, "python.exe")):
            with self.subTest(win=win, has_w=has_w), mock.patch.object(restart_oc.sys, "executable", str(exe)):
                (self.tmp / "pythonw.exe").unlink(missing_ok=True)
                if has_w:
                    (self.tmp / "pythonw.exe").write_text("")
                self.assertEqual(Path(restart_oc.python(win)).name, want)

    def test_no_schedule_set_starts_a_detached_child_that_waits(self):
        for argv, child in (([], (0, "4242")), (["--in", "3", "--dry"], (0, "4242")), ([], (1, "access denied"))):
            with self.subTest(argv=argv, child=child), mock.patch.object(restart_oc, "SCHEDULE", []):
                fake = Fake(child=child)
                code, out, err = self.main(argv, fake)
                after = "180" if "--in" in argv else "120"
                run = [restart_oc.python(), "-I", "-X", "utf8", str(Path(restart_oc.__file__)), "--run", "--after",
                       after]
                if "--dry" in argv:
                    self.assertEqual((code, fake.calls), (0, []))
                    self.assertIn(restart_oc.line(run), out)
                elif child[0]:
                    self.assertEqual((code, fake.calls), (1, [("detach", run)]))
                    self.assertIn("the child did not start: access denied", err)
                else:
                    self.assertEqual((code, fake.calls), (0, [("detach", run)]))
                    self.assertIn("child pid 4242 restarts OpenCode at 14:02", out)
                    self.assertIn("will cut: builder ses_a", out)

    def test_detach_leaves_the_process_tree_on_each_os(self):
        no_job = OSError("breakaway refused")
        for win, fails, want in ((True, 0, [0x01000208]), (True, 1, [0x01000208, 0x208]), (False, 0, ["session"]),
                                 (True, 2, [0x01000208, 0x208])):
            with self.subTest(win=win, fails=fails):
                seen = []

                def popen(argv, **kw):
                    seen.append(kw.get("creationflags", "session" if kw.get("start_new_session") else None))
                    self.assertEqual((kw["stdin"], kw["stdout"], kw["close_fds"]), (subprocess.DEVNULL,) * 2 + (True,))
                    if len(seen) <= fails:
                        raise no_job
                    return mock.Mock(pid=77)

                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    got = restart_oc.detach(["py", "--run"], win, popen)
                self.assertEqual(seen, want)
                self.assertEqual(got, (1, "breakaway refused") if fails == 2 else (0, "77"))
                # in a job that refuses breakaway the child may die with it: say so, with the way out
                self.assertEqual("set SCHEDULE" in err.getvalue(), fails == 1)

    def test_run_after_waits_before_it_restarts(self):
        fake = Fake()
        self.assertEqual(self.main(["--run", "--after", "120"], fake)[0], 0)
        self.assertIn("restart in 120 s", self.log())
        self.assertIn("OpenCode restarted at 14:02", sent(fake)["ses_top"])
        for argv in (["--run", "--after"], ["--run", "--after", "x"], ["--run", "1"]):
            with self.subTest(argv=argv):
                fake = Fake()
                self.assertEqual((self.main(argv, fake)[0], fake.calls), (2, []))

    def test_gates_on_windows_are_the_running_pids_the_gate_slots_hold(self):
        for pool, k, body in (("cpu", 0, "lane-a 2026-12-03 14:00\r\npid 4321\r\n"), ("software", 1, "x\npid 999\n")):
            (self.tmp / "ci" / pool).mkdir(parents=True, exist_ok=True)
            (self.tmp / "ci" / pool / f"slot{k}").write_text(body, encoding="utf-8", newline="")
        out = '"python.exe","4321","Console","1","10,000 K"\n"pythonw.exe","55","Console","1","9 K"\n'
        self.assertEqual(restart_oc.tasklist_pids(out), {4321, 55})
        real = restart_oc.Real()
        with mock.patch.object(restart_oc, "WIN", True), mock.patch.object(real, "_run", return_value=(0, out)) as run, \
                mock.patch.object(restart_oc.flow, "main_work", return_value=self.tmp):
            self.assertEqual(real.gates(), [4321])
        self.assertEqual(run.call_args.args[0][0], "tasklist")
        with mock.patch.object(real, "_run", return_value=(0, " 12 python3 tools/ci/gate.py run\n 13 vim\n")), \
                mock.patch.object(restart_oc, "WIN", False):
            self.assertEqual(real.gates(), [12])

    def test_schedule_says_when_nothing_is_cut_or_it_cannot_tell(self):
        for busy, line in (((), "will cut: none"), (None, "will cut: not known")):
            with self.subTest(busy=busy):
                code, out, _ = self.main(["--dry"], Fake(busy=busy))
                self.assertEqual(code, 0)
                self.assertIn(line, out)

    def test_a_bad_call_is_usage_and_schedules_nothing(self):
        for argv in (["--in"], ["--in", "0"], ["--in", "x"], ["--in", "500"], ["--bogus"]):
            with self.subTest(argv=argv):
                fake = Fake()
                self.assertEqual((self.main(argv, fake)[0], fake.calls), (2, []))

    def test_run_restarts_then_tells_lanes_cut_sessions_and_the_coordinator_then_unschedules(self):
        fake = Fake(up_after=3)
        self.assertEqual(self.main(["--run"], fake)[0], 0)
        self.assertEqual(kinds(fake), ["gates", "service restart", "service status", "service status",
                                       "service status", "gates", "lanes", "send", "send", "send", "send", "call"])
        self.assertIn("OpenCode restarted at 14:00; gate processes lost in it: 2.", fake.calls[6][1])
        got = sent(fake)
        self.assertEqual(list(got), ["ses_a", "ses_b", "ses_top", "ses_coord"])
        self.assertEqual(got["ses_a"], "block a\n" + restart_oc.CUT.format(what="shell `lk.py test x`"))  # cut lane
        self.assertEqual(got["ses_b"], "block b")                                                         # idle lane
        self.assertTrue(got["ses_top"].startswith("OpenCode restarted"))
        self.assertIn("while it ran a model turn", got["ses_top"])
        summary = got["ses_coord"]
        self.assertIn("LOST: 2", summary)
        self.assertIn("told 3 session(s)", summary)
        self.assertNotIn("Your turn was cut", summary)
        self.assertIn("cut: builder ses_a Lane: a: shell `lk.py test x`; build ses_top Owner's: a model turn", summary)
        self.assertEqual(fake.calls[-1], ("call", ["at-remove", restart_oc.TASK]))
        self.assertIn("before: gates 1,2,3; busy (cut): builder ses_a", self.log())
        self.assertIn("LOST: 2", self.log())

    def test_no_unschedule_set_runs_nothing_last(self):
        with mock.patch.object(restart_oc, "UNSCHEDULE", []):
            fake = Fake()
            self.assertEqual(self.main(["--run"], fake)[0], 0)
        self.assertNotIn("call", kinds(fake))

    def test_a_cut_coordinator_hears_of_it_in_its_summary_only(self):
        fake = Fake(busy=BUSY + (("ses_coord", "build", "Coordinator", "shell `gate.py wait 1f83`"),))
        self.assertEqual(self.main(["--run"], fake)[0], 0)
        self.assertEqual([c[1] for c in fake.calls if c[0] == "send"].count("ses_coord"), 1)
        self.assertTrue(sent(fake)["ses_coord"].endswith(restart_oc.CUT.format(what="shell `gate.py wait 1f83`")))

    def test_run_always_unschedules_and_says_what_failed(self):
        for kw, told, lost in (({"restart": 1}, False, None),           # the restart failed: no lane is told
                               ({"up_after": 99}, False, None),         # never came up: the job still goes
                               ({"fail": ("ses_a",)}, True, "ses_a")):  # one lane's send failed: the log names it
            with self.subTest(kw=kw):
                fake = Fake(**kw)
                self.assertEqual(self.main(["--run"], fake)[0], 1)
                self.assertEqual(fake.calls[-1], ("call", ["at-remove", restart_oc.TASK]))
                self.assertEqual("ses_a" in sent(fake), told)
                self.assertIn("FAILED", self.log())
                if lost:
                    self.assertIn(f"not told: {lost}", self.log())

    def test_busy_sessions_are_the_turns_a_restart_cuts(self):
        db, now = self.tmp / "oc.db", NOW * 1000
        con = sqlite3.connect(db)
        con.execute("create table session_v2 (id, parent_id, agent, title, time_updated, time_busy, time_idle, "
                    "time_archived)")
        con.execute("create table session_part (session_id, type, time_updated, data)")
        con.executemany("insert into session_v2 values (?,?,?,?,?,?,?,?)", [
            ("ses_lane", "ses_co", "builder", "Lane: a", now - 6e4, now - 9e5, None, None),       # busy, runs a test
            ("ses_think", None, "build", "Owner's", now - 6e4, now - 5e3, now - 9e3, None),       # busy, no tool
            ("ses_idle", "ses_co", "reviewer", "Review b", now - 6e4, now - 9e5, now - 6e4, None),  # idle since
            ("ses_stale", None, "build", "Old", now - 13 * 3.6e6, now - 14 * 3.6e6, None, None),  # a dead busy mark
            ("ses_arch", None, "build", "Archived", now - 6e4, now - 9e5, None, now - 1),
            ("ses_boss", None, "build", "Boss", now - 6e4, now - 9e5, None, None),                # a subagent call
            ("ses_kid", "ses_boss", "helper", "Helper", now - 6e4, now - 9e5, None, None),        # its rerun repeats
            ("ses_ask", "ses_co", "builder", "Lane: c", now - 6e4, now - 9e5, None, None)])       # the asker itself
        con.executemany("insert into session_part values (?,?,?,?)", [
            ("ses_lane", "tool", now - 9e5, tool("shell", "completed", command="git status")),
            ("ses_lane", "tool", now - 6e4, tool("shell", "running", command="python3 tools/work/lk.py test x\nmore")),
            ("ses_think", "tool", now - 9e4, tool("read", "completed", path="a")),
            ("ses_boss", "tool", now - 6e4, tool("subagent", "running", description="find X")),
            ("ses_kid", "tool", now - 6e4, tool("grep", "running", pattern="X")),
            ("ses_ask", "tool", now - 6e4, tool("shell", "running", command="python3 flow.py restart-oc --in 2"))])
        con.commit()
        con.close()
        self.assertEqual(restart_oc.busy_sessions(db, now), [
            ("ses_lane", "builder", "Lane: a", "shell `python3 tools/work/lk.py test x`"),
            ("ses_think", "build", "Owner's", "a model turn (no tool running)"),
            ("ses_boss", "build", "Boss", "subagent `find X`")])
        self.assertIsNone(restart_oc.busy_sessions(self.tmp / "none.db", now))

    def test_flow_py_hands_the_verb_to_this_module(self):
        import flow
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(flow.main(["restart-oc", "--in", "0"]), 2)
        self.assertIn("restart-oc", flow.OWN)
        self.assertIn("restart_oc.py --run", err.getvalue())

    def test_lane_blocks_are_broadcasts_blocks_by_session(self):
        lines = ["broadcast: 2 lane(s); send each ...", "--- ses_a lane-a (quiet 2h, maybe done)", "text a\nmore",
                 "--- ses_b lane-b", "text b"]
        self.assertEqual(restart_oc.lane_blocks(lines), [("ses_a", "text a\nmore"), ("ses_b", "text b")])
        self.assertEqual(restart_oc.lane_blocks(["broadcast: no live lane"]), [])

    def test_pi_seat_busy_sessions_and_restart_not_tracked(self):
        import os
        import role_data
        agent, xdg = self.tmp / "pi-agent", self.tmp / "xdg"
        folder = agent / "sessions" / "--p--"
        folder.mkdir(parents=True)
        now = NOW * 1000
        events = [
            {"type": "session", "id": "pi_busy", "timestamp": now - 120000, "cwd": "/p"},
            {"type": "custom", "customType": "role-seat", "data": {"role": "builder"}},
            {"type": "session_info", "name": "Lane: pi-x"},
            {"type": "message", "id": "u1", "timestamp": now - 60000, "message": {"role": "user", "timestamp": now - 60000,
             "content": [{"type": "text", "text": "build"}]}},
            {"type": "message", "id": "a1", "timestamp": now - 30000, "message": {"role": "assistant", "stopReason": "toolUse",
             "timestamp": now - 30000, "content": [{"type": "toolCall", "id": "t1", "name": "bash",
              "arguments": {"command": "pytest"}}]}},
        ]
        (folder / "2026_pi_busy.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"PI_CODING_AGENT_DIR": str(agent), "XDG_DATA_HOME": str(xdg)}):
            got = restart_oc.busy_sessions(role_data.default_db(), now)
        self.assertEqual(got, [("pi_busy", "builder", "Lane: pi-x", "bash `pytest`")])
        (self.tmp / "seat.json").write_text('{"seat": "pi"}\n', encoding="utf-8")
        code, out, err = self.main(["--dry"], restart_oc.Real())
        self.assertEqual(code, 1)
        self.assertIn("pi: not tracked", out + err)


if __name__ == "__main__":
    unittest.main()
