"""`tools/work/role_gate.py`: the check every `subagent` call passes (`roles.py gate`, run by the plugin
`.opencode/plugins/spawn-gate.js`). One case per rule, each with its passing twin and the fact it logs; the re-judged
refusals and the 15-minute friction (`--stats`). Elsewhere: the CLI cases in test_role_registry.py, a session's
context and retire (role_ctx.py) in test_role_ctx.py, `gate --check` in test_spawn_gate_check.py.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_role_gate.py`."""
import copy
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
import role_rounds  # noqa: E402
import roles  # noqa: E402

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
    def __init__(self, spend=None, sessions=None, now=1000, broken=False, taught=(), said=(), brief=(0, 5),
                 work=None, kids=None, free=50.0):
        self.free = free
        self.week, self.size, self.broken, self.brief, self.kids = spend, now, broken, brief, kids or {}
        self.taught, self.said, self.dir = list(taught), list(said), work or Path("/no/such/.work")
        self.sessions = {"top": ("coordinator", 0), "prod": ("product", 0), "kid": ("builder", 0), **(sessions or {})}

    def may(self, *a):
        return roles.may(*a, log=lambda _line: None)

    def free_gb(self):  # GB; None: the machine does not say
        return self.free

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

    def work(self):
        return self.dir

    def now_size(self):
        return "/main/.work/coordinator-now.md", self.size

    def lessons(self, act, role):
        return self.taught if act == "spawn" else []

    def words(self, role):
        return [w for w in self.said if w["role"] == role]

    def child_model(self, sid):  # a pi child's recorded model ("": its role's); None: no pi child
        return self.kids.get(sid)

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
    ("memory: a fresh agent under 5 GB", REG, call("builder"), Facts(free=4.99), "refuse (memory)",
     "4.9 GB of memory free, under 5", {"free_gb": [4.9, 5]}),
    ("memory: enough", REG, call("builder"), Facts(free=5.0), "pass", "", {"free_gb": [5.0, 5]}),
    ("memory: a message to an agent", REG, call("builder", "kid"), Facts(free=1.0), "pass", "", {}),
    ("memory: not said", REG, call("builder"), Facts(free=None), "pass", "", {}),
    ("memory: the owner's own limit", reg_with(min_free_gb=0), call("builder"), Facts(free=1.0), "pass", "", {}),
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
    # review3 N1: a pi follow-up with no model runs on its child's recorded model (subagent.ts), else on roles.json's
    ("owner-word: a pi follow-up on its child's word model", REG, call("builder", "ses_p"),
     Facts(sessions={"ses_p": ("builder", 1.0)}, said=SPLIT, kids={"ses_p": "p/mid#low"}), "pass", "",
     {"word": {"n": 3, "want": "p/mid", "got": "p/mid", "kind": None}}),
    ("owner-word: a pi follow-up of a child started on roles.json's", REG, call("builder", "ses_p"),
     Facts(sessions={"ses_p": ("builder", 1.0)}, said=SPLIT, kids={"ses_p": ""}), "refuse (owner-word)",
     "pass `model=p/mid`", {"word": {"n": 3, "want": "p/mid", "got": "p/builder", "kind": None}}),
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
    ("start-read: waived by owner", REG, call("builder", caller="top", prompt=f'{FRESH}\nWaive start-read: "waive"'),
     Facts(brief=(500, None)), "pass", "", {"brief": [500, None], "waive": 'Waive start-read: "waive"'}),
    ("start-read: placeholder waiver refused", REG,
     call("builder", caller="top", prompt=f'{FRESH}\nWaive start-read: "<their words>"'),
     Facts(brief=(500, None)), "refuse (start-read)", "Waive start-read:", {"brief": [500, None], "waive": None}),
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
                                                          "checkpoint", "model-tier", "reviewer-limits", "lessons",
                                                          "rounds", "memory"])

    def test_a_fresh_review_past_its_rounds_goes_to_the_owner(self):
        # kit trials: 11 plan-review rounds on one pass, a 4th code review round (role_rounds.py)
        work = self.tmp / ".work"
        (work / "plan" / "p1").mkdir(parents=True)
        (work / "b1").mkdir()
        more = '\nMore rounds: "one more"'
        for agent, prompt, files, decision in [
            ("plan-review", "Asked: x\nReview the pass .work/plan/p1/.", ["plan-review.md"], "pass"),
            ("plan-review", "Asked: x\nReview the pass .work/plan/p1/.", ["plan-review-2.md"], "refuse (rounds)"),
            ("plan-review", "Asked: x\nReview the pass .work/plan/p1/." + more, [], "pass"),
            ("plan-review", "Asked: x\nReview the pass .work/plan/p2/.", [], "pass"),
            ("reviewer", "READY FOR REVIEW b1 base=a head=b", ["review.md", "review-2.md"], "pass"),
            ("reviewer", "Review .work/b1/review-3.md's delta.", ["review-3.md"], "refuse (rounds)"),
            ("reviewer", "READY FOR REVIEW `b1` base=a head=b" + more, [], "pass"),
            ("reviewer", "READY FOR REVIEW b9 base=a head=b", [], "pass"),
            # fixes-5 review: a brief citing an earlier batch's reviews is the named batch's first round
            ("reviewer", "READY FOR REVIEW b9 base=a head=b\nAs in .work/b1/review-3.md.", [], "pass"),
        ]:
            for f in files:
                folder = work / "plan" / "p1" if agent == "plan-review" else work / "b1"
                (folder / f).write_text("- **Verdict:** `CHANGES NEEDED` (1 major)\n", encoding="utf-8")
            with self.subTest(agent=agent, prompt=prompt):
                code, line, got, seen = role_gate.gate(REG, call(agent, prompt=prompt), Facts(work=work))
                self.assertEqual(got, decision, line)
                if code:
                    self.assertIn("More rounds:", line)
                    self.assertIs(role_gate.right("rounds", agent, "fresh", seen), True)
        (work / "b1" / "review-4.md").write_text("- **Verdict:** `GREEN`\n", encoding="utf-8")
        self.assertEqual(role_rounds.rounds(work, "reviewer", ".work/b1/")[1], 3)  # a green verdict is no round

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
