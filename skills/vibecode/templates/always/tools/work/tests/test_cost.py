"""cost.py over a tiny opencode database built here with a fixed clock: the line per role (sessions, steps, cached
read per session and per step), the `helper` lines (ran, refused), the 15-line cap and `--role`.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("cost", HERE / "cost.py")
cost = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cost)

NOW = 1_764_590_400_000  # 2025-12-01 12:00 UTC, in ms
HOUR = 3_600_000
HOME = f"C:/w/{cost.role_data.main_work(HERE.parents[1]).parent.name}"  # this project's folder (roles.json `projects`)
DENIED = 'Subagent depth limit reached (1). Increase "experimental.subagent_depth" to allow nested subagents.'


def helper_call(error=None):
    state = {"status": "error", "error": {"type": "tool.execution", "message": error}} if error else {"status": "completed"}
    return {"type": "tool", "name": "subagent", "state": {**state, "input": {"agent": "helper", "prompt": "x"}}}


def lane_call():  # the coordinator spawning a builder is no `helper` call
    return {"type": "tool", "name": "subagent", "state": {"status": "completed", "input": {"agent": "builder"}}}


def s(agent, steps, read, parent=None, title="", folder=HOME, parts=(), age=1, born=None, write=0, out=0, usd=0.0,
      think=0):
    """`age`: hours since the session was last written; `born`: since it started (default `age`)."""
    return {"agent": agent, "steps": steps, "read": read, "parent": parent, "title": title, "folder": folder,
            "parts": list(parts), "age": age, "born": born or age, "write": write, "out": out, "usd": usd, "think": think}


def build_db(path, sessions):
    db = sqlite3.connect(path)
    db.executescript("create table session_v2 (id text, parent_id text, agent text, title text, directory text,"
                     " time_created integer, time_updated integer, cost real, tokens_output integer, tokens_reasoning integer,"
                     " tokens_cache_read integer, tokens_cache_write integer);"
                     "create table session_message (id text, session_id text, type text, seq integer,"
                     " time_created integer, data text);"
                     "create table session_part (message_id text, session_id text, ordinal integer, type text,"
                     " time_created integer, data text);")
    for sid, x in sessions.items():
        at, born = NOW - x["age"] * HOUR, NOW - x["born"] * HOUR
        db.execute("insert into session_v2 values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (sid, x["parent"], x["agent"], x["title"], x["folder"], born, at, x["usd"], x["out"], x["think"],
                    x["read"], x["write"]))
        db.execute("insert into session_message values (?, ?, 'user', 0, ?, ?)", (f"{sid}-u", sid, at, '{"text": "go"}'))
        for i in range(x["steps"]):
            db.execute("insert into session_message values (?, ?, 'assistant', ?, ?, '{}')", (f"{sid}-a{i}", sid, i + 1, at))
        for i, p in enumerate(x["parts"]):
            db.execute("insert into session_part values (?, ?, ?, 'tool', ?, ?)", (f"{sid}-a0", sid, i, at, json.dumps(p)))
    db.commit()
    db.close()


TWO = {"b1": s("builder", 10, 1_000_000, write=200_000, out=10_000, think=10_000, usd=1.5),  # `out` holds reasoning
       "b2": s("builder", 30, 5_000_000, write=400_000, out=30_000, think=10_000, usd=2.5)}


def line(lines, start):
    return next(x for x in lines if x.startswith(start))


class Cost(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_cost(self, sessions, *args):
        db = Path(self.tmp.name) / "opencode.db"
        db.unlink(missing_ok=True)
        build_db(db, sessions)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cost.main(["--db", str(db), *args], now=NOW / 1000) or 0
        return code, buf.getvalue().splitlines()

    def test_the_role_line(self):
        for extra, want in (
                ({}, ["2 sessions", "steps 20", "read 3.00M med 5.00M max", "150k/step", "write 0.30M out 0.03M", "$4.00"]),
                ({"b0": s("builder", 0, 2_000_000)}, ["3 sessions", "steps 10", "150k/step"]),  # 0 steps: out of per-step
                ({"x1": s("builder", 50, 9_000_000, folder="C:/w/someone-else")}, ["2 sessions", "150k/step"])):  # theirs
            code, out = self.run_cost({**TWO, **extra})
            self.assertTrue(code == 0 and out[0].startswith("since ") and "(3d)" in out[0], out)
            b = line(out, "builder")
            for w in want:
                self.assertIn(w, b, extra)

    def test_helper_lines_ran_and_refused(self):
        code, out = self.run_cost({**TWO, "b1": s("builder", 10, 1_000_000, parts=[helper_call()]),
                                   "h1": s("helper", 3, 100, parent="b1"),
                                   "b2": s("builder", 30, 5_000_000, parts=[helper_call(DENIED), lane_call()]),
                                   "r1": s("reviewer", 5, 500_000),
                                   "c1": s("coordinator", 5, 600_000, parts=[lane_call()])})
        h = line(out, "helper builder:")
        self.assertTrue("2 of 2 sessions called" in h and "1 ran" in h and "1 refused" in h, h)
        self.assertIn('"Subagent depth limit reached (1). Increase', h)
        self.assertLessEqual(len(h.split('"')[1]), 80)
        none = line(out, "no helper call:")
        self.assertTrue("reviewer" in none and "coordinator" in none and "builder" not in none, none)
        self.assertEqual([x.split()[0] for x in out[1:5]], ["builder", "coordinator", "reviewer", "helper"])  # most read

    def test_nothing_in_the_window(self):
        code, out = self.run_cost({"old": s("builder", 3, 100, age=24 * 5)})
        self.assertTrue(code == 0 and len(out) == 1 and out[0].startswith("no sessions since "), out)

    def test_no_database(self):
        with self.assertRaises(SystemExit) as e:
            cost.main(["--db", str(Path(self.tmp.name) / "none.db")], now=NOW / 1000)
        self.assertIn("no opencode database", str(e.exception.code))

    def test_role_lists_sessions_heaviest_first(self):
        many = {f"b{i}": s("builder", 10, (i + 1) * 1_000_000, title=f"lane {i}") for i in range(5)}
        many["old"] = s("builder", 10, 10_000_000, title="warm", born=24 * 10)  # started before the window, written in it
        code, out = self.run_cost({**many, "r1": s("reviewer", 5, 9_000_000)}, "--role", "builder", "--top", "3")
        self.assertTrue(code == 0 and out[0].startswith("since "), out)
        rows = out[1:]
        self.assertEqual([r.split("  ")[1].strip() for r in rows[:3]], ["warm", "lane 4", "lane 3"])
        self.assertTrue(rows[0].startswith("2025-11-21") and rows[1].startswith("2025-12-01"), rows)
        self.assertTrue("read 5.00M" in rows[1] and "500k/step" in rows[1] and "helper 0 ran 0 refused" in rows[1], rows)
        self.assertTrue(rows[-1] == "+3 sessions more (--top)" and not any("reviewer" in r for r in rows), rows)

    def test_fifteen_lines_at_most(self):
        """Every role called the helper, so its lines leave room for 2 roles: the rest is one `+n roles more` line."""
        roles = sorted(cost.role_data.AGENT_ROLES)
        sessions = {f"s{i}": s(r, 2, (i + 1) * 1000, parts=[helper_call()]) for i, r in enumerate(roles)}
        sessions["oth"] = s("general", 2, 10, title="misc", parts=[helper_call()])
        code, out = self.run_cost(sessions)
        self.assertTrue(code == 0 and len(out) <= cost.MAX_LINES, out)
        self.assertTrue(out[-1].startswith("+") and "roles more" in out[-1] and "other" in out[-1], out)
        shown = [x.split()[0] for x in out[1:] if not x.startswith(("+", "helper "))]
        self.assertEqual(len(shown) + int(out[-1].split()[0][1:]), len(roles) + 1)


if __name__ == "__main__":
    unittest.main()
