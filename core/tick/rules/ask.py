"""A question to the owner with a time limit (`kit ask --wait`): the clock takes the pick once, `taken_at` in the question.

| The question | What becomes of it |
|---|---|
| no `until`, or its time is not over | nothing: it waits for the owner, who may take the limit off or put it back at any moment |
| answered, or his words reached nobody (`reached` false) | nothing: they hold, and the page has them |
| its time is over, and the owner talks to the asker or the coordinator | it waits for that chat, `TALK_S` at most: his answer is not in the record yet |
| over, the asker's chat is open | taken, and the asker hears its pick once |
| over, that chat is closed or gone, however long ago | taken, and the coordinator hears question and pick once: a closed chat is never opened by the clock |
| over, and no coordinator is there either (`facts.coordinator`: open, and used in the last day) | nothing: it stays open on the page until one of them is |
| taken by the clock, and a tick was killed before it told it | told, for `LATE_S`, to the one of the rows above |
| its asker went on before the time was over | nothing |

What became of its job changes nothing. An answer that was taken back leaves an open question: the same rows hold. `closed_at`
says when, not whether. The record is read anew under the lock of the answers before anything is written, and that lock is held
until the word is out: else an answer could come in between, and the chat would hear the pick last. The coordinator's can all the same: the word
waits there until its turn has ended (`engine/turns.py`), and an answer does not. So the word itself says that the owner's words in that chat hold."""
import re
import time

import common
from tick import facts

RULE = "ask"
LATE_S = 7 * 86400  # so long one that is taken is still told, if the tick was killed in between; its key is kept for longer
TALK_S = 15 * 60  # so long after its time the pick waits for a chat at work on the owner's words


def look(batches, engine, now):
    out, asks = [], facts.record("kit/asks.json")
    for a in asks if isinstance(asks, list) else []:
        if _state(a, now) not in ("over", "taken"):
            continue
        to = a.get("by") if facts.there(batches, a.get("by")) else None
        if not (to or facts.coordinator(batches)) or held(batches, a, now):
            continue
        asker = (engine.who(a.get("by")) or {}).get("title") or "a chat that is gone"  # one text for both: a killed tick sends it again as it was
        text = f"No answer to question {a['n']} of \"{asker}\" by {facts.clock(a['until'], now)}, \"{a['ask']}\": its pick holds, \"{a['pick']}\", and what follows is yours. " \
               f"Did the owner answer it in this chat, their words hold: the coordinator runs kit ask done {a['n']} --words \"<their words>\"; another role sends it those words by `kit say coordinator`"
        out.append({"key": f"{RULE}:-:{a['n']}-{re.sub(r'[^0-9]', '', a['until'])}", "what": text, "act": ("send", to, text) if to else ("tell", text),
                    "first": lambda held, n=a["n"], until=a["until"], to=to or facts.coordinator(batches): _take(held, batches, to, n, until)})
    return out


def held(b, a, now):
    """Its time is over, and the pick waits for a chat at work on the owner's words."""
    return _state(a, now) == "over" and now - facts.seconds(a["until"]) < TALK_S \
        and any(_talks(b, sid, a) for sid in {a.get("by") if facts.there(b, a.get("by")) else None, facts.coordinator(b)} - {None})


def _talks(b, sid, a):
    """The chat is at work on words of the owner that came since the question, or has them before it, or a pop-up to them."""
    busy = (b.sessions.get(sid) or {}).get("busy")
    his, after = facts.after_owner(b, sid)
    last = b.engine.messages(sid, facts.iso(b.now - 86400))[-1:] if busy else []
    return bool(his) and his["at"] >= a.get("at", "") and bool(busy or not after) or any("question" in x for m in last for x in m["tools"])


def _state(a, now):
    """`answered`, `waits` (its time is not over, or it has none), `over`, `taken` (by the clock, a short while ago), `went on`."""
    if a.get("done") or a.get("reached") is False:
        return "answered"
    if not a.get("until") or facts.seconds(a["until"]) > now and not a.get("taken_at"):
        return "waits"
    if not a.get("taken_at"):
        return "over"
    at = facts.seconds(a["taken_at"])  # before its time: its asker did that
    return "taken" if facts.seconds(a["until"]) <= at and now - at < LATE_S else "went on"


def _take(held, b, to, n, until):
    """False: an answer was first or is on its way (`answers` is held while it is sent), the limit is another one now, or gone, or the
    chat `to` that is to hear it was closed since the look."""
    path = common.work() / "kit" / "asks.json"
    try:
        held.enter_context(common.lock("answers", wait=0))
        if not facts.there(b, to):
            return False
        with common.lock("asks"):
            asks, now = common.read(path) or [], time.time()
            a = next((x for x in asks if x["n"] == n and until == x.get("until")), {})
            if _state(a, now) == "over":
                a["taken_at"] = facts.iso(now)
                common.write(path, asks)
                return True
    except common.Held:  # the next tick looks again
        return False
    return _state(a, now) == "taken"  # a tick was killed before it told it
