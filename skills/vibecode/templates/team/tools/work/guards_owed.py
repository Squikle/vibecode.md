#!/usr/bin/env python3
"""The owed guards: each lesson whose guard is still a promise (`guard-debt.py`'s `to-do` class: to-do, owed, debt,
candidate), judged on the `main` ref (`REF`) by the names its guard text brings in, whatever the main tree has
checked out:
- a `flow.py <verb>`: one of `tools/work/flow.py`'s VERBS;
- a `WATCH[<key>]`: the key in main's code (`CODE`);
- a batch id after inbox, row, lane or batch: a `Merge <id>` commit subject, or the id in main's code (a tool names
  its batch);
- a path: a tracked file;
- a `commit <sha>` (a coordinator's own commit added the guard, a line in a brief): the sha in `REF`'s
  history, and each `'phrase'` of the guard in one of its paths at `REF`.
`missing`: one of those not there; `built`: a verb, key or batch found and none missing; `unclear`: only paths that
exist (the guard is a line in them), or no name, unless main's code says `lesson <n>'s guard` (`CITED`: a check in a
brief or a gate names no verb): then `built`. `cited`: the later lessons naming its number (`guard-debt.rank`: how
often its mistake came back). Missing first, most cited first.

python3 -I -X utf8 tools/work/guards_owed.py [--lessons <file>] [--repo <main tree>]
    --lessons: default `<main tree>/.work/coordinator-now.md` (`guard-debt.py`'s two shapes) and the register
    `docs/LESSONS.md` (`lessons.py`; its lessons named `L<n>`); --repo: default the lessons file's main tree.
Exit 0: it only reports; 1 `main` unreadable; 2 a usage error.
`watch`: `coord-watch.py`'s `WATCH[guards-owed]: N unbuilt` (missing + unclear: not shown built), quieted by
`coord-watch.py ack guards-owed +1d` till N grows.
"""
from __future__ import annotations

import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
LESSONS = "coordinator-now.md"
REGISTER = Path("docs") / "LESSONS.md"  # the project's lessons (lessons.py): `## L<n>.` blocks, each named `L<n>`
TICK = re.compile(r"`([^`\n]+)`")
VERB = re.compile(r"^(?:python\S*(?: -\S+)* )?(?:tools/work/)?flow(?:\.py)? ([a-z][a-z-]*)\b")
KEY = re.compile(r"^WATCH\[([a-z0-9-]+)\]")
SHA = re.compile(r"^[0-9a-f]{7,40}$")
COMMIT = re.compile(r"\bcommit\s*$", re.I)
PHRASE = re.compile(r"(?<!\w)'([^'\n]+)'(?!\w)")  # `line in <file> 'Never ... unless'`
AFTER = re.compile(r"\b(?:inbox|row|lane|batch)\s*$", re.I)
BATCH = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)+$")
FILE = re.compile(r"^(?:[\w.-]+/)+[\w.-]*$|^[\w-]+(?:\.[\w-]+)*\.(?:py|tsx?|m?js|md|json|sh|toml)$")
FLOW = "tools/work/flow.py"
CODE = ["*.py", "*.ts", "*.tsx", "*.js", "*.mjs", "*.sh", ":!tools/work/guards_owed.py",
        ":!tools/work/tests/test_guards_owed.py"]  # never a lesson's or a doc's own words
CITED = r"lesson L?[0-9]+'s guard"  # a code line naming the lesson whose guard it is
REF = "main"
GIT_S = 30  # the watchdog calls this each run: a hung git never stops its other keys
ORDER = ("missing", "built", "unclear")
TEXT = 80   # a guard's text shown
USAGE = "usage: guards_owed.py [--lessons <file>] [--repo <main tree>]"


def debt():
    """`guard-debt.py`, beside this file: the lessons' two shapes, the promise words, the repeat count."""
    spec = importlib.util.spec_from_file_location("guard_debt", HERE / "guard-debt.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Guard:
    """One owed guard. Plain, not a dataclass: its loaders (`spec_from_file_location`) never register the module."""

    def __init__(self, lesson: str, line: int, text: str, names: list, status: str = "unclear", cited: int = 0):
        self.lesson, self.line, self.text = lesson, line, text  # line: 1-based, in the lessons file
        self.names, self.status, self.cited = names, status, cited  # names: (kind, name), kinds: `names()`


class NoMain(Exception):
    """`REF` could not be read: no count, never "all missing"."""


def git(repo: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=GIT_S).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def names(text: str) -> list[tuple[str, str]]:
    """The names a guard's text brings in, in its order; a tool or a function it only edits is none."""
    out = []
    for m in TICK.finditer(text):
        tok = re.sub(r":\d+(?:-\d+)?$", "", m[1].strip())
        if v := VERB.match(tok):
            out.append(("verb", v[1]))
        elif SHA.match(tok) and COMMIT.search(text[:m.start()]):
            out.append(("commit", tok))
        elif k := KEY.match(tok):
            out.append(("key", k[1]))
        elif BATCH.match(tok) and AFTER.search(text[:m.start()]):
            out.append(("batch", tok))
        elif FILE.match(tok) and not tok.startswith((".", "~", "origin/")):  # `.work`, untracked, a remote ref
            out.append(("file", tok))
    if any(kind == "commit" for kind, _ in out):
        out += [("phrase", p[1]) for p in PHRASE.finditer(text)]
    return out


def owed(text: str) -> list[Guard]:
    """Each lesson whose guard is a promise, in file order, with how often later lessons name it."""
    gd = debt()
    rows = [{**r, "cls": "to-do" if r["guard"] and gd.TODO.search(r["guard"]) else "code"}
            for r in gd.parse(text) or []]
    return [Guard(r["n"], r["line"], r["guard"], names(r["guard"]), cited=r["repeats"])
            for r in sorted(gd.rank(rows), key=lambda r: r["line"])]


def judge(guards: list[Guard], repo: Path) -> list[Guard]:
    """Each guard's status on `REF` of `repo`: one `ls-tree`, `show`, `log` and `grep` (all keys and batches)."""
    files = set(git(repo, "ls-tree", "-r", "-z", "--name-only", REF).split("\0")) - {""}  # never quoted
    if not files:
        raise NoMain(f"`git ls-tree {REF}` in {repo} gave nothing (no `{REF}`, or git hung {GIT_S} s)")
    bases = {f.rsplit("/", 1)[-1] for f in files}
    v = re.search(r"^VERBS = \(([^)]*)\)", git(repo, "show", f"{REF}:{FLOW}"), re.M)
    verbs = set(re.findall(r'"([a-z-]+)"', v[1])) if v else set()
    subjects = git(repo, "log", REF, "--format=%s")
    words = sorted({name for g in guards for kind, name in g.names if kind in ("key", "batch")})
    hits = set(git(repo, "grep", "-o", "-h", "-F", *[a for w in words for a in ("-e", w)], REF, "--", *CODE)
               .splitlines()) if words else set()
    cites = set(re.findall(r"L?\d+", git(repo, "grep", "-o", "-h", "-i", "-E", CITED, REF, "--", *CODE)))

    def there(kind: str, name: str, g: Guard) -> bool:
        if kind == "verb":
            return name in verbs
        if kind == "commit":  # an ancestor of REF: their merge-base is the commit itself
            full = git(repo, "rev-parse", "-q", "--verify", f"{name}^{{commit}}").strip()
            return bool(full) and git(repo, "merge-base", full, REF).strip() == full
        if kind == "phrase":
            return any(name in git(repo, "show", f"{REF}:{f}") for k, f in g.names if k == "file")
        if kind == "file":
            return name in files or name in bases or any(f.startswith(name.rstrip("/") + "/") for f in files)
        merged = kind == "batch" and re.search(rf"^Merge (?:branch ')?{re.escape(name)}\b", subjects, re.M)
        return bool(merged) or name in hits

    for g in guards:
        seen = [(kind, there(kind, name, g)) for kind, name in g.names]
        g.names = [f"{shown(kind, name)} {'found' if ok else 'missing'}"
                   for (kind, name), (_, ok) in zip(g.names, seen)]
        g.status = "missing" if any(not ok for _, ok in seen) else \
            "built" if any(ok and kind != "file" for kind, ok in seen) else "unclear"
        if g.status == "unclear" and g.lesson in cites:
            g.status, g.names = "built", [*g.names, f"lesson {g.lesson}'s guard found"]
    return guards


def shown(kind: str, name: str) -> str:
    return {"verb": f"flow.py {name}", "key": f"WATCH[{name}]", "commit": f"commit {name}", "phrase": f"'{name}'"
            }.get(kind, name)


def sweep(lessons: Path, repo: Path) -> list[Guard]:
    f = Path(lessons)
    got = owed(f.read_text(encoding="utf-8", errors="replace")) if f.is_file() else []
    for g in got if f.name == REGISTER.name else []:
        g.lesson = f"L{g.lesson}"
    return judge(got, repo) if got else []  # nothing owed: no git call


def files_of(work: Path) -> list[Path]:
    return [work / LESSONS, work.parent / REGISTER]


def watch(work: Path, lessons: Path | None = None) -> list[str]:
    """`coord-watch.py`'s line while an owed guard is not shown built on main (missing or unclear: the lesson still
    promises it); its count leads the text (`coord-watch.COUNTED`), so `coord-watch.py ack guards-owed <until>`
    quiets it till a new one comes. An unreadable main says nothing."""
    try:
        got = [g for f in ([lessons] if lessons else files_of(work)) for g in sweep(f, work.parent)]
    except NoMain:
        return []
    m, u = (sum(g.status == s for g in got) for s in ("missing", "unclear"))
    n = m + u
    return [f"WATCH[guards-owed]: {n} unbuilt ({m} missing, {u} unclear): owed guards of `.work/{LESSONS}` and "
            f"`{REGISTER.as_posix()}` not shown built on main; `tools/work/guards_owed.py` lists them, most recurring first: build them before new "
            "tooling, or name a checkable guard"] if n else []


def main_work() -> Path:
    common = git(HERE, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return Path(common).parent / ".work"


def main(argv: list[str]) -> int:
    opts, it = {}, iter(argv)
    for a in it:
        if a not in ("--lessons", "--repo") or a in opts or not (v := next(it, None)) or v.startswith("--"):
            print(USAGE, file=sys.stderr)
            return 2
        opts[a] = Path(v)
    files = [opts["--lessons"]] if "--lessons" in opts else files_of(main_work())
    repo = opts.get("--repo") or files[0].resolve().parent.parent
    try:
        got = [g for f in files for g in sweep(f, repo)]
    except NoMain as e:
        print(f"guards: {e}", file=sys.stderr)
        return 1
    n = {s: sum(g.status == s for g in got) for s in ORDER}
    print(f"guards {len(got)}: {n['built']} built, {n['missing']} missing, {n['unclear']} unclear: the owed guards of "
          f"{' and '.join(map(str, files))} on {REF}; missing first, most cited first")
    for g in sorted(got, key=lambda g: (ORDER.index(g.status), -g.cited, int(g.lesson.lstrip("L")), g.line)):
        said = g.text if len(g.text) <= TEXT else g.text[:TEXT - 3] + "..."
        print(f"  {g.status:<8} {g.lesson:>4}  L{g.line}  cited {g.cited}  [{'; '.join(g.names) or 'no name'}]  {said}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
