"""`kit say <role or job> [--fyi] '<text>'`: one message from the agent that runs it into the chat of another agent of this project.

It goes to a chat by its id, else by its whole title, its role, or a whole word of its title; never to the sender, and never
to a role that cannot run `kit say` itself. More than one at work fits: they are listed, and nothing is sent. One that the owner
stopped is not woken: the tick would take the stop as over (`_goes_on` in `tick/run.py`). Nor one that rests for over `COLD_MIN`
minutes, as it would read its whole chat anew, unless it is named by its id: an answer goes back by the id that the first line of
each message names, however long it took. `--fyi`: nothing is wanted, so that line names no answer and a chat at rest is not
woken. It reads the message with its next turn, and never if it has none: not for a stop or a changed order.
What goes to the coordinator waits until its turn has ended, also an answer: no agent can call its own news urgent."""
import datetime
import os
import re
import time

import common
from roles import roles, start

COLD_MIN = 60
SHORT = 12  # of an id: enough to name one chat, as a rule


def say(to: str, text: str, fyi: bool = False) -> int:
    to, text = to.strip(), text.strip()
    if not to or not text:
        common.refuse("nothing to say, or nobody to say it to", "kit say <role or job> '<text>'", 2)
    engine, mine = common.engine(), os.environ.get("OPENCODE_SESSION_ID")
    chats = engine.sessions()  # only this project's: an agent of another one is no sender here
    me = next((s for s in chats if s["id"] == mine), None)
    if not me or not me["role"]:
        common.refuse("who says it is not known: this shell is no agent's of this project", "an agent runs it in its own chat")
    every = [s for s in chats if s["id"] != mine and not s["closed"]]
    team = [s for s in every if _answers(s["role"])]
    fit = [s for s in every if s["id"] == to] or to.startswith("ses_") and [s for s in every if s["id"].startswith(to)] or _named(to, team)
    to = fit[0]["id"] if len(fit) == 1 and to.startswith("ses_") else to
    warm = [s for s in fit if not _shut(s, "" if fyi else to)]
    if not fit:
        common.refuse(f"no other agent fits `{to}`", _list("say it to one of these", [s for s in team if not _shut(s)]) or "nobody else is there: ask who started you")
    if not warm:
        common.refuse(f"{fit[0]['role']} \"{fit[0]['title']}\" {_shut(fit[0])}", "ask who started you, or look it up: kit find" if _shut(fit[0], to) else "leave out --fyi, if they need to know it now")
    if len(warm) > 1:
        common.refuse(f"{len(warm)} fit `{to}`", _list("name one by its id", warm))
    one = warm[0]
    if not fyi:
        start.room(one["id"])
    short = mine[:SHORT] if sum(s["id"].startswith(mine[:SHORT]) for s in chats) == 1 else mine
    head = f"[{me['role']} {short}, an agent, {time.strftime('%H:%M')}" + ("]" if fyi else f". Answer: kit say {short} '<text>']")
    later = engine.holds(one["id"])
    try:
        sent = engine.send(one["id"], f"{head}\n{text}", f"say:{mine}:{time.time_ns()}", wake=not fyi, later=later, by=me["role"])
    except common.Refused as no:  # an answer that came too late, or broken: the message may be there all the same
        common.refuse(f"not known whether it reached {_name(one)}: {no}", "look into that chat before you say it again", 2)
    if not sent:
        common.refuse(f"{_name(one)} is gone", "ask who started you")
    print(f"SAID to {_name(one)}. " + "They are at work and get it once that turn has ended. " * (later and one["busy"])
          + ("An answer comes into this chat as a message." if not fyi else "It waits for their next turn, unread if none comes." if not one["busy"]
             else "They read it before their next step." * (not later)).strip())
    print("Your final answer goes there too: if it has nothing newer, make it the one word: said" if me["parent"] == one["id"] else
          "If that was all you were woken for, end with the one word: said. A result your starter waits for still goes into your final answer.")
    return 0


def _answers(role):
    """A role of the kit, not a chat of the owner's own, that may run `kit say`: a reader with a list of its own commands could not answer."""
    entry = roles.table(common.home()).get(role)
    return bool(entry) and "model" in entry and "say" in entry.get("kit", ["say"])


def _named(to, team):
    low, table = to.casefold(), roles.table(common.home())
    for fits in (lambda s: s["title"].casefold() == low, lambda s: low in (s["role"], table[s["role"]].get("kind_of")),
                 lambda s: re.search(rf"(?<![\w-]){re.escape(low)}(?![\w-])", s["title"].casefold())):
        if found := [s for s in team if fits(s)]:
            return found
    return []


def _shut(s, to=""):
    """Why no message wakes this chat, or ""."""
    if s["stopped"]:
        return "was stopped by the owner, who alone lets it go on"
    if s["failed"]:
        return f"broke off: {s['failed']}"
    cold = not s["busy"] and s["idle_since"] and s["id"] != to and \
        datetime.datetime.now() - datetime.datetime.fromisoformat(s["idle_since"]) > datetime.timedelta(minutes=COLD_MIN)
    return f"rests for over {COLD_MIN} minutes and would read its whole chat anew" if cold else ""


def _name(s):
    return f"{s['role']} \"{s['title']}\" {s['id']}"


def _list(what, rows):
    return rows and f"{what}: {'; '.join(map(_name, rows))}"
