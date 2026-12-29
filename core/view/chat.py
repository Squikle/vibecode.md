"""What the kit prints under a command of the owner's chat: what is so now, for the reply that comes next.

A chat that has just started a job tends to say that it is done, and a question on the page goes unnamed. So the facts stand
where it looks last. A session of the kit and the tick get none of it.
"""
import contextlib
import os
from datetime import datetime, timedelta

import common
from branch import state
from roles import goal
from view import facts, now as page, show

AFTER = ("start", "drop", "batch", "ask")
FEW, NEW = 5, timedelta(hours=24)
STANDS = {**page.MOVING, "queued": "in line, not begun", "checking": "built, being checked", "mergeable": "checked, not in yet",
          "stopped": "stopped"}


def after(argv):
    """Called when the command went through. The note is a help: no fault of its own may fail that command."""
    ship = argv[:2] == ["gate", "ship"]
    if os.environ.get("KIT_TICK") or not (ship or argv[0] in AFTER):
        return
    with contextlib.suppress(Exception):
        if ship:                                            # the page asks for it no more
            common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.home())
        me = os.environ.get("OPENCODE_SESSION_ID")
        one = next((s for s in common.engine().sessions() if s["id"] == me and not s["ours"] and not s["parent"]), None)
        if one:
            print(text(datetime.now()))
        if one and one["role"] in show._talks() and (line := _no_goal(me)):
            print(line)


def _no_goal(me):
    """Orders go out without the goal and nobody would notice: the coordinator hears it, once in its chat."""
    path = common.work() / "kit" / "no-goal.json"
    told = common.read(path) or []
    if goal.text() or me in told:
        return ""
    common.write(path, [*told, me])
    return f"- no goal stands in {common.work() / 'goal.md'}, so every order goes out without it: write it now, short, in the owner's own words (`kit words`); " \
           "they never said it: ask them what all of this is for"


def text(now):
    every, main = state.batches(), state.main()
    here = [b for b in every if b["merged"]]
    if main["shipped"]:
        waits = show._commits(main["shipped"], "main")
        here = [b for b in here if b["merged"]["merge"] in waits]
    else:
        here = [b for b in here if (at := page.stamp(b["merged"]["at"])) and now - at < NEW]
    coming = [b for b in every if not b["merged"] and b["state"] != "closed"]
    out = ['What is so now. Say no more than this of a job, to "you" and in plain words:']
    if here:
        out.append(f"- in the project{f', not on the server: {_server(main)}' if main['shipped'] else ''}: {_names(here)}")
    out.append(f"- NOT done, NOT in the project: {_names(coming, STANDS)}" if coming else "- no job is open")
    known, asked = {b["id"]: b for b in every}, 0
    for a in common.read(common.work() / "kit" / "asks.json") or []:
        if (one := facts.question(a, known.get(a["batch"]), now)) and one["stands"] == "lost":
            out.append(f"- NOT DELIVERED, their answer \"{one['answer']}\" to question {one['n']}, \"{one['ask']}\": {one['why']}. Start a job with it, then "
                       f"the coordinator runs kit ask done {one['n']} --job <its id>; needed no more: --job -")
        elif one and one["stands"] == "open":
            over = f"\"{one['title']}\" is already {one['ended']}. " if one["ended"] else ""
            asked += 1
            went = "It is not done until they answer" if page.undone(one) else f"Waits until {one['until']:%H:%M}, then goes on with \"{one['pick']}\"" if one["until"] \
                else f"No answer by {one['limit']:%H:%M}, so the work goes on with \"{one['pick']}\"" if one["limit"] and not one["taken"] else f"Went with \"{one['pick']}\""
            out.append(f"- waits on them; your role's text says whether to name it now: question {one['n']}, \"{one['ask']}\" {went}. {over}"
                       f"If the owner answers it, the coordinator runs (another role sends it those words by `kit say coordinator`): kit ask done {one['n']} --words \"<the answer>\"; if they say fine so{'' if one['until'] else ', or it is out of date'}: kit ask done {one['n']}")
    if asked > 1:
        out.append(f"- {asked} questions are open: kit ask open has them with their choices")
    return "\n".join(out)


def _server(main):
    if main["stop"]:
        return "whether all of it passes its tests cannot be read, see the page"
    if main["red"]:
        return "the tests of everything together do not pass, so nothing goes there"
    if main["ship_error"]:
        return "sending it failed, see the page"
    if main["behind"]:
        return "the server's main has moved on and comes in first"
    return {"auto": "it goes there by itself once all is tested together",
            "request": "once all is tested together the line for their push and merge request is on the page"}.get(common.owner("ship"), "that takes their word")


def _names(some, stands=None):
    some = sorted(some, key=lambda b: b["since"], reverse=True)
    said = [f"\"{b['title']}\"" + (f" ({stands.get(b['state'], 'waits')})" if stands else "") for b in some[:FEW]]
    return ", ".join(said) + (f" and {len(some) - FEW} more" if some[FEW:] else "")
