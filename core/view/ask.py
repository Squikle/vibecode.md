"""`kit ask`: a question to the owner that stops nobody.

The asker names the choice it took and goes on; `Now.md` shows the question. `kit ask done` closes it, and brings other
words back to the session that asked. `.work/kit/asks.json` holds them all, closed ones too: nobody takes one out, as the next number is counted from them.
"""
import argparse
import hashlib
import os
from datetime import datetime

import common
from branch import state

HOW = ('kit ask <batch|-> "<question>" --pick "<the choice you took>" (where no choice is safe: --pick "not done"), '
       'or kit ask done <n> [--words "<the owner\'s words>"]')
LONGEST = {"question": 160, "pick": 60}   # what `Now.md` shows; a question cut short cannot be answered


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, HOW, 2)


def main(argv):
    closing = argv[1:2] == ["done"]
    args = Args(prog="kit ask", add_help=False, allow_abbrev=False)
    if closing:
        args.add_argument("n", type=int)
        args.add_argument("--words")
    else:
        args.add_argument("batch")
        args.add_argument("question")
        args.add_argument("--pick", required=True)
    got = args.parse_args(argv[2:] if closing else argv[1:])
    me = os.environ.get("OPENCODE_SESSION_ID") or None
    if closing:
        print(f"ANSWERED {got.n}: {done(got.n, (got.words or '').strip(), me)}")
    else:
        print(f"ASKED {add(None if got.batch == '-' else got.batch, _line(got.question), _line(got.pick), me)}")
    if not os.environ.get("KIT_TICK"):                      # the page shows it now, not at the next 5 minutes
        common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.main_checkout())
    return 0


def add(batch, question, pick, by):
    """Stores the question and gives its number. The same session asking the same again gets the number it had."""
    for name, text in (("question", question), ("pick", pick)):
        if not text:
            common.refuse(f"no {name}", HOW, 2)
        if len(text) > LONGEST[name]:
            common.refuse(f"the {name} has {len(text)} characters, the page shows {LONGEST[name]}",
                          "say it shorter; the details belong in your report")
    if batch and not state.of(batch):
        common.refuse(f"no batch {batch}", 'a question about no batch: kit ask - "<question>" --pick "<choice>"')
    with common.lock("asks"):
        asks = _read()
        for a in asks:
            if (a["batch"], a["by"], a["ask"], a["done"]) == (batch, by, question, False):
                a["pick"] = pick
                common.write(_path(), asks)
                return a["n"]
        n = max((a["n"] for a in asks), default=0) + 1      # never used again: a late answer must not meet another question
        common.write(_path(), [*asks, {"n": n, "batch": batch, "by": by, "ask": question, "pick": pick,
                                       "at": datetime.now().isoformat(timespec="seconds"), "answer": None, "done": False}])
    return n


def done(n, words, me):
    """Closes question `n` and says what became of the answer. It is stored last: when the sending fails, the same command
    works again, and the key keeps it one message."""
    with common.lock("answers"):                            # of two answers at once the second finds it closed
        says = _deliver(_open(_read(), n), words, me) if words else "choice stands"
        with common.lock("asks"):                           # only now: nobody who asks waits for the sending
            asks = _read()
            _open(asks, n).update(answer=words or None, done=True)
            common.write(_path(), asks)
    return says


def _deliver(one, words, me):
    batch = state.of(one["batch"]) if one["batch"] else None
    if batch and (batch["merged"] or batch["closed"]):
        end = batch["closed"]["as"] if batch["closed"] else "merged"
        return f"{batch['title']} is already {end}; fix: start a follow-up with his words"
    if one["by"] and one["by"] == me:
        return "you asked it, act on these words"
    text = (f"The owner answered your question \"{one['ask']}\": \"{words}\". You went with \"{one['pick']}\". "
            "If that asks for something else, change it and say so in your report.")
    key = f"ask:{one['n']}:{one['at']}:{hashlib.sha256(words.encode()).hexdigest()[:12]}"
    try:
        engine = common.engine()
        if one["by"] and engine.send(one["by"], text, key):
            return f"sent to {batch['title'] if batch else _title(engine, one['by'])}"
    except (OSError, RuntimeError, common.Refused) as e:
        why, first = (e.why, f"{e.fix}, then ") if isinstance(e, common.Refused) else (e, "")
        common.refuse(f"the answer was not sent: {why}", f"{first}run the same command again; nothing is stored yet")
    way = f"kit spawn builder {batch['id']} --note \"<the question and the answer>\"" if batch else "act on these words yourself"
    return f"the session that asked is gone; fix: {way}"


def _title(engine, sid):
    try:
        return next(s["title"] for s in engine.sessions() if s["id"] == sid)
    except (StopIteration, OSError, RuntimeError, common.Refused):      # it was sent: a name is no reason to say otherwise
        return "the session that asked"


def _open(asks, n):
    one = next((a for a in asks if a["n"] == n), None)
    if one and not one["done"]:
        return one
    why = f"question {n} is closed already, with \"{one['answer'] or one['pick']}\"; nothing changed" if one else f"no question {n}"
    common.refuse(why, f"open are {', '.join(str(a['n']) for a in asks if not a['done']) or 'none'}")


def _path():
    return common.work() / "kit" / "asks.json"


def _read():
    return common.read(_path()) or []


def _line(text):
    return " ".join(text.split())
