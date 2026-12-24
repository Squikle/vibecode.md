"""`kit ask`: a question to the owner that stops nobody.

The asker names the choice it took and goes on; `Now.md` shows the question. `kit ask done` closes it, and brings other
words back to the session that asked. `.work/kit/asks.json` holds them all, closed ones too: nobody takes one out, as the next number is counted from them.
"""
import argparse
import contextlib
import hashlib
import os
import re
import sys
from datetime import datetime, timedelta

import common
from branch import asks as asked, state
from roles import roles
from view.now import stamp, undone, urgency, when

HOW = ('kit ask <batch|-> "<question>" --pick "<the choice you took>" (where no choice is safe: --pick "not done"), '
       'or two to four times --choice "<text>" with your own first; --wait <minutes>: you go on after that, not before. '
       'kit ask open; kit ask log [all]; kit ask done <n> [--words "<the owner\'s words>" | --job <the job that has words which reached nobody, or - for none>]')
INNER = re.compile(r"\bthe owner\b(?! of)|^owner\b|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b", re.I)
LONGEST = {"question": 160, "pick": 60}   # what `Now.md` shows; a question cut short cannot be answered
LOGGED = 20                               # questions `kit ask log` shows
CHOICES, LONGEST_WAIT = (2, 4), 24 * 60    # a pop-up shows no more; who waits longer than a day has ended by then


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, HOW, 2)


def main(argv):
    if argv[1:] == ["open"]:
        print(open_ones())
        return 0
    if argv[1:] in (["log"], ["log", "all"]):
        print(log(None if argv[2:] else LOGGED))
        return 0
    closing = argv[1:2] == ["done"]
    args = Args(prog="kit ask", add_help=False, allow_abbrev=False)
    if closing:
        args.add_argument("n", type=int)
        one = args.add_mutually_exclusive_group()           # with both the new words would be lost
        one.add_argument("--words")
        one.add_argument("--job")
    else:
        args.add_argument("batch")
        args.add_argument("question")
        args.add_argument("--pick")
        args.add_argument("--choice", action="append", default=[])
        args.add_argument("--wait", type=int)
    got = args.parse_args(argv[2:] if closing else argv[1:])
    me = os.environ.get("OPENCODE_SESSION_ID") or None
    reached = True
    if closing:
        if any(x is not None and not x.strip() for x in (got.words, got.job)):      # a variable that is not set is no yes of the owner's
            common.refuse("an empty --words or --job", f"kit ask done {got.n} --words \"<the owner's words>\"; with neither when the choice stands", 2)
        reached, says = taken_over(got.n, got.job) if got.job else done(got.n, (got.words or "").strip(), me)
        print(f"{'ANSWERED' if reached else 'NOT DELIVERED'} {got.n}: {says}")
    else:
        batch, says = None if got.batch == "-" else got.batch, _line(got.question)
        pick, choices = _choices(got.pick, got.choice)
        until = _until(got.wait, pick)
        n = add(batch, says, pick, me, choices, until)
        _tell(n, batch, says, pick, me, choices, until)
        print(f"ASKED {n}" + (f"\nUntil {until[11:16]} do nothing that depends on it. The answer comes into this chat; none by then: go on with \"{pick}\"." if until else "") +
              f"\nIf the owner answers here in this chat: kit ask done {n} --words \"<their words>\"")
    if not os.environ.get("KIT_TICK"):                      # the page shows it now, not at the next 5 minutes
        common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.home())
    return 0 if reached else 1


def _choices(pick, choices):
    """(the choice that was taken, all of them with that one first)"""
    pick, choices = _line(pick or ""), list(dict.fromkeys(_line(x) for x in choices))
    if not choices:
        return pick, []
    pick = pick or choices[0]
    if pick not in choices:
        common.refuse(f"--pick \"{pick}\" is none of the choices", "leave --pick out: the first --choice is the one you take", 2)
    if not CHOICES[0] <= len(choices) <= CHOICES[1]:
        common.refuse(f"{len(choices)} choices, {CHOICES[0]} to {CHOICES[1]} can be shown", "name the ones that differ for the owner; the others belong in your report", 2)
    if "" in choices:
        common.refuse("a choice is empty", "say in each --choice what is done then", 2)
    if long := next((x for x in choices if len(x) > LONGEST["pick"]), None):
        common.refuse(f"a choice has {len(long)} characters, the page shows {LONGEST['pick']}", "say it shorter; the details belong in your report", 2)
    return pick, [pick, *(x for x in choices if x != pick)]


def _until(minutes, pick):
    if minutes is None:
        return None
    if not 1 <= minutes <= LONGEST_WAIT:
        common.refuse(f"--wait {minutes}", f"minutes, 1 to {LONGEST_WAIT}", 2)
    if undone({"pick": pick}):
        common.refuse("after the wait you go on with your choice, and \"not done\" is none", "leave --wait out: it stays open until it is answered", 2)
    return (datetime.now() + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def add(batch, question, pick, by, choices=(), until=None):
    """Stores the question and gives its number. The same session asking the same again gets the number it had."""
    for name, text in (("question", question), ("pick", pick)):
        if not text:
            common.refuse(f"no {name}", HOW, 2)
        if len(text) > LONGEST[name]:
            common.refuse(f"the {name} has {len(text)} characters, the page shows {LONGEST[name]}",
                          "say it shorter; the details belong in your report")
    if found := _inner(question):
        common.refuse(f"the question says \"{found}\", and the owner reads it", "write it to them, as \"you\", in words for somebody who "
                      "never saw the code: \"Should a city with no weather yet stand last?\"")
    if batch and not state.of(batch):
        common.refuse(f"no batch {batch}", 'a question about no batch: kit ask - "<question>" --pick "<choice>"')
    with common.lock("asks"):
        asks = _read()
        for a in asks:
            if (a["batch"], a["by"], a["ask"], a["done"]) == (batch, by, question, False) and not lost(a):
                a.update({"pick": pick, "choices": list(choices), "until": until or a.get("until")})
                if until:                                   # it waits anew
                    a.pop("taken_at", None)
                common.write(_path(), asks)
                return a["n"]
        n = max((a["n"] for a in asks), default=0) + 1      # never used again: a late answer must not meet another question
        common.write(_path(), [*asks, {"n": n, "batch": batch, "by": by, "ask": question, "pick": pick,
                                       "at": datetime.now().isoformat(timespec="seconds"), "answer": None, "done": False,
                                       **({"choices": list(choices)} if choices else {}), **({"until": until} if until else {})}])
    return n


def open_ones():
    """All that is open, for one pop-up: a question, what there is to choose, and what holds without an answer."""
    out, known = [], {b["id"]: b for b in state.batches()}
    for a in sorted((a for a in _read() if not a["done"] and not lost(a)), key=lambda a: urgency(a, waits(a, known.get(a["batch"])))):
        b = known.get(a["batch"])
        about = f" (about \"{b['title'] if b else a['batch']}\")" if a["batch"] else ""
        out.append(f"{a['n']}. {a['ask']}{about}\n   {' | '.join(a.get('choices') or [a['pick']])}\n   {_holds(a, b)}")
    return "\n".join([*out, "Ask them all in one pop-up, the choices as they stand here, the first one as the one that was taken. "
                      "Then for each: kit ask done <n> --words \"<the answer>\""] if out else ["No question is open."])


def log(most):
    """The newest questions, open or not: what there was to choose, what holds, by whom and since when."""
    every, known = sorted(_read(), key=lambda a: a["n"], reverse=True), {b["id"]: b for b in state.batches()}
    out = []
    for a in every[:most]:
        b = known.get(a["batch"])
        about = f" (about \"{b['title'] if b else a['batch']}\")" if a["batch"] else ""
        out.append(f"{a['n']}. {a['ask']}{about}\n   {' | '.join(a.get('choices') or [a['pick']])}\n   asked {when(stamp(a.get('at')))}. {_became(a, b)}")
    if not out:
        return "Nothing was asked yet."
    more = [f"and {len(every) - most} older: kit ask log all"] if most and len(every) > most else []
    return "\n".join([*out, *more, "Another choice after all? Is its job still open: kit spawn builder <job> --note \"<the question and the new choice>\". Is it merged: a new job."])


def _became(a, b):
    """How a question ended: by the owner's words, by itself at its time, or with its job."""
    pick, until, end = a["pick"], stamp(a.get("until")), ended(a, b)
    if a["done"] or lost(a):
        at = stamp(a.get("closed_at"))
        nobody = f". It reached nobody: {a['why']}" + (f". Now {'in job ' + a['job'] if a.get('job') else 'closed, no job has it'}" if a["done"] else ". Not delivered yet") if a.get("reached") is False else ""
        return (f"The owner: \"{_line(a['answer'])}\"" if a["answer"] else f"Closed with no words: \"{pick}\" stands") + (f", {when(at)}" if at else "") + nobody
    if end:
        if not b["merged"]:
            return f"Never answered: its job was {end['as']} {when(stamp(end['at']))}"
        if not undone(a):
            return f"No answer: went on by itself with \"{pick}\", its job merged {when(stamp(end['at']))}"
    if until and not waits(a, b):
        return (f"It went on without an answer, {when(wait_ends(a, b))}, with" if a.get("taken_at") else f"No answer by {when(until)}: goes on by itself with") + f" \"{pick}\""
    return f"Open. {_holds(a, b)}"


def ended(a, b):
    """The end of the question's job `b`, merged or dropped, or None. One that came before the question is no answer to it."""
    end = (b or {}).get("merged") or (b or {}).get("closed")
    at, asked = stamp(end["at"]) if end else None, stamp(a.get("at"))
    return None if at and asked and asked >= at else end


def lost(a):
    """The owner's words are there, and nobody who could act on them has them."""
    return a.get("reached") is False and not a["done"]


def wait_ends(a, b=None):
    """When the wait of the asker ended or will end, or None: it never waited, or nobody knows. It ends at its time, with the owner's
    words, with the job `b`, or when the asker hands in or is set to work again (`went_on`)."""
    until, closed, end = stamp(a.get("until")), stamp(a.get("closed_at")), ended(a, b)
    if not until or a["done"] and not closed:
        return None
    return min(x for x in (until, stamp(a.get("taken_at")), closed, end and stamp(end["at"])) if x)


def waits(a, b=None, now=None):
    """Until when its asker waits for the answer, or None. The command, the tick and the page all ask here."""
    ends = wait_ends(a, b)
    return ends if ends and ends > (now or datetime.now()) else None


def wait_of(asks, by, jobs=None):
    """The last wait of session `by` for the owner, or None: {"until": as it is stored, "ends": when it ended or will end, "ran_out"}. The
    tick leaves that session alone so long, and the page says so. `jobs`: {id: its records}."""
    found = []
    for a in asks if by and isinstance(asks, list) else []:
        with contextlib.suppress(Exception):                # a bad record is named by the page
            if a["by"] == by and (ends := wait_ends(a, (jobs or {}).get(a["batch"]))):
                found.append({"until": a["until"], "ends": ends, "ran_out": ends == stamp(a["until"])})
    return max(found, key=lambda x: x["ends"], default=None)


def went_on(by, batch=None, began=""):
    """Session `by` handed in its work or was set to work again: it waits for no answer any more. Else a real hang would hide behind its
    open question. The question stays open. `batch`: the job it hands in, by a command that began at `began`: an answer from before that
    holds the merge no longer (`unheard`), a later one does. One that nobody has shown the builder yet is said here, and holds until the
    hand-in after this one. True: there was one that ended. A help: what goes wrong is said, and fails no command."""
    heard, fresh = {}, {}

    def change(a):
        waited, new = a.get("by") == by and waits(a), batch and a.get("batch") == batch and a.get("unheard") and a["closed_at"] < began
        if waited:
            a["taken_at"] = datetime.now().isoformat(timespec="seconds")
        if new and (a["by"] == by or a.get("shown")):       # its own chat had the words, or it was told them
            del a["unheard"]
            heard[a["n"]] = a
        elif new:
            a["shown"] = True
            fresh[a["n"]] = a
        return waited or new
    _change(change, "that this session waits no more")
    for a in fresh.values():
        print(f"kit: since the last hand-in the owner answered \"{a['ask']}\" with \"{a['answer']}\"; the work went with \"{a['pick']}\". Do what they said, then kit ready {batch} again, also when nothing changes: it goes in only after that")
    return bool(heard)


def told(batch, text):
    """The message that set the builder to work has the owner's words: its next hand-in counts for them, and those that had reached
    nobody have their job now."""
    def change(a):
        if found := a.get("batch") == batch and a.get("unheard") and (lost(a) or not a.get("shown")) and passed_on(a) in text:
            a.update(shown=True, **({"done": True, "job": batch} if lost(a) else {}))
        return found
    _change(change, "that the builder has the owner's words")


def overtaken(batch):
    """The job is merged, and what the owner answered since its last hand-in is not in it: by hand, or in the moment of the merge."""
    def change(a):
        if found := a.get("batch") == batch and a.get("unheard"):
            del a["unheard"]
            a.update(done=False, reached=False, why="its job was merged without it")
        return found
    _change(change, "that the merge went without an answer")


def passed_on(a):
    return f"The owner answered \"{a['ask']}\" with \"{a['answer']}\"; the work went with \"{a['pick']}\". Do what they said, then hand in, also when nothing changes."


def _change(change, what):
    """`change(a)` changes a question and says so. Nothing is written when none did; a failure is said, and fails no command."""
    try:
        if any([change(dict(a)) for a in _read() if isinstance(a, dict)]):
            with common.lock("asks"):
                asks = _read()
                if any([change(a) for a in asks if isinstance(a, dict)]):
                    common.write(_path(), asks)
    except (common.Refused, KeyError, TypeError, AttributeError, ValueError) as e:
        print(f"kit: asks.json does not say {what}: {e}", file=sys.stderr)


def _holds(a, b=None):
    """What is so without an answer."""
    if undone(a):
        return "It is not done until the owner answers"
    until = waits(a, b)
    return f"The work waits until {until:%H:%M}, then goes on with \"{a['pick']}\"" if until else f"The work goes on with \"{a['pick']}\""


def _inner(question):
    """What speaks about the owner, or by a name only the kit knows. An id that is a plain word is none."""
    if found := INNER.search(question):
        return found[0]
    ids = [b["id"] for b in state.batches() if re.search(r"[-_.\d]", b["id"])]
    return next((i for i in ids if re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-])", question)), None)


def _tell(n, batch, question, pick, me, choices=(), until=None):
    """The owner's chat hears of it at once, so its next reply can name it. The page has it in any case: nothing here fails the asker."""
    with contextlib.suppress(Exception):
        engine, talks = common.engine(), [name for name, role in roles.table(common.home()).items() if role.get("default")]
        chats = [s for s in engine.sessions() if s["role"] in talks and not s["ours"] and not s["closed"]]
        chat = max(chats, key=lambda s: s["updated"])["id"] if chats else None
        if chat and chat != me:
            b = state.of(batch) if batch else None
            end = "merged" if b and b["merged"] else b and b["closed"] and b["closed"]["as"]
            about = f" about \"{b['title']}\"{f', which is already {end},' if end else ''}" if b else ""
            goes, others = _holds({"pick": pick, "until": until, "done": False}), [x for x in choices if x != pick]
            others = f" Or: {', '.join(others)}." if others else ""
            engine.send(chat, f"Question {n}{about} waits on the page: \"{question}\" {goes}.{others} Name it to the owner "
                        "now, as \"you\" and in plain words. More than one open, or one with choices: `kit ask open`, and all of them in one pop-up.", f"asked:{n}:{hashlib.sha256(f'{question}|{pick}'.encode()).hexdigest()[:12]}")


def done(n, words, me):
    """(did it reach somebody, what became of the answer) of question `n`. It is stored last: when the sending fails, the same command
    works again, and the key keeps it one message. Who waits is told in any case; who went on, only when there are other words. Words that
    reach nobody are kept, and the question stays open until `taken_over`."""
    with common.lock("answers"):                            # of two answers at once the second finds it closed
        one = _open(_read(), n)
        batch = state.of(one["batch"]) if one["batch"] else None
        waited, end = waits(one, batch), ended(one, batch)  # asked once: the time may run out while this sends
        other = words if _line(words).casefold() != one["pick"].casefold() else ""
        if lost(one) and not words:
            common.refuse(f"the owner said \"{_line(one['answer'])}\" to question {n}, and it reached nobody", f"kit ask done {n} --job <the job that has it now, or - for none>")
        why, says = _deliver(one, other, me, batch, end, waited) if other or waited else (None, _stands(one, batch, end))
        with common.lock("asks"):                           # only now: nobody who asks waits for the sending
            asks = _read()
            holds = other and batch and not (batch["merged"] or batch["closed"])
            if holds and (now := state.of(batch["id"])) and now["merged"]:      # while this was sent
                holds, (why, says) = False, _deliver(one, other, me, now, now["merged"], False)
            _open(asks, n).pop("shown", None)                   # other words than those the builder was told
            _open(asks, n).update(answer=words or (one["pick"] if waited else None), done=not why, closed_at=datetime.now().isoformat(timespec="seconds"),
                                  **({"unheard": bool(holds)} if holds or one.get("unheard") else {}),
                                  **({"reached": not why, "why": why} if why or lost(one) else {}))
            common.write(_path(), asks)
    return not why, says


def taken_over(n, job):
    """Closes a question whose answer reached nobody: `job` has it now, or with `-` nobody needs it."""
    b = state.of(job) if job != "-" else None
    with common.lock("asks"):
        asks = _read()
        one = _open(asks, n)
        if not lost(one):
            common.refuse(f"no words of the owner's to question {n} were lost", f"kit ask done {n} --words \"<their words>\"")
        if job != "-" and (not b or b["closed"] and not b["merged"] or job == one["batch"] and b["merged"]):
            common.refuse(f"{job} is no job that can do it", f"kit start <id> with the owner's words in its brief, then kit ask done {n} --job <id>")
        one.update(done=True, job=b and job)
        if job != one["batch"]:                             # it holds that merge no longer
            one.pop("unheard", None)
        common.write(_path(), asks)
    return True, f"{b['title']} has \"{_line(one['answer'])}\" now" if b else "closed, and no job has it"


def _stands(one, batch, end):
    """Why nobody is told."""
    if end:
        return f"{batch['title']} is already {'merged' if batch['merged'] else end['as']}: nothing is sent"
    ends = wait_ends(one)
    return "choice stands, nothing is sent: " + ("it stays not done, and no work waits for it" if undone(one) else
                                                 f"the wait ended at {ends:%H:%M}, and the work goes on with it" if ends else "the work did not wait and went on with it")


def _deliver(one, words, me, batch, end, waited):
    """(why it reached nobody, or None; what became of it). `words`: only when they say something else than the choice."""
    n = one["n"]
    if batch and (batch["merged"] or batch["closed"]) and not waited:       # `waited`: asked when the job had ended, by somebody who is there
        as_ = "merged" if batch["merged"] else batch["closed"]["as"]
        why = f"its job was already {as_}" + (f" with \"{one['pick']}\"" if batch["merged"] and not undone(one) else "")
        return why, f"{batch['title']} is already {as_}; fix: start a follow-up with his words, then kit ask done {n} --job <its id>"
    late = f". {batch['title']} is handed in: it goes in only after the next kit ready {batch['id']} of its builder, also when nothing changes" \
        if words and batch and (batch["unheard"] or batch["below"] in ("checking", "gate-lost", "mergeable")) else ""
    text = f"The owner answered your question \"{one['ask']}\": \"{words or one['pick']}\". " + (
        "You waited for it: go on with that." + (f" Your own choice was \"{one['pick']}\"." if words else "") if waited else
        f"You went with \"{one['pick']}\". If that asks for something else, change it and say so in your report.") + late[1:]
    key = f"ask:{n}:{one['at']}:{hashlib.sha256(text.encode()).hexdigest()[:12]}"       # of the whole text: it changes when the wait runs out
    try:
        engine, number, beside = common.engine(), "", ""
        # before it is sent, and also when the builder had it itself; not the kit's own sentence, nor in a job that has ended
        if words and batch and not (batch["merged"] or batch["closed"]) and one["by"] == engine.session_id("builder", batch["id"]):
            wish = asked.put(batch["id"], text, words=words)
            number, beside = f"number {wish['n']} in {asked.path(batch['id'])}", asked.beside(batch["id"], wish)
            beside = "\n" + beside.replace("the same words again", f"kit spawn builder {batch['id']} --note <their words>") if beside else ""
            text += f" It is {number}. Where a lower number goes against it, this one wins."
        if one["by"] and one["by"] == me:
            return None, (f"you asked it, act on these words{late}" + f"; they are {number}" * bool(number) + beside if words else
                          f"you asked it, go on with \"{one['pick']}\"")
        if one["by"] and engine.send(one["by"], text, key):
            return None, f"sent to {batch['title'] if batch else _title(engine, one['by'])}" + beside
    except (OSError, RuntimeError, common.Refused) as e:
        why, first = (e.why, f"{e.fix}, then ") if isinstance(e, common.Refused) else (e, "")
        common.refuse(f"the answer was not sent: {why}", f"{first}run the same command again; nothing is stored yet")
    way = f"act on these words yourself, then kit ask done {n} --job -" if not batch or batch["merged"] or batch["closed"] else \
        (f"kit spawn builder {batch['id']}: its message has these words" if batch["tree"] else "none needed: its builder gets these words when it starts") \
        + f"; they are {number}" * bool(number)
    return "the session that asked is gone", f"the session that asked is gone; fix: {way}" + beside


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
