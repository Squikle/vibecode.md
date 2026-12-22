"""`Now.md`: where are we, what waits on the owner, what can he try, why is nothing running.

`facts(...)` takes what the records say, `page(facts)` makes the text; both touch nothing.
`save(...)` writes a page only when it says something new. Titles only: no id and no sha reaches the page.
"""
import re
from datetime import datetime, timedelta
from pathlib import Path

GOOD_FOR = timedelta(minutes=15)      # after the last good tick
RENEW = timedelta(minutes=5)          # a page with nothing new: only its date is renewed, this often
SILENT = timedelta(minutes=70)        # at work, but no sign of life
HELD = timedelta(minutes=60)          # a merge held up this long waits on the owner
DAY_STARTS = 6                        # "today": he works past midnight
ROWS = 5                              # rows a section shows; more go to "The rest"
DISK_GB = 20                          # under this no job is started

# state -> what happens now; `checking`, `mergeable` and `queued` depend on more and have their own function
MOVING = {
    "building": "being built",
    "red": "the tests failed, being fixed",
    "changes": "the review found something, being fixed",
    "conflict": "clashes with a job that merged first, being fixed",
    "gate-lost": "the tests broke off, they start again",
    "splitting": "being split into parts",
    "planning": "being planned",
    "answering": "the plans are in, the open points are being settled",
    "waiting": "planned, waits for the other parts",
}
STOPS = {"2 red gates": "the tests failed twice", "second changes": "the review found something twice"}
NO_TRY = re.compile(r"^(try spec:\s*)?(none|nothing|no |n/a|-+$)", re.I)


# ---- words ----

def when(at, now):
    """12:40 today, Sat 12:40 this week, 3 Dec 12:40 before that."""
    if at.date() == now.date():
        return f"{at:%H:%M}"
    return f"{at:%a %H:%M}" if now - at < timedelta(days=6) else f"{at.day} {at:%b %H:%M}"


def clean(text, limit=90):
    """One line that Markdown shows as it was written."""
    text = re.sub(r"\s+", " ", str(text)).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"
    text = text.replace("%%", "%")                          # it would hide the rest in Obsidian
    parts = text.split("`")
    if len(parts) % 2 == 0:                                 # a code mark with no end
        parts[-2:] = ["".join(parts[-2:])]
    return "`".join(p if i % 2 else re.sub(r"([*<>\[\]#$])", r"\\\1", p) for i, p in enumerate(parts))


def plain(text, names, limit=160):
    """A line written by code: ids become titles, shas go."""
    for bid in sorted((b for b in names if "-" in b), key=len, reverse=True):
        text = re.sub(rf"(?<![\w-]){re.escape(bid)}(?![\w-])", lambda _: f'"{names[bid]}"', text)
    text = re.sub(r"\s*\b(?:(?:at|head|sha)\b[ =]*)?(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b", "", text)
    return clean(re.sub(r"\bses_\w+", "a session", text), limit)


def some(n, one, many):
    return f"{n} {one if n == 1 else many}"


def try_line(report):
    """What `## Try` of a report says, in one line; None when there is nothing to see."""
    part = re.search(r"^## Try\b[^\n]*\n(.*?)(?=^## |\Z)", report, re.M | re.S)
    steps = [re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", line).strip() for line in part[1].splitlines()] if part else []
    steps = [s for s in steps if s]
    if not steps or NO_TRY.match(steps[0]):
        return None
    return clean(" ".join(s if s[-1] in ".:;,!?" else s + "." for s in steps[:3]), 160).rstrip(".")


# ---- the page ----

def job(b, text):
    return f"- **{clean(b['title'])}**: {text}"


def moving(b, now):
    text = MOVING.get(b["state"])
    if b["state"] == "checking":
        text = {(True, True): "built; tests and review run side by side", (True, False): "reviewed; the tests still run",
                (False, True): "tests passed; the review still runs"}.get((b["testing"], b["reviewing"]), "built, being checked")
    text = f"{text or b['state']}, since {when(b['since'], now)}"
    return text + (f". No sign of life since {when(b['quiet'], now)}" if b.get("quiet") else "")


def stop_text(b, names):
    return next((v for k, v in STOPS.items() if k in b["why"]), None) or plain(b["why"], names)


def in_line(b, f):
    now = f["now"]
    if b["state"] == "queued":
        if f["disk_gb"] is not None and f["disk_gb"] < DISK_GB:
            return f"not started: only {f['disk_gb']:.0f} GB of disk left, jobs start again at {DISK_GB} GB"
        if b["behind"]:
            return f"starts after \"{clean(b['behind'])}\", it changes the same files"
        return f"starts when a builder is free, all {f['builders']} are busy" if b["wait"] else "starts in a few minutes"
    if f["main"]["red"]:
        return "done and checked; goes in once the tests of the main version pass again"
    if b.get("held"):
        return f"done and checked; held up since {when(b['held'], now)}: {plain(b['held_why'], f['names'])}"
    return "done and checked; goes in by itself in a few minutes"


def waits(f):
    """[(row)], the ones where something stands still first."""
    now, rows = f["now"], []
    for m in f["unanswered"]:
        rows.append(f"- **{plain(m, f['names'])}** Ask again in that chat")
    for b in f["batches"]:
        if b["state"] == "mergeable" and b.get("held") and now - b["held"] >= HELD and not f["main"]["red"]:
            rows.append(job(b, f"done, but cannot go in since {when(b['held'], now)}: {plain(b['held_why'], f['names'])}. "
                               "Yours? Save it with a commit, or tell the coordinator"))
        if b["needs_yes"]:
            n = some(len(b["needs_yes"]), "old test", "old tests")
            stands = "It stands still until you answer" if b["state"] == "asking" else "Needed before it goes in"
            rows.append(job(b, f"may it delete {n}? {stands}. Say `yes, delete them`, or ask the coordinator which"))
    for a in f["asks"]:
        undone = a["pick"].strip().lower() == "not done"
        pick = "It is **not done** until you say so" if undone else f"Went with **{clean(a['pick'], 60)}**"
        about = f" ({clean(a['title'], 60)})" if a.get("title") else ""
        rows.append(f"- **Question {a['n']}: {clean(a['ask'], 160)}** {pick}{about}")
    if ship_now(f):
        n = f["main"]["ready"]
        rows.append(f"- **Ship {some(n, 'finished job', 'finished jobs')}?** Tested together, all green. Say `ship it`")
    return rows


def ship_now(f):
    return f["ship"] == "hand" and f["main"]["ready"] and not f["main"]["red"]


def stuck(f):
    now, names = f["now"], f["names"]
    rows = []
    if f["main"]["red"]:
        rows.append("- **The main version**: its tests fail. Finished jobs wait until that is fixed")
    elif f["main"]["stop"]:
        rows.append(f"- **The main version**: {plain(f['main']['stop'], names)}")
    for why in f["trouble"]:
        rows.append(f"- **The kit itself**: {plain(why, names)}")
    for b in f["batches"]:
        if b["state"] == "stopped":
            rows.append(job(b, f"{stop_text(b, names)}, since {when(b['since'], now)}"))
        elif b.get("after_error"):
            rows.append(job(b, f"merged, but a step after it failed: {plain(b['after_error'], names)}"))
    return rows


def why_quiet(f, lined, halted):
    """Why no job moves."""
    if f["unreadable"]:
        return "the records cannot be read, see Stuck"
    if f["disk_gb"] is not None and f["disk_gb"] < DISK_GB:
        return f"only {f['disk_gb']:.0f} GB of disk left"
    if any(b["state"] == "asking" for b in f["batches"]):
        return "the open job waits for your answer"
    if lined:
        return "the next job starts or goes in within minutes" if not f["main"]["red"] else "the tests of the main version fail"
    return "what is open is stuck" if halted else "no job is open. Tell the coordinator what you want next"


def merged(f):
    """(rows to try, titles with nothing to see), newest first."""
    done = sorted((b for b in f["batches"] if b.get("merged_at") and b["merged_at"] >= day_start(f["now"])),
                  key=lambda b: b["merged_at"], reverse=True)
    see = [job(b, b["try"]) for b in done if b["try"]]
    inside = [clean(b["title"]) + (" (went in without a review)" if b.get("unreviewed") else "") for b in done if not b["try"]]
    return see, inside


def day_start(now):
    start = now.replace(hour=DAY_STARTS, minute=0, second=0, microsecond=0)
    return start if now >= start else start - timedelta(days=1)


def shipping(f):
    m = f["main"]
    n = m["unshipped"] - (m["ready"] if ship_now(f) else 0)
    if not n:
        return []
    how = "the tests fail, see Stuck" if m["red"] else "shipping failed and is tried again" if m["ship_error"] else \
        "the test of everything together runs now" if m["running"] else "the test of everything together comes next"
    return ["", f"{some(n, 'finished job is', 'finished jobs are')} not ready to ship: {how}."]


def page(f):
    now = f["now"]
    asked = waits(f)
    going = [job(b, moving(b, now)) for b in f["batches"] if b["state"] in MOVING or b["state"] == "checking"]
    halted = stuck(f)
    lined = [job(b, in_line(b, f)) for b in f["batches"] if b["state"] in ("queued", "mergeable")]
    see, inside = merged(f)
    n_done = len(see) + len(inside)

    head = [some(len(asked), "thing waits on you", "things wait on you") if asked else "Nothing waits on you"]
    jobs = [some(len(going), "job moves", "jobs move")] if going else []
    jobs += [f"{len(halted)} stuck"] if halted else []
    jobs += [f"{len(lined)} in line"] if lined else []
    if not going:
        head.append(f"No job moves: {why_quiet(f, lined, halted)}")
    if jobs:
        head.append(", ".join(jobs))
    if n_done:
        head.append(f"{n_done} merged today" + (f", {len(see)} of them you can try" if see else ""))

    if f["last_ok"]:
        until = f["last_ok"] + GOOD_FOR
        out = [f"Good until {until:%a} {until.day} {until:%b}, {until:%H:%M}. After that it is out of date: "
               "tell the coordinator, or run `kit tick once`."]
    else:
        out = ["Not kept up to date yet. Tell the coordinator, or run `kit tick once`."]
    out += ["", f"**{'. '.join(head)}.**"]
    more = []

    def section(name, rows, intro=None):
        if rows:
            out.extend(["", f"## {name}"] + ([intro, ""] if intro else []) + rows[:ROWS])
            if len(rows) > ROWS:
                out.append(f"- and {len(rows) - ROWS} more, under The rest")
                more.extend(rows[ROWS:])

    first = f["asks"][0]["n"] if f["asks"] else None
    section("Waits on you", asked, "Answer in the coordinator chat"
            + (f". A question by its number: `{first} ok`, or `{first}` and your own words. No answer: it stays as it is."
               if first else "."))
    section("Moving", going)
    section("Stuck", halted, "The coordinator decides these, you need not.")
    section("In line", lined)
    if n_done:
        section("Merged today: try it", see)
        if not see:
            out += ["", "## Merged today"]
        if inside:
            others = "; the others under The rest" if len(inside) > ROWS else ""
            out += [""] * bool(see) + [f"{'And ' if see else ''}{some(len(inside), 'job', 'jobs')} with nothing to see: "
                                       f"{'; '.join(inside[:ROWS])}{others}."]
    out += shipping(f)
    more += [f"- Merged, nothing to see: {'; '.join(inside[ROWS:])}"] if len(inside) > ROWS else []
    more += [f"- Dropped today: {'; '.join(f['dropped'])}"] if f["dropped"] else []
    more.append(f"- Settings: at most {some(f['builders'], 'job is', 'jobs are')} built at once; "
                + ("finished work ships when you say so" if f["ship"] == "hand" else "finished work ships by itself"))
    out += ["", "## The rest"] + more
    return "\n".join(out) + "\n"


# ---- the facts ----

def stamp(text):
    return datetime.fromisoformat(text) if text else None


def facts(batches, queue, main, tick, asks, sessions, commits, reports, settings, disk_gb, now):
    """Everything `page` needs. `batches`, `queue`, `main`: what `branch.state` says; `tick`, `asks`: `state.json` and
    `asks.json`; `sessions`: the engine's list; `commits(a, b)`: the shas in b that a lacks; `reports(id)`: a report's
    text; `settings`: builders and ship. An error in the place of `batches` or `sessions` becomes a row of the page."""
    trouble = [tick["last_error"]] if tick.get("last_error") else []
    unreadable = isinstance(batches, Exception)
    if unreadable:
        trouble.append(str(batches))
        batches = []
    if isinstance(sessions, Exception):
        trouble.append(f"the sessions cannot be seen: {sessions}")
        sessions = []
    acts, names, today = tick.get("acts") or {}, {b["id"]: b["title"] for b in batches}, day_start(now)
    rows, dropped = [], []
    for b in batches:
        bid, merged_, closed = b["id"], b["merged"], b["closed"]
        if closed and stamp(closed["at"]) < today:
            continue
        if closed and closed["as"] != "merged":
            dropped.append(clean(b["title"]) + (f" ({clean(closed['why'])})" if closed["why"] else ""))
            continue
        row = {"id": bid, "title": b["title"], "state": b["state"], "since": stamp(b["since"]), "needs_yes": b["asks"]}
        if merged_:
            row.update(merged_at=stamp(merged_["at"]), after_error=merged_["after_error"], unreviewed=merged_["unreviewed"])
            row["try"] = try_line(reports(bid) or "")
        elif b["state"] == "checking":
            row.update(testing=not (b["result"] and b["result"]["verdict"] in ("GREEN", "KNOWN-RED")), reviewing=b["review_owed"])
        elif b["state"] == "stopped":
            row["why"] = b["stop"]["why"]
        elif b["state"] == "queued":
            row["wait"] = queue.get(bid)
            behind = re.match(r"behind ([^:\s]+)", row["wait"] or "")
            row["behind"] = names.get(behind[1], behind[1]) if behind else None
        act = acts.get(f"merge:{bid}:{b['mark']}") or {}
        if b["state"] == "mergeable" and act.get("not_now"):
            row["held"] = stamp(act["not_now"])
            row["held_why"] = re.sub(r"^NOT NOW\s+\S+:\s*", "", act.get("what") or "it has to wait")
        last = [stamp(s["last"]) for s in sessions if s["batch"] == bid and s["busy"]]
        if last and now - max(last) >= SILENT:
            row["quiet"] = max(last)
        rows.append(row)

    ours, shipped = {b["merged"]["merge"] for b in batches if b["merged"]}, main["shipped"]
    return {"now": now, "last_ok": stamp(tick.get("last_ok")), "batches": rows, "names": names, "dropped": dropped,
            "trouble": trouble, "unreadable": unreadable,
            "asks": [{**a, "title": names.get(a["batch"])} for a in asks if not a["done"]],
            "unanswered": [a["what"] for k, a in acts.items() if k.startswith("silent:") and a["what"].startswith("No reply")],
            "main": {"red": main["red"], "running": main["running"], "ship_error": main["ship_error"],
                     "stop": ((tick.get("stopped") or {}).get("main") or {}).get("why"),
                     "ready": len(ours & commits(shipped, main["covered"])) if shipped else 0,
                     "unshipped": len(ours & commits(shipped, "main")) if shipped else 0},
            "builders": settings["builders"], "ship": settings["ship"], "disk_gb": disk_gb}


# ---- the file ----

def save(path, text, write, now):
    """Written only when it says something new; the date line alone at most every 5 minutes, so an open page stays still."""
    path = Path(path)
    try:
        old = path.read_text(encoding="utf-8")
        age = now.timestamp() - path.stat().st_mtime
    except (OSError, ValueError):
        old, age = None, 0
    if old == text or (old is not None and old.split("\n", 1)[1:] == text.split("\n", 1)[1:] and age < RENEW.total_seconds()):
        return False
    write(path, text)
    return True
