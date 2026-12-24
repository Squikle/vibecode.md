"""`kit section <file> [<heading>]`: one section of a doc instead of the whole file; without a heading its headings, each
with its line and its size in bytes.

A heading is named by its number (`3.2`), its text or a part of it; `rule 7` is the numbered line `7. ...`. A name that
fits several sections or none gives the headings to choose from, and exit 1. `--section <doc>#<heading>` and `--toc <doc>`
do the same, and may stand in one call as often as one likes."""
import os
import re
from pathlib import Path

import common
from lookup import texts

HEADING = re.compile(r"^(#{1,6}) +(.+?)\s*$")
NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)[.)]?(?:\s|$)")
FOLDERS = ("specs", "specs/done", "architecture", "workflow")  # of the docs folder: a short name is looked for there


def headings(lines):
    """[(1-based line, level, title)] of the Markdown headings outside ``` and ~~~ fences."""
    out, fence = [], None
    for n, line in enumerate(lines, 1):
        mark = line.lstrip()[:3]
        if mark in ("```", "~~~"):
            fence = None if fence == mark else (fence or mark)
        elif not fence and (m := HEADING.match(line)):
            out.append((n, len(m[1]), m[2]))
    return out


def ends(heads, total):
    """The last line of each heading's section: before the next heading of its level or a higher one."""
    return [next((n for n, lv, _ in heads[k + 1:] if lv <= level), total + 1) - 1
            for k, (_, level, _) in enumerate(heads)]


def size(lines, a, z):
    return sum(len(line.encode()) + 1 for line in lines[a - 1:z])


def toc(path, lines):
    heads = headings(lines)
    return [f"{path}: {len(lines)} lines, {size(lines, 1, len(lines))} B"] + [
        f"{n:>5}{size(lines, n, z):>8}  {'  ' * (level - 1)}{'#' * level} {title}"
        for (n, level, title), z in zip(heads, ends(heads, len(lines)))]


def plain(title):
    return NUMBERED.sub("", title).strip().lower()


def section(path, lines, ref):
    """(found, rows): the section that `ref` names, else the numbered rule; several or none: the headings."""
    key = ref.strip().lstrip("#").strip().lower()
    as_rule = re.fullmatch(r"rule\s+(\d+)", key)
    key, heads, whole = as_rule[1] if as_rule else key, headings(lines), toc(path, lines)[1:]
    spans = [] if as_rule else [(n, z, title, row) for (n, _, title), z, row in zip(heads, ends(heads, len(lines)), whole)]
    numbered = [s for s in spans if (m := NUMBERED.match(s[2])) and m[1] == key]
    for pick in (numbered, [s for s in spans if plain(s[2]) == plain(key) or s[2].lower() == key],
                 [s for s in spans if key in s[2].lower()]):
        if len(pick) == 1:
            a, z = pick[0][:2]
            return True, [f"{path}:{a}-{z} ({size(lines, a, z)} B)", *lines[a - 1:z]]
        if pick:
            return False, [f"{path}: '{ref}' names {len(pick)} sections:"] + [s[3] for s in pick]
    at = next((n for n, line in enumerate(lines, 1) if line.startswith(f"{key}. ")), None) if NUMBERED.fullmatch(key) else None
    if at:
        z = at
        while z < len(lines) and lines[z].startswith((" ", "\t")) and lines[z].strip():
            z += 1
        return True, [f"{path}:{at}-{z} (rule {key}.)", *lines[at - 1:z]]
    return False, [f"{path}: no section '{ref}'; its headings:", *whole]


def names(name, docs):
    """The paths a name may mean in the docs folder: `PLANNING`, `planning`, the id of a spec."""
    return [docs / name, docs / f"{name}.md", docs / f"{name.upper()}.md", *(docs / f / f"{name}.md" for f in FOLDERS)]


def resolve(name, top, there):
    """The one doc that `name` means: a path from here or from the top, else a short name in the docs folder."""
    for path in (Path.cwd().resolve() / name, top / name):
        if there(path):
            return path
    docs = common.docs(top=top)
    if got := next((path for path in [*names(name, docs), top / f"{name}.md"] if there(path)), None):
        return got
    every = [path for path in there() if path.suffix == ".md"]
    same = [path for path in every if path.stem.lower() == Path(name).stem.lower() and path.is_relative_to(docs)]
    if len(same) == 1:
        return same[0]
    shown = {path.relative_to(top).as_posix() if path.is_relative_to(top) else path.as_posix() for path in same or every}
    if same:
        texts.bad(f"{name} names {len(same)} docs", f"name one by its path: {', '.join(sorted(shown)[:texts.NEAREST])}")
    texts.no_path(name, texts.nearest(name, sorted(shown)))


def in_tree(top):
    """`there(path)`: is it a file; `there()`: every doc."""
    def there(path=None):
        if path is not None:
            return path.is_file()
        docs = common.docs(top=top)
        files = [top / f for f in texts.git_paths(top, "ls-files", "--cached", "--others", "--exclude-standard")]
        return list(dict.fromkeys([*files, *(docs.rglob("*.md") if docs.is_dir() else [])]))
    return there


def in_commit(top, rev):
    if texts.git(top, "rev-parse", "--verify", "--quiet", rev + "^{commit}").returncode:
        texts.bad(f"not a revision: {rev}", "a branch, a tag or a commit")
    files = {top / f for f in texts.git_paths(top, "ls-tree", "-r", "--name-only", "--full-tree", rev)}
    return lambda path=None: sorted(files) if path is None else path in files


def main(args):
    """With `--repo` as if started there: its settings say where its docs are, and no file of this folder is taken for one."""
    was = os.getcwd()
    try:
        if args.repo:
            os.chdir(common.root(args.repo))
        return show(args)
    finally:
        os.chdir(was)


def show(args):
    asked = [(args.file, args.heading)] if args.file else []
    if asked and args.file.count("#") == 1 and args.heading is None and not Path(args.file).exists():
        asked = [tuple(args.file.split("#"))]
    asked += [(doc, None) for doc in args.toc]
    for one in args.section:
        doc, _, heading = one.partition("#")
        if not doc or not heading.strip("# "):
            texts.bad(f"--section {one} names no doc and heading", "--section <doc>#<heading>, or --toc <doc>")
        asked.append((doc, heading))
    if not asked:
        texts.bad("kit section needs a doc", "kit section <file> [<heading>], or --section <doc>#<heading>...")
    answers = [answer(args, name, heading) for name, heading in asked]
    print("\n".join(row for _, rows in answers for row in rows))
    return int(not all(found for found, _ in answers))


def answer(args, name, heading):
    """(found, rows) for one doc."""
    if args.repo is None and not args.rev and Path(name).is_file():  # also a file in no repository
        path, shown = Path(name), Path(name).as_posix()
    else:
        top = common.root()
        there = in_commit(top, args.rev) if args.rev else in_tree(top)
        path = resolve(name, top, there)
        shown = path.relative_to(top).as_posix() if path.is_relative_to(top) else path.as_posix()
    if args.rev:
        lines = texts.split(common.git("show", f"{args.rev}:{shown}", cwd=top).removeprefix("\ufeff"))
    else:
        lines = texts.read_lines(path)
    return section(shown, lines, heading) if heading else (True, toc(shown, lines))
