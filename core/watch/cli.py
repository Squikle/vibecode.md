"""`kit watch`: arguments and answers."""
import argparse
import sys

import common
from tick import run
from watch import look, noted

KINDS = {"later": "it was set aside", "programs": "a program", "quiet": "it was quiet"}


def _parser():
    ap = argparse.ArgumentParser(prog="kit watch", allow_abbrev=False,
                                 description="What stands still, and what comes back on its day. With nothing behind it: all of that.")
    sub = ap.add_subparsers(dest="verb")

    def verb(name, says):
        return sub.add_parser(name, help=says, description=says, allow_abbrev=False)
    p = verb("add", "Watch a program of the owner's. It stopped when its file stands still.")
    p.add_argument("name")
    p.add_argument("--file", required=True, help="a file that it writes at each round")
    p.add_argument("--every", required=True, type=int, metavar="MIN", help="how often it does, in minutes")
    p.add_argument("--how", default="", help="how to start it again; it stands in the message")
    p = verb("later", "Set something aside. It comes back that day.")
    p.add_argument("what")
    p.add_argument("--until", required=True, metavar="DATE", help="YYYY-MM-DD, also with HH:MM; or friday, +2h, +3d")
    p = verb("quiet", "Say nothing of one finding for a while.")
    p.add_argument("key")
    p.add_argument("--until", required=True, metavar="DATE", help="as for later")
    p.add_argument("--why", required=True)
    p = verb("done", "Take something set aside, a program or a quiet off the list.")
    p.add_argument("key")
    return ap


def main(argv):
    a = _parser().parse_args(argv[1:])
    if a.verb == "add":
        one = noted.add(a.name, a.file, a.every, a.how)
        print(f"WATCHED {a.name}: it is said once {one['file']} stands still for {noted.limit(a.every)} min")
    elif a.verb == "later":
        one = noted.later(a.what, a.until)
        print(f"LATER {one['key']} until {_day(one['until'])}, {noted.weekday(one['until'])}")
    elif a.verb == "quiet":
        said = noted.read()
        known = {x["key"] for x in (*look.shown()[0], *said["later"])} | {f"program-{x['name']}" for x in said["programs"]} | run.problems()
        until = noted.quiet(a.key, a.until, a.why, known)["until"]
        print(f"QUIET {a.key} until {_day(until)}, {noted.weekday(until)}")
    elif a.verb == "done":
        if not (kind := noted.done(a.key)):
            common.refuse(f"nobody put {a.key!r} on the list", "`kit watch` shows it; what the watch found by itself goes once its cause is gone")
        print(f"DONE {a.key}: {KINDS[kind]}")
    else:
        _show()
    if a.verb in ("add", "later") and run.mode("watch") != "live":
        print("Nobody looks: the rule is off, tell the owner", file=sys.stderr)
    return 0


def _show():
    (found, age), said = look.shown(), noted.read()
    if age is None or not -1 <= age <= 15:
        when = "never yet" if age is None else f"{age} min ago" if age > 0 else "by a clock that was ahead"
        print(f"Nobody looks, the last time was {when}" + (". Run: kit tick once" if run.mode("watch") == "live" else ": the rule is off, tell the owner"), file=sys.stderr)
    for x in found:
        print(f"[{x['key']}] {x['what']}" + (f" (quiet until {_day(x['quiet_until'])}: {x['why']})" if x["quiet_until"] else ""))
    if not found:
        print("WATCH nothing stands still")
    names = {x["key"] for x in found}
    for x in said["programs"]:
        if f"program-{x['name']}" not in names:
            print(f"  runs: {x['name']}, every {x['every']} min, {x['file']}")
    for x in said["later"]:
        if x["key"] not in names:
            print(f"  later: [{x['key']}] {_day(x['until'])} {x['what']}")


def _day(iso):
    return iso.removesuffix("T00:00").replace("T", " ")
