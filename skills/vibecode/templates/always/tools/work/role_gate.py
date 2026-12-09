"""`roles.py gate`: what every `subagent` call passes, fresh or resumed. The plugin `.opencode/plugins/spawn-gate.js`
runs it before the call; only exit 1 with the gate's one line, `gate: <why>; fix: <what>`, fails the call.

python3 -I -X utf8 tools/work/roles.py gate --agent <a> [--session <id>] [--caller <id>] --prompt-file <f>
python3 -I -X utf8 tools/work/roles.py gate --stats      the last 7 days: passes, refusals per rule, skips, errors

The rules are one table, `RULES`, checked in order; the first refusal wins. A resume keeps its session's agent and
passes (it was gated when fresh). A rule that needs the session database and finds none is a `skip`; a crash is an
`ERROR`; both let the call through (a broken gate never stops the work). Every decision is one line in the main tree's
`.work/telemetry/spawn-gate.log`: `<date> <time> <caller> <agent> fresh|resume <decision> [<facts as JSON>]`.
"""
import json
import pathlib
import re
import sys
import time

import role_data

ASKED = re.compile(r"(?m)^[ \t]*(Asked:[ \t]*\S.*?)[ \t]*\r?$")  # an on-request role's ask, quoted in the prompt
LOG = pathlib.Path("telemetry") / "spawn-gate.log"


class NoData(Exception):
    """A rule needs the session database and there is none."""


def asked_line(prompt):
    m = ASKED.search(prompt or "")
    return m.group(1) if m else None


def r_general(reg, c, spend, may, seen):
    """A fresh spawn is never `general`: it runs with no role's permissions or budget. A resume keeps its agent."""
    if c["session"] or c["agent"] != "general":
        return None
    return "general is no role", "spawn the role's own agent by name (`roles.py show` lists them; a big read: `helper`)"


def r_may(reg, c, spend, may, seen):
    """`roles.py may` would refuse a fresh spawn: the role is off, on-request without an `Asked:` line in the prompt,
    or over its week's budget while `budget_mode` is `block` (the spend is read only then)."""
    r = reg["roles"].get(c["agent"])
    if c["session"] or r is None:
        return None
    seen.update(role=c["agent"], mode=r["mode"], asked=asked_line(c["prompt"]))
    week, missing = None, None
    if reg.get("budget_mode", "block") == "block" and r["mode"] != "off":
        try:
            week = spend()
        except NoData as e:
            missing = e  # the mode still refuses; a pass without the budget is a `skip`
    if week is not None:
        s = week.get(c["agent"], {"api": 0.0, "list": 0.0})
        seen["week"] = [round(s["api"] + s["list"], 4), r["budget"]["week"]]
    code, why = may(reg, c["agent"], bool(seen["asked"]), week)
    if code != 1:
        if missing:
            raise missing
        return None
    role = c["agent"]
    return {"off": (f"{role} is off", f"ask the owner; `roles.py set {role} mode=on` turns it on"),
            "on-request": (f"{role} is on-request and the prompt has no `Asked:` line",
                           "only on the owner's or the product lead's ask: quote it in the prompt on a line "
                           '`Asked: <who> <when> "<words>"`')}.get(
        r["mode"], (why.split(": ask")[0], "ask the owner before another"))


RULES = [("general", r_general), ("may", r_may)]


def gate(reg, c, spend, may):
    """(code, line, decision, seen) for one call `c` (`agent`, `session` when it resumes, `caller`, `prompt`); `spend()`
    is the week's spend by role or raises NoData; `seen` holds the facts the rules checked."""
    skipped, seen = None, {}
    for name, rule in RULES:
        try:
            hit = rule(reg, c, spend, may, seen)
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


def stats(work, now, days=7):
    """{"pass": n, "skip": n, "error": n, "refuse": {rule: n}} over the last `days` days of the log."""
    out = {"pass": 0, "skip": 0, "error": 0, "refuse": {}}
    p = work / LOG
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines() if p.is_file() else []:
        parts = line.split(" ", 6)
        try:
            t = time.mktime(time.strptime(" ".join(parts[:2]), "%Y-%m-%d %H:%M"))
        except (ValueError, IndexError):
            continue
        if now - t > days * 86400 or len(parts) < 6:
            continue
        word = parts[5].lower()
        if word == "refuse":
            m = re.match(r"\(([\w-]+)\)", parts[6] if len(parts) > 6 else "")
            rule = m[1] if m else "?"
            out["refuse"][rule] = out["refuse"].get(rule, 0) + 1
        elif word in out:
            out[word] += 1
    return out


def stats_text(s):
    refused = ", ".join(f"{k} {n}" for k, n in sorted(s["refuse"].items())) or "none"
    return f"spawn gate, 7 days: {s['pass']} passed, refused: {refused}; {s['skip']} skipped, {s['error']} ERROR"


def run(reg_path, args, db_path, root, may):
    """Prints the gate's line, exits 1 on a refusal, else 0; every decision logged, a failed log write never changes it."""
    work = role_data.main_work(root)
    if "--stats" in args:
        print(stats_text(stats(work, time.time())))
        return 0
    c, seen = {"agent": None, "session": None, "caller": None}, {}

    def spend():
        try:
            return role_data.week_spend(role_data.connect(db_path))
        except SystemExit as e:
            raise NoData("no database") from e

    try:
        reg = json.loads(pathlib.Path(reg_path).read_text(encoding="utf-8"))
        for key in c:
            if f"--{key}" in args:
                c[key] = args[args.index(f"--{key}") + 1] or None
        c["prompt"] = pathlib.Path(args[args.index("--prompt-file") + 1]).read_text(encoding="utf-8", errors="replace")
        code, line, decision, seen = gate(reg, c, spend, may)
    except Exception as e:  # noqa: BLE001
        code, line, decision = 0, "", f"ERROR (crash: {crash(e)})"
    try:
        log_line(work, c, decision, seen)
    except Exception as e:  # noqa: BLE001
        print(f"gate: ERROR (log: {crash(e)})", file=sys.stderr)
    if line:
        print(line)
    return code
