"""Every four hours `kit habits` looks what the agents waste, and once a day where the coordinator's own tokens went, not before its
chat is four hours old. It asks no model; the coordinator hears of findings only."""
from tick import facts

RULE = "habits"
EACH_S = 4 * 60 * 60


def look(batches, engine, now):
    sid = facts.coordinator(batches) if facts.has("habits") and not batches.away else None
    if not sid:
        return []
    old = (batches.sessions[sid].get("began") or "") <= facts.iso(now - EACH_S)
    return [{"key": f"{RULE}:-:{int(now // EACH_S)}", "what": "kit habits",
             "act": ("report", "What the agents waste, counted by the kit. Say which line is worth a change; a rule changes only on the owner's yes:", "habits")},
            *[{"key": f"{RULE}:-:{facts.iso(now)[:10]}:chat", "what": "kit habits chat",
             "act": ("report", f"Where the tokens of your own chat went (kit habits chat {sid} has all of it):", "habits", "chat", sid, "--finds")}] * old]
