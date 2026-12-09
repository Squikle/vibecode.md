"""reads.py over a tiny opencode database built here: each tool call's class, the KB a tool result falls in, a whole
read over 20 KB, a repeat, and the per-role table. `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import importlib.util
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "reads.py"
spec = importlib.util.spec_from_file_location("reads", TOOL)
reads = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reads)
reads.ROOT_PREFIX, reads.TOPS = reads.root_prefix("proj"), frozenset({"src", "tools", "web"})

WT = "/w/proj-wt/x/"
HOME = f"/w/{reads.ROOT.name}"  # this project's folder: `role_data.sessions` counts this project's sessions
CASES = [  # tool, input, (class, file)
    ("read", {"path": WT + "AGENTS.md"}, ("start", "AGENTS.md")),
    ("read", {"path": WT + "docs/workflow/lane-brief.md"}, ("start", "docs/workflow/lane-brief.md")),
    ("read", {"path": "/w/proj/docs/HANDOVER.md", "offset": 150}, ("start", "docs/HANDOVER.md")),
    ("read", {"path": WT + "tools/work/helper.md"}, ("start", "tools/work/helper.md")),
    ("read", {"path": WT + "docs/DESIGN.md", "offset": 9}, ("docs", "docs/DESIGN.md")),
    ("read", {"filePath": WT + "docs/specs/done/x.md"}, ("specs", "docs/specs/done/x.md")),
    ("read", {"path": WT + "docs/architecture/tools.md"}, ("architecture", "docs/architecture/tools.md")),
    ("read", {"path": WT + "web/src/model/a.ts"}, ("code:web/src", "web/src/model/a.ts")),
    ("read", {"path": WT + "src/a.py"}, ("code:src", "src/a.py")),
    ("read", {"path": "/w/proj/.work/x/review.md"}, ("work", ".work/x/review.md")),
    ("read", {"path": "/w/proj2/docs/a.md"}, ("other", None)),                     # another project's folder
    ("read", {"path": "/home/me/notes.txt"}, ("other", None)),
    ("shell", {"command": "cat docs/QUESTIONS.md | head -40"}, ("docs", "docs/QUESTIONS.md")),
    ("shell", {"command": "python3 tools/work/find.py --section docs/HANDOVER.md#3"}, ("start", "docs/HANDOVER.md")),
    ("shell", {"command": "cat /home/me/limits.jsonl; cat docs/workflow/lane-more.md; git log -3"},
     ("start", "docs/workflow/lane-more.md")),                                     # the chain's second read
    ("shell", {"command": "python3 -I tools/ci/gate.py run a1b2"}, ("gate", None)),
    ("shell", {"command": "python3 -I -X utf8 tools/ci/gate.py wait a1b2 --only"}, ("gate", None)),
    ("shell", {"command": "grep FAIL /w/proj/.work/ci/a1b2/gate.log"}, ("gate", None)),
    ("shell", {"command": "git diff a1..b2 -- tools/ci/gate.py"}, ("git", None)),
    ("shell", {"command": "python3 -I tools/work/lk.py test tools/work/tests"}, ("tests", None)),
    ("shell", {"command": "python3 -m unittest discover -s tools/work/tests"}, ("tests", None)),
    ("shell", {"command": "git grep -n cellSize -- web/src"}, ("search", None)),
    ("shell", {"command": "rg FAIL x.log"}, ("search", None)),
    ("shell", {"command": "python3 tools/work/map.py web/src/scene/x.ts"}, ("map", None)),
    ("shell", {"command": "git diff main...HEAD --stat"}, ("git", None)),
    ("shell", {"command": "ls .work"}, ("shell", None)),
    ("grep", {"pattern": "x"}, ("search", None)),
    ("subagent", {"prompt": "x"}, ("helper", None)),
    ("webfetch", {"url": "https://x"}, ("web", None)),
    ("edit", {"path": WT + "a.py"}, ("edit", None)),
    ("read", {"path": "/home/me/.local/share/opencode/tool-output/tool_1"}, ("overflow", None)),
    ("read", {"path": "model/a.ts"}, ("code:other", "model/a.ts")),               # a folder the call moved into
    ("read", {"path": "/tmp/claude/x/scratchpad/r.txt"}, ("scratch", None)),
    ("todowrite", {}, ("other", None)),
]


def part(tool, kb, **inp):
    text = "x" * int(kb * 1024)
    return {"type": "tool", "name": tool, "state": {"status": "completed", "input": inp,
                                                    "content": [{"type": "text", "text": text}]}}


LANE = [part("read", 6, path=WT + "AGENTS.md"),
        part("read", 25, path=WT + "docs/DESIGN.md"),                       # whole, over 20 KB
        part("read", 4, path=WT + "docs/DESIGN.md", offset=10, limit=40),   # a repeat of the file
        part("read", 10, path=WT + "docs/specs/a.md"),
        part("shell", 30, command="python3 -I tools/work/lk.py test tools/work/tests"),
        part("read", 8, path=WT + "web/src/a.ts")]


def build_db(path, sessions, now):
    db = sqlite3.connect(path)
    db.executescript("create table session_v2 (id text, parent_id text, agent text, title text, directory text,"
                     " time_created integer, time_updated integer);"
                     "create table session_message (id text, session_id text, type text, seq integer, data text);"
                     "create table session_part (message_id text, session_id text, ordinal integer, type text,"
                     " time_created integer, data text);")
    for k, (sid, agent, title, parts) in enumerate(sessions):
        db.execute("insert into session_v2 values (?, null, ?, ?, ?, ?, ?)", (sid, agent, title, HOME, now + k, now + k))
        db.execute("insert into session_message values (?, ?, 'user', 0, ?)", (f"{sid}-u", sid, json.dumps({"text": "go"})))
        for i, p in enumerate(parts):
            db.execute("insert into session_part values (?, ?, ?, 'tool', ?, ?)", (f"{sid}-a", sid, i, now + i, json.dumps(p)))
    db.commit()
    db.close()


class Reads(unittest.TestCase):
    def test_classify(self):
        for tool, inp, want in CASES:
            with self.subTest(tool=tool, inp=inp):
                self.assertEqual(reads.classify(tool, inp), want)

    def test_tally_counts_classes_whole_reads_and_repeats(self):
        t = reads.tally(LANE)
        self.assertEqual({c: round(v["kb"]) for c, v in t["classes"].items()},
                         {"start": 6, "docs": 29, "specs": 10, "tests": 30, "code:web/src": 8})
        self.assertEqual((t["classes"]["docs"]["whole_n"], round(t["classes"]["docs"]["whole_kb"])), (1, 25))
        self.assertEqual((t["classes"]["docs"]["rep_n"], round(t["classes"]["docs"]["rep_kb"])), (1, 4))
        self.assertEqual(t["classes"]["start"]["whole_n"], 0)                       # under 20 KB
        self.assertEqual((round(t["total"]), round(t["start"])), (83, 6))
        self.assertEqual([f for f, _ in t["files"].most_common(2)], ["docs/DESIGN.md", "docs/specs/a.md"])
        self.assertEqual(t["notext"], 0)
        self.assertEqual(reads.tally([{"name": "todowrite", "state": {"status": "completed", "input": {}}}])["notext"], 1)

    def test_pick_and_role_table(self):
        now = int(time.time() * 1000) - 60_000
        small = [part("read", 1, path=WT + "AGENTS.md")] * 3
        gate = [part("shell", 0, command="python3 -I tools/ci/gate.py run a1b2")]
        with tempfile.TemporaryDirectory() as tmp:
            build_db(Path(tmp) / "o.db", [
                ("s0", "builder", "Lane kmap-2 12", LANE),          # merged, never gated (a warm session): left out
                ("s1", "builder", "Lane kmap-2 12", LANE * 2 + gate),
                ("s2", "builder", "Lane open-one 13", LANE + gate),  # not merged: left out
                ("s3", "builder", "TF2: tools-fix-2 (row 14)", LANE + gate),
                ("s4", "reviewer", "REV1", small * 4),               # older reviewer, 12 calls
                ("s5", "reviewer", "REV2", small),                   # newest reviewer, under 10 calls: skipped
            ], now)
            db = reads.connect(Path(tmp) / "o.db")
            try:
                picked = reads.pick(db, since=now - 1000, lanes=10, merged={"kmap-2", "tools-fix-2"})
                self.assertEqual([s["id"] for s in picked], ["s3", "s1", "s4"])
                out = reads.report(db, picked, top=5)
                self.assertEqual(reads.one(db, "s4", "REV1")["role"], "reviewer")
            finally:
                db.close()
        self.assertIn("| builder | 2 | 0.0 | 9.0 | 124.5 |", out)  # medians: start reads of 12 and 6 KB, jobs 166, 83
        self.assertIn("docs/DESIGN.md", out)
        self.assertIn("| reviewer | 1 |", out)
        self.assertIn("| tests | 90 | 90 | 3 |", out)                # all sessions, then the lanes alone
        self.assertIn("| start | 30 | 18 | 15 |", out)
        self.assertIn("no text (counted 0 KB): 0 of 32 calls.", out)

    def test_a_spawn_is_never_the_coordinator_by_its_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_db(Path(tmp) / "o.db", [("s0", "general", "Coordinator entry point setup", []),
                                          ("s1", "general", "Coordinator entry point setup", [])], 0)
            raw = sqlite3.connect(Path(tmp) / "o.db")
            raw.execute("update session_v2 set parent_id = 's0' where id = 's1'")
            raw.commit()
            raw.close()
            db = reads.connect(Path(tmp) / "o.db")
            try:
                self.assertEqual([reads.one(db, s, "x")["role"] for s in ("s0", "s1")], ["coordinator", "other"])
            finally:
                db.close()

    def test_merged_ids_from_merge_subjects(self):
        subjects = ["Merge branch 'coord-audit-4b'", "Merge branch 'main' into coord-audit",
                    "Merge seamless-b2: the branch's work", "Merge commit '931fbc1e'", "Merge main cea40777 into x: y"]
        self.assertEqual(reads.merged_ids(subjects), {"coord-audit-4b", "seamless-b2"})


if __name__ == "__main__":
    unittest.main()
