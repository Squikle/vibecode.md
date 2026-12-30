"""`Now.md`: where are we, what waits on the owner, what is there to try, why is nothing running.

`page(f)` makes the text out of what `facts.collect` gives, and touches nothing.
`save(...)` writes a page only when it says something new. Titles only: no sha reaches the page, and an id only in a
line to push.
"""
import hashlib
import re
from datetime import datetime, timedelta
from pathlib import Path

from branch import server
from find.mask import mask
from view import files

GOOD_FOR = timedelta(minutes=15)      # after the last good tick
RENEW = timedelta(minutes=5)          # a page with nothing new: only its date is renewed, this often
SILENT = timedelta(minutes=70)        # at work, but no sign of life
WANTED = timedelta(minutes=5)         # a step nobody has taken up by the next tick
NIGHT = timedelta(hours=30)            # a red night older than this tells nothing of today
HELD = timedelta(minutes=60)          # a merge held up this long waits on the owner
LATE = timedelta(minutes=5)          # after its start: a role that ended without its file is no role that has just begun
DAY_STARTS = 6                        # "today": work goes on past midnight
SHOWN = 180                           # signs of a pin, the plug-in keeps 200
ROWS = 5                              # rows a section shows; more go to "The rest"
DISK_GB = 20                          # under this no job is started

# state -> what happens now; `checking`, `mergeable` and `queued` depend on more and have their own function
FACTS = {
    "red": "the tests failed",
    "changes": "the review found something",
    "conflict": "clashes with a job that merged first",
}
MOVING = {
    "building": "being built",
    **{state: f"{fact}, being fixed" for state, fact in FACTS.items()},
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
SHIPS = {"hand": "finished work goes to the server when you say so", "auto": "finished work goes to the server by itself",
         "request": "finished work goes to the server by your merge requests"}
OWNERS = "the owner stopped its"             # so begins the reason of a stop that the owner made: `tick/rules/breaker.py`
STOPS = {"2 red gates": "the tests failed twice", "second changes": "the review found something twice",
         OWNERS: "you stopped it (to go on: write in its chat, or tell the coordinator)"}
WHYS = (("the plan \\S+ is not checked yet", "its plan is not checked yet"), ("its status: needs grooming", "not planned in detail yet"),
        ("its spec \\S+ is not there", "its description is missing"), (", which is no row, and nothing shows it as merged", ", which is nowhere in the backlog"),
        (", which is being built$", ", which is at work"), ("^it has no name: .*", "it has no name, the coordinator gives it one"))
SPENDS = "Context "                     # what follows it in a line changes with every step: no news
OLDEST = ", the oldest since "          # nor is the age behind this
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


def when(at, now=None):
    """12:40 today, Sat 12:40 this week, 3 Dec 12:40 before that, or when nobody knows which day it is read."""
    if at is None:
        return "unknown"
    if now is None:
        return f"{at.day} {at:%b %H:%M}"
    if at.date() == now.date():
        return f"{at:%H:%M}"
    return f"{at:%a %H:%M}" if timedelta(0) <= now - at < timedelta(days=6) else f"{at.day} {at:%b %H:%M}"


def day(at, now):
    return "today" if at.date() == now.date() else f"{at:%a} {at.day} {at:%b}"


def clean(text, limit=90, code=False):
    """One line that Markdown shows as it was written. `code`: what stands between two backticks stays code. Every text on the page and
    in a note comes through here, so no key gets out; before the cut, as half a key looks like none."""
    text = re.sub(r"\s+", " ", mask(str(text))).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"
    if code and text.count("`") % 2:                                          # a backtick with no partner
        text = "".join(text.rsplit("`", 1))
    text = re.sub(r"%{2,}", "%", text)                                        # Obsidian hides what follows %%
    parts = text.split("`") if code else [text]
    return "`".join(p if i % 2 else re.sub(r"([\\`*_~&<>\[\]#$=])", r"\\\1", p) for i, p in enumerate(parts))


def plain(text, names, limit=160):
    """A line written by code: ids become titles, shas and folders go. All in one pass, so no title is changed."""
    folder = r"(?:[A-Za-z]:[\\/]|/)[^:*?\"<>|\n]*?[\\/]"
    text = re.sub(folder + r"\.work[\\/]([^\\/\n]+)[\\/]([\w.-]+)",
                  lambda m: f"{m[2]} of {m[1]}" if m[1] in names else m[2], str(text))
    text = re.sub(folder + r"\.kit[\\/]", ".kit/", text)  # else a long folder takes the room of what is wrong
    ids = "|".join(re.escape(b) for b in sorted(names, key=len, reverse=True)) or "(?!)"
    found = re.compile(rf"(?<![\w-])(?P<id>{ids})(?![\w-])|(?P<ses>\bses_\w+)"
                       r"|\s*(?:\b(?:at|head|sha)\b[ =]*)?(?<![\w-])(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}(?![\w-])")
    return clean(found.sub(lambda m: f'"{names[m["id"]]}"' if m["id"] else "a session" if m["ses"] else "", text), limit)


def unmarked(text):
    """The same words where nothing reads Markdown. Every text of a pin and of a notice comes through here, so no key gets out."""
    return re.sub(r"\*\*|\\(?=[\\`*_~&<>\[\]#$=])", "", mask(text))


def span(took):
    """45 min, 2 h 10 min, 1 day 3 h."""
    minutes = max(round(took.total_seconds() / 60), 1)
    hours, days = minutes // 60, minutes // 1440
    return f"{some(days, 'day', 'days')} {hours % 24} h" if days else f"{hours} h {minutes % 60} min" if hours else f"{minutes} min"


def some(n, one, many):
    return f"{n} {one if n == 1 else many}"


# ---- the page ----

def job(b, text):
    return f"- **{clean(b['title'])}**: {text}"


def clock(at, f):
    """A time and never an age: a file may be read long after it was written. `dated`: it does not say when that was."""
    return when(at, None if f.get("dated") else f["now"])


def at_work(b):
    return b["state"] in MOVING or b["state"] == "checking"


def work(b, f):
    """(`moves`, `silent`, `unseen` or `stuck`; the words) of a job in somebody's hands. Only a session with a sign of life makes it
    "being built"; `life` is what `facts` found out about that session."""
    since = f"since {clock(b['since'], f)}"
    if b["state"] == "checking":
        says, fact = CHECKING[b["testing"], b["reviewing"]], "built, the tests run" if b["testing"] else "the tests passed"
    else:
        says, fact = MOVING[b["state"]], FACTS.get(b["state"])
    if b["state"] == "gate-lost" and not f["tests_again"]:
        return "stuck", f"the tests broke off, {since}, and nobody starts them again by itself"
    soon = due(b, f)
    if not b.get("life"):                                   # no session owes it anything: the gate or the tick has it
        return "moves", f"{says}, {since}{soon}"
    (kind, at, why), who, lead = b["life"], b["who"], f"{fact}; " if fact else ""
    if kind == "works":
        return "moves", f"{says}, {since}{soon}. Last sign of life {clock(at, f)}" + (f". Its model {b['stands']}" if b.get("stands") else "")
    if kind == "unseen":
        return "unseen", f"{lead}with its {who} {since}; whether it is at work cannot be seen"
    if kind == "wanted":
        late, since = f["now"] - at >= WANTED, f"since {clock(at, f)}"
        return "stuck" if late else "moves", f"{lead}no {who} works on it, {since}" if late else f"{lead}goes to its {who}, {since}"
    if kind == "asks":
        failed = f". Its last turn failed {clock(why[0], f)}: {plain(why[1], f['names'])}" if why else ""
        return "asks", f"{says}, {since}; waits for your answer until {clock(at, f)}{failed}"
    if kind == "silent":
        return "silent", f"{lead}its {who} is silent, last sign of life {clock(at, f)}"
    return "stuck", f"{lead}its {who} {'failed' if why else 'stopped'} {clock(at, f)}" + (f": {plain(why, f['names'])}" if why else "")


def due(b, f):
    """When it should be in the project, as clock times, to ten minutes: more would say more than anybody knows."""
    if not b.get("expected"):
        return ""
    low, high = (at - timedelta(minutes=at.minute % 10, seconds=at.second) for at in b["expected"])
    if f["now"] > b["expected"][1]:
        return f". Was expected by {clock(high, f)}"
    return f". Expected between {clock(low, f)} and {clock(high, f)}" if f["now"] < low < high else f". Expected by {clock(high, f)}"


def took(b):
    if not b.get("took"):
        return []
    long, low, high = b["took"]
    in_hours = high >= 1
    said = " to ".join(dict.fromkeys(f"{round(x, 1):g}" if in_hours else f"{round(x * 60)}" for x in (low, high)))
    return [f"Took {span(long)}, estimate {said} {'h' if in_hours else 'min'}"]


def walked(b, names):
    """What a robot saw that did these steps in the merged code."""
    if not b.get("walk"):
        return []
    kind, n, *more = b["walk"]
    if kind == "ok":
        return ["Walked: ok" + (f", but {n} of {more[0]} steps were not walked" if n else "")]
    if kind in ("partly", "red", "unsure"):
        return [{"partly": "Walked, but for: ", "red": "**Walked: failed**, ", "unsure": "Walked, but nobody could judge it: "}[kind] + plain(n, names).rstrip(".")]
    step, error, picture = more
    return [f"**Walked: step {n} failed**, {clean(step, 80).rstrip('.')}: {clean(error, 160).rstrip('.')}" + (f" ([picture]({picture}))" if picture else "")]


def stop_text(b, names):
    if "merged_at" in b:
        return f"its work is in the main version, only {left_undone(b['why'], names)}"
    return next((v for k, v in STOPS.items() if k in b["why"]), None) or plain(b["why"], names)


def left_undone(why, names):
    """What stands still of a job whose work is in `main`, and why."""
    rule, _, text = why.partition(" failed twice: ")
    return f"{'a step after the merge' if rule == 'merge' else 'the clean-up after it'} stands still: {plain(text or why, names)}"


def to_send(b, f):
    """The server alone merges (`ship` is `request`, the rule `merge` not live): the owner pushes a finished job."""
    return b["state"] == "mergeable" and f["sends"]


def look_first(sha):
    """The warning before a push by hand, with the names of files in it. Never cut: what it says last is when to send all the same. Word by
    word: in one piece the mask takes its own "a password or key is in it: ..." for a key, and hides the rest of the warning."""
    return " ".join(clean(word, len(word) + 99) for word in server.look_first(sha).split(" "))


def send_it(b):
    return f"ready, tested and reviewed. {look_first(b['ready']['head'])}Send it: `{server.push(b)}`, then a merge request. Once that is in, tell the coordinator"


def in_line(b, f):
    soon = "by itself" if f.get("dated") else "in a few minutes"
    if b["state"] == "queued":
        if f["disk_gb"] is not None and f["disk_gb"] < DISK_GB:
            return f"not started: only {f['disk_gb']:.0f} GB of disk left, jobs start again at {DISK_GB} GB"
        if b["behind"]:
            return f"starts after \"{clean(b['behind'])}\", it changes the same files"
        if b["wait"]:
            return f"starts when a builder is free, all {f['builders']} are busy" if f["builders"] else "starts when a builder is free"
        return f"starts {soon}" if f["opens"] else "waits until the coordinator starts it"
    if f["main"]["red"]:
        return "done and checked; goes in once the tests of the main version pass again"
    if f["main"]["unread"]:
        return "done and checked; goes in once the record of the main version can be read again"
    if b.get("held_why"):
        return f"done and checked; held up since {clock(b['held'], f)}: {plain(b['held_why'], f['names'])}"
    return "done and checked; " + ("goes in " + soon if f["merges"] else "waits until the coordinator merges it")


def waits(f):
    """[(its key, the row, the same as a pin or a notice says it)]: first the questions somebody waits on, the soonest on top, then
    the others where something stands still."""
    now, rows, first = f["now"], [], []
    for key, m in f["two_chats"]:                           # by the pair: what runs changes, and is no new case
        rows.append((f"two:{hashlib.sha256(key.encode()).hexdigest()[:8]}", f"- **{plain(m, f['names'])}**", plain(m, f["names"])))
    for m in f["unanswered"]:
        says = plain(m, f["names"])
        rows.append((f"reply:{hashlib.sha256(m.encode()).hexdigest()[:8]}", f"- **{says}** Ask again in that chat", f"{says} Ask again in that chat"))
    for b in f["batches"]:
        if b.get("held") and now - b["held"] >= HELD and not f["main"]["red"]:
            rows.append((f"held:{b['id']}", job(b, f"done, but cannot go in since {when(b['held'], now)}: {plain(b['held_why'], f['names'])}. "
                               + ("Yours? Save it with a commit, or tell the coordinator" if not re.search("git is at work|only line ends differ", b["held_why"])
                                  else "The coordinator knows what helps")), f"\"{b['title']}\" is done, but cannot go in: {plain(b['held_why'], f['names'])}"))
        if to_send(b, f):
            rows.append((f"push:{b['id']}", job(b, send_it(b)), f"\"{b['title']}\" is ready, tested and reviewed. The line to send it is on the page"))
    for a in f["asks"]:
        about = f" ({clean(a['title'], 60)}{', already ' + a['ended'] if a['ended'] else ''})" if a.get("title") else ""
        ticked = " You ticked its pin off, but no answer came with that." if a["n"] in f.get("ticked", ()) else ""
        by = f" (until {a['limit']:%H:%M})" if a.get("limit") else ""       # it stays when that time is over: a new text would open a pin that was ticked off
        (first if a.get("until") else rows).append((f"question:{a['n']}", f"- **Question {a['n']}: {clean(a['ask'], 160)}**{about}{ticked} {standing(a, f)}",
                     _in_short(a, f"Question {a['n']}{by}: {a['ask']}")))
    for x in f.get("left_out") or []:
        what = f"{'Gone with' if x.get('gone') else 'Left out of'} {{}}: {{}}"
        want = f"Do you want it{' back' * x.get('gone', False)}? Say `{x['row']} yes` or `{x['row']} no`" + ". Until then nothing new goes on the server" * bool(f["main"]["remote"] and _holds(x))
        why = clean(x["why"], 160).rstrip(".")
        rows.append((f"left:{x['row']}", f"- **{what.format(clean(x['title'], 60), clean(x['what'], 160))}** {why}. {want}",
                     what.format(clean(x["title"], 40), clean(x["what"], 40)) + ". " + want.replace("`", '"')))
    if ship_now(f):
        m, how = f["main"], "Say `ship it`"
        if f["ship"] == "request":                          # the tested commit by its sha: `main` may move on after the line was copied
            how = f"{look_first(m['tested'])}`git push origin {m['tested'][:12]}:refs/heads/ship-{m['newest']}`, then a merge request. Once that is in, tell the coordinator" \
                if m["unshipped"] == m["ready"] else "The line to push comes here once the newest job is tested too"
            how = "The coordinator sends it and gives you the link. Merge it there, then tell the coordinator" if f["send"] else how
        first_yes = any(map(_holds, f.get("left_out") or []))
        how = "First your yes or no to what is gone, above" if first_yes else how
        rows.append(("ship", f"- **Put {some(m['ready'], 'finished job', 'finished jobs')} on the server?** Already in the project on this machine, "
                     f"tested together, all green. {how}", "Put the finished jobs on the server? They are tested together, all green" + ". First your yes or no to what is gone" * first_yes))
    return first + rows


def _holds(x):
    """Does this thing that a job left out keep the next ones off the server? (`missing.holding`)"""
    return not x.get("out") and x.get("gone", True)


def urgency(a, until):
    """Sorts open questions: somebody waits `until` then, nothing is done, the work went on."""
    return 0 if until else 1 if undone(a) else 2, until or datetime.min


def block(a, stands, how="They type:", show=str, link="More to read: {}".format):
    """The lines under a question, from its `pick`, `others` and `ask.parts`, for every place that shows it; `stands`: what is so without an answer."""
    more = [f"{stands}{'. ' * bool(stands)}{_held(a, show)}" if a.get("holds") else stands, *([link(a["open"])] if a.get("open") else [])]
    if not a.get("answers"):
        return [" | ".join([a["pick"], *(a["others"] or [])]), *more]
    *some, last = [f'"{show(x)}"' for x in a["say"]]
    return [*(f"{show(x['answer'])}{' (our pick)' * (x['answer'] == a['pick'])} = {show(x['does'])}" for x in a["answers"]), *more,
            f"{how} {' or '.join([', '.join(some)] * bool(some) + [last])}"]


def _held(a, show=str):
    return f"Waits for it: {'nothing' if a['holds'] == 'none' else show(a['holds'])}"


def _in_short(a, asks):
    """The same for a pin and a notice, but for what to type: whole or, where that is too long, the answers alone and where the rest stands. Half of it would hide what the last answer does."""
    if a.get("answers"):
        whole = f"{asks} " + ". ".join(x.rstrip(".") for x in block(a, "It is not done until you say so" if undone(a) else "")[:-1])
        short, more = f"{asks} ({' / '.join(x['answer'] for x in a['answers'])})", "What each answer does: /whatsup or Now.md"
    else:
        whole = short = asks + (f" ({' / '.join([a['pick'], *a['others']])})" if a.get("others") else "") + (f" {_held(a)}" if a.get("holds") else "")
        more = "All of it: /whatsup or Now.md"
    if len(mask(whole)) <= SHOWN:
        return whole
    few = mask(short)
    return f"{few if len(few) + len(more) < SHOWN else few[:SHOWN - len(more) - 2].rsplit(' ', 1)[0] + '…'} {more}"


def standing(a, f):
    """What becomes of a question without an answer, and what else there is to choose: in a list under its row, where it says what each answer does."""
    pick = f"**{clean(a['pick'], 60)}**"
    says = "It is **not done** until you say so" if undone(a) else f"Waits for you until {when(a['until'], f['now'])}, then goes on with {pick}" if a.get("until") \
        else f"Went with {pick}" + (f" at {when(a['taken'], f['now'])}" if a.get("taken") else "") if a.get("taken") or not a.get("limit") \
        else f"No answer by {when(a['limit'], f['now'])}, so the work goes on with {pick}"
    if a.get("answers"):
        rows = block(a, says, "Say", lambda x: clean(x, 160), lambda to: f"[More to read](<{re.sub('[<> ]', '', mask(to))}>)")
        return "\n    - ".join([f"Asked {when(a['asked'], f['now'])}.", *rows])
    more = [f"Or: {'; '.join(clean(x, 60) for x in a['others'])}"] * bool(a.get("others")) + ([_held(a, lambda x: clean(x, 160))] if a.get("holds") else [])
    return ". ".join([says, *more]) + "." * bool(more)


def undone(a):
    return a["pick"].strip().lower().startswith("not done")


def pick_does(a):
    """What the choice that was taken does, to stand behind its name."""
    does = next((x["does"] for x in a.get("answers") or [] if x["answer"] == a["pick"]), None)
    return f" = {clean(does, 160).rstrip('.')}" if does else ""


def went_on(a):
    return f"**Question {a['n']}: {clean(a['ask'], 160)}** Went on without your answer: **{clean(a['pick'], 60)}**{pick_does(a)} ({clean(a['title'], 60)})"


def undelivered(f):
    """What the owner answered, and nobody who could act on it has it."""
    return [f"- **Your answer to question {a['n']} reached nobody**: \"{clean(a['answer'], 160)}\" to \"{clean(a['ask'], 160)}\", as {plain(a['why'], f['names'])}. "
            "It stays here until a job has it" for a in f.get("lost") or []]


def ship_now(f):
    return bool(f["ship"] in ("hand", "request") and f["main"]["ready"] and not f["main"]["red"] and not f["main"]["behind"])


def stuck(f):
    """The rows about the main version, about jobs, and about what the kit itself could not do."""
    now, names = f["now"], f["names"]
    main, jobs = [], []
    if f["main"]["red"]:
        main.append("- **The main version**: its tests fail. Finished jobs wait until that is fixed")
    elif f["main"]["unread"] or f["main"]["stop"]:
        main.append(f"- **The main version**: {plain(f['main']['unread'] or f['main']['stop'], names)}")
    elif f["main"]["lost"]:
        main.append("- **The main version**: the test of everything together broke off with no result. "
                    + ("It starts again by itself" if f["tests_again"] else "The coordinator starts it again"))
    for b in f["batches"]:
        if b["state"] == "stopped":
            jobs.append(job(b, f"{stop_text(b, names)}, since {when(b['since'], now)}"))
        elif at_work(b) and work(b, f)[0] == "stuck":
            jobs.append(job(b, work(b, f)[1]))
        elif b.get("after_error"):
            jobs.append(job(b, f"merged, but a step after it failed: {plain(b['after_error'], names)}"))
    if (night := f.get("night")) and night["red"] != 0 and night["on"] and night["at"] and now - night["at"] < NIGHT:
        main.append(f"- **The tests of the night**: {night['red'] or 'they'} failed, {when(night['at'], now)}")
    return main, jobs, [f"- **The kit itself**: {plain(why, names)}" for why in f["trouble"]]


def ended(f):
    """Roles that were to write a plan or a design, and stopped before it was there."""
    return [f"- **{role_name(x['role'])}**, {plain(x['title'], f['names'])}: ended without handing in its work, started {when(x['since'], f['now'])}" for x in f.get("ended") or []]


def alone(f):
    """Roles that began because work waited for them, and nobody asked the owner first: why, and what it will cost."""
    names = {**(f.get("next_names") or {}), **f["names"]}
    return [f"- **{role_name(x['role'])}** began without your ask: {plain(x['why'].replace('`', ''), names, 400)}" for x in f.get("alone") or []]


def role_name(role):
    return clean(str(role).replace("-", " ").replace("_", " ")).capitalize()


def at_hand(f):
    """Who is at work. The numbers are those of `kit tally cost`; they stand last, as they change with each step (`_news`)."""
    out = []
    for x in f.get("at_hand") or []:
        room, usd, cached = x.get("limit"), x.get("usd"), x.get("cached")
        spends = [f"{x['context']:,}" + (f" of {room:,} tokens ({x['context'] / room:.0%})" if room else " tokens")] if x.get("context") is not None else ["unknown"]
        spends += [f"${usd:,.2f}" if usd is not None else "cost unknown"]
        spends += [f"{cached:.0%} of what it reads comes from the cache" if cached <= 1 else f"{cached:,} tokens from the cache"] if cached is not None else []
        out.append(f"- **{role_name(x['role'])}**, {plain(x['topic'] or 'no topic', f['names'])}: since {when(x['since'], f['now'])}. {SPENDS}{', '.join(spends)}")
    return out


def noticed(f):
    """(what the watch sees and what upkeep is due; what was set aside, until its day)"""
    now, names, rows, aside = f["now"], f["names"], [], []
    for x in f.get("watched") or []:
        what, why = plain(x["what"].replace("`", ""), names).rstrip("."), f": {plain(x['why'], names)}" if x.get("why") else ""
        if x["until"] and x["until"].date() > now.date():
            aside.append(f"- Set aside until {day(x['until'], now)}: {what}" + (f" ({why[2:]})" if why else ""))
        else:
            rows.append(f"- {what}" + (f", since {when(x['since'], now)}" if x["since"] else "") + (f". It was set aside until {day(x['until'], now)}{why}" if x["until"] else ""))
    rows += [f"- Upkeep is due: {plain(x['kind'], names)}" + (f", {plain(x['why'], names)}" if x.get("why") else "") for x in f.get("due") or []]
    return rows + [f"- An old pin may go, its job is merged: {plain(x, names)}" for x in f.get("old_pins") or []], aside


def coming(f):
    names, out = {**f["names"], **(f.get("next_names") or {})}, []
    for x in f.get("next") or []:
        why = x["why"].replace("`", "")
        for old, new in WHYS:
            why = re.sub(old, new, why)
        parts = f". Its plan: {x['plan'][0]} of {x['plan'][1]} parts done" if x["plan"] else ""
        out.append(f"- **{clean(x['title'] or 'No name')}**: {plain(why, names) if why else 'can start'}{parts}")
    return out


def why_quiet(f, lined, halted, silent, asks):
    """Why no job moves. `lined`: what `in_line` says of each job there, so this promises no more than the rows do."""
    if f["first"]:
        return "there is none yet, see Start here"
    if asks:
        return "what is at work waits for your answer"
    if silent:
        return "what is at work gives no sign of life"
    if f["partial"] and not lined and not halted:
        return "not every record can be read, see Stuck"
    if f["disk_gb"] is not None and f["disk_gb"] < DISK_GB:
        return f"only {f['disk_gb']:.0f} GB of disk left"
    if any(to_send(b, f) for b in f["batches"]):
        return "what is finished waits for your push"
    for row, says in (("in a few minutes", "the next job starts or goes in within minutes"), ("until the coordinator", "what is in line waits for the coordinator"),
                      ("tests of the main version", "the tests of the main version fail"), ("", "what is in line waits")):
        if any(row in x for x in lined):
            return says
    return "what is open is stuck" if halted and any("merged_at" not in b for b in f["batches"]) else "no job is open. Tell the coordinator what you want next"


def merged(f):
    """(rows to try, titles with nothing to see), newest first."""
    done = sorted((b for b in f["batches"] if b.get("merged_at") and b["merged_at"] >= day_start(f["now"])),
                  key=lambda b: b["merged_at"], reverse=True)
    see = [job(b, ". ".join([b["try"], *walked(b, f["names"]), *took(b), *no_test(b)])) for b in done if b["try"]]
    inside = [clean(b["title"]) + (f" ({', '.join(notes)})" if notes else "") for b in done if not b["try"]
              for notes in [["went in without a review"] * bool(b["unreviewed"]) + [x[0].lower() + x[1:] for x in took(b)] + no_test(b)]]
    return see, inside


def no_test(b):
    """[why old tests went with this job], in the builder's words: to know, not to answer."""
    whys = [clean(x, 160, code=True).rstrip(".") for x in b["untested"][:ROWS]]
    more = len(b["untested"]) - len(whys)
    return [f"Old tests removed: {'; '.join(whys)}" + (f"; and {more} more" if more else "")] if whys else []


def queued(f):
    """The line that says what waits until the coordinator's turn has ended, if something does."""
    if not (rows := f.get("queued")):
        return []
    age = f["now"] - min(x["at"] for x in rows)
    minutes = max(round(age.total_seconds() / 60), 1)
    return ["", f"Waiting for the coordinator: {len(rows)}{OLDEST}{some(minutes, 'minute', 'minutes') if minutes < 60 else span(age)} ({clean(', '.join(dict.fromkeys(x['by'] for x in rows)))})"]


def day_start(now):
    start = now.replace(hour=DAY_STARTS, minute=0, second=0, microsecond=0)
    return start if now >= start else start - timedelta(days=1)


def shipping(f):
    m = f["main"]
    n = m["unshipped"] - (m["ready"] if ship_now(f) else 0)
    if not n:
        return []
    how = "the server's `main` has moved on and " + ("comes in first" if f["pulls"] else "the coordinator takes it in first") if m["behind"] else \
        "the tests fail, see Stuck" if m["red"] else "sending them failed and is tried again" if m["ship_error"] else \
        "the test of everything together runs now" if m["running"] else "the test of everything together comes next"
    return ["", f"{some(n, 'finished job is', 'finished jobs are')} not on the server yet: {how}."]


def start_here(f):
    """What to do first, in a project that never had a job."""
    place, agent = f.get("folder"), f.get("agent")
    chat = "Open a chat of your coding tool in " + (f"`{place}`" if place else "this project") + (f", with the agent `{agent}`" if agent else "")
    return ["", "## Start here", f"1. {chat}.", "2. Say there what you want built or changed, in your own words.",
            "3. It becomes a job. Come back to this page: it says what moves, what waits on you and what you can try."]


def kept_text(paths, seen):
    """Where words of the owner's went that stood in a file of the kit's. Said until they took them away from there."""
    if not paths:
        return []
    others = f" (and {len(paths) - 1} more beside it)" if len(paths) > 1 else ""
    return ["", f"Your own text from a file of the kit's is kept in `{paths[0]}`{others}. Take it away from there, and this line goes."
            + " **Git would store it: add `.work/` to `.gitignore`.**" * seen]


def page(f):
    now, kit = f["now"], f.get("kit", "kit")                # `kit`: how the command is typed in this project
    asked = [row for _, row, _ in waits(f)]
    hands = [(*work(b, f), b) for b in f["batches"] if at_work(b)]
    going = [job(b, text) for kind, text, b in hands if kind != "stuck"]
    moves, silent, unseen, asks = (sum(kind == x for kind, _, _ in hands) for x in ("moves", "silent", "unseen", "asks"))
    main, halted, own = stuck(f)
    line = [(b, in_line(b, f)) for b in f["batches"] if b["state"] in ("queued", "mergeable") and not to_send(b, f)]
    lined = [job(b, text) for b, text in line]
    see, inside = merged(f)
    (seen, aside), gone, words = noticed(f), ended(f), undelivered(f)
    n_done = len(see) + len(inside)

    head = [some(len(asked), "thing waits on you", "things wait on you") if asked else "Nothing waits on you"]
    if f["partial"]:                                        # what cannot be read may wait too
        head = [f"At least {head[0]}" if asked else "Not every record can be read, so something may wait on you: see Stuck"]
    jobs = [some(moves, "job moves", "jobs move")] if moves else []
    jobs += [some(asks, "waits for your answer", "wait for your answer")] if asks else []
    jobs += [f"{silent} silent"] if silent else []
    jobs += [f"{unseen} perhaps at work"] if unseen else []
    jobs += [f"{len(halted)} stuck"] if halted else []
    jobs += [f"{len(lined)} in line"] if lined else []
    if not moves and not unseen:
        head.append(f"No job moves: {why_quiet(f, [text for _, text in line], halted, silent, asks)}")
    if jobs:
        head.append(", ".join(jobs))
    if main or own:
        head.append("The kit or the main version needs care, see Stuck")
    if words:
        head.append(f"{some(len(words), 'answer', 'answers')} of yours reached nobody, see Stuck")
    if gone:
        head.append(f"{some(len(gone), 'chat', 'chats')} ended without the work")
    if n_done:
        head.append(f"{n_done} merged today" + (f", {len(see)} of them you can try" if see else ""))

    if f["last_ok"]:
        until = f["last_ok"] + GOOD_FOR
        out = [f"Good until {until:%a} {until.day} {until:%b}, {until:%H:%M}. After that it is out of date: "
               f"tell the coordinator, or run `{kit} tick once`."]
    else:
        out = [f"Made {now:%a} {now.day} {now:%b}, {now:%H:%M}, and not kept up to date. Tell the coordinator, or run `{kit} tick once`."]
    out += ["", f"**{'. '.join(head)}.**"]
    out += queued(f)
    out += kept_text(*f["kept"]) if f.get("kept") else []
    out += start_here(f) if f["first"] else []
    more = []

    def section(name, rows, intro=None, show=ROWS):
        if rows:
            out.extend(["", f"## {name}"] + ([intro, ""] if intro else []) + rows[:show])
            if len(rows) > show:
                out.append(f"- and {len(rows) - show} more, under The rest")
                more.extend(rows[show:])

    first = f["asks"][0]["n"] if f["asks"] else None
    fine = next((f"`{a['n']} ok`, or " for a in f["asks"] if not undone(a)), "")    # "ok" to "not done" would read as "do it"
    section("Waits on you", asked, "Answer in the coordinator chat"
            + (f". A question by its number: {fine}`{first}` and your own words. No answer: it stays as it is."
               if first else "."), max(ROWS, sum(bool(a["until"]) for a in f["asks"])))       # one that somebody waits on is never out of sight
    section("Went on without your answer", [f"- {went_on(a)}" for a in f["went_on"]],
            "These jobs are in the project already, so nothing waits. Fine so? Say its number and `ok`. Otherwise the number and your own words: a new job.")
    section("Moving", going)
    section("Who is at work", alone(f) + at_hand(f))
    section("Stuck", words + main + halted + gone + own, "The coordinator decides these, you need not.")
    section("In line", lined)
    section("Next in the backlog", coming(f))
    if n_done:
        section("Merged today: try it", see)
        if not see:
            out += ["", "## Merged today"]
        if inside:
            others = "; the others under The rest" if len(inside) > ROWS else ""
            out += [""] * bool(see) + [f"{'And ' if see else ''}{some(len(inside), 'job', 'jobs')} with nothing to see: "
                                       f"{'; '.join(inside[:ROWS])}{others}."]
    out += shipping(f)
    section("Noticed", seen, "The kit saw these by itself. The coordinator looks after them, you need not.")
    if (night := f.get("night")) and not any("tests of the night" in x for x in main):
        more.append(f"- The tests of the night: {'all passed' if night['red'] == 0 else str(night['red'] or 'they') + ' failed'}, {when(night['at'], now)}"
                    + ("" if night["red"] == 0 else ". No newer run" if night["on"] else ". They are switched off"))
    more += [f"- {f['next_more']} more in the backlog"] if f.get("next_more") else []
    more += aside
    more += [f"- Merged, nothing to see: {'; '.join(inside[ROWS:])}"] if len(inside) > ROWS else []
    more += [f"- Decided without you: {went_on(a)}" for a in f["decided"][:ROWS]]
    more += [f"- and {len(f['decided']) - ROWS} more decided without you, each in the note of its job"] if len(f["decided"]) > ROWS else []
    more += [f"- {some(f['settled'], 'question is', 'questions are')} settled. Which choice, by whom and when: ask the coordinator for `kit ask log`"] if f.get("settled") else []
    more += [f"- Replaced: {clean(old)}, by {clean(new)}" for old, new in f["replaced"]]
    more += [f"- Dropped today: {'; '.join(f['dropped'])}"] if f["dropped"] else []
    if f["builders"] and f["ship"]:
        more.append(f"- Settings: at most {some(f['builders'], 'job is', 'jobs are')} built at once; "
                    + ("finished work stays on this machine, as the project has no remote" if not f["main"]["remote"] else
                       SHIPS[f["ship"]]))
    out += ["", "## The rest", *more] if more else []
    return "\n".join(out) + "\n"


# ---- the file ----

def save(path, text, shelf, now):
    """Written only when it says something new; the date line and signs of life alone at most every 5 minutes, so an open page stays still. What
    the owner typed into it, or a file of theirs of that name, is kept."""
    path = Path(path)
    old = files.raw(path)
    if old is not None and files.intact(old):
        before, age = files.body_of(old), now.timestamp() - path.stat().st_mtime
        if before == text or _news(before) == _news(text) and 0 <= age < RENEW.total_seconds():
            return False
    shelf.put(path, files.seal("Now", text))
    return True


def _news(text):
    return re.sub(rf"(Last sign of life|\. {SPENDS}).*|(?<={OLDEST})[^(]*", "", text.partition("\n")[2])
