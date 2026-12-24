"""`kit menu`: the owner's settings on one screen. Each change goes through `kit owner set`; this file writes nothing.

`press` and `lines` know no terminal: a key and the screen's state in, the state and the screen's lines out.
"""
import contextlib
import os
import shutil
import subprocess
import sys

import common

SHIP = {"hand": "ships when I say so", "auto": "ships by itself once tested",
        "request": "goes out by my merge requests"}
SWITCH = {True: "on", False: "off"}
ARROWS = {"A": "up", "B": "down", "C": "right", "D": "left"}                # the last letter of what a terminal sends
WIN_ARROWS = {0x26: "up", 0x28: "down", 0x27: "right", 0x25: "left"}        # the code of the key
NAMED = {"\r": "enter", "\n": "enter", "\x1b": "esc", "\x08": "back", "\x7f": "back", "\x03": "quit", "\x04": "quit"}
BOLD, DIM, MARK, GOOD, BAD = "1", "2", "1;36", "32", "31"


def main(argv):
    if argv[1:]:
        common.refuse(f"unknown argument {argv[1]!r}", "kit menu", 2)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        common.refuse("kit menu needs a terminal with a keyboard", 'open one, or: kit owner set <key> <value> --words "<the owner\'s words>"', 2)
    s = {"title": common.settings()["name"], "rows": rows(common.owner, models()), "at": 0, "typed": None, "note": None}
    with screen() as key:
        while True:
            size = shutil.get_terminal_size()
            wide, high = size.columns or 80, size.lines or 24      # a terminal may not know its size
            sys.stdout.write("\x1b[H" + "".join(f"{line}\x1b[K\r\n" for line in lines(s, wide)[:high - 1]) + "\x1b[J")
            sys.stdout.flush()
            does = press(s, key())
            if does == "quit":
                return 0
            if does == "save":
                save(s, store)


def models():
    """The names `top_model` takes, the strongest first; none while there is no table."""
    table = common.read(common.HERE / "roles" / "models.json") or {}
    table = {**table.get("models", table), **common.settings()["models"]}
    ranked = {name: m["rank"] for name, m in table.items() if isinstance(m, dict) and isinstance(m.get("rank"), (int, float))}
    return sorted(ranked, key=ranked.get, reverse=True)


def rows(owner, names):
    """`choices`: the values left and right walk through; None: it is typed."""
    def row(key, label, tells, choices=None, words=None, holds=None):
        """`holds`: what counts while nobody has said anything."""
        value = owner(key)
        return {"key": key, "label": label, "tells": tells, "choices": choices, "words": words or {}, "value": holds if value is None else value, "holds": holds, "draft": None}
    return [row("builders", "Builders at once", "How many jobs are built side by side, 1 to 20", list(range(1, 21))),
            row("top_model", "Strongest model", "No session is started with a stronger one", names or None),
            row("vault", "Folder of the page", "Now.md is in its folder live; a path from the project, or a whole one"),
            row("ship", "Finished work", "By itself: it is pushed to the remote with no question to you", list(SHIP), SHIP),
            row("stop_at", "Stop at the limit", "At this much of your plan's limit no new job starts; what runs goes on to its end", list(range(50, 101, 5)), {n: f"{n} %" for n in range(50, 101)}, 95),
            row("pace", "Slow down before it", "Fewer new jobs when the limit would be reached too early", ["off", "on"], SWITCH, "off"),
            row("context", "Longest chat", "A chat over this many tokens writes down what is open and goes on in a new one", list(range(100000, 1000001, 50000)),
                {n: f"{n:,} tokens" for n in range(100000, 1000001, 50000)}, common.CONTEXT),
            row("warm", "Keep chats warm", "A waiting chat is kept in the cache, so going on with it costs little", ["on", "off"], SWITCH, "on"),
            row("notice", "Notice on the screen", "Your system tells you when something new waits on you", ["on", "off"], SWITCH, "on")]


def shown(row, value):
    return "no limit" if value is None else str(row["words"].get(value, value))


def press(s, key):
    """Changes the state by one key. "save": the draft is to be stored; "quit". Only Enter stores anything."""
    row = s["rows"][s["at"]]
    if key == "quit":
        return "quit"
    if s["typed"] is not None:
        if key == "enter":
            text, s["typed"] = s["typed"].strip().strip("\"'").strip(), None
            row["draft"] = text if text and text != row["value"] else None
            return "save" if row["draft"] else None
        if key == "esc":
            s["typed"] = None
        elif key == "back":
            s["typed"] = s["typed"][:-1]
        elif len(key) == 1 and key.isprintable():
            s["typed"] += key
        return None
    if key in ("q", "Q") or key == "esc" and row["draft"] is None:
        return "quit"
    if key == "enter":
        if row["choices"]:
            return "save" if row["draft"] is not None else None
        s["typed"], s["note"] = str(row["value"] or ""), None
    elif key in ("up", "down", "esc"):
        s["note"] = (False, f"{row['label']}: not changed") if row["draft"] is not None else None
        row["draft"] = None
        s["at"] = (s["at"] + {"up": -1, "down": 1, "esc": 0}[key]) % len(s["rows"])
    elif key in ("left", "right") and row["choices"]:
        now, all_ = row["value"] if row["draft"] is None else row["draft"], row["choices"]
        to = all_.index(now) + (1 if key == "right" else -1) if now in all_ else 0
        to = all_[min(max(to, 0), len(all_) - 1)]
        row["draft"], s["note"] = None if to == row["value"] else to, None
    return None


def save(s, put):
    """`put(key, value)` gives (None, or why it was refused; the value that holds now)."""
    row = s["rows"][s["at"]]
    why, now = put(row["key"], row["draft"])
    row["value"] = row["holds"] if now is None else now
    s["note"] = (why is None, why or f"Saved: {row['label']}, {shown(row, row['value'])}")
    row["draft"] = None


def store(key, value):
    """Asks `kit owner set`, then reads what holds: only that says whether it was saved."""
    before = common.owner(key)
    why, now = _set(key, value), common.owner(key)
    if why is None and now == before:
        why = f"not saved: kit owner set {key} {value} gave no error, but {shown({'words': {}}, now)} still holds"
    return why, now


def _set(key, value):
    # The terminal stays its input: that is how `kit owner set` sees that the owner typed it and asks for no words.
    try:
        done = subprocess.run([*common.kit_cmd(), "owner", "set", key, str(value)], cwd=common.home(), capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"not saved: {e}"
    said = [x for x in (done.stderr + done.stdout).splitlines() if x.strip()]
    return None if done.returncode == 0 else next((x for x in said if x.startswith("gate:")), said[-1] if said else f"exit {done.returncode}")


def lines(s, width):
    """The screen, line by line, none wider than `width`."""
    wide = max(len(row["label"]) for row in s["rows"]) + 3
    out = ["", paint(f"  {s['title']}: settings", BOLD, width), ""]
    for i, row in enumerate(s["rows"]):
        here, value = i == s["at"], shown(row, row["value"] if row["draft"] is None else row["draft"])
        if here and s["typed"] is not None:
            room = max(width - wide - 7, 8)
            value = f"{s['typed'][-room:]}█"                # its end, where the typing goes on
        elif here and row["choices"]:
            value = f"‹ {value} ›" + ("   Enter saves" if row["draft"] is not None else "")
        out += [paint(f"  {'›' if here else ' '} {row['label']:<{wide}}{value}", MARK if here else "", width)]
    keys = "Enter saves   Esc goes back" if s["typed"] is not None else \
        "↑↓ choose   ←→ change   Enter saves   q quits" if s["rows"][s["at"]]["choices"] else "↑↓ choose   Enter types a new one   q quits"
    out += ["", paint(f"    {s['rows'][s['at']]['tells']}", DIM, width), paint(f"    {keys}", DIM, width), ""]
    if s["note"]:
        out.append(paint(f"    {s['note'][1]}", GOOD if s["note"][0] else BAD, width * 3))      # a refusal may take three lines
    return out


def paint(text, colour, width):
    text = text if len(text) < width else text[:max(width - 2, 0)] + "…"
    return f"\x1b[{colour}m{text}\x1b[0m" if colour else text


# ---- the terminal ----

@contextlib.contextmanager
def screen():
    """A screen of its own that gives the old one back, whatever happens. Yields the function that waits for a key."""
    with (_windows if common.WIN else _posix)() as key:
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        try:
            yield key
        except KeyboardInterrupt:
            pass
        finally:
            sys.stdout.write("\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()


@contextlib.contextmanager
def _windows():
    """The console's own key events: `msvcrt.getwch` gives an arrow and the letter à the same first sign."""
    import ctypes
    from ctypes import wintypes as w

    class Event(ctypes.Structure):
        _fields_ = [("type", w.WORD), ("down", w.BOOL), ("times", w.WORD), ("code", w.WORD), ("scan", w.WORD), ("sign", w.WCHAR), ("held", w.DWORD)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetStdHandle.restype = w.HANDLE
    kernel.GetConsoleMode.argtypes, kernel.SetConsoleMode.argtypes = (w.HANDLE, w.LPDWORD), (w.HANDLE, w.DWORD)
    kernel.ReadConsoleInputW.argtypes = (w.HANDLE, ctypes.POINTER(Event), w.DWORD, w.LPDWORD)
    keys, out, before, shows = kernel.GetStdHandle(-10), kernel.GetStdHandle(-11), w.DWORD(), w.DWORD()
    if not (kernel.GetConsoleMode(keys, ctypes.byref(before)) and kernel.GetConsoleMode(out, ctypes.byref(shows))):
        common.refuse("this window is no Windows console", "run kit menu in Windows Terminal or PowerShell", 2)

    def key():
        event, n = Event(), w.DWORD()
        while True:
            if not kernel.ReadConsoleInputW(keys, ctypes.byref(event), 1, ctypes.byref(n)):
                return "quit"                               # the console is gone
            if event.type == 1 and (event.down or event.code == 0x12 and event.sign != "\0"):      # let go of Alt: a sign given by number
                return WIN_ARROWS.get(event.code) or NAMED.get(event.sign, event.sign.strip("\0"))
    try:
        kernel.SetConsoleMode(keys, before.value & ~1)      # Ctrl+C comes as a key
        kernel.SetConsoleMode(out, shows.value | 4)         # an older console shows colours only when told to
        yield key
    finally:
        kernel.SetConsoleMode(keys, before)
        kernel.SetConsoleMode(out, shows)

@contextlib.contextmanager
def _posix():
    import codecs
    import select
    import termios
    import tty
    at = sys.stdin.fileno()
    before, text = termios.tcgetattr(at), codecs.getincrementaldecoder("utf-8")("replace")

    def more():
        return select.select([at], [], [], 0.05)[0]

    def key():
        sign = ""
        while not sign:
            got = os.read(at, 1)
            if not got:                                     # the terminal is gone
                return "quit"
            sign = text.decode(got)
        if sign == "\x1b" and more():
            os.read(at, 1)                                  # [ or O
            last = ""
            while more() and not (last := os.read(at, 1).decode("latin-1")).isalpha() and last != "~":
                pass
            return ARROWS.get(last, "")
        return NAMED.get(sign, sign)
    try:
        tty.setcbreak(at)
        yield key
    finally:
        termios.tcsetattr(at, termios.TCSADRAIN, before)
