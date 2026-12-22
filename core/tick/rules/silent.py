"""A message of the owner that a stopped session left with no reply: one reminder, then a line on their page.

A message by code does not end their turn. A question to them is a reply. Nothing is said while the session works."""
from tick import facts

RULE = "silent"
STILL_S = 2 * 60
REMIND_S = 60 * 60


def look(batches, engine, now):
    out = []
    for s in batches.sessions.values():
        if s["ours"] or s["parent"] or s["closed"] or s["busy"] or not s["idle_since"] \
                or now - facts.seconds(s["idle_since"]) < STILL_S:
            continue
        his, after = facts.after_owner(batches, s["id"])
        if not his or now - facts.seconds(his["at"]) < STILL_S \
                or any(m["text"].strip() or any("question" in t for t in m["tools"]) for m in after):
            continue
        key, at = f"silent:{s['id']}:{his['id']}", facts.clock(his["at"], now)
        failed = next((m["failed"] for m in reversed(after) if m["failed"]), None) or s["failed"]
        stopped = any(m["aborted"] for m in after)
        told = batches.acts.get(key)
        if not (failed or stopped) and not (told and (told["done"] or told["tries"] >= 2)) and now - facts.seconds(his["at"]) <= REMIND_S:
            out.append({"key": key, "what": f"reminded of the message at {at}",
                        "act": ("send", s["id"], f"The owner's message at {at} got no reply. Answer it now.")})
        elif not told or not told["done"] or now - facts.seconds(told["at"]) >= STILL_S:
            why = failed or ("the answer was stopped" if stopped else "the session ended its turn with no text")
            out.append({"key": f"{key}:page", "what": f"No reply to your message of {at} in {s['title']}: {why}", "act": None})
    return out
