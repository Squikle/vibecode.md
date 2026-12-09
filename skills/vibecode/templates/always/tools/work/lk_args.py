"""The argv `lk grep` builds for `git grep`: a list, never a hand-quoted line.

`lk grep <pattern> [paths...] [-e <pattern>]... [-E] [-i] [-w] [-l|-c] [-A|-B|-C n] [--repo <tree>] [--all]`: `git grep -n`
with every option first, each pattern after its own `-e` and the paths after `--`, so an option written after the
pattern is no revision (`fatal: unable to resolve revision`) and a quote in it is just a character. A fixed string;
`-E`: an extended regex. With `-e`, every word is a path; a pattern that starts with `-` goes after `--`, the options
before it. Rows cut at `lk.CAP` (`--all`: every row), a long one at `lk.WIDTH`. No hit exits 1; a missing or
untracked path exits 2 (`git grep` skips an untracked file, so a no-hit there would be false).
"""
import argparse
from pathlib import Path

GREP = ["grep", "-n", "-I", "--no-color"]
GLOB = set("*?[:")  # a pathspec, not a file to check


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
    args = grep_parser().parse_intermixed_args(argv)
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
