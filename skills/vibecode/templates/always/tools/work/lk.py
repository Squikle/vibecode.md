#!/usr/bin/env python3
"""The lanes' kit: one call for each question a session asks of the code, a log or a branch's diff, each answer cut to
size. Run it from the worktree: `python3 -I tools/work/lk.py <command>`.

`lk look <pattern|symbol> [--in <path>...] [-C N] [-i] [--count|--flat]`: the `git grep -E` hits grouped by file, each
window of N lines (2) under its declaration (`tools/work/map.py`'s outline), two that touch merged. A bare name is
a symbol: its declarations first (`map.py --find`), then its uses as a whole word. A pattern that starts with `-` goes
after `--`. A cut answer starts with the hits per file (10 files); `--count`: only those; `--flat`: `file:line: text`
rows, cut at 30 lines. Every cut answer stays under 4 KB.
`lk tail <file> [-n N] [--grep re]`: the last N lines (or the last N that match), each with its number.
`lk samediff <tested> <new> [--paths <path>...]`: `SAME <bytes> <hash>` (exit 0) when `git diff main <new>` is byte for
byte `git diff $(git merge-base main <tested>) <tested>`, else `DIFFERENT ...` with the first file (exit 1): whether a
branch that merged `main` after its test still holds the diff that was tested.
`lk grep <pattern> [paths...] [-A n] [-E] [-e <pattern>]...`: `git grep -n`, its argv a list, options first (`lk_args.py`).
`lk why <pytest output> [--why]`: one row per red of a saved pytest run, `FAILED|ERROR <id> - <reason>`; `--why`: the first
red's `E` and `file:line` lines (`lk_why.py`).

Each caps its output at CAP lines (`--all`: every line) and says what it left out (`+K more`); a long line ends in `…`.
It prints to stdout and writes nothing. Bad input exits 2 with one line on stderr (a missing path with the nearest that
exist); `look`, `grep`, `tail --grep` and `why` with no hit exit 1. Stdlib only.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import difflib
import hashlib
import importlib.util
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import lk_args, lk_why  # noqa: E401,E402

CAP = 40  # lines of any answer without --all
WIDTH = 200  # characters of a line before its `…`
CONTEXT = 2  # lines around a hit
NEAREST = 5  # paths offered for a missing one
CLOSE = 0.5  # difflib's cutoff for those
DEFINED = 5  # a symbol's declarations shown
HASH_CHARS = 12
INDENT = 7  # the width of a line number in `look`
FLAT = 30  # lines of `look --flat` and `look --count`
HEAD_FILES = 10  # files in the counts head of a cut `look`
ERROR_CHARS = 120  # a red's reason in `why`
BUDGET = 4000  # bytes of a cut `look` answer: 30 lines at WIDTH would be 6 KB
GIT_S = 120
MAIN = "main"

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SYMBOL = re.compile(r"^[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?$")


class Bad(Exception):
    """Bad input: one line on stderr, exit 2."""


# --- shared


def clip(text: str, width: int = WIDTH) -> str:
    return text if len(text) <= width else text[:width - 1] + "…"


def capped(rows: list[str], every: bool) -> list[str]:
    if every or len(rows) <= CAP:
        return rows
    return rows[:CAP - 1] + [f"+{len(rows) - CAP + 1} more lines (--all)"]


def read_lines(path: Path) -> list[str]:
    """The file's lines as UTF-8 (a bad byte replaced), colour codes gone, no trailing empty line from the last break."""
    lines = ANSI.sub("", path.read_bytes().decode("utf-8", errors="replace")).split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.rstrip("\r") for line in lines]


def nearest(path: str, candidates: list[str]) -> list[str]:
    """The candidates closest to a missing `path`: those of its very name first, then the closest by difflib."""
    path = path.replace("\\", "/")
    name = path.rsplit("/", 1)[-1]
    same = sorted((c for c in candidates if c.rsplit("/", 1)[-1] == name),
                  key=lambda c: -difflib.SequenceMatcher(None, c, path).ratio())
    close = difflib.get_close_matches(path, candidates, NEAREST, CLOSE)
    return list(dict.fromkeys(same + close))[:NEAREST]


def no_path(path: Path) -> str:
    """`no such path: <path>; nearest: ...`, from the entries of its nearest folder that is there."""
    here = path.absolute()
    while not here.exists() and here.parent != here:
        here = here.parent
    try:
        step = path.absolute().relative_to(here).parts[0]
        near = nearest(step, [p.name for p in here.iterdir()])
    except (ValueError, IndexError, OSError):
        near = []
    return f"no such path: {path}" + (f"; nearest: {', '.join(str(here / n) for n in near)}" if near else "")


def a_file(name: str) -> Path:
    path = Path(name)
    if not path.is_file():
        raise Bad(no_path(path))
    return path


def git(repo, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=GIT_S)


def said(done: subprocess.CompletedProcess) -> str:
    text = (done.stderr or b"").decode("utf-8", errors="replace").strip() or "no message"
    return text.splitlines()[0]


def git_out(repo, *args: str) -> str:
    done = git(repo, *args)
    if done.returncode:
        raise Bad(f"git {args[0]}: {said(done)}")
    return done.stdout.decode("utf-8", errors="replace").strip()


def top_of(repo: str | None) -> Path:
    done = git(repo or Path.cwd(), "rev-parse", "--show-toplevel")
    if done.returncode:
        raise Bad(f"not a git tree: {repo or Path.cwd()}")
    return Path(done.stdout.decode().strip())


def sha_of(repo: Path, ref: str) -> str | None:
    done = git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    return done.stdout.decode().strip() if not done.returncode else None


def mapper():
    """`tools/work/map.py`, loaded by path (its name would shadow the builtin)."""
    if "lane_map" not in sys.modules:
        spec = importlib.util.spec_from_file_location("lane_map", HERE / "map.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules["lane_map"] = module
    return sys.modules["lane_map"]


# --- tail


def tail(args) -> int:
    path = a_file(args.file)
    if args.n is not None and args.n < 1:
        raise Bad(f"-n must be 1 or more, not {args.n}")
    try:
        match = re.compile(args.grep) if args.grep is not None else None
    except re.error as error:
        raise Bad(f"bad --grep {args.grep!r}: {error}") from error
    lines = read_lines(path)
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


# --- why


def why(args) -> int:
    path = a_file(args.file)
    rows = lk_why.red_rows(read_lines(path), args.all, args.why, clip, ERROR_CHARS)
    print("\n".join(rows) if rows else f"{path}: no FAILED or ERROR line")
    return 0 if rows else 1


# --- look


def tracked(repo: Path) -> list[str]:
    files = git_out(repo, "ls-files").splitlines()
    folders = {str(Path(f).parent.as_posix()) for f in files} - {"."}
    return files + sorted(folders)


def label_at(decls: list, hit: int, low: int) -> tuple[str, int] | None:
    """The declaration a window (from line `low`) sits under: the last one at or before its first hit, `Class.method`
    for a method, the class itself when the window shows the class's own line."""
    got, owner = None, ("", 0)
    for at, depth, what, _ in sorted(decls, key=lambda d: d[0]):
        if at > hit:
            break
        if depth == 0:
            owner = got = (what, at)
        else:
            got = owner if owner[1] >= low else (f"{owner[0].split()[-1]}.{what}", at)
    return got


def spans(hits: list[int], context: int, count: int) -> list[list[int]]:
    found: list[list[int]] = []
    for hit in sorted(hits):
        low, high = max(1, hit - context), min(count, hit + context)
        if found and low <= found[-1][1] + 1:
            found[-1][1] = max(found[-1][1], high)
        else:
            found.append([low, high])
    return found


def file_rows(repo: Path, rel: str, hits: set[int], context: int) -> list[tuple[str, int, str]]:
    """`(row, hits on it, file)`: the file's head, then each window under its declaration, dedented as one."""
    path = repo / rel
    lines = read_lines(path)
    decls = []
    if path.suffix in mapper().SOURCES:
        try:
            decls = mapper().outline(path)[1]
        except (SyntaxError, ValueError, UnicodeDecodeError):
            decls = []
    rows, last = [(f"== {rel} ({len(hits)} hits)", 0, rel)], None
    for low, high in spans(list(hits), context, len(lines)):
        label = label_at(decls, min(h for h in hits if low <= h <= high), low)
        if label and label != last:
            rows.append((f"  -- {label[0]} (:{label[1]})", 0, rel))
        last = label or last
        part = lines[low - 1:high]
        indent = min((len(t) - len(t.lstrip()) for t in part if t.strip()), default=0)
        for k, text in enumerate(part, low):
            mark = ">" if k in hits else " "
            rows.append((clip(f"{k:>{INDENT}}{mark} {text[indent:] if text.strip() else ''}"), int(k in hits), rel))
    return rows


def look(args) -> int:
    repo = top_of(args.repo)
    if args.C < 0:
        raise Bad(f"-C must be 0 or more, not {args.C}")
    paths = [p.replace("\\", "/").rstrip("/") for p in args.paths or []]
    for rel in paths:
        if not (repo / rel).exists():
            near = nearest(rel, tracked(repo))
            raise Bad(f"no such path: {rel}" + (f"; nearest: {', '.join(near)}" if near else ""))
        if git(repo, "ls-files", "--error-unmatch", "--", rel).returncode:  # `git grep` skips it: no false `no hits`
            raise Bad(f"not tracked: {rel}; a log: lk tail <file> --grep <re>")
    rows: list[tuple[str, int, str]] = []
    symbol = bool(SYMBOL.match(args.pattern))
    if symbol:
        found, missed = mapper().find([args.pattern], repo)
        found = [] if missed else [r for r in found if not paths or any(r == p or r.startswith(p + "/") or
                                                                         r.startswith(p + ":") for p in paths)]
        rows += [(f"defined {r}", 0, "") for r in found[:DEFINED]]
        if len(found) > DEFINED:
            rows.append((f"+{len(found) - DEFINED} more declarations (map.py --find {args.pattern})", 0, ""))
    flags = ["-n", "-z", "-I", "-E", "--no-color"] + (["-w"] if symbol else []) + (["-i"] if args.i else [])
    pattern = args.pattern.rpartition(".")[2] if symbol else args.pattern
    done = git(repo, "grep", *flags, "-e", pattern, "--", *paths)  # every option before `-e`, the paths after `--`
    if done.returncode not in (0, 1):
        raise Bad(f"git grep: {said(done)}")
    hits: dict[str, dict[int, str]] = {}
    for line in done.stdout.decode("utf-8", errors="replace").split("\n"):
        bits = line.split("\0")
        if len(bits) >= 3 and bits[1].isdigit():
            hits.setdefault(bits[0], {})[int(bits[1])] = "\0".join(bits[2:])
    if not hits:
        print(f"no hits for {args.pattern}")
        return 1
    if args.count:
        rows = count_rows(hits)
    elif args.flat:
        rows = [(clip(f"{rel}:{k}: {hits[rel][k].strip()}"), 1, rel) for rel in sorted(hits) for k in sorted(hits[rel])]
    else:
        for rel in sorted(hits):
            rows += file_rows(repo, rel, set(hits[rel]), args.C)
    if not args.all:
        cap = FLAT if args.count or args.flat else CAP
        if not (args.count or args.flat) and (len(rows) > cap or size(rows) > BUDGET):
            head = count_rows(hits)
            more = [(f"+{len(head) - HEAD_FILES} files", 0, "")] if len(head) > HEAD_FILES else []
            rows = [(r, 0, "") for r, _, _ in head[:HEAD_FILES]] + more + rows  # the files, not hits a cut counts
        rows = cut(rows, cap, "" if args.count else "; --count: hits per file")
    print("\n".join(r for r, _, _ in rows))
    return 0


def count_rows(hits: dict[str, dict[int, str]]) -> list[tuple[str, int, str]]:
    """The hits per file, most first: `(row, hits, file)`."""
    return [(clip(f"{len(hits[rel]):>{INDENT}}  {rel}"), len(hits[rel]), rel)
            for rel in sorted(hits, key=lambda r: (-len(hits[r]), r))]


def size(rows: list[tuple[str, int, str]]) -> int:
    return sum(len(r.encode("utf-8")) + 1 for r, _, _ in rows)


def cut(rows: list[tuple[str, int, str]], cap: int, hint: str) -> list[tuple[str, int, str]]:
    """At most `cap` lines and BUDGET bytes; the last one says how many hits in how many files were left out."""
    if len(rows) <= cap and size(rows) <= BUDGET:
        return rows
    keep = rows[:cap - 1]
    while keep and size(keep) > BUDGET - WIDTH:
        keep.pop()
    dropped = rows[len(keep):]
    more = sum(h for _, h, _ in dropped)
    files = len({f for _, h, f in dropped if h})
    return keep + [(f"+{more} more hits in {files} file(s) (--all, or narrow with --in{hint})" if more
                    else f"+{len(dropped)} more lines (--all)", 0, "")]


# --- samediff


def diff_of(repo: Path, old: str, new: str, paths) -> bytes:
    done = git(repo, "diff", "--no-color", "--no-ext-diff", "--full-index", old, new, "--", *paths)
    if done.returncode:
        raise Bad(f"git diff: {said(done)}")
    return done.stdout


def by_file(diff: bytes) -> dict[str, bytes]:
    chunks = re.split(rb"(?m)^(?=diff --git )", diff)
    return {c.split(b"\n", 1)[0].decode("utf-8", errors="replace").split(" a/", 1)[-1].split(" b/", 1)[0]: c
            for c in chunks if c.startswith(b"diff --git ")}


def same_line(repo: Path, tested: str, new: str, paths) -> tuple[bool, str]:
    """Whether main's diff to `new` is byte for byte the tested sha's own diff to its merge base."""
    shas = {ref: sha_of(repo, ref) for ref in (tested, new, MAIN)}
    if unknown := [ref for ref, sha in shas.items() if not sha]:
        raise Bad(f"unknown sha or ref: {', '.join(unknown)}")
    base = git_out(repo, "merge-base", shas[MAIN], shas[tested])
    before, after = diff_of(repo, base, shas[tested], paths), diff_of(repo, shas[MAIN], shas[new], paths)
    digest = lambda data: hashlib.sha256(data).hexdigest()[:HASH_CHARS]  # noqa: E731
    if before == after:
        return True, f"SAME {len(after)} {digest(after)}"
    old, now = by_file(before), by_file(after)
    first = next((f for f in sorted(set(old) | set(now)) if old.get(f) != now.get(f)), "?")
    return False, f"DIFFERENT a={len(before)}/{digest(before)} b={len(after)}/{digest(after)} first: {first}"


def samediff(args) -> int:
    same, line = same_line(top_of(args.repo), args.tested, args.new, args.paths)
    print(line)
    return 0 if same else 1


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="lk", description="The lanes' kit: look, grep, tail, why, samediff.")
    sub = top.add_subparsers(dest="command", required=True)
    one = sub.add_parser("look", help="grep hits under their declarations")
    one.add_argument("pattern")
    one.add_argument("--in", dest="paths", nargs="+")
    one.add_argument("-C", type=int, default=CONTEXT)
    one.add_argument("-i", action="store_true")
    mode = one.add_mutually_exclusive_group()
    mode.add_argument("--count", action="store_true", help="the hits per file, most first, and no line of code")
    mode.add_argument("--flat", action="store_true", help="`file:line: text` rows, no declaration and no window")
    one.add_argument("--repo")
    one.add_argument("--all", action="store_true")
    one.set_defaults(run=look)
    one = sub.add_parser("tail", help="a file's last lines, numbered")
    one.add_argument("file")
    one.add_argument("-n", type=int)
    one.add_argument("--grep")
    one.add_argument("--all", action="store_true")
    one.set_defaults(run=tail)
    one = sub.add_parser("samediff", help="is the diff still the one tested")
    one.add_argument("tested")
    one.add_argument("new")
    one.add_argument("--paths", nargs="+", default=[])
    one.add_argument("--repo")
    one.set_defaults(run=samediff)
    one = sub.add_parser("why", help="one row per red of a saved pytest run")
    one.add_argument("file")
    one.add_argument("--why", action="store_true", help="the first red's E and file:line lines")
    one.add_argument("--all", action="store_true")
    one.set_defaults(run=why)
    sub.add_parser("grep", help="git grep, its argv built as a list: options first, the pattern after -e")
    return top


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv[:1] == ["grep"]:  # its own parser: options and words intermixed
            return lk_args.grep(argv[1:], sys.modules[__name__])
        args = parser().parse_args(argv)
        return args.run(args)
    except Bad as error:
        print(f"lk: {error}", file=sys.stderr)
        return 2
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
