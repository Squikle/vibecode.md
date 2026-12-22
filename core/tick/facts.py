"""What a rule may look at: every batch as `branch.state` gives it, and beside them the sessions, `main`, the roles and
what the tick did so far. Reads only."""
import shutil
import time
from datetime import datetime

import common
from branch import state

QUIET_S = 15 * 60  # a session that owes something and stands still this long is reminded, then its batch stopped
HELD_S = 15 * 60  # "not now" is told after this long
SETTLE_S = 60  # a gate or a ship started again shows in the records after a moment
PASS = ("GREEN", "KNOWN-RED")
TABLE = common.HERE / "roles" / "roles.json"


class Batches(list):
    """`acts`, `stopped`: from state.json. `sessions`: {id: session}. `roles`: {name: its entry}. `trouble`: {what: why
    it cannot be read}, and `away` the reason why no session is woken now. `gap`: the first tick after the machine slept
    or the tick was dead."""

    def __init__(self, record, now, gap=False):
        super().__init__()
        self.now, self.gap = now, gap
        self.acts, self.stopped = record["acts"], record["stopped"]
        self.engine, self.sessions, self.roles, self.trouble, self.away = None, {}, {}, {}, None
        self.main, self.main_head = {}, None


def look(record, now, gap=False):
    """The sessions first: when a record cannot be read, `batches` raises and the coordinator can still be told."""
    b = Batches(record, now, gap)
    try:
        b.engine = common.engine()
        b.sessions = {s["id"]: s for s in b.engine.sessions()}
    except Exception as e:  # the coding tool is closed or restarts: no failure of any batch
        b.trouble["sessions"] = f"the sessions cannot be read: {e}"
    try:
        b.roles = roles()
    except Exception as e:  # without them no coordinator is known, and "no roles" would start no reviewer in silence
        b.trouble["roles"] = f"the table of roles cannot be used: {e}"
    b.away = next(iter(b.trouble.values()), None)
    return b


def fill(b):
    b.extend(state.batches(b.now))
    b.main = state.main()
    b.main_head = git("rev-parse", "refs/heads/main").stdout.strip()
    return b


def git(*args):
    return common.run(["git", *args], 60, cwd=common.main_checkout())


def contains(new, old):
    """`old` lies in `new`."""
    return new == old or git("merge-base", "--is-ancestor", old, new).returncode == 0


def seconds(iso):
    return datetime.fromisoformat(iso).timestamp()


def iso(at=None):
    return datetime.fromtimestamp(time.time() if at is None else at).isoformat(timespec="seconds")


def clock(at, now):
    """The time of day, with its date when that is another day than `now`'s."""
    return at[11:16] if at[:10] == iso(now)[:10] else f"{at[:10]} {at[11:16]}"


def roles():
    """{name: entry}: the kit's, and those a project adds. What a project says of a kit's role is its model and its bans:
    nothing that is asked for here."""
    out = {}
    for path, table in ((common.main_checkout() / ".kit" / "kit.json", common.settings()["roles"]),
                        (TABLE, (common.read(TABLE) or {}).get("roles"))):
        if not isinstance(table, dict) or not all(isinstance(role, dict) for role in table.values()):
            common.refuse(f'{path} is missing, or has no "roles" by name', "put that file right")
        out |= table
    if not any(role.get("default") for role in out.values()):
        common.refuse(f'no role in {TABLE} has "default": true', "put that file right")
    return out


def free_gb():
    return shutil.disk_usage(common.main_tree()).free / 1e9


def coordinator(b):
    """The newest open session of the default role that the owner started, or None."""
    names = [name for name, role in b.roles.items() if role.get("default")]
    found = [s for s in b.sessions.values() if s["role"] in names and not s["ours"] and not s["closed"]]
    return max(found, key=lambda s: s["updated"])["id"] if found else None


def quiet_since(b, x):
    """Since when the role that owes batch `x` its next step stands still; None while it works or waits on a command of
    its own. A step it owes only since a moment ago counts from then, and so does a message the tick sent it."""
    if not x["owes"]:
        return None
    woken = [act["at"] for key, act in b.acts.items() if act["done"] and key.split(":")[0] in ("route", "start", "idle")
             and key.split(":")[1:3] == [x["id"], x["mark"]]]
    since = max(map(seconds, [x["since"], *woken]))
    session = b.sessions.get(b.engine.session_id(x["owes"][0], x["id"]))
    if not session or session["closed"]:
        return since
    if session["busy"] or session["waits"] or not session["idle_since"]:
        return None
    return max(since, seconds(session["idle_since"]))


def after_owner(b, sid):
    """(the owner's newest message, the agent's messages after it) of the last day, or (None, [])."""
    said = b.engine.messages(sid, iso(b.now - 86400))
    at = max((i for i, m in enumerate(said) if m["who"] == "owner"), default=None)
    return (None, []) if at is None else (said[at], [m for m in said[at + 1:] if m["who"] == "agent"])


def owner_stopped(b, x):
    """The newest prompt of the session is the owner's, and they stopped the answer: they know that it stands still."""
    sid = b.engine.session_id(x["owes"][0], x["id"])
    if sid not in b.sessions:
        return False
    prompts = [m for m in b.engine.messages(sid, iso(b.now - 86400)) if m["who"] != "agent"]
    return bool(prompts) and prompts[-1]["who"] == "owner" and any(m["aborted"] for m in after_owner(b, sid)[1])


def reds(result):
    """The new red tests of a gate's result, one red on two machines once, and the logs to read."""
    parts = [p for p in (result or {}).get("parts", []) if p.get("new") or p.get("rc")]
    logs = [str(common.main_tree() / p["log"]) for p in parts if p.get("log")]  # an absolute log stays as it is
    return list(dict.fromkeys(t["id"] for p in parts for t in p.get("new") or [])), logs


def settled(b, key):
    """The act of this key was done, long enough ago for the records to show what came of it."""
    act = b.acts.get(key)
    return bool(act) and act["done"] and b.now - seconds(act["at"]) >= SETTLE_S


def record(path):
    """A record under `.work`, {} when there is none or it cannot be read: one bad file must not end the tick."""
    try:
        return common.read(common.work() / path) or {}
    except common.Refused:
        return {}


def main_trouble(b):
    """What stops `main` now: [(kind, mark, why, message)], the newest gate's trouble first."""
    m, out, ask = b.main, [], "Decide: kit batch main"
    if m["stop"]:  # nothing else is known then
        why = m["stop"]["why"]
        return [("record", "unread", why, f"main stopped: {why}. Merges wait until kit check main has written it anew")]
    if m["lost"] and settled(b, f"regate:main:{m['head']}"):
        line = record("kit/main-gate.json").get("line") or "no result"
        why = f"its gate was lost twice at {m['head'][:8]}: {line}"
        out.append(("lost", m["head"], why, f"main stopped: {why}. {ask}"))
    for key, act in b.acts.items():
        rule, name, mark = key.split(":")[:3]
        if name == "main" and rule in ("ship", "regate") and not act["done"] and act["tries"] >= 2 \
                and mark in (b.main_head, m["head"], m["covered"]):
            why = f"kit check main failed twice: {act['what']}"
            out.append(("check", mark, why, f"main stopped: {why}. {ask}"))
    if m["red"]:
        tests = reds(record(f"ci/{m['red'][:8]}.json"))[0]
        why = f"main is red at {m['red'][:8]}: {some(tests) or 'see its gate line'}"
        out.append(("red", m["red"], why,
                    f"{why}. Merges wait. Start a fix batch from main; it merges by itself once green"))
    if m["ship_error"] and not m["running"] and settled(b, f"ship:main:{m['covered']}:push"):
        why = f"it passed at {m['covered'][:8]}, but its ship failed twice: {m['ship_error']}"
        out.append(("ship", m["covered"], why, f"main stopped: {why}. {ask}"))
    return out


def may_merge(b, x):
    """While `main` is red only a batch that holds the red commit goes in: its own green gate is the proof of the fix.
    While `main`'s record cannot be read nobody knows whether it is red: nothing does."""
    red = b.main["red"]
    return x["state"] == "mergeable" and not b.main["stop"] and (not red or contains(x["head"], red))


def at_mark(x, rule, mark):
    """The key speaks of the batch as it stands. That of its start has no commit yet, also once the lane stands."""
    return mark == x["mark"] or rule == "open"


def held(b):
    """What "not now" holds up: {the breaker's key: (since when, the message)}. All merges are one."""
    by_id, merges, out = {x["id"]: x for x in b}, [], {}
    for key, act in b.acts.items():
        rule, name, mark = key.split(":")[:3]
        x = by_id.get(name)
        if act["done"] or not act["not_now"] or (b.main["running"] if name == "main" else not x or
                x["state"] != act["state"] or not at_mark(x, rule, mark) or rule == "merge" and not may_merge(b, x)):
            continue
        if rule == "merge":
            merges.append((act["not_now"], act["what"]))
        else:
            out[f"breaker:{name}:{mark}:not-now-{rule}"] = act["not_now"], (
                f"The rule {rule} waits for {name} since {clock(act['not_now'], b.now)}: {act['what']}. It goes through by "
                "itself once that is free")
    if merges:
        since, why = min(merges)
        out["breaker:main:-:not-now"] = since, (
            f"main cannot take {len(merges)} batch{'es' * (len(merges) > 1)} since {clock(since, b.now)}: {why}. Have its session "
            "commit it; discard nothing. The merge then goes through by itself")
    return out


def some(names, most=5):
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")
