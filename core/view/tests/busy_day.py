"""A busy day, as `branch.state` and the records tell it. `python -I -X utf8 busy_day.py` prints its page."""
import sys
from datetime import datetime
from pathlib import Path

NOW = datetime(2026, 12, 21, 14, 20)
HEAD, OTHER = "1a" * 20, "2b" * 20
MAIN = {"red": None, "running": False, "covered": "covered", "shipped": "shipped", "ship_error": None}
SETTINGS = {"builders": 4, "ship": "hand", "night": 3}


def at(clock, day=21):
    return f"2026-12-{day:02}T{clock}:00"


def batch(bid, title, state, since, day=21, **more):
    """One batch with the keys `branch.state.batches()` gives it, as far as the page reads them."""
    owes = "builder" if state in ("building", "red", "changes", "conflict") else "reviewer" if more.get("review_owed") else None
    return {"id": bid, "title": title, "branch": bid, "state": state, "since": at(since, day), "mark": HEAD, "review_owed": False, "ready": {"head": HEAD},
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
                 **{"merged": {"merge": sha, "at": at(clock, day), "after_error": None, "unreviewed": None, "head": HEAD},
                    "closed": {"as": "merged", "why": None, "at": at(clock, day)}, **more})


BATCHES = [
    done("search-date", "Search by date", "19:58", "m0", day=20),
    done("test-speed", "Tests run in half the time", "09:40", "m4"),
    done("log-size", "Smaller log files", "10:10", "m5"),
    done("old-board", "Remove the old board view", "13:20", "m6",
         merged={"merge": "m6", "at": at("13:20"), "after_error": None, "unreviewed": None, "untested": ["Printing the old board: it is gone."]}),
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


# What the other parts give, each in the shape that was agreed on. A page without them has no line of theirs.
STEPS = [{"step": "Open a board", "ok": True, "error": None, "picture": None}, {"step": "Press Ctrl+Z", "ok": True, "error": None, "picture": None}]
WALKS = {"undo": {"head": HEAD, "at": at("11:32"), "verdict": "PASS", "why": None, "steps": STEPS},
         "big-text": {"head": HEAD, "at": at("12:02"), "verdict": "FAIL", "why": "Settings, Text size: no button of that name", "steps": [STEPS[0], {"step": "Settings, Text size", "ok": False, "error": "no button of that name", "picture": None}]},
         "keep-place": {"head": OTHER, "at": at("14:00"), "steps": STEPS}}       # walked in other code than what was merged
OTHERS = {
    "at_work": [{"role": "builder", "topic": "dark-cards", "since": at("13:40"), "context": 84000, "limit": 250000, "usd": 1.2, "cached": 0.96},
                {"role": "coordinator", "topic": "Your chat", "since": at("09:05"), "context": 121500, "limit": 250000, "usd": 3.45, "cached": 0.98}],
    "eta": [{"id": "dark-cards", "low": 2, "high": 4, "from": "big-text"}],
    "estimates": {"dark-cards": {"began": at("13:40"), "low": 2, "high": 4, "from": "big-text"}, "undo": {"began": at("09:20"), "low": 1.5, "high": 3, "from": "copy-card"},
                  "log-size": {"began": at("09:30"), "low": 0.5, "high": 0.75, "from": "undo"}},
    "walk": WALKS.get,
    "night": {"head": OTHER, "at": at("03:10"), "green": False, "reds": ["test_print", "test_export"]},
    "watch": [{"key": "gate:slot", "what": "A test part waits for its turn, the tests of `fast-start` hold it", "since": at("13:10"), "quiet_until": None, "why": None},
              {"key": "disk", "what": "The backup program has not run", "since": at("08:00", 19), "quiet_until": "2026-12-21", "why": "you were away"},
              {"key": "py", "what": "Python has an update", "since": at("08:00", 18), "quiet_until": "2026-12-24", "why": "after the holidays"}],
    "rounds": [{"kind": "lessons", "due": at("12:00"), "why": "ten jobs merged since the last one"}, {"kind": "docs", "due": at("12:00", 28), "why": None}],
    "planning": [{"role": "designer", "title": "Card look", "by_role": "coordinator", "at": at("12:10"), "result": ".work/design/cards/", "at_work": False, "newer": None},
                 {"role": "product", "title": "Sharing", "by_role": "coordinator", "at": at("14:00"), "result": ".work/plan/share/pass.md", "at_work": True, "newer": None}],
    "next": {"rows": [{"id": "share-link", "title": "Share a board by a link", "why": "", "plan": (3, 7)},
                      {"id": "share-rights", "title": "Who may open a shared board", "why": "it waits for `share-link`", "plan": (3, 7)},
                      {"id": "print-2", "title": "Print a board", "why": "its status: needs grooming", "plan": None}],
             "more": 12, "names": {"share-link": "Share a board by a link"}},
}


def commits(a, b):
    """m1, m2, m4, m5 and m6 were tested together; m3 came after them."""
    return {"m1", "m2", "m4", "m5", "m6"} | ({"m3"} if b == "main" else set())


def report(bid):
    return f"# Report\n\n## What changed\n\nCode.\n\n## Try\n\n{TRY[bid]}\n\n## Removed tests\n\nnone\n" if bid in TRY else None


def facts(**more):
    """The arguments of `facts.collect`, changed by `more`."""
    return {"batches": BATCHES, "queue": QUEUE, "main": MAIN, "tick": TICK, "asks": ASKS, "sessions": at_work(more.get("batches", BATCHES)), "commits": commits,
            "reports": report, "messages": lambda sid, since=None: [], "settings": SETTINGS, "disk_gb": 300, "now": NOW, **more}


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from view import facts as records, now
    asked = [*ASKS, {"n": 4, "batch": "dark-cards", "ask": "Which dark for the cards?", "pick": "blue-black", "choices": ["blue-black", "grey", "pure black"],
                     "at": at("14:10"), "until": at("14:40"), "answer": None, "done": False}]
    sys.stdout.buffer.write(now.page(records.collect(**facts(others=OTHERS, asks=asked))).encode("utf-8"))
