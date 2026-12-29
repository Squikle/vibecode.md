"""`kit waits`: which chats wait for a provider, until when, and which ended there with the one step that mends it. The files
are `waits.js`'s; whether a chat still is at work, or failed, OpenCode says: an old file alone shows nothing."""
import re
import sys
import time

import common

WHY = {"limit": "the limit is used up", "busy": "it is busy", "away": "it cannot be reached",
       "signed-out": "OpenCode is signed out of it", "no-credit": "no credit is left there",
       "cap": "a cap is reached there, and nothing proves that its reset is free", "model-gone": "{model} is no longer there"}
STEP = {"signed-out": "sign in to {provider} again (/connect in OpenCode)", "model-gone": "pick another model there with /models",
        "no-credit": "add credit at {provider}, or pick another model there with /models",
        "cap": "raise the cap at {provider} or wait for its reset, or pick another model there with /models"}
FAR = 8 * 24 * 3600e3  # as in waits.js: no reset is further away
CLAUDE = "run `claude auth login` in a terminal"  # OpenCode has no sign-in of its own for `claude-agent`


def main(argv):
    if argv[1:] and (argv[1] != "go" or len(argv) > 3):
        common.refuse(f"unknown argument {' '.join(argv[1:])!r}", "kit waits, or kit waits go [<chat>]", 2)
    waiting, ended = found(common.engine().sessions(), time.time() * 1000)
    if argv[1:]:
        return go(waiting, *argv[2:])
    walls = {}
    for rec, chat in waiting:
        walls.setdefault((rec["provider"], rec["case"]), []).append((rec, chat))
    for (provider, case), some in walls.items():
        first = min(rec["until"] for rec, _ in some)
        print(f"WAITS {len(some)} for {provider} until {at(first)}: {why(some[0][0])}. It said: {one_line(some[0][0]['says'])}")
        for rec, chat in some:
            print(f"  {at(rec['until'])} {chat['id']} {chat['title']}, since {at(rec['since'])}")
    for rec, chat in ended:
        print(f"ENDED {chat['id']} {chat['title']}, {at(rec['since'])}, {rec['provider']}: {why(rec)}. It said: {one_line(rec['says'])}")
        print(f"  for the owner to do: {step(rec)}, then write `go on` in that chat")
    print("They go on by themselves; at once: kit waits go [<chat>]" if waiting else "nobody waits")
    return 0


def found(sessions, now):
    """([(record, chat)] that wait, the first to go on first; those that ended at their provider)."""
    waiting, ended, chats = [], [], {s["id"]: s for s in sessions}
    for file in sorted((common.work() / "kit" / "waits").glob("*.json")):
        if not (chat := chats.get(file.stem)):
            continue
        try:
            rec = common.read(file)
            if (rec["until"] or 0) > now + FAR:
                raise ValueError(f"no wait ends at {rec['until']}")
            [at(rec["since"]), at(rec["until"] or 0), why(rec), step(rec), one_line(rec["says"])]
        except (common.Refused, ArithmeticError, LookupError, OSError, TypeError, ValueError) as e:
            print(f"kit waits: {file.name} is left out, it cannot be read: {e}", file=sys.stderr)  # the others still count
            continue
        if chat["busy"] and (rec["until"] or 0) > now:
            waiting.append((rec, chat))
        elif chat["failed"] and not chat["closed"]:
            ended.append((rec, chat))
    return sorted(waiting, key=lambda x: x[0]["until"]), ended


def go(waiting, chat=None):
    some = [rec["chat"] for rec, _ in waiting if chat in (None, rec["chat"])]
    if chat and not some:
        common.refuse(f"{chat} waits for no provider", "kit waits lists them")
    for one in some:
        common.write(common.work() / "kit" / "waits" / f"{one}.go", "")
    print(f"GO {len(some)}")
    return 0


def why(rec):
    return WHY[rec["case"]].format(**rec)


def step(rec):
    if rec["case"] == "signed-out" and rec["provider"] == "claude-agent":
        return CLAUDE
    return STEP.get(rec["case"], "wait until {provider} is there again; it was asked for hours").format(**rec)


def one_line(text):
    return re.sub(r"\s+", " ", text or "nothing")[:160]


def at(ms):
    form = "%H:%M" if time.strftime("%F", time.localtime(ms / 1000)) == time.strftime("%F") else "%Y-%m-%d %H:%M"
    return time.strftime(form, time.localtime(ms / 1000))
