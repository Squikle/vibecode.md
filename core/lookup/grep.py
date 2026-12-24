"""`kit grep` and `kit tail`: a text in every file that git does not ignore, the last lines of a log.

`kit grep` builds the argv of `git grep` as a list, never a hand-quoted line: every option first, each pattern after its
own `-e`, the paths after `--`. So an option written after the pattern is no revision, and a quote in it is just a
character."""
import re
from pathlib import Path

from lookup import texts
from lookup.texts import CAP, clip

ALWAYS = ["-n", "-I", "--no-color"]
GLOB = set("*?[:")  # a pathspec, not one file


def options(top):
    top.add_argument("words", nargs="*", help="the text, then paths; with -e: only paths")
    top.add_argument("-e", dest="patterns", action="append", default=[], help="a text (more than one: any of them)")
    top.add_argument("-E", dest="regex", action="store_true", help="an extended regex, not a fixed string")
    for flag in ("-i", "-w"):
        top.add_argument(flag, action="store_true")
    top.add_argument("-n", action="store_true", help="always on: line numbers")
    only = top.add_mutually_exclusive_group()
    only.add_argument("-l", action="store_true", help="file names only")
    only.add_argument("-c", action="store_true", help="hits per file")
    for flag in ("-A", "-B", "-C"):
        top.add_argument(flag, type=int, metavar="N")
    top.add_argument("--repo")
    top.add_argument("--all", action="store_true")


def parse(parser, argv):
    """The words after the first `--` are words, cut off here: 3.10's `parse_intermixed_args` reads `-i` there as -i."""
    cut = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_intermixed_args(argv[:cut])
    args.words += argv[cut + 1:]
    return args


def split(args):
    """`(patterns, paths)`: the first word is the pattern unless `-e` gave them."""
    return (args.patterns, args.words) if args.patterns else (args.words[:1], args.words[1:])


def flags_of(args):
    flags = ["-E" if args.regex else "-F"] + [f"-{f}" for f in "iwlc" if getattr(args, f)]
    flags += [x for f in "ABC" if getattr(args, f) is not None for x in (f"-{f}", str(getattr(args, f)))]
    return ALWAYS + flags + [x for p in split(args)[0] for x in ("-e", p)]


def main(args):
    patterns, paths = split(args)
    if not patterns:
        texts.bad("kit grep needs a text", "kit grep <text> [<path>...], or -e <text> for each of several")
    where = Path(args.repo or Path.cwd())
    for rel in paths:
        if not GLOB & set(rel) and not (where / rel).exists():
            texts.no_path(where / rel)
        texts.must_be_searched(where, rel)
    done = texts.git_grep(where, flags_of(args), paths)
    if done.returncode not in (0, 1):
        texts.bad(f"git grep: {texts.said(done)}", "without -E the text is taken as it is")
    rows = [clip(r) for r in texts.split(done.stdout) if r] if done.stdout else []
    print("\n".join([*(texts.capped(rows, args.all) or ["no hits"]), *texts.grumble(done),
                     *([] if paths else texts.here_only(where))]))
    return 0 if rows else 1


def tail(args):
    path = texts.a_file(args.file)
    if args.n is not None and args.n < 1:
        texts.bad(f"-n must be 1 or more, not {args.n}", f"-n {CAP}")
    try:
        match = re.compile(args.grep) if args.grep is not None else None
    except re.error as error:
        texts.bad(f"bad --grep {args.grep!r}: {error}", "a regex; a bracket as a plain character takes a backslash")
    lines = texts.read_lines(path)
    if not lines:
        print(f"{path}: empty")
        return 0
    numbered = [(k, line) for k, line in enumerate(lines, 1) if match is None or match.search(line)]
    if not numbered:
        print(f"{path}: none of {len(lines)} lines matches /{args.grep}/")
        return 1
    shown = numbered if args.all else numbered[-(args.n or CAP):]
    if match is None:
        head = f"{path}: lines {shown[0][0]}-{shown[-1][0]} of {len(lines)}"
    elif len(shown) < len(numbered):
        head = (f"{path}: the last {len(shown)} of {len(numbered)} lines matching /{args.grep}/ "
                f"({len(numbered) - len(shown)} earlier: -n {len(numbered)})")
    else:
        head = f"{path}: {len(numbered)} lines matching /{args.grep}/"
    print("\n".join([head] + [f"{k}: {clip(line)}" for k, line in shown]))
    return 0
