"""`kit habits`: waste is named before anybody complains. It counts and asks no model."""
import argparse
import time

import common

HELP = """kit habits: what the agents waste, and what they do again and again. It asks no model and changes no rule: what to do about
a line is for the coordinator to propose and for the owner to say.

  kit habits [--since 7d] [--all]      at most ten lines: who, how often, one example, what to do. A line comes once, and again
                                       only when it happens twice as often. --all: every line, those told before too
  kit habits routines [--top 10]       done by hand three times or more, the dearest first
  kit habits refusals                  rules that refuse, and how often the same was passed within 15 minutes: a wrong rule
  kit habits doubt [--top 10]          code that two builders or more doubted, as a job for the architect
  kit habits reads [--role <role>]     what a job of each role reads, by kind and size
  kit habits chat <id> [--finds]       where the tokens of one chat went; --finds: only the ways to make it cheaper, or `none`

Each takes --since: 3d, 12h, 90m (before now), 2026-12-01 or 2026-12-01T10:30."""
WORDS = ("routines", "refusals", "doubt", "reads", "chat")


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, "kit habits --help", 2)


def _count(text):
    if not text.isdigit() or not 0 < int(text) < 1000:
        raise argparse.ArgumentTypeError("a number from 1 to 999")
    return int(text)


def main(argv, now=None):
    args = Args(prog="kit habits", add_help=False, allow_abbrev=False)
    args.add_argument("word", nargs="?", choices=WORDS)
    args.add_argument("id", nargs="?")
    args.add_argument("--since", default="7d")
    args.add_argument("--top", type=_count, default=10)
    args.add_argument("--role")
    args.add_argument("--all", action="store_true")
    args.add_argument("--finds", action="store_true")
    args.add_argument("-h", "--help", action="store_true")
    got, now = args.parse_args(argv[1:]), now or time.time()
    if got.help:
        print(HELP)
        return 0
    for bad, why in (((got.word == "chat") != bool(got.id), "an id goes with `chat`, and `chat` with an id"), (got.role and got.word != "reads", "--role goes with `reads`"),
                     (got.all and got.word, "--all goes with `kit habits` alone"), (got.finds and got.word != "chat", "--finds goes with `chat`")):
        if bad:
            common.refuse(why, "kit habits --help", 2)
    from tally.read import moment
    since = moment(got.since, now)
    if got.word == "routines":
        from habits import again
        return again.routines((now * 1000 - since) / 86_400_000, now, got.top)
    if got.word == "refusals":
        return _refusals(since)
    if got.word == "doubt":
        from habits import doubt
        return doubt.doubt(since, got.top)
    if got.word in ("reads", "chat"):
        from habits import chat
        return chat.chat(got.id, got.finds) if got.word == "chat" else chat.reads(since, got.role, got.top)
    from habits import look
    return look.look(since, now, got.all)


def _refusals(since):
    from habits.refusals import SOON, rules
    from tally.read import table, when
    some, first, bad = rules(since)
    if some:
        print(table(("Rule", "Refused", f"Passed within {SOON} min", "Chats", "Roles", ""), [
            (x["rule"], x["times"], x["soon"], len(x["chats"]), ", ".join(sorted(x["roles"])), "WRONG? a fault of the kit" if x["over"] else "") for x in some]))
        print(f"The log begins on {when(first)}." if first > since else "")
    else:
        print("none: no guard refused anything in this time")
    if bad:
        print(f"{bad} lines of .work/kit/refused.jsonl cannot be read")
    return 0
