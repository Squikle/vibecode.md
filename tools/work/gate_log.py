"""The spawn gate's decision log (`roles.py gate`, tools/work/role_gate.py): one line per decision in the main
tree's `.work/telemetry/spawn-gate.log`, read back for `roles.py gate --stats` (a week's refusals per rule,
the wrong ones by each rule's judge, and the friction) and for the heartbeat (`beat_lines.py`)."""
import json
import pathlib
import re
import time

FRICTION_MIN = 15  # a refusal the same caller and agent got past within this many minutes is friction
LOG = pathlib.Path("telemetry") / "spawn-gate.log"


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


def stats(work, now, right, days=7):
    """{counts: {pass, refuse, skip, error}, rules: {rule: {refused, wrong, unjudged, friction}}} over `days` days of
    the log: `wrong` a refusal its judge reads as on the pass side of its cap; `friction` a refusal the same caller and
    agent passed within FRICTION_MIN minutes after; `right(rule, agent, kind, facts)`: the judge."""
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
