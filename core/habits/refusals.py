"""Guards that refuse wrongly. A rule that is passed soon after, again and again, shuts nothing or names the wrong way out."""
import json
from datetime import datetime

import common

SOON = 15  # minutes
LEAST, SHARE = 5, 0.5  # a rule is over the line with so many refusals, and so large a part of them passed soon


def rules(since):
    """([{"rule", "times", "soon", "chats", "roles", "over"}], the time of the first line, lines that cannot be read)."""
    text = common.read(common.work() / "kit" / "refused.jsonl") or ""
    out, first, bad = {}, None, 0
    for line in filter(str.strip, text.splitlines()):
        try:
            row = json.loads(line)
            at, rule, passed = datetime.fromisoformat(row["at"]).timestamp() * 1000, row["rule"], row["passed_after"]
            soon = passed is not None and passed <= SOON
        except (ValueError, KeyError, TypeError):
            bad += 1
            continue
        first = min(first or at, at)
        if at >= since:
            one = out.setdefault(rule, {"rule": rule, "times": 0, "soon": 0, "chats": set(), "roles": set()})
            one["times"] += 1
            one["soon"] += soon
            one["chats"].add(row.get("session"))
            one["roles"].add(row.get("role") or "none")
    for one in out.values():
        one["over"] = one["times"] >= LEAST and one["soon"] >= SHARE * one["times"]
    return sorted(out.values(), key=lambda x: (-x["over"], -x["soon"], -x["times"], x["rule"])), first, bad
