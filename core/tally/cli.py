"""`kit tally`: what the agents cost, how long jobs take, who is at work. It counts and asks no model."""
import argparse
import re
import time
from datetime import datetime

import common

HELP = """kit tally: what the agents cost, how long jobs take, who is at work. It asks no model and changes nothing.

  kit tally cost [--since 7d] [--until <time>] [--role <role>] [--model [<name>]]   by role; one role's chats; by model
                 [--weeks | --session <id> [--tree]] [--top 20]   by week; one chat by job
  kit tally days [4]                   the last days side by side: money, merges, hours at work, tools, gates, reviews
  kit tally eta <id>...                how long a job here takes, by the last merges, whatever its size; under ten: no estimate
  kit tally now                        who is at work: role, topic, context, money, read from the cache
  kit tally since [<time>] [<chat>...] tokens of each chat since then; without a time: since the running limit began
  kit tally value [--back <weeks>]     is a role worth what it costs: keep, trim, may go or unknown. It only advises

A time: 3d, 12h, 90m (before now), 2026-12-01 or 2026-12-01T10:30. Money is at list prices, each request by its own size.
`>= $5.00, 3 missing` or `unknown, 3 missing`: so many requests have no price or no token count. They are never taken as free."""
WORDS = ("cost", "days", "eta", "now", "since", "value")
TIME = re.compile(r"\d+(\.\d+)?[mhd]|\d{4}-\d\d-\d\d([T ]\d\d:\d\d)?")


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, "kit tally --help", 2)


def main(argv, now=None):
    now, got = now or time.time(), _args(argv[1:])
    if got.help or not got.word:
        print(HELP)
        return 0
    if got.word == "cost":
        from tally import cost
        return cost.cost(got, now)
    if got.word == "since":
        from tally import cost
        got.moment = got.chats.pop(0) if got.chats and TIME.fullmatch(got.chats[0]) else None
        return cost.since(got, now)
    if got.word == "days":
        from tally import days
        return days.days(now, got.count)
    if got.word == "value":
        from tally import value
        return value.value(now, got.back)
    if got.word == "eta":
        from tally import eta
        print("\n".join(eta.say(list(dict.fromkeys(got.ids)))))
        return 0
    return _now(now)


def _args(argv):
    args = Args(prog="kit tally", add_help=False, allow_abbrev=False)
    args.add_argument("-h", "--help", action="store_true")
    word = args.add_subparsers(dest="word", parser_class=Args)
    sub = {name: word.add_parser(name, add_help=False, allow_abbrev=False) for name in WORDS}
    for one in sub.values():
        one.add_argument("-h", "--help", action="store_true")
    cost = sub["cost"]
    cost.add_argument("--since", default="7d")
    cost.add_argument("--until")
    cost.add_argument("--role")
    cost.add_argument("--model", nargs="?", const="")
    way = cost.add_mutually_exclusive_group()
    way.add_argument("--weeks", action="store_true")
    way.add_argument("--session")
    cost.add_argument("--tree", action="store_true")
    cost.add_argument("--top", type=_count, default=20)
    sub["days"].add_argument("count", nargs="?", type=_count, default=4)
    sub["eta"].add_argument("ids", nargs="+")
    sub["since"].add_argument("chats", nargs="*")
    sub["since"].add_argument("--top", type=_count, default=20)
    sub["value"].add_argument("--back", type=int, choices=range(0, 60), default=0, metavar="WEEKS")
    got = args.parse_args(argv)
    if got.word == "cost" and not got.help and (why := next((why for bad, why in (
            (got.tree and not got.session, "--tree goes with --session"),
            (got.session and (got.role or got.model is not None), "--session is one chat: no --role, no --model"),
            (got.weeks and (got.role or got.model == ""), "--weeks takes --model <name>, no --role"),
            (got.role and got.model == "", "--model without a name lists the models of all roles")) if bad), None)):
        common.refuse(why, "kit tally --help", 2)
    return got


def _count(text):
    if not text.isdigit() or not 0 < int(text) < 1000:
        raise argparse.ArgumentTypeError("a number from 1 to 999")
    return int(text)


def _now(now):
    from tally.live import live
    from tally.read import short, table
    from tally.read import database
    rows, blind, trust = [], set(), set()
    with database():  # no record at all is a refusal, not "nobody"
        pass
    for x in live(wait=20) or []:
        blind.update(x["unpriced"])
        trust.update(x["trust"])
        silent = "" if x["sure"] else f"silent for {_long(now, x['seen'])}, " + (
            f"the coding tool was asked {_long(now, x['asked'])} ago" if x["asked"] else "the coding tool does not answer") + ": may have ended"
        rows.append((x["role"] or "none", x["topic"], _long(now, x["since"]), f"{short(x['context'])} of {short(x['limit'])}", x["money"],
                     short(x["cached"]), silent))
    print(table(("Role", "Topic", "At it for", "Context", "$ so far", "Read from cache", ""), rows) if rows else "nobody is at work")
    for model in sorted(blind):
        print(f"NO PRICE: {model}")
    if trust:
        print(f"PRICE ON TRUST: {', '.join(sorted(trust))}")
    return 0


def _long(now, iso):
    s = max(now - datetime.fromisoformat(iso).timestamp(), 0)
    return f"{s / 60:.0f} min" if s < 5400 else f"{s / 3600:.1f} h"
