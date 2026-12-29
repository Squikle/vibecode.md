"""What a rule may look at: every batch as `branch.state` gives it, and beside them the sessions, `main`, the roles and
what the tick did so far. Reads only."""
import contextlib
import re
import shutil
import time
from datetime import datetime

import common
from branch import state
from find.mask import mask
from roles import roles
from view import ask

ENDED_S = 60  # a turn ended this long ago, and the step it owed is not done: nothing more comes of itself
QUIET_S = 15 * 60  # the same where that is not so sure: no session, a failed turn, the owner talks with it
WAITS_S = 70 * 60  # a command of its own that runs this long, as a server that was left running, is no work
HELD_S = 15 * 60  # "not now" is told after this long
GAP_S = 15 * 60  # no look for this long: the machine slept, or the tick was dead
REPEAT_S = 2 * 3600  # what still stands is told again after so long
QUIET = f'What still stands comes again every {REPEAT_S // 3600} hours. Seen to: kit watch quiet <key> --until <date> --why "<reason>"'
SETTLE_S = 60  # a gate or a ship started again shows in the records after a moment
PASS = ("GREEN", "KNOWN-RED")


class Batches(list):
    """`acts`, `stopped`: from state.json. `sessions`: {id: session}. `roles`: {name: its entry}. `trouble`: {what: why
    it cannot be read}, and `away` the reason why no session is woken now. `gap`: the first tick after the machine slept
    or the tick was dead. `asks`: the questions to the owner."""

    def __init__(self, record, now, gap=False):
        super().__init__()
        self.now, self.gap = now, gap
        self.acts, self.stopped = record["acts"], record["stopped"]
        self.engine, self.sessions, self.roles, self.trouble, self.away = None, {}, {}, {}, None
        self.main, self.main_head, self.asks = {}, None, []
        self.chat = False  # not looked up yet (`coordinator`)


def look(record, now, gap=False):
    """The sessions first: when a record cannot be read, `batches` raises and the coordinator can still be told."""
    b = Batches(record, now, gap)
    try:
        b.engine = common.engine()
        b.sessions = {s["id"]: s for s in b.engine.sessions()}
    except Exception as e:  # the coding tool is closed or restarts: no failure of any batch
        b.trouble["sessions"] = f"the sessions cannot be read: {e}"
    try:
        b.roles = roles.table(common.home())
    except Exception as e:  # `kit spawn` would refuse every session, and each batch would stop for it
        b.trouble["roles"] = f"the table of roles cannot be used: {e}"
        with contextlib.suppress(Exception):  # the kit's own, with no project's: the coordinator is to hear of it
            b.roles = roles.table(common.HERE)
    b.away = next(iter(b.trouble.values()), None)
    return b


def fill(b):
    b.extend(state.batches(b.now))
    b.main = state.main()
    b.main_head = git("rev-parse", "refs/heads/main").stdout.strip()
    b.asks = record("kit/asks.json")
    return b


def git(*args):
    return common.run(["git", *args], 60, cwd=common.main_checkout())


def contains(new, old):
    """`old` lies in `new`."""
    return new == old or git("merge-base", "--is-ancestor", old, new).returncode == 0


def seconds(iso):
    at = datetime.fromisoformat(iso)
    return min(at, datetime(3000, 1, 1, tzinfo=at.tzinfo)).timestamp()  # it fails on Windows for a later year


def iso(at=None):
    return datetime.fromtimestamp(time.time() if at is None else at).isoformat(timespec="seconds")


def clock(at, now):
    """The time of day, with its date when that is another day than `now`'s."""
    return at[11:16] if at[:10] == iso(now)[:10] else f"{at[:10]} {at[11:16]}"


def free_gb():
    return shutil.disk_usage(common.home()).free / 1e9


def talks(b):
    """The open sessions of the default role that the owner started, of the last day."""
    names = [name for name, role in b.roles.items() if role.get("default")]
    return [s for s in b.sessions.values() if s["role"] in names and not s["ours"] and not s["closed"]]


def coordinator(b):
    """The open session of the default role that the owner started and wrote to last, or None. Looked up once a tick."""
    if b.chat is not False:
        return b.chat
    b.chat = (ask.talks_in(b.engine, talks(b)) or {}).get("id")
    return b.chat


def waited(b, x):
    """(when it ends, did its time run out, its mark in a key) of the last wait for the owner's answer (`kit ask --wait`) of the
    session that owes batch `x` its next step; None: it never waited. A session that is gone waits for nothing."""
    sid = b.engine.session_id(x["owes"][0], x["id"]) if x["owes"] and b.engine else None
    wait, session = ask.wait_of(b.asks, sid, {y["id"]: y for y in b}), b.sessions.get(sid)
    if not wait:
        return None
    ends = seconds(wait["ends"].isoformat())
    gone = ends > b.now and (not session or session["closed"])
    return 0 if gone else ends, wait["ran_out"] and not gone, re.sub(r"\D", "", wait["until"])


def reminder(b, x, state):
    """The key of its one reminder. After a wait for the owner, and after an answer that came since the hand-in, there is one more:
    what came before counts no longer."""
    wait, new = waited(b, x), x["unheard"]
    return f"idle:{x['id']}:{x['mark']}:{state}" + (f":{wait[2]}" if wait else "") + (f":ask{max(a['n'] for a in new)}" if new else "")
def there(b, sid):
    """The session, when its chat is open: only then does the clock write to it, for a message opens a closed one again. Not from
    `b.sessions`: those are of the last day."""
    at = b.engine.who(sid) if b.engine and sid else None
    return at if at and not at["closed"] else None


def quiet_since(b, x):
    """Since when the role that owes batch `x` its next step stands still; None while it works, or waits on a command of
    its own or for the owner's answer. A step it owes only since a moment ago counts from then, and so do a message the tick
    sent it, not one to another role, and the end of such a wait."""
    if not x["owes"]:
        return None
    wait = waited(b, x)
    if wait and wait[0] > b.now:
        return None
    woken = [act["at"] for key, act in b.acts.items() if act["done"] and key.split(":")[1:3] == [x["id"], x["mark"]] and woke(key) == x["owes"][0]]
    since = max([*map(seconds, [x["since"], *woken]), wait[0] if wait else 0])
    session = b.sessions.get(b.engine.session_id(x["owes"][0], x["id"]))
    if not session or session["closed"]:
        return since
    idle = session["idle_since"]
    if session["busy"] or not idle or session["waits"] and b.now - seconds(idle) < WAITS_S \
            or any(s["parent"] == session["id"] and s["busy"] for s in b.sessions.values()):
        return None
    return max(since, seconds(idle))


def woke(key):
    """The role that the act of this key set to work, or None."""
    rule, _, _, what, *_ = [*key.split(":"), ""]
    return {"route": "builder", "start": what, "idle": state.OWES.get(what, (None,))[0]}.get(rule)


def stands_still(b, x):
    """Who owes batch `x` its next step is not at work, and nothing says that it will be."""
    since = quiet_since(b, x)
    if not since or b.now - since < ENDED_S or owner_stopped(b, x):
        return False
    if (wait := waited(b, x)) and wait[1] and since == wait[0]:  # nobody answered in time, and nobody told it
        return True
    sid = b.engine.session_id(x["owes"][0], x["id"])
    session = b.sessions.get(sid)
    ended = session and not session["closed"] and not session["failed"] and since == seconds(session["idle_since"])
    # Stopped by the owner and still here: they resumed it, so it goes on at once.
    return b.now - since >= QUIET_S or bool(ended) and (bool(session["stopped"]) or _asked_by(b, sid) != "owner")


def after_owner(b, sid):
    """(the owner's newest message, the agent's messages after it) of the last day, or (None, [])."""
    said = b.engine.messages(sid, iso(b.now - 86400))
    at = max((i for i, m in enumerate(said) if m["who"] == "owner"), default=None)
    return (None, []) if at is None else (said[at], [m for m in said[at + 1:] if m["who"] == "agent"])


def owner_stopped(b, x):
    """The owner pressed stop in the session that owes batch `x` its next step, and `kit tick resume` did not come since."""
    session, act = owing(b, x), b.acts.get(f"breaker:{x['id']}:{x['mark']}:owner") or {}
    return bool(session and session["stopped"]) and not (
        act.get("resumed") and seconds(act["at"]) >= seconds(session["stopped"]))


def owing(b, x):
    """The session of the role that owes batch `x` its next step, or would if it were not stopped; None: not listed."""
    role = state.OWES.get(x["below"], (None,))[0]
    return b.sessions.get(b.engine.session_id(role, x["id"])) if role and b.engine else None


def red(x):
    """The kind of a red gate in a key, with its process: `kit check` runs another one at the same commit."""
    return f"red:{(x['gate'] or {}).get('pid') or '-'}"


def _asked_by(b, sid):
    """Who wrote the newest prompt of the last day: `owner`, `code` or None."""
    return next((m["who"] for m in reversed(b.engine.messages(sid, iso(b.now - 86400))) if m["who"] != "agent"), None)


def reds(result):
    """The new red tests of a gate's result, one red on two machines once, and the logs to read."""
    parts = [p for p in (result or {}).get("parts", []) if p.get("new") or p.get("rc")]
    logs = [str(common.home() / p["log"]) for p in parts if p.get("log")]  # an absolute log stays as it is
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


def has(part):
    """This kit has that part: one that is not there yet is not called."""
    return (common.HERE / part / "cli.py").is_file()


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
                and mark in (b.main_head, m["head"], m["covered"]) and (m["behind"] or ":pull:" not in key):
            why = f"{'the server moved on, kit pull' if ':pull:' in key else 'kit check main'} failed twice: {act['what']}"
            out.append(("check", mark, why, f"main stopped: {why}. {ask}"))
    if m["red"]:
        tests = reds(record(f"ci/{m['red'][:8]}.json"))[0]
        done = record("kit/main-gate.json").get("done") or []
        times = sum(g["head"] == m["red"] and g["verdict"] not in PASS for g in done)  # red once more is told once more
        why = f"main is red at {m['red'][:8]}: {some(tests) or 'see its gate line'}"
        out.append((f"red:{times}", m["red"], why,
                    f"{why}. Merges wait. Start a fix batch from main; it merges by itself once reviewed and green"))
    if m["ship_error"] and not m["running"] and settled(b, f"ship:main:{m['covered']}:push"):
        why = f"it passed at {m['covered'][:8]}, but its ship did not finish, tried twice: {m['ship_error']}"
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
                x["state"] != act["state"] or not at_mark(x, rule, mark) or rule == "merge" and x["state"] != "merged" and not may_merge(b, x)):
            continue
        if rule == "merge" and x["state"] != "merged":
            merges.append((act["not_now"], act["what"]))
        else:
            out[f"breaker:{name}:{mark}:not-now-{rule}"] = act["not_now"], (
                f"The rule {rule} waits for {name} since {clock(act['not_now'], b.now)}: {act['what']}. It goes through by "
                "itself once that is free")
    if merges:
        since, why = min(merges)
        commit = not any(x in why for x in ("git is at work", "only line ends differ"))  # "Only": there are edits beside
        out["breaker:main:-:not-now"] = since, (
            f"main cannot take {len(merges)} batch{'es' * (len(merges) > 1)} since {clock(since, b.now)}: {why}. "
            f"{'Uncommitted work: ask whoever wrote it to commit it. An open merge or conflict: whoever began it ends it, else the owner. Discard nothing. ' * commit}The merge then goes through by itself")
    return out


def plain(text):
    """Words that are not the kit's, as a file's name or the last line of a log, for a message: on one line, without what looks like a password."""
    return " ".join("".join(x if x.isprintable() else " " for x in mask(text)).split())


def some(names, most=5):
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")
