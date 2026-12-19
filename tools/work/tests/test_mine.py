"""mine.py, the routine miner, on a tiny opencode database (cluster, rank, known-diff, metrics, the nag order, stale
verbs), and its twin `alive.mjs` (the alive-alarm plugin's lines). `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import kit_tree

WORK = kit_tree.WORK
sys.path.insert(0, str(WORK))
import mine  # noqa: E402

NOW = float(int(time.time()))
SHA = "5ad291380"
P = "demo"   # the project's folder name


def call(tool, inp, text="ok"):
    return json.dumps({"name": tool, "state": {"input": inp, "content": [{"type": "text", "text": text}]}})


SESSIONS = [  # id, title, parent: role by title, else coordinator (no parent) or builder
    ("ses_coord000001", "coordinator 12-03", None),
    ("ses_lane0000001", "build feat-a", "ses_coord000001"),
    ("ses_lane0000002", "build feat-b", "ses_coord000001"),
    ("ses_lane0000003", "build feat-c", "ses_coord000001"),
    ("ses_review00001", "review feat-a", "ses_coord000001"),
]
LANES = SESSIONS[1:4]


def parts():
    rows = []
    for k, (sid, _, _) in enumerate(LANES):   # each lane reads the brief, in its own worktree, and greps once
        rows.append((sid, call("read", {"path": f"C:\\src\\{P}-wt\\wt{k}\\tools\\work\\lane-brief.md"}, "x" * 900)))
        rows.append((sid, call("shell", {"command": f"cd /home/u/src/{P}-wt/wt{k}; git grep -n foo{k} -- web"})))
        rows.append((sid, call("read", {"path": f"/Users/u/code/{P}/.work/feat-{k}/report.md"})))
        rows.append((sid, call("shell", {"command": "python3 -I tools/ci/gate.py status " + SHA[:8 - k]}, "y" * 4000)))
    for k in range(4):                         # the coordinator: a hand routine, spawns, a flow verb
        rows.append(("ses_coord000001", call("shell", {"command": f"cat C:\\src\\{P}\\.work\\e2e.lock; "
                                                                  f"git log --oneline -{k + 1}"})))
        rows.append(("ses_coord000001", call("subagent", {
            "agent": "reviewer", "prompt": f"You are a reviewer. Read tools/work/reviewer-brief.md. Batch {k}."})))
    rows.append(("ses_coord000001", call("subagent", {"agent": "reviewer", "sessionID": "ses_x", "prompt": "go on"})))
    rows.append(("ses_coord000001", call("shell", {"command": 'python3 -I tools/work/flow.py note "x"'})))
    rows.append(("ses_review00001", call("shell", {"command": "ls"})))
    return rows


SPAWN = "spawn: reviewer | tools/work/reviewer-brief.md"


class Miner(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "opencode.db"
        con = sqlite3.connect(self.db)
        con.execute("create table session_v2 (id text, title text, directory text, parent_id text)")
        con.execute("create table session_part (session_id text, type text, data text, time_created int)")
        con.executemany("insert into session_v2 values (?, ?, ?, ?)",
                        [(sid, title, f"/home/u/src/{P}-wt/main", parent) for sid, title, parent in SESSIONS])
        con.execute("insert into session_v2 values ('ses_other', 'x', '/home/u/other', null)")
        t = (NOW - 3600) * 1000
        con.executemany("insert into session_part values (?, 'tool', ?, ?)", [(s, d, t) for s, d in parts()])
        con.execute("insert into session_part values ('ses_lane0000001', 'tool', ?, ?)",       # out of the window
                    (call("shell", {"command": "git grep old"}), (NOW - 9 * 86400) * 1000))
        con.commit()
        con.close()
        self.work = self.tmp / ".work"

    def mine(self, **kw):
        return mine.mine(self.db, 7, project=P, now=NOW, **kw)

    def run_(self, **kw):
        return mine.run(self.db, self.work, project=P, now=NOW, **kw)

    def test_a_call_keys_by_its_normalized_shape(self):
        for tool, inp, key in (
                ("shell", {"command": f"cd C:\\src\\{P}-wt\\flowv1; python -I tools/ci/gate.py status 5ad29138"},
                 "sh: tools/ci/gate.py status"),
                ("shell", {"command": f"git -C /home/u/src/{P}-wt/x log --oneline -3 5ad291380"}, "sh: git log"),
                ("shell", {"command": f"tail -4 ~/code/{P}/.work/flow-v1/progress.md"}, "sh: tail -<n> + .work/<batch>/progress.md"),
                ("shell", {"command": "Get-Content docs/QUESTIONS.md | Select-String ses_dc9377a8bffeRoWmb3"},
                 "sh: Get-Content + Select-String + docs/QUESTIONS.md"),
                ("shell", {"command": "ls"}, "sh: ls"),
                ("read", {"path": f"C:\\src\\{P}-wt\\alivealarm\\docs\\HANDOVER.md"}, "read: docs/HANDOVER.md"),
                ("read", {"path": f"/Users/u/code/{P}/docs/HANDOVER.md"}, "read: docs/HANDOVER.md"),
                ("subagent", {"agent": "reviewer", "prompt": f"Review 351. Read C:\\src\\{P}-wt\\main\\tools\\work"
                                                             "\\reviewer-brief.md and go"}, SPAWN),
                ("subagent", {"agent": "general", "prompt": "Say hi to 12 people"}, "spawn: general | Say hi to <n> people"),
                ("subagent", {"agent": "builder", "sessionID": "ses_1", "prompt": "go"}, "spawn: builder (follow-up)")):
            with self.subTest(inp=inp):
                self.assertEqual(mine.shape(tool, inp, P)[0], key)

    def test_the_miner_clusters_ranks_and_counts(self):
        got = self.mine()
        by = {c["routine"]: c for c in got["clusters"]}
        brief = by["read: tools/work/lane-brief.md"]
        self.assertEqual((brief["calls"], brief["sessions"], brief["kind"], brief["roles"]), (3, 3, "b", {"builder": 3}))
        self.assertIsNone(by["read: .work/<batch>/report.md"]["kind"])        # each batch's own file, no shared read
        self.assertEqual(by["sh: tools/ci/gate.py status"]["kind"], "d")      # scripted, 4000 chars back a call
        self.assertEqual(by["sh: git grep"]["calls"], 3)                      # the 9-day-old one is out
        self.assertEqual(by["sh: cat + .work/e2e.lock + git log"]["kind"], "a")
        spawn = by[SPAWN]
        self.assertEqual((spawn["kind"], spawn["rank"]), ("c", spawn["cost"] * 4))  # 4 children, 1 parent session
        ranks = [c["rank"] for c in got["clusters"]]
        self.assertEqual(ranks, sorted(ranks, reverse=True))
        self.assertEqual(got["verbs"], {"note": 1})
        m = got["metrics"]
        self.assertEqual((m["sessions"], m["shell_calls"], m["tools_share"], m["flow_share"]), (5, 12, "0.333", "0.083"))
        self.assertEqual((m["oneoff_reviewer"], m["oneoff_builder"], m["oneoff_planner"]), ("1.000", "0.000", ""))
        self.assertEqual(self.mine(roles={"reviewer"})["metrics"]["calls"], 1)

    def test_known_json_settles_a_candidate_till_it_grows(self):
        for known, baseline, rank, status, base_rank in (
                ({}, {}, 100, "new", None),
                ({"r": "rejected: one-off by nature"}, {"r": ["rejected: one-off by nature", 10]}, 1000, "known", 10),
                ({"r": "watch"}, {"r": ["watch", 100]}, 150, "known", 100),
                ({"r": "watch"}, {"r": ["watch", 100]}, 200, "growing", 100),
                ({"r": "scripted: flow.py status"}, {"r": ["watch", 10]}, 200, "known", 200)):  # settled anew: restarts
            with self.subTest(known=known, rank=rank):
                c = {"routine": "r", "kind": "a", "calls": 5, "sessions": 2, "rank": rank}
                got, base = mine.settle([c, {**c, "routine": "few", "calls": 2}], known, baseline)
                self.assertEqual([g["status"] for g in got], [status])
                self.assertEqual(base.get("r", [None, None])[1], base_rank)

    def test_a_run_writes_the_report_the_nag_and_one_metrics_row_a_day(self):
        first = self.run_()
        self.assertTrue(first[0].startswith("flow-mine ") and all(l.startswith("SCRIPT? ") for l in first[1:]))
        nag = json.loads((self.work / "flow" / "candidates.json").read_text(encoding="utf-8"))["nag"]
        self.assertEqual(nag[0]["routine"], SPAWN)                                     # the coordinator's first
        self.assertTrue(first[1] == nag[0]["line"] and nag[0]["line"].endswith(" 4/4 0k chars"))
        rid = nag[0]["id"]                                                              # the short id settles it
        self.assertTrue(re.fullmatch(r"[0-9a-f]{8}", rid) and nag[0]["line"].startswith(f"SCRIPT? {rid} spawn: reviewer"))
        self.assertIn(f"| `{rid}` |", (self.work / "flow" / "candidates.md").read_text(encoding="utf-8"))
        (self.work / "flow" / "known.json").write_text(json.dumps({rid: "scripted: flow.py prompt review"}))
        self.assertNotIn(nag[0]["line"], self.run_())
        md = (self.work / "flow" / "candidates.md").read_text(encoding="utf-8")
        self.assertTrue("## The coordinator's own" in md and "## Stale `flow` verbs (unused 14 days)\n\nnone" in md)
        rows = (self.work / "flow" / "metrics.csv").read_text(encoding="utf-8").splitlines()
        self.assertTrue(rows[0].split(",") == mine.METRICS and len(rows) == 2)

    def test_the_first_run_watches_all_below_the_top_and_a_later_run_keeps_known_json(self):
        flow_dir = self.work / "flow"
        every = [c["routine"] for c in mine.settle(self.mine()["clusters"], {}, {})[0]]
        lines = self.run_(top=1)
        known = json.loads((flow_dir / "known.json").read_text(encoding="utf-8"))
        self.assertTrue(len(every) > 3 and known == {r: "watch" for r in every[1:] if r != SPAWN})
        self.assertTrue(1 <= sum(l.startswith("SCRIPT? ") for l in lines) <= 2)        # the top 1 and the lead
        (flow_dir / "known.json").write_text("{}", encoding="utf-8")                   # settled by hand: never seeded again
        self.assertEqual(len([l for l in self.run_(top=1) if l.startswith("SCRIPT? ")]), mine.SHOWN)

    def test_a_verb_unused_14_days_is_stale(self):
        today = time.strftime("%Y-%m-%d", time.localtime(NOW))
        old = time.strftime("%Y-%m-%d", time.localtime(NOW - 15 * 86400))
        stale, seen = mine.stale_verbs({"note": 3}, {"note": old, "prompt": old, "gone": old}, today)
        self.assertTrue(stale == ["prompt"] and seen["status"] == today and "gone" not in seen)

    def test_main_reads_no_database_as_nothing_to_do(self):
        out = subprocess.run([sys.executable, "-I", str(WORK / "mine.py"), "--db", str(self.tmp / "none.db"),
                              "--work", str(self.work)], capture_output=True, text=True, timeout=60)
        self.assertEqual((out.returncode, out.stdout.strip()), (0, f"flow-mine: no opencode database at {self.tmp / 'none.db'}"))


NAG = [{"routine": f"r{k}", "id": mine.rid(f"r{k}"), "status": s, "known": "watch" if s == "growing" else None,
        "line": f"SCRIPT? r{k} 3/3 1k chars"} for k, s in enumerate(("new", "growing", "new", "new", "new"))]
MJS = (WORK / "alive.mjs").as_uri()


def node(js):
    out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@unittest.skipIf(shutil.which("node") is None, "node is not installed")
class Alive(unittest.TestCase):
    """alive.mjs: the plugin's lines; `scripts` is `mine.shown`'s twin."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_the_plugin_shows_the_unsettled_nag_like_the_miner(self):
        for nag, known, want in (
                (None, {}, []),                                         # the miner has not run
                (NAG, {"r1": "watch"}, ["r0", "r1", "r2"]),
                (NAG, {"r0": "rejected: one-off", "r1": "watch"}, ["r1", "r2", "r3"]),  # r1 outgrew its settling
                (NAG, {f"r{k}": "watch" for k in (0, 1, 2, 3)}, ["r1", "r4"]),
                (NAG, {"r1": "watch 12-03"}, ["r0", "r2", "r3"]),        # a growing one settled anew drops at once
                (NAG, {"r1": "watch", mine.rid("r0"): "watch"}, ["r1", "r2", "r3"])):  # settled by the id on screen
            with self.subTest(known=known):
                shutil.rmtree(self.tmp / "flow", True)
                if nag is not None:
                    (self.tmp / "flow").mkdir()
                    (self.tmp / "flow" / "candidates.json").write_text(json.dumps({"nag": nag}), encoding="utf-8")
                    (self.tmp / "flow" / "known.json").write_text(json.dumps(known), encoding="utf-8")
                lines = [f"SCRIPT? {r} 3/3 1k chars" for r in want]
                self.assertEqual(mine.shown(self.tmp), lines)
                self.assertEqual(node(f"import {{ scripts }} from {json.dumps(MJS)};"
                                      f"console.log(JSON.stringify(scripts({json.dumps(str(self.tmp))})))"), lines)

    def test_alerts_come_from_your_registry_and_each_line_is_said_once(self):
        root, work = self.tmp / "repo", self.tmp / "work"
        (root / "tools" / "work").mkdir(parents=True)
        (work / "watch" / "alive").mkdir(parents=True)
        (work / "watch" / "alive-since").write_text("1\n", encoding="utf-8")  # looked long ago: no first grace (N8)
        js = (f"import {{ alerts, due }} from {json.dumps(MJS)}; const r = {json.dumps(str(root))}, w = {json.dumps(str(work))};"
              "const now = Date.now(), a = alerts(w, now, r, 'linux');"
              "const s = ['SCRIPT? ab 3/3 1k chars'];"
              "console.log(JSON.stringify([a, due(w, 's1', [...a, ...s], now), due(w, 's1', [...a, ...s], now + 60e3),"
              " due(w, 's2', a, now), due(w, 's1', a, now + 3 * 3600e3)]))")
        self.assertEqual(node(js)[0], [])                                           # no registry: no alerts
        (root / "tools" / "work" / "critical.json").write_text(json.dumps({"systems": [
            {"name": "backup", "max_min": 90, "restart": "systemctl --user start backup"},
            {"name": "box-only", "max_min": 5, "restart": "x", "os": ["darwin"]}]}), encoding="utf-8")
        (work / "watch" / "alive-shown.json").unlink()                                 # the first run said its SCRIPT? line
        a, first, again, other, later = node(js)
        self.assertEqual(a, ["ALERT critical off: backup, no beat yet; restart: systemctl --user start backup"])
        self.assertEqual((first, again, other, later), (a + ["SCRIPT? ab 3/3 1k chars"], [], a, a))
        (work / "watch" / "alive" / "backup").write_text("", encoding="utf-8")       # a beat: the alert clears
        self.assertEqual(node(js)[0], [])


if __name__ == "__main__":
    unittest.main()
