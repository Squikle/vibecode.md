"""Does news for a chat wait there until its turn has ended? For the coordinator's it does: each item then has a turn of its own, the oldest first.
`one-at-a-time/index.js` does the same for the results that OpenCode hands in by itself. One file switches both off."""
import sqlite3
import sys

import common

OFF = "one-at-a-time.off"  # in `.work/`


def holds(who, sid):
    """`who`: the engine's. When nobody can tell whose chat it is, the news goes in at once."""
    try:
        chat = who(sid)
    except (common.Refused, OSError, ValueError, sqlite3.Error) as e:
        print(f"kit: whose chat {sid} is cannot be read, so what is sent goes in at once: {e}", file=sys.stderr)
        return False
    return bool(chat) and chat["agent"] == "coordinator" and not chat["parent"] and not (common.work() / OFF).exists()
