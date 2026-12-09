"""`restart_oc.py`: `flow.py restart-oc` schedules a one-time job (`SCHEDULE`); its `--run` restarts OpenCode, names
the gate PIDs lost and the sessions cut, tells each live lane, each cut session and the coordinator, and runs
`UNSCHEDULE` last. Fakes only: no test restarts or schedules anything.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import datetime
import io
import json
import shlex
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import restart_oc  # noqa: E402

NOW = time.mktime((2026, 12, 3, 14, 0, 30, 0, 0, -1))
BUSY = (("ses_a", "builder", "Lane: a", "shell `lk.py test x`"), ("ses_top", "build", "Owner's", "a model turn"))
SCHEDULE = ["at-once", "--in={sec}", "--name={task}", "--when={at}", "{run}"]
UNSCHEDULE = ["at-remove", "{task}"]


class Fake:
    """Every outside call of `restart_oc` that acts, recorded in `calls`."""

    def __init__(self, restart=0, up_after=1, before=(1, 2, 3), after=(1, 3), coordinator="ses_coord",
                 lanes=(("ses_a", "block a"), ("ses_b", "block b")), fail=(), busy=BUSY):
        self.calls, self.restart, self.up_after, self.fail = [], restart, up_after, set(fail)
        self.snaps, self.lane_list, self.coord, self.polls = [list(before), list(after)], lanes, coordinator, 0
        self.busy_list, self.t = busy, NOW

    def call(self, argv):
        self.calls.append(("call", argv))
        return 0, ""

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
                    self.assertEqual(argv_[4:6], [sys.executable, "-I"])
                    self.assertEqual((Path(argv_[-2]).name, argv_[-1]), ("restart_oc.py", "--run"))

    def test_run_inside_an_item_is_its_quoted_line(self):
        at = datetime.datetime(2026, 12, 3, 14, 3)
        argv = restart_oc.job(["sh", "-c", "echo {run} | at now + {min} minutes"], at, 3)
        word = argv[2].removeprefix("echo ").removesuffix(" | at now + 3 minutes")
        self.assertEqual(argv[:2], ["sh", "-c"])
        self.assertEqual(shlex.split(shlex.split(word)[0]), [sys.executable, "-I", "-X", "utf8",
                                                             str(Path(restart_oc.__file__)), "--run"])

    def test_no_schedule_set_refuses_with_the_fix_and_schedules_nothing(self):
        for argv in ([], ["--dry"]):
            with self.subTest(argv=argv), mock.patch.object(restart_oc, "SCHEDULE", []):
                fake = Fake()
                code, out, err = self.main(argv, fake)
                self.assertEqual((code, out, fake.calls), (2, "", []))
                self.assertIn("no scheduler set: set SCHEDULE in tools/work/restart_oc.py", err)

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


if __name__ == "__main__":
    unittest.main()
