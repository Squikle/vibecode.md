"""One look at the list, with each look of the watch: what the owner typed is heard, what is proved is closed, who lost a box is written
down, and the coordinator gets one line. It asks no model, and it wakes no chat."""
import contextlib
import time

import common
from owed import answers, book, hear, page, stand
from tick import facts

DAY_S = 86400
LONGEST_S = 30 * DAY_S  # so far back a look reads at most when it does not know what was heard
TOLD_S = 15 * DAY_S
NOON = "12:00"  # from then on the day's list goes on top of the coordinator's next answer


def look(w):
    """A check of the watch (`watch/look.py`). Its findings are for the page alone: the watch's own message would wake the chat, so the word
    to the coordinator goes out here."""
    out = answers.look(w)
    if not book.there():
        return out
    began = time.monotonic()
    odd = []
    try:
        found, news, odd = _list(w)
    except common.Refused as e:
        if _reads():  # it is something else, such as git: the watch says that it cannot look
            raise
        found, news = [_finding(w, "owed-broken", f"{e.why}; {e.fix}")], {"broken"}
    _tell(w, found, news, odd)
    _count(w, time.monotonic() - began)
    return out + found


def _reads():
    with contextlib.suppress(common.Refused):
        return bool(book.read())
    return False


def _finding(w, key, what):
    return {"key": key, "what": what, "since": w.first(key)["at"], "mark": "-", "tell": False}


def _list(w):
    """(the findings, what each of them names, the replies to a box that is not open)"""
    memory = w.first("owed-look")
    kept = common.work() / "kit" / "owed-read.json"
    try:
        world = stand.World(w.b, w.now, common.read(kept))
    except common.Refused as e:
        if str(kept) not in e.why:
            raise
        world = stand.World(w.b, w.now)
    with book.change() as have:
        late = set(have.get("late") or [])
        messages = hear.typed(max(DAY_S, w.now - _heard(w, have, memory) + 60) / DAY_S)
        odd = hear.take(have, messages)
        nobody = []
        for box in book.open_(have):
            if settle(world, box, w.now):
                nobody.append(box["n"])
        loose = hear.unsorted(have, messages, w.now, stand.GRACE_S)
        have["late"] = sorted({hear.number(x) for x in loose} | _still(have, late, messages))
        for mark in set(have["late"]) - late:
            book.event("late", message=mark)
        known = book.words()
        book.keep_words(hear.kept(x for x in loose if hear.number(x) not in known))
        day = page.due(world, have)
        shown = page.whole(world, have)
    memory["last"] = w.now  # only now is the list written: a look that broke off before is made up for by the next one
    if world.texts.used != world.texts.kept:
        common.write(kept, world.texts.used)
    if common.read(book.folder() / "owed.md") != shown:
        common.write(book.folder() / "owed.md", shown)
    found, late = [], have["late"]
    if nobody:
        found.append(_finding(w, "owed-nobody", f"nobody has {_n(len(nobody), 'thing')} that the owner is owed: box {', '.join(map(str, nobody))}"))
    if late:
        found.append(_finding(w, "owed-unsorted", f"{_n(len(late), 'message')} of the owner stand{'s' * (len(late) == 1)} in no box and {'has' if len(late) == 1 else 'have'} no kind: {', '.join(late)}"))
    if day:
        found.append(_finding(w, "owed-day", "the day's list was not fetched yet"))
    news = {*(f"box {n}" for n in nobody), *late, *({f"day {_today(w)}"} if day else ())}
    return found, news, odd


def _heard(w, have, memory):
    """Up to when a look heard what they typed. Nobody knows: from the oldest open box on, for a reply to it may lie as far back."""
    if "last" in memory:
        return min(memory["last"], w.now)
    return max(w.now - LONGEST_S, min((facts.seconds(stand.since(x)) for x in book.open_(have)), default=w.now))


def _still(have, late, messages):
    """The messages of before the last look's stretch that still have neither a box nor a kind."""
    named = {hear.words._short(key): kind for key, kind in hear.kinds().items()} if late else {}
    has, here = {n for box in have["boxes"] for n in box["from"]}, {hear.number(x) for x in messages}
    return {n for n in late if n not in has and n not in here and named.get(n) in (None, "", "order")}


def _n(n, what):
    return f"{n} {what}{'s' * (n != 1)}"


def _today(w):
    return facts.iso(w.now)[:10]


def settle(world, box, now):
    """Writes down what became of an open box: closed by its proofs, lost, or found again. True: nobody has it, and that is news."""
    here = stand.stand(world, box)
    log = box["log"]
    if here.proved:
        for x in box["proof"]:  # the answer stays with the box, for the chats are not read again for it
            if x.startswith("answer:") and not any(y["what"] in ("said", "answer") and int(x[7:]) == y.get("answer") for y in log):
                book.note(box, "the owner", "answer", answer=int(x[7:]), text=stand._answer(world, box, world.asks[int(x[7:])]))
        box["proved"] = {"at": book.now(), "commit": here.commit, "how": here.proved, **({"try": here.tried} if here.tried else {})}
        book.ended(box, "you have it")
        return False
    if here.how == "asked" and not any(x["what"] in ("answered", "nobody") for x in _since(log, "on")):
        book.note(box, "a program", "answered")
    bare = here.group == stand.NOBODY
    stands = any(x["what"] == "nobody" for x in _since(log, "on", "back"))
    if bare and not stands and not stand.fresh(box, here.how, now):
        book.note(box, "a program", "nobody", how=here.how, had=box["on"])
        book.event("nobody", box=box["n"], how=here.how)
        stands = True
    elif stands and here.group in (stand.WORK, stand.PLAN):  # not "not sure": a list that cannot be told brings nobody back
        book.note(box, "a program", "back")
        book.ended(box, "somebody has it again")
    return bare and stands


def _since(log, *whats):
    """The entries behind the last one of these kinds."""
    last = max((i for i, x in enumerate(log) if x["what"] in whats), default=-1)
    return log[last + 1:]


def _tell(w, found, news, odd):
    """One line for the coordinator, that wakes nobody: a chat at rest reads it behind its next turn, in one of its own. None goes out while one still
    lies there unread; after that what is new at once, and what stands every two hours."""
    for key, one in w.old.items():  # what was told stays known, also when this look cannot tell or cannot read
        if key == "owed-word" or key.startswith("owed-reply-") and w.now - one["at"] < TOLD_S:
            w.seen.setdefault(key, one)
    if w.b.away or not (sid := facts.coordinator(w.b)):
        return
    memory, chat = w.first("owed-word", sid), w.b.sessions.get(sid) or {}
    sent, replies = memory.get("sent"), [(one, mark, n) for mark, n in odd if not (one := w.first(f"owed-reply-{mark}-{n}")).get("told")]
    if not news and not replies:
        return
    if any(x["by"] == "owed" for x in w.b.engine.waiting(sid) or ()):  # a long turn: the last word waits for its end
        return
    if sent and not (chat.get("busy") or chat.get("idle_since") and facts.seconds(chat["idle_since"]) > sent):
        return
    if sent and not replies and news <= set(memory["news"]) and w.now - sent < facts.REPEAT_S:
        return
    parts = [x["what"] for x in found if x["key"] != "owed-day"]
    parts += [f"message {mark} names box {n}, and no open box has that number: say so in your next answer" for _, mark, n in replies]
    text = "What the owner is owed: " + "; ".join(parts) + "." if parts else "What the owner is owed:"
    text += f" See it: `{common.typed('kit owe')}`"
    if any(x["key"] == "owed-unsorted" for x in found):
        text += (f"\nEach thing they ordered or said yes to gets a box: `{common.typed('kit owe')} add \"<one statement>\" --from <numbers> --proof <what proves it> --on <job or row>`. "
                 f"What is none gets its kind: `{common.typed('kit ' + hear.words.HOW)}`")
    if any(x["key"] == "owed-day" for x in found):
        text += f"\nThe list of the day is due: put what `{common.typed('kit owe --day')}` prints on top of your next answer to them"
    with contextlib.suppress(common.Refused):  # it did not go out: the next look tries again
        if common.engine().send(sid, text, f"owed:{int(w.now)}", wake=False, later=w.b.engine.holds(sid), by="owed"):
            memory.update(sent=w.now, news=sorted(news))
            for one, *_ in replies:
                one["told"] = True
            book.event("word", news=len(news))


def _count(w, took):
    """How long the looks of a day take, in one line of the log for each day."""
    day, old = _today(w), w.old.get("owed-looks")
    if old and old["mark"] != day and old.get("n"):
        book.event("looks", day=old["mark"], n=old["n"], mean=round(old["sum"] / old["n"], 2), most=round(old["most"], 2))
    one = w.first("owed-looks", day)
    one.update(n=one.get("n", 0) + 1, sum=one.get("sum", 0) + took, most=max(one.get("most", 0), took))
