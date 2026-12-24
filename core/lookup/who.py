"""`kit who <name or regex>`: where it is declared, and every place that uses it, each under the declaration it stands in.

A bare name is a symbol: its declarations first, then its uses as a whole word. A cut answer starts with the hits per file
and ends with how many hits in how many files it left out."""
import re
import shlex

import common
from lookup import outline, texts
from lookup.texts import CAP, WIDTH, clip

DEFINED = 5  # a symbol's declarations shown
INDENT = 7  # the width of a line number
FLAT = 30  # lines of `--flat` and `--count`
HEAD_FILES = 10  # files in the counts head of a cut answer
BUDGET = 4000  # bytes of a cut answer: 30 lines at WIDTH would be 6 KB
SYMBOL = re.compile(r"^[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?$")


def label_at(decls, hit, low):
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


def spans(hits, context, count):
    found = []
    for hit in sorted(hits):
        low, high = max(1, hit - context), min(count, hit + context)
        if found and low <= found[-1][1] + 1:
            found[-1][1] = max(found[-1][1], high)
        else:
            found.append([low, high])
    return found


def file_rows(repo, rel, hits, context):
    """`(row, hits on it, file)`: the file's head, then each window under its declaration, dedented as one."""
    path = repo / rel
    lines, decls = texts.read_lines(path), []
    if path.suffix in outline.SOURCES:
        try:
            decls = [one for one in outline.outline(path, lines) if not one[2].startswith("export ")]  # stands over nothing
        except outline.BROKEN:
            pass
    rows, last = [(f"== {rel} ({len(hits)} hits)", 0, rel)], None
    for low, high in spans(hits, context, len(lines)):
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


def declared(name, repo, paths):
    found, missed = outline.find([name], repo)
    rows = [] if missed else [r for r in found if not paths or r.startswith(tuple(p + end for p in paths for end in "/:"))]
    more = [f"+{len(rows) - DEFINED} more declarations (kit map --find {shlex.quote(name)})"] if len(rows) > DEFINED else []
    return [(f"defined {r}", 0, "") for r in rows[:DEFINED]] + [(r, 0, "") for r in more]


def hits_of(repo, args, symbol, paths, fixed=False):
    """({file: {line: text}} of `git grep`, what it could not read): every option before `-e`, the paths after `--`. A symbol
    is no regex: its `$` would be the end of a line."""
    flags = ["-n", "-z", "-I", "-F" if symbol or fixed else "-E", "--no-color"] + ["-w"] * symbol + ["-i"] * args.i
    done = texts.git_grep(repo, [*flags, "-e", args.name.rpartition(".")[2] if symbol else args.name], paths)
    if done.returncode not in (0, 1):
        texts.bad(f"git grep: {texts.said(done)}", "a name or an extended regex; a plain text: kit grep <text>")
    hits = {}
    for line in done.stdout.split("\n"):
        bits = line.split("\0")
        if len(bits) >= 3 and bits[1].isdigit():
            hits.setdefault(bits[0], {})[int(bits[1])] = "\0".join(bits[2:])
    return hits, texts.grumble(done)


def main(args):
    repo = common.root(args.repo)
    if args.C < 0:
        texts.bad(f"-C must be 0 or more, not {args.C}", "kit who <name> -C 2")
    paths = [p.replace("\\", "/").rstrip("/") for p in args.paths or []]
    for rel in paths:
        if not (repo / rel).exists():
            texts.no_path(rel, texts.nearest(rel, texts.searched(repo)))
        texts.must_be_searched(repo, rel)
    symbol = bool(SYMBOL.match(args.name))
    rows, (hits, trouble) = declared(args.name, repo, paths) if symbol else [], hits_of(repo, args, symbol, paths)
    if not hits:
        plain = {} if symbol else hits_of(repo, args, symbol, paths, fixed=True)[0]
        note = " in the files git does not ignore" if rows else ""
        note = f" as a regex; as a plain text it is in {len(plain)} file(s): kit grep" if plain else note
        print("\n".join([r for r, _, _ in rows] + trouble + [f"no hits for {args.name}{note}"]))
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
    print("\n".join([r for r, _, _ in rows] + trouble))
    return 0


def count_rows(hits):
    """The hits per file, most first: `(row, hits, file)`."""
    return [(clip(f"{len(hits[rel]):>{INDENT}}  {rel}"), len(hits[rel]), rel)
            for rel in sorted(hits, key=lambda r: (-len(hits[r]), r))]


def size(rows):
    return sum(len(r.encode("utf-8")) + 1 for r, _, _ in rows)


def cut(rows, cap, hint):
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
