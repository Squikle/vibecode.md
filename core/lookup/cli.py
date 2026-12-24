"""`kit map`, `who`, `grep`, `tail`, `section`, `test`: one call for each question an agent asks of the code, a doc, a log or
the tests, each answer cut to size. What is left out is said."""
import argparse

import common
from lookup import grep, outline, reds, runs, section, who

HOW = {
    "map": "kit map <file or folder> [--all], or kit map --find <name>...",
    "who": "kit who <name or regex> [--in <path>...] [-C <lines>] [-i] [--count | --flat] [--all]",
    "grep": "kit grep <text> [<path>...] [-e <text>]... [-E] [-i] [-w] [-l | -c] [-A <n>] [-B <n>] [-C <n>] [--all]",
    "tail": "kit tail <file> [-n <lines>] [--grep <regex>] [--all]",
    "section": "kit section <file or short name> [<heading, its number or `rule <n>`>] [--section <doc>#<heading>]... "
               "[--toc <doc>]... [--rev <commit>]",
    "test": "kit test [<test files, folders, file.py::case, changed files>] [--in <folder>] [--python <exe>] [--pytest] "
            "[--why] [--all] [<the runner's own args>], or kit test --log <JUnit .xml or log>... [--why] [--known <json>] "
            "[--part <name>] [--machine <name>] [--renderer <name>] [--all]",
}
MORE = {
    "map": "What a file holds, with line numbers: read it before a long file. A folder: a line for each source file,\n"
           "its tests left out. --find looks from the folder you are in, tests too. Python: every function and class. TypeScript\n"
           "and JavaScript: what stands at the start of a line, and the methods of a class; not what is inside a function.\n"
           "Never looked in: " + ", ".join(sorted(outline.SKIPPED)) + ". Exit 1: nothing found.",
    "who": "Where a name is declared, then every use of it, each under the function it stands in. Exit 1: no hit.",
    "grep": "A plain text (-E: a regex) in every text file that git does not ignore, with line numbers. Exit 1: no hit.",
    "tail": "The last lines of a file, or the last that match, each with its number. Exit 1: no line matches.",
    "section": "One section of a doc; without a heading its headings, with line and size. --section and --toc: more in one call.\n"
               "Exit 1: no such section, or several of that name.",
    "test": "Python tests (unittest; pytest with --pytest), each red with its reason; --why: the first one's lines.\n"
            "Exit 0 only when each run came to its end, each path has a test, one at least ran, and all that ran passed.\n"
            "--log reads a saved result: JUnit .xml, Playwright's list and line, pytest, unittest, vitest, node.\n"
            "A run that broke off can leave no trace in a log; kit test itself sees it.",
}


class Args(argparse.ArgumentParser):
    def __init__(self, command):
        super().__init__(prog=f"kit {command}", add_help=False, allow_abbrev=False)
        self.command = command

    def error(self, message):
        common.refuse(message, HOW[self.command], 2)


def _map(args):
    args.add_argument("path", nargs="?")
    args.add_argument("--find", nargs="+")
    args.add_argument("--all", action="store_true")


def _who(args):
    args.add_argument("name")
    args.add_argument("--in", dest="paths", nargs="+")
    args.add_argument("-C", type=int, default=2)
    args.add_argument("-i", action="store_true")
    mode = args.add_mutually_exclusive_group()
    mode.add_argument("--count", action="store_true")
    mode.add_argument("--flat", action="store_true")
    args.add_argument("--repo")
    args.add_argument("--all", action="store_true")


def _tail(args):
    args.add_argument("file")
    args.add_argument("-n", type=int)
    args.add_argument("--grep")
    args.add_argument("--all", action="store_true")


def _section(args):
    args.add_argument("file", nargs="?")
    args.add_argument("heading", nargs="?")
    args.add_argument("--section", action="append", default=[])
    args.add_argument("--toc", action="append", default=[])
    args.add_argument("--rev")
    args.add_argument("--repo")


def _log(args):
    args.add_argument("--log", nargs="+")
    for name in ("--known", "--part", "--machine"):
        args.add_argument(name)
    args.add_argument("--renderer", default="any")
    args.add_argument("--why", action="store_true")
    args.add_argument("--all", action="store_true")


PLAIN = {"map": (_map, outline.main), "who": (_who, who.main), "tail": (_tail, grep.tail), "section": (_section, section.main)}


def main(argv):
    command, rest = argv[0], argv[1:]
    if rest[:1] in (["-h"], ["--help"]):
        print(f"{HOW[command]}\n\n{MORE[command]}")
        return 0
    args = Args(command)
    if command == "grep":
        grep.options(args)
        return grep.main(grep.parse(args, rest))
    if command == "test" and not any(x == "--log" or x.startswith("--log=") for x in rest):
        return runs.main(rest)  # what it does not know is the runner's
    options, call = (_log, reds.main) if command == "test" else PLAIN[command]
    options(args)
    return call(args.parse_args(rest))
