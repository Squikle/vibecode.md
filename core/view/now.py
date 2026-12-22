"""`Now.md`: where are we, what waits on the owner, what is there to try, why is nothing running.

`page(f)` makes the text out of what `facts.collect` gives, and touches nothing.
`save(...)` writes a page only when it says something new. Titles only: no id and no sha reaches the page.
"""
import re
from datetime import datetime, timedelta
from pathlib import Path

GOOD_FOR = timedelta(minutes=15)      # after the last good tick
RENEW = timedelta(minutes=5)          # a page with nothing new: only its date is renewed, this often
SILENT = timedelta(minutes=70)        # at work, but no sign of life
HELD = timedelta(minutes=60)          # a merge held up this long waits on the owner
DAY_STARTS = 6                        # "today": work goes on past midnight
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
CHECKING = {                          # (tests still owed, review still owed)
    (True, True): "built; tests and review run side by side",
    (True, False): "reviewed; the tests still run",
    (False, True): "tests passed; the review still runs",
    (False, False): "built, being checked",
}
STOPS = {"2 red gates": "the tests failed twice", "second changes": "the review found something twice"}
NO_TRY = re.compile(r"^(try spec:\s*)?(none|nothing|no |n/a|-+$)", re.I)
TIME = re.compile(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d(?::\d\d)?)(?:[.,]\d+)?\s*(?:([zZ])|([+-]\d\d):?(\d\d))?")


# ---- words ----

def stamp(value):
    """The one reader of times: local time out of an ISO text with or without a zone, or out of seconds since 1970; None
    for anything else. By hand, as Python 3.10 reads fewer forms than 3.14."""
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if value < 1e9:                                 # 2001: a count, not a time
                return None
            return datetime.fromtimestamp(value).replace(microsecond=0)
        day, clock, utc, hours, minutes = TIME.fullmatch(value.strip()).groups()
        zone = "+00:00" if utc else f"{hours}:{minutes}" if hours else ""
        at = datetime.fromisoformat(f"{day}T{clock}{zone}")
        return at.astimezone().replace(tzinfo=None) if zone else at
    except (AttributeError, ValueError, OverflowError, OSError):
        return None


def when(at, now):
    """12:40 today, Sat 12:40 this week, 3 Dec 12:40 before that."""
    if at is None:
        return "unknown"
    if at.date() == now.date():
        return f"{at:%H:%M}"
    return f"{at:%a %H:%M}" if timedelta(0) <= now - at < timedelta(days=6) else f"{at.day} {at:%b %H:%M}"


def clean(text, limit=90, code=False):
    """One line that Markdown shows as it was written. `code`: what stands between two backticks stays code."""
    text = re.sub(r"\s+", " ", str(text)).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"
    if code and text.count("`") % 2:                                          # a backtick with no partner
        text = "".join(text.rsplit("`", 1))
    text = re.sub(r"%{2,}", "%", text)                                        # Obsidian hides what follows %%
    parts = text.split("`") if code else [text]
    return "`".join(p if i % 2 else re.sub(r"([\\`*_~&<>\[\]#$=])", r"\\\1", p) for i, p in enumerate(parts))


def plain(text, names, limit=160):
    """A line written by code: ids become titles, shas and folders go. All in one pass, so no title is changed."""
    text = re.sub(r"(?:[A-Za-z]:[\\/]|/)[^:*?\"<>|\n]*?[\\/]\.work[\\/]([^\\/\n]+)[\\/]([\w.-]+)",
                  lambda m: f"{m[2]} of {m[1]}" if m[1] in names else m[2], str(text))
    ids = "|".join(re.escape(b) for b in sorted(names, key=len, reverse=True)) or "(?!)"
    found = re.compile(rf"(?<![\w-])(?P<id>{ids})(?![\w-])|(?P<ses>\bses_\w+)"
                       r"|\s*(?:\b(?:at|head|sha)\b[ =]*)?(?<![\w-])(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}(?![\w-])")
    return clean(found.sub(lambda m: f'"{names[m["id"]]}"' if m["id"] else "a session" if m["ses"] else "", text), limit)


def some(n, one, many):
    return f"{n} {one if n == 1 else many}"


def try_line(report):
    """What `## Try` of a report says, in one line; None when there is nothing to see."""
    part = re.search(r"^## Try\b[^\n]*\n(.*?)(?=^## |\Z)", report, re.M | re.S)
    steps = [re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", line).strip() for line in part[1].splitlines()] if part else []
    steps = [s for s in steps if s]
    if not steps or NO_TRY.match(steps[0]):
        return None
    return clean(" ".join(s if s[-1] in ".:;,!?" else s + "." for s in steps[:3]), 160, code=True).rstrip(".")


# ---- the page ----

def job(b, text):
    return f"- **{clean(b['title'])}**: {text}"


def moving(b, now):
    text = CHECKING[b["testing"], b["reviewing"]] if b["state"] == "checking" else MOVING.get(b["state"])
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
        if b["wait"]:
            return f"starts when a builder is free, all {f['builders']} are busy" if f["builders"] else "starts when a builder is free"
        return "starts in a few minutes" if f["opens"] else "waits until the coordinator starts it"
    if f["main"]["red"]:
        return "done and checked; goes in once the tests of the main version pass again"
    if f["main"]["unread"]:
        return "done and checked; goes in once the record of the main version can be read again"
    if b.get("held_why"):
        return f"done and checked; held up since {when(b['held'], now)}: {plain(b['held_why'], f['names'])}"
    return "done and checked; " + ("goes in by itself in a few minutes" if f["merges"] else "waits until the coordinator merges it")


def waits(f):
    """[(row)], the ones where something stands still first."""
    now, rows = f["now"], []
    for m in f["unanswered"]:
        rows.append(f"- **{plain(m, f['names'])}** Ask again in that chat")
    for b in f["batches"]:
        if b.get("held") and now - b["held"] >= HELD and not f["main"]["red"]:
            rows.append(job(b, f"done, but cannot go in since {when(b['held'], now)}: {plain(b['held_why'], f['names'])}. "
                               "Yours? Save it with a commit, or tell the coordinator"))
        if b["needs_yes"]:
            n = some(len(b["needs_yes"]), "old test", "old tests")
            stands = "It stands still until you answer" if b["state"] == "asking" else "Needed before it goes in"
            rows.append(job(b, f"may it delete {n}? {stands}. Say `yes, delete them`, or ask the coordinator which"))
    for a in f["asks"]:
        pick = "It is **not done** until you say so" if undone(a) else f"Went with **{clean(a['pick'], 60)}**"
        about = f" ({clean(a['title'], 60)})" if a.get("title") else ""
        rows.append(f"- **Question {a['n']}: {clean(a['ask'], 160)}** {pick}{about}")
    if ship_now(f):
        n = f["main"]["ready"]
        rows.append(f"- **Ship {some(n, 'finished job', 'finished jobs')}?** Tested together, all green. Say `ship it`")
    return rows


def undone(a):
    return a["pick"].strip().lower() == "not done"


def ship_now(f):
    return bool(f["ship"] == "hand" and f["main"]["ready"] and not f["main"]["red"])


def stuck(f):
    """The rows about the main version, about jobs, and about what the kit itself could not do."""
    now, names = f["now"], f["names"]
    main, jobs = [], []
    if f["main"]["red"]:
        main.append("- **The main version**: its tests fail. Finished jobs wait until that is fixed")
    elif f["main"]["stop"] or f["main"]["unread"]:
        main.append(f"- **The main version**: {plain(f['main']['stop'] or f['main']['unread'], names)}")
    elif f["main"]["lost"]:
        main.append("- **The main version**: the test of everything together broke off with no result. "
                    + ("It starts again by itself" if f["tests_again"] else "The coordinator starts it again"))
    for b in f["batches"]:
        if b["state"] == "stopped":
            jobs.append(job(b, f"{stop_text(b, names)}, since {when(b['since'], now)}"))
        elif b.get("after_error"):
            jobs.append(job(b, f"merged, but a step after it failed: {plain(b['after_error'], names)}"))
    return main, jobs, [f"- **The kit itself**: {plain(why, names)}" for why in f["trouble"]]


def why_quiet(f, lined, halted):
    """Why no job moves."""
    if f["first"]:
        return "there is none yet, see Start here"
    if f["partial"] and not lined and not halted:
        return "not every record can be read, see Stuck"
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


def start_here(f):
    """What to do first, in a project that never had a job."""
    place, agent = f.get("folder"), f.get("agent")
    chat = "Open a chat of your coding tool in " + (f"`{place}`" if place else "this project") + (f", with the agent `{agent}`" if agent else "")
    return ["", "## Start here", f"1. {chat}.", "2. Say there what you want built or changed, in your own words.",
            "3. It becomes a job. Come back to this page: it says what moves, what waits on you and what you can try."]


def page(f):
    now, kit = f["now"], f.get("kit", "kit")                # `kit`: how the command is typed in this project
    asked = waits(f)
    going = [job(b, moving(b, now)) for b in f["batches"] if b["state"] in MOVING or b["state"] == "checking"]
    main, halted, own = stuck(f)
    lined = [job(b, in_line(b, f)) for b in f["batches"] if b["state"] in ("queued", "mergeable")]
    see, inside = merged(f)
    n_done = len(see) + len(inside)

    head = [some(len(asked), "thing waits on you", "things wait on you") if asked else "Nothing waits on you"]
    if f["partial"]:                                        # what cannot be read may wait too
        head = [f"At least {head[0]}" if asked else "Not every record can be read, so something may wait on you: see Stuck"]
    jobs = [some(len(going), "job moves", "jobs move")] if going else []
    jobs += [f"{len(halted)} stuck"] if halted else []
    jobs += [f"{len(lined)} in line"] if lined else []
    if not going:
        head.append(f"No job moves: {why_quiet(f, lined, halted)}")
    if jobs:
        head.append(", ".join(jobs))
    if main or own:
        head.append("The kit or the main version needs care, see Stuck")
    if n_done:
        head.append(f"{n_done} merged today" + (f", {len(see)} of them you can try" if see else ""))

    if f["last_ok"]:
        until = f["last_ok"] + GOOD_FOR
        out = [f"Good until {until:%a} {until.day} {until:%b}, {until:%H:%M}. After that it is out of date: "
               f"tell the coordinator, or run `{kit} tick once`."]
    else:
        out = [f"Not kept up to date yet. Tell the coordinator, or run `{kit} tick once`."]
    out += ["", f"**{'. '.join(head)}.**"]
    out += start_here(f) if f["first"] else []
    more = []

    def section(name, rows, intro=None):
        if rows:
            out.extend(["", f"## {name}"] + ([intro, ""] if intro else []) + rows[:ROWS])
            if len(rows) > ROWS:
                out.append(f"- and {len(rows) - ROWS} more, under The rest")
                more.extend(rows[ROWS:])

    first = f["asks"][0]["n"] if f["asks"] else None
    fine = next((f"`{a['n']} ok`, or " for a in f["asks"] if not undone(a)), "")    # "ok" to "not done" would read as "do it"
    section("Waits on you", asked, "Answer in the coordinator chat"
            + (f". A question by its number: {fine}`{first}` and your own words. No answer: it stays as it is."
               if first else "."))
    section("Moving", going)
    section("Stuck", main + halted + own, "The coordinator decides these, you need not.")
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
    if f["builders"] and f["ship"]:
        more.append(f"- Settings: at most {some(f['builders'], 'job is', 'jobs are')} built at once; "
                    + ("finished work stays on this machine, as the project has no remote" if not f["main"]["remote"] else
                       "finished work ships when you say so" if f["ship"] == "hand" else "finished work ships by itself"))
    out += ["", "## The rest", *more] if more else []
    return "\n".join(out) + "\n"


# ---- the file ----

def save(path, text, write, now):
    """Written only when it says something new; the date line alone at most every 5 minutes, so an open page stays still."""
    path = Path(path)
    try:
        old = path.read_text(encoding="utf-8")
        age = now.timestamp() - path.stat().st_mtime
    except (OSError, ValueError):
        old, age = None, 0
    same = old is not None and old.split("\n", 1)[1:] == text.split("\n", 1)[1:]
    if old == text or same and 0 <= age < RENEW.total_seconds():
        return False
    write(path, text)
    return True
