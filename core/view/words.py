"""`kit words`: what the owner said in the last week, in every chat, the newest first, whole and as typed, and where the files say each
stands. `kit words <job>`: all that is on one job, however old and also when it is merged. It is read from the chats and the files; no
model is asked. `--after <session>` prints what a chat needs that was just shortened: a plug-in in `guard/` puts it there, and what
`--first <agent>` prints into a chat that no order began. Nothing open
leaves unseen: what has no room there stands whole in a file that it names. No program can tell a wish from a rule, nor what is done, so
whoever places a message names its kind, `--kind`."""
import argparse
import contextlib
import hashlib
import os
import re
import textwrap
import threading
from datetime import datetime, timedelta

import common
from branch import asks, state
from engine import said
from find import mask, rank
from roles import goal, roles, start

DAYS = 7
# What of his words a shortened chat gets: a tenth of its window, at most MOST characters, about 15,000 tokens. How full, and `_pick`, which
# ones first, are all there is to change when a try says so. All that is open stands whole in `.work/kit/open-words.md`.
MOST, SHARE, A_TOKEN = 40000, 10, 2.7
LOWEST = 50000  # tokens: the window of a chat whose model nobody knows
WAIT, ASK = 12, 3  # seconds for his words, and of these for the window; the plug-in gives the whole of it 20, and the goal comes with it
TOLD = 30000  # characters of a child's orders: they come whole up to here, so that no chat is full again from them alone
NAMED = 3  # places of one message
BEST = 10  # messages that `--open <words>` prints
RUN, LEAST = 6, 4  # so many words in a row, found in a file, are his words; a sentence of fewer than LEAST proves nothing
KEPT = ("principle", "complaint")  # they stand until they are named done, whatever a report says
KINDS = ("order", "question", *KEPT, "wish", "done")
YES = {"yes", "yeah", "yep", "ok", "okay", "sure", "ja", "oui", "si", "s\u00ed", "sim", "tak", "\u0434\u0430", "\u0442\u0430\u043a", "\u043e\u043a"}
WITH = {"to", "all", "both", "of", "it", "that", "them", "please", "thanks", "go", "ahead", "on"}  # a yes with these alone asks for no more
HOW = f"words --kind <{'|'.join(KINDS)}> <number>..."
HAND = "by hand"


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, "kit words, kit words <job>, kit words --open [<word>...], kit words --closed, kit words --after <session>, kit words --first <agent>, or "
                               "kit words --kind <kind> <number>... [--why \"<what shows it>\"]", 2)


def main(argv):
    ap = Args(prog="kit words", allow_abbrev=False)
    ap.add_argument("what", nargs="*")
    ap.add_argument("--after")
    ap.add_argument("--first")
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--closed", action="store_true")
    ap.add_argument("--kind", choices=KINDS)
    ap.add_argument("--why", default="")
    got = ap.parse_args(argv[1:])
    if [bool(got.after), got.first is not None, got.open, got.closed, bool(got.kind)].count(True) > 1 or (got.after or got.first is not None or got.closed) and got.what or got.why and not got.kind:
        ap.error("these do not go together")
    if got.kind and not got.what or not got.kind and not got.open and len(got.what) > 1:
        ap.error("no number" if got.kind else "one job at a time")
    if got.kind:
        text = name(got.kind, got.what, got.why.strip())
    elif got.open or got.closed:
        text = _list(got.closed, got.what)
    else:
        text = after(got.after) if got.after else first(got.first) if got.first is not None else of(got.what[0]) if got.what else _blocks((texts := _said(DAYS)) + _passed(texts)) or f"The owner said nothing in {DAYS} days"
    print(text) if text else None
    return 0


def of(job):
    """All his words on this job: given to it by number, typed into its chats, answered to a question of it, or found in its brief."""
    found = state.of(job) or common.refuse(f"no batch {job}", "kit batch lists them")
    began = datetime.fromisoformat((found["batch"] or {}).get("at") or datetime.now().isoformat())
    out = [x for x in _said((datetime.now() - began.replace(tzinfo=None)).days + DAYS) if job in x["jobs"]]
    have, ids = {x["text"] for x in out}, {x["id"] for x in out}
    for x in asks.read(job):
        if not (x["typed"] and (x["typed"]["id"] in ids or x["typed"]["text"] in have)):
            out.append(_wish(found, x))
    given = "\n".join(x["text"] for x in asks.read(job))
    out += [{"at": a.get("closed_at") or a["at"], "text": a["answer"], "to": f"question {a['n']}, \"{a['ask']}\"", "notes": []}
            for a in common.read(common.work() / "kit" / "asks.json") or [] if a["batch"] == job and a["answer"] and a["answer"] not in given and a["answer"] not in have]
    return _blocks(out) or f"The owner said nothing on {job} that is kept"


TOP = "Your chat was shortened."


def after(sid):
    """What a shortened chat is told: the goal and the core values first, as their files have them now, in every chat of this project,
    also one that another chat started. Then what is its own. "": a chat of another project. Whatever is wrong with the second part or
    takes too long, the first comes."""
    def look():
        one = next((s for s in common.engine().sessions() if s["id"] == sid), None)
        return one and (_own(one) or TOP, _values(one["role"]))
    got, why = _within(WAIT, look)
    if not got and not why:
        return ""
    text, only = got or ("", None)
    if not text:
        text = f"{TOP} NOT READ: what you were told to do, or what the owner said and is still open ({why}). Before the next step run `{common.typed('kit words --open')}`: it waits as long as it takes."
        for name, whom in ((f"open-words-{_short(sid)}.md", "in this chat"), ("open-words.md", "to the coordinator")):
            if at := _file(path := common.work() / "kit" / name)[1]:
                text += f" If that fails too: {path}, what they said {whom} as it stood on {at[:16].replace('T', ' ')}; nothing newer is in it."
                break
    return goal.head(then="\n---\n", only=only) + text


def first(agent):
    """What stands above the first message of a chat that the owner opened: the goal and the core values, which every other chat has in its
    order. "": the agent is no role of the kit, but one of the owner's own."""
    entry = roles.table(common.home()).get(agent) or {}
    return goal.head(then="", only=entry.get("values")) if entry.get("model") else ""


def _values(role):
    """The lines of the core values that a small reader gets (`only` of `goal.head`), or None: all of them."""
    try:
        return (roles.table(common.home()).get(role) or {}).get("values")
    except common.Refused:  # a broken table keeps no chat from its goal
        return None


def _within(seconds, get):
    """(what it gives, ""), or (None, why there is nothing). One that takes longer goes on, and ends with this process."""
    out = []

    def run():
        try:
            out.append((get(), ""))
        except Exception as e:
            out.append((None, f"{type(e).__name__}: {e}"))
    at_work = threading.Thread(target=run, daemon=True)
    at_work.start()
    at_work.join(seconds)
    return out[0] if out else (None, f"not done in {seconds} s")


def _own(one):
    """What this chat has to know again, or "": one whose job is over, one he typed nothing into."""
    if one["parent"]:
        return _order(one["id"])
    sid, talks, top = one["id"], one["role"] in _talks(), TOP
    if not one["ours"] and talks:
        lines = _open(sid)
        asked = [f"- {a['n']}: {a['ask']}" for a in common.read(common.work() / "kit" / "asks.json") or [] if not a["done"]]
        lines += ["Questions that wait for them:", *asked] if asked else []
        return "\n".join([f"{top} What the owner said and what is still open of it, the newest first, word for word, and where it stands by the "
                          "files; do not repeat it to them. A wish that is in no file: write it down now. The jobs: `kit batch`.", *lines]) if lines else ""
    b = state.of(one["batch"]) if one["batch"] else None
    if b and (b["merged"] or b["closed"]):
        return ""
    files = [str(x) for name in ("brief.md", "asks.md") if b and (x := common.work() / b["id"] / name).is_file()]
    book, _ = _book()
    mine = [{**x, "notes": x["notes"][:1] if x["silent"] else []} for x in _stand(book, [x for x in _said(_days(book)) if x["sid"] == sid])[0]]
    here = _pick(mine, _room(sid), _line)
    lines = [_line(x) for x in mine if x["id"] in here]
    if len(here) < len(mine):
        lines.insert(0, f"({len(here)} of {len(mine)} are here. ALL of them, whole: {_write(mine, sid)}. Read it before the next step.)")
    return "\n".join([f"{top} Before the next step read again, whole: {', '.join(files)}." if files else top,
                      *(["What the owner typed in this chat, the newest first:", *lines] if lines else [])]) if files or lines else ""


def _order(sid):
    """What a child was told to do, word for word: the newest order that owes a file and all that came after it. No file holds it, and
    OpenCode's summary keeps none of it as it was written."""
    told = [x for m in common.engine().messages(sid) if m["who"] == "code" and (x := m["text"].partition(goal.ORDER)[2].strip())]
    told = told[max((n for n, x in enumerate(told) if start._line(x, "Result")), default=0):]
    first, more, n = told[:1], told[1:], 0
    while more[1:] and sum(map(len, first + more)) > TOLD:  # the newest wins, so the oldest behind the order itself goes
        more, n = more[1:], n + 1
    out = [f"({n} older messages behind this one are left out: ask who started you for them.)"] if n else []
    return "\n\n".join([f"{TOP} What you were told to do, word for word, the newest last:", *first, *out, *more]) if told else ""


def _open(sid):
    """What the coordinator is told: his words that are open, as many as have room, and in which file all of them stand."""
    book, bad = _book()
    found, closed = _stand(book)
    if not found and not closed:
        return [bad] if bad else []
    here = _pick([x for x in found if not x["away"]], _room(sid), _full)
    lost = [x for x in found if x["id"] not in here and not x["away"]]
    loose, late, wishes = [x for x in lost if not x["kind"] and not x["placed"]], [x for x in lost if x.get("silent")], sum(x["away"] for x in found)
    new = [x for x in closed if x["number"] not in book.get("told", ())]
    out = [bad] * bool(bad) + [
        f"({len(here)} of {len(found)} open messages are here. Search the others, `{common.typed('kit words --open')} <words of theirs>`, before you plan, before you "
        f"order anything on an older wish of theirs, and before you say that something is finished or that nothing is open. ALL of them stand whole, by kind, in {_write(found)}.)"]
    if late:
        out.append(f"(NOT ANSWERED YET and with no room here: {', '.join(x['number'] for x in late[:9])}{f' and {len(late) - 9} more' * (len(late) > 9)}. Read them in that file first.)")
    if loose:
        out.append(f"({len(loose)} THAT NOBODY PLACED ARE NOT HERE, only in that file. Give `product` this job now: write each with its number where it belongs, "
                   f"and name its kind: `{common.typed('kit ' + HOW)}`.)")
    elif bare := sum(not x["kind"] for x in found):
        out.append(f"({bare} have no kind yet. Who places one names it: `{common.typed('kit ' + HOW)}`.)")
    if wishes:
        out.append(f"({wishes} of them are wishes for the product that have their place in the docs: only in that file.)")
    if new:
        out.append(f"({len(new)} closed since this was last told. `kit words --closed` says why, of each.)")
        with common.lock("kinds"):
            now, wrong = _book()
            None if wrong else common.write(_path(), {**now, "told": [x["number"] for x in closed]})
    return out + [_full(x) for x in found if x["id"] in here]


def _list(closed, words):
    """`--open`, `--closed`: each whole, the newest first. `words`: those that hold the most of them first, or the one with that number."""
    book, bad = _book()
    found, top = _stand(book, own=os.environ.get("OPENCODE_SESSION_ID"))[closed], []
    if words:
        keys = rank._keys(rank.terms(" ".join(words)))  # by the first letters of each: "changes" finds "change"
        held = lambda x: sum(bool(key.search(x["text"])) for key in keys)
        fit = [x for x in found if x["number"] in words] or sorted(filter(held, found), key=held, reverse=True)
        found = fit[:BEST]
        top = [f"({len(found)} of the {len(fit)} open messages that hold any of these words, the best first. What they said in other words is not among them.)"] * bool(fit)
    return "\n".join([bad] * bool(bad) + top + [_full(x) for x in found]) or (
        f"Nothing{' with these words' * bool(words)} that the owner said is {'closed' if closed else 'open'}" + ". They may have said it in other words" * bool(words))


def _stand(book, texts=None, own=None):
    """(what is open, what is closed), the newest first, of all that he said to a coordinator, in whatever chat, and of each job, and in the
    chat `own`; or of `texts`. To each: its "number", its "kind", "placed": its number stands in the docs or a brief, "away": it is a wish and each sentence
    stands there, so a chat is not told of it. A page that quotes him closes nothing, and neither does the end of a job: that is how a
    rule would go that a brief only mentions."""
    if texts is None:
        texts = _said(_days(book))
        texts = sorted([x for x in texts if x["talks"] or x["left"] or x["sid"] == own] + _passed(texts), key=lambda x: x["at"], reverse=True)
    pages, out = _numbered(), ([], [])
    for x in texts:
        k, number = book["kinds"].get(x["id"]) or {"kind": "", "by": {}}, _short(x["id"])
        kind, chats, notes = k["kind"], [c for c in k["by"] if c != HAND], [n for n in x["notes"] if not n.startswith(("too short to look up", "in no file: "))]
        fault = _lost(x["text"], pages.get(number, {})) if kind == "wish" else ""
        if kind == "done":
            seen = "; ".join(f'"{why}"' for why in k["by"].values())
            notes.append(f"done: {seen}" if len(chats) > 1 else f"one chat calls it done: {seen}. It closes once a second one looked for itself and says what it saw, with --why")
        over = kind == "done" and len(chats) > 1 or not x["open"] and k.get("was", kind) not in KEPT
        out[over].append({**x, "number": number, "kind": kind, "placed": bool(x.get("job") or x.get("left") or number in pages), "away": kind == "wish" and not fault,
                          "notes": notes + [f"a wish, but {fault}"] * bool(fault)})
    return out


def _room(sid):
    """How many characters of his words this chat gets."""
    window = None
    with contextlib.suppress(Exception):
        engine, models = common.engine(), roles.models(common.home())
        who = engine.who(sid) or {}
        model = who["model"][0] if who.get("model") else models[roles.table(common.home())[who["agent"]]["model"]]["id"]
        window = next((m.get("input") for m in models.values() if m["id"] == model), None)
        if not window:  # a server that does not answer costs no more than this: then the smallest counts, and the file has the rest
            window, _ = _within(ASK, lambda: engine.window(model))
    return min(MOST, int(min(window or LOWEST, common.owner("context") or common.CONTEXT) / SHARE * A_TOKEN))


def _pick(found, room, line):
    """The ids of those that a chat with so much room gets, whole or not at all: what is not answered and the newest, in half of it; then
    what nobody placed, as nothing else holds it; then what stands for good; then the rest."""
    here, used = set(), 0
    first = lambda test: [x for x in found if test(x)]
    for group, most in ((first(lambda x: x.get("silent")) + found, room // 2), (first(lambda x: not x["kind"] and not x["placed"]), room),
                        (first(lambda x: x["kind"] in KEPT), room), (found, room)):
        for x in group:
            if x["id"] not in here and used + (size := len(line(x)) + 1) <= most:
                here.add(x["id"])
                used += size
    return here


def _write(found, sid=""):
    """Writes all of these whole into one file, by kind, and gives its path. No line is longer than an agent's reader shows."""
    path = common.work() / "kit" / (f"open-words-{_short(sid)}.md" if sid else "open-words.md")
    out = [f"# What the owner said and is still open: {len(found)}", "", f"Written by the kit, {datetime.now():%Y-%m-%d %H:%M}, anew after each shortening. It says what they asked, not whether it is done: for that look at the job. Word for word, the newest first."]
    for kind in ("", *KINDS):
        if some := [x for x in found if x["kind"] == kind]:
            out += ["", f"## {kind or 'no kind yet'}: {len(some)}", "", *(y for x in some for line in _full(x).split("\n") for y in textwrap.wrap(
                line, 1000, subsequent_indent="  ", break_long_words=False, break_on_hyphens=False, expand_tabs=False, replace_whitespace=False) or [""])]
    try:
        common.write(path, "\n".join(out) + "\n")
        return str(path)
    except (common.Refused, OSError) as e:
        return f"no file, as {path} cannot be written ({e}): `{common.typed('kit words --open')}` prints them"


def _full(x):
    return _line(x, f" {x['number']}" + f", {x['kind']}" * bool(x["kind"]))


def _line(x, more=""):
    """One message whole, for a shortened chat."""
    text = "\n  ".join(_shown(x).splitlines())
    return f"- {x['at'][5:10]} {x['at'][11:16]}{more}: \"{text}\"" + (f" -> {'; '.join(x['notes'])}" if x["notes"] else "")


def name(kind, numbers, why):
    """`--kind`. A newer kind takes the place of the one before. `done` closes a message, so it takes two chats, and each says what it saw."""
    book, bad = _book()
    if bad:
        common.refuse(bad, f"tell the owner: they mend {_path()} or move it away; then each message is open until it is named again")
    texts, me = _said(max(DAYS, _days(book))), os.environ.get("OPENCODE_SESSION_ID") or HAND
    there = {_short(x["id"]): x for x in texts + _passed(texts)}
    if unknown := [n for n in numbers if n not in there]:
        common.refuse(f"no message of the owner has the number {unknown[0]}; nothing changed", "`kit words --open` shows the number of each", 2)
    if kind == "done" and not why:
        common.refuse("nothing shows that it is done; nothing changed", "--why \"<what shows it, and when they were told>\"", 2)
    pages, out = _numbered(), []
    with common.lock("kinds"):
        book, _ = _book()
        for n in dict.fromkeys(numbers):
            x = there[n]
            old = book["kinds"].get(x["id"]) or {}
            by = {**(old["by"] if old.get("kind") == kind else {}), me: why}
            if kind == "done" and any(said._words(y) == said._words(why) for c, y in by.items() if c != me):
                common.refuse(f"{n}: another chat said just that; nothing changed", "look for yourself, and say in --why what you saw", 2)
            # `was`: what one chat calls done is still the rule it was, until a second one says so
            book["kinds"][x["id"]] = {"kind": kind, "by": by, **({"was": old.get("was", old.get("kind", ""))} if kind == "done" else {})}
            fault = _lost(x["text"], pages.get(n, {})) if kind == "wish" else ""
            out.append(f"{n}: {kind}, " + (f"but {fault}: write it there, on one line with its number; until then a shortened chat is told of it" if fault else
                                          "its place has each sentence: a shortened chat is not told of it" if kind == "wish" else "it stays open" if kind != "done" else
                                          "it is closed" if len([c for c in by if c != HAND]) > 1 else "it is open until a second chat looked for itself and says so"))
        common.write(_path(), book)
    return "\n".join(out)


def _path():
    return common.work() / "kit" / "kinds.json"


def _book():
    """({"since", "kinds": {a message: {"kind", "by": {a chat: its why}, "was": the kind before `done`}}, "told": [the numbers of those closed that a chat was told of]},
    what is wrong with the file or ""). `since` is written once, a week before the first look, and never moves: so nothing leaves by age,
    and no old chat comes in at once. The tick looks first (`begin`), so that is a week before the kit came."""
    week = {"since": (datetime.now() - timedelta(days=DAYS)).isoformat(timespec="seconds"), "kinds": {}}
    try:
        have = common.read(_path())
        if have is None:
            with common.lock("kinds"):
                have = common.read(_path()) or week
                common.write(_path(), have)
        datetime.fromisoformat(have["since"])
        if all(x["kind"] in KINDS and isinstance(x["by"], dict) for x in have["kinds"].values()):
            return have, ""
        why = "a kind in it has another form"
    except (common.Refused, OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        why = f"{type(e).__name__}: {e}"
    return week, f"({_path()} cannot be used ({why}): no kind counts, and what they said more than {DAYS} days ago is missing here. Mend it.)"


def begin():
    _book()


def _days(book):
    return (datetime.now() - datetime.fromisoformat(book["since"])) / timedelta(days=1)


def _short(mid):
    """The number of a message: what somebody can write beside its words in a file."""
    return hashlib.sha256(mid.encode()).hexdigest()[:8]


def _numbered():
    """{a number: {a page: [the words of each line of it with that number]}}: where somebody placed a message."""
    out, docs, work = {}, common.docs(), common.work()
    for path in (*docs.glob("*.md"), *docs.glob("specs/*.md"), *docs.glob("specs/done/*.md"), *work.glob("*/brief.md")):
        for line in _file(path)[0].splitlines():
            for number in set(re.findall(r"\b[0-9a-f]{8}\b", line)):
                out.setdefault(number, {}).setdefault(str(path), []).append(f" {' '.join(said._words(line))} ")
    return out


def _lost(text, pages):
    """What of this wish stands in no page, or "": one of them has each sentence of it, on lines with its number."""
    if not pages:
        return "its number stands in no page of the docs"
    every = [p for p in _sentences(text) if said._words(p)]
    gone = {path: [p for p in every if not any(f" {' '.join(said._words(p))} " in line for line in lines)] for path, lines in pages.items()}
    path = min(gone, key=lambda x: len(gone[x]))
    return gone[path] and f"{path} lacks \"{asks.short(gone[path][0], 80)}\"" + f" and {len(gone[path]) - 1} more" * (len(gone[path]) > 1) or ""


def _sentences(text):
    return [p.strip() for p in re.split(r"(?<=[.!?;])\s+|\n+", text) if p.strip() and not _yes(p)]


def _passed(texts):
    """The wishes that are left and stand with none of `texts`: older ones, and those known in the coordinator's words only."""
    there = {y for x in texts for y in x["left"]}
    return [_wish(b, x) for b in state.batches() for x in asks.read(b["id"]) if _left(b, x) and (b["id"], x["n"]) not in there]


def _left(b, x):
    """Is number `x` of job `b` still to do? Also when its report calls it done and the job was dropped: that work never went in."""
    return x["end"] in asks.LEFT or x["end"] == "done" and bool(b["closed"]) and b["closed"]["as"] != "merged"


def _wish(b, x):
    whose = {} if x["typed"] and x["typed"]["text"] == x["text"] else {"whose": "in the coordinator's words"}
    return {"at": (x["typed"] or x)["at"].replace(" ", "T"), "text": x["text"], "shown": x["shown"], "to": f"job {b['id']}", "notes": [_number(b, x)],
            "id": (x["typed"] or {}).get("id") or f"{b['id']}.{x['n']}", "open": True, "job": b["id"], **whose}


def _shown(x):
    return x.get("shown") or x["text"]


def _blocks(found):
    return "\n".join(_block(x) for x in sorted(found, key=lambda x: x["at"], reverse=True))


def _block(x):
    """One message whole, for `kit words`."""
    whose = f", {x['whose']}" if x.get("whose") else ""
    return "\n".join([f"## {x['at'][:10]} {x['at'][11:16]}, to {x['to']}{whose}", *([f"Its number: {_short(x['id'])}"] if x.get("id") else []),
                      *(f"> {line}".rstrip() for line in _shown(x).splitlines()),
                      *(f"- {note}" for note in x["notes"]), ""])


def _said(days):
    """Each message of his, the newest first: {"at", "sid", "text", "shown": the text for a reader, who wrote what he quotes in it, "to", "notes", "jobs": that it stands with, "talks": said to the
    coordinator, "silent": no word came back, "open": not both done and told. Only a yes that was answered, a recorded answer and
    a number that a report answered are: a page or a brief that quotes them proves nothing, "left": [(job, number)] that is still to do}."""
    engine, talks, chats, texts, grams = common.engine(), _talks(), {}, [], {}
    all_ = engine.owner_texts(days, kit=True)
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    batches, names = state.batches(), list(roles.table(common.home()))
    jobs = {engine.session_id(role, b["id"]): b["id"] for b in batches for role in names}
    for b in batches:
        asks.take(b["id"], all_)
    last = {t["sid"]: t["at"] for t in all_}  # an answer behind it is the newest: most chats are not read any further back
    newest = lambda sid, at: max((m["at"] for m in engine.messages(sid, at) if m["who"] == "agent" and m["text"].strip()), default="")
    for t in all_:
        if t["sid"] not in chats:
            who = engine.who(t["sid"]) or {}
            chats[t["sid"]] = (who.get("agent") in talks, who.get("title") or t["sid"],
                               newest(t["sid"], last[t["sid"]]) or newest(t["sid"], since))
        text = mask.mask(t["text"].strip(), line=False)
        pieces = [(p, _grams(said._words(p))) for p in _sentences(text)]
        texts.append((t, text, pieces))
        grams.update((g, set()) for _, some in pieces for g in some)
    places, whole = _places(grams, batches)
    out, heard = [], set()
    quoted = said.Quoted(engine, lambda: all_)
    for t, text, pieces in texts:
        talk, title, answered = chats[t["sid"]]
        holds = {i for i, x in enumerate(places) if x["until"] >= t["at"]}  # one that was written before cannot hold it: he says it again
        known = whole.get(text, set()) & holds
        there = [places[i] for i in sorted({i for _, some in pieces for g in some for i in grams[g]} & holds | known)]
        # a finished file that has words they said before too: it may hold the first saying only, and be written since for another reason
        twice = {i for _, some in pieces for g in some if g in heard for i in grams[g] & holds if places[i]["done"] is True}
        heard |= {g for _, some in pieces for g in some}
        still = [x["name"] for x in there if not x["done"]] + [f"{places[i]['name']}, and they said it before too" for i in sorted(twice)]
        late = [x["name"] for x in there if x["done"] and x["done"] is not True and answered <= x["done"]]
        silent = answered < t["at"]
        loose = [p for p, some in pieces if some and not any(grams[g] & holds for g in some)] if not known else []
        bare = any(not any(_row(p) in x["proof"] for x in there) for p, _ in pieces)  # a sentence that nobody answered
        short = [p for p, some in pieces if not some] if not known else []
        names = [*still, *(f"{x}, and no word from you since" for x in late), *(x["name"] for x in there if x["name"] not in {*still, *late, *(places[i]["name"] for i in twice)})]
        notes = ["no word from you since"] * silent + names[:NAMED] + [f"and {len(names) - NAMED} more places"] * (len(names) > NAMED)
        notes += [f"in no file: \"{' '.join(loose)}\"" if there else "in no file"] * bool(loose)
        notes += [f"too short to look up: \"{' '.join(short)}\"" if there or loose else "too short to look up"] * bool(short)
        notes += ["a yes, and you answered since"] * (not pieces and not silent and not notes)
        job = jobs.get(t["sid"])
        out.append({"at": t["at"], "id": t["id"], "sid": t["sid"], "text": text, "shown": quoted.mark(text, t["sid"], t["at"]), "notes": notes, "talks": talk, "silent": silent,
                    "left": [x["left"] for x in there if x["left"]], "to": f"\"{title}\"" + (f", question \"{t['question']}\"" if t["question"] else ""), "jobs": {x["job"] for x in there} | {job},
                    "open": bool(silent or still or late or bare)})
    return out[::-1]


def _yes(text):
    """Is it a yes and nothing else? "No, green" says something, and so does a yes with one word more; "sure?" asks."""
    words = set(said._words(text))
    return "?" not in text and bool(words & YES) and words <= YES | WITH


def _row(text):
    """Its words in a row, to look for in another such row; "" when it has none."""
    return f" {' '.join(words)} " if (words := said._words(text)) else ""


def _grams(words):
    """Each run of RUN words, or the whole of a shorter sentence; [] when it is too short to prove anything."""
    n = min(RUN, len(words))
    return [" ".join(words[i:i + n]) for i in range(len(words) - n + 1)] if n >= LEAST else []


def _places(grams, batches):
    """([{"name", "done": None while it is open, True or when it ended, "job", "until": when it was last written or ended, "left",
    "proof": the words that its end answers}] of all that can hold words of his, {a message: the places that hold it whole}). `grams`
    gets for each run of words the numbers of the places it stands in: one pass over each, as a week is 1,000 messages and 500 files."""
    out, texts, whole, work = [], [], {}, common.work()

    def place(text, name, done, until, job=None, left=None, proof=""):
        out.append({"name": name, "done": done, "job": job, "until": until, "left": left, "proof": _row(proof)})
        texts.append(text)
    for b in batches:
        over = _over(b)
        for x in asks.read(b["id"]):
            typed, open_ = (x["typed"] or x)["text"], _left(b, x)
            for text in {x["text"], typed}:
                whole.setdefault(text, set()).add(len(out))
            # the job answers for what was given to it: that may be one of three sentences, or half of one. Words of its own stand for all of one
            place(x["text"] + "\n" + typed, _number(b, x), None if open_ else over or (True if x["by"] else None), x["at"].replace(" ", "T") + ":59", b["id"],
                  (b["id"], x["n"]) if open_ else None, x["text"] + ("\n" + typed) * (len(_sentences(typed)) < 2 and _row(x["text"]) not in _row(typed)))
        text, at = _file(work / b["id"] / "brief.md")
        place(text, f"job {b['id']} ({_stands(b)})", over, min(at, over or at), b["id"])
    docs = common.docs()
    for path in sorted([*docs.glob("*.md"), *docs.glob("specs/*.md"), *docs.glob("specs/done/*.md")]):
        name = path.relative_to(docs).as_posix()
        planned = name == "BACKLOG.md" or name.startswith("specs/") and not name.startswith("specs/done/")
        text, at = _file(path)
        place(text, f"planned, {name}" if planned else name, None if planned else True, at)
    with contextlib.suppress(common.Refused, OSError, ValueError):
        for a in common.read(work / "kit" / "asks.json") or []:
            # words of their own beside the choice may order something: those stay open
            if a["done"] and a["answer"] and a.get("reached") is not False and (a["answer"] in (a.get("choices") or [a["pick"]]) or len(said._words(a["answer"])) < LEAST):
                whole.setdefault(a["answer"], set()).add(len(out))
                place(a["answer"], f"the answer to question {a['n']}", True, a.get("closed_at") or a["at"], proof=a["answer"])
    for path in (work / "kit" / "owner.json", work / "kit" / "asks.json", work / "LESSONS.md"):
        text, at = _file(path)
        place(text.replace("\\n", " "), path.name, True, at)
    for i, text in enumerate(texts):
        words = said._words(text)
        for n in range(LEAST, RUN + 1):
            for gram in {" ".join(words[k:k + n]) for k in range(len(words) - n + 1)} & grams.keys():
                grams[gram].add(i)
    return out, whole


def _file(path):
    """(its text, when it was last written), or ("", "")."""
    try:
        return path.read_text(encoding="utf-8", errors="replace"), datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    except OSError:
        return "", ""


def _over(b):
    """When the job ended, or None."""
    return (b["merged"] or b["closed"] or {}).get("at")


def _stands(b):
    return "merged" if b["merged"] else b["closed"]["as"] if b["closed"] else b["below"]


def _number(b, x):
    """What became of number `x` of job `b`, in the report's words. One without an answer is never done, whatever became of its job."""
    how = f"replaced by {x['by']}" if x["by"] else f"its report says \"{asks.state(x)}\"" if x["how"] else \
        f"never answered, and the job is {_stands(b)}" if _over(b) else "its builder has not answered yet"
    return f"number {x['n']} of job {b['id']} ({_stands(b)}), {how}"


def _talks():
    return [name for name, role in roles.table(common.home()).items() if role.get("default")]
