"""`tools/work/role_ctx.py`: a session's context (its newest request with tokens), its own retire check (`roles.py
ctx`, run by `.opencode/plugins/ctx-guard.js`), the watchdog's retire and compaction lines and the shipped ceilings.
The ctx-cap rule's cases live in test_role_gate.py.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_role_ctx.py`."""
import importlib.util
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
for _n, _r in REG["roles"].items():  # a deploy fills the models: here none has a size of its own (SIZES)
    _r["model"] = f"p/{_n}"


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

    def test_a_ceiling_raised_past_compact_off_moves_the_compaction_warning_and_the_gate_offers_compacting(self):
        """A project whose `budget.ctx` is past COMPACT_OFF compacts there: a context under its own ceiling is no sign
        that compaction is off, one past it is (`compact_off`, read by `retire_line` and `watch`). Over the ceiling
        and under the retire, the ctx-cap refusal offers compacting and resuming before a fresh session."""
        self.assertEqual([role_ctx.compact_off(c) for c in (None, 100000, 280000, 250000)], [250000, 250000, 280000, 385000])
        for cap, ctx, fix in ((None, 260000, True), (125000, 260000, True), (280000, 260000, False),
                              (280000, 290000, True)):
            with self.subTest(cap=cap, ctx=ctx):
                line = role_ctx.retire_line("builder", "ses_x", ctx, 200000, False, cap)
                self.assertEqual("opencode.snippet.jsonc" in line, fix, line)
        big = {"ses_a": (270000, 280000, 400000, "builder"), "ses_b": (260000, 125000, 175000, "reviewer")}
        for got, want in (({"ses_a": big["ses_a"]}, []), (big, ["WATCH[retire-ses_b]", "WATCH[compaction-off]"]),
                          ({"ses_a": (290000, 280000, 400000, "builder")}, ["WATCH[compaction-off]"])):
            with self.subTest(got=got):
                self.assertEqual([ln.split(":")[0] for ln in role_ctx.watch(got)], want)
        self.assertIn("ran to 260k", role_ctx.watch(big)[-1])

        class Facts:
            def role(self, sid):
                return "builder"

            def context(self, sid):
                return {"ses_over": 300000, "ses_past": 410000}[sid]

        reg = {"roles": {"builder": {"budget": {"ctx": 280000, "retire": 400000}}}}
        for sid, said, compact in (("ses_over", "over its 280k ceiling", True), ("ses_past", "past its 400k retire",
                                                                                   False)):
            with self.subTest(sid=sid):
                why, fix = role_ctx.r_ctx_cap(reg, {"session": sid, "prompt": "go on"}, Facts(), {})
                self.assertIn(said, why)
                self.assertEqual(f"opencode api post /api/session/{sid}/compact" in fix, compact, fix)
                self.assertIn("a fresh session with a pointer brief", fix)

    def test_a_role_on_the_kits_numbers_takes_its_models_and_an_own_number_stays(self):
        """Every pair the kit ever shipped, on each maker's model; a pair of the project's own, or a model without a
        size (an older or a local one), keeps what `roles.json` says."""
        for model, ctx, retire in (("a/opus", 250000, 340000), ("a/claude-sonnet-5-5#high", 250000, 340000),
                                   ("a/fable-lane", 250000, 340000), ("a/haiku", 95000, 175000),
                                   ("b/gpt-6.1", 175000, 235000), ("b/gemini-4-pro", 175000, 240000),
                                   ("b/gemini-3.1-pro", 135000, 180000), ("b/grok-4.1", 120000, 160000),
                                   ("a/claude-opus-4-6", None, None), ("opus/local", None, None), (None, None, None)):
            for pair in role_ctx.KIT_PAIRS + ((150000, 150000), (280000, 400000), (125000, 200000), (None, None)):
                with self.subTest(model=model, pair=pair):
                    reg = {"roles": {"x": {"model": model, "budget": {k: v for k, v in zip(("ctx", "retire"), pair) if v}}}}
                    own = (pair[0], pair[1] or (pair[0] and round(pair[0] * 1.4)))
                    self.assertEqual((role_ctx.ceiling(reg, "x"), role_ctx.retire_of(reg, "x")),
                                     (ctx, retire) if ctx and pair in role_ctx.KIT_PAIRS else own)
        for name, at, ctx, retire in role_ctx.SIZES:  # it hands over before the chat is cut; a helper is only cut
            self.assertTrue(ctx < retire and (retire < at or name == "haiku"), (at, ctx, retire))

    def test_tokens_since_marks_compact_past_the_sessions_role_ceiling(self):
        """`tokens-since.py` marks COMPACT past the `budget.ctx` of the role a row's name starts with, else the
        registry's most common one; COMPACT_AT only with no registry or no ceiling in it. The shipped registry keeps
        an unnamed row at 125k."""
        spec = importlib.util.spec_from_file_location("tokens_since", HERE / "tokens-since.py")
        ts = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ts)
        reg = {"roles": {"builder": {"budget": {"ctx": 280000}}, "coordinator": {"budget": {"ctx": 280000}},
                         "architect": {"budget": {"ctx": 100000}}, "plan-review": {"budget": {"ctx": 150000}},
                         "plan": {"budget": {"ctx": 90000}}}}
        for r, name, want in ((reg, "builder", 280000), (reg, "builder-2", 280000), (reg, "architect", 100000),
                              (reg, "plan-review-1", 150000), (reg, "plan", 90000), (reg, "lane", 280000),
                              (REG, "lane", 125000), (REG, "integrator", 150000), ({}, "builder", ts.COMPACT_AT),
                              ({"roles": {"builder": {"budget": {}}}}, "builder", ts.COMPACT_AT)):
            with self.subTest(name=name, roles=sorted(r.get("roles", {}))):
                self.assertEqual(ts.compact_at(r, name), want)
        self.assertEqual(ts.COMPACT_AT, 125000)
        self.assertEqual(ts.registry(self.tmp / "none.json"), {})
        self.assertEqual(ts.registry(HERE / "roles.json")["roles"].keys(), REG["roles"].keys())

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
