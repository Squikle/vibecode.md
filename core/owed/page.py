"""The list as the owner reads it: `kit owe`, the shorter one of the day, and the page `.work/owed/owed.md` with their messages whole."""
import hashlib
import re
import textwrap
from datetime import datetime, timedelta

from owed import book, hear, stand
from plan.table import EMPTY
from tick import facts

HAVE, FRESH = "have", "fresh"
HEADS = {stand.NOBODY: "\u26a0\ufe0f NOBODY HAS IT", stand.SURE: "\u2754 NOT SURE", stand.YOU: "\u23f3 WAITS FOR YOU",
         stand.WORK: "\U0001f682 AT WORK OR NEXT IN LINE", FRESH: "\u25cb JUST WRITTEN DOWN", HAVE: "\u2705 YOU HAVE IT, SINCE YESTERDAY"}
SHORT = {stand.NOBODY: "nobody has", stand.SURE: "not sure", stand.YOU: "wait for you", stand.WORK: "at work"}
WIDE, INDENT, RIGHT = 84, 20, 80  # characters of a line; where the text begins; where a group's number ends
A_GROUP, DAYS, AGAIN_DAYS = 5, 3, 7  # the day's list: so many of each group, each on so many days, and once a week after that
FAULT_DAYS = 7
NOON = "12:00"
GLUE, ASKED = "\u00a0", re.compile(r"Write: box \d+ done")  # a blank that no line is broken at
LATER, NO_YES = re.compile(r"\bfor later\b|'eventually'", re.I), re.compile(r"^none\b|\bnone (?:yet|that holds)\b", re.I)  # as the plan writes it


def groups(w, have):
    """{group: [(box, where it stands)]}: the oldest first, but what was to be looked at again by today stands on top."""
    out, today = {}, _today(w)
    for box in have["boxes"]:
        if done := book.closed(box):
            if done["at"] >= facts.iso(w.now - 86400):
                out.setdefault(HAVE, []).append((box, None))
            continue
        here = stand.stand(w, box)
        fresh = here.group == stand.NOBODY and stand.fresh(box, here.how, w.now)
        out.setdefault(FRESH if fresh else here.group, []).append((box, here))
    out.get(stand.SURE, []).sort(key=lambda x: not (x[0].get("again") and x[0]["again"] <= today))
    return out


def _today(w):
    return facts.iso(w.now)[:10]


def title(box, here, now):
    if done := box.get("proved"):
        return f"[you have it since {stand.day(done['at'])}]"
    if done := box.get("dropped"):
        return f"[taken off on {stand.day(done['at'])}]"
    again = f", again {stand.day(box['again'])}" if here.group == stand.SURE and box.get("again") else ""
    return f"[{stand.age(box, now)}{again}]"


def lines(w, box, here):
    """What stands below the statement."""
    out, day = [], facts.iso(w.now - 86400)
    if done := book.closed(box):
        out.append(done["how"] if "how" in done else f"by your words: \"{done['words']}\"")
        out += [f"try it: {done['try']}"] if done.get("try") else []
    else:
        why = here.why.removeprefix(stand.HOW.get(here.how) or "").lstrip(": ")
        out += [why] if why else []
        out += [f"how: {stand.HOW[here.how]}"] if here.how else []
        plan = box.get("plan") or ("being worked out" if here.group == stand.NOBODY else "")
        out += [f"plan: {plan}" + (f" ({box['price']})" if box.get("price") else "")] if plan else []
        for x in box["log"]:
            if x["at"] >= day and x["what"] == "on" and x.get("was"):
                out.append(f"handed on from {name(w, x['was'])} to {name(w, x['on'])} on {stand.day(x['at'])}")
            if x["at"] >= day and x["what"] == "proof":
                out.append(f"what proves it changed on {stand.day(x['at'])}" + (f", by your words \"{x['words']}\"" if x.get("words") else ""))
    if book.failed(box):
        out.append(f"cause: {name(w, box['cause'])}" if box.get("cause") else "cause: not found yet")
    return out


def name(w, on):
    """What the owner knows it by."""
    if on.startswith("ask:"):
        return f"question {on[4:]}"
    job = w.jobs.get(on)
    row = next((x for x in w.plan.book.rows if x.id == on), None)
    return f"\"{job['title'] if job else row.title if row else on}\""


def says(box):
    return box["says"] + " (promised to you)" * bool(box.get("promised"))


def head(found):
    counts = [(len(found.get(g, [])), SHORT[g]) for g in SHORT]
    return "WHAT YOU ARE OWED     " + " \u00b7 ".join(f"{n} {what}" for n, what in counts) + f"    = {sum(n for n, _ in counts)}"


def text(w, have, day=False):
    """The list for a chat. `day`: five of a group at most, and what they saw on three days and left folds into a line."""
    found, out, today = groups(w, have), [], _today(w)
    out.append(head(found))
    for group, top in HEADS.items():
        some = found.get(group, [])
        folded = [x for x in some if day and folds(x[0], x[1], today)]
        some = [x for x in some if x not in folded]
        if not some and not folded:
            continue
        out += ["", f"{top}{len(some) + len(folded):>{max(2, RIGHT - len(top))}}"]
        for box, here in some[:A_GROUP] if day else some:
            out += _item(w, box, here)
        if day and len(some) > A_GROUP:
            out.append(f"{'':>{INDENT}}and {len(some) - A_GROUP} more")
        if folded:
            out.append(f"{'':>{INDENT}}{len(folded)} older one{'s' * (len(folded) > 1)} you left open, the oldest {stand.age(folded[0][0], w.now).removeprefix('open ')}")
    out += ["", *foot(w, have, found)]
    return "\n".join(out)


def _item(w, box, here):
    top = f"{box['n']:>3} {title(box, here, w.now)}"
    out, first = [], textwrap.wrap(says(box), WIDE - INDENT) or [""]
    if len(top) < INDENT:
        out.append(f"{top:<{INDENT}}{first[0]}")
        first = first[1:]
    else:
        out.append(top)
    return [_plain(x) for x in out + [f"{'':>{INDENT}}{y}" for x in (*first, *lines(w, box, here)) for y in ([x] if x in first else _wrap(x))]]


def _wrap(text):
    """Its lines, with the reply that one is asked for in one piece."""
    return [x.replace(GLUE, " ") for x in textwrap.wrap(ASKED.sub(lambda m: m[0].replace(" ", GLUE), text), WIDE - INDENT)]


def _plain(line):
    """A line as it is printed. None of them may read like a reply of the owner's: they paste the list back, and that would close boxes."""
    return line if not hear.orders(line) else f"{line[:len(line) - len(line.lstrip())]}... {line.lstrip()}"


def foot(w, have, found):
    turn, later = approved(w, {x["on"] for x in book.open_(have)})
    got = sum(bool(box.get("proved")) for box, _ in found.get(HAVE, []))
    out = [f"In the plan, with their turn: {turn + len(found.get(stand.PLAN, []))} \u00b7 approved for later: {later} \u00b7 you have it since yesterday: {got}"]
    edge = facts.iso(w.now - FAULT_DAYS * 86400)
    if fell := [x["n"] for x in have["boxes"] if any(y["at"] >= edge for y in book.failed(x))]:
        out.append(f"Nobody had it at some time in the last {FAULT_DAYS} days: {len(fell)}. The aim is 0")
    if late := have.get("late"):
        out.append(f"Nothing written down yet for {len(late)} of your messages: {', '.join(late)}")
    out.append(f"All of it, with your messages: {book.folder() / 'owed.md'}")
    return out


def approved(w, on):
    """(rows of the plan that have the owner's yes and wait for their turn, those they want later): counted, for the plan lists them. One that is held is in neither."""
    turn = later = 0
    keys = {x for _, _, columns, *_ in w.plan.book.table.heads for x in columns if x.startswith("their yes")}
    for row in w.plan.book.rows:
        yes = next((y for key in keys if (y := row.get(key).strip())), "")
        job = w.jobs.get(row.id)
        if not yes or EMPTY.fullmatch(yes) or row.id in on or job and job["below"] not in ("closed", "merged"):
            continue
        if LATER.search(yes):
            later += 1
        elif not NO_YES.search(yes) and not row.get("status").lower().startswith("held"):
            turn += 1
    return turn, later


# --- the day's list

def _sign(box, here):
    return hashlib.sha256(f"{here.group}|{here.why}|{box['on']}|{box.get('plan')}".encode()).hexdigest()[:8] if here else "closed"


def folds(box, here, today):
    shown = box.get("shown") or {}
    if not here or here.group == stand.NOBODY or shown.get("sign") != _sign(box, here) or today in shown["days"] or len(shown["days"]) < DAYS:
        return False
    return shown["days"][-1] > str(datetime.fromisoformat(today).date() - timedelta(days=AGAIN_DAYS))


def news(w, have):
    """Is something new, stuck, or waiting for them? Else there is no list that day."""
    found, today, day = groups(w, have), _today(w), facts.iso(w.now - 86400)
    stuck = [x for g in (stand.NOBODY, stand.SURE, stand.YOU) for x in found.get(g, []) if not folds(*x, today)]
    return bool(stuck or found.get(HAVE) or have.get("late") or any(x["log"] and x["log"][0]["at"] >= day for x in book.open_(have)))


def due(w, have):
    return facts.iso(w.now)[11:16] >= NOON and have.get("day") != _today(w) and news(w, have)


def fetched(w, have):
    """The coordinator has the day's list: from here on each box in it was shown on one day more."""
    today, have["day"] = _today(w), _today(w)
    for group, some in groups(w, have).items():
        for box, here in [x for x in some if x[1] and not folds(*x, today)][:A_GROUP] if group in HEADS else ():
            old, sign = box.get("shown") or {}, _sign(box, here)
            days = old["days"] if old.get("sign") == sign else []
            box["shown"] = {"sign": sign, "days": [*(x for x in days if x != today), today][-DAYS:]}


# --- the page

def whole(w, have):
    found, known = groups(w, have), book.words()
    out = ["# What you are owed", "", f"Written by a program at each look; nobody ticks anything here. {head(found).removeprefix('WHAT YOU ARE OWED').strip()}.", ""]
    for group, top in {**HEADS, stand.PLAN: "\u25cb IN THE PLAN, WITH THEIR TURN"}.items():
        if some := found.get(group):
            out += [f"## {top}: {len(some)}", ""]
            for box, here in some:
                of = ", ".join(f"[{_when(known.get(n), n)}](#m-{n})" for n in box["from"])
                out += [f"- **{box['n']}** {title(box, here, w.now)} {says(box)}" + f" (your message: {of})" * bool(of), *(_plain(f"  - {x}") for x in lines(w, box, here))]
            out.append("")
    if wide := [x for x in have["boxes"] if book.closed(x) and book.failed(x) and not x.get("cause")]:
        out += ["## Closed, and what let it fall is not found yet", "", *(f"- **{x['n']}** {says(x)}" for x in wide), ""]
    out += [f"- {x}" for x in foot(w, have, found)[:-1]]
    if want := list(dict.fromkeys([*(n for box in have["boxes"] for n in box["from"] if not book.closed(box) or any(box is x for x, _ in found.get(HAVE, []))), *(have.get("late") or [])])):
        out += ["", "## Your messages", ""]
        for n in want:
            one = known.get(n) or {"at": "", "text": f"(whole by: kit words --open {n})"}
            out += [f"<a id=\"m-{n}\"></a>**{_when(one, n)}** ({n})", "", *(f"> {x}".rstrip() for x in one["text"].splitlines()), ""]
    return "\n".join(out).rstrip() + "\n"


def _when(one, n):
    return f"{stand.day(one['at'])}, {one['at'][11:16]}" if one and one["at"] else n


def log(days=FAULT_DAYS):
    """The numbers of the last days, from the log: what a look costs, what was told, what was missed, and how each alarm ended."""
    edge = (datetime.fromisoformat(book.now()) - timedelta(days=days)).isoformat()
    some = [x for x in book.events() if x["at"] >= edge]
    of = lambda what: [x for x in some if x["what"] == what]
    out = [f"The last {days} days:"]
    out += [f"- looks on {x['day']}: {x['n']}, {x['mean']} s in the middle, {x['most']} s at most" for x in of("looks")]
    out.append(f"- words sent to the coordinator: {len(of('word'))}")
    out.append(f"- messages with no box and no kind after {stand.GRACE_S // 60} minutes: {len(of('late'))}")
    out.append(f"- hand-ins refused: {len(of('refused'))}" + "".join(f"; {x['at'][5:16].replace('T', ' ')} {x['job']}, box {', '.join(map(str, x['boxes']))}" for x in of("refused")))
    out.append(f"- times that nobody had a box: {len(of('nobody'))}")
    for x in of("nobody"):
        end = next((y for y in of("ended") if y["box"] == x["box"] and y["at"] >= x["at"]), None)
        out.append(f"  - box {x['box']}, {x['at'][5:16].replace('T', ' ')}: {stand.HOW[x['how']]}; " + (f"ended {end['at'][5:16].replace('T', ' ')}: {end['how']}" if end else "still so"))
    return "\n".join(out)

