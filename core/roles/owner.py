"""`kit owner`: the owner's settings and their yes, in `.work/kit/owner.json`; this file alone writes it. An agent quotes the
owner, and the quote is looked up in their own chats: that finds invented consent. It does not prove that they meant this,
so the whole message is printed and kept beside the quote. Without a quote only the owner may set something, at a keyboard
of their own."""
import os
import re
import sys
from datetime import datetime

import common
from branch import state
from roles import roles

SHIP = ("hand", "auto")
AGENT = "OPENCODE_SESSION_ID"  # stands in an agent's shell


def set_(key, value, words=None):
    value, found = _value(key, value), _said(words) if words is not None else _typed()
    _keep("set", key, {"value": value, "words": words, **found})
    print(f"OWNER {key} {value}{_whole(found)}")
    return _tick()


def yes(key, words):
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", key):
        common.refuse(f"no key {key!r}", "small letters, digits, `.`, `_` and `-`", 2)
    covers, asked = _tests(key[len("tests-"):]) if key.startswith("tests-") else ([], None)
    found = _said(words)
    _keep("yes", key, {"words": words, "covers": covers, **found}, asked)
    print(f"OWNER yes {key}{': ' + ', '.join(covers) if covers else ''}{_whole(found)}")
    return _tick()


def _value(key, value):
    value = value.strip()
    if key == "builders":
        if re.fullmatch(r"\d{1,2}", value, re.A) and 1 <= int(value) <= 20:
            return int(value)
        common.refuse(f"builders is a number from 1 to 20, not {value!r}", "kit owner set builders 4", 2)
    if key == "top_model":
        known = roles.models(common.main_checkout())
        return value if value in known else common.refuse(f"no model {value!r}", f"one of {', '.join(known)}", 2)
    if key == "ship":
        return value if value in SHIP else common.refuse(f"ship is {' or '.join(SHIP)}, not {value!r}", "kit owner set ship hand", 2)
    if key == "vault":
        return value if value and value.isprintable() else common.refuse("vault is a folder", "kit owner set vault .work/vault", 2)
    common.refuse(f"no setting {key!r}", "one of builders, top_model, vault, ship", 2)


def _typed():
    """An agent's shell may look like a terminal, so its mark counts too; the guard refuses such a call before it runs."""
    if os.environ.get(AGENT) or not _keyboard():
        common.refuse("no words of the owner", 'add --words "<their words>"; the owner sets it in kit menu')
    return {"at": datetime.now().isoformat(timespec="seconds")}


def _keyboard():
    if not sys.stdin or not sys.stdin.isatty():
        return False
    if not common.WIN:
        return True
    import ctypes  # for Windows `nul` is a terminal too: only a console has a mode
    import msvcrt
    mode = ctypes.c_ulong()
    return bool(ctypes.windll.kernel32.GetConsoleMode(ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno())), ctypes.byref(mode)))


def _said(words):
    return common.engine().owner_said(words) or common.refuse(
        f"the owner did not write {words!r} in a chat of this project in the last 7 days",
        'quote one message letter by letter, in its order: all of it, or pieces of three words or more with "..." between them '
        "(a message of one or two words counts for a day). Else ask them")


def _whole(found):
    """The message the quote is from: a "no" before it, or a text they only pasted, shows there."""
    return "".join([f"\nThe owner, {found['at']}:", *(f"\n> {x}" for x in found["text"].splitlines())]) if "text" in found else ""


def _tests(batch):
    """(the tests this yes allows to go: those the batch names now, when it named them)."""
    found = state.of(batch)
    ready = found and found["id"] == batch and found["ready"]
    if not ready or not ready["needs_yes"]:
        common.refuse(f"no removed test of {batch or 'a batch'} waits for a yes", "kit batch <id> shows what waits")
    if not ready.get("asked_at"):  # not `at`: that one stays when the list grows at the same commit
        common.refuse(f"ready.json of {batch} does not say since when the owner is asked", f"kit ready {batch}")
    return list(ready["needs_yes"]), ready["asked_at"]


def _keep(part, key, entry, since=None):
    """`since`: when what a yes covers was there. A setting covers nothing older than the entry it replaces."""
    path = common.work() / "kit" / "owner.json"
    with common.lock("owner"):
        have = common.read(path) or {}
        rows = have.get(part) or {}
        if part == "set":
            since = (rows.get(key) or {}).get("at")
        if entry["words"] is not None and since and entry["at"] < since:
            common.refuse(f"the owner wrote that at {entry['at']}, before {'the setting' if part == 'set' else 'the list of tests'} "
                          f"of {since}", "ask the owner again")
        common.write(path, {**have, part: {**rows, key: entry}})


def _tick():
    if not os.environ.get("KIT_TICK"):
        common.detach([*common.kit_cmd(), "tick", "once"], cwd=common.main_checkout())
    return 0
