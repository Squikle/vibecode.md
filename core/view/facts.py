"""What the records say, made ready for the page and the notes. Touches nothing.

A source that cannot be read costs its own rows only and is named under Stuck: with no new page at all, the old one
would run out and blame a dead tick.
"""
import contextlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from tick.facts import woke
from view.ask import parts, wait_ends, wait_of, waits
from view.now import LATE, RENEW, SHIPS, SILENT, WANTED, at_work, clean, day_start, page, stamp, undone, urgency
from view.try_it import try_line

REPLY = timedelta(hours=24)           # a message without a reply is shown this long
ENDED = timedelta(hours=24)           # a planning role that ended without its file is shown this long
WEEK = timedelta(days=7)              # so long a question nobody answered keeps its place after its job merged
QUIET = {"red": None, "running": False, "ship_error": None, "ready": 0, "tested": None, "unshipped": 0, "remote": True, "unread": None, "lost": False, "behind": False, "known": False}


class Trouble(list):
    """What could not be read, in words. `partial`: then something that waits on the owner may be missing."""
    partial = False

    def add(self, text):
        self.append(text)
        self.partial = True

    def given(self, value, what, empty):
        """`value`, or `empty` when there is no such file or it is an error or of another kind."""
        if value is None or isinstance(value, type(empty)):
            return empty if value is None else value
        why = reason(value) if isinstance(value, Exception) else "it holds something else"
        self.partial = True
        if not any(why in told for told in self if isinstance(value, Exception)):      # else the tick met the same and wrote it down
            self.append(f"{what} cannot be read: {why}")
        return empty

    def attempt(self, what, make, empty=None):
        try:
            return make()
        except Exception as e:
            self.add(f"{what} cannot be read: {reason(e)}")
            return empty

    def time(self, value, what):
        at = stamp(value)
        if at is None:
            self.add(f"{what} is no time: {value!r}")
        return at


def reason(error):
    """The words of an error; a KeyError would show them in quotes."""
    return str(error.args[0] if isinstance(error, KeyError) and error.args else error) or type(error).__name__


def live(mode, rule):
    """Does the tick act by this rule? With no word it does not."""
    return mode.get(rule, mode.get("all", "off")) == "live"


def collect(batches, queue, main, tick, asks, sessions, commits, reports, messages, settings, disk_gb, now, others=None):
    """Everything `now.page` needs. `batches`, `queue`, `main`: what `branch.state` says; `tick`, `asks`: `state.json` and
    `asks.json`; `sessions`, `messages(sid, since)`: the engine's; `commits(a, b)`: the shas in b that a lacks;
    `reports(id)`: a report's text; `settings`: `builders`, `ship` and `night` as `common.owner` gives them, `unfit`,
    `unheld`: a hook without the check of `mails`. In the place of any
    of them, and of one batch, an error may stand. `others`: what `others.gather` gives."""
    bad = Trouble()
    tick = bad.given(tick, "state.json", {})
    if tick.get("last_error"):
        bad.append(tick["last_error"])                      # what the tick could not do is no record that is missing here
    acts, stopped, mode = (bad.given(tick.get(k), f"{k} in state.json", {}) for k in ("acts", "stopped", "mode"))
    none = batches == []
    batches = bad.given(batches, "the records of the jobs", [])
    for e in (b for b in batches if isinstance(b, Exception)):
        bad.add(reason(e))
    batches = [b for b in batches if not isinstance(b, Exception)]
    names, queue = {b["id"]: b["title"] for b in batches}, bad.given(queue, "the line of waiting jobs", {})
    rows, dropped = _jobs(bad, batches, names, queue, acts, reports, day_start(now))
    over = {(b.get("batch") or {}).get("replaces"): b["title"] for b in batches if b["merged"]}       # {id: the later job in its place}
    replaced = _replaced(rows, over)
    known = {b["id"]: b for b in batches}
    _life(bad, rows, bad.given(sessions, "the list of sessions", []), isinstance(sessions, list), now, asks, known)
    before, bad.partial = bad.partial, False
    settled = sum(isinstance(a, dict) and a.get("done") is True for a in asks) if isinstance(asks, list) else 0
    asks = [bad.attempt("a question in asks.json", lambda: question(a, known.get(a["batch"]), now))
            for a in bad.given(asks, "asks.json", [])]
    whole, bad.partial = not bad.partial, bad.partial or before
    unanswered = [bad.attempt("a message with no reply", lambda: _unanswered(bad, key, act, messages, now))
                  for key, act in acts.items() if key.startswith("silent:")]
    two_chats = [(key, act["what"]) for key, act in acts.items() if key.endswith(":two:page") and isinstance(act, dict) and act.get("what")]     # there as long as it holds
    main = bad.given(main, "the state of the main version", {})
    bad.partial |= bool(main.get("stop"))                   # named under Stuck by its own line
    shipping = bad.attempt("what is not shipped", lambda: _shipping(main, batches, commits), QUIET) if main else QUIET
    settings = bad.given(settings, "the settings", {})
    unfit = settings.get("unfit", {})
    if unfit.get("ship") == "auto":
        bad.append('.kit/kit.json says ship auto, which only you can say. Want it? Then tell the coordinator: "finished work may be pushed by itself"')
    elif "ship" in unfit:
        bad.append(f'"ship": {json.dumps(unfit["ship"], ensure_ascii=False)} in `.kit/kit.json` is none of {", ".join(SHIPS)}, so {SHIPS[settings["ship"]]}')
    if settings.get("unheld"):
        bad.append(f'a private mail address can go out with a push: `mails` is on, but {settings["unheld"]} is not the check of the kit. Tell the coordinator: "put the mail check back before the next push"')
    if "vault" in unfit:
        bad.append(f'.kit/kit.json puts this page on the network, which only you can say. Want it? Then tell the coordinator: "put my page into {unfit["vault"]}"')
    sends = settings.get("ship") == "request" and not live(mode, "merge") and shipping["remote"] and not shipping["red"] and not shipping["unread"]
    last_ok = bad.time(tick["last_ok"], "last_ok in state.json") if tick.get("last_ok") else None
    if last_ok and last_ok > now + RENEW:                   # a page dated ahead would look fresh when it is old
        bad.append(f"last_ok in state.json lies ahead of the clock: {tick['last_ok']}")
        last_ok = None
    f = {"now": now, "last_ok": last_ok, "batches": rows, "names": names, "dropped": dropped,
            **{key: [a for a in asks if a and a["stands"] == stands] for key, stands in (("asks", "open"), ("went_on", "went on"))}, "settled": settled,
            "lost": [a for a in asks if a and a["stands"] == "lost"],
            "decided": sorted((a for a in asks if a and a["stands"] == "decided"), key=lambda a: (a["at"] or datetime.min, a["n"]), reverse=True),
            "over": over, "replaced": replaced, "unanswered": [a for a in unanswered if a], "two_chats": two_chats,
            "main": {**shipping, "stop": (stopped.get("main") or {}).get("why")},
            "merges": live(mode, "merge"), "sends": sends, "opens": live(mode, "open"), "pulls": live(mode, "ship"), "tests_again": live(mode, "regate"),
            "first": none,
            "builders": settings.get("builders"), "ship": settings.get("ship"), "send": settings.get("send"), "disk_gb": disk_gb,
            "trouble": [], "partial": False}
    aside = Trouble()                                       # nothing of the other parts waits on the owner, so nothing of theirs is `partial`
    f.update(_others(aside, others or {}, rows, now))
    if f["night"]:
        f["night"]["on"] = settings.get("night") not in (None, "off")
    n_asks = len(f["asks"])
    alone = {**f, "batches": [], "asks": [], "went_on": [], "lost": [], "decided": [], "replaced": [], "unanswered": [], "two_chats": [], **dict.fromkeys(EXTRA, [])}
    for key, name in (("batches", lambda b: f"a record of \"{b['title']}\""), ("asks", lambda a: f"question {a['n']} in asks.json"),
                      ("went_on", lambda a: f"question {a['n']} in asks.json"), ("lost", lambda a: f"question {a['n']} in asks.json"), ("decided", lambda a: f"question {a['n']} in asks.json"),
                      ("unanswered", lambda _: "a message with no reply"), *((key, lambda _, what=what: what) for key, what in EXTRA.items())):
        seen = aside if key in EXTRA else bad
        f[key] = [x for x in f[key] if seen.attempt(name(x), lambda: page({**alone, key: [x]}))]     # a row that cannot be made costs only itself
    whole &= n_asks == len(f["asks"])
    f["asks"].sort(key=lambda a: urgency(a, a["until"]))    # only now: each of them can be read
    f["at_hand_known"] = f["at_hand_known"] and len(f["at_hand"]) == len(others["at_work"])     # a row that was left out is somebody nobody can name
    return {**f, "trouble": list(dict.fromkeys([*bad, *aside])), "partial": bad.partial, "asks_whole": whole}


# ---- what the other parts tell ----

EXTRA = {"at_hand": "who is at work", "watched": "a line of watch.json", "due": "a line of rounds.json", "ended": "a planning role", "alone": "a planning role", "next": "a row of the backlog"}


def _others(bad, others, rows, now):
    """Each value of `others` in the page's own words. An error, or something of another shape, costs its own lines only."""
    def given(key, what, empty):
        return bad.given(others.get(key), what, empty)

    def each(key, what, make):
        return [x for x in (bad.attempt(EXTRA[what], lambda: make(one)) for one in given(key, EXTRA[what], [])) if x]
    plan = given("next", "the backlog", {})
    given("eta", "the estimates of the jobs", [])           # kept in `estimates` by now: only its error is told here
    kept, walk = given("estimates", "estimates.json", {}), others.get("walk") or (lambda bid: None)
    for row in rows:
        bad.attempt(f"the estimate of \"{row['title']}\"", lambda: _estimate(row, kept.get(row["id"])))
        if row.get("merged_at"):
            row["walk"] = bad.attempt(f"walk.json of \"{row['title']}\"", lambda: _walk(walk(row["id"]), row["head"]))
    return {"at_hand_known": isinstance(others.get("at_work"), list), "at_hand": each("at_work", "at_hand", lambda x: {**x, "since": bad.time(x["since"], "since of who is at work"), "role": x["role"], "topic": x["topic"]}),
            "watched": each("watch", "watched", lambda x: {"what": x["what"], "since": _day(x.get("since")), "until": _day(x.get("quiet_until")), "why": x.get("why")}
                            if not str(x.get("key")).startswith(("stopped-", "main-red")) else None),  # those stand under Stuck
            "due": each("rounds", "due", lambda x: _due(x, now)), "ended": each("planning", "ended", lambda x: _ended(x, now)),
            "alone": each("planning", "alone", lambda x: {"role": x["role"], "why": x["alone"]} if x.get("alone") else None),
            "night": bad.attempt("night.json", lambda: _night(given("night", "night.json", {}))),
            "next": plan.get("rows", []), "next_more": plan.get("more", 0), "next_names": plan.get("names", {})}


def _day(value):
    """A time, or a day without one."""
    return stamp(value) or stamp(f"{value}T00:00")


def _estimate(row, kept):
    """`expected`: between when and when a job should be in; `took`: (how long it took, the two hours that were said)."""
    if not kept or not (began := stamp(kept["began"])):
        return
    low, high = float(kept["low"]), float(kept["high"])
    if row.get("merged_at"):
        row["took"] = row["merged_at"] - began, low, high
    else:
        row["expected"] = tuple(began + timedelta(hours=x) for x in (low, high))


def _walk(walk, head):
    """What a robot saw that did the steps of `## Try` in the merged code: (`ok`, steps that were not walked, all steps), (`broken`, number,
    step, error, address of the picture), (`partly`, `red` or `unsure`, why). None: not walked, or in other code than what was merged, or a
    verdict that says nothing of the code. `verdict`: as `walk` writes it; a record without one is judged by its steps."""
    if not walk or not head or walk["head"] != head or walk.get("verdict") not in (None, "PASS", "PARTLY", "FAIL", "UNJUDGED"):
        return None
    if walk.get("verdict") == "UNJUDGED":
        return "unsure", walk.get("why") or "it gives no reason"
    for n, step in enumerate(walk["steps"], 1):
        if step["ok"] is False:
            picture = Path(step.get("picture") or "")
            return "broken", n, step["step"], step.get("error") or "it did not work", picture.as_uri() if picture.is_absolute() and picture.is_file() else None
    if walk.get("verdict") == "FAIL":                       # the app did not start, or its copy did not go
        return "red", walk.get("why") or "it did not get to its end"
    if walk.get("verdict") == "PARTLY":
        return "partly", re.sub(r"^walked, but for:?\s*", "", walk.get("why") or "", flags=re.I) or "some of its steps"
    open_ = sum(step["ok"] is not True for step in walk["steps"])
    return ("ok", open_, len(walk["steps"])) if open_ < len(walk["steps"]) else None


def _due(x, now):
    """A round of upkeep whose time has come."""
    at = _day(x["due"])
    return {"kind": x["kind"], "why": x.get("why"), "since": at} if at and at <= now or x["due"] is True else None


def _ended(x, now):
    began = stamp(x["at"])
    if x["at_work"] or not began or not LATE <= now - began < ENDED or x.get("newer") and x["newer"] >= began.timestamp() - 2:
        return None
    return {"role": x["role"], "title": x["title"], "since": began}


def _night(x):
    if not x:
        return None
    reds = x["reds"] if isinstance(x["reds"], (list, dict)) else [None] * int(x["reds"] or 0)
    return {"at": stamp(x["at"]), "red": len(reds) or (0 if x["green"] else None)}      # None: red, and nobody knows how many


def _jobs(bad, batches, names, queue, acts, reports, today):
    """(a row for each job of today, the dropped ones in words)."""
    rows, dropped = [], []

    def look(b):
        bid, merged, closed, of = b["id"], b["merged"], b["closed"], f"of \"{b['title']}\""
        if b["state"] == "closed":
            at = bad.time(closed["at"] if closed else b["since"], f"at in closed.json {of}")
            if at is None or at < today:
                return
            if not closed:
                bad.add(f"how the job \"{b['title']}\" ended cannot be read: closed.json is damaged")
                if not merged:
                    return
            elif closed["as"] == "merged":
                if not merged:
                    bad.add(f"the record of the merge of \"{b['title']}\" cannot be read: merged.json is damaged")
                    merged = {"at": closed["at"], "after_error": None, "unreviewed": None}
            else:
                dropped.append(clean(b["title"]) + (f" ({clean(closed['why'])})" if closed["why"] else ""))
                return
        row = {"id": bid, "title": b["title"], "goal": (b.get("batch") or {}).get("goal"), "branch": b["branch"], "head": (merged or {}).get("head"), "ready": b.get("ready"), "state": b["state"], "since": bad.time(b["since"], f"since {of}"),
               "owed": _owed(b, acts), "who": b["owes"][0] if b["owes"] else None, "by_hand": (b.get("batch") or {}).get("spawn") is False}
        if b["state"] == "stopped":                         # before a merge, or after it
            row["why"] = b["stop"]["why"]
            bad.partial |= b["stop"].get("state") == "stopped"      # by a record that cannot be read; its row names the file
        if merged:
            row.update(merged_at=bad.time(merged["at"], f"at in merged.json {of}"), after_error=merged["after_error"],
                       unreviewed=merged["unreviewed"], untested=merged.get("untested") or [])
            row["try"] = bad.attempt(f"report.md {of}", lambda: try_line(reports(bid) or "", f".work/{bid}/report.md", b.get("tree")))
        elif b["state"] == "checking":
            passed = b["result"] and b["result"]["verdict"] in ("GREEN", "KNOWN-RED")
            row.update(testing=not passed, reviewing=bool(b["review_owed"]))
        elif b["state"] == "queued":
            row["wait"] = queue.get(bid)
            behind = re.match(r"behind ([^:\s]+)", row["wait"] or "")
            row["behind"] = names.get(behind[1], behind[1]) if behind else None
        act = acts.get(f"merge:{bid}:{b['mark']}") or {}
        if b["state"] == "mergeable" and act.get("not_now"):
            row["held"] = bad.time(act["not_now"], f"not_now in state.json {of}")
            row["held_why"] = re.sub(r"^NOT NOW\s+\S+:\s*", "", act.get("what") or "it has to wait")
        rows.append(row)

    for b in batches:
        bad.attempt(f"a record of \"{b['title']}\"", lambda: look(b))
    return rows, dropped


def _owed(b, acts):
    """Since when the next step is owed: a job from the line was asked for long before the tick started or woke its session. Only
    what woke the role that owes the step counts."""
    woken = [stamp(act.get("at")) for key, act in acts.items() if isinstance(act, dict) and act.get("done")
             and key.split(":")[1:3] == [b["id"], b["mark"]] and b["owes"] and woke(key) == b["owes"][0]]
    return max((at for at in [stamp(b["since"]), *woken] if at), default=None)


def _life(bad, rows, sessions, seen, now, asks, known):
    """`life` of each job that a role owes its next step: (kind, since when, why). `works`, or `silent` for long; `asks`: it waits for
    the owner's answer, until then, and what it owes counts from the end of that wait (why: when and how its last turn failed, if it did); `failed` or
    `stopped`: the turn ended and the step is not done; `wanted`: nobody took the step up yet; `unseen`: nobody can tell."""
    of, helped = {}, {}

    def look(s):
        at, idle = (bad.time(s[k], f"{k} of the session \"{s['title']}\"") if s[k] else None for k in ("last", "idle_since"))
        if s["parent"] and s["busy"] and at:                # a helper at work is a sign of life of who called it
            helped[s["parent"]] = max(at, helped.get(s["parent"], at))
        if s["batch"] and at and at >= of.get((s["batch"], s["role"]), (at,))[0]:
            of[s["batch"], s["role"]] = at, s["id"], s["busy"] or s["waits"], idle, s["failed"], s.get("closed")
    for s in sessions:
        bad.attempt("a session", lambda: look(s))
    for row in rows:
        if not row["who"] or not at_work(row):
            continue
        at, sid, busy, idle, failed, closed = of.get((row["id"], row["who"]), (None, None, False, None, None, False))
        if busy or sid in helped:
            at = max(at, helped.get(sid, at))
            row["life"] = ("silent" if now - at >= SILENT else "works", at, None)
            continue
        wait = wait_of(asks, sid, known)
        if wait and wait["ends"] > now and closed:          # nobody is there to hear the answer
            wait = None
        if wait:
            row["owed"] = max(row["owed"] or wait["ends"], wait["ends"])
        if wait and wait["ends"] > now:
            row["life"] = ("asks", wait["ends"], (idle or at, failed) if failed else None)
        elif not seen or row["owed"] is None or not sid and row["by_hand"]:
            row["life"] = ("unseen", None, None)
        elif failed and ((idle or at) >= row["owed"] or now - row["owed"] >= WANTED):
            row["life"] = ("failed", idle or at, failed)
        elif sid and (idle or at) >= row["owed"]:
            row["life"] = ("stopped", idle or at, None)
        else:                                               # its last turn was before this step
            row["life"] = ("wanted", row["owed"], None)


def question(a, b, now):
    """A question about job `b`, or None: it was answered, or its job dropped after it. `stands`: `open`; `went on`, once the job merged
    with the choice it took; `decided`, a week later. A choice of `not done` stays open: nothing went on. So does, for its
    week, a question asked when the job had `ended`: that end was no answer to it. `lost`: the owner's words reached nobody, `why`. `until`: so long its asker still waits for the answer;
    `limit`: the same, also once it is over; `taken`: when it went on with its own choice, known only once somebody wrote that down."""
    b = b or {}
    end = b.get("merged") or b.get("closed")
    ended = end and ("merged" if b.get("merged") else end["as"])
    if a.get("reached") is False and not a["done"]:
        return {"n": a["n"], "batch": a.get("batch"), "ask": a["ask"], "pick": a["pick"], "title": b.get("title"), "stands": "lost", "at": stamp(a.get("closed_at")), "answer": a["answer"], "why": a["why"]}
    at, asked = stamp(end["at"]) if end else None, stamp(a.get("at"))
    late = bool(end and asked and (at is None or asked >= at))
    if a["done"] or end and ended != "merged" and not late:
        return None
    at, stands = asked if late else at, "open"
    if end and not undone(a):
        stands = "decided" if at is None or now - at >= WEEK else "open" if late else "went on"
    limit = stamp(a.get("until")) if wait_ends(a, b) else None
    return {"n": a["n"], "batch": a.get("batch"), "ask": a["ask"], "pick": a["pick"], "title": b.get("title"), "stands": stands, "at": at, "ended": ended or None,
            "others": [x for x in a.get("choices") or [] if x != a["pick"]], "until": waits(a, b, now), "limit": limit, "taken": stamp(a.get("taken_at")), **parts(a)}


def unsettled(b, asks, now):
    """May an answer still come to a question about job `b`? A bad record is named by the page, not here."""
    for a in asks if isinstance(asks, list) else []:
        with contextlib.suppress(Exception):
            if a["batch"] == b["id"] and (one := question(a, b, now)) and one["stands"] != "decided":
                return True
    return False


def _replaced(rows, over):
    """[(title, the title of the later job in its place)], taken out of `rows`: what it let the owner try is no more."""
    gone = [r for r in rows if r["id"] in over and r["state"] == "closed"]
    rows[:] = [r for r in rows if r not in gone]
    return [(r["title"], over[r["id"]]) for r in gone]


def _unanswered(bad, key, act, messages, now):
    """What the tick wrote of a message with no reply, until a reply came later or a day has passed."""
    if not (act.get("what") or "").startswith("No reply"):
        return None
    at = bad.time(act["at"], "at in state.json of a message with no reply")
    if at is None or now - at >= REPLY:
        return None
    later = bad.attempt("the messages of a chat", lambda: messages(key.split(":")[1], act["at"]), [])
    replied = any(m["who"] == "agent" and (m["text"].strip() or any("question" in t for t in m["tools"]))
                  and (stamp(m["at"]) or at) > at for m in later)
    return None if replied else act["what"]


def _shipping(main, batches, commits):
    shipped, ours = main["shipped"], sorted((b for b in batches if b["merged"]), key=lambda b: str(b["merged"]["at"]))
    tested, there = (commits(shipped, to) if shipped else set() for to in (main["covered"], "main"))
    ready, unshipped = ({b["merged"]["merge"]: b["branch"] for b in ours if b["merged"]["merge"] in some} for some in (tested, there))
    return {"red": main["red"], "running": main["running"], "ship_error": main["ship_error"],
            "remote": bool(shipped), "unread": (main.get("stop") or {}).get("why"), "lost": bool(main.get("lost")), "behind": bool(main.get("behind")),
            "ready": len(ready), "tested": main["covered"], "unshipped": len(unshipped), "newest": next(reversed(unshipped.values()), None)}
