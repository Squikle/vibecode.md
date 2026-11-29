"""tools/work/coord-audit.py: the coordinator's tier-1 digest. Every check, trip and quiet.
`python -I -X utf8 -m unittest discover -s tools/work/tests` (a solo deploy has no coord-audit: skipped)."""
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
KIT = HERE.parents[1].name == "always"  # the kit's own tree: the team group sits beside it
TOOL = next((p for p in (HERE / "coord-audit.py", KIT and HERE.parents[2] / "team" / "tools" / "work" / "coord-audit.py")
             if p and p.is_file()), None)
ca = None
if TOOL:
    _spec = importlib.util.spec_from_file_location("coord_audit", TOOL)
    ca = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(ca)

LONG = "word " * 400
LESSONS = """## 1. a guarded one
- Guard: test_x enforces it.
## 2. none yet
- Guard: none yet, a row candidate
## 3. no guard line
- Rule: something
## 4. debt
- Guard: debt for coord-audit
## 5. a guard that also names a debt
- Guard: the agent file denies it. Debt: the digest flags it.
"""
RULES = """# now

## Start
- read this

## Rules
- a merge waits for its review; guard: integrate.py refuses
- one question call; guard: none yet
- prompts stay short

## State
- x
"""


@unittest.skipUnless(TOOL, "no tools/work/coord-audit.py (a solo deploy)")
class Audit(unittest.TestCase):
    def test_single_checks(self):
        for fn, args, trip, value in [
            (ca.check_general, ([{"id": "a", "agent": "builder"}],), False, "0/1"),
            (ca.check_general, ([{"id": "a", "agent": "general", "tag": "L1"}, {"id": "b", "agent": "reviewer"}],),
             True, "1/2"),
            (ca.check_helper, ({"helper": 30, "builder": 70},), False, 0.3),
            (ca.check_helper, ({"helper": 1, "builder": 99},), True, 0.01),
            (ca.check_helper, ({},), False, 0.0),
            (ca.check_gates, ([{"v": "GREEN"}] * 19 + [{"v": "ERROR", "sha": "s"}],), False, 0.05),
            (ca.check_gates, ([{"v": "GREEN"}] * 9 + [{"v": "ERROR", "sha": "s"}],), True, 0.1),
            (ca.check_gates, ([],), False, 0.0),
            (ca.check_lessons, (ca.parse_lessons(LESSONS),), True, 3),
            (ca.check_lessons, (ca.parse_lessons(LESSONS.split("## 2.")[0]),), False, 0),
            (ca.check_lessons, (ca.parse_lessons(RULES),), True, 2),
        ]:
            with self.subTest(fn=fn.__name__, value=value):
                f = fn(*args)
                self.assertEqual((f["trip"], f["value"]), (trip, value))
                self.assertTrue(f["guard"] and "seed" in f)

    def test_prompt_checks(self):
        for text, over, how in [("Go build row 1. Follow the brief.", False, False), (LONG, True, False),
                                ("Fix `src/a.ts:12` now.", False, True), ("```\nnpm test\n```", False, True)]:
            a, b = ca.check_prompts([{"id": "s", "tag": "L1", "text": text}])
            self.assertEqual((a["trip"], b["trip"]), (over, how), text[:20])

    def test_rules_parse(self):
        ls = ca.parse_lessons(RULES)
        self.assertEqual([x["guard"] for x in ls], ["integrate.py refuses", "none yet", ""])

    def test_load_db_and_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "o.db"
            c = sqlite3.connect(db)
            c.execute("create table session_v2 (id, parent_id, agent, title, model, directory, time_created)")
            c.execute("create table session_message (session_id, type, seq, data)")
            c.execute("create table session_part (session_id, type, time_created, data)")
            for sid, ag, t, where in [("k1", "general", 5000, "C:/p/proj-wt/x"), ("k2", "helper", 5000, "C:/p/proj"),
                                      ("old", "general", 10, "C:/p/proj"), ("else", "general", 5000, "C:/p/other")]:
                c.execute("insert into session_v2 values (?,?,?,?,?,?,?)", (sid, "root", ag, f"{sid.upper()}: x", "{}",
                                                                            where, t))
                c.execute("insert into session_message values (?,?,?,?)", (sid, "user", 0, json.dumps({"text": LONG})))
                for name in ("read", "grep", "shell"):
                    c.execute("insert into session_part values (?,?,?,?)", (sid, "tool", t, json.dumps({"name": name})))
            c.commit()
            c.close()
            kids, prompts, reads = ca.load_db(db, 1000, "%proj%")
            self.assertEqual(([k["agent"] for k in kids], len(prompts)), (["general", "helper"], 2))
            self.assertEqual(reads, {"general": 2, "helper": 2})
        data = {"children": kids, "prompts": prompts, "reads": reads, "gates": [{"v": "GREEN"}], "lessons": []}
        md = ca.render(ca.run_checks(data), 1, 1.0)
        self.assertTrue(md.splitlines()[-1].startswith("TIER2 TRIP 2: children as general; spawn prompts over 300"),
                        md)
        data.update(children=[], prompts=[])
        self.assertEqual(ca.render(ca.run_checks(data), 1, 1.0).splitlines()[-1], "TIER2 quiet")


if __name__ == "__main__":
    unittest.main()
