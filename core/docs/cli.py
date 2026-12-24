"""`kit docs`: broken links and tables, docs over their limit, and what each setting does. It asks no model and changes nothing."""
import argparse

import common
from docs import check, settings

HELP = """kit docs: docs that rot are named before anybody stumbles over them. It asks no model and changes nothing.

  kit docs check [<file or folder>...] [--all]   dead links and headings, broken tables, docs over their limit. NEW: this lane
                                                 brought it (exit 1). `was there`, `over`, `told` stop nothing; --all: every one
  kit docs check --staged                        the same for what is about to be committed, held against the last commit
  kit docs sizes                                 how full each limit is, and the biggest docs without one
  kit docs settings [<word>]                     each setting: what it does, what holds without it, what it is here

The last lines of a check say what it did not look at. Where it exists, docs/ARCHITECTURE.md (with docs/architecture/) needs
a row for each source file, docs/tools.md one for each script in tools/: its name in backticks. A bare name stands for one
file a row, a name with its folder for each file whose path ends so. A map that has no row for most files is one of folders:
what it lacks is counted, no fault.

Limits stand in .kit/docs.json, each word may be missing. What is over one is told, `over`, and stops nothing. A pattern is for whole paths, `*` crosses folders:
  {"limits": {"AGENTS.md": 10, "docs/*.md": 30},     KB of a doc; its own name counts before a pattern
   "start_reads": {"docs/HANDOVER.md": 60},          docs that need the line `**Start reads** (at most 60 KB): `a.md`, `b.md#3``
                                                     one of them may have 50 KB, or what `limits` says of it
   "searched": ["docs/DECISIONS.md"],                never a start read
   "lines": {"docs/*.md": 2000},                     bytes of one line
   "skip": ["docs/archive/*"], "no_line": ["gen/*"]} docs not looked at; files that need no line in the code map"""
HOW = "kit docs check, sizes or settings; kit docs --help"


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, HOW, 2)


def main(argv):
    args = Args(prog="kit docs", add_help=False, allow_abbrev=False)
    args.add_argument("what", nargs="?")
    args.add_argument("names", nargs="*")
    args.add_argument("--staged", action="store_true")
    args.add_argument("--all", action="store_true")
    args.add_argument("-h", "--help", action="store_true")
    got = args.parse_intermixed_args(argv[1:])  # `check --staged a.md`, also on 3.10
    if got.help:
        print(HELP)
        return 0
    if got.what not in ("check", "sizes", "settings"):
        common.refuse(f"kit docs {got.what or ''}: check, sizes or settings", HOW, 2)
    if got.what == "check":
        if got.staged and got.names:
            common.refuse("--staged looks at the whole of what will be committed", "leave the files away", 2)
        return check.check(got.names, got.staged, got.all)
    if got.staged or got.all or got.what == "sizes" and got.names:
        common.refuse(f"kit docs {got.what} takes no such word", HOW, 2)
    return check.sizes() if got.what == "sizes" else settings.show(" ".join(got.names))
