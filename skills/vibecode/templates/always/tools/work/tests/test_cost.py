"""cost.py over a tiny opencode database built here with a fixed clock: the line per role (sessions, steps, cached
read per session and per step, $ split), the window's part of a session born before it, compactions, `--verify`,
`--session` (jobs, `--tree`), the `helper` lines (ran, refused), the 15-line cap and `--role`.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import importlib.util
import io
import json
import re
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
HOME = f"/w/{cost.role_data.main_work(HERE.parents[1]).parent.name}"  # this project's folder (roles.json `projects`)
DENIED = 'Subagent depth limit reached (1). Increase "experimental.subagent_depth" to allow nested subagents.'
MODEL = "claude-opus-5-5"
RATE = cost.role_data.load_prices()["models"][MODEL][0]  # $ per 1M tokens
SPLIT = re.compile(r"\$([\d.]+)  read \$([\d.]+) write \$([\d.]+) out \$([\d.]+)  \$([\d.]+)/step")
COMPACT = (300_000, 2_000_000, 50_000)  # a compaction's output, read, write: output-heavy, like the real ones


def helper_call(error=None):
    state = {"status": "error", "error": {"type": "tool.execution", "message": error}} if error else {"status": "completed"}
    return {"type": "tool", "name": "subagent", "state": {**state, "input": {"agent": "helper", "prompt": "x"}}}


def lane_call():  # the coordinator spawning a builder is no `helper` call
    return {"type": "tool", "name": "subagent", "state": {"status": "completed", "input": {"agent": "builder"}}}


def s(agent, steps, read, parent=None, title="", folder=HOME, parts=(), age=1, born=None, write=0, out=0, usd=0.0,
      think=0, early=0, jobs=None, model=MODEL, compact=None, extra=None, ghost=None):
    """`age`: hours since the session was last written; `born`: since it started (default `age`); `early`: its first
    steps, at its birth; `jobs`: (user text, steps) in order; `usd` 0: each request at list prices, else its cost;
    `compact`: (output, read, write, $) of one compaction after the steps, in the session's totals too; `extra`: a
    message type the meter does not read, with the compaction's tokens (`--verify` must flag it); `ghost`: (output,
    read, write, $) in the session's totals only, a request with no message row."""
    return {"agent": agent, "steps": steps, "read": read, "parent": parent, "title": title, "folder": folder,
            "parts": list(parts), "age": age, "born": born or age, "write": write, "out": out, "usd": usd, "think": think,
            "early": early, "jobs": jobs or [("go", steps)], "model": model, "compact": compact, "extra": extra,
            "ghost": ghost}


def messages(sid, x, at, born):
    """The session's messages: a user message per job, then its steps, each step a share of the session's tokens and $
    (the last takes the rest); the first `early` steps at `born`; then the compaction, if any."""
    n, step, seq = x["steps"], 0, 0
    model = {"providerID": "anthropic", "id": x["model"]}
    for text, k in x["jobs"]:
        yield f"{sid}-u{seq}", "user", seq, born if step < x["early"] else at, {"text": text}
        seq += 1
        for _ in range(k):
            share = {key: x[key] // n + (x[key] % n if step == n - 1 else 0) for key in ("read", "write", "out", "think")}
            yield f"{sid}-a{step}", "assistant", seq, born if step < x["early"] else at, {
                "model": model, "cost": x["usd"] / n, "tokens": {"input": 0, "output": share["out"],
                "reasoning": share["think"], "cache": {"read": share["read"], "write": share["write"]}}}
            step, seq = step + 1, seq + 1
    if x["compact"]:
        o, r, w, usd = x["compact"]
        yield f"{sid}-c", x["extra"] or "compaction", seq, at, {
            "model": model, "cost": usd, "summary": True,
            "tokens": {"input": 0, "output": o, "reasoning": 0, "cache": {"read": r, "write": w}}}


def totals(x):
    """The `session_v2` columns' cost and tokens: the steps', the compaction's and the ghost's."""
    (o, r, w, usd), (go, gr, gw, gusd) = x["compact"] or (0, 0, 0, 0.0), x["ghost"] or (0, 0, 0, 0.0)
    return x["usd"] + usd + gusd, x["out"] + o + go, x["think"], x["read"] + r + gr, x["write"] + w + gw


def build_db(path, sessions):
    db = sqlite3.connect(path)
    db.executescript("create table session_v2 (id text, parent_id text, agent text, title text, directory text,"
                     " time_created integer, time_updated integer, model text, cost real, tokens_output integer,"
                     " tokens_reasoning integer, tokens_cache_read integer, tokens_cache_write integer);"
                     "create table session_message (id text, session_id text, type text, seq integer,"
                     " time_created integer, data text);"
                     "create table session_part (message_id text, session_id text, ordinal integer, type text,"
                     " time_created integer, data text);")
    for sid, x in sessions.items():
        at, born = NOW - x["age"] * HOUR, NOW - x["born"] * HOUR
        db.execute("insert into session_v2 values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (sid, x["parent"], x["agent"], x["title"], x["folder"], born, at,
                    json.dumps({"providerID": "anthropic", "id": x["model"]}), *totals(x)))
        for mid, kind, seq, t, data in messages(sid, x, at, born):
            db.execute("insert into session_message values (?, ?, ?, ?, ?, ?)", (mid, sid, kind, seq, t, json.dumps(data)))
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
        self.db = Path(self.tmp.name) / "opencode.db"

    def run_cost(self, sessions, *args):
        self.db.unlink(missing_ok=True)
        build_db(self.db, sessions)
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            try:
                code = cost.main(["--db", str(self.db), *args], now=NOW / 1000) or 0
            except SystemExit as e:
                code = e.code
        return code, (buf.getvalue() + err.getvalue()).splitlines()

    def test_the_role_line(self):
        for extra, want in (
                ({}, ["2 sessions", "steps 20", "read 3.00M med 5.00M max", "150k/step", "write 0.30M out 0.03M", "$4.00"]),
                ({"b0": s("builder", 0, 2_000_000)}, ["3 sessions", "steps 10", "150k/step"]),  # 0 steps: out of per-step
                ({"x1": s("builder", 50, 9_000_000, folder="/w/someone-else")}, ["2 sessions", "150k/step"])):  # theirs
            with self.subTest(extra=list(extra)):
                code, out = self.run_cost({**TWO, **extra})
                self.assertTrue(code == 0 and out[0].startswith("since ") and "(3d)" in out[0], out)
                b = line(out, "builder")
                for w in want:
                    self.assertIn(w, b)

    def test_a_session_born_before_the_window_counts_only_its_part(self):
        for usd in (0.0, 50.0):  # each request at list prices; at the database's cost
            with self.subTest(usd=usd):
                code, out = self.run_cost({"c1": s("coordinator", 100, 10_000_000, write=1_000_000, out=100_000,
                                                   born=24 * 10, early=90, usd=usd),
                                           "u1": s("builder", 2, 1000, model="no-such-model")})
                c = line(out, "coordinator")
                want = usd / 10 or (1_000_000 * RATE["read"] + 100_000 * RATE["write"] + 10_000 * RATE["output"]) / 1e6
                self.assertTrue("steps 10" in c and "read 1.00M" in c, c)
                total, read, write, out_usd, step = map(float, SPLIT.search(c).groups())
                self.assertTrue(total == round(want, 2) and step == round(want / 10, 3), c)
                self.assertLess(abs(read + write + out_usd - want), 0.015, c)
                self.assertTrue(SPLIT.search(out[0]) and "2 unpriced" in out[0], out[0])  # all roles' split, skipped
                self.assertIn("$0.00", line(out, "builder"))

    def test_a_session_born_in_the_window_costs_its_lifetime(self):
        """Window $ == lifetime $ (`session_v2`'s totals, the other path); a compaction counts in $ and tokens, not
        steps."""
        for usd in (0.0, 50.0):
            with self.subTest(usd=usd):
                x = {"c1": s("coordinator", 10, 1_000_000, write=100_000, out=10_000, usd=usd,
                             compact=(*COMPACT, usd / 5))}
                code, out = self.run_cost(x)
                since = NOW - 72 * HOUR
                with contextlib.closing(cost.role_data.connect(str(self.db))) as db:
                    life = cost.role_data.sessions(db, since)["c1"]["usd"]
                    window = cost.role_data.window_spend(db, since, {"c1"})["c1"]
                    jobs = cost.job_lines(db, "c1", since, "since", 5)  # the job holds the compaction's $ too
                self.assertTrue(life > 0 and abs(window["usd"] - life) < 1e-6, (window, life))
                self.assertEqual((window["steps"], window["compactions"], window["tok"][1]), (10, 1, 310_000))
                self.assertTrue("1 compactions" in out[0] and f"${life:.2f}" in out[0], out)
                self.assertIn("steps 10", line(out, "coordinator"))
                self.assertTrue("steps 10" in jobs[1] and f"${life:.2f}" in jobs[1], jobs)

    def test_verify_recounts_apart_from_the_meter(self):
        """Each check fails alone (b1 is born before the window, so it counts in (a) only)."""
        for c1, b1, gaps in (
                ({}, {}, [True, True]),
                ({}, {"compact": (*COMPACT, 0.0), "extra": "summary"}, [False, True]),  # a type the meter skips
                ({"ghost": (*COMPACT, 0.0)}, {}, [True, False])):  # a request with no message row, born inside
            with self.subTest(gaps=gaps):
                code, out = self.run_cost({"c1": s("coordinator", 10, 1_000_000, out=10_000, compact=(*COMPACT, 0.0),
                                                   **c1),
                                           "b1": s("builder", 4, 500_000, usd=2.0, born=24 * 10, early=2, **b1)},
                                          "--verify")
                self.assertTrue(code == (not all(gaps)) and out[0].startswith("verify since ")
                                and "2 sessions" in out[0], out)
                self.assertEqual([g == "0.00" for g in re.findall(r"gap (\S+) %", out[0])], gaps, out)
                self.assertIn("born inside: 1 sessions", out[0])

    def test_session_lists_its_jobs_dearest_first(self):
        jobs = [("old job", 5), ("small fix " + "x" * 80, 2), ("big refactor", 8)]  # the old job ran before the window
        for top, want in ((3, ["big refactor", "small fix " + "x" * 50]), (1, ["big refactor"])):
            with self.subTest(top=top):
                code, out = self.run_cost({"c1": s("coordinator", 15, 0, out=15_000, usd=15.0, jobs=jobs, born=24 * 10,
                                                   early=5)}, "--session", "c1", "--top", str(top))
                self.assertTrue(code == 0 and "c1" in out[0] and "2 jobs" in out[0], out)
                rows = [r for r in out[1:] if not r.startswith("+")]
                self.assertEqual([r.split("  ")[-1] for r in rows], want)
                self.assertTrue("steps 8" in rows[0] and "$8.00" in rows[0] and "out 8k" in rows[0], rows)
                self.assertEqual(out[-1] == "+1 jobs more (--top)", top == 1)

    def test_tree_adds_the_spawned_sessions_to_their_job(self):
        jobs = [("small fix", 2), ("big refactor", 8)]
        for tree, want in ((False, ["$8.00", "own requests; children apart"]),
                           (True, ["$12.00", "children 2 $4.00", "with 2 child sessions"])):
            with self.subTest(tree=tree):
                code, out = self.run_cost({"c1": s("coordinator", 10, 0, usd=10.0, jobs=jobs),
                                           "l1": s("builder", 4, 0, usd=3.0, parent="c1", age=0.5),  # in big refactor
                                           "h1": s("helper", 1, 0, usd=1.0, parent="l1", age=0.2)},
                                          "--session", "c1", *["--tree"] * tree)
                rows = "\n".join(out[:2])
                self.assertTrue(code == 0 and "big refactor" in out[1], out)
                for w in want:
                    self.assertIn(w, rows)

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

    def test_no_price_file(self):  # never priced as $0: refused, naming the file to restore
        with self.assertRaises(SystemExit) as e:
            cost.role_data.load_prices(Path(self.tmp.name) / "model-prices.json")
        self.assertIn("no price file", str(e.exception.code))
        self.assertIn("tools/work/model-prices.json", str(e.exception.code))

    def test_role_lists_sessions_heaviest_first(self):
        many = {f"b{i}": s("builder", 10, (i + 1) * 1_000_000, title=f"lane {i}") for i in range(5)}
        many["old"] = s("builder", 10, 10_000_000, title="warm", born=24 * 10)  # started before the window, written in it
        code, out = self.run_cost({**many, "r1": s("reviewer", 5, 9_000_000)}, "--role", "builder", "--top", "3")
        self.assertTrue(code == 0 and out[0].startswith("since "), out)
        rows = out[1:]
        self.assertEqual([r.split("  ")[1].strip() for r in rows[:3]], ["warm", "lane 4", "lane 3"])
        self.assertTrue(rows[0].startswith("2025-11-21") and rows[1].startswith("2025-12-01"), rows)
        self.assertTrue("read 5.00M" in rows[1] and "500k/step" in rows[1] and "helper 0 ran 0 refused" in rows[1], rows)
        self.assertTrue(SPLIT.search(rows[1]), rows[1])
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
