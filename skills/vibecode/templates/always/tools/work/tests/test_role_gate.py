"""`tools/work/role_gate.py`: the check every `subagent` call passes (`roles.py gate`, run by the plugin
`.opencode/plugins/spawn-gate.js`). One case per rule, each with its passing twin and the fact it logs; the re-judged
refusals and the 15-minute friction (`--stats`); a session's own retire check (`roles.py ctx`, role_ctx.py) and the
watchdog's retire and compaction lines. The CLI cases live in test_role_registry.py.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_role_gate.py`."""
import contextlib
import copy
import io
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import gate_coord  # noqa: E402
import role_ctx  # noqa: E402
import role_gate  # noqa: E402
import roles  # noqa: E402
import spawn_gate_check  # noqa: E402

REG = json.loads((HERE / "roles.json").read_text(encoding="utf-8"))
for _n, _r in REG["roles"].items():  # the deploy fills the models; here each role has its own, three share the top one
    _r["model"] = "p/top" if _n in ("architect", "product", "designer") else f"p/{_n}"
REG["budget_mode"] = "warn"
# the deploy's setup sets each role's mode and budget.week: pin the ones the cases read
REG["roles"]["builder"].update(mode="on", budget={**REG["roles"]["builder"]["budget"], "week": 1200})
REG["roles"]["integrator"]["mode"] = "on"  # solo deploys it off
for _n in ("designer", "pregroomer"):
    REG["roles"][_n]["mode"] = "on-request"
TOP = "p/top#max"
ASK = 'Asked: the owner 2026-12-03 10:05 "get the designer on it"'
ASKED = ASK + "\nYou are the designer."
YES = 'Owner yes: "ok, start the architect on the parity map"'
NEEDS = 'Needs its context: "the parity map it built is the input"'
SPLIT = [{"n": 1, "role": "designer", "model": "p/mid", "kind": "visual", "words": "visuals on the mid model"},
         {"n": 2, "role": "designer", "model": "p/top", "kind": "content", "words": "thinking on the top one"},
         {"n": 3, "role": "builder", "model": "p/mid", "kind": None, "words": "builders on mid from now"},
         {"n": 4, "role": "helper", "model": "p/top", "kind": None, "words": "this lookup on the top model"}]
TAUGHT = [("L3", "Visual work runs on the mid model."), ("coordinator#3", "Before a spawn: worth it, the right role")]
FRESH = "fresh: a new batch, no warm session's context"
REUSE = "reuse: its ledger and the parity map it read"


class Facts:
    """What the database would say: the top-level coordinator `top` and product lead `prod`, the child `kid` of `top`,
    and other sessions by role, 7-day $ and the last turn's context (tokens; none when not given)."""
    def __init__(self, spend=None, sessions=None, now=1000, broken=False, taught=(), said=(), brief=(0, 5)):
        self.week, self.size, self.broken, self.brief = spend, now, broken, brief
        self.taught, self.said = list(taught), list(said)
        self.sessions = {"top": ("coordinator", 0), "prod": ("product", 0), "kid": ("builder", 0), **(sessions or {})}

    def may(self, *a):
        return roles.may(*a, log=lambda _line: None)

    def spend(self):
        if self.week is None:
            raise role_gate.NoData("no database")
        return self.week

    def parent(self, sid):
        if self.broken:
            raise RuntimeError("database locked")
        return {"top": (True, None), "prod": (True, None), "kid": (True, "top")}.get(sid, (sid in self.sessions, None))

    def role(self, sid):
        return self.sessions.get(sid, (None, 0))[0]

    def spent(self, sid, days):
        return self.sessions.get(sid, (None, 0))[1]

    def context(self, sid):
        return (self.sessions.get(sid, ()) + (None, None, None))[2]

    def now_size(self):
        return "/main/.work/coordinator-now.md", self.size

    def lessons(self, act, role):
        return self.taught if act == "spawn" else []

    def words(self, role):
        return [w for w in self.said if w["role"] == role]

    def brief_read(self, sid):  # (the last compaction, the newest read of the brief after it); None: no brief here
        return None if self.brief is None else list(self.brief)


def call(agent, session=None, caller="kid", prompt="You are a builder lane.", model=None):
    return {"agent": agent, "session": session, "caller": caller, "prompt": prompt, "model": model}


def reg_with(**top):
    reg = copy.deepcopy(REG)
    reg.update(top)
    return reg


OVER = {"builder": {"runs": 9, "api": 0.0, "list": 1300.0}}
OFF = reg_with(roles={**REG["roles"], "builder": {**REG["roles"]["builder"], "mode": "off"}})
OWN = ("You review one batch. Read docs/workflow/reviewer-brief.md and follow it exactly (read-only until your "
       "verdict). Hard limits: no push.")
CASES = [  # (id, reg, call, facts, decision, a word of the line, a part of the logged facts)
    ("general fresh", REG, call("general"), Facts(), "refuse (general)", "general is no role", {}),
    ("general resumed", REG, call("general", "ses_old"), Facts(sessions={"ses_old": ("general", 0)}), "pass", "", {}),
    ("a resume of an id no session has", REG, call("builder", "ses_d8645bd"), Facts(), "refuse (resume-id)",
     "flow.py sid", {"session": "ses_d8645bd", "known": False}),  # a shortened id fails only after the call
    ("a non-role fresh", REG, call("explore"), Facts(), "pass", "", {}),
    ("a role fresh", REG, call("builder"), Facts(), "pass", "", {"role": "builder", "mode": "on"}),
    ("may: off", OFF, call("builder"), Facts(), "refuse (may)", "builder is off", {"mode": "off", "asked": None}),
    ("may: on-request unasked", REG, call("designer", prompt="You are the designer."), Facts(), "refuse (may)",
     "Asked:", {"role": "designer", "mode": "on-request", "asked": None}),
    ("may: on-request asked", REG, call("designer", prompt=ASKED), Facts(), "pass", "", {"asked": ASK}),
    ("may: a resume is judged by its session's role", REG, call("helper", "ses_d", prompt="go on"),
     Facts(sessions={"ses_d": ("designer", 1.0)}), "refuse (may)", "designer is on-request", {"role": "designer"}),
    ("may: budget block", reg_with(budget_mode="block"), call("builder"), Facts(spend=OVER), "refuse (may)",
     "over budget", {"week": [1300.0, 1200]}),
    ("may: budget block, no database", reg_with(budget_mode="block"), call("builder"), Facts(), "skip (no database)",
     "", {"role": "builder"}),
    ("may: budget warn", REG, call("builder"), Facts(spend=OVER), "pass", "", {}),
    ("resume-cap: over its run", REG, call("architect", "ses_a"), Facts(sessions={"ses_a": ("architect", 94.6)}),
     "refuse (resume-cap)", "pointer brief", {"session": "ses_a", "spent": [94.6, 40]}),
    ("resume-cap: under its run", REG, call("architect", "ses_a"), Facts(sessions={"ses_a": ("architect", 39.0)}),
     "pass", "", {"spent": [39.0, 40]}),
    ("resume-cap: no cap on a builder", REG, call("builder", "ses_b"), Facts(sessions={"ses_b": ("builder", 94.6)}),
     "pass", "", {}),
    ("ctx-cap: a warm architect under its ceiling", REG, call("architect", "ses_a", caller="top",
     prompt=f"{REUSE}\ngo on"), Facts(sessions={"ses_a": ("architect", 1.0, 90000)}), "pass", "", {"ctx": [90000, 100000]}),
    ("ctx-cap: an architect over its ceiling", REG, call("architect", "ses_a", caller="top",
     prompt=f"{REUSE}\nnext job"),
     Facts(sessions={"ses_a": ("architect", 1.0, 156000)}), "refuse (ctx-cap)", "fresh session with a pointer brief",
     {"session": "ses_a", "role": "architect", "ctx": [156000, 100000], "needs": None}),
    ("ctx-cap: over, the job needs its context", REG, call("architect", "ses_a", caller="top", prompt=f"{REUSE}\ngo on\n{NEEDS}"),
     Facts(sessions={"ses_a": ("architect", 1.0, 130000)}), "pass", "", {"ctx": [130000, 100000], "needs": NEEDS}),
    ("ctx-cap: past the retire, a reason is not enough", REG,
     call("architect", "ses_a", caller="top", prompt=f"{REUSE}\ngo on\n{NEEDS}"),
     Facts(sessions={"ses_a": ("architect", 1.0, 280000)}),
     "refuse (ctx-cap)", "past its 140k retire", {"ctx": [280000, 100000], "retire": 140000, "yes": None}),
    ("ctx-cap: past the retire on the owner's yes", REG, call("architect", "ses_a", caller="top", prompt=f"{REUSE}\ngo on\n{YES}"),
     Facts(sessions={"ses_a": ("architect", 1.0, 156000)}), "pass", "", {"retire": 140000, "yes": YES}),
    ("ctx-cap: a builder over its ceiling", REG, call("builder", "ses_b"),
     Facts(sessions={"ses_b": ("builder", 1.0, 130000)}), "refuse (ctx-cap)", "builder session ses_b is at 130k",
     {"ctx": [130000, 125000]}),
    ("ctx-cap: an integrator under its own, wider ceiling", REG, call("integrator", "ses_i"),
     Facts(sessions={"ses_i": ("integrator", 1.0, 140000)}), "pass", "", {"ctx": [140000, 150000]}),
    ("ctx-cap: an architect at its ceiling", REG, call("architect", "ses_a", caller="top",
     prompt=f"{REUSE}\ngo on"), Facts(sessions={"ses_a": ("architect", 1.0, 100000)}), "pass", "", {"ctx": [100000, 100000]}),
    ("ctx-cap: over, the placeholder is no reason", REG,
     call("architect", "ses_a", caller="top", prompt=f'{REUSE}\ngo on\nNeeds its context: "<why>"'),
     Facts(sessions={"ses_a": ("architect", 1.0, 130000)}), "refuse (ctx-cap)", "over its 100k ceiling",
     {"needs": None}),
    ("ctx-cap: a fresh call has no context", REG, call("architect", caller="kid"), Facts(), "pass", "", {}),
    ("checkpoint: top caller, big", REG, call("builder", caller="top", prompt=FRESH), Facts(now=75800), "refuse (checkpoint)",
     "/main/.work/coordinator-now.md is 75800 B", {"size": [75800, 40960]}),
    ("checkpoint: top caller, at the cap", REG, call("builder", caller="top", prompt=FRESH), Facts(now=40960), "pass", "",
     {"size": [40960, 40960]}),
    ("checkpoint: child caller, big", REG, call("builder", caller="kid"), Facts(now=75800), "pass", "", {}),
    ("checkpoint: top product lead, big", REG, call("pregroomer", caller="prod", prompt=ASKED), Facts(now=75800),
     "pass", "", {}),
    ("model-tier: a dear model on a helper", REG, call("helper", model=TOP), Facts(), "refuse (model-tier)",
     "helper on p/top#max is a dearer role's model (architect, designer, product)", {"model": TOP, "asked": None}),
    ("model-tier: on an ask", REG, call("helper", model=TOP, prompt=ASKED), Facts(), "pass", "",
     {"model": TOP, "asked": ASK}),
    ("model-tier: on its own role", REG, call("architect", model=TOP), Facts(), "pass", "", {}),
    ("model-tier: a cheaper model on a dear role", REG, call("architect", model="p/helper"), Facts(), "pass", "", {}),
    ("model-tier: a model no role has", REG, call("helper", model="p/else"), Facts(), "pass", "", {}),
    ("model-tier: a resume over the tier's smallest run", REG, call("helper", "ses_h", model=TOP, prompt=ASKED),
     Facts(sessions={"ses_h": ("helper", 30.0)}), "refuse (model-tier)", "pointer brief", {"spent": [30.0, 25]}),
    ("model-tier: a resume under it", REG, call("helper", "ses_h", model=TOP), Facts(sessions={"ses_h": ("helper", 9)}),
     "pass", "", {"spent": [9, 25]}),
    ("reviewer-limits: told no commits", REG, call("reviewer", prompt="Review x.\nHard limits: read only; no commits."),
     Facts(), "refuse (reviewer-limits)", "'no push' only", {"limits": ["read only", "no commits"]}),
    ("reviewer-limits: resumed, told so", REG, call("helper", "ses_r", prompt="go on, read-only"),
     Facts(sessions={"ses_r": ("reviewer", 1.0)}), "refuse (reviewer-limits)", "finish commits",
     {"limits": ["read-only"]}),
    ("reviewer-limits: a review outside this repo has no finish to commit", REG,
     call("reviewer", prompt="Outside this repo: the vault at /x\nNo commit, no push."), Facts(), "pass", "", {}),
    ("reviewer-limits: the kit's own prompt passes", REG, call("reviewer", prompt=OWN), Facts(), "pass", "",
     {"limits": []}),
    ("reviewer-limits: a helper may be read only", REG, call("helper", prompt="read only; no commits"), Facts(),
     "pass", "", {}),
    ("plan-yes: the coordinator's fresh architect, no yes", REG, call("architect", caller="top", prompt="Map it."),
     Facts(), "refuse (plan-yes)", 'Owner yes: "', {"yes": None}),
    ("plan-yes: the word unquoted", REG, call("plan-review", caller="top", prompt='The owner said yes.\nOwner yes: ""'),
     Facts(), "refuse (plan-yes)",
     'the `Owner yes:` line must hold the quote alone, nothing after the closing quote (`Owner yes: ""`)', {"yes": None}),
    ("plan-yes: single quotes", REG, call("product", caller="top", prompt="Owner yes: 'go ahead'"), Facts(),
     "refuse (plan-yes)", "nothing after the closing quote (`Owner yes: 'go ahead'`)", {"yes": None}),
    *((f"plan-yes: {r}, text after the quote", REG,
       call(r, caller="top", prompt='Owner yes: "go ahead" (2026-12-16, chat)'), Facts(), "refuse (plan-yes)",
       'put any date or source on the next line', {"yes": None}) for r in ("architect", "product", "pregroomer",
                                                                           "plan-review")),
    ("plan-yes: the yes quoted", REG, call("product", caller="top", prompt=f"Pass 4.\n  {YES}\n{FRESH}"), Facts(), "pass", "",
     {"yes": YES}),
    ("plan-yes: the yes is the on-request pregroomer's ask too", REG,
     call("pregroomer", caller="top", prompt=f"{YES}\n{FRESH}"),
     Facts(), "pass", "", {"yes": YES, "asked": YES}),
    ("plan-yes: a follow-up to the warm session", REG,
     call("architect", "ses_a", caller="top", prompt=f"{REUSE}\ngo on"),
     Facts(sessions={"ses_a": ("architect", 1.0)}), "pass", "", {}),
    ("plan-yes: a child's planning spawn", REG, call("plan-review", caller="kid"), Facts(), "pass", "", {}),
    *((f"plan-yes: the coordinator's fresh {r}: no planning role", REG, call(r, caller="top", prompt=FRESH), Facts(),
       "pass", "", {})
      for r in ("reviewer", "integrator", "librarian")),
    ("owner-word: a role split by kind, the prompt names none", REG, call("designer", prompt=ASKED), Facts(said=SPLIT),
     "refuse (owner-word)", "split designer by kind of work (content: p/top; visual: p/mid)",
     {"kinds": ["content", "visual"], "kind": None}),
    ("owner-word: the kind on its model", REG, call("designer", prompt=f"{ASKED}\nKind: visual", model="p/mid#low"),
     Facts(said=SPLIT), "pass", "", {"word": {"n": 1, "want": "p/mid", "got": "p/mid", "kind": "visual"}}),
    ("owner-word: the kind on the registry's model", REG, call("designer", prompt=f"{ASKED}\nKind: visual"),
     Facts(said=SPLIT), "refuse (owner-word)", 'but the owner said p/mid for visual: "visuals on the mid model"',
     {"word": {"n": 1, "want": "p/mid", "got": "p/top", "kind": "visual"}}),
    ("owner-word: a kind no word names runs on the registry's", REG, call("designer", prompt=f"{ASKED}\nKind: other"),
     Facts(said=SPLIT), "pass", "", {}),
    ("owner-word: a word with no kind holds each spawn", REG, call("builder"), Facts(said=SPLIT), "refuse (owner-word)",
     "roles.py set builder model=p/mid", {"word": {"n": 3, "want": "p/mid", "got": "p/builder", "kind": None}}),
    ("owner-word: a resume with no model is not judged", REG, call("designer", "ses_d", prompt=ASKED),
     Facts(sessions={"ses_d": ("designer", 1.0)}, said=SPLIT), "pass", "", {}),
    ("model-tier: the owner gave the role that model", REG, call("helper", model=TOP), Facts(said=SPLIT), "pass", "",
     {"word": {"n": 4, "want": "p/top", "got": "p/top", "kind": None}}),
    ("lessons: the coordinator's spawn names none", REG, call("designer", caller="top", prompt=f"{ASKED}\n{FRESH}"),
     Facts(taught=TAUGHT), "refuse (lessons)", 'names 0 of the 2 lessons of a designer spawn; missing: L3 "Visual work',
     {"lessons": [["L3", "coordinator#3"], []]}),
    ("lessons: one named of two", REG, call("designer", caller="top", prompt=f"{ASKED}\n{FRESH}\nLessons: L3"),
     Facts(taught=TAUGHT), "refuse (lessons)", "`Lessons: L3, coordinator#3`", {"lessons": [["L3", "coordinator#3"], ["L3"]]}),
    ("lessons: each named", REG, call("designer", caller="top", prompt=f"{ASKED}\n{FRESH}\n Lessons: coordinator#3, L3."),
     Facts(taught=TAUGHT), "pass", "", {"lessons": [["L3", "coordinator#3"], ["L3", "coordinator#3"]]}),
    ("lessons: a child's spawn is not the coordinator's", REG, call("helper", caller="kid"), Facts(taught=TAUGHT), "pass",
     "", {}),
    ("lessons: none for this spawn", REG, call("builder", caller="top", prompt=FRESH), Facts(), "pass", "", {}),
    ("spawn-line: the coordinator's follow-up with no reuse: line", REG, call("builder", "ses_b", caller="top",
     prompt="go on"), Facts(sessions={"ses_b": ("builder", 1.0)}), "refuse (spawn-line)",
     "a follow-up to ses_b with no `reuse:` line", {"line": None}),
    ("spawn-line: a follow-up that says fresh:", REG, call("builder", "ses_b", caller="top", prompt=FRESH),
     Facts(sessions={"ses_b": ("builder", 1.0)}), "refuse (spawn-line)", "`reuse: <the context it needs>`",
     {"line": None}),
    ("spawn-line: a follow-up that names its reuse", REG, call("builder", "ses_b", caller="top", prompt=REUSE),
     Facts(sessions={"ses_b": ("builder", 1.0)}), "pass", "", {"line": REUSE}),
    ("spawn-line: the coordinator's fresh spawn with no fresh: line", REG, call("builder", caller="top",
     prompt=f"Build it.\n{REUSE}"), Facts(), "refuse (spawn-line)", "a fresh builder with no `fresh:` line",
     {"line": None}),
    ("spawn-line: a fresh spawn that says why", REG, call("builder", caller="top", prompt=f"Build it.\n  {FRESH}"),
     Facts(), "pass", "", {"line": FRESH}),
    ("spawn-line: a child's follow-up", REG, call("helper", "ses_h", caller="kid", prompt="go on"),
     Facts(sessions={"ses_h": ("helper", 1.0)}), "pass", "", {}),
    ("start-read: none since the last compaction", REG, call("builder", caller="top", prompt=FRESH),
     Facts(brief=(500, None)), "refuse (start-read)", "no read of docs/workflow/coordinator.md since its last "
     "compaction", {"brief": [500, None]}),
    ("start-read: none since the start", REG, call("builder", caller="top", prompt=FRESH), Facts(brief=(0, None)),
     "refuse (start-read)", "since its start", {"brief": [0, None]}),
    ("start-read: read after the compaction", REG, call("builder", caller="top", prompt=FRESH),
     Facts(brief=(500, 600)), "pass", "", {"brief": [500, 600]}),
    ("start-read: no brief in this tree", REG, call("builder", caller="top", prompt=FRESH), Facts(brief=None),
     "pass", "", {}),
    ("start-read: a child's spawn", REG, call("helper", caller="kid"), Facts(brief=(500, None)), "pass", "", {}),
    ("a crash lets it through, loud", REG, call("builder", caller="top"), Facts(broken=True),
     "ERROR (crash: RuntimeError: database locked)", "", {}),
]


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_each_rule_refuses_and_its_twin_passes(self):
        for name, reg, c, facts, decision, word, fact in CASES:
            with self.subTest(name):
                code, line, got, seen = role_gate.gate(reg, c, facts)
                self.assertEqual(got, decision)
                self.assertEqual(code, 1 if decision.startswith("refuse") else 0)
                work = self.tmp / name.replace(" ", "-").replace(":", "").replace("'", "")
                role_gate.log_line(work, c, got, seen)  # the judge re-reads the facts as logged, not as held
                logged = role_gate.records(work, time.time())
                self.assertEqual([(r["decision"], r["facts"]) for r in logged], [(got.split(" ")[0].lower(), seen)])
                if code:
                    self.assertTrue(line.startswith("gate: ") and "; fix: " in line and "\n" not in line, line)
                    kind = "resume" if c["session"] else "fresh"
                    self.assertIs(role_gate.right(decision[len("refuse ("):-1], c["agent"], kind, logged[0]["facts"]),
                                  True)
                self.assertIn(word, line)
                self.assertLessEqual(fact.items(), seen.items(), seen)

    def test_the_rules_are_one_table(self):
        self.assertEqual([r[0] for r in role_gate.RULES], ["resume-id", "general", "plan-yes", "spawn-line",
                                                          "start-read", "may", "owner-word", "resume-cap", "ctx-cap",
                                                          "checkpoint", "model-tier", "reviewer-limits", "lessons"])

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

    def test_the_coordinators_stock_prompts_pass_the_gate_and_fail_without_their_fresh_line(self):
        """Each prompt docs/PROMPTS.md gives the coordinator to send passes the gate as its fresh spawn, after the
        brief's read; without its `fresh:` line it is refused (`spawn-line`). The owner's yes and ask lines are the
        coordinator's to add (plan-yes, may)."""
        text = (HERE.parents[1] / "docs" / "PROMPTS.md").read_text(encoding="utf-8")
        fences = re.findall(r"```text\n(.*?)\n```", text, re.S)
        stock = {"You are executor": "builder", "You review one batch": "reviewer",
                 "You are the integrator": "integrator",
                 "You are the architect": "architect", "You are the librarian": "librarian"}
        sent = [(agent, f) for f in fences for start, agent in stock.items() if f.startswith(start)]
        self.assertEqual(sorted({a for a, _ in sent}), sorted(stock.values()))
        for agent, prompt in sent:
            with self.subTest(agent):
                for body, want in ((prompt, "pass"),
                                   ("\n".join(ln for ln in prompt.splitlines() if not ln.startswith("fresh:")),
                                    "refuse (spawn-line)")):
                    got = role_gate.gate(REG, call(agent, caller="top", prompt=f"{body}\n{YES}\n{ASK}"), Facts())[2]
                    self.assertEqual(got, want, body)

    def test_the_kits_reviewer_prompts_pass_the_limits(self):
        """The reviewer prompt the coordinator pastes (docs/PROMPTS.md) never trips its own gate."""
        if not (HERE.parents[1] / "docs/workflow/lane-brief.md").is_file():
            self.skipTest("solo: no coordinator, no pasted reviewer prompt")
        text = (HERE.parents[1] / "docs" / "PROMPTS.md").read_text(encoding="utf-8")
        reviewer = [ln for ln in text.splitlines() if ln.startswith("You review one batch")]
        self.assertTrue(reviewer)
        for ln in reviewer:
            self.assertEqual(role_gate.LIMITS.findall(ln), [], ln)

    def test_stats_rejudge_each_refusal_by_its_fact_and_count_a_pass_within_15_min(self):
        """A refusal whose logged fact is on the pass side of its cap, or whose prompt held its pass line, is wrong (keep
        0); a refusal the same caller and
        agent got past within 15 min is friction. An old line with no fact is unjudged."""
        (self.tmp / "telemetry").mkdir()
        (self.tmp / "telemetry" / "spawn-gate.log").write_text(LOG, encoding="utf-8")
        got = role_gate.stats(self.tmp, time.mktime(time.strptime("2026-12-03 12:00", "%Y-%m-%d %H:%M")))
        self.assertEqual(got["counts"], {"pass": 2, "refuse": 13, "skip": 1, "error": 1})
        self.assertEqual(got["rules"], {"checkpoint": {"refused": 3, "wrong": 2, "unjudged": 0, "friction": 1},
                                        "resume-cap": {"refused": 1, "wrong": 0, "unjudged": 0, "friction": 0},
                                        "general": {"refused": 1, "wrong": 0, "unjudged": 0, "friction": 0},
                                        "may": {"refused": 2, "wrong": 1, "unjudged": 1, "friction": 0},
                                        "model-tier": {"refused": 1, "wrong": 1, "unjudged": 0, "friction": 0},
                                        "ctx-cap": {"refused": 3, "wrong": 1, "unjudged": 0, "friction": 0},
                                        "lessons": {"refused": 1, "wrong": 1, "unjudged": 0, "friction": 0},
                                        "owner-word": {"refused": 1, "wrong": 0, "unjudged": 0, "friction": 0}})
        text = role_gate.stats_text(got)
        self.assertIn("2 passed, 13 refused, 1 skipped, 1 ERROR", text)
        self.assertIn("refused  wrong  unjudged  passed within 15 min", text)


class Check(unittest.TestCase):
    """`roles.py gate --check` on the shipped files: the plugin sends `--model` (run through node when it is on
    PATH) and the capped roles set `cap_resume`; the twin with both missing refuses with each fix."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def check(self, reg_path, root, node=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = spawn_gate_check.main(reg_path, root, node)
        return code, out.getvalue()

    def test_the_shipped_registry_caps_the_planning_roles_resumes(self):
        shipped = json.loads((HERE / "roles.json").read_text(encoding="utf-8"))["roles"]
        self.assertEqual({r: shipped[r]["budget"].get("cap_resume") for r in spawn_gate_check.CAPPED},
                         dict.fromkeys(spawn_gate_check.CAPPED, True))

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

    def test_the_shipped_plugin_and_registry_pass(self):
        code, out = self.check(HERE / "roles.json", HERE.parents[1])
        self.assertEqual(code, 0, out)
        self.assertIn("cap_resume: architect true, product true, designer true", out)
        if shutil.which("node"):
            self.assertIn("sends --model (run through node)", out)

    def test_a_missing_setting_refuses_with_its_fix(self):
        plugin = spawn_gate_check.plugin_of(HERE.parents[1]).read_text(encoding="utf-8")
        line = '        if (e.input?.model) args.push("--model", String(e.input.model))\n'
        self.assertEqual(plugin.count(line), 1)
        (self.tmp / ".opencode" / "plugins").mkdir(parents=True)
        (self.tmp / ".opencode" / "plugins" / "spawn-gate.js").write_text(plugin.replace(line, ""), encoding="utf-8")
        reg = copy.deepcopy(json.loads((HERE / "roles.json").read_text(encoding="utf-8")))
        del reg["roles"]["designer"]["budget"]["cap_resume"]
        reg["roles"]["product"]["budget"]["cap_resume"] = False  # a choice, not a miss
        (self.tmp / "roles.json").write_text(json.dumps(reg), encoding="utf-8")
        for how, node in (("run", None), ("read", "")):
            if how == "run" and not shutil.which("node"):
                continue
            with self.subTest(how):
                code, out = self.check(self.tmp / "roles.json", self.tmp, node)
                self.assertEqual(code, 1)
                self.assertEqual([ln.split(";")[0] for ln in out.splitlines()], [
                    "gate check: spawn-gate.js " + ("called roles.py gate without --model p/probe#check"
                                                    if how == "run" else "never sends --model"),
                    "gate check: designer has no budget.cap_resume in tools/work/roles.json, so its resumes are "
                    "never capped"])
                self.assertIn('fix: add `if (e.input?.model) args.push("--model"', out)
                self.assertIn("roles.py set designer budget.cap_resume=true", out)

    def test_check_with_more_words_still_checks(self):
        """`gate --check x` fell through to the per-call gate, which crashed on the missing `--prompt-file`, logged
        `ERROR` and exited 0 with no line: a check that silently passed."""
        for args in (["--check"], ["--check", "x"], ["x", "--check"]):
            with self.subTest(args=args):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = role_gate.run(HERE / "roles.json", args, self.tmp / "none.db", HERE.parents[1], {})
                self.assertIn("cap_resume: architect true, product true, designer true", out.getvalue())
                self.assertEqual(code, 0, out.getvalue())


LOG = """2026-12-03 10:00 top builder fresh refuse (checkpoint) {"size": [75802, 20480]}
2026-12-03 10:05 top builder fresh pass {"size": [19000, 20480]}
2026-12-03 10:01 top helper fresh refuse (checkpoint) {"size": [19000, 20480]}
2026-12-03 10:00 kid architect resume refuse (resume-cap) {"spent": [94.6, 40]}
2026-12-03 10:30 kid architect resume pass
2026-12-03 10:02 kid general fresh refuse (general)
2026-12-03 10:03 kid helper fresh refuse (may)
2026-12-03 10:03 kid helper fresh skip (no python)
2026-12-03 10:04 kid helper fresh ERROR (exit 1: RuntimeError: boom {x})
2026-12-03 10:06 top builder fresh refuse (checkpoint) {"size": [20480, 20480]}
2026-12-03 10:07 kid designer fresh refuse (may) {"mode": "on-request", "asked": "Asked: the owner now \\"go\\""}
2026-12-03 10:08 kid helper fresh refuse (model-tier) {"model": "p/top", "asked": "Asked: the owner now \\"go\\""}
2026-12-03 10:09 top architect resume refuse (ctx-cap) {"ctx": [156000, 100000], "needs": null}
2026-12-03 10:09 top builder resume refuse (ctx-cap) {"ctx": [130000, 125000], "needs": "Needs its context: \\"x\\""}
2026-12-03 10:10 top architect resume refuse (ctx-cap) {"ctx": [280000, 100000], "retire": 140000, "needs": "x", "yes": null}
2026-12-03 10:11 top designer fresh refuse (lessons) {"lessons": [["L3"], ["L3"]]}
2026-12-03 10:12 top designer fresh refuse (owner-word) {"kinds": ["visual"], "kind": null}
2026-11-01 10:00 kid general fresh refuse (general)
"""


if __name__ == "__main__":
    unittest.main()
