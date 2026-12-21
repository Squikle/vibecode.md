"""coord-beat.py, the coordinator's read-only heartbeat, and its line modules `beat_lines.py` and `beat_waits.py`: its
`--selftest`, the refusal of unknown arguments, and each line on a scratch `.work` and a scratch session database.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import kit_tree

HERE = kit_tree.WORK
ROOT = HERE.parents[1]
SCRIPT = HERE / "coord-beat.py"
H = 3_600_000
DENIED = 'Subagent depth limit reached (1). Increase "experimental.subagent_depth" to allow nested subagents.'


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path: Path, text: str, age_min: float = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, (time.time() - age_min * 60,) * 2)


def helper_db(path: Path, now: float, calls: dict) -> None:
    """A coordinator and its children; `calls`: per child agent, (hours ago, refused) of its one `helper` call."""
    con = sqlite3.connect(path)
    con.executescript("create table session_v2 (id text, parent_id text, agent text, title text, directory text,"
                      " time_created integer, time_updated integer);"
                      "create table session_message (id text, session_id text, type text, seq integer,"
                      " time_created integer, data text);"
                      "create table session_part (message_id text, session_id text, ordinal integer, type text,"
                      " time_created integer, data text);")
    con.execute("insert into session_v2 values ('ses_boss', null, 'coordinator', 'project coordinator', ?, ?, ?)",
                (str(ROOT), now - 40 * H, now))
    for agent, (hours, refused) in calls.items():
        sid, at = f"ses_{agent}", now - hours * H
        con.execute("insert into session_v2 values (?, 'ses_boss', ?, ?, ?, ?, ?)",
                    (sid, agent, agent.upper(), str(ROOT), at, at))
        con.execute("insert into session_message values (?, ?, 'user', 0, ?, '{\"text\": \"go\"}')",
                    (sid + "-u", sid, at))
        state = {"status": "error", "error": {"type": "tool.execution", "message": DENIED}} if refused \
            else {"status": "completed"}
        part = {"type": "tool", "name": "subagent", "state": {**state, "input": {"agent": "helper", "prompt": "x"}}}
        con.execute("insert into session_part values (?, ?, 0, 'tool', ?, ?)", (sid + "-a", sid, at, json.dumps(part)))
    con.commit()
    con.close()


class Beat(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.beat = load(SCRIPT, "coord_beat_t")
        self.lines = load(HERE / "beat_lines.py", "beat_lines_t")
        self.now = time.time() * 1000

    def test_a_relative_xdg_data_home_falls_back_to_the_default(self):
        """relative-xdg-data-home: a relative `XDG_DATA_HOME` is invalid (XDG spec), so the default
        `~/.local/share`; before, `as_uri()` of the relative db raised."""
        for path, db in ((HERE / "coord-beat.py", lambda m: m.opencode_db()),):
            for value, share in (("rel/share", Path.home() / ".local" / "share"), (str(path.parent), path.parent)):
                with self.subTest(path=path.name, value=value), mock.patch.dict(os.environ, {"XDG_DATA_HOME": value}):
                    spec = importlib.util.spec_from_file_location("xdg_" + path.stem.replace("-", "_"), path)
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    self.assertEqual(db(mod), share / "opencode" / "opencode.db")

    def test_selftest_and_the_refused_arguments(self):
        for args, rc in ((["--selftest"], 0), (["--bogus"], 2), (["status"], 2), (["--parent"], 2),
                         (["--selftest", "--parent", "x"], 2)):
            with self.subTest(args=args):
                out = subprocess.run([sys.executable, "-I", "-X", "utf8", str(SCRIPT), *args], capture_output=True,
                                     text=True, encoding="utf-8", timeout=120)
                self.assertEqual(out.returncode, rc, out.stdout + out.stderr)
                self.assertIn("SELFTEST OK" if rc == 0 else "usage:", out.stdout if rc == 0 else out.stderr)

    def test_run_finds_a_command_by_its_path(self):
        """npm's `opencode` is a `.cmd` shim on Windows, which a bare name cannot start: the session list came back
        empty and no coordinator was found."""
        seen = []
        with mock.patch.object(self.beat.shutil, "which", lambda name: f"C:/npm/{name}.cmd"), \
                mock.patch.object(self.beat.subprocess, "run",
                                  lambda cmd, **kw: seen.append(cmd) or subprocess.CompletedProcess(cmd, 0, "ok")):
            self.assertEqual(self.beat.run(["opencode", "session", "list"]), "ok")
        self.assertEqual(seen, [["C:/npm/opencode.cmd", "session", "list"]])

    def test_a_tracked_change_outside_the_planning_paths_is_named(self):
        for status, want in ((None, []), ("", []), (" M docs/BACKLOG.md\nM  docs/specs/x.md\n", []),
                             (" M src/app.py\n M docs/DESIGN.md\n",
                              ["main tree: 1 changed, not a planning path: src/app.py"]),
                             ("R  a.py -> src/b.py\n", ["main tree: 1 changed, not a planning path: src/b.py"]),
                             ("".join(f" M src/{n}.py\n" for n in range(6)),
                              ["main tree: 6 changed, not a planning path: src/0.py, src/1.py, src/2.py, src/3.py, "
                               "src/4.py ..."])):
            with self.subTest(status=status):
                self.assertEqual(self.lines.stray(status), want)

    def test_alerts_reach_the_coordinator_that_last_beat(self):
        """A push updates the session it lands in, so a guess by `updated` alone fed itself: a retired coordinator got
        every alert. A beat that knows its parent names it; a guess names none and counts only within 6 hours."""
        me, old = "ses_live0001", "ses_old00001"
        for arg, env, kids, file, top, want, kept in (
                (me, me, False, None, [], me, me),
                (old, me, False, me, [], old, me),                                 # a look at the old one's children
                (None, me, True, old, [(old, "coordinator", 0.1)], me, me),
                (None, None, False, me, [(me, "coordinator", 5), (old, "coordinator", 0.1)], me, me),
                (None, None, False, me, [(me, "coordinator", 7), (old, "coordinator", 1)], old, me),  # file's past 6 h
                (None, None, False, me, [(me, "coordinator", 7), (old, "coordinator", 30)], None, me),
                (None, None, False, None, [(old, "coordinator", 1)], old, None)):  # a guess writes no file
            with self.subTest(arg=arg, env=env, file=file, top=top):
                work = Path(tempfile.mkdtemp(dir=self.tmp))
                if file:
                    write(work / "watch" / "coordinator-id", file + "\n")
                env_patch = {"OPENCODE_SESSION_ID": env} if env else {}
                with mock.patch.dict(os.environ, env_patch), \
                        mock.patch.object(self.beat, "children", lambda db, p: [("ses_k", "LANE", self.now, True, None)]
                                          if kids and p == env else []):
                    if not env:
                        os.environ.pop("OPENCODE_SESSION_ID", None)
                    rows = [{"id": i, "title": t, "updated": self.now - h * H} for i, t, h in top]
                    self.assertEqual(self.beat.pick_parent(arg, rows, self.tmp / "none.db", work, self.now), want)
                named = work / "watch" / "coordinator-id"
                self.assertEqual(named.read_text(encoding="utf-8").strip() if named.is_file() else None, kept)

    def test_the_beat_counts_the_alerts_not_done(self):
        for text, want in ((None, []), ("", []), ("2026-11-29 06:45 ALERT a: x\ndone 2026-11-29 22:45 ALERT b: y\n"
                                                  "2026-11-30 22:45 ALERT c: z\n", ["alerts: 2 not done"]),
                           ("done 2026-11-29 06:45 ALERT a: x\nsome note\n", [])):
            with self.subTest(text=text):
                work = Path(tempfile.mkdtemp(dir=self.tmp))
                if text is not None:
                    write(work / "jobs" / "alerts.md", text)
                self.assertEqual(self.lines.alerts(work), want)

    def test_the_beat_warns_while_the_checkpoint_is_over_its_cap(self):
        """The spawn gate refused every spawn past it (3 of a week's refusals in a project); the beat warns instead."""
        self.lines.here_on_path()
        import role_gate  # noqa: PLC0415  the cap's one home
        cap = role_gate.NOW_CAP
        for size, want in ((None, []), (cap, []), (cap + 1, [f"WARN checkpoint: .work/coordinator-now.md is {cap + 1} B, "
                                                          f"over {cap} B: trim it (done parts to an archive with a "
                                                          "pointer); no spawn is refused for it"])):
            with self.subTest(size=size):
                work = Path(tempfile.mkdtemp(dir=self.tmp))
                if size is not None:
                    write(work / "coordinator-now.md", "x" * size)
                self.assertEqual(self.lines.checkpoint(work), want)

    def test_the_beat_names_the_spawn_gates_skips_of_seven_days(self):
        stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.now / 1000 - 60))
        for log, want in (("", []), (f"{stamp} ses_a builder fresh pass\n", []),
                          ("2000-01-01 00:00 ses_a builder fresh skip (no database)\n"  # 7 days old: not counted
                           f"{stamp} ses_a builder fresh pass\n{stamp} ses_a builder fresh ERROR (crash: OSError)\n"
                           f"{stamp} ses_a x resume skip (no database)\n",
                           ["WARN gate: 1 skipped, 1 ERROR in 7 days, a spawn went unchecked "
                            "(.work/telemetry/spawn-gate.log)"])):
            with self.subTest(log=log):
                work = Path(tempfile.mkdtemp(dir=self.tmp))
                write(work / "telemetry" / "spawn-gate.log", log)
                self.assertEqual(self.lines.gate_skips(work, self.now), want)

    def test_the_beat_names_a_refused_helper_call_of_the_last_day(self):
        def at(hours):
            return time.strftime("%m-%d %H:%M", time.localtime((self.now - hours * H) / 1000))
        for calls, want in (({"builder": (2, False), "reviewer": (3, False)}, []),
                            ({"builder": (2, True), "reviewer": (3, False)},
                             [f"HELPER refused 1 (first: builder, {at(2)})"]),
                            ({"builder": (2, True), "reviewer": (5, True)},
                             [f"HELPER refused 2 (first: reviewer, {at(5)})"]),
                            ({"builder": (30, True)}, [])):  # yesterday's refusal is not today's news
            with self.subTest(calls=calls):
                db = Path(tempfile.mkdtemp(dir=self.tmp)) / "oc.db"
                helper_db(db, self.now, calls)
                self.assertEqual(self.lines.helper_refused(db, self.now), want)
                out = self.beat.beat(db.parent / ".work", None, self.now, [], db, "")
                self.assertTrue(set(want) <= set(out), out)
        for body in (None, "not sqlite"):
            with self.subTest(db=body):
                db = Path(tempfile.mkdtemp(dir=self.tmp)) / "oc.db"
                if body is not None:
                    write(db, body)
                self.assertEqual(self.lines.helper_refused(db, self.now), [])

    def test_an_archived_child_is_no_child(self):
        """Archiving sets `time_updated` to now: an archived dead lane read as "ended 2 min ago"."""
        db = self.tmp / "oc.db"
        con = sqlite3.connect(db)
        con.execute("create table session_v2 (id, parent_id, title, time_updated, time_busy, time_idle, idle_outcome,"
                    " time_archived)")
        con.executemany("insert into session_v2 values (?,?,?,?,?,?,?,?)",
                        [("ses_kid", "ses_boss", "LANE1", self.now, 1, 2, "succeeded", None),
                         ("ses_gone", "ses_boss", "GONE", self.now, 1, 2, "failed", self.now)])
        con.commit()
        con.close()
        self.assertEqual([k[0] for k in self.beat.children(db, "ses_boss")], ["ses_kid"])


if __name__ == "__main__":
    unittest.main()
