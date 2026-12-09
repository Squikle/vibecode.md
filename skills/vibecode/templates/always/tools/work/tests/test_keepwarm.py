"""keepwarm.py over a tiny opencode database built here with a fixed `--now`: each verdict rule is one case; the set's
create lines; the same database and clock give the same bytes.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import keepwarm  # noqa: E402
from test_role_telemetry import NAME, build_db  # noqa: E402

NOW = 1_796_000_000_000
MIN = 60_000
PARENT = "s-coord"
TOKENS = {"input": 1000, "output": 500, "reasoning": 0, "cache": {"read": 100_000, "write": 49_000}}  # ctx 150k


def turn(idle_min, provider="anthropic", done=True, tokens=True):
    t = {"created": NOW - idle_min * MIN - (30_000 if done else 0)}
    if done:
        t["completed"] = NOW - idle_min * MIN
    d = {"time": t, "model": {"id": "opus", "providerID": provider}, "content": "secret text"}
    if tokens:
        d["tokens"] = TOKENS
    return d


SESSIONS = {  # id: (archived, [assistant turns, oldest first], --need, --why)
    "s-warm": (False, [turn(90), turn(5)], "3", "gate 289"),
    "s-late": (False, [turn(20)], "3", 'merge "290"'),
    "s-cold": (False, [turn(61)], "3", "gate 289"),
    "s-unknown": (False, [turn(20)], None, "gate 289"),
    "s-idle": (False, [turn(20)], "3", None),
    "s-far": (False, [turn(20)], "12@0.5", "a spec's review"),
    "s-soon": (False, [turn(20)], "0.5", "gate 289"),
    "s-running": (False, [turn(30), turn(5, done=False, tokens=False)], "3", "review 289"),
    "s-local": (False, [turn(20, provider="local")], "3", "gate 289"),
    "s-noturn": (False, [], "3", "gate 289"),
    "s-archived": (True, [turn(20)], "3", "gate 289"),
}
WANT = {  # id: the verdict, then words its line holds; None: no line
    "s-warm": ["ping ", "idle 5", "ctx 150", "5 pings <= 19", f"ping by {keepwarm.hhmm(NOW + 50 * MIN)}"],
    "s-late": ["ping ", "idle 20", "6 pings <= 19, ping now", f"expires {keepwarm.hhmm(NOW + 225 * MIN)}"],
    "s-cold": ["cold ", "idle 61", "never ping"],
    "s-unknown": ["don't ping ", "idle 20", "resume time unknown"],
    "s-idle": ["don't ping ", "nothing queued"],
    "s-far": ["don't ping ", "18 pings > 9.5"],                    # 16 fires + 1 at the expiry + 1 now
    "s-soon": ["don't ping ", "warm at the resume"],
    "s-running": ["ping ", "idle 5", "ctx 150"],                   # its context from the turn before
    "s-local": ["don't ping ", "provider local"],
    "s-noturn": ["don't ping ", "idle -", "no turn"],
    "s-archived": None,
}


class KeepWarm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = Path(cls.tmp.name) / "opencode.db"
        build_db(path, {}, NOW)
        db = sqlite3.connect(path)
        db.execute("alter table session_v2 add column time_archived integer")
        cls.args = ["--db", str(path), "--now", str(NOW), "--children", PARENT]
        for sid, (archived, turns, need, why) in SESSIONS.items():
            db.execute("insert into session_v2 (id, parent_id, agent, title, time_archived)"
                       " values (?, ?, 'general', ?, ?)", (sid, PARENT, f"{sid} " + "x" * 40 + " tail end",
                                                          NOW if archived else None))
            db.execute("insert into session_message values (?, ?, 'user', 0, ?, ?)", (f"{sid}-u", sid, NOW, "{}"))
            for i, d in enumerate(turns, 1):
                db.execute("insert into session_message values (?, ?, 'assistant', ?, ?, ?)",
                           (f"{sid}-{i}", sid, i, d["time"]["created"], json.dumps(d)))
            cls.args += (["--need", f"{sid}={need}"] if need else []) + (["--why", f"{sid}={why}"] if why else [])
        db.commit()
        db.close()
        cls.first, cls.second = keepwarm.report(cls.args), keepwarm.report(cls.args)
        cls.lines = cls.first.splitlines()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_each_rule_gives_its_verdict_in_order_and_the_same_bytes(self):
        self.assertEqual(self.first, self.second)
        self.assertNotIn("secret", self.first)
        for sid, want in WANT.items():
            with self.subTest(sid):
                mine = [ln for ln in self.lines if f" {sid} " in ln and not ln.startswith(" ")]
                if want is None:
                    self.assertEqual([ln for ln in self.lines if sid in ln], [])
                    continue
                self.assertEqual(len(mine), 1, self.lines)
                self.assertTrue(mine[0].startswith(want[0]) and all(w in mine[0] for w in want[1:]), mine[0])
                self.assertNotIn("tail end", mine[0])                  # the title is cut at 40 characters
        verdicts = [ln[:10].strip() for ln in self.lines if ln[:10].strip() in keepwarm.ORDER]
        self.assertEqual(verdicts, sorted(verdicts, key=keepwarm.ORDER.index))
        self.assertEqual(self.lines[-1], "ping 3, cold 1, don't ping 6")

    def test_the_set_is_created_at_once(self):
        start = next(i for i, ln in enumerate(self.lines) if ln.startswith("set: "))
        self.assertTrue(self.lines[start].endswith(
            f"create these 3 at once (first fire {keepwarm.hhmm(NOW + 45 * MIN)}):"), self.lines[start])
        made = self.lines[start + 1:start + 4]
        self.assertEqual([ln.split()[5] for ln in made], ["s-running", "s-warm", "s-late"])  # by idle, then id
        exp = time.strftime("%Y-%m-%dT%H:%M", time.localtime((NOW + 225 * MIN) / 1000))
        self.assertEqual(made[2], f'  automation name "keep-warm s-late" to s-late every 45 minutes expires {exp}'
                                  ' prompt "Keep-warm ping (merge \\"290\\"): no action, no tool calls; reply ok only.'
                                  ' Mid-task: ignore this and carry on."')
        self.assertEqual(self.lines[start + 4], "send now: s-late")

    def test_another_provider_is_warmed_only_when_named(self):
        local = [ln for ln in keepwarm.report(self.args + ["--provider", "local"]).splitlines() if " s-local " in ln]
        self.assertTrue(local[0].startswith("ping "), local)

    def test_a_database_with_no_archive_column_lists_every_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "opencode.db"
            build_db(path, {}, NOW)
            db = sqlite3.connect(path)
            db.execute("insert into session_v2 (id, parent_id, agent, title) values ('s-old', ?, 'general', 'old')",
                       (PARENT,))
            db.commit()
            db.close()
            out = keepwarm.report(["--db", str(path), "--now", str(NOW), "--children", PARENT])
            self.assertIn(" s-old ", out)


HOME = f"/w/{NAME}"
ROLE_SESSIONS = {  # id: (agent, title, directory, archived, idle min of the last turn or None)
    "p-old": ("product", "PROD old pass", HOME, False, 90),
    "p-new": ("general", "PROD pass 3", f"/w/{NAME}-wt/main", False, 4),
    "p-quiet": ("product", "PROD no turn yet", HOME, False, None),
    "p-gone": ("product", "PROD archived", HOME, True, 2),
    "p-other": ("product", "PROD of another project", "/w/Other", False, 1),
    "a-one": ("general", "ARCH fit 319", HOME, False, 30),
}


class ByRole(unittest.TestCase):
    """`--role`: before a product lead's or an architect's spawn, the live sessions of that role in this project."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = Path(cls.tmp.name) / "opencode.db"
        build_db(path, {}, NOW)
        db = sqlite3.connect(path)
        db.execute("alter table session_v2 add column time_archived integer")
        for sid, (agent, title, folder, archived, idle) in ROLE_SESSIONS.items():
            db.execute("insert into session_v2 (id, parent_id, agent, title, directory, time_updated, time_archived)"
                       " values (?, null, ?, ?, ?, ?, ?)", (sid, agent, title, folder, NOW, NOW if archived else None))
            db.execute("insert into session_message values (?, ?, 'user', 0, ?, ?)", (f"{sid}-u", sid, NOW, "{}"))
            if idle is not None:
                d = turn(idle)
                db.execute("insert into session_message values (?, ?, 'assistant', 1, ?, ?)",
                           (f"{sid}-1", sid, d["time"]["created"], json.dumps(d)))
        db.commit()
        db.close()
        cls.args = ["--db", str(path), "--now", str(NOW)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_a_role_lists_its_live_sessions_newest_first(self):
        for role, want in [("product", ["p-new", "p-old", "p-quiet"]),  # no turn last; archived, other projects out
                           ("planner", ["p-new", "p-old", "p-quiet"]),  # the role's old name
                           ("architect", ["a-one"]),                    # by its title tag (`role_data.role_of`)
                           ("librarian", [])]:
            with self.subTest(role):
                out = keepwarm.report(self.args + ["--role", role]).splitlines()
                self.assertEqual([ln.split()[0] for ln in out] if want else out, want or ["none"])
                if role == "product":
                    self.assertTrue("idle 4" in out[0] and "ctx 150k" in out[0] and "PROD pass 3" in out[0], out)
                    self.assertTrue(out[2].endswith("idle -  ctx -"), out)

    def test_an_unknown_role_and_a_second_list_are_refused(self):
        for extra, said in [(["--role", "nobody"], "--role nobody: one of"),
                            (["--role", "product", "--children", PARENT], "--role lists alone")]:
            with self.subTest(said), contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit):
                    keepwarm.report(self.args + extra)
                self.assertIn(said, err.getvalue())


if __name__ == "__main__":
    unittest.main()
