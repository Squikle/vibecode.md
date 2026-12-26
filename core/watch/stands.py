"""Work that stands still although nothing failed: no merge for hours, a free place and a job for it, an agent that says nothing,
what `breaker` stopped, and what did not follow `main`, when nobody took it up."""
import contextlib
import importlib.util

import common
from branch import state
from tick import facts, run
from tick.rules import moved
from watch.eyes import Unknown
from watch.locks import wrote
from watch.machine import DISK_GB

DROUGHT_S, DROUGHT_JOBS = 2 * 3600, 2
SLOT_S = 15 * 60
CHAT_S = 12 * 60  # the coding tool waits 10 for a call; well inside the hour that a model remembers a chat for a tenth of the price
STAGES = {"mergeable": "", "checking": "", "gate-lost": "its tests broke off", "conflict": "it clashes with main",
          "changes": "its review asks for changes", "red": "its tests are red", "building": "it is being built"}  # the nearest to done first
BEHIND = {"failed": "app-failed", "error": "notes-broken", "left": "notes-left"}  # by the last word of the key in `moved`


def no_merge(w):
    """Counted from the last merge, but not from before two jobs were there, nor from before the machine woke."""
    going = sorted((x for x in w.b if x["state"] in STAGES), key=_begun)
    if len(going) < DROUGHT_JOBS:
        return []
    last = max([_last_merge(), *(facts.seconds(x["merged"]["at"]) for x in w.b if x["merged"])])
    since, mark, old = max(last, _begun(going[DROUGHT_JOBS - 1]), w.awake), str(int(last)), w.was.get("no-merge")
    if old and old["mark"] == mark:
        since = old["since"]
    elif w.now - since < DROUGHT_S:
        return []
    order = list(STAGES)
    near = min(going, key=lambda x: (order.index(x["state"]), bool(x["review_owed"]), facts.seconds(x["since"])))
    return [{"key": "no-merge", "since": since, "mark": mark, "tell": True,
             "what": f"nothing was merged {f'since {w.clock(last)}' if last else 'yet'}, with {len(going)} jobs at work or waiting. The nearest to done is "
                     f'"{near["title"]}": {_why(w, near)}. Bring that one in before a new one starts'}]


def _why(w, x):
    since = f"since {w.clock(facts.seconds(x['since']))}"
    if x["state"] == "mergeable":
        if w.b.main.get("red") or w.b.main.get("stop"):
            return "it may be merged, but main is red"
        if run.mode("merge") != "live":
            return "it may be merged, but the rule that merges is off"
        act = w.b.acts.get(f"merge:{x['id']}:{x['mark']}") or {"done": True}
        return f"it may be merged {since}" + ("" if act["done"] else f", but: {act['what']}")
    if x["state"] == "checking":
        if not x["review_owed"]:
            return f"its tests run {since}"
        chat = w.b.sessions.get(w.b.engine.session_id("reviewer", x["id"])) if w.b.engine else None
        return f"a reviewer is at work on it {since}" if chat and chat["busy"] else f"it waits for its review {since}"
    return f"{STAGES[x['state']]} {since}"


def idle_slot(w):
    """The tick starts jobs by itself: this says that something keeps it from that."""
    limit = common.owner("builders")
    free = limit - sum(x["state"] in state.FILLS and x["batch"].get("spawn", True) for x in w.b)
    if free < 1 or run.mode("open") != "live" or _stopped(w.now) or facts.free_gb() < DISK_GB:  # the disk has its own line
        return []
    if not (name := _next(w.b)):
        return []
    began = max([w.first("idle-slot", name)["at"], w.awake, *(_begun(x) for x in w.b if x["tree"] and x["batch"])])
    if w.now - began < SLOT_S:
        return []
    act = w.b.acts.get(f"open:{name}:-") or {"done": True}
    return [{"key": "idle-slot", "since": began, "mark": name, "tell": True,
             "what": f"{free} of {limit} places for builders are free, `{name}` may start since {w.clock(began)}, and nothing was started"
                     + (f". Start it: kit start {name}" if act["done"] else f": {act['what']}")}]


def _next(b):
    """The queued job that may start, else the first row of the backlog that may; None: neither."""
    if name := next((k for k, why in state.queue(b).items() if why is None), None):
        return name
    from plan import rows
    row = rows.next_up()[0]
    return row.id if row else None


def _stopped(now):
    """Near the usage limit, and when told to go slowly, nothing new starts. `tick/limit.py` knows it; without it there is no number."""
    if not importlib.util.find_spec("tick.limit"):
        return None
    return importlib.import_module("tick.limit").stops(now)


def chats(w):
    if w.b.trouble.get("sessions"):
        raise Unknown(w.b.trouble["sessions"])
    helped, heads = {s["parent"] for s in w.b.sessions.values() if s["busy"]}, {x["id"]: x["head"] for x in w.b if x["head"]}
    out = []
    for s in w.b.sessions.values():
        if not s["busy"] or not (s["ours"] or s["parent"]) or s["id"] in helped or not s["last"]:
            continue
        since = facts.seconds(s["last"])
        since = wrote(heads[s["batch"]][:8], since) if s["batch"] in heads else since  # it may wait for its test run
        if w.now - max(since, w.awake, _asks_again(s["id"])) >= CHAT_S:
            out.append({"key": f"chat-{s['id'][-8:]}", "since": since, "mark": str(int(since)), "tell": True,
                        "what": f'the {s["role"]} "{s["title"]}" counts as at work and has said nothing since {w.clock(since)}: its command may hang'})
    return out


def stopped(w):
    """What `breaker` told and what still holds, in its words, for its key goes once it is over. It tells each at once and once; from the second
    time on it is told here. Not what the owner stopped: that waits for them."""
    out, jobs = [], {x["id"]: x for x in w.b}
    for key, act in w.b.acts.items():
        rule, name, *case = key.split(":")
        kind = case[1] if len(case) > 1 else ""
        if rule != "breaker" or act.get("resumed") or not _told(act) \
                or kind == "owner" or name in jobs and facts.owner_stopped(w.b, jobs[name]):
            continue
        at, waits = facts.seconds(act["at"]), kind.startswith("not-now")
        one = "main-red" if (name, kind) == ("main", "red") else f"held-{name}{kind[7:]}" if waits else f"stopped-{name}"
        out.append({"key": one, "since": at, "mark": "-".join(case), "tell": True, "told": at,
                    "what": act["what"] if waits else f"since {w.clock(at)}: {act['what']}"})
    return out


def behind(w):
    """What `moved` told and what it would tell still: the app or the notes did not follow `main`."""
    out = []
    for item in moved.look(w.b, None, w.now):
        if item["act"][0] == "tell" and _told(act := w.b.acts.get(item["key"])):
            out.append({"key": BEHIND[item["key"].rsplit(":", 1)[1]], "since": facts.seconds(act["at"]), "mark": item["key"].split(":")[2],
                        "tell": True, "told": facts.seconds(act["at"]), "what": item["what"]})
    return out


def _told(act):
    return bool(act) and (act["done"] or act["tries"] >= run.TRIES)


def _asks_again(sid):
    """Until when it waits for its provider, whose limit is used up or who cannot be reached: `guard/waits.js` wrote it down, and it goes on by itself."""
    with contextlib.suppress(common.Refused, LookupError, OSError, TypeError):
        return common.read(common.work() / "kit/waits" / f"{sid}.json")["until"] / 1000
    return 0


def _begun(x):
    """When its builder could begin; a job may have waited in the line since it was asked for."""
    return facts.seconds(state._begun(x["batch"]) if x["tree"] else x["batch"]["at"]) if x["batch"] else facts.seconds(x["since"])


def _last_merge():
    done = common.run(["git", "log", "-1", "--merges", "--first-parent", "--format=%ct", "refs/heads/main"], 20, cwd=common.main_checkout())
    if done.returncode:
        raise RuntimeError(f"git log: {done.stderr.strip()}")
    return int(done.stdout.strip() or 0)
