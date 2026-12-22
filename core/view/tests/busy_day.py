"""A busy day, as `branch.state` and the records tell it. `python -I -X utf8 busy_day.py` prints its page."""
import sys
from datetime import datetime
from pathlib import Path

NOW = datetime(2026, 12, 21, 14, 20)
HEAD, OTHER = "1a" * 20, "2b" * 20
MAIN = {"red": None, "running": False, "covered": "covered", "shipped": "shipped", "ship_error": None}
SETTINGS = {"builders": 4, "ship": "hand"}


def at(clock, day=21):
    return f"2026-12-{day:02}T{clock}:00"


def batch(bid, title, state, since, day=21, **more):
    """One batch with the keys `branch.state.batches()` gives it, as far as the page reads them."""
    owes = "builder" if state in ("building", "red", "changes", "conflict") else "reviewer" if more.get("review_owed") else None
    return {"id": bid, "title": title, "state": state, "since": at(since, day), "mark": HEAD, "asks": [], "review_owed": False,
            "owes": (owes, "") if owes else None, "stop": None, "result": None, "merged": None, "closed": None, **more}


def session(bid, role="builder", busy=True, last="14:18", idle=None, **more):
    """The newest session of a batch, with the keys the engine gives it."""
    return {"id": f"ses_{bid}_{role}", "title": bid, "batch": bid, "role": role, "parent": None, "busy": busy, "waits": False, "last": at(last),
            "idle_since": idle and at(idle), "failed": None, **more}


def at_work(batches):
    """A session with a fresh sign of life for each job that somebody owes a step."""
    return [session(b["id"], b["owes"][0]) for b in batches if isinstance(b, dict) and b["owes"]] if isinstance(batches, list) else []


def done(bid, title, clock, sha, day=21, state="closed", **more):
    """A batch that merged at `clock`; closed too unless `closed=None`."""
    return batch(bid, title, state, clock, day,
                 **{"merged": {"merge": sha, "at": at(clock, day), "after_error": None, "unreviewed": None},
                    "closed": {"as": "merged", "why": None, "at": at(clock, day)}, **more})


BATCHES = [
    done("search-date", "Search by date", "19:58", "m0", day=20),
    done("test-speed", "Tests run in half the time", "09:40", "m4"),
    done("log-size", "Smaller log files", "10:10", "m5"),
    batch("old-board", "Remove the old board view", "asking", "13:20", asks=["test_old_grid", "test_old_print"]),
    batch("drag-boards", "Drag a card to another board", "stopped", "13:50", stop={"why": "2 red gates"}),
    done("undo", "Undo", "11:30", "m1"),
    batch("pinch-zoom", "Zoom with two fingers", "changes", "14:12"),
    batch("copy-card", "Copy a card", "mergeable", "14:18"),
    batch("fast-start", "Faster start", "checking", "14:05", review_owed=True),
    done("big-text", "Bigger text", "12:00", "m2"),
    batch("dark-cards", "Dark theme for cards", "building", "13:40"),
    batch("card-colours", "Card colours", "queued", "13:45"),
    batch("picture", "Export a board as a picture", "queued", "13:55"),
    done("keep-place", "The board opens where you left it", "14:15", "m3", state="merged", closed=None),
]
QUEUE = {"card-colours": "behind dark-cards: both touch web/cards/colour.ts", "picture": None}
TICK = {"last_ok": at("14:19"), "last_error": None, "mode": {"all": "live"}, "acts": {}, "stopped": {}}
ASKS = [
    {"n": 1, "batch": "pinch-zoom", "ask": "How far can you zoom out: 25% or 10%?", "pick": "25%", "done": False},
    {"n": 2, "batch": "big-text", "ask": "Remember the text size per board or for all?", "pick": "for all", "done": True},
    {"n": 3, "batch": None, "ask": "Delete 12 GB of old logs for good?", "pick": "not done", "done": False},
]
TRY = {"undo": "1. Move a card.\n2. Press `Ctrl+Z`: it jumps back", "big-text": "Settings, Text size, pick Large",
       "keep-place": "Scroll down, close the board, open it again", "log-size": "Try spec: none (no visible change)", "test-speed": "none"}


def commits(a, b):
    """m1, m2, m4 and m5 were tested together; m3 came after them."""
    return {"m1", "m2", "m4", "m5"} | ({"m3"} if b == "main" else set())


def report(bid):
    return f"# Report\n\n## What changed\n\nCode.\n\n## Try\n\n{TRY[bid]}\n\n## Removed tests\n\nnone\n" if bid in TRY else None


def facts(**more):
    """The arguments of `facts.collect`, changed by `more`."""
    return {"batches": BATCHES, "queue": QUEUE, "main": MAIN, "tick": TICK, "asks": ASKS, "sessions": at_work(more.get("batches", BATCHES)), "commits": commits,
            "reports": report, "messages": lambda sid, since=None: [], "settings": SETTINGS, "disk_gb": 300, "now": NOW, **more}


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from view import facts as records, now
    sys.stdout.buffer.write(now.page(records.collect(**facts())).encode("utf-8"))
