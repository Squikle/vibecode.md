"""`roles.py gate`: what every `subagent` call passes, fresh or resumed. The plugin `.opencode/plugins/spawn-gate.js`
runs it before the call; only exit 1 with the gate's one line, `gate: <why>; fix: <what>`, fails the call.

python3 -I -X utf8 tools/work/roles.py gate --agent <a> [--session <id>] [--caller <id>] [--model <m>] --prompt-file <f>
python3 -I -X utf8 tools/work/roles.py gate --stats      7 days: per rule its refusals, the wrong ones and the friction
python3 -I -X utf8 tools/work/roles.py gate --check      the plugin sends `--model` and each capped role sets
    `cap_resume`; exit 1 with the fix for each missing one (spawn_gate_check.py)

The rules are one table, `RULES`, checked in order; the first refusal wins. A resume is judged by its session's role (a
typed agent name could hide it). Each rule logs the facts it checked (a size, a spend, a mode, the `Asked:` line) and
has a judge that re-reads a logged refusal from those facts: `--stats` counts the wrong ones and the refusals the same
caller and agent got past within FRICTION_MIN minutes. A rule that needs the session database and finds none is a
`skip`; a crash is an `ERROR`; both let the call through (a broken gate never stops the work). Every decision is one
line in the main tree's `.work/telemetry/spawn-gate.log`:
`<date> <time> <caller> <agent> fresh|resume <decision> [<facts as JSON>]`.
"""
import json
import pathlib
import re
import sys
import time

import pi_sessions
import role_ctx
import role_data
import role_rounds
from lessons import j_lessons, of_act, r_lessons
from owner_words import j_word, of_role, r_owner_word
from role_ctx import DOC as RESUME_DOC, RESUME_DAYS, j_ctx, r_ctx_cap, r_resume_cap, yes_line
import spawn_gate_check

NOW_CAP = 40960  # B: the coordinator's checkpoint `.work/coordinator-now.md`, read whole at each start and pushed
# whole into each compaction (core-keep.js); 20480 until the owner softened it (2026-12-16)
ASKED = re.compile(r"(?m)^[ \t]*(Asked:[ \t]*\S.*?)[ \t]*\r?$")  # an on-request role's ask, quoted in the prompt
YES = role_ctx.YES  # the owner's quoted yes to a spawn, `Owner yes: "<their words>"`
YES_LINE = re.compile(r"(?m)^[ \t]*(Owner yes:[^\r\n]*?)[ \t]*\r?$")  # an `Owner yes:` line of any shape
PLANNING = ("architect", "product", "pregroomer", "plan-review")  # a fresh one by the coordinator is the owner's call
LIMITS = re.compile(r"\bno commits?\b|\bread[- ]only\b(?! until)", re.I)  # a reviewer's limits that forbid its
# finish's commits; the brief's own "read-only until your verdict" passes
OUTSIDE = re.compile(r"(?m)^[ \t]*Outside this repo:[ \t]*\S")  # a review of another repo: no finish here
FRICTION_MIN = 15  # a refusal the same caller and agent got past within this many minutes is friction
LOG = pathlib.Path("telemetry") / "spawn-gate.log"


class NoData(Exception):
    """A rule needs the session database and there is none."""


class Facts:
    """What the session database says, read only when a rule asks; `may` is `roles.py may`'s judgement."""
    def __init__(self, db_path, root, may):
        self.db_path, self.root, self.may, self._db, self._main_work = db_path, pathlib.Path(root), may, None, None

    def db(self):
        if self._db is None:
            try:
                self._db = role_data.connect(self.db_path)
            except SystemExit as e:
                raise NoData("no database") from e
        return self._db

    def spend(self):
        """This week's spend by role (pi's sessions too); NoData without a database and with no pi session."""
        try:
            return role_data.week_spend(self.db())
        except NoData:
            if spent := role_data.week_spend(None, work=role_data.main_work(self.root)):
                return spent
            raise

    def _row(self, sid):
        return self.db().execute("select parent_id, agent, title from session_v2 where id = ?", (sid,)).fetchone()

    def _pi(self, sid):  # a pi child: its record in `.work/pi-children` (pi has no session database)
        if not sid:
            return None
        if self._main_work is None:  # one git call per gate run
            self._main_work = role_data.main_work(self.root)
        return pi_sessions.record(self._main_work, sid)

    def parent(self, sid):
        """(known, parent id): whether the database (or pi's record) holds `sid`, and its parent."""
        if rec := self._pi(sid):
            return True, rec.get("parent")
        row = self._row(sid) if sid else None
        return (row is not None, row[0] if row else None)

    def role(self, sid):
        if rec := self._pi(sid):
            return rec.get("role")
        row = self._row(sid)
        return role_data.role_of(row[1], role_data.first_user(self.db(), sid), row[2]) if row else None

    def spent(self, sid, days):
        s = role_data.message_spend(self.db(), (time.time() - days * 86400) * 1000, {sid}).get(sid, {})
        return s.get("api", 0.0) + s.get("list", 0.0)

    def context(self, sid):
        return role_ctx.last_context(self.db(), sid)

    def work(self):
        return role_data.main_work(self.root)

    def now_size(self):
        p = role_data.main_work(self.root) / "coordinator-now.md"
        return str(p).replace("\\", "/"), p.stat().st_size if p.is_file() else 0

    def lessons(self, act, role):  # [(id, text)] tagged for that act and role (lessons.py)
        return of_act(self.root, act, role)

    def words(self, role):  # the owner's words held for that role (owner_words.py)
        return of_role(role_data.main_work(self.root), role)


def asked_line(prompt):
    m = ASKED.search(prompt or "")
    return m.group(1) if m else None


def by_coordinator(c, facts):
    """The caller is a top-level session of the coordinator's role (no database: NoData, a skip)."""
    known, parent = facts.parent(c["caller"])
    return known and not parent and facts.role(c["caller"]) == "coordinator"


def role_of_call(c, facts):
    """A resume is judged by its session's role; a fresh call by its agent."""
    return (facts.role(c["session"]) if c["session"] else None) or c["agent"]


def base_model(m):
    return (m or "").split("#")[0].strip().lower()


def r_resume_id(reg, c, facts, seen):
    """A resume names a session the database holds: a shortened or stale id fails `Subagent session not found` only
    after the call (in the source project, 4 of 19 failed calls in a day). No database: NoData, a skip."""
    if not c["session"] or facts.parent(c["session"])[0]:
        return None
    seen.update(session=c["session"], known=False)
    return (f"no session {c['session']} in the database (a shortened or stale id)",
            "resume with the full sessionID (team tier: `flow.py sid <prefix>` names it), else spawn fresh")


def r_general(reg, c, facts, seen):
    """A fresh spawn is never `general`: it runs with no role's permissions or budget. A resume keeps its agent, so an
    older `general` session still resumes."""
    if c["session"] or c["agent"] != "general":
        return None
    return "general is no role", "spawn the role's own agent by name (`roles.py show` lists them; a big read: `helper`)"


def r_plan_yes(reg, c, facts, seen):
    """The coordinator starts a planning role (PLANNING) fresh only on the owner's yes, quoted from its session on a
    line `Owner yes: "<their words>"`. A follow-up by `sessionID` to the session WARM and under its context ceiling
    passes (ctx-cap judges the ceiling): its cache holds the context. A child's spawn is not the coordinator's."""
    if c["session"] or c["agent"] not in PLANNING or not by_coordinator(c, facts):
        return None
    seen["yes"] = yes_line(c["prompt"])
    if seen["yes"]:
        return None
    if bad := YES_LINE.search(c["prompt"] or ""):
        return (f"the `Owner yes:` line must hold the quote alone, nothing after the closing quote (`{bad[1]}`)",
                'write `Owner yes: "<their words>"` alone on its line and put any date or source on the next line')
    return (f"a fresh {c['agent']} with no yes of the owner's", "quote their yes from this session on a line "
            '`Owner yes: "<their words>"` (attended: ask them first); a follow-up goes to the same-role session, WARM '
            "and under its context ceiling, by `sessionID` (docs/workflow/coordinator-core.md)")


def r_may(reg, c, facts, seen):
    """`roles.py may` would refuse: the role is off, on-request without an `Asked:` (or `Owner yes:`) line in the
    prompt, or over its week's budget while `budget_mode` is `block` (the spend is read only then)."""
    role = role_of_call(c, facts)
    r = reg["roles"].get(role)
    if r is None:
        return None
    seen.update(role=role, mode=r["mode"], asked=asked_line(c["prompt"]) or yes_line(c["prompt"]))
    week, missing = None, None
    if reg.get("budget_mode", "block") == "block" and r["mode"] != "off":
        try:
            week = facts.spend()
        except NoData as e:
            missing = e  # the mode still refuses; a pass without the budget is a `skip`
    if week is not None:
        s = week.get(role, {"api": 0.0, "list": 0.0})
        seen["week"] = [round(s["api"] + s["list"], 4), r["budget"]["week"]]
    code, why = facts.may(reg, role, bool(seen["asked"]), week)
    if code != 1:
        if missing:
            raise missing
        return None
    return {"off": (f"{role} is off", f"ask the owner; `roles.py set {role} mode=on` turns it on"),
            "on-request": (f"{role} is on-request and the prompt has no `Asked:` line",
                           "only on the owner's or the product lead's ask: quote it in the prompt on a line "
                           '`Asked: <who> <when> "<words>"`')}.get(
        r["mode"], (why.split(": ask")[0], "ask the owner before another"))


def r_checkpoint(reg, c, facts, seen):
    """The coordinator (a top-level caller of that role) spawns only while its checkpoint stays under NOW_CAP.
    Another top-level session (the product lead, the owner's own) never reads that file, so it passes."""
    if not by_coordinator(c, facts):
        return None
    path, size = facts.now_size()
    seen["size"] = [size, NOW_CAP]
    if size <= NOW_CAP:
        return None
    return (f"{path} is {size} B, over {NOW_CAP} B",
            f"trim {path} under {NOW_CAP} B (done parts to an archive with a pointer), then spawn again")


def r_model_tier(reg, c, facts, seen):
    """A `--model` the registry gives only to roles dearer per run (`budget.run`) than the call's own makes it their
    call, whatever agent carries it (a `helper` on the architect's model). Fresh: only on an `Asked:` line; resumed:
    only under the smallest `budget.run` of those roles. A role the registry gives that model passes: its own rules
    hold. No `--model`, or one no role has: nothing to judge."""
    model = base_model(c.get("model"))
    tier = {n: r for n, r in reg["roles"].items() if model and base_model(r.get("model")) == model}
    if not tier:
        return None
    role = role_of_call(c, facts)
    cap = min(r["budget"]["run"] for r in tier.values())
    if role in tier or reg["roles"].get(role, {}).get("budget", {}).get("run", 0) >= cap:
        return None
    if any(base_model(w["model"]) == model for w in facts.words(role)):  # the owner gave the role this model
        return None
    seen["model"] = c["model"]
    if c["session"]:
        usd = facts.spent(c["session"], RESUME_DAYS)
        seen.update(session=c["session"], spent=[round(usd, 4), cap])
        if usd <= cap:
            return None
        return (f"{c['agent']} session {c['session']} on {c['model']} spent ${usd:.1f} in {RESUME_DAYS} days, over "
                f"the smallest run of its roles ${cap:g}", f"start a fresh session with a pointer brief ({RESUME_DOC})")
    seen["asked"] = asked_line(c["prompt"])
    if seen["asked"]:
        return None
    return (f"{c['agent']} on {c['model']} is a dearer role's model ({', '.join(sorted(tier))})",
            "spawn that role's own agent, drop `model`, or quote the ask on a line `Asked: <who> <when> \"<words>\"`")


def r_reviewer_limits(reg, c, facts, seen):
    """A reviewer's prompt never says "no commits" or "read only": on a green verdict it commits its fixes and the
    finish (docs/workflow/reviewer-brief.md, "After the verdict"); a reviewer told otherwise leaves its finish undone.
    A review outside this repo (a line `Outside this repo: ...`) has no finish here, so it passes."""
    if role_of_call(c, facts) != "reviewer" or OUTSIDE.search(c["prompt"] or ""):
        return None
    seen["limits"] = [m.group(0) for m in LIMITS.finditer(c["prompt"] or "")]
    if not seen["limits"]:
        return None
    return (f"a reviewer told {' and '.join(repr(w) for w in seen['limits'])}, but its finish commits",
            "a reviewer's hard limit is 'no push' only: read-only until its verdict, then it commits its finish "
            "(docs/workflow/reviewer-brief.md)")


def over(pair, strict=True):
    return None if not pair else (pair[0] > pair[1] if strict else pair[0] >= pair[1])


def j_may(agent, kind, f):
    if "mode" not in f:
        return None
    return f["mode"] == "off" or (f["mode"] == "on-request" and not f.get("asked")) or bool(over(f.get("week"), False))


def j_model(agent, kind, f):
    if "model" not in f:
        return None
    return over(f.get("spent")) if kind == "resume" else not f.get("asked")


RULES = [  # (name, rule, judge: a logged refusal re-read from its facts; True right, False wrong, None no facts)
    ("resume-id", r_resume_id, lambda agent, kind, f: f["known"] is False if "known" in f else None),
    ("general", r_general, lambda agent, kind, f: agent == "general" and kind == "fresh"),
    ("plan-yes", r_plan_yes, lambda agent, kind, f: kind == "fresh" and not f["yes"] if "yes" in f else None),
    ("may", r_may, j_may),
    ("owner-word", r_owner_word, j_word),
    ("resume-cap", r_resume_cap, lambda agent, kind, f: over(f.get("spent"))),
    ("ctx-cap", r_ctx_cap, j_ctx),
    ("checkpoint", r_checkpoint, lambda agent, kind, f: over(f.get("size"))),
    ("model-tier", r_model_tier, j_model),
    ("reviewer-limits", r_reviewer_limits, lambda agent, kind, f: bool(f["limits"]) if "limits" in f else None),
    ("lessons", r_lessons, j_lessons),
    ("rounds", role_rounds.r_rounds,
     lambda agent, kind, f: f["rounds"][0] >= f["rounds"][1] and not f["more"] if "rounds" in f else None),
]


def right(rule, agent, kind, facts):
    judge = {name: j for name, _r, j in RULES}.get(rule)
    return judge(agent, kind, facts) if judge else None


def gate(reg, c, facts):
    """(code, line, decision, seen) for one call `c` (`agent`, `session` when it resumes, `caller`, `prompt`,
    `model`); `facts` answers what the database holds (`Facts`); `seen` holds the facts the rules checked."""
    skipped, seen = None, {}
    for name, rule, _judge in RULES:
        try:
            hit = rule(reg, c, facts, seen)
        except NoData as e:
            skipped = skipped or str(e)
            continue
        except Exception as e:  # noqa: BLE001  a broken gate never stops the work
            return 0, "", f"ERROR (crash: {crash(e)})", seen
        if hit:
            return 1, f"gate: {hit[0]}; fix: {hit[1]}", f"refuse ({name})", seen
    return 0, "", f"skip ({skipped})" if skipped else "pass", seen


def crash(e):
    return f"{type(e).__name__}: {' '.join(str(e).split())}"[:160]


def log_line(work, c, decision, seen, now=None):
    p = work / LOG
    p.parent.mkdir(parents=True, exist_ok=True)
    kind = "resume" if c.get("session") else "fresh"
    tail = f" {json.dumps(seen, ensure_ascii=False)}" if seen else ""
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(now))} {c.get('caller') or '-'} "
                f"{c.get('agent') or '-'} {kind} {decision}{tail}\n")


DECISION = re.compile(r"(\S+)(?: \(([^()]*)\))?(?: (\{.*\}))?\s*$")


def records(work, now, days=7):
    """The log's lines of the last `days` days: {t (s), caller, agent, kind, decision, why, facts}."""
    p, out = work / LOG, []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines() if p.is_file() else []:
        parts = line.split(" ", 5)
        try:
            t = time.mktime(time.strptime(" ".join(parts[:2]), "%Y-%m-%d %H:%M"))
        except (ValueError, IndexError):
            continue
        if now - t > days * 86400 or len(parts) < 6:
            continue
        m = DECISION.match(parts[5])
        try:
            facts = json.loads(m[3]) if m and m[3] else {}
        except ValueError:
            facts = {}
        out.append({"t": t, "caller": parts[2], "agent": parts[3], "kind": parts[4], "facts": facts,
                    "decision": parts[5].split(" ")[0].lower(), "why": m[2] if m else None})
    return out


def stats(work, now, days=7):
    """{counts: {pass, refuse, skip, error}, rules: {rule: {refused, wrong, unjudged, friction}}} over `days` days of
    the log: `wrong` a refusal its judge reads as on the pass side of its cap; `friction` a refusal the same caller and
    agent passed within FRICTION_MIN minutes after."""
    recs, rules = records(work, now, days), {}
    passes = [(r["caller"], r["agent"], r["t"]) for r in recs if r["decision"] == "pass"]
    for r in recs:
        if r["decision"] != "refuse":
            continue
        s = rules.setdefault(r["why"] or "?", {"refused": 0, "wrong": 0, "unjudged": 0, "friction": 0})
        s["refused"] += 1
        verdict = right(r["why"], r["agent"], r["kind"], r["facts"])
        if verdict is None:
            s["unjudged"] += 1
        elif not verdict:
            s["wrong"] += 1
        s["friction"] += any(p[:2] == (r["caller"], r["agent"]) and 0 <= p[2] - r["t"] <= FRICTION_MIN * 60
                             for p in passes)
    counts = {"pass": 0, "refuse": 0, "skip": 0, "error": 0}
    for r in recs:
        if r["decision"] in counts:
            counts[r["decision"]] += 1
    return {"counts": counts, "rules": rules}


def stats_text(s):
    n = s["counts"]
    rows = [f"spawn gate, 7 days: {n['pass']} passed, {n['refuse']} refused, {n['skip']} skipped, {n['error']} ERROR",
            f"{'rule':<15} refused  wrong  unjudged  passed within {FRICTION_MIN} min"]
    rows += [f"{k:<15} {r['refused']:>7}  {r['wrong']:>5}  {r['unjudged']:>8}  {r['friction']:>20}"
             for k, r in sorted(s["rules"].items())]
    return "\n".join(rows + ["wrong: its logged fact is on the pass side of the cap (keep 0); unjudged: no fact logged; "
                             "passed within: the same caller and agent got through after (friction)"])


def run(reg_path, args, db_path, root, may):
    """Prints the gate's line, exits 1 on a refusal, else 0; every decision logged, a failed log write never changes it."""
    work = role_data.main_work(root)
    if "--check" in args:  # an exact match let `--check x` fall through and pass silently
        return spawn_gate_check.main(reg_path, root)
    if "--stats" in args:
        print(stats_text(stats(work, time.time())))
        return 0
    c, seen = {"agent": None, "session": None, "caller": None, "model": None}, {}
    try:
        reg = json.loads(pathlib.Path(reg_path).read_text(encoding="utf-8"))
        for key in c:
            if f"--{key}" in args:
                c[key] = args[args.index(f"--{key}") + 1] or None
        c["prompt"] = pathlib.Path(args[args.index("--prompt-file") + 1]).read_text(encoding="utf-8", errors="replace")
        code, line, decision, seen = gate(reg, c, Facts(db_path, root, may))
    except Exception as e:  # noqa: BLE001
        code, line, decision = 0, "", f"ERROR (crash: {crash(e)})"
    try:
        log_line(work, c, decision, seen)
    except Exception as e:  # noqa: BLE001
        print(f"gate: ERROR (log: {crash(e)})", file=sys.stderr)
    if line:
        print(line)
    return code
