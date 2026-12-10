"""tools/work/coord-audit.py: the coordinator's tier-1 digest. Every check, trip and quiet.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests` (a solo deploy has no coord-audit: skipped)."""
import importlib.util
import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
KIT = HERE.parents[1].name == "always"  # the kit's own tree: the team group sits beside it
TOOL = next((p for p in (HERE / "coord-audit.py", KIT and HERE.parents[2] / "team" / "tools" / "work" / "coord-audit.py")
             if p and p.is_file()), None)
ca = None
sys.path.insert(0, str(HERE))  # audit_prompts.py: beside it when deployed, here in the kit's tree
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
            (ca.check_gates, ([{"v": "GREEN"}] * 19 + [{"v": "ERROR", "sha": "s"}],), False, 0.05),
            (ca.check_gates, ([{"v": "GREEN"}] * 9 + [{"v": "ERROR", "sha": "s"}],), True, 0.1),
            (ca.check_gates, ([],), False, 0.0),
            (ca.check_rounds, ([{"v": "NEW-RED", "mode": "auto"}] * 4 + [{"v": "GREEN", "mode": "auto"}],), False, 5),
            (ca.check_rounds, ([{"v": "NEW-RED", "mode": "auto"}] * 5 + [{"v": "KNOWN-RED", "mode": "auto"}],),
             True, 6),
            (ca.check_rounds, ([{"v": "ERROR", "mode": "auto"}] * 6 + [{"v": "GREEN", "mode": "only"}] * 3,), True, 6),
            (ca.check_rounds, ([{"v": "NEW-RED", "mode": "only"}] * 9 + [{"v": "BUSY", "mode": "auto"}],), False, 0),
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
                                ("Fix `src/a.ts:12` now.", False, False),  # a file:line is an input path a brief carries
                                ("```\nnpm test\n```", False, True)]:
            a, b = ca.check_prompts([{"id": "s", "tag": "L1", "text": text}])
            self.assertEqual((a["trip"], b["trip"]), (over, how), text[:20])

    def test_kmap_queries(self):
        for cmd, want in [
            ("python3 -I -X utf8 tools/kmap/kmap.py spec:a --level 3 --role builder --session $env:S", ["spec:a"]),
            ("cd x; python3 tools\\kmap\\kmap.py list specs; python3 -I tools/kmap/kmap.py --level 2 dec:3", ["list", "dec:3"]),
            ("python3 -I tools/kmap/kmap.py build --force; python3 tools/kmap/kmap.py --help", []),
            ('for c in ["python3 -I -X utf8 tools/kmap/kmap.py list x"]: allowed(c)', []),  # a string a test checks
            ("python3 -m unittest tools/kmap/tests/test_kmap.py", []),
            ("py -3 tools\\kmap\\kmap.py spec:b; C:/Py/python.exe kmap.py list", ["spec:b", "list"]),  # the launcher
            ("mypy tools/kmap/kmap.py x; python test_kmap.py y", []),
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(ca.kmap_queries(cmd), want)

    def test_kmap_use_and_main_dirty(self):
        """kmap use is printed, never a trip: whether lanes must ask the map is an open call, not a nightly fault."""
        lane = lambda tag, q, spec=True, agent="builder", kmap=False: \
            {"tag": tag, "agent": agent, "spec": spec, "kmap": kmap, "queries": q}
        for lanes, trip, value in [
            ([lane("A", 1), lane("B", 0)], False, "1/2"),
            ([lane("A", 0), lane("B", 0), lane("C", 1)], False, "1/3"),  # under 0.5: shown, no trip
            ([lane("K", 0, kmap=True), lane("R", 0, agent="reviewer"), lane("N", 0, spec=False)], False, "0/0"),
            ([lane("REVR", 0, agent="general"), lane("INT9", 0, agent="general"), lane("A", 1)], False, "1/1"),
        ]:
            with self.subTest(value=value):
                f = ca.check_kmap(lanes)
                self.assertEqual((f["trip"], f["value"]), (trip, value))
        for status, err, trip, value, ev in [
            ("", "", False, 0, "clean"),
            ("M a.py\n M src/a b.ts", "", True, 2, "src/a b.ts"),
            (None, "", False, None, "no worktree has main out"),
            (None, "git status: fatal: not a git repository", True, None, "fatal: not a git"),  # never "clean"
        ]:
            with self.subTest(status=status, err=err):
                f = ca.check_main_dirty(status, "C:/wt/main", err)
                self.assertEqual((f["trip"], f["value"]), (trip, value))
                self.assertIn(ev, f["evidence"])

    def test_main_status_finds_the_main_worktree(self):
        """The worktree with `main` out, not the common git dir's parent: a stray tracked edit there trips."""
        import subprocess
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            g = lambda *a: subprocess.run(["git", *a], cwd=tmp / "r", check=True, capture_output=True)
            (tmp / "r").mkdir()
            g("init", "-q", "-b", "side")
            (tmp / "r" / "f.txt").write_text("a")
            g("add", ".")
            g("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "x")
            g("branch", "main")
            g("worktree", "add", "-q", str(tmp / "m"), "main")
            (tmp / "m" / "f.txt").write_text("b")
            tree, status, err = ca.main_status(tmp / "r")
            self.assertEqual((Path(tree).resolve(), "f.txt" in status, err), ((tmp / "m").resolve(), True, ""))
            (tmp / "m" / ".git").unlink()  # hidden on Windows: no write in place
            (tmp / "m" / ".git").write_text("gitdir: nowhere")  # a broken worktree: an error, not clean
            tree, status, err = ca.main_status(tmp / "r")
            self.assertTrue(status is None and err.startswith("git status"), err)
            self.assertTrue(ca.main_status(tmp / "gone")[2].startswith("git worktree"))  # git cannot run there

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
            # k3 runs in the home folder: this project's child by its root session's folder, not its own
            c.execute("insert into session_v2 values ('coord', null, 'build', 'c', '{}', 'C:/p/proj', 1)")
            c.execute("insert into session_v2 values ('k3', 'coord', 'builder', 'K3: x', '{}', 'C:/h/lane', 5000)")
            c.execute("insert into session_message values (?,?,?,?)", ("k3", "user", 0, json.dumps({"text": "row 9"})))
            cmd = {"name": "shell", "state": {"input": {"command": "python3 -I tools/kmap/kmap.py row:9 --level 3"}}}
            for part in ({"name": "read"}, cmd):
                c.execute("insert into session_part values (?,?,?,?)", ("k3", "tool", 5000, json.dumps(part)))
            # what the root session says to the owner, its text and its question; a child's text and an old one not
            q = {"question": "Take finding 2?", "options": [{"label": "Yes"}, {"label": "No"}]}
            ask = {"name": "question", "state": {"input": {"questions": [q]}}}
            for sid, typ, t, data in [("coord", "text", 5000, {"text": "Row 9 merged."}), ("coord", "tool", 5000, ask),
                                      ("coord", "text", 10, {"text": "old row 1"}),
                                      ("k1", "text", 5000, {"text": "row 2"})]:
                c.execute("insert into session_part values (?,?,?,?)", (sid, typ, t, json.dumps(data)))
            c.commit()
            c.close()
            owner = ca.owner_texts(db, 1000, "%proj%")
            self.assertEqual(sorted(m["text"] for m in owner), ["Row 9 merged.", "Take finding 2? / Yes / No"])
            kids, prompts, lanes = ca.load_db(db, 1000, "%proj%")
            self.assertEqual(([k["agent"] for k in kids], len(prompts)), (["general", "helper", "builder"], 3))
            self.assertEqual([(x["tag"], x["spec"], x["queries"]) for x in lanes],
                             [("K1", False, 0), ("K2", False, 0), ("K3", True, 1)])
        data = {"children": kids, "prompts": prompts, "gates": [{"v": "GREEN"}], "lessons": [],
                "kmap": lanes, "main": ("C:/wt/main", "", "")}
        md = ca.render(ca.run_checks(data), 1, 1.0)
        self.assertNotIn("helper_share", ca.LIMITS)  # the helper's use is cost.py's `helper` lines, no audit check
        self.assertIn("The helper's use: `python3 -I -X utf8 tools/work/cost.py`, its `helper` lines.", md.splitlines())
        self.assertEqual(md.splitlines()[-1], "TIER2 TRIP 3: children as general; spawn prompts over 300 words; "
                                              "briefs with no Brief: line", md)
        data["owner"] = owner
        self.assertTrue(ca.render(ca.run_checks(data), 1, 1.0).splitlines()[-1].endswith("; the owner asked by number"))
        data.update(children=[], prompts=[], owner=[])
        self.assertEqual(ca.render(ca.run_checks(data), 1, 1.0).splitlines()[-1], "TIER2 quiet")

    def test_alert_only_on_a_newly_tripped_check(self):
        """--alert exits 1 on a trip not in the newest earlier <date>.json in --out; without --out every trip is new."""
        real = ca.load, ca.run_checks
        trips = lambda names: [ca.finding(c, 1, (0, True), True, "", "g") for c in names]
        try:
            ca.load = lambda *a, **k: {}
            for prev, now, code in [(None, ["a"], 1), (["a"], ["a"], 0), (["a"], ["a", "b"], 1), (["a", "b"], ["b"], 0),
                                    (["a"], [], 0)]:
                with self.subTest(prev=prev, now=now), tempfile.TemporaryDirectory() as tmp:
                    if prev is not None:
                        Path(tmp, "2026-01-01.json").write_text(json.dumps(
                            {"findings": trips(prev) + [ca.finding("z", 0, (0, True), False, "", "g")]}))
                        Path(tmp, "notes.json").write_text("not a digest")
                    ca.run_checks = lambda data, names=now: trips(names)
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        self.assertEqual(ca.main(["--alert", "--out", tmp]), code)
                        self.assertEqual(ca.main(["--out", tmp]), 0)
                        self.assertEqual(ca.main(["--alert", "--out", tmp]), 0)  # today's digest is the last now
                    self.assertEqual("NEW TRIP" in out.getvalue(), bool(code))
            ca.run_checks = lambda data: trips(["a"])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual((ca.main(["--alert"]), ca.main([])), (1, 0))
        finally:
            ca.load, ca.run_checks = real


if __name__ == "__main__":
    unittest.main()
