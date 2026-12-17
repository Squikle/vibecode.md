"""`tools/work/digest.py` (`/digest`) over a tiny opencode database, a git repository with one branch merge and a
`.work/` built here, in two fixed windows: one row per section, the windows (`--since`/`--vs`, dates) and the shape.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK))
import digest  # noqa: E402

dd = digest.dd
T0 = dd.stamp("2026-12-01 00:00")
HOUR = 3_600_000
T1, T2 = T0 + 24 * HOUR, T0 + 48 * HOUR
WINS = [("before", T0, T1), ("after", T1, T2)]
MODEL = {"providerID": "anthropic", "id": "claude-opus-5-5"}
S, MIN = 1000, 60_000
ROLES = {"s1": {"role": "builder"}, "s2": {"role": "builder"}, "s3": {"role": "builder"}, "s4": {"role": "reviewer"},
         "s5": {"role": "coordinator"}}


def shell(cmd, exit_=0, out="", status="completed"):
    return {"tool": "shell", "state": {"status": status, "input": {"command": cmd}, "metadata": {"exit": exit_},
                                       "output": out}}


PARTS = [  # (session, at, tool part)
    ("s1", T0 + 2 * HOUR, shell("rg nothing", 1)),                                  # a search's 1: no failure
    ("s1", T0 + 125 * 60_000, shell("git grep x -A 1", 128, "fatal: unable to resolve revision: -A")),  # a nav miss
    ("s2", T1 + HOUR // 2, {"tool": "read", "state": {"status": "completed", "input": {}}}),  # the child, last seen
    ("s1", T1 + HOUR, shell("python3 -I tools/ci/gate.py run x"), 4 * 60_000),          # a 4 min foreground call
    ("s1", T1 + 90 * 60_000, shell("cat a.md", 1, "cat: a.md: No such file or directory")),
    ("s1", T1 + 91 * 60_000, {"tool": "read", "state": {"status": "completed", "input": {"path": "a"}}}),
    ("s1", T1 + 92 * 60_000, {"tool": "read", "state": {"status": "completed", "input": {"path": "a", "offset": 9}}}),
    ("s1", T1 + 2 * HOUR, {"tool": "subagent", "state": {"status": "completed",
                                                         "input": {"agent": "helper", "sessionID": "s2"}}}),
    ("s1", T1 + 121 * 60_000, {"tool": "subagent", "state": {"status": "error", "input": {"agent": "general"},
                                                             "error": "denied by rule"}}),
]
REQUESTS = [(T0 + HOUR, "assistant", 2.0, 1000, 9000), (T1 + HOUR, "assistant", 3.0, 5000, 15000),
            (T1 + 3 * HOUR, "compaction", 1.0, 0, 0)]

ROWS = [  # (section, row, a cell per window)
    ("spend", "$/day", [2, 4]),
    ("spend", "context/step (k)", [10, 20]),
    ("spend", "compactions/day", [0.0, 1.0]),
    ("output", "merges/day (n)", ["0.0 (0)", "1.0 (1)"]),
    ("output", "$/merge", ["-", 4]),
    ("output", "median code lines/merge", ["-", 3]),
    ("output", "merges pushed", ["no origin/main"] * 2),
    ("tools", "project-tool % of shell", ["0%", "50%"]),
    ("tools", "whole-file reads % of reads", ["-", "50%"]),
    ("tools", "failed calls/day", [1.0, 2.0]),
    ("tools", "nav misses/day (grep fatal, scanner quote, test exit 4)", [1.0, 0.0]),
    ("tools", "failed: path not found/day", [0.0, 1.0]),
    ("spawns", "role agent vs `general`", ["0 / 0", "1 / 1"]),
    ("spawns", "cold resumes/day (> 60 min)", [0.0, 1.0]),
    ("gates", "runs/merge", ["0 / 0", 3.0]),                     # aaaa1111 flat and in its folder: once
    ("gates", "GREEN / NEW-RED / KNOWN-RED", ["- / - / -", "67% / 33% / 0%"]),
    ("gates", "median gate min", ["-", 15]),
    ("gates", "flake list (known-reds `flake`)", [1, 1]),
    ("gates", "flakiest tests (new flaky)", ["-", "test_x.py::a x1"]),
    ("reviews", "CHANGES share (of reviews with a verdict)", ["-", "33%"]),
    ("reviews", "findings per batch", ["-", 1.5]),
    ("builders", "batches built (agy / opencode)", ["0 / 0", "1 / 1"]),  # b2 has a builder.json, b1 none
    ("builders", "review rounds to approval, median (agy / opencode)", ["- / -", "1 / 2"]),
    ("builders", "gate reds per batch (agy / opencode)", ["- / -", "1.0 / -"]),  # an opencode lane writes no gate log
    ("builders", "findings blocker-major-minor-nit (agy)", ["0-0-0-0", "0-1-0-0"]),
    ("builders", "findings blocker-major-minor-nit (opencode)", ["0-0-0-0", "0-1-0-1"]),
    ("mistakes", "mistake lines added/day", [0.0, 3.0]),
    ("mistakes", "by file", ["-", "coordinator 2, lane 1"]),
    ("spend", "$ by role (top 3)", ["builder 100%"] * 2),
    ("output", "lines merged/day (code + tests)", [0.0, 4.0]),            # 3 added + 1 deleted; `docs/` left out
    ("output", "$ / 100 lines", ["-", 100.0]),
    ("per agent-hour", "merges / agent-hour", ["-", 20.0]),               # 3 steps 60 s apart: 180 s; 28-30 min gaps wait
    ("per agent-hour", "$ / agent-hour", ["-", 80.0]),
    ("per agent-hour", "merges / agent-hour, machine waits <= 10 min as work", ["-", 8.57]),  # + the 4 min call
    ("per agent-hour", "merges / agent-hour at WAIT_S 30 / 90 / 300 / 600 s", ["- / - / 0.0 / 0.0", "- / 20.0 / 8.57 / 8.57"]),
    ("reviews", "top tags (blocker + major)", ["-", "no-test 1"]),
    ("throughput", "idle min: all / after a gate call (lanes, batches)", ["0 / 0 (1, 0)", "58 / 30 (1, 1)"]),  # 30 after `gate.py`
    ("throughput", "first commit -> merge, median h (n)", ["- (0)", "1.0 (1)"]),
]


def build_db(path, folder):
    db = sqlite3.connect(path)
    db.executescript("create table session_v2 (id text, parent_id text, agent text, title text, directory text,"
                     " time_created integer, time_updated integer, model text, cost real);"
                     "create table session_message (id text, session_id text, type text, seq integer,"
                     " time_created integer, data text);"
                     "create table session_part (message_id text, session_id text, ordinal integer, type text,"
                     " time_created integer, data text, time_updated integer);")
    db.execute("insert into session_v2 values ('s1', null, 'builder', 'lane b1', ?, ?, ?, ?, 6)",
               (folder, T0, T2 - HOUR, json.dumps(MODEL)))
    for n, (at, kind, usd, inp, read) in enumerate(REQUESTS):
        data = {"model": MODEL, "cost": usd, "tokens": {"input": inp, "output": 10, "cache": {"read": read, "write": 0}}}
        db.execute("insert into session_message values (?, 's1', ?, ?, ?, ?)", (f"m{n}", kind, n, at, json.dumps(data)))
    for n, (sid, at, part, *run) in enumerate(PARTS):
        db.execute("insert into session_part values (?, ?, ?, 'tool', ?, ?, ?)",
                   (f"p{n}", sid, n, at, json.dumps(part), at + sum(run)))
    db.commit()
    db.close()


def build_repo(repo):
    def git(*a, at=T0 + HOUR):
        env = {**os.environ, "GIT_AUTHOR_DATE": f"@{at // 1000}", "GIT_COMMITTER_DATE": f"@{at // 1000}"}
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                       capture_output=True, env=env)
    put(repo / "tools" / "ci" / "known-reds.json", '{"reds": [{"kind": "flake"}, {"kind": "red"}]}')
    put(repo / "tools" / "b.py", "x = 1\ny = 2\n")
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-q", "-m", "start")
    git("checkout", "-q", "-b", "b1")
    put(repo / "tools" / "a.py", "a = 1\nb = 2\nc = 3\n")
    put(repo / "tools" / "b.py", "x = 1\n")  # one line deleted
    put(repo / "docs" / "notes.md", "not code\n")
    put(repo / "docs" / "workflow" / "coordinator-mistakes.md", "- one\n- two\n")
    put(repo / "docs" / "workflow" / "lane-mistakes.md", "- three\n")
    git("add", "-A")
    git("commit", "-q", "-m", "work", at=T1 + HOUR)
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "Merge branch 'b1'", "b1", at=T1 + 2 * HOUR)


def put(path, text, at=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if at:
        os.utime(path, (at / 1000, at / 1000))


def build_work(work):
    result = {"sha": "aaaa1111f", "verdict": "GREEN", "at": (T1 + 3 * HOUR) // 1000, "seconds": 600,
              "parts": [{"name": "unit", "seconds": 60, "new_flaky": ["t/test_x.py::a"]}]}
    put(work / "ci" / "aaaa1111" / "result.json", json.dumps(result))  # placed by its `at`, not its mtime
    put(work / "ci" / "aaaa1111.json", json.dumps(result))  # the flat twin of the same run: counted once
    put(work / "ci" / "cccc3333.json", json.dumps({"sha": "cccc3333f", "verdict": "GREEN", "at": (T1 + 5 * HOUR) // 1000,
                                                   "seconds": 900}))
    put(work / "ci" / "nightly.json", json.dumps({"tick": "not due", "at": (T1 + 5 * HOUR) // 1000}))  # no sha: no run
    put(work / "ci" / "bbbb2222.only" / "result.json",
        json.dumps({"verdict": "NEW-RED", "at": (T1 + 4 * HOUR) // 1000, "seconds": 1200, "parts": []}))
    put(work / "b1" / "review.md", "CHANGES NEEDED b1, not READY TO MERGE\n\n## Findings\n\n1. **major** x\n2. **nit** y\n", T1 + 4 * HOUR)
    put(work / "b1" / "review-2.md", "GREEN b1\n", T1 + 5 * HOUR)
    put(work / "b2" / "builder.json", '{"provider": "agy", "model": "gemini-4-carbon-high"}')  # ext_lane.py's tag
    put(work / "b2" / "gate-1.log", "GATE cccc3333 NEW-RED\n")
    put(work / "b2" / "gate-2.log", "GATE dddd4444 GREEN\n")
    put(work / "b2" / "review.md", "READY TO MERGE b2\n\n1. **major [no-test]** z\n", T1 + 5 * HOUR)


class Digest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, root, True)
        build_db(root / "opencode.db", str(WORK.parents[1]))  # this project's folder: `role_data.project_of`
        (root / "repo").mkdir()
        build_repo(root / "repo")
        build_work(root / "work")
        db = digest.role_data.connect(root / "opencode.db")
        cls.data = digest.collect(db, root / "repo", root / "work", WINS)
        db.close()

    def test_each_section_counts_its_row_per_window(self):
        for section, label, want in ROWS:
            with self.subTest(f"{section}: {label}"):
                self.assertEqual(dict(self.data[section]["rows"]).get(label), want)
                self.assertTrue(self.data[section]["caveat"])

    def test_the_digest_is_a_table_per_section_each_with_its_caveat(self):
        text = digest.render(self.data, "demo")
        self.assertEqual(text.count("## "), len(digest.SECTIONS))
        self.assertEqual(text.count("\ncaveat: "), len(digest.SECTIONS))
        self.assertIn("| | before | after |", text)
        self.assertLessEqual(sum(line.startswith("|") for line in text.splitlines()), 81)  # the per agent-hour section adds 13
        self.assertIn("|\n\ncaveat: ", text)
        self.assertNotIn("caveat:", text.split("\n## Spend")[0])

    def test_windows_are_a_span_against_the_one_before_or_the_dates_given(self):
        for since, vs, given, want in [
            ("24h", "3d", "", [("3d before", T2 - 96 * HOUR, T2 - 24 * HOUR), ("last 24h", T2 - 24 * HOUR, T2)]),
            ("90m", "1d", "", [("1d before", T2 - 90 * 60_000 - 24 * HOUR, T2 - 90 * 60_000),
                               ("last 90m", T2 - 90 * 60_000, T2)]),
            ("", "", "2026-12-01,2026-12-02T00:00", [("2026-12-01", T0, T1), ("2026-12-02T00:00", T1, T2)]),
            (None, "2d", "", [("2d before", T2 - 72 * HOUR, T2 - 24 * HOUR), ("last 24h", T2 - 24 * HOUR, T2)]),
        ]:
            with self.subTest(since=since, vs=vs, given=given):
                self.assertEqual(digest.windows(since, vs, given, T2, None), want)

    def test_a_bad_span_or_windows_out_of_order_stop_with_a_message(self):
        for since, given in [("24", ""), ("24h", "2026-12-02,2026-12-01")]:
            with self.subTest(since=since, given=given), self.assertRaisesRegex(SystemExit, "digest: "):
                digest.windows(since, "3d", given, T2, None)

    def test_the_default_windows_are_the_last_busy_days_and_none_stops(self):
        day3 = T2 + 24 * HOUR
        stamps = [T0 + HOUR, T0 + 2 * HOUR, T1 + HOUR, T2 + HOUR, T2 + 2 * HOUR, T2 + 3 * HOUR]
        for least, count, want in [(2, 4, [("2026-12-01", T0, T1), ("2026-12-03 (so far)", T2, day3)]),
                                   (2, 1, [("2026-12-03 (so far)", T2, day3)]), (3, 4, [("2026-12-03 (so far)", T2, day3)])]:
            with self.subTest(least=least, count=count):
                self.assertEqual(digest.windows(None, None, "", T2 + 4 * HOUR, None, stamps, least, count), want)
        with self.assertRaises(SystemExit):
            digest.windows(None, None, "", T2 + 4 * HOUR, None, stamps, 4, 4)
        self.assertEqual(digest.windows("12h", None, "", T2, None, stamps)[0][0], "3d before")  # one span: the other's default

    def test_agent_hours_count_steps_and_short_gaps_never_a_wait_on_a_child(self):
        ss = {"p": {"role": "coordinator"}, "c": {"role": "helper"}}
        parts = [("p", T0, T0 + 60_000), ("c", T0 + 60_000, T0 + 30 * 60_000),   # the child's one long call: a wait
                 ("c", T0 + 31 * 60_000, T0 + 32 * 60_000), ("p", T0 + 32 * 60_000 + 30_000, T0 + 33 * 60_000),
                 ("x", T0 + 33 * 60_000, T0 + 34 * 60_000)]                        # a session not counted
        for wait_s, call_s, want in [(90, None, {"coordinator": 1.5, "helper": 2}),   # the child's 1 min gap + 1 min step
                                     (90, 3600, {"coordinator": 1.5, "helper": 29 + 2}),
                                     (3600, None, {"coordinator": 33, "helper": 31})]:  # 31.5 min under WAIT_S: counted
            with self.subTest(wait_s=wait_s, call_s=call_s):
                got = digest.ddays.agent_hours(parts, ss, WINS, wait_s, call_s)[0]
                self.assertEqual({k: round(v * 60, 2) for k, v in got.items()}, want)

    def test_agent_hours_merge_overlapping_parts_and_split_one_at_a_window_s_edge(self):
        edge = [("a", T1 - HOUR, T1 + HOUR), ("b", T1 + HOUR, T1 + 2 * HOUR)]
        for name, parts, want in [
            ("overlap", [("s2", T1, T1 + 80 * S), ("s2", T1 + 10 * S, T1 + 20 * S), ("s2", T1 + 60 * S, T1 + 150 * S)],
             [{"builder": 2.5}, {}]),
            ("edge", [("s2", T1 + HOUR - 30 * S, T1 + HOUR + MIN)], [{"builder": 0.5}, {"builder": 1}]),
        ]:
            with self.subTest(name):
                hours = digest.ddays.agent_hours(parts, ROLES, edge)
                self.assertEqual([{k: round(v * 60, 2) for k, v in h.items() if v} for h in hours], want)

    def test_the_same_output_by_1_agent_or_3_at_once_is_equal_per_agent_hour(self):
        """3 merges in 3 h by 1 agent, and in 1 h by 3 at once: agent-hours/day 24 against 72, per agent-hour the
        same."""
        wins = [("1 agent, 3 h", T0, T0 + 3 * HOUR), ("3 at once, 1 h", T1, T1 + HOUR)]
        steps = sorted([("s1", T0 + k * 20 * S, T0 + (k + 1) * 20 * S) for k in range(540)]  # 20 s parts end to end
                       + [(s, T1 + k * 20 * S, T1 + (k + 1) * 20 * S) for s in ("s2", "s3", "s4") for k in range(180)]
                       + [("s5", T1, T1), ("s5", T1 + 15 * MIN, T1 + 15 * MIN)], key=lambda p: p[1])  # a 15 min wait
        made = {"merges": [3, 3], "lines": [300, 300], "usd": [60.0, 60.0]}
        hours = digest.ddays.agent_hours(steps, ROLES, wins)
        machine = digest.ddays.agent_hours(steps, ROLES, wins, call_s=600)
        sens = {s: digest.ddays.agent_hours(steps, ROLES, wins, wait_s=s) for s in (30, 90, 300, 600)}
        rows = dict(digest.ddays.per_agent_hour(wins, hours, made, machine, sens)["rows"])
        for label, want in [
            ("agent-hours/day", [24.0, 72.0]),
            ("concurrency (agent-h / wall h)", [1.0, 3.0]),
            ("merges / agent-hour", [1.0, 1.0]),
            ("lines merged / agent-hour (code + tests)", [100.0, 100.0]),
            ("$ / agent-hour", [20.0, 20.0]),
            ("agent-hours by role (top 3)", ["builder 3.0", "builder 2.0, reviewer 1.0"]),
            ("merges / agent-hour, machine waits <= 10 min as work", [1.0, 1.0]),
            ("merges / agent-hour at WAIT_S 30 / 90 / 300 / 600 s", ["1.0 / 1.0 / 1.0 / 1.0"] * 2),
        ]:
            with self.subTest(label):
                self.assertEqual(rows[label], want)


if __name__ == "__main__":
    unittest.main()
