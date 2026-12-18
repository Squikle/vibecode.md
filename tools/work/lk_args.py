"""The argv `lk grep` builds for `git grep`: a list, never a hand-quoted line.

`lk grep <pattern> [paths...] [-e <pattern>]... [-E] [-i] [-w] [-l|-c] [-A|-B|-C n] [--repo <tree>] [--all]`: `git grep -n`
with every option first, each pattern after its own `-e` and the paths after `--`, so an option written after the
pattern is no revision (`fatal: unable to resolve revision`) and a quote in it is just a character. A fixed string;
`-E`: an extended regex. With `-e`, every word is a path; a pattern that starts with `-` goes after `--`, the options
before it. Rows cut at `lk.CAP` (`--all`: every row), a long one at `lk.WIDTH`. No hit exits 1; a missing or
untracked path exits 2 (`git grep` skips an untracked file, so a no-hit there would be false).

`lk test` runs from `<tree>/<--in>`, so a path given from the tree (`<in>/tests/x.py`), from that folder, or bare (the
one tracked test file of that name) is mapped to its path from there (`test_paths`); `x.py:case` is `x.py::case`.
`ran: <paths>` is its first line; a path that is nowhere exits 2 with the nearest test files (`lost`).
"""
import argparse
import re
from pathlib import Path

GREP = ["grep", "-n", "-I", "--no-color"]
GLOB = set("*?[:")  # a pathspec, not a file to check
VALUED = {"-k", "-m", "-p", "-o", "-W", "-c", "-n", "-s", "-t", "--basetemp", "--rootdir", "--confcutdir"}
OWN = {"--repo": "repo", "--in": "inside", "--python": "python"}  # `lk test`'s own options with a value
CASE = re.compile(r"^(.+?\.py):(\w.*)$")  # `x.py:case`: `::` with one colon


def grep_parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="lk grep", description="git grep, its argv built as a list (lk_args.py)")
    top.add_argument("words", nargs="*", help="the pattern, then paths; with -e: only paths")
    top.add_argument("-e", dest="patterns", action="append", default=[], help="a pattern (more than one: any of them)")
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
    return top


def grep_args(argv: list[str]) -> argparse.Namespace:
    """The words after the first `--` are words, cut off here: 3.10's `parse_intermixed_args` reads `-i` there as -i."""
    cut = argv.index("--") if "--" in argv else len(argv)
    args = grep_parser().parse_intermixed_args(argv[:cut])
    args.words += argv[cut + 1:]
    return args


def split(args) -> tuple[list[str], list[str]]:
    """`(patterns, paths)`: the first word is the pattern unless `-e` gave them."""
    return (args.patterns, args.words) if args.patterns else (args.words[:1], args.words[1:])


def grep_argv(args) -> list[str]:
    patterns, paths = split(args)
    flags = ["-E" if args.regex else "-F"] + [f"-{f}" for f in "iwlc" if getattr(args, f)]
    flags += [x for f in "ABC" if getattr(args, f) is not None for x in (f"-{f}", str(getattr(args, f)))]
    return GREP + flags + [x for p in patterns for x in ("-e", p)] + ["--", *paths]


def grep(argv: list[str], kit) -> int:
    """`lk grep`; `kit` is `lk` itself (its `git`, `clip`, `capped`, `Bad`, `no_path`, `said`)."""
    args = grep_args(argv)
    patterns, paths = split(args)
    if not patterns:
        raise kit.Bad("lk grep needs a pattern (or -e <pattern>)")
    where = Path(args.repo or Path.cwd())
    for rel in (p for p in paths if not GLOB & set(p)):
        if not (where / rel).exists():
            raise kit.Bad(kit.no_path(where / rel))
        if kit.git(where, "ls-files", "--error-unmatch", "--", rel).returncode:
            raise kit.Bad(f"not tracked: {rel}; a log: lk tail <file> --grep <re>")
    done = kit.git(where, *grep_argv(args))
    if done.returncode not in (0, 1):
        raise kit.Bad(f"git grep: {kit.said(done)}")
    rows = [kit.clip(r) for r in done.stdout.decode("utf-8", errors="replace").splitlines()]
    print("\n".join(kit.capped(rows, args.all) or ["no hits"]))
    return 0 if rows else 1


def path_at(args: list[str]) -> list[int]:
    """The places of the path args: not an option, not an option's value (`-k test_x.py` stays)."""
    return [k for k, arg in enumerate(args) if not arg.startswith("-") and (k == 0 or args[k - 1] not in VALUED)]


def test_path(arg: str, run: Path, prefix: str, tracked: list[str]) -> str:
    """`arg` as a path from `run` (the tree's `prefix` folder): `<prefix>/x`, `./x` and `x` give `x`; a bare name the
    one tracked file that ends in it; `x.py:case` gives `x.py::case`. One that is nowhere stays as given."""
    file, sep, case = arg.partition("::")
    if not sep and (one := CASE.match(arg)):
        file, sep, case = one[1], "::", one[2]
    if Path(file).is_absolute():
        return file + sep + case
    rel = file.replace("\\", "/").removeprefix("./")
    rel = rel[len(prefix) + 1:] if prefix and rel.startswith(prefix + "/") else rel
    named = [t for t in tracked if t.endswith("/" + rel)]
    found = rel if (run / rel).exists() else named[0] if len(named) == 1 else None
    return found + sep + case if found else arg


def test_paths(args: list[str], run: Path, prefix: str, tracked: list[str]) -> list[str]:
    at = set(path_at(args))
    return [test_path(arg, run, prefix, tracked) if k in at else arg for k, arg in enumerate(args)]


def lost(args: list[str], run: Path, nearest, tracked: list[str]) -> str | None:
    """`no such test path: <arg>; nearest: ...` for the first path arg that is not there."""
    for arg in (args[k] for k in path_at(args)):
        if not (run / arg.partition("::")[0]).exists():  # an absolute path joins as itself
            near = nearest(arg.partition("::")[0], tracked)
            return f"no such test path: {arg}" + (f"; nearest: {', '.join(near)}" if near else "")
    return None


def ran(args: list[str]) -> str:
    """`lk test`'s first line: the paths the runner got, as they are from its folder."""
    return "ran: " + (" ".join(args[k] for k in path_at(args)) or "(no path: the runner's own discovery)")


def test_split(argv: list[str]) -> tuple[dict[str, str | None], set[str], list[str]]:
    """`lk test`'s own options out of the runner's args: `(options, flags, rest)`."""
    options, flags, rest = dict.fromkeys(OWN.values()), set(), []
    items = iter(argv)
    for arg in items:
        if arg in OWN:
            options[OWN[arg]] = next(items, None)
        elif arg in ("--all", "--why", "--pytest"):
            flags.add(arg)
        else:
            rest.append(arg)
    return options, flags, rest
