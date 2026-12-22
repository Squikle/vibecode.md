"""What the records say, made ready for the page and the notes. Touches nothing.

A source that cannot be read costs its own rows only and is named under Stuck: with no new page at all, the old one
would run out and blame a dead tick.
"""
import re
from datetime import timedelta

from view.now import RENEW, SILENT, WANTED, at_work, clean, day_start, page, stamp
from view.try_it import try_line

REPLY = timedelta(hours=24)           # a message without a reply is shown this long
QUIET = {"red": None, "running": False, "ship_error": None, "ready": 0, "unshipped": 0, "remote": True, "unread": None, "lost": False}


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


def collect(batches, queue, main, tick, asks, sessions, commits, reports, messages, settings, disk_gb, now):
    """Everything `now.page` needs. `batches`, `queue`, `main`: what `branch.state` says; `tick`, `asks`: `state.json` and
    `asks.json`; `sessions`, `messages(sid, since)`: the engine's; `commits(a, b)`: the shas in b that a lacks;
    `reports(id)`: a report's text; `settings`: `builders` and `ship` as `common.owner` gives them. In the place of any
    of them, and of one batch, an error may stand."""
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
    _life(bad, rows, bad.given(sessions, "the list of sessions", []), isinstance(sessions, list), now)
    asks = [bad.attempt("a question in asks.json", lambda: _ask(a, names))
            for a in bad.given(asks, "asks.json", [])]
    unanswered = [bad.attempt("a message with no reply", lambda: _unanswered(bad, key, act, messages, now))
                  for key, act in acts.items() if key.startswith("silent:")]
    main = bad.given(main, "the state of the main version", {})
    bad.partial |= bool(main.get("stop"))                   # named under Stuck by its own line
    shipping = bad.attempt("what is not shipped", lambda: _shipping(main, batches, commits), QUIET) if main else QUIET
    settings = bad.given(settings, "the settings", {})
    last_ok = bad.time(tick["last_ok"], "last_ok in state.json") if tick.get("last_ok") else None
    if last_ok and last_ok > now + RENEW:                   # a page dated ahead would look fresh when it is old
        bad.append(f"last_ok in state.json lies ahead of the clock: {tick['last_ok']}")
        last_ok = None
    f = {"now": now, "last_ok": last_ok, "batches": rows, "names": names, "dropped": dropped,
            "asks": [a for a in asks if a], "unanswered": [a for a in unanswered if a],
            "main": {**shipping, "stop": (stopped.get("main") or {}).get("why")},
            "merges": live(mode, "merge"), "opens": live(mode, "open"), "tests_again": live(mode, "regate"),
            "first": none,
            "builders": settings.get("builders"), "ship": settings.get("ship"), "disk_gb": disk_gb,
            "trouble": [], "partial": False}
    alone = {**f, "batches": [], "asks": [], "unanswered": []}
    for key, name in (("batches", lambda b: f"a record of \"{b['title']}\""), ("asks", lambda a: f"question {a['n']} in asks.json"),
                      ("unanswered", lambda _: "a message with no reply")):
        f[key] = [x for x in f[key] if bad.attempt(name(x), lambda: page({**alone, key: [x]}))]     # a row that cannot be made costs only itself
    return {**f, "trouble": list(bad), "partial": bad.partial}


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
        row = {"id": bid, "title": b["title"], "state": b["state"], "needs_yes": b["asks"], "since": bad.time(b["since"], f"since {of}"),
               "owed": _owed(b, acts), "who": b["owes"][0] if b["owes"] else None, "by_hand": (b.get("batch") or {}).get("spawn") is False}
        if b["state"] == "stopped":                         # before a merge, or after it
            row["why"] = b["stop"]["why"]
            bad.partial |= b["stop"].get("state") == "stopped"      # by a record that cannot be read; its row names the file
        if merged:
            row.update(merged_at=bad.time(merged["at"], f"at in merged.json {of}"), after_error=merged["after_error"],
                       unreviewed=merged["unreviewed"])
            row["try"] = bad.attempt(f"report.md {of}", lambda: try_line(reports(bid) or "", f".work/{bid}/report.md"))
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
    """Since when the next step is owed: a job from the line was asked for long before the tick started or woke its session."""
    woken = [stamp(act.get("at")) for key, act in acts.items() if isinstance(act, dict) and act.get("done")
             and key.split(":")[0] in ("start", "route", "idle") and key.split(":")[1:3] == [b["id"], b["mark"]]]
    return max((at for at in [stamp(b["since"]), *woken] if at), default=None)


def _life(bad, rows, sessions, seen, now):
    """`life` of each job that a role owes its next step: (kind, since when, why). `works`, or `silent` for long; `failed` or
    `stopped`: the turn ended and the step is not done; `wanted`: nobody took the step up yet; `unseen`: nobody can tell."""
    of, helped = {}, {}

    def look(s):
        at, idle = (bad.time(s[k], f"{k} of the session \"{s['title']}\"") if s[k] else None for k in ("last", "idle_since"))
        if s["parent"] and s["busy"] and at:                # a helper at work is a sign of life of who called it
            helped[s["parent"]] = max(at, helped.get(s["parent"], at))
        if s["batch"] and at and at >= of.get((s["batch"], s["role"]), (at,))[0]:
            of[s["batch"], s["role"]] = at, s["id"], s["busy"] or s["waits"], idle, s["failed"]
    for s in sessions:
        bad.attempt("a session", lambda: look(s))
    for row in rows:
        if not row["who"] or not at_work(row):
            continue
        at, sid, busy, idle, failed = of.get((row["id"], row["who"]), (None, None, False, None, None))
        if busy or sid in helped:
            at = max(at, helped.get(sid, at))
            row["life"] = ("silent" if now - at >= SILENT else "works", at, None)
        elif not seen or row["owed"] is None or not sid and row["by_hand"]:
            row["life"] = ("unseen", None, None)
        elif failed and ((idle or at) >= row["owed"] or now - row["owed"] >= WANTED):
            row["life"] = ("failed", idle or at, failed)
        elif sid and (idle or at) >= row["owed"]:
            row["life"] = ("stopped", idle or at, None)
        else:                                               # its last turn was before this step
            row["life"] = ("wanted", row["owed"], None)


def _ask(a, names):
    return None if a["done"] else {"n": a["n"], "ask": a["ask"], "pick": a["pick"], "title": names.get(a["batch"])}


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
    ours, shipped = {b["merged"]["merge"] for b in batches if b["merged"]}, main["shipped"]
    return {"red": main["red"], "running": main["running"], "ship_error": main["ship_error"],
            "remote": bool(shipped), "unread": (main.get("stop") or {}).get("why"), "lost": bool(main.get("lost")),
            "ready": len(ours & commits(shipped, main["covered"])) if shipped else 0,
            "unshipped": len(ours & commits(shipped, "main")) if shipped else 0}
