"""`tools/work/role_ctx.py`: a session's context (its newest request with tokens), its own retire check (`roles.py
ctx`, run by `.opencode/plugins/ctx-guard.js`), the watchdog's retire and compaction lines and the shipped ceilings.
The ctx-cap rule's cases live in test_role_gate.py.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_role_ctx.py`."""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import role_ctx  # noqa: E402

REG = json.loads((HERE / "roles.json").read_text(encoding="utf-8"))


class Ctx(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_a_sessions_context_is_its_newest_request_with_tokens(self):
        """input + cache read + cache write of the newest assistant message that has tokens: a running turn has none
        yet, a user message never counts; a session with none, or one compacted since (`ses_c`), is None (ctx-cap
        passes)."""
        db = sqlite3.connect(":memory:")
        db.execute("create table session_message (session_id, type, seq, data)")
        tok = {"input": 2, "output": 900, "cache": {"read": 150000, "write": 6000}}
        db.executemany("insert into session_message values (?,?,?,?)", [
            ("ses_a", "assistant", 1, json.dumps({"tokens": {"input": 9, "cache": {"read": 1000, "write": 9}}})),
            ("ses_a", "assistant", 2, json.dumps({"tokens": tok})), ("ses_a", "user", 3, json.dumps({"text": "go"})),
            ("ses_a", "assistant", 4, json.dumps({"role": "assistant"})), ("ses_b", "user", 1, "{}"),
            ("ses_c", "assistant", 1, json.dumps({"tokens": tok})),
            ("ses_c", "compaction", 2, json.dumps({"tokens": tok})), ("ses_c", "idle", 3, "{}")])
        self.assertEqual([role_ctx.last_context(db, s) for s in ("ses_a", "ses_b", "ses_c")], [156002, None, None])

    def test_a_session_checks_its_own_retire_and_the_watchdog_names_it(self):
        """`roles.py ctx` (the plugin ctx-guard.js runs it): exit 1 past the role's retire with what to do, and the
        compaction fix for the owner on a top-level session or one past COMPACT_OFF; 0 under it, with no context yet,
        no such session or no database; the watchdog's lines read the same numbers."""
        db = sqlite3.connect(":memory:")
        db.execute("create table session_v2 (id, parent_id, agent, title)")
        db.execute("create table session_message (session_id, type, seq, data)")
        for sid, parent, agent, tok in (("ses_arch", "ses_top", "architect", 150000), ("ses_ok", "ses_top", "architect",
                                        90000), ("ses_top", None, "coordinator", 180000), ("ses_big", "ses_top",
                                        "reviewer", 280000), ("ses_new", "ses_top", "reviewer", None)):
            db.execute("insert into session_v2 values (?,?,?,?)", (sid, parent, agent, "t"))
            if tok:
                db.execute("insert into session_message values (?, 'assistant', 1, ?)",
                           (sid, json.dumps({"tokens": {"input": tok}})))
        for sid, code, word, owner in (("ses_arch", 1, "past its 140k retire", False),
                                       ("ses_ok", 0, "at 90k; ceiling 100k, retire 140k", False),
                                       ("ses_top", 1, "a top-level session: tell the owner to compact it", True),
                                       ("ses_big", 1, "no compaction ran by 280k", True),
                                       ("ses_new", 0, "no context yet", False), ("ses_gone", 0, "no session ses_gone", False)):
            with self.subTest(sid):
                got = role_ctx.self_check(REG, db, sid)
                self.assertEqual(got[0], code, got)
                self.assertIn(word, got[1])
                self.assertEqual(got[1].startswith("ctx: RETIRE: "), bool(code), got[1])
                self.assertEqual("opencode.snippet.jsonc" in got[1], owner, got[1])
        self.assertEqual(role_ctx.cli(REG, [], self.tmp / "none.db", env={})[0], 2)  # no session id: a usage error
        self.assertEqual(role_ctx.cli(REG, ["--session"], self.tmp / "none.db", env={})[0], 2)
        self.assertEqual(role_ctx.cli(REG, [], self.tmp / "none.db", env={"OPENCODE_SESSION_ID": "ses_x"}),
                         (0, f"ctx: unknown (no opencode database at {self.tmp / 'none.db'} (--db))"))
        lines = role_ctx.watch({"ses_arch": (150000, 100000, 140000, "architect"), "ses_ok": (90000, 100000, 140000,
                                "architect"), "ses_big": (280000, 125000, 175000, "reviewer"), "ses_new": (None, 1, 2, "x")})
        self.assertEqual([ln.split(":")[0] for ln in lines],
                         ["WATCH[retire-ses_arch]", "WATCH[retire-ses_big]", "WATCH[compaction-off]"])
        self.assertEqual(role_ctx.watch({"ses_ok": (90000, 100000, 140000, "architect")}), [])

    def test_the_shipped_registry_sets_each_roles_context_ceiling(self):
        """docs/workflow/coordinator.md, "Sessions and context": the planning roles 100k, an integrator 150k, the rest
        125k."""
        shipped = json.loads((HERE / "roles.json").read_text(encoding="utf-8"))["roles"]
        want = {r: {"architect": 100000, "product": 100000, "integrator": 150000}.get(r, 125000) for r in shipped}
        self.assertEqual({r: v["budget"].get("ctx") for r, v in shipped.items()}, want)
        retire = {r: {"architect": 140000, "product": 140000, "integrator": 150000}.get(r, 175000) for r in shipped}
        self.assertEqual({r: v["budget"].get("retire") for r, v in shipped.items()}, retire)  # the docs' numbers
        self.assertEqual(role_ctx.retire_of({"roles": {"x": {"budget": {"ctx": 100000}}}}, "x"), 140000,
                         "a registry from before `budget.retire` retires at RETIRE_X times its ceiling")


if __name__ == "__main__":
    unittest.main()
